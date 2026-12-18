"""
Asset registry: every look/effect/music choice is a named asset in assets/registry.json, so a choice can be
referred to by name ("use night-neon", "track: my-phonk-1") and re-used. status: approved | draft.

Kinds: boards, pieces, badges, effects, backgrounds, captions, packs (style packs = a named bundle of the others), music.
Music tracks hold what the beat sync needs: bpm, first_beat (s into the track), drop (s into the track, optional).
"""

import json
import os
import re
import tempfile
from pathlib import Path

REGISTRY_PATH = Path(os.environ.get("ASSET_REGISTRY", "assets/registry.json"))

SOURCES = {
    "shorts-library": "YouTube Shorts sound library (add in the app)",
    "audio-library": "YouTube Audio Library",
    "cc": "Creative Commons",
    "own": "Own / licensed file",
    "test": "Synthetic test metronome",
}


def _a(id_, name, **kw):
    return {"id": id_, "name": name, "status": "approved", "builtin": True, **kw}


DEFAULT = {
    "boards": [
        _a("classic", "Classic wood", light="#f0d9b5", dark="#b58863", hl=[205, 210, 106]),
        _a("green", "Tournament green", light="#eeeed2", dark="#769656", hl=[246, 246, 105]),
        _a("blue", "Slate blue", light="#dee3e6", dark="#8ca2ad", hl=[170, 215, 235]),
        _a("night", "Night", light="#c9c9d6", dark="#4a4a6a", hl=[120, 200, 255]),
    ],
    "pieces": [
        _a("cburnett", "Classic (cburnett)", css="", credit="Colin M.L. Burnett pieces via python-chess (GPL-3.0+)"),
        _a("cburnett-neon", "Classic + neon glow", css="drop-shadow(0 0 12px rgba(0,255,255,.75))",
           credit="Colin M.L. Burnett pieces via python-chess (GPL-3.0+)"),
    ],
    "badges": [
        _a("classic", "Move-type badges", enabled=True, scale=1.0),
        _a("big", "Big badges", enabled=True, scale=1.45),
        _a("none", "No badges", enabled=False, scale=1.0),
    ],
    "effects": [
        _a("impact", "Impact (ring + flash + zoom)", ring=True, flash=0.5, zoom=1.08, shake=0),
        _a("shake", "Impact + screen shake", ring=True, flash=0.5, zoom=1.08, shake=14),
        _a("subtle", "Subtle (ring + light zoom)", ring=True, flash=0.0, zoom=1.03, shake=0),
        _a("none", "No effects", ring=False, flash=0.0, zoom=1.0, shake=0),
    ],
    "backgrounds": [
        _a("night-purple", "Night purple", bg1="#1b1038", bg2="#0b0618"),
        _a("midnight", "Midnight blue", bg1="#0b132b", bg2="#1c2541"),
        _a("ember", "Ember", bg1="#2b0a0a", bg2="#0d0303"),
        _a("charcoal", "Charcoal", bg1="#2a2a2e", bg2="#0e0e10"),
    ],
    "captions": [
        _a("bold-white", "Bold white", color="#ffffff", stroke="#000000", glow=""),
        _a("neon", "Neon cyan", color="#7ffcff", stroke="#001a1f", glow="0 0 18px #00e5ff"),
        _a("yellow", "Hype yellow", color="#ffd400", stroke="#1a1200", glow=""),
    ],
    "packs": [
        _a("classic-impact", "Classic Impact", boards="classic", pieces="cburnett", badges="classic",
           effects="impact", backgrounds="night-purple", captions="bold-white"),
        _a("night-neon", "Night Neon", boards="night", pieces="cburnett-neon", badges="classic",
           effects="shake", backgrounds="midnight", captions="neon"),
        _a("clean-green", "Clean Green", boards="green", pieces="cburnett", badges="classic",
           effects="subtle", backgrounds="charcoal", captions="yellow"),
    ],
    "music": [
        _a("metronome-144", "Test metronome", artist="synthetic", source="test", bpm=144, first_beat=0.0,
           drop=None, credit="", file=""),
        _a("metronome-128", "Test metronome", artist="synthetic", source="test", bpm=128, first_beat=0.0,
           drop=None, credit="", file=""),
        _a("metronome-160", "Test metronome", artist="synthetic", source="test", bpm=160, first_beat=0.0,
           drop=None, credit="", file=""),
    ],
}

KINDS = list(DEFAULT)


def load() -> dict:
    if not REGISTRY_PATH.exists():
        save(DEFAULT)
        return json.loads(json.dumps(DEFAULT))
    reg = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    for k in KINDS:                          # new built-ins appear automatically after an update
        have = {x["id"] for x in reg.get(k, [])}
        reg.setdefault(k, []).extend(json.loads(json.dumps(x)) for x in DEFAULT[k] if x["id"] not in have)
    return reg


def save(reg: dict) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=REGISTRY_PATH.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(reg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, REGISTRY_PATH)


def get(reg: dict, kind: str, id_: str | None) -> dict:
    items = reg[kind]
    for x in items:
        if x["id"] == id_:
            return x
    return items[0]                           # unknown id -> first item, never crash a render


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "track"


def add_track(data: dict) -> dict:
    """Validate and store a music track (the user types in what they know about it)."""
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("Name is required.")
    try:
        bpm = float(data.get("bpm"))
    except (TypeError, ValueError):
        raise ValueError("BPM must be a number.")
    if not 40 <= bpm <= 260:
        raise ValueError("BPM must be between 40 and 260.")

    def opt(key, label):
        v = data.get(key)
        if v in (None, ""):
            return None
        try:
            f = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{label} must be a number of seconds.")
        if f < 0:
            raise ValueError(f"{label} cannot be negative.")
        return f

    source = data.get("source") or "own"
    if source not in SOURCES:
        raise ValueError("Unknown source.")
    track = {"id": slug(data.get("id") or name), "name": name, "artist": (data.get("artist") or "").strip(),
             "source": source, "bpm": bpm, "first_beat": opt("first_beat", "First beat") or 0.0,
             "drop": opt("drop", "Drop"), "credit": (data.get("credit") or "").strip(),
             "file": (data.get("file") or "").strip(), "status": "approved" if data.get("approved", True) else "draft",
             "builtin": False}
    reg = load()
    reg["music"] = [t for t in reg["music"] if t["id"] != track["id"] or t.get("builtin")]
    if any(t["id"] == track["id"] for t in reg["music"]):
        raise ValueError("That id belongs to a built-in track; choose another name.")
    reg["music"].append(track)
    save(reg)
    return track
