"""python -m modules.shorts.puzzle make --n 10          (see README "Style 3 puzzle Shorts")

One command: pick puzzles -> verify with Stockfish 17.1 -> render frame -> music -> MP4 + thumbnail -> metadata -> QC.
Everything is local and deterministic; no Grok Bot, no LLM unless AURA_ENABLE_LLM=1 is set in .env.
"""

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from modules.shorts.common import ROOT, load_env, need_ffmpeg, probe, loudness, run, slug
from modules.shorts.puzzle import source, verify as vf, render, metadata
from modules.shorts.puzzle.render import GOLD, TEAL
from modules.shorts.music import library as lib

OUT = ROOT / "outputs" / "shorts" / "puzzle"


def make_video(frame_png: Path, audio_wav: Path, out: Path, dur: float) -> None:
    run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loop", "1", "-framerate", "30", "-i", str(frame_png),
         "-i", str(audio_wav), "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "medium", "-tune", "stillimage",
         "-crf", "18", "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
         "-movflags", "+faststart", "-shortest", str(out)])


def qc(mp4: Path, dur: float, target_lufs: float) -> dict:
    info = probe(mp4)
    v = next((s for s in info["streams"] if s.get("codec_type") == "video"), {})
    a = next((s for s in info["streams"] if s.get("codec_type") == "audio"), None)
    d = float(info["format"]["duration"])
    ld = loudness(mp4) if a else {"lufs": None, "true_peak_db": None}
    checks = {
        "resolution_1080x1920": (v.get("width"), v.get("height")) == (1080, 1920),
        "duration_ok": abs(d - dur) <= 0.25,
        "has_audio": a is not None,
        "lufs_ok": ld["lufs"] is not None and abs(ld["lufs"] - target_lufs) <= 1.0,
        "true_peak_ok": ld["true_peak_db"] is not None and ld["true_peak_db"] <= -0.5,
    }
    return {"pass": all(checks.values()), "checks": checks, "duration_s": round(d, 3),
            "width": v.get("width"), "height": v.get("height"), **ld}


def build_one(p: source.Puzzle, eng, args, track: dict | None) -> dict:
    t0 = time.time()
    v = vf.verify(p.fen, p.solution, eng, depth=args.depth, threat_depth=args.threat_depth,
                  require_unique=not args.allow_non_unique)
    if not v.ok:
        return {"ok": False, "id": p.id, "reason": v.reason}
    side = p.side.upper()
    info = ([(v.threat_text, TEAL)] if v.threat_text else []) + [(v.info_main, GOLD)]
    out_dir = OUT / p.id
    out_dir.mkdir(parents=True, exist_ok=True)
    frame = render.render_frame(p.fen, f"{side} TO MOVE", "CAN YOU FIND IT?", info, v.threat_arrows)
    thumb = out_dir / "thumbnail.png"
    frame.save(thumb)
    name = slug(f"{p.id} {side} to move {v.info_main if v.mate_in else ''}")
    mp4 = out_dir / f"{name}.mp4"
    clip = None
    if track:
        src = lib.track_path(track)
        start = lib.find_section(src, args.duration, track.get("start_offset"))
        wav = out_dir / "_audio.wav"
        clip = lib.render_clip(src, start, args.duration, wav, lufs=args.lufs)
        make_video(thumb, wav, mp4, args.duration)
        wav.unlink(missing_ok=True)
    else:
        run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loop", "1", "-framerate", "30", "-i", str(thumb),
             "-t", f"{args.duration:.3f}", "-c:v", "libx264", "-tune", "stillimage", "-crf", "18",
             "-pix_fmt", "yuv420p", "-r", "30", str(mp4)])
    q = qc(mp4, args.duration, args.lufs)
    if not track:
        q["pass"] = False
        q["note"] = "no music (music/library.csv is empty) - silent draft, not upload-ready"
    meta = metadata.build(p, v, track)
    meta.update({
        "puzzle_id": p.id, "source": p.source, "lichess_url": p.url, "game_url": p.game_url, "rating": p.rating,
        "themes": p.themes, "fen": p.fen, "side_to_move": p.side, "solution_uci": p.solution,
        "stockfish": {"best": v.best_uci, "unique": v.unique, "mate_in": v.mate_in, "eval_cp": v.eval_cp,
                      "second_cp": v.second_cp, "depth": args.depth, "engine": eng.version},
        "on_screen": {"hook": [f"{side} TO MOVE", "CAN YOU FIND IT?"], "info": [t for t, _ in info],
                      "arrows": v.threat_arrows},
        "music": ({k: track.get(k) for k in ("title", "artist", "license", "credit", "source_url")} | (clip or {}))
                 if track else None,
        "video": mp4.name, "thumbnail": thumb.name, "qc": q, "render_s": round(time.time() - t0, 1),
    })
    (out_dir / "metadata.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    (out_dir / "metadata.txt").write_text(
        f"TITLE\n{meta['title']}\n\nDESCRIPTION\n{meta['description']}\n\nPINNED COMMENT\n{meta['pinned_comment']}\n",
        encoding="utf-8")
    return {"ok": True, "id": p.id, "mp4": mp4, "thumb": thumb, "qc": q, "meta": meta, "secs": time.time() - t0}


