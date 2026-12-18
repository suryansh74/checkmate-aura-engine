"""Optional librosa beat scan. The registry BPM / drop fields are used when this is not installed."""

from pathlib import Path


def detect(path: str) -> dict:
    """Return bpm, first_beat (seconds) and a drop estimate (loudest moment after the first 15%)."""
    try:
        import librosa
        import numpy as np
    except ImportError as e:
        raise RuntimeError(
            "librosa is not installed. The pipeline does not need it when assets/registry.json "
            "already has bpm, first_beat and drop. To scan a file: pip install -r requirements-audio.txt"
        ) from e
    audio_path = Path(path)
    if not audio_path.is_file():
        raise FileNotFoundError(path)
    samples, sr = librosa.load(str(audio_path), sr=22050, mono=True)
    tempo, frames = librosa.beat.beat_track(y=samples, sr=sr)
    bpm = float(np.atleast_1d(tempo)[0])
    times = librosa.frames_to_time(frames, sr=sr)
    first = float(times[0]) if len(times) else 0.0
    hop = 512
    rms = librosa.feature.rms(y=samples, hop_length=hop)[0]
    start = int(len(rms) * 0.15)
    idx = start + int(np.argmax(rms[start:] or rms))
    drop = float(librosa.frames_to_time(idx, sr=sr, hop_length=hop))
    return {"bpm": round(bpm, 2), "first_beat": round(first, 3), "drop": round(drop, 3), "file": str(audio_path)}
