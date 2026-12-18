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
        _a("ember", "Ember night", light="#5c2a24", dark="#14080c", hl=[255, 150, 48]),
        _a("void", "Void", light="#2c2558", dark="#100c22", hl=[150, 110, 255]),
        _a("ice", "Ice contrast", light="#e9f7ff", dark="#16324f", hl=[130, 230, 255]),
    ],
    "pieces": [
        _a("cburnett", "Classic (cburnett)", css="", credit="Colin M.L. Burnett pieces via python-chess (GPL-3.0+)"),
        _a("cburnett-neon", "Classic + neon glow", css="drop-shadow(0 0 12px rgba(0,255,255,.75))",
           credit="Colin M.L. Burnett pieces via python-chess (GPL-3.0+)"),
        _a("cburnett-ember", "Ember glow", css="drop-shadow(0 10px 8px rgba(0,0,0,.55)) drop-shadow(0 0 12px rgba(255,120,30,.9))",
           credit="Colin M.L. Burnett pieces via python-chess (GPL-3.0+)"),
        _a("cburnett-void", "Void glow", css="drop-shadow(0 10px 8px rgba(0,0,0,.55)) drop-shadow(0 0 14px rgba(120,230,255,.85))",
           credit="Colin M.L. Burnett pieces via python-chess (GPL-3.0+)"),
        _a("cburnett-ice", "Ice glow", css="drop-shadow(0 8px 6px rgba(0,0,0,.5)) drop-shadow(0 0 10px rgba(190,240,255,.95))",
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
        _a("none", "No effects", ring=False, flash=0.0, zoom=1.0, shake=0, particles=0, blur=0, beat=0),
        _a("phonk-punch", "Phonk punch", ring=True, flash=0.4, zoom=1.2, shake=24, particles=1.0, blur=5,
           beat=0.55, accent="#ffb020", vignette=0.66, grain=0.14),
        _a("void-punch", "Void punch", ring=True, flash=0.38, zoom=1.16, shake=16, particles=0.85, blur=4,
           beat=0.4, accent="#7af6ff", vignette=0.72, grain=0.1),
        _a("ice-strike", "Ice strike", ring=True, flash=0.34, zoom=1.12, shake=10, particles=0.65, blur=2.5,
           beat=0.28, accent="#eaf8ff", vignette=0.5, grain=0.05),
    ],
    "backgrounds": [
        _a("night-purple", "Night purple", bg1="#1b1038", bg2="#0b0618"),
        _a("midnight", "Midnight blue", bg1="#0b132b", bg2="#1c2541"),
        _a("ember", "Ember", bg1="#2b0a0a", bg2="#0d0303"),
        _a("charcoal", "Charcoal", bg1="#2a2a2e", bg2="#0e0e10"),
        _a("magma", "Magma", bg1="#1a0608", bg2="#050203", glow="#ff4a18"),
        _a("void", "Void", bg1="#07061a", bg2="#03020c", glow="#6c4bff"),
        _a("frost", "Frost", bg1="#071018", bg2="#03070c", glow="#7fd4ff"),
    ],
    "captions": [
        _a("bold-white", "Bold white", color="#ffffff", stroke="#000000", glow=""),
        _a("neon", "Neon cyan", color="#7ffcff", stroke="#001a1f", glow="0 0 18px #00e5ff"),
        _a("yellow", "Hype yellow", color="#ffd400", stroke="#1a1200", glow=""),
        _a("impact-gold", "Impact gold", color="#ffe14a", stroke="#1a0c00", glow="0 0 22px #ff8a00"),
        _a("ice-white", "Ice white", color="#f4fbff", stroke="#041018", glow="0 0 16px #9ad8ff"),
    ],
    "packs": [
        _a("classic-impact", "Classic Impact", boards="classic", pieces="cburnett", badges="classic",
           effects="impact", backgrounds="night-purple", captions="bold-white"),
        _a("night-neon", "Night Neon", boards="night", pieces="cburnett-neon", badges="classic",
           effects="shake", backgrounds="midnight", captions="neon"),
        _a("clean-green", "Clean Green", boards="green", pieces="cburnett", badges="classic",
           effects="subtle", backgrounds="charcoal", captions="yellow"),
        _a("phonk-ember", "Phonk Ember", boards="ember", pieces="cburnett-ember", badges="big",
           effects="phonk-punch", backgrounds="magma", captions="impact-gold"),
        _a("void-neon", "Void Neon", boards="void", pieces="cburnett-void", badges="big",
           effects="void-punch", backgrounds="void", captions="neon"),
        _a("ice-strike", "Ice Strike", boards="ice", pieces="cburnett-ice", badges="big",
           effects="ice-strike", backgrounds="frost", captions="ice-white"),
    ],
    "music": [
        _a("metronome-144", "Test metronome", artist="synthetic", source="test", bpm=144, first_beat=0.0,
           drop=None, credit="", file="", energy="mid"),
        _a("metronome-128", "Test metronome", artist="synthetic", source="test", bpm=128, first_beat=0.0,
           drop=None, credit="", file="", energy="low"),
        _a("metronome-160", "Test metronome", artist="synthetic", source="test", bpm=160, first_beat=0.0,
           drop=None, credit="", file="", energy="high"),
        _a("aura-phonk-140", "Aura phonk 140", artist="Checkmate Aura Engine", source="own", bpm=140,
           first_beat=0.0, drop=12.0, energy="high", file="assets/music/aura-phonk-140.wav",
           credit="Original phonk-inspired bed synthesized by scripts/make_demo_track.py. "
                  "Replace with a track you have rights to before publishing."),
        _a("aura-rage-160", "Aura rage 160", artist="Checkmate Aura Engine", source="own", bpm=160,
           first_beat=0.0, drop=9.0, energy="high", file="assets/music/aura-rage-160.wav",
           credit="Original aggressive bed synthesized by scripts/make_demo_track.py. "
                  "Replace with a track you have rights to before publishing."),
        _a("your-licensed-phonk", "Your licensed phonk", artist="", source="own", bpm=146, first_beat=0.0,
           drop=11.0, energy="high", file="",
           credit="Put a royalty-free or licensed file path in this entry (assets/registry.json)."),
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
    energy = (data.get("energy") or "mid").strip().lower()
    if energy not in ("low", "mid", "high"):
        energy = "mid"
    track = {"id": slug(data.get("id") or name), "name": name, "artist": (data.get("artist") or "").strip(),
             "source": source, "bpm": bpm, "first_beat": opt("first_beat", "First beat") or 0.0,
             "drop": opt("drop", "Drop"), "credit": (data.get("credit") or "").strip(),
             "file": (data.get("file") or "").strip(), "energy": energy,
             "status": "approved" if data.get("approved", True) else "draft",
             "builtin": False}
    reg = load()
    reg["music"] = [t for t in reg["music"] if t["id"] != track["id"] or t.get("builtin")]
    if any(t["id"] == track["id"] for t in reg["music"]):
        raise ValueError("That id belongs to a built-in track; choose another name.")
    reg["music"].append(track)
    save(reg)
    return track
