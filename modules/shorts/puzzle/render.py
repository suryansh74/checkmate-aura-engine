"""The style-3 frame: blue/cream board in a gold frame, gold/teal hook, info lines, red threat arrows.
Layout and colours measured from the approved reference (p01, 1080x1920). Pieces: cburnett, fonts: Poppins (OFL),
both bundled in assets/ so nothing outside the repo is read."""

import math
import os
from functools import lru_cache

import chess
from PIL import Image, ImageDraw, ImageFont

from modules.shorts.common import ROOT

W, H = 1080, 1920
SQ = 118
BX, BY = (W - 8 * SQ) // 2, 430            # board top-left (68, 430)
BG = (5, 10, 18)
GOLD = (250, 202, 76)
TEAL = (40, 212, 180)
RED = (240, 60, 50)
LIGHT = (235, 223, 195)
DARK = (43, 85, 135)
FRAME_GOLD = (205, 168, 72)
FONT_BLACK = ROOT / "assets" / "fonts" / "Poppins-Black.ttf"
FONT_SEMI = ROOT / "assets" / "fonts" / "Poppins-SemiBold.ttf"
PIECES = ROOT / "assets" / "pieces" / "cburnett"
WATERMARK = os.environ.get("AURA_WATERMARK", "Checkmate Aura")


@lru_cache(maxsize=None)
def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


@lru_cache(maxsize=None)
def piece_img(symbol: str) -> Image.Image:
    name = ("w" if symbol.isupper() else "b") + symbol.upper()
    return Image.open(PIECES / f"{name}.png").convert("RGBA").resize((SQ, SQ), Image.LANCZOS)


def sq_xy(sq: int, flip: bool) -> tuple[int, int]:
    f, r = chess.square_file(sq), chess.square_rank(sq)
    col, row = (7 - f, r) if flip else (f, 7 - r)
    return BX + col * SQ, BY + row * SQ


def sq_c(sq: int, flip: bool) -> tuple[float, float]:
    x, y = sq_xy(sq, flip)
    return x + SQ / 2, y + SQ / 2


def arrow(d: ImageDraw.ImageDraw, fr: int, to: int, col, flip: bool, alpha: int = 230) -> None:
    """Style-1 arrow (render_legend_gm.arrow) with every length scaled from its 190 px squares to ours."""
    k = SQ / 190.0
    w, back, half, min_len = max(2, round(30 * k)), 46 * k, 40 * k, 60 * k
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


def _frame(d: ImageDraw.ImageDraw) -> None:
    d.rounded_rectangle([22, 22, W - 23, H - 23], radius=44, outline=FRAME_GOLD, width=3)
    d.rounded_rectangle([36, 36, W - 37, H - 37], radius=34, outline=(58, 56, 46), width=2)
    t, L, o = 8, 100, 12                       # gold corner brackets
    for cx, cy, sx, sy in ((o, o, 1, 1), (W - o, o, -1, 1), (o, H - o, 1, -1), (W - o, H - o, -1, -1)):
        d.rectangle([min(cx, cx + sx * L), min(cy, cy + sy * t), max(cx, cx + sx * L), max(cy, cy + sy * t)],
                    fill=(212, 174, 67))
        d.rectangle([min(cx, cx + sx * t), min(cy, cy + sy * L), max(cx, cx + sx * t), max(cy, cy + sy * L)],
                    fill=(212, 174, 67))


def _text(img: Image.Image, text: str, baseline: int, col, size: int, max_w: int = 940) -> None:
    d = ImageDraw.Draw(img)
    while size > 30 and d.textlength(text, font=font(str(FONT_BLACK), size)) > max_w:
        size -= 2
    f = font(str(FONT_BLACK), size)
    x = W // 2
    for dx, dy in ((5, 6), (4, 4), (3, 3)):   # hard drop shadow like the reference
        d.text((x + dx, baseline + dy), text, font=f, fill=(0, 0, 0), anchor="ms")
    d.text((x, baseline), text, font=f, fill=col, anchor="ms")


def render_frame(fen: str, hook1: str, hook2: str, info: list[tuple[str, tuple]], arrows: list[tuple[str, str]],
                 flip: bool | None = None) -> Image.Image:
    board = chess.Board(fen)
    flip = (board.turn == chess.BLACK) if flip is None else flip
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    _frame(d)
    if WATERMARK:
        d.text((40, 90), WATERMARK, font=font(str(FONT_SEMI), 30), fill=(232, 232, 238), anchor="ls")
    # board
    cf = font(str(FONT_SEMI), 19)
    for sq in chess.SQUARES:
        x, y = sq_xy(sq, flip)
        light = (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 1
        d.rectangle([x, y, x + SQ - 1, y + SQ - 1], fill=LIGHT if light else DARK)
        other = DARK if light else LIGHT
        col_i = (x - BX) // SQ
        row_i = (y - BY) // SQ
        if col_i == 0:
            d.text((x + 7, y + 4), str(chess.square_rank(sq) + 1), font=cf, fill=other, anchor="la")
        if row_i == 7:
            d.text((x + SQ - 7, y + SQ - 4), "abcdefgh"[chess.square_file(sq)], font=cf, fill=other, anchor="rd")
    for sq, pc in board.piece_map().items():
        x, y = sq_xy(sq, flip)
        img.paste(piece_img(pc.symbol()), (x, y), piece_img(pc.symbol()))
    if arrows:
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        for fr, to in arrows:
            arrow(od, chess.parse_square(fr), chess.parse_square(to), RED, flip)
        img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
    _text(img, hook1, 281, GOLD, 78)
    _text(img, hook2, 363, TEAL, 78)
    ys = [1474, 1557] if len(info) > 1 else [1515]
    for (txt, col), y in zip(info[:2], ys):
        _text(img, txt, y, col, 54)
    return img
