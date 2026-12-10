"""Shared render-config schema for every Shorts style (style 3 puzzle now; styles 2 and 1 reuse the same blocks).

A config is a plain JSON-able dict. Blocks every style can use:
    canvas (background, frame, watermark)   board (colours, coordinates, border, flip)   pieces (set, scale)
    arrows (colour, opacity, thickness, per-arrow overrides)   markers (badges on squares)
    captions (text/font/size/colour/position/stroke/shadow/show per caption)   music   duration
Style-specific blocks (e.g. style 2 move list, style 1 beat drops) are added later as extra top-level keys;
normalize() keeps unknown keys, so old presets keep loading.

normalize(cfg) always returns a complete, validated config (missing keys filled from DEFAULT_CONFIG, bad colours /
numbers / names replaced by the default). Presets live in presets/<name>.json.
"""

import copy
import json
import re
from pathlib import Path

from modules.shorts.common import ROOT

PRESETS_DIR = ROOT / "presets"
FONTS_DIR = ROOT / "assets" / "fonts"
PIECES_DIR = ROOT / "assets" / "pieces"
PIECE_NAMES = [c + p for c in "wb" for p in "KQRBNP"]

DEFAULT_CONFIG: dict = {
    "version": 1,
    "duration": 15.0,
    "canvas": {
        "bg": {"mode": "solid", "color": "#050a12", "color2": "#16294a"},     # mode: solid | gradient (top -> bottom)
        "frame": {"show": True, "color": "#cda848", "bracket_color": "#d4ae43", "inner_color": "#3a382e"},
        "watermark": {"show": True, "text": "Checkmate Aura", "color": "#e8e8ee", "size": 30, "x": 40, "y": 90},
    },
    "board": {"light": "#ebdfc3", "dark": "#2b5587", "coords": True, "flip": "auto",   # flip: auto | white | black
              "border": {"width": 0, "color": "#cda848"}},
    "pieces": {"set": "cburnett", "scale": 1.0},
    "arrows": {"show": True, "color": "#f03c32", "opacity": 0.9, "thickness": 1.0,
               "solution": {"show": False, "color": "#28d4b4"},      # also draw the first solution move
               "per": {}},                                          # {"e4f2": {"show": false, "color": "#ffffff"}}
    "markers": [],     # [{"square": "e4" | "$to" | "$from", "icon": "brilliant", "color": null, "size": 46, "text": ""}]
    "captions": {
        # text variables: {SIDE} {side} {Side} {main} {threat} {rating} {mate_in} {id}
        "hook1": {"show": True, "text": "{SIDE} TO MOVE", "font": "Poppins-Black", "size": 78, "color": "#faca4c",
                  "y": 281, "stroke": 0, "stroke_color": "#000000", "shadow": True},
        "hook2": {"show": True, "text": "CAN YOU FIND IT?", "font": "Poppins-Black", "size": 78, "color": "#28d4b4",
                  "y": 363, "stroke": 0, "stroke_color": "#000000", "shadow": True},
        "info1": {"show": True, "text": "{threat}", "font": "Poppins-Black", "size": 54, "color": "#28d4b4",
                  "y": 1474, "stroke": 0, "stroke_color": "#000000", "shadow": True},
        "info2": {"show": True, "text": "{main}", "font": "Poppins-Black", "size": 54, "color": "#faca4c",
                  "y": 1557, "y_solo": 1515, "stroke": 0, "stroke_color": "#000000", "shadow": True},
        "cta": {"show": False, "text": "FOLLOW FOR MORE PUZZLES", "font": "Poppins-SemiBold", "size": 44,
                "color": "#ffffff", "y": 1730, "stroke": 0, "stroke_color": "#000000", "shadow": True},
    },
    "music": {"track": "auto", "start": None, "volume": 1.0, "lufs": -14.0, "fade": 1.2},   # track: auto | none | file
    # Meme layers (generic - any style's builder can read this list; see modules/shorts/meme.py). Each item is MEME_LAYER.
    "memes": [],
}

