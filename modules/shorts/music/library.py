"""music/library.csv: title,artist,file,license,credit,start_offset,used_count,source_url

- pick(): the least-used track whose file exists (ties: alphabetical), so tracks rotate evenly
- find_section(): start of the most energetic ~15 s (librosa onset + RMS), unless start_offset is set
- render_clip(): cut, normalise to -14 LUFS (ffmpeg loudnorm, two passes), fade out
"""

import csv
import json
import os
import re
from pathlib import Path

from modules.shorts.common import ROOT, run

COLUMNS = ["title", "artist", "file", "license", "credit", "start_offset", "used_count", "source_url"]


def music_dir() -> Path:
    return Path(os.environ.get("AURA_MUSIC_DIR") or ROOT / "music")


def lib_path() -> Path:
    return music_dir() / "library.csv"


def load() -> list[dict]:
    p = lib_path()
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as fh:
        return [dict(r) for r in csv.DictReader(fh)]


def save(rows: list[dict]) -> None:
    p = lib_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in COLUMNS})


def track_path(row: dict) -> Path:
    p = Path(row["file"])
    return p if p.is_absolute() else music_dir() / p


def available(rows: list[dict] | None = None) -> list[dict]:
    rows = load() if rows is None else rows
    return [r for r in rows if r.get("file") and track_path(r).exists()]


def pick(rows: list[dict] | None = None) -> dict | None:
    av = available(rows)
    if not av:
        return None
    return sorted(av, key=lambda r: (int(r.get("used_count") or 0), r.get("title", "").lower()))[0]


def mark_used(track: dict) -> None:
    rows = load()
    for r in rows:
        if r.get("file") == track.get("file"):
            r["used_count"] = str(int(r.get("used_count") or 0) + 1)
    save(rows)


def find_section(path: Path, dur: float = 15.0, offset: str | float | None = None) -> float:
    """Start time (s) of the strongest section: begins on an onset, loud right away, loud for the whole clip."""
    if offset not in (None, ""):
        return float(offset)
    import numpy as np
    import librosa
    y, sr = librosa.load(str(path), sr=22050, mono=True)
    total = len(y) / sr
    if total <= dur + 1:
        return 0.0
    hop = 512
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    rms = rms / (rms.max() + 1e-9)
    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    onsets = librosa.onset.onset_detect(onset_envelope=env, sr=sr, hop_length=hop, units="frames", backtrack=False)
    fps = sr / hop
    n_clip, n_head, n_pre = int(dur * fps), int(2.5 * fps), int(2.0 * fps)
    envn = env / (env.max() + 1e-9)
    best, best_t = -1e9, 0.0
    for f in onsets:
        if f + n_clip >= len(rms):
            break
        whole = rms[f:f + n_clip].mean()
        head = rms[f:f + n_head].mean()
        pre = rms[max(0, f - n_pre):f].mean() if f > 0 else 0.0
        score = whole + 0.8 * head + 0.4 * (head - pre) + 0.2 * envn[f]
        if score > best:
            best, best_t = score, f / fps
    return round(float(best_t), 3)


def render_clip(src: Path, start: float, dur: float, out_wav: Path, lufs: float = -14.0, fade: float = 1.2,
                volume: float = 1.0) -> dict:
    """Two-pass EBU R128 loudnorm to the target, then a fade-out. 48 kHz stereo WAV."""
    base = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(src)]
    ln = f"loudnorm=I={lufs}:TP=-1.5:LRA=11"
    p = run(base + ["-af", ln + ":print_format=json", "-f", "null", "-"])
    m = json.loads(re.findall(r"\{[^{}]*\}", p.stderr)[-1])
    ln2 = (f"{ln}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
           f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    af = f"{ln2},afade=t=in:d=0.02,afade=t=out:st={max(0.0, dur - fade):.3f}:d={fade}"
    if volume != 1.0:                       # studio volume slider: 0..1, applied after loudness normalisation
        af += f",volume={volume:.3f}"
    run(base + ["-af", af, "-ar", "48000", "-ac", "2", str(out_wav)])
    return {"start": start, "duration": dur, "measured_input_lufs": float(m["input_i"])}
