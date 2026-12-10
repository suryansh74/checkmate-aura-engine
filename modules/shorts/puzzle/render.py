"""The style-3 frame: board + pieces + arrows + badges + captions, all driven by a render config
(modules/shorts/config.py; the default config is the approved look: blue/cream board in a gold frame, Poppins,
cburnett pieces, red threat arrows; layout and colours measured from the approved reference p01, 1080x1920).
The studio preview, the CLI and the final video all call render_from_config()."""

import os

import chess
from PIL import Image, ImageDraw

from modules.shorts import config as C
from modules.shorts import draw
from modules.shorts.draw import W, H, SQ, BX, BY, sq_xy, sq_c        # noqa: F401  (kept for older imports/tests)

BG = (5, 10, 18)
GOLD = (250, 202, 76)
TEAL = (40, 212, 180)
RED = (240, 60, 50)
LIGHT = (235, 223, 195)
DARK = (43, 85, 135)


def text_ctx(p, v) -> dict:
    """Variables usable in caption text, plus the squares for badge placement."""
    first = chess.Move.from_uci(p.solution[0]) if p.solution else None
    side = p.side
    return {"side": side, "Side": side.capitalize(), "SIDE": side.upper(), "main": v.info_main or "",
            "threat": v.threat_text or "", "rating": p.rating or "", "mate_in": v.mate_in or "", "id": p.id,
            "from": chess.square_name(first.from_square) if first else None,
            "to": chess.square_name(first.to_square) if first else None}


def arrow_items(p, v) -> list[tuple[str, str, str]]:
    """All arrows a frame can show: (from, to, key). key 'sol' = the first solution move."""
    items = [(a, b, a + b) for a, b in v.threat_arrows]
    if p.solution:
        m = chess.Move.from_uci(p.solution[0])
        items.append((chess.square_name(m.from_square), chess.square_name(m.to_square), "sol"))
    return items


def render_from_config(cfg: dict, p, v) -> Image.Image:
    cfg = C.normalize(cfg)
    pos = chess.Board(p.fen)
    flip = {"auto": pos.turn == chess.BLACK, "white": False, "black": True}[cfg["board"]["flip"]]
    ctx = text_ctx(p, v)
    img = draw.background(cfg)
    d = ImageDraw.Draw(img)
    draw.frame(d, cfg)
    draw.watermark(d, cfg)
    draw.board(img, cfg, flip)
    draw.pieces(img, cfg, pos, flip)
    items = [i for i in arrow_items(p, v) if i[2] != "sol" or cfg["arrows"]["solution"]["show"]]
    img = draw.arrows(img, cfg, items, flip)
    draw.markers(img, cfg, ctx, flip)
    caps = cfg["captions"]
    texts = {k: draw.fill_text(c["text"], ctx) for k, c in caps.items()}
    for name, cap in caps.items():
        y = cap["y"]
        if name == "info2" and not texts.get("info1", "").strip() and "y_solo" in cap:
            y = cap["y_solo"]                      # a single info line sits centred
        draw.caption(img, cap, texts[name], y)
    return img


def render_frame(fen: str, hook1: str, hook2: str, info: list[tuple[str, tuple]], arrows: list[tuple[str, str]],
                 flip: bool | None = None) -> Image.Image:
    """Original fixed-text API (default look). Kept for tests and quick scripts."""
    cfg = C.normalize({"board": {"flip": "auto" if flip is None else ("black" if flip else "white")}})
    cfg["canvas"]["watermark"]["text"] = os.environ.get("AURA_WATERMARK", cfg["canvas"]["watermark"]["text"])
    cfg["captions"]["hook1"].update(text=hook1)
    cfg["captions"]["hook2"].update(text=hook2)
    hexc = lambda c: "#%02x%02x%02x" % tuple(c)
    for i, name in enumerate(("info1", "info2")):
        t = info[i] if i < len(info) else ("", GOLD)
        cfg["captions"][name].update(text=t[0], color=hexc(t[1]))
    if len(info) == 1:                              # one line: info2 slot, centred
        cfg["captions"]["info2"].update(text=info[0][0], color=hexc(info[0][1]))
        cfg["captions"]["info1"]["text"] = ""
    pos = chess.Board(fen)

    class _P:
        pass
    p, v = _P(), _P()
    p.fen, p.solution, p.side, p.rating, p.id = fen, [], "white" if pos.turn else "black", None, ""
    v.info_main, v.threat_text, v.mate_in, v.threat_arrows = "", "", None, list(arrows)
    return render_from_config(cfg, p, v)
