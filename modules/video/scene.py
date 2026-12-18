"""
Scene builder: analysis rows + chosen look/hook/music -> one declarative scene (JSON) that the HTML renderer
draws (live preview in the page and frame-by-frame for the MP4).

Timing: every move ARRIVES on a beat (the piece starts sliding a few frames earlier), so the hit of the
music lands with the piece. The brilliant move arrives on the climax beat = the drop of the music.
"""

import base64

import chess
import chess.svg

from modules.video import hooks, registry

W, H = 1080, 1920
SQ = 126
BOARD = SQ * 8
BX, BY = (W - BOARD) // 2, 470
FPS = 30
MOVE_DUR = 0.25
CLIMAX_DUR = 0.32
MAX_BEFORE, MAX_AFTER = 40, 20

CLS_COLORS = {"brilliant": "#1baca6", "great": "#5c8bb0", "best": "#96bc4b", "excellent": "#96bc4b",
              "good": "#97af8b", "book": "#a88865", "inaccuracy": "#f6c23e", "mistake": "#e58f2a",
              "blunder": "#ca3431", "forced": "#8a8a8a", "risky": "#b0b0b0"}
CLS_TEXT = {"brilliant": "!!", "great": "!", "best": "*", "excellent": "v", "good": "v", "book": "B",
            "inaccuracy": "?!", "mistake": "?", "blunder": "??", "forced": ">", "risky": "~"}
POST_CAPTION = {"brilliant": "BRILLIANT!!", "great": "GREAT MOVE!"}


def piece_svg(sym: str) -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45">'
            + chess.svg.piece(chess.Piece.from_symbol(sym)) + "</svg>")


def piece_data_urls() -> dict:
    return {sym: "data:image/svg+xml;base64," + base64.b64encode(piece_svg(sym).encode()).decode()
            for sym in "KQRBNPkqrbnp"}


def wrap(text: str, max_chars: int = 15) -> list[str]:
    if len(text) <= max_chars or " " not in text:
        return [text]
    mid = len(text) / 2
    best = min((i for i, ch in enumerate(text) if ch == " "), key=lambda i: abs(i - mid))
    return [text[:best], text[best + 1:]]


def moments(rows: list[dict]) -> list[dict]:
    return [{"ply": int(r["ply"]), "san": r["san"], "cls": r["classification"], "side": r["side"],
             "move_number": r.get("move_number", "")} for r in rows if r["classification"] in ("brilliant", "great")]


