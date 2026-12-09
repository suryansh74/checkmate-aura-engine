"""Synthetic beat track for the test (no copyrighted music): kick on every beat, hat on the off-beats,
a rising sweep + big impact on the brilliant move and on the mate."""

import wave

import numpy as np

SR = 44100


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
