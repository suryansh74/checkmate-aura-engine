"""Drawing primitives shared by every Shorts style (Pillow, 1080x1920): background, frame, board, pieces, arrows,
square badges and captions. All colours/fonts/sets come from a normalised render config (modules/shorts/config.py),
so the studio preview and the final video are produced by exactly the same code."""

import math
from functools import lru_cache
from pathlib import Path

import chess
from PIL import Image, ImageDraw, ImageFont

from modules.shorts import config as C
from modules.shorts.common import ROOT

W, H = 1080, 1920
SQ = 118
BX, BY = (W - 8 * SQ) // 2, 430            # board top-left (68, 430)


def rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


@lru_cache(maxsize=None)
def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def sq_xy(sq: int, flip: bool) -> tuple[int, int]:
    f, r = chess.square_file(sq), chess.square_rank(sq)
    col, row = (7 - f, r) if flip else (f, 7 - r)
    return BX + col * SQ, BY + row * SQ


def sq_c(sq: int, flip: bool) -> tuple[float, float]:
    x, y = sq_xy(sq, flip)
    return x + SQ / 2, y + SQ / 2


# ---- background / frame ------------------------------------------------------------------------------------

def background(cfg: dict) -> Image.Image:
    bg = cfg["canvas"]["bg"]
    if bg["mode"] == "gradient":
        top, bot = Image.new("RGB", (W, H), rgb(bg["color"])), Image.new("RGB", (W, H), rgb(bg["color2"]))
        return Image.composite(bot, top, Image.linear_gradient("L").resize((W, H)))
    return Image.new("RGB", (W, H), rgb(bg["color"]))


def frame(d: ImageDraw.ImageDraw, cfg: dict) -> None:
    fr = cfg["canvas"]["frame"]
    if not fr["show"]:
        return
    d.rounded_rectangle([22, 22, W - 23, H - 23], radius=44, outline=rgb(fr["color"]), width=3)
    d.rounded_rectangle([36, 36, W - 37, H - 37], radius=34, outline=rgb(fr["inner_color"]), width=2)
    t, L, o, col = 8, 100, 12, rgb(fr["bracket_color"])      # corner brackets
    for cx, cy, sx, sy in ((o, o, 1, 1), (W - o, o, -1, 1), (o, H - o, 1, -1), (W - o, H - o, -1, -1)):
        d.rectangle([min(cx, cx + sx * L), min(cy, cy + sy * t), max(cx, cx + sx * L), max(cy, cy + sy * t)], fill=col)
        d.rectangle([min(cx, cx + sx * t), min(cy, cy + sy * L), max(cx, cx + sx * t), max(cy, cy + sy * L)], fill=col)


def watermark(d: ImageDraw.ImageDraw, cfg: dict) -> None:
    wm = cfg["canvas"]["watermark"]
    if wm["show"] and wm["text"]:
        d.text((wm["x"], wm["y"]), wm["text"], font=font(str(C.font_path("Poppins-SemiBold")), wm["size"]),
               fill=rgb(wm["color"]), anchor="ls")


# ---- board / pieces ----------------------------------------------------------------------------------------