MEME_MODES = {"overlay": "Overlay box on the board", "cut_before": "Full-screen cut before the board",
              "cut_after": "Full-screen cut after the board"}
MEME_LAYER = {
    "meme": "",                 # library id (assets/memes/<id>)
    "show": True,
    "mode": "overlay",          # overlay | cut_before | cut_after  (cuts add their length to the video; "duration" is the board part)
    "x": 0.5, "y": 0.5, "w": 0.7,   # overlay: centre and width as fractions of the 1080x1920 canvas
    "start": 0.0,               # overlay: seconds after the board starts (cuts ignore it)
    "duration": None,           # seconds shown; None = the rest of the clip
    "clip_start": 0.0,          # skip this many seconds at the start of the clip
    "loop": False,
    "audio": True, "volume": 1.0, "duck": 0.25,        # duck = music level (0-1) while the meme's own sound plays; 1 = no ducking
    "chroma": {"on": None, "color": None, "similarity": 0.3, "blend": 0.1},   # on/color None = use the library entry's setting
}
MAX_MEME_LAYERS = 6

BOARD_THEMES = {   # id: (label, light, dark)
    "blue": ("Blue (default)", "#ebdfc3", "#2b5587"),
    "green": ("Tournament green", "#eeeed2", "#769656"),
    "brown": ("Classic brown", "#f0d9b5", "#b58863"),
    "ice": ("Ice", "#dee3e6", "#8ca2ad"),
    "purple": ("Purple", "#efefef", "#8877b7"),
    "midnight": ("Midnight", "#9aa7b8", "#2a3a4f"),
    "coral": ("Coral", "#f3e0cf", "#c96a56"),
    "emerald": ("Emerald", "#cfe8d8", "#1f6f55"),
    "mono": ("Black & white", "#e6e6e6", "#444444"),
}

# icon id: (label, badge text, colour)
MARKER_ICONS = {
    "brilliant": ("Brilliant !!", "!!", "#1baca6"), "great": ("Great !", "!", "#5c8bb0"),
    "interesting": ("Interesting !?", "!?", "#a8a8a8"), "dubious": ("Dubious ?!", "?!", "#e8a33c"),
    "mistake": ("Mistake ?", "?", "#e8a33c"), "blunder": ("Blunder ??", "??", "#d83a3a"),
    "check": ("Check +", "+", "#f0b429"), "mate": ("Mate #", "#", "#d83a3a"), "custom": ("Custom text", "", "#ffffff"),
}

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k not in ("per",):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def fonts() -> list[dict]:
    """Every .ttf/.otf in assets/fonts (drop your own there). id = file name without extension."""
    return [{"id": p.stem, "label": p.stem.replace("-", " ")} for p in sorted(FONTS_DIR.glob("*"))
            if p.suffix.lower() in (".ttf", ".otf")]


def font_path(font_id: str) -> Path:
    for p in FONTS_DIR.glob("*"):
        if p.stem == font_id and p.suffix.lower() in (".ttf", ".otf"):
            return p
    return FONTS_DIR / "Poppins-Black.ttf"


def piece_sets() -> list[dict]:
    """Every folder in assets/pieces that has the 12 piece images (wK.svg|png ... bP). id = folder name."""
    out = []
    for d in sorted(PIECES_DIR.iterdir() if PIECES_DIR.exists() else []):
        if d.is_dir() and all((d / f"{n}.png").exists() or (d / f"{n}.svg").exists() for n in PIECE_NAMES):
            m = {}
            if (d / "manifest.json").exists():
                try:
                    m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
                except ValueError:
                    pass
            out.append({"id": d.name, "author": m.get("author", ""), "license": m.get("license", "unknown (your own set)"),
                        "commercial_ok": m.get("commercial_ok", None)})
    return out


def _col(v, default: str) -> str:
    return v.lower() if isinstance(v, str) and _HEX.match(v) else default


