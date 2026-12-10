"""Style-3 pipeline steps, shared by the CLI (python -m modules.shorts.puzzle) and the web studio:

    prepare()  -> verify a puzzle with Stockfish, derive the on-screen facts   (JSON-able dict)
    build_one() -> frame (from a render config) + music + MP4 + thumbnail + metadata + QC
"""

import json
import math
import time
from dataclasses import asdict
from pathlib import Path

from modules.shorts import config as C
from modules.shorts import meme as M
from modules.shorts.common import ROOT, loudness, probe, run, slug
from modules.shorts.music import library as lib
from modules.shorts.puzzle import metadata, render, source, verify as vf

OUT = ROOT / "outputs" / "shorts" / "puzzle"


def prepare(p: source.Puzzle, eng, depth: int = 20, threat_depth: int = 14, require_unique: bool = True) -> dict:
    v = vf.verify(p.fen, p.solution, eng, depth=depth, threat_depth=threat_depth, require_unique=require_unique)
    return {"ok": v.ok, "reason": v.reason, "puzzle": asdict(p), "verdict": asdict(v),
            "stockfish": {"depth": depth, "engine": eng.version}}


def unpack(prep: dict) -> tuple[source.Puzzle, vf.Verdict]:
    p = source.Puzzle(**prep["puzzle"])
    vd = dict(prep["verdict"])
    vd["threat_arrows"] = [tuple(a) for a in vd.get("threat_arrows", [])]
    return p, vf.Verdict(**vd)


def pick_track(mcfg: dict) -> dict | None:
    want = mcfg.get("track", "auto")
    if want == "none":
        return None
    if want == "auto":
        return lib.pick()
    for r in lib.available():
        if r["file"] == want:
            return r
    raise ValueError(f"music track '{want}' not found (or its file is missing) in {lib.lib_path()}")


def draft_metadata(prep: dict, cfg: dict) -> dict:
    p, v = unpack(prep)
    m = metadata.build(p, v, pick_track(C.normalize(cfg)["music"]))
    return {k: m[k] for k in ("title", "description", "pinned_comment", "text_source", "solution_san")}


def make_video(frame_png: Path, audio_wav: Path | None, out: Path, dur: float) -> None:
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loop", "1", "-framerate", "30", "-i", str(frame_png)]
    if audio_wav:
        cmd += ["-i", str(audio_wav)]
    cmd += ["-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "medium", "-tune", "stillimage", "-crf", "18",
            "-pix_fmt", "yuv420p", "-r", "30"]
    if audio_wav:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest"]
    run(cmd + ["-movflags", "+faststart", str(out)])


def qc(mp4: Path, dur: float, target_lufs: float, lufs_tol: float = 1.0) -> dict:
    info = probe(mp4)
    v = next((s for s in info["streams"] if s.get("codec_type") == "video"), {})
    a = next((s for s in info["streams"] if s.get("codec_type") == "audio"), None)
    d = float(info["format"]["duration"])
    ld = loudness(mp4) if a else {"lufs": None, "true_peak_db": None}
    checks = {
        "resolution_1080x1920": (v.get("width"), v.get("height")) == (1080, 1920),
        "duration_ok": abs(d - dur) <= 0.25,
        "has_audio": a is not None,
        "lufs_ok": ld["lufs"] is not None and abs(ld["lufs"] - target_lufs) <= lufs_tol,
        "true_peak_ok": ld["true_peak_db"] is not None and ld["true_peak_db"] <= -0.5,
    }
    return {"pass": all(checks.values()), "checks": checks, "duration_s": round(d, 3),
            "width": v.get("width"), "height": v.get("height"), **ld}


def write_metadata_files(out_dir: Path, meta: dict) -> None:
    (out_dir / "metadata.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    (out_dir / "metadata.txt").write_text(
        f"TITLE\n{meta['title']}\n\nDESCRIPTION\n{meta['description']}\n\nPINNED COMMENT\n{meta['pinned_comment']}\n",
        encoding="utf-8")


