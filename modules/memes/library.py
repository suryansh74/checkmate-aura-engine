"""Meme library: a dataset of short video clips on disk, used by the Shorts builders (styles 3 now; 2 and 1 later).

    assets/memes/<id>/clip.mp4    normalised: 1080 wide, 30 fps, h264 + aac (-16 LUFS), no audio track if the source had none
    assets/memes/<id>/thumb.jpg   320 px wide thumbnail
    assets/memes/<id>/meta.json   name, tags, source_url, trim (start/end in the SOURCE), duration, has_audio, use_as hints,
                                  chroma (green-screen default: on + key colour), license/rights note, added

Override the folder with AURA_MEMES_DIR (tests do). Only use clips you have the rights to (see README).
"""

import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from modules.shorts.common import ROOT, probe, run, slug

USE_AS = ["reaction", "intro", "outro", "brilliant", "blunder", "mate", "other"]
MAX_SECONDS = 120.0
CLIP, THUMB, META = "clip.mp4", "thumb.jpg", "meta.json"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,47}$")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def memes_dir() -> Path:
    return Path(os.environ.get("AURA_MEMES_DIR") or ROOT / "assets" / "memes")


def valid_id(i) -> bool:
    return isinstance(i, str) and bool(ID_RE.match(i))


def folder(i: str) -> Path:
    if not valid_id(i):
        raise ValueError(f"bad meme id {i!r}")
    return memes_dir() / i


def clip_path(i: str) -> Path:
    return folder(i) / CLIP


def get(i: str) -> dict:
    p = folder(i) / META
    if not p.exists():
        raise FileNotFoundError(f"meme '{i}' not found in {memes_dir()}")
    return json.loads(p.read_text(encoding="utf-8"))


def _tags(v) -> list[str]:
    items = v.split(",") if isinstance(v, str) else (v or [])
    out = []
    for t in items:
        t = re.sub(r"\s+", " ", str(t).strip().lower())[:30]
        if t and t not in out:
            out.append(t)
    return out[:20]


def _chroma(v) -> dict:
    v = v if isinstance(v, dict) else {}
    return {"on": bool(v.get("on", False)), "color": v["color"].lower() if isinstance(v.get("color"), str) and _HEX.match(v["color"]) else "#00ff00"}


def list_memes(q: str = "", tag: str = "", use_as: str = "") -> list[dict]:
    out = []
    for p in memes_dir().glob("*/" + META) if memes_dir().exists() else []:
        try:
            m = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        hay = " ".join([m.get("name", ""), " ".join(m.get("tags", [])), m.get("source_url", ""), m.get("notes", "")]).lower()
        if q and not all(w in hay for w in q.lower().split()):
            continue
        if tag and tag.lower() not in m.get("tags", []):
            continue
        if use_as and use_as not in m.get("use_as", []):
            continue
        out.append(m)
    return sorted(out, key=lambda m: m.get("added", ""), reverse=True)


def all_tags() -> list[str]:
    return sorted({t for m in list_memes() for t in m.get("tags", [])})


def new_id(name: str) -> str:
    return (slug(name)[:36].strip("_") or "meme").replace("_", "-") + "-" + uuid.uuid4().hex[:4]


def normalize_clip(src: Path, dst: Path, start: float = 0.0, end: float | None = None) -> dict:
    """Trim src to [start, end] and write dst as 1080-wide 30 fps h264 + aac. Returns the probe facts."""
    info = probe(src)
    total = float(info["format"].get("duration") or 0)
    has_audio = any(s.get("codec_type") == "audio" for s in info["streams"])
    if not any(s.get("codec_type") == "video" for s in info["streams"]):
        raise ValueError("no video stream in that file")
    start = max(0.0, float(start or 0))
    end = total if end in (None, "", 0) else min(float(end), total or float(end))
    dur = end - start
    if dur < 0.3:
        raise ValueError(f"trim is too short ({dur:.1f}s): start {start}, end {end}, clip length {total:.1f}s")
    if dur > MAX_SECONDS:
        raise ValueError(f"clip is {dur:.0f}s; trim it to at most {MAX_SECONDS:.0f}s (memes are short)")
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(src),
           "-vf", "scale=1080:-2:flags=lanczos,fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "20"]
    if has_audio:
        cmd += ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2"]
    else:
        cmd += ["-an"]
    run(cmd + ["-movflags", "+faststart", str(dst)])
    o = probe(dst)
    v = next(s for s in o["streams"] if s.get("codec_type") == "video")
    return {"duration": round(float(o["format"]["duration"]), 3), "width": v["width"], "height": v["height"], "has_audio": has_audio}


