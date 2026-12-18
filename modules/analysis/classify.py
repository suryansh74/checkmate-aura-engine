"""Move labels from engine numbers plus a static-exchange sacrifice check.

This is the local stand-in for the WintrChess classifier. It is deliberately
simple and documented: a sacrifice the engine still likes is "brilliant", a
much-better-than-the-alternative move is "great", and the rest follow centipawn
loss. When the Docker analyzer is up, the pipeline uses that instead.
"""

import chess

VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}


def _legal_captures(board: chess.Board, square: int, color: bool) -> list[chess.Move]:
    moves = []
    for sq in board.attackers(color, square):
        piece = board.piece_at(sq)
        if piece is None:
            continue
        promo = chess.QUEEN if piece.piece_type == chess.PAWN and chess.square_rank(square) in (0, 7) else None
        mv = chess.Move(sq, square, promotion=promo)
        if mv in board.legal_moves:
            moves.append(mv)
    moves.sort(key=lambda m: VALUES[board.piece_at(m.from_square).piece_type])
    return moves


def see(board: chess.Board, square: int, color: bool) -> int:
    """Material in pawn-units `color` wins by starting a capture on `square` (0 if they should decline)."""
    moves = _legal_captures(board, square, color)
    if not moves:
        return 0
    mv = moves[0]
    victim = board.piece_at(square)
    if victim is None or victim.piece_type == chess.KING:
        return 0
    gain = VALUES[victim.piece_type]
    nxt = board.copy()
    nxt.push(mv)
    return max(0, gain - see(nxt, square, not color))


def sacrifice_points(board: chess.Board, move: chess.Move) -> int:
    """How many pawn-units the mover loses if the opponent takes the moved piece back. 0 when that is under 2."""
    if move not in board.legal_moves:
        return 0
    mover = board.turn
    victim = board.piece_at(move.to_square)
    gain = VALUES.get(victim.piece_type, 0) if victim is not None and victim.color != mover else 0
    if board.is_en_passant(move):
        gain = 1
    nxt = board.copy()
    nxt.push(move)
    net = see(nxt, move.to_square, not mover) - gain
    return int(net) if net >= 2 else 0


def label_from_features(*, ply: int, legal_count: int, cp_loss: float, second_gap: float, sacrifice: int,
                        is_mate_move: bool, gives_check: bool, has_opening: bool) -> str:
    if is_mate_move and cp_loss <= 80:
        return "brilliant" if sacrifice >= 2 else "great"
    if legal_count <= 1 and sacrifice < 2:
        return "forced"
    if sacrifice >= 2 and cp_loss <= 45:
        return "brilliant"
    if cp_loss >= 300:
        return "blunder"
    if cp_loss >= 140:
        return "mistake"
    if cp_loss >= 70:
        return "inaccuracy"
    if cp_loss <= 15 and second_gap >= 180 and (gives_check or second_gap >= 250):
        return "great"
    if has_opening and ply <= 12 and cp_loss <= 20 and sacrifice < 2:
        return "book"
    if cp_loss <= 8:
        return "best"
    if cp_loss <= 25:
        return "excellent"
    if cp_loss <= 55:
        return "good"
    return "inaccuracy"


def accuracy_from_loss(cp_loss: float) -> float:
    import math
    return round(max(0.0, min(100.0, 100.0 * math.exp(-float(cp_loss) / 180.0))), 1)