def build_one(prep: dict, cfg: dict | None = None, out_root: Path = OUT, progress=None, meta_override: dict | None = None,
              ledger: bool = True) -> dict:
    """Render one verified puzzle with config cfg. progress(pct, step) is optional."""
    say = progress or (lambda pct, step: None)
    t0 = time.time()
    cfg = C.normalize(cfg)
    p, v = unpack(prep)
    dur, mc = cfg["duration"], cfg["music"]
    out_dir = out_root / p.id
    out_dir.mkdir(parents=True, exist_ok=True)
    say(5, "frame")
    frame = render.render_from_config(cfg, p, v)
    thumb = out_dir / "thumbnail.png"
    frame.save(thumb)
    side = p.side.upper()
    mp4 = out_dir / f"{slug(f"{p.id} {side} to move {v.info_main if v.mate_in else ''}")}.mp4"
    for old in out_dir.glob("*.mp4"):                       # a re-render replaces the earlier video
        old.unlink()
    track = pick_track(mc)
    plan = M.resolve(cfg)                                    # meme layers (None = plain static Short)
    total = plan.total if plan else dur                      # cuts add their length to the video
    clip = None
    if track:
        say(15, "music")
        src = lib.track_path(track)
        start = mc["start"] if mc["start"] is not None else lib.find_section(src, total, track.get("start_offset"))
        wav = out_dir / "_audio.wav"
        clip = lib.render_clip(src, start, total, wav, lufs=mc["lufs"], fade=mc["fade"], volume=mc["volume"])
        say(40, "encode with meme layers" if plan else "encode")
        if plan:
            M.compose(plan, thumb, wav, mp4, cfg["canvas"]["bg"]["color"])
        else:
            make_video(thumb, wav, mp4, dur)
        wav.unlink(missing_ok=True)
    else:
        say(40, "encode with meme layers" if plan else "encode")
        if plan:
            M.compose(plan, thumb, None, mp4, cfg["canvas"]["bg"]["color"])
        else:
            make_video(thumb, None, mp4, dur)
    say(85, "quality check")
    target = mc["lufs"] + (20 * math.log10(mc["volume"]) if mc["volume"] > 0 else 0)     # volume slider lowers loudness
    q = qc(mp4, total, target, 4.0 if plan and plan.has_meme_audio else 1.0)    # meme sound shifts the loudness
    if not track and not (plan and plan.has_meme_audio):
        q["pass"] = False
        q["note"] = "no music (silent draft, not upload-ready)"
    meta = metadata.build(p, v, track)
    if meta_override:
        for k in ("title", "description", "pinned_comment"):
            if meta_override.get(k) and meta_override[k] != meta[k]:
                meta[k], meta["text_source"] = meta_override[k], "edited"
    caps = {k: render.draw.fill_text(c["text"], render.text_ctx(p, v)) for k, c in cfg["captions"].items() if c["show"]}
    meta.update({
        "puzzle_id": p.id, "source": p.source, "lichess_url": p.url, "game_url": p.game_url, "rating": p.rating,
        "themes": p.themes, "fen": p.fen, "side_to_move": p.side, "solution_uci": p.solution,
        "stockfish": {"best": v.best_uci, "unique": v.unique, "mate_in": v.mate_in, "eval_cp": v.eval_cp,
                      "second_cp": v.second_cp, **prep.get("stockfish", {})},
        "on_screen": {"captions": caps, "arrows": v.threat_arrows},
        "music": ({k: track.get(k) for k in ("title", "artist", "license", "credit", "source_url")} | (clip or {}))
                 if track else None,
        "memes": M.credits(plan), "video_duration": total,
        "video": mp4.name, "thumbnail": thumb.name, "qc": q, "render_s": round(time.time() - t0, 1),
        "render_config": cfg,
    })
    write_metadata_files(out_dir, meta)
    if ledger and q["pass"]:
        if track:
            lib.mark_used(track)
        source.mark_used(p.id, {"video": str(mp4.relative_to(ROOT)), "title": meta["title"],
                                "date": time.strftime("%Y-%m-%d %H:%M"), "music": track.get("title") if track else None})
    say(100, "done")
    return {"ok": True, "id": p.id, "mp4": mp4, "thumb": thumb, "qc": q, "meta": meta, "secs": time.time() - t0}