def cmd_make(args) -> int:
    load_env()
    need_ffmpeg()
    if args.fetch and not lib.available():
        from modules.shorts.music.__main__ import fetch
        fetch(limit=args.fetch_limit)
    if not lib.available():
        print("WARNING: no music in music/library.csv - videos will be silent drafts. Add tracks with\n"
              "  python -m modules.shorts.music fetch      (NCS phonk)   or   ... music add FILE ...")
    from modules.analysis.config import AnalysisConfig
    from modules.analysis.engine import Engine, EngineError
    cfg = AnalysisConfig()
    try:
        eng = Engine(threads=cfg.threads, hash_mb=cfg.hash_mb, require_version=cfg.require_version,
                     cache_path=cfg.cache_path)
    except EngineError as e:
        print(f"Engine problem: {e}", file=sys.stderr)
        return 2
    used = source.load_ledger()
    made, tried, t_all = [], 0, time.time()
    try:
        if args.fen:
            cands = iter([source.custom(args.fen, args.solution or "")])
            want = 1
        else:
            flt = source.Filter(min_rating=args.min_rating, max_rating=args.max_rating,
                                themes=[t for t in args.themes.split(",") if t],
                                exclude=[t for t in args.exclude_themes.split(",") if t], min_moves=args.min_moves,
                                min_popularity=args.min_popularity, min_plays=args.min_plays)
            rows = source.order(source.pool(flt, args.csv), args.seed)
            cands = (source.from_row(r) for r in rows if r["PuzzleId"] not in used)
            want = args.n
        for p in cands:
            if len(made) >= want or tried >= max(want * 25, 25):
                break
            tried += 1
            track = lib.pick()
            res = build_one(p, eng, args, track)
            if not res["ok"]:
                print(f"  skip {p.id}: {res['reason']}")
                continue
            q = res["qc"]
            print(f"[{len(made) + 1}/{want}] {p.id}  {res['meta']['title']}\n"
                  f"   {res['mp4']}\n   QC {'PASS' if q['pass'] else 'FAIL'}: {q['duration_s']} s, "
                  f"{q['width']}x{q['height']}, {q['lufs']} LUFS, TP {q['true_peak_db']} dB   "
                  f"({res['secs']:.1f} s, text: {res['meta']['text_source']})")
            if q["pass"]:
                if track:
                    lib.mark_used(track)
                if not args.no_ledger:
                    source.mark_used(p.id, {"video": str(res["mp4"].relative_to(ROOT)), "title": res["meta"]["title"],
                                            "date": time.strftime("%Y-%m-%d %H:%M"),
                                            "music": track.get("title") if track else None})
            made.append(res)
    finally:
        eng.close()
    ok = sum(1 for r in made if r["qc"]["pass"])
    print(f"\n{len(made)} video(s), {ok} passed QC, {tried} puzzle(s) tried, {time.time() - t_all:.0f} s total. "
          f"Output: {OUT}")
    return 0 if made and ok == len(made) else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m modules.shorts.puzzle")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make", help="build puzzle Shorts")
    m.add_argument("--n", type=int, default=10, help="how many videos (default 10)")
    m.add_argument("--seed", default="aura", help="selection seed (same seed + same ledger = same puzzles)")
    m.add_argument("--csv", help="use a local Lichess-format puzzle CSV (or .csv.zst) instead of downloading")
    m.add_argument("--min-rating", type=int, default=1800)
    m.add_argument("--max-rating", type=int, default=2600)
    m.add_argument("--themes", default=",".join(source.DEFAULT_THEMES), help="comma list, any of (empty = all)")
    m.add_argument("--exclude-themes", default=",".join(source.DEFAULT_EXCLUDE), help="comma list, none of (empty = none)")
    m.add_argument("--min-moves", type=int, default=3, help="minimum solution plies")
    m.add_argument("--min-popularity", type=int, default=80)
    m.add_argument("--min-plays", type=int, default=1000)
    m.add_argument("--fen", help="single custom puzzle: position with the solver to move")
    m.add_argument("--solution", help="with --fen: moves in SAN or UCI, e.g. 'Qd8+ Kxd8 Bg5+'")
    m.add_argument("--depth", type=int, default=20, help="Stockfish verification depth")
    m.add_argument("--threat-depth", type=int, default=14)
    m.add_argument("--allow-non-unique", action="store_true", help="accept puzzles whose first move is best but not the only one")
    m.add_argument("--duration", type=float, default=15.0)
    m.add_argument("--lufs", type=float, default=-14.0)
    m.add_argument("--fetch", action="store_true", help="if the music library is empty, download NCS tracks first")
    m.add_argument("--fetch-limit", type=int, default=5)
    m.add_argument("--no-ledger", action="store_true", help="do not record the puzzles as used (tests)")
    args = ap.parse_args(argv)
    if args.cmd == "make":
        if args.fen and not args.solution:
            ap.error("--fen needs --solution")
        return cmd_make(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