def _num(v, lo, hi, default):
    try:
        return min(hi, max(lo, float(v)))
    except (TypeError, ValueError):
        return default


def _bool(v, default):
    return v if isinstance(v, bool) else default


def normalize(cfg: dict | None) -> dict:
    """Merge with the defaults and sanitise every field."""
    c = _deep_merge(DEFAULT_CONFIG, cfg or {})
    D = DEFAULT_CONFIG
    c["duration"] = _num(c["duration"], 3, 60, D["duration"])
    bg = c["canvas"]["bg"]
    bg["mode"] = bg["mode"] if bg["mode"] in ("solid", "gradient") else "solid"
    for k in ("color", "color2"):
        bg[k] = _col(bg[k], D["canvas"]["bg"][k])
    fr = c["canvas"]["frame"]
    fr["show"] = _bool(fr["show"], True)
    for k in ("color", "bracket_color", "inner_color"):
        fr[k] = _col(fr[k], D["canvas"]["frame"][k])
    wm = c["canvas"]["watermark"]
    wm["show"] = _bool(wm["show"], True)
    wm["text"] = str(wm["text"])[:60]
    wm["color"] = _col(wm["color"], D["canvas"]["watermark"]["color"])
    wm["size"] = int(_num(wm["size"], 10, 120, 30))
    wm["x"], wm["y"] = int(_num(wm["x"], 0, 1080, 40)), int(_num(wm["y"], 0, 1920, 90))
    b = c["board"]
    b["light"], b["dark"] = _col(b["light"], D["board"]["light"]), _col(b["dark"], D["board"]["dark"])
    b["coords"] = _bool(b["coords"], True)
    b["flip"] = b["flip"] if b["flip"] in ("auto", "white", "black") else "auto"
    b["border"]["width"] = int(_num(b["border"]["width"], 0, 60, 0))
    b["border"]["color"] = _col(b["border"]["color"], D["board"]["border"]["color"])
    ids = {s["id"] for s in piece_sets()}
    c["pieces"]["set"] = c["pieces"]["set"] if c["pieces"]["set"] in ids else "cburnett"
    c["pieces"]["scale"] = _num(c["pieces"]["scale"], 0.6, 1.2, 1.0)
    a = c["arrows"]
    a["show"] = _bool(a["show"], True)
    a["color"] = _col(a["color"], D["arrows"]["color"])
    a["opacity"] = _num(a["opacity"], 0.1, 1.0, 0.9)
    a["thickness"] = _num(a["thickness"], 0.3, 2.5, 1.0)
    a["solution"]["show"] = _bool(a["solution"]["show"], False)
    a["solution"]["color"] = _col(a["solution"]["color"], D["arrows"]["solution"]["color"])
    per = {}
    for k, v in (a.get("per") or {}).items():
        if isinstance(v, dict):
            per[str(k)] = {"show": _bool(v.get("show", True), True),
                           "color": _col(v.get("color"), "") or None}
    a["per"] = per
    mk = []
    for m in (c.get("markers") or [])[:16]:
        if not isinstance(m, dict):
            continue
        icon = m.get("icon") if m.get("icon") in MARKER_ICONS else "brilliant"
        sq = str(m.get("square", "$to"))
        if not (sq in ("$to", "$from") or re.fullmatch(r"[a-h][1-8]", sq)):
            continue
        mk.append({"square": sq, "icon": icon, "color": _col(m.get("color"), "") or None,
                   "size": int(_num(m.get("size"), 20, 90, 56)), "text": str(m.get("text", ""))[:3]})
    c["markers"] = mk
    font_ids = {f["id"] for f in fonts()}
    for name, cap in c["captions"].items():
        d = D["captions"].get(name, D["captions"]["cta"])
        cap["show"] = _bool(cap.get("show"), d["show"])
        cap["text"] = str(cap.get("text", ""))[:120]
        cap["font"] = cap["font"] if cap.get("font") in font_ids else d["font"]
        cap["size"] = int(_num(cap.get("size"), 20, 200, d["size"]))
        cap["color"] = _col(cap.get("color"), d["color"])
        cap["y"] = int(_num(cap.get("y"), 0, 1920, d["y"]))
        if "y_solo" in cap or "y_solo" in d:
            cap["y_solo"] = int(_num(cap.get("y_solo"), 0, 1920, d.get("y_solo", cap["y"])))
        cap["stroke"] = int(_num(cap.get("stroke"), 0, 20, 0))
        cap["stroke_color"] = _col(cap.get("stroke_color"), "#000000")
        cap["shadow"] = _bool(cap.get("shadow"), True)
    mu = c["music"]
    mu["track"] = str(mu.get("track") or "auto")
    mu["start"] = None if mu.get("start") in (None, "") else _num(mu["start"], 0, 3600, None)
    mu["volume"] = _num(mu["volume"], 0.0, 1.0, 1.0)
    mu["lufs"] = _num(mu["lufs"], -30, -6, -14.0)
    mu["fade"] = _num(mu["fade"], 0, 5, 1.2)
    c["memes"] = [m for m in (_meme_layer(x) for x in (c.get("memes") or [])[:MAX_MEME_LAYERS]) if m]
    return c


