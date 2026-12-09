"""
Declarative scene for the 5-second renderer test.

One analysis CSV (outputs/selected/<game>.csv, from `make select`) -> one JSON scene that BOTH renderers
(Pillow+ffmpeg and headless browser) draw identically:
  piece movement tracks, last-move highlights, move-type badges, captions, flash/ring on the brilliant move,
  camera zoom, and a beat grid (moves land on beats, the brilliant move lands on the drop).
"""

import csv
import json
import math
from pathlib import Path

import chess
import chess.svg

W, H = 1080, 1920
SQ = 126
BOARD = SQ * 8
BX, BY = (W - BOARD) // 2, 470
FPS = 30
BPM = 144
MOVE_DUR = 0.25

THEME = {"light": "#f0d9b5", "dark": "#b58863", "bg1": "#1b1038", "bg2": "#0b0618", "hl": [205, 210, 106],
         "text": "#ffffff", "outline": "#000000"}
CLS_COLORS = {"brilliant": "#1baca6", "great": "#5c8bb0", "best": "#96bc4b", "excellent": "#96bc4b",
              "good": "#97af8b", "book": "#a88865", "inaccuracy": "#f6c23e", "mistake": "#e58f2a",
              "blunder": "#ca3431", "forced": "#8a8a8a", "risky": "#b0b0b0"}
CLS_TEXT = {"brilliant": "!!", "great": "!", "best": "*", "excellent": "v", "good": "v", "book": "B",
            "inaccuracy": "?!", "mistake": "?", "blunder": "??", "forced": ">", "risky": "~"}


def wrap(text: str, max_chars: int = 15) -> list[str]:
    """Split a long caption into two balanced lines."""
    if len(text) <= max_chars or " " not in text:
        return [text]
    mid = len(text) / 2
    best = min((i for i, ch in enumerate(text) if ch == " "), key=lambda i: abs(i - mid))
    return [text[:best], text[best + 1:]]


def piece_svg(sym: str) -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45">'
            + chess.svg.piece(chess.Piece.from_symbol(sym)) + "</svg>")


