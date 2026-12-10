"""Check a puzzle with local Stockfish 17.1 and derive the on-screen info.

- the first solution move must be Stockfish's best move (and, by default, clearly the only good one)
- "WHITE MATES IN N" comes from the engine's mate score
- threat arrows/line: the opponent's best moves if it were their turn (null move); mates first,
  otherwise a capture that wins material
"""

from dataclasses import dataclass, field

import chess

from modules.analysis.accuracy import win_pct
from modules.analysis.engine import Engine
from modules.analysis.sacrifice import VAL

NAMES = {chess.QUEEN: "QUEEN", chess.ROOK: "ROOK", chess.BISHOP: "BISHOP", chess.KNIGHT: "KNIGHT", chess.PAWN: "PAWN"}


@dataclass
class Verdict:
    ok: bool
    reason: str
    best_uci: str = ""
    unique: bool = False
    mate_in: int | None = None
    eval_cp: int | None = None
    second_cp: int | None = None
    threat_text: str | None = None
    threat_arrows: list[tuple[str, str]] = field(default_factory=list)
    info_main: str = ""


def threat(board: chess.Board, eng: Engine, depth: int) -> tuple[str | None, list[tuple[str, str]]]:
    if board.is_check():
        return None, []
    nb = board.copy(stack=False)
    nb.turn = not nb.turn
    nb.ep_square = None
    if not nb.is_valid() or nb.is_game_over():
        return None, []
    lines = eng.lines(nb, depth, 3)
    opp = "WHITE" if nb.turn == chess.WHITE else "BLACK"
    mates = [l for l in lines if l.mate is not None and 0 < l.mate <= 4]
    if mates:
        arrows = []
        for l in mates[:2]:
            m = chess.Move.from_uci(l.uci)
            arrows.append((chess.square_name(m.from_square), chess.square_name(m.to_square)))
        return f"{opp} THREATENS MATE", arrows
    if lines and lines[0].cp >= 150:
        m = chess.Move.from_uci(lines[0].uci)
        victim = nb.piece_at(m.to_square)
        if victim and VAL[victim.piece_type] >= 3:
            return f"{opp} THREATENS YOUR {NAMES[victim.piece_type]}", [
                (chess.square_name(m.from_square), chess.square_name(m.to_square))]
    return None, []


def verify(fen: str, solution: list[str], eng: Engine, depth: int = 20, threat_depth: int = 14,
           require_unique: bool = True, only_move_wp: float = 10.0) -> Verdict:
    board = chess.Board(fen)
    side = "WHITE" if board.turn == chess.WHITE else "BLACK"
    lines = eng.lines(board, depth, 2)
    if not lines:
        return Verdict(False, "no legal moves")
    best, second = lines[0], (lines[1] if len(lines) > 1 else None)
    if best.uci != solution[0]:
        return Verdict(False, f"engine prefers {best.uci} over {solution[0]}", best_uci=best.uci)
    if second is None:
        unique = True
    elif best.mate is not None and best.mate > 0:
        unique = not (second.mate is not None and second.mate > 0 and second.mate <= best.mate + 1)
    else:
        unique = win_pct(best.cp) - win_pct(second.cp) >= only_move_wp
    if require_unique and not unique:
        return Verdict(False, "first move is not unique", best_uci=best.uci, eval_cp=best.cp,
                       second_cp=second.cp if second else None)
    mate_in = best.mate if best.mate is not None and best.mate > 0 else None
    if mate_in:
        main = f"{side} MATES IN {mate_in}"
    elif best.cp >= 300:
        main = f"{side} TO PLAY AND WIN"
    else:
        main = "FIND THE ONLY MOVE"
    t_text, t_arrows = threat(board, eng, threat_depth)
    return Verdict(True, "ok", best_uci=best.uci, unique=unique, mate_in=mate_in, eval_cp=best.cp,
                   second_cp=second.cp if second else None, threat_text=t_text, threat_arrows=t_arrows,
                   info_main=main)
