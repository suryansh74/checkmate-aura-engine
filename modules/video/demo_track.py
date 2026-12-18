"""Original phonk-inspired beds. Generated locally so a Short can render with no licensed audio.

Replace the files (or point the registry at your own) before publishing.
"""

import wave
from pathlib import Path

import numpy as np

SR = 44100
ROOT = Path(__file__).resolve().parents[2]
TRACKS = (
    {"file": "assets/music/aura-phonk-140.wav", "bpm": 140, "drop": 12.0, "seconds": 36},
    {"file": "assets/music/aura-rage-160.wav", "bpm": 160, "drop": 9.0, "seconds": 32},
)


def _kick() -> np.ndarray:
    n = int(0.25 * SR)
    t = np.arange(n) / SR
    freq = 150 * np.exp(-t * 26) + 46
    phase = 2 * np.pi * np.cumsum(freq) / SR
    return np.sin(phase) * np.exp(-t * 9)


def _hat(seed: int) -> np.ndarray:
    n = int(0.045 * SR)
    rng = np.random.default_rng(seed)
    t = np.arange(n) / SR
    return rng.standard_normal(n) * np.exp(-t * 70)


def _clap(seed: int) -> np.ndarray:
    n = int(0.16 * SR)
    rng = np.random.default_rng(seed)
    t = np.arange(n) / SR
    burst = rng.standard_normal(n) * np.exp(-t * 16)
    out = burst.copy()
    for delay, gain in ((int(0.011 * SR), 0.55), (int(0.022 * SR), 0.28)):
        out[delay:] += burst[:-delay] * gain
    return out * 0.7


def _add(buf: np.ndarray, start: int, sig: np.ndarray, gain: float) -> None:
    if start >= len(buf):
        return
    seg = sig[: len(buf) - start]
    buf[start:start + len(seg)] += gain * seg


def render_bed(bpm: float, drop: float, seconds: float, seed: int = 7) -> np.ndarray:
    n = int(seconds * SR)
    out = np.zeros(n, dtype=np.float64)
    beat = 60.0 / bpm
    hat, clap, kick = _hat(seed), _clap(seed + 3), _kick()
    bass_freq = 55 if bpm < 150 else 49
    # One bass pulse per beat, ducked by the kick.
    pulse_n = int(beat * 0.85 * SR)
    t = np.arange(pulse_n) / SR
    bass = np.tanh(2.4 * (np.sin(2 * np.pi * bass_freq * t) + 0.45 * np.sin(2 * np.pi * bass_freq * 2 * t)))
    bass *= np.exp(-t * 2.2)
    i = 0
    while i * beat < seconds:
        at = i * beat
        sample = int(at * SR)
        after = at >= drop - 1e-6
        _add(out, sample, kick, 0.95 if after else 0.45)
        _add(out, sample + int(beat * 0.5 * SR), hat, 0.16 if after else 0.07)
        if i % 2 == 1:
            _add(out, sample, clap, 0.55 if after else 0.12)
        _add(out, sample, bass, 0.55 if after else 0.16)
        i += 1
    # Noise riser into the drop.
    rise_n = int(1.6 * SR)
    rng = np.random.default_rng(seed + 9)
    rise_t = np.arange(rise_n) / SR
    rise = rng.standard_normal(rise_n) * (rise_t / 1.6) ** 2 * 0.22
    _add(out, int((drop - 1.6) * SR), rise, 1.0)
    # Short impact on the drop.
    imp_t = np.arange(int(0.4 * SR)) / SR
    impact = np.sin(2 * np.pi * 48 * imp_t) * np.exp(-imp_t * 6)
    _add(out, int(drop * SR), impact, 0.8)
    peak = np.max(np.abs(out)) or 1.0
    return out / peak * 0.72


def write_wav(path: Path, samples: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SR)
        handle.writeframes((samples * 32767).astype(np.int16).tobytes())


def ensure_demo_tracks(force: bool = False) -> list[Path]:
    written = []
    for spec in TRACKS:
        path = ROOT / spec["file"]
        if path.is_file() and not force:
            written.append(path)
            continue
        samples = render_bed(spec["bpm"], spec["drop"], spec["seconds"], seed=int(spec["bpm"]))
        write_wav(path, samples)
        written.append(path)
    return written