def _meme_layer(m) -> dict | None:
    if not isinstance(m, dict):
        return None
    D = MEME_LAYER
    i = str(m.get("meme", ""))
    if not re.fullmatch(r"[a-z0-9][a-z0-9_\-]{0,47}", i):
        return None
    ch = m.get("chroma") if isinstance(m.get("chroma"), dict) else {}
    on = ch.get("on")
    return {"meme": i, "show": _bool(m.get("show"), True),
            "mode": m.get("mode") if m.get("mode") in MEME_MODES else "overlay",
            "x": _num(m.get("x"), 0, 1, D["x"]), "y": _num(m.get("y"), 0, 1, D["y"]), "w": _num(m.get("w"), 0.05, 1.0, D["w"]),
            "start": _num(m.get("start"), 0, 600, 0.0),
            "duration": None if m.get("duration") in (None, "") else _num(m.get("duration"), 0.2, 120, None),
            "clip_start": _num(m.get("clip_start"), 0, 600, 0.0), "loop": _bool(m.get("loop"), False),
            "audio": _bool(m.get("audio"), True), "volume": _num(m.get("volume"), 0, 2, 1.0), "duck": _num(m.get("duck"), 0, 1, 0.25),
            "chroma": {"on": on if isinstance(on, bool) else None, "color": _col(ch.get("color"), "") or None,
                       "similarity": _num(ch.get("similarity"), 0.01, 1, 0.3), "blend": _num(ch.get("blend"), 0, 1, 0.1)}}


# ---- presets -------------------------------------------------------------------------------------------------

def preset_name(name: str) -> str:
    n = re.sub(r"[^A-Za-z0-9_\-]+", "_", str(name)).strip("_")[:40]
    if not n:
        raise ValueError("preset name needs letters or digits")
    return n


def list_presets() -> list[str]:
    return sorted(p.stem for p in PRESETS_DIR.glob("*.json")) if PRESETS_DIR.exists() else []


def load_preset(name: str) -> dict:
    p = PRESETS_DIR / f"{preset_name(name)}.json"
    if not p.exists():
        raise FileNotFoundError(f"preset '{name}' not found in {PRESETS_DIR} (have: {', '.join(list_presets()) or 'none'})")
    return normalize(json.loads(p.read_text(encoding="utf-8")))


def save_preset(name: str, cfg: dict) -> str:
    n = preset_name(name)
    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    (PRESETS_DIR / f"{n}.json").write_text(json.dumps(normalize(cfg), indent=1, ensure_ascii=False), encoding="utf-8")
    return n


def delete_preset(name: str) -> None:
    n = preset_name(name)
    if n == "default":
        raise ValueError("the 'default' preset cannot be deleted (save over it instead)")
    (PRESETS_DIR / f"{n}.json").unlink(missing_ok=True)