def read_rows(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def pick_window(rows: list[dict], around_ply: int | None = None) -> tuple[int, int]:
    """6 plies ending 2 plies after the (last) brilliant move; falls back to the biggest eval swing."""
    n = len(rows)
    if around_ply is None:
        brill = [int(r["ply"]) for r in rows if r["classification"] == "brilliant"]
        around_ply = brill[-1] if brill else max(3, n // 2)
    return max(1, around_ply - 3), min(n, around_ply + 2)


def _sq_xy(sq: str, flip: bool) -> tuple[int, int]:
    f, r = ord(sq[0]) - 97, int(sq[1]) - 1
    return (BX + (7 - f) * SQ, BY + r * SQ) if flip else (BX + f * SQ, BY + (7 - r) * SQ)


def build(rows: list[dict], game_id: str, from_ply: int, to_ply: int, bpm: int = BPM) -> dict:
    beat = 60.0 / bpm
    window = [r for r in rows if from_ply <= int(r["ply"]) <= to_ply]
    brill = [r for r in window if r["classification"] == "brilliant"]
    climax = brill[-1] if brill else window[len(window) // 2]
    k = [int(r["ply"]) for r in window].index(int(climax["ply"]))
    after = len(window) - k - 1
    beats = list(range(1, k + 1)) + [k + 2] + [k + 2 + 2 * (j + 1) for j in range(after)]
    end_beat = beats[-1] + 3
    duration = end_beat * beat

    start_fen = rows[from_ply - 2]["fen"] if from_ply > 1 else chess.STARTING_FEN
    board = chess.Board(start_fen)
    flip = climax["side"] == "black"                      # the side that plays the brilliant move sits at the bottom
    sqmap, pieces = {}, []
    for sq, p in board.piece_map().items():
        pid = f"p{len(pieces)}"
        pieces.append({"id": pid, "sym": p.symbol(), "start": chess.square_name(sq), "segs": [], "vanish": None})
        sqmap[chess.square_name(sq)] = pid
    by_id = {p["id"]: p for p in pieces}

    moves, flashes, captions = [], [], []
    for r, b in zip(window, beats):
        t = b * beat
        is_climax = r is climax
        dur = 0.32 if is_climax else MOVE_DUR
        mv = chess.Move.from_uci(r["uci"])
        fr, to = chess.square_name(mv.from_square), chess.square_name(mv.to_square)
        mid = sqmap.pop(fr)
        cap_sq = None
        if board.is_en_passant(mv):
            cap_sq = chess.square_name(chess.square(chess.square_file(mv.to_square), chess.square_rank(mv.from_square)))
        elif to in sqmap:
            cap_sq = to
        if cap_sq:
            by_id[sqmap.pop(cap_sq)]["vanish"] = round(t + dur, 4)
        by_id[mid]["segs"].append({"t0": round(t, 4), "t1": round(t + dur, 4), "from": fr, "to": to})
        if board.is_castling(mv):
            kingside = chess.square_file(mv.to_square) > chess.square_file(mv.from_square)
            rank = chess.square_rank(mv.from_square)
            rf = chess.square_name(chess.square(7 if kingside else 0, rank))
            rt = chess.square_name(chess.square(5 if kingside else 3, rank))
            rid = sqmap.pop(rf)
            by_id[rid]["segs"].append({"t0": round(t, 4), "t1": round(t + dur, 4), "from": rf, "to": rt})
            sqmap[rt] = rid
        if mv.promotion:
            sym = chess.Piece(mv.promotion, board.turn).symbol()
            by_id[mid]["promo"] = {"t": round(t + dur, 4), "sym": sym}
        board.push(mv)
        sqmap[to] = mid
        moves.append({"t": round(t, 4), "dur": dur, "from": fr, "to": to, "cls": r["classification"],
                      "san": r["san"], "ply": int(r["ply"]), "climax": is_climax})

    ct = moves[k]["t"]
    piece_name = {"Q": "QUEEN", "R": "ROOK", "B": "BISHOP", "N": "KNIGHT"}.get(climax["san"][0], "MOVE")
    who = "WHITE" if climax["side"] == "white" else "BLACK"
    hook = f"{who} SACRIFICES THE {piece_name}!" if piece_name != "MOVE" else f"{who} FINDS A BRILLIANT MOVE"
    captions.append({"text": hook, "lines": wrap(hook), "t0": 0.15, "t1": ct - 0.05, "size": 84})
    captions.append({"text": "BRILLIANT!!", "lines": ["BRILLIANT!!"], "t0": ct, "t1": ct + 1.5, "size": 120, "color": CLS_COLORS["brilliant"]})
    flashes.append({"t": ct + moves[k]["dur"], "dur": 0.35, "strength": 0.5, "color": [200, 255, 250]})
    last = moves[-1]
    if last["san"].endswith("#"):
        captions.append({"text": "CHECKMATE", "lines": ["CHECKMATE"], "t0": last["t"] + last["dur"], "t1": duration, "size": 120, "color": "#ffffff"})
        flashes.append({"t": last["t"] + last["dur"], "dur": 0.35, "strength": 0.4, "color": [255, 255, 255]})

    cdest = moves[k]["to"]
    return {
        "w": W, "h": H, "fps": FPS, "duration": round(duration, 4), "bpm": bpm, "beat": round(beat, 5),
        "sq": SQ, "bx": BX, "by": BY, "flip": flip, "theme": THEME, "cls_colors": CLS_COLORS, "cls_text": CLS_TEXT,
        "pieces": pieces, "moves": moves, "captions": captions, "flashes": flashes,
        "ring": {"t": moves[k]["t"] + moves[k]["dur"], "dur": 0.6, "sq": cdest, "color": [27, 172, 166]},
        "camera": {"t0": ct - 0.15, "t_in": 0.25, "t1": ct + 0.9, "t_out": 0.4, "zoom": 1.08, "focus": cdest},
        "footer": f"lichess.org/{game_id}",
        "beat_times": [round(i * beat, 4) for i in range(1, end_beat + 1)],
        "impacts": [round(ct + moves[k]["dur"], 4)] + ([round(last["t"] + last["dur"], 4)] if last["san"].endswith("#") else []),
        "window": [from_ply, to_ply], "climax_ply": int(climax["ply"]),
        "square_xy": {chess.square_name(s): _sq_xy(chess.square_name(s), flip) for s in chess.SQUARES},
    }


def ease_out_cubic(u):
    return 1 - (1 - u) ** 3


def ease_out_back(u, s=1.9):
    u -= 1
    return 1 + (s + 1) * u ** 3 + s * u ** 2


def piece_xy(piece: dict, t: float, sqxy: dict) -> tuple[float, float, bool, str]:
    """(x, y, visible, symbol) of a piece at time t - shared logic, mirrored in the browser renderer."""
    x, y = sqxy[piece["start"]]
    sym = piece["sym"]
    for s in piece["segs"]:
        if t >= s["t1"]:
            x, y = sqxy[s["to"]]
        elif t >= s["t0"]:
            u = ease_out_cubic((t - s["t0"]) / (s["t1"] - s["t0"]))
            x0, y0 = sqxy[s["from"]]
            x1, y1 = sqxy[s["to"]]
            x, y = x0 + (x1 - x0) * u, y0 + (y1 - y0) * u
    if piece.get("promo") and t >= piece["promo"]["t"]:
        sym = piece["promo"]["sym"]
    visible = piece["vanish"] is None or t < piece["vanish"]
    return x, y, visible, sym


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("analysis_csv")
    ap.add_argument("--game-id", default="game")
    ap.add_argument("--around-ply", type=int)
    ap.add_argument("--out", default="outputs/spike/scene.json")
    a = ap.parse_args()
    rows = read_rows(a.analysis_csv)
    f, t = pick_window(rows, a.around_ply)
    sc = build(rows, a.game_id, f, t)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(sc))
    print(f"scene: plies {f}-{t}, {sc['duration']}s, {len(sc['pieces'])} pieces -> {a.out}")


if __name__ == "__main__":
    main()
