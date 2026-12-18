"""Audio bed for a Short.

Real tracks (registry `file` + a non-negative start_at) are trimmed with ffmpeg so the
drop lands on the climax. Otherwise a synthetic kick/hat bed is written. That bed is
original and only a stand-in until a licensed file is selected.
"""

import subprocess
import wave
from pathlib import Path

import numpy as np

SR = 44100
ROOT = Path(__file__).resolve().parents[2]


def synth(scene: dict, path: str) -> None:
    n = int(scene["duration"] * SR)
    out = np.zeros(n, dtype=np.float64)

    def add(start: float, sig: np.ndarray, gain: float = 1.0):
        i = int(start * SR)
        if i >= n:
            return
        seg = sig[: n - i]
        out[i:i + len(seg)] += gain * seg

    t = np.arange(int(0.30 * SR)) / SR
    kick = np.sin(2 * np.pi * (48 * t + 90 * (1 - np.exp(-t * 35)) / 35)) * np.exp(-t * 11)
    th = np.arange(int(0.06 * SR)) / SR
    rng = np.random.default_rng(1)
    hat = rng.standard_normal(len(th)) * np.exp(-th * 70)
    for bt in [0.0] + scene["beat_times"]:
        add(bt, kick, 0.9)
        add(bt + scene["beat"] / 2, hat, 0.12)
    ti = np.arange(int(1.2 * SR)) / SR
    impact = np.sin(2 * np.pi * 42 * ti) * np.exp(-ti * 3.2) + 0.5 * rng.standard_normal(len(ti)) * np.exp(-ti * 9)
    for it in scene["impacts"]:
        add(it, impact, 0.9)
        tr = np.arange(int(0.4 * SR)) / SR
        riser = rng.standard_normal(len(tr)) * (tr / 0.4) ** 2 * 0.25
        add(max(0.0, it - 0.4), riser, 1.0)
    out = out / max(1e-9, np.abs(out).max()) * 0.7
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((out * 32767).astype(np.int16).tobytes())


def resolve_file(scene: dict) -> Path | None:
    music = scene.get("music") or {}
    raw = (music.get("file") or "").strip()
    if not raw or music.get("source") == "test" or music.get("start_at") is None:
        return None
    for cand in (Path(raw), ROOT / raw):
        if cand.is_file():
            return cand
    return None


def prepare(scene: dict, path: str) -> str:
    """Write a wav that lines up with the scene. Returns 'file' or 'synth'."""
    src = resolve_file(scene)
    if src is None:
        synth(scene, path)
        return "synth"
    dur = float(scene["duration"]) + 0.2
    start = max(0.0, float(scene["music"]["start_at"]))
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}",
           "-i", str(src), "-ac", "2", "-ar", str(SR), "-c:a", "pcm_s16le", path]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not Path(path).is_file():
        raise RuntimeError(f"Could not trim music: {proc.stderr[-400:]}")
    return "file"
