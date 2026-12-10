"""Material-sacrifice detection, ported from game-library/scripts/find_brilliants.py (sac_info) with two fixes.

A move is a sacrifice when the side that moved ends up down material (pawn 1, knight/bishop 3, rook 5, queen 9):
  * play the move, let the opponent make the recapture on that square that hurts us most, then let us
    recapture there if we can (the cheapest way back);
  * a capture of a lesser unit (R takes N, Q takes P, B takes P ...) must give up at least MIN_DROP after
    their recapture ("offered"). FIX: the old script stopped there and ignored our own recapture, so trades
    looked like sacrifices. Now, if our recapture would win the material back (net < 1), the move is a sacrifice
    only when the engine does NOT want that recapture (pass 2 checks it: 'recapture_check'). Example: Evergreen
    20.Rxe7+ Nxe7 - Bxe7 would win it back, but the point is 21.Qxd7+!!, so it stays a sacrifice.
    38.Qxd3 Rxd3 cxd3 (Lasker-Bauer) is now reported as net 3 (Q for R+P) instead of 8, and is rejected by the
    mop-up guard (already +8, no forced mate);
  * any other move must be down at least MIN_DROP after the whole sequence;
  * a piece of ours that was safe and now hangs elsewhere (discovered sacrifice) also counts.
The mop-up guard (already winning big, no forced mate) lives in analyze.py because it needs the engine.
"""

import chess

VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}


def material(board: chess.Board, color: chess.Color) -> int:
    s = 0
    for p in board.piece_map().values():
        v = VAL[p.piece_type]
        s += v if p.color == color else -v
    return s


def _after(board: chess.Board, move: chess.Move) -> chess.Board:
    b = board.copy(stack=False)
    b.push(move)
    return b


def _recaptures(board: chess.Board, square: int) -> list[chess.Move]:
    return [m for m in board.legal_moves if m.to_square == square]


def _hanging(board: chess.Board, color: chess.Color, base: int, min_drop: int) -> list[tuple[str, int, int]]:
    """(san, drop, square) for each capture of a non-pawn piece of 'color' that loses us >= min_drop."""
    out = []
    for cap in board.legal_moves:
        if not board.is_capture(cap):
            continue
        victim = board.piece_at(cap.to_square)
        if not victim or victim.color != color or victim.piece_type == chess.PAWN:
            continue
        b2 = _after(board, cap)
        st = material(b2, color)
        recs = _recaptures(b2, cap.to_square)
        if recs:
            st = max(material(_after(b2, r), color) for r in recs)
        d = base - st
        if d >= min_drop:
            out.append((board.san(cap), d, cap.to_square))
    return out


def detect(board: chess.Board, move: chess.Move, min_drop: int = 2) -> dict | None:
    """Return sacrifice info for 'move' played in 'board' (side to move = the sacrificer), or None."""
    color = board.turn
    before = material(board, color)
    dest = move.to_square
    captured = board.piece_at(dest)
    ours = board.piece_at(move.from_square)
    our_val = VAL[ours.piece_type] if ours else 0
    cap_val = VAL[captured.piece_type] if captured else 0

    b1 = _after(board, move)
    offered = before - material(b1, color)
    net = offered
    their_rec = our_rec = None
    check = None
    recs = _recaptures(b1, dest)
    if recs:
        worst, b2_worst = None, None
        for rec in recs:
            b2 = _after(b1, rec)
            d = before - material(b2, color)
            if worst is None or d > worst:
                worst, b2_worst, their_rec = d, b2, b1.san(rec)
        offered = net = worst
        recs2 = _recaptures(b2_worst, dest)
        if recs2:
            best_back, best_move = None, None
            for r2 in recs2:
                d2 = before - material(_after(b2_worst, r2), color)
                if best_back is None or d2 < best_back:
                    best_back, best_move = d2, r2
            net = best_back
            our_rec = b2_worst.san(best_move)
            check = {"fen": b2_worst.fen(), "uci": best_move.uci()}

    down_capture = bool(captured) and our_val >= cap_val + min_drop
    needs_check = False
    if down_capture:
        is_sac = offered >= min_drop
        needs_check = is_sac and net < 1
    else:
        is_sac = net >= min_drop
    reasons = []
    if is_sac:
        reasons.append({"type": "square", "offered": offered, "net": offered if needs_check else net,
                        "their_recapture": their_rec, "our_recapture": our_rec,
                        "recapture_check": check if needs_check else None})

    # discovered sacrifice: a piece that was safe before now hangs elsewhere
    before_sq = {h[2] for h in _hanging(board, color, before, min_drop)}
    new_hung = [h for h in _hanging(b1, color, before, min_drop) if h[2] not in before_sq and h[2] != dest]
    if new_hung:
        h = max(new_hung, key=lambda x: x[1])
        reasons.append({"type": "hanging", "offered": h[1], "net": h[1], "their_recapture": h[0], "our_recapture": None})

    if not reasons:
        return None
    drop = max(r["net"] for r in reasons)
    offered_max = max(r["offered"] for r in reasons)
    if ours and ours.piece_type == chess.QUEEN:
        kind = "queen"
    elif ours and ours.piece_type == chess.ROOK:
        kind = "exchange" if offered_max <= 2 else "rook"
    else:
        kind = "piece"
    # if the only reason is a square sac that our own recapture might undo, pass 2 must confirm it
    rc = reasons[0].get("recapture_check") if len(reasons) == 1 else None
    return {"kind": kind, "drop": drop, "offered": offered_max, "down_capture": down_capture, "reasons": reasons,
            "recapture_check": rc}