def board(img: Image.Image, cfg: dict, flip: bool) -> None:
    d = ImageDraw.Draw(img)
    b = cfg["board"]
    bw = b["border"]["width"]
    if bw:
        d.rectangle([BX - bw, BY - bw, BX + 8 * SQ + bw - 1, BY + 8 * SQ + bw - 1], fill=rgb(b["border"]["color"]))
    light, dark = rgb(b["light"]), rgb(b["dark"])
    cf = font(str(C.font_path("Poppins-SemiBold")), 19)
    for sq in chess.SQUARES:
        x, y = sq_xy(sq, flip)
        is_light = (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 1
        d.rectangle([x, y, x + SQ - 1, y + SQ - 1], fill=light if is_light else dark)
        if b["coords"]:
            other = dark if is_light else light
            if (x - BX) // SQ == 0:
                d.text((x + 7, y + 4), str(chess.square_rank(sq) + 1), font=cf, fill=other, anchor="la")
            if (y - BY) // SQ == 7:
                d.text((x + SQ - 7, y + SQ - 4), "abcdefgh"[chess.square_file(sq)], font=cf, fill=other, anchor="rd")


@lru_cache(maxsize=None)
def _piece_file(set_id: str, name: str) -> Path:
    d = C.PIECES_DIR / set_id
    png, svg = d / f"{name}.png", d / f"{name}.svg"
    if png.exists():
        return png
    cache = ROOT / "outputs" / "cache" / "pieces" / set_id / f"{name}.png"      # rasterised from a dropped-in SVG
    if not cache.exists() or cache.stat().st_mtime < svg.stat().st_mtime:
        try:
            import cairosvg
        except (ImportError, OSError) as e:
            raise RuntimeError(f"piece set '{set_id}' has SVG files only; install cairosvg (pip install cairosvg, "
                               f"Ubuntu also: sudo apt install libcairo2) or add {name}.png files ({e})")
        cache.parent.mkdir(parents=True, exist_ok=True)
        cairosvg.svg2png(url=str(svg), write_to=str(cache), output_width=256, output_height=256)
    return cache


@lru_cache(maxsize=None)
def piece_img(set_id: str, symbol: str, size: int) -> Image.Image:
    name = ("w" if symbol.isupper() else "b") + symbol.upper()
    return Image.open(_piece_file(set_id, name)).convert("RGBA").resize((size, size), Image.LANCZOS)


def pieces(img: Image.Image, cfg: dict, pos: chess.Board, flip: bool) -> None:
    size = max(8, round(SQ * cfg["pieces"]["scale"]))
    off = (SQ - size) // 2
    for sq, pc in pos.piece_map().items():
        x, y = sq_xy(sq, flip)
        p = piece_img(cfg["pieces"]["set"], pc.symbol(), size)
        img.paste(p, (x + off, y + off), p)


# ---- arrows / badges ---------------------------------------------------------------------------------------

def arrow(d: ImageDraw.ImageDraw, fr: int, to: int, col, flip: bool, alpha: int = 230, thickness: float = 1.0) -> None:
    """Style-1 arrow (render_legend_gm.arrow) with every length scaled from its 190 px squares to ours."""
    k = SQ / 190.0
    w, back, half, min_len = max(2, round(30 * k * thickness)), 46 * k, 40 * k * max(0.7, thickness), 60 * k
    x1, y1 = sq_c(fr, flip)
    x2, y2 = sq_c(to, flip)
    ang = math.atan2(y2 - y1, x2 - x1)
    L = max(math.hypot(x2 - x1, y2 - y1) - SQ * 0.28, min_len)
    hx, hy = x1 + (L - back) * math.cos(ang), y1 + (L - back) * math.sin(ang)
    ex, ey = x1 + L * math.cos(ang), y1 + L * math.sin(ang)
    c = tuple(col) + (alpha,)
    d.line([(x1, y1), (hx, hy)], fill=c, width=w)
    d.polygon([(ex, ey),
               (hx + half * math.cos(ang + math.pi / 2), hy + half * math.sin(ang + math.pi / 2)),
               (hx + half * math.cos(ang - math.pi / 2), hy + half * math.sin(ang - math.pi / 2))], fill=c)


def arrows(img: Image.Image, cfg: dict, items: list[tuple[str, str, str]], flip: bool) -> Image.Image:
    """items: (from, to, key). Per-arrow show/colour comes from cfg['arrows']['per'][key]; all arrows on one layer."""
    a = cfg["arrows"]
    if not a["show"] or not items:
        return img
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    alpha = round(a["opacity"] * 255)
    drawn = 0
    for fr, to, key in items:
        o = a["per"].get(key, {})
        if not o.get("show", True):
            continue
        col = o.get("color") or (a["solution"]["color"] if key == "sol" else a["color"])
        arrow(od, chess.parse_square(fr), chess.parse_square(to), rgb(col), flip, alpha, a["thickness"])
        drawn += 1
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB") if drawn else img


def markers(img: Image.Image, cfg: dict, ctx: dict, flip: bool) -> None:
    """Round badge (like chess.com's move icons) on the top-right corner of a square."""
    d = ImageDraw.Draw(img)
    for m in cfg["markers"]:
        sq = {"$to": ctx.get("to"), "$from": ctx.get("from")}.get(m["square"], m["square"])
        if not sq:
            continue
        _, label, default = C.MARKER_ICONS[m["icon"]]
        label = m["text"] if m["icon"] == "custom" else label
        x, y = sq_xy(chess.parse_square(sq), flip)
        r = m["size"] / 2
        cx, cy = x + SQ - r * 0.55, y + r * 0.55
        d.ellipse([cx - r - 3, cy - r - 3, cx + r + 3, cy + r + 3], fill=(255, 255, 255))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=rgb(m["color"] or default))
        d.text((cx, cy + 1), label, font=font(str(C.font_path("Poppins-Black")), int(r * (1.3 if len(label) < 2 else 1.0))),
               fill=(255, 255, 255), anchor="mm")


# ---- captions ----------------------------------------------------------------------------------------------

def caption(img: Image.Image, cap: dict, text: str, y: int, max_w: int = 940) -> None:
    if not cap["show"] or not text.strip():
        return
    d = ImageDraw.Draw(img)
    path, size, sw = str(C.font_path(cap["font"])), cap["size"], cap["stroke"]
    while size > 30 and d.textlength(text, font=font(path, size)) + 2 * sw > max_w:
        size -= 2
    f, x = font(path, size), W // 2
    if cap["shadow"]:
        for dx, dy in ((5, 6), (4, 4), (3, 3)):      # hard drop shadow like the reference
            d.text((x + dx, y + dy), text, font=f, fill=(0, 0, 0), anchor="ms", stroke_width=sw, stroke_fill=(0, 0, 0))
    d.text((x, y), text, font=f, fill=rgb(cap["color"]), anchor="ms", stroke_width=sw, stroke_fill=rgb(cap["stroke_color"]))


class _Safe(dict):
    def __missing__(self, k):
        return "{" + k + "}"


def fill_text(template: str, ctx: dict) -> str:
    try:
        return " ".join(str(template).format_map(_Safe(ctx)).split())
    except (ValueError, IndexError, KeyError):
        return template