def make_thumb(clip: Path, dst: Path, dur: float) -> None:
    run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-ss", f"{min(1.0, dur / 3):.2f}", "-i", str(clip), "-frames:v", "1",
         "-vf", "scale=320:-2", "-q:v", "4", str(dst)])


def add_clip(src: Path, *, name: str = "", tags=None, source_url: str = "", source_title: str = "", start: float = 0.0,
             end: float | None = None, source_trim: tuple[float, float | None] | None = None, use_as=None, chroma=None,
             notes: str = "", license: str = "") -> dict:
    """Normalise src (trimmed to start..end) into a new library entry. source_trim = the range already cut from the
    original video by the downloader (kept in meta.trim so the entry says which part of the source it is)."""
    name = (name or source_title or Path(src).stem or "meme").strip()[:80]
    mid = new_id(name)
    root = memes_dir()
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f".tmp-{mid}"
    tmp.mkdir()
    try:
        facts = normalize_clip(Path(src), tmp / CLIP, start, end)
        make_thumb(tmp / CLIP, tmp / THUMB, facts["duration"])
        s0, s1 = source_trim if source_trim else (start or 0.0, end)
        meta = {"id": mid, "name": name, "tags": _tags(tags), "source_url": source_url.strip()[:500], "source_title": source_title[:200],
                "trim": {"start": float(s0 or 0), "end": None if s1 in (None, "", 0) else float(s1)},
                **facts, "use_as": [u for u in (use_as or []) if u in USE_AS], "chroma": _chroma(chroma),
                "notes": notes[:500], "license": license[:200] or "unverified - you must have the rights (see README)",
                "added": time.strftime("%Y-%m-%dT%H:%M:%S"), "file": CLIP, "thumb": THUMB}
        (tmp / META).write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.rename(root / mid)
        return meta
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def update(i: str, patch: dict) -> dict:
    m = get(i)
    if "name" in patch and str(patch["name"]).strip():
        m["name"] = str(patch["name"]).strip()[:80]
    if "tags" in patch:
        m["tags"] = _tags(patch["tags"])
    if "use_as" in patch:
        m["use_as"] = [u for u in patch["use_as"] if u in USE_AS]
    if "chroma" in patch:
        m["chroma"] = _chroma(patch["chroma"])
    for k, n in (("notes", 500), ("source_url", 500), ("license", 200)):
        if k in patch:
            m[k] = str(patch[k])[:n]
    (folder(i) / META).write_text(json.dumps(m, indent=1, ensure_ascii=False), encoding="utf-8")
    return m


def retrim(i: str, start: float, end: float | None) -> dict:
    """Cut the stored clip again (times relative to the CURRENT clip); meta.trim keeps pointing at the source."""
    m = get(i)
    d = folder(i)
    tmp = d / "_retrim.mp4"
    try:
        facts = normalize_clip(d / CLIP, tmp, start, end)
        tmp.replace(d / CLIP)
    finally:
        tmp.unlink(missing_ok=True)
    make_thumb(d / CLIP, d / THUMB, facts["duration"])
    s0 = m.get("trim", {}).get("start", 0.0) + max(0.0, float(start or 0))
    m["trim"] = {"start": s0, "end": s0 + facts["duration"]}
    m.update(facts)
    (d / META).write_text(json.dumps(m, indent=1, ensure_ascii=False), encoding="utf-8")
    return m


def delete(i: str) -> None:
    d = folder(i)
    if d.exists():
        shutil.rmtree(d)