def default_climax(rows: list[dict]) -> int:
    for cls in ("brilliant", "great"):
        hit = [int(r["ply"]) for r in rows if r["classification"] == cls]
        if hit:
            return hit[-1]
    return max(1, len(rows) // 2)


def _sq_xy(sq: str, flip: bool) -> tuple[int, int]:
    f, r = ord(sq[0]) - 97, int(sq[1]) - 1
    return (BX + (7 - f) * SQ, BY + r * SQ) if flip else (BX + f * SQ, BY + (7 - r) * SQ)


def resolve_style(reg: dict, cfg: dict) -> dict:
    pack = registry.get(reg, "packs", cfg.get("pack"))
    ov = cfg.get("overrides") or {}
    chosen = {k: ov.get(k) or pack[k] for k in ("boards", "pieces", "badges", "effects", "backgrounds", "captions")}
    return {k: registry.get(reg, k, v) for k, v in chosen.items()}


def build(rows: list[dict], headers: dict, game_id: str, cfg: dict, reg: dict) -> dict:
    """Returns {"scene", "facts", "hook_options", "moments", "plan", "warnings", "chosen"}."""
    n = len(rows)
    warnings: list[str] = []
    climax_ply = int(cfg.get("climax_ply") or default_climax(rows))
    climax_ply = min(max(climax_ply, 1), n)
    before = max(0, min(int(cfg.get("before", 3)), MAX_BEFORE, climax_ply - 1))
    after = max(0, min(int(cfg.get("after", 2)), MAX_AFTER, n - climax_ply))
    pace = 2 if int(cfg.get("pace", 1)) == 2 else 1

    style = resolve_style(reg, cfg)
    track = registry.get(reg, "music", cfg.get("music"))
    bpm = float(track["bpm"])
    beat = 60.0 / bpm

    first_ply = climax_ply - before
    window = rows[first_ply - 1: climax_ply + after]
    k = before
    pre = [1 + i * pace for i in range(k)]
    climax_beat = (pre[-1] + pace + 1) if k else 2
    beats = pre + [climax_beat] + [climax_beat + 2 * (j + 1) for j in range(after)]
    end_beat = beats[-1] + 3
    duration = end_beat * beat

    start_fen = rows[first_ply - 2]["fen"] if first_ply > 1 else chess.STARTING_FEN
    board = chess.Board(start_fen)
    climax_row = rows[climax_ply - 1]
    flip = climax_row["side"] == "black"

    sqmap, pieces = {}, []
    for sq, p in board.piece_map().items():
        pid = f"p{len(pieces)}"
        pieces.append({"id": pid, "sym": p.symbol(), "start": chess.square_name(sq), "segs": [], "vanish": None})
        sqmap[chess.square_name(sq)] = pid
    by_id = {p["id"]: p for p in pieces}

    moves = []
    for r, b in zip(window, beats):
        arrive = b * beat
        is_climax = int(r["ply"]) == climax_ply
        dur = CLIMAX_DUR if is_climax else MOVE_DUR
        t = arrive - dur
        mv = chess.Move.from_uci(r["uci"])
        fr, to = chess.square_name(mv.from_square), chess.square_name(mv.to_square)
        mid = sqmap.pop(fr)
        cap_sq = None
        if board.is_en_passant(mv):
            cap_sq = chess.square_name(chess.square(chess.square_file(mv.to_square), chess.square_rank(mv.from_square)))
        elif to in sqmap:
            cap_sq = to
        if cap_sq:
            by_id[sqmap.pop(cap_sq)]["vanish"] = round(arrive, 4)
        by_id[mid]["segs"].append({"t0": round(t, 4), "t1": round(arrive, 4), "from": fr, "to": to})
        if board.is_castling(mv):
            kingside = chess.square_file(mv.to_square) > chess.square_file(mv.from_square)
            rank = chess.square_rank(mv.from_square)
            rf = chess.square_name(chess.square(7 if kingside else 0, rank))
            rt = chess.square_name(chess.square(5 if kingside else 3, rank))
            rid = sqmap.pop(rf)
            by_id[rid]["segs"].append({"t0": round(t, 4), "t1": round(arrive, 4), "from": rf, "to": rt})
            sqmap[rt] = rid
        if mv.promotion:
            by_id[mid]["promo"] = {"t": round(arrive, 4), "sym": chess.Piece(mv.promotion, board.turn).symbol()}
        board.push(mv)
        sqmap[to] = mid
        moves.append({"t": round(t, 4), "dur": dur, "from": fr, "to": to, "cls": r["classification"], "san": r["san"],
                      "ply": int(r["ply"]), "climax": is_climax})

    cm = moves[k]
    ct = cm["t"] + cm["dur"]                                   # the climax move ARRIVES here (on the drop)
    facts = hooks.climax_facts(rows, headers, climax_ply)
    hook_options = hooks.options(facts)
    by_id = {o["id"]: o["text"] for o in hook_options}
    hook_id = cfg.get("hook_id") if cfg.get("hook_id") in by_id else (hook_options[0]["id"] if hook_options else "")
    hook_text = (cfg.get("hook_text") or "").strip() or by_id.get(hook_id, "")

    fx = style["effects"]
    captions, flashes = [], []
    if hook_text and ct - 0.2 > 0.5:
        captions.append({"text": hook_text, "lines": wrap(hook_text), "t0": 0.15, "t1": round(ct - 0.05, 4), "size": 84})
    elif hook_text:
        warnings.append("The hook is not shown: the climax comes too early for a caption (add plies before it).")
    post = POST_CAPTION.get(climax_row["classification"], climax_row["classification"].upper() + "!")
    captions.append({"text": post, "lines": [post], "t0": round(ct, 4), "t1": round(ct + 1.5, 4), "size": 120,
                     "color": CLS_COLORS.get(climax_row["classification"], "#ffffff")})
    if fx["flash"] > 0:
        flashes.append({"t": round(ct, 4), "dur": 0.35, "strength": fx["flash"], "color": [200, 255, 250]})
    last = moves[-1]
    last_arrive = last["t"] + last["dur"]
    is_mate = last["san"].endswith("#")
    if is_mate and last_arrive > ct + 0.2:
        captions.append({"text": "CHECKMATE", "lines": ["CHECKMATE"], "t0": round(last_arrive, 4), "t1": round(duration, 4),
                         "size": 120, "color": "#ffffff"})
        if fx["flash"] > 0:
            flashes.append({"t": round(last_arrive, 4), "dur": 0.35, "strength": fx["flash"] * 0.8, "color": [255, 255, 255]})

    cdest = cm["to"]
    sqxy = {chess.square_name(s): _sq_xy(chess.square_name(s), flip) for s in chess.SQUARES}
    bd, bg, cp = style["boards"], style["backgrounds"], style["captions"]
    scene = {
        "w": W, "h": H, "fps": FPS, "duration": round(duration, 4), "bpm": bpm, "beat": round(beat, 5),
        "sq": SQ, "bx": BX, "by": BY, "flip": flip,
        "theme": {"light": bd["light"], "dark": bd["dark"], "hl": bd["hl"], "bg1": bg["bg1"], "bg2": bg["bg2"]},
        "piece_css": style["pieces"].get("css", ""),
        "badges": {"enabled": style["badges"]["enabled"], "scale": style["badges"]["scale"]},
        "effects": {"ring": fx["ring"], "zoom": fx["zoom"], "shake": fx["shake"]},
        "caption_style": {"color": cp["color"], "stroke": cp["stroke"], "glow": cp["glow"]},
        "cls_colors": CLS_COLORS, "cls_text": CLS_TEXT,
        "pieces": pieces, "moves": moves, "captions": captions, "flashes": flashes,
        "ring": {"t": round(ct, 4), "dur": 0.6, "sq": cdest, "color": [27, 172, 166]},
        "camera": {"t0": round(ct - 0.25, 4), "t_in": 0.25, "t1": round(ct + 0.9, 4), "t_out": 0.4, "zoom": fx["zoom"], "focus": cdest},
        "footer": f"lichess.org/{game_id}", "square_xy": sqxy,
        "beat_times": [round(i * beat, 4) for i in range(1, end_beat + 1)],
        "impacts": [round(ct, 4)] + ([round(last_arrive, 4)] if is_mate and last_arrive > ct + 0.2 else []),
        "window": [first_ply, climax_ply + after], "climax_ply": climax_ply, "climax_t": round(ct, 4),
    }

    # music plan: where to start the sound so the beats and the drop line up with the video
    plan = {"track_id": track["id"], "track": track["name"], "artist": track.get("artist", ""), "source": track["source"],
            "source_label": registry.SOURCES.get(track["source"], track["source"]), "bpm": bpm, "start_at": None,
            "credit": track.get("credit", ""), "notes": []}
    drop, first_beat = track.get("drop"), float(track.get("first_beat") or 0.0)
    if track["source"] == "test":
        plan["start_at"] = 0.0
        plan["notes"].append("Test metronome - pick a real track in the Music card before uploading.")
    elif drop is not None:
        start = float(drop) - ct
        off = ((start - first_beat) / beat) % 1.0
        off_ms = min(off, 1 - off) * beat * 1000
        if start < 0:
            warnings.append(f"The drop of '{track['name']}' comes {abs(start):.1f} s too early for this video: add plies before the "
                            "climax, use pace 2, or pick another moment.")
        else:
            plan["start_at"] = round(start, 2)
            if off_ms > 25:
                plan["notes"].append(f"The drop is {off_ms:.0f} ms off the beat grid: check BPM / first-beat values.")
    else:
        plan["start_at"] = round(first_beat, 2)
        plan["notes"].append("No drop time stored: the beats line up, but the climax is not placed on a drop.")
    if duration > 60:
        warnings.append(f"The video is {duration:.0f} s long (over a minute).")

    return {"scene": scene, "facts": facts, "hook_options": hook_options, "hook_text": hook_text, "hook_id": hook_id,
            "moments": moments(rows), "plan": plan, "warnings": warnings,
            "chosen": {k: v["id"] for k, v in style.items()}, "track_id": track["id"],
            "limits": {"plies": n, "max_before": min(MAX_BEFORE, climax_ply - 1), "max_after": min(MAX_AFTER, n - climax_ply)},
            "applied": {"climax_ply": climax_ply, "before": before, "after": after, "pace": pace}}
