"""python -m modules.shorts.puzzle make --n 10          (see README "Style 3 puzzle Shorts")

One command: pick puzzles -> verify with Stockfish 17.1 -> render frame -> music -> MP4 + thumbnail -> metadata -> QC.
Everything is local and deterministic; no Grok Bot, no LLM unless AURA_ENABLE_LLM=1 is set in .env.
"""

import argparse
import sys
import time

from modules.shorts import config as C
from modules.shorts.common import ROOT, load_env, need_ffmpeg
from modules.shorts.puzzle import source, pipeline
from modules.shorts.puzzle.pipeline import OUT
from modules.shorts.music import library as lib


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
    try:
        rcfg = C.load_preset(args.preset) if args.preset else C.normalize(None)
    except (FileNotFoundError, ValueError) as e:
        print(f"Preset problem: {e}", file=sys.stderr)
        eng.close()
        return 2
    if args.duration is not None:
        rcfg["duration"] = args.duration
    if args.meme:
        rcfg.setdefault("memes", []).append({"meme": args.meme, "mode": args.meme_mode, "start": args.meme_start,
                                             "audio": not args.meme_mute})
    if args.lufs is not None:
        rcfg["music"]["lufs"] = args.lufs
    rcfg = C.normalize(rcfg)
    if args.preset:
        print(f"Using preset '{args.preset}' ({C.PRESETS_DIR})")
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
            prep = pipeline.prepare(p, eng, args.depth, args.threat_depth, not args.allow_non_unique)
            if not prep["ok"]:
                print(f"  skip {p.id}: {prep['reason']}")
                continue
            res = pipeline.build_one(prep, rcfg, ledger=not args.no_ledger)
            q = res["qc"]
            print(f"[{len(made) + 1}/{want}] {p.id}  {res['meta']['title']}\n"
                  f"   {res['mp4']}\n   QC {'PASS' if q['pass'] else 'FAIL'}: {q['duration_s']} s, "
                  f"{q['width']}x{q['height']}, {q['lufs']} LUFS, TP {q['true_peak_db']} dB   "
                  f"({res['secs']:.1f} s, text: {res['meta']['text_source']})")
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
    m.add_argument("--duration", type=float, help="seconds (default: from the preset, 15)")
    m.add_argument("--lufs", type=float, help="loudness target (default: from the preset, -14)")
    m.add_argument("--preset", help="look from presets/NAME.json (create and edit presets in the web studio: make studio)")
    m.add_argument("--meme", help="add a meme layer: id from the meme library (python -m modules.memes list); more layers via a preset")
    m.add_argument("--meme-mode", default="overlay", choices=list(C.MEME_MODES), help="overlay | cut_before | cut_after")
    m.add_argument("--meme-start", type=float, default=0.0, help="overlay: seconds after the board starts")
    m.add_argument("--meme-mute", action="store_true", help="do not play the meme clip's own sound")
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
