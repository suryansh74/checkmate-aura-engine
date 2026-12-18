"""Full-game Stockfish pass that writes the same per-move fields the scene builder reads."""

import io
import os

import chess
import chess.engine
import chess.pgn

from modules.analysis.classify import accuracy_from_loss, label_from_features, sacrifice_points

FIELDS = ["ply", "move_number", "side", "san", "uci", "classification", "wintrchess_label", "eval", "best_move",
          "move_accuracy", "opening", "fen", "white_accuracy", "black_accuracy", "overall_accuracy"]


def _white_eval(score: chess.engine.Score) -> tuple[int, str]:
    white = score.white()
    if white.is_mate():
        mate = white.mate() or 0
        if mate == 0:
            return 0, "#0"
        cp = (100000 - abs(mate) * 50) * (1 if mate > 0 else -1)
        return cp, f"#{mate}"
    cp = white.score(mate_score=100000)
    cp = 0 if cp is None else int(cp)
    return cp, f"{cp / 100:.2f}"


def _mover(cp: int, white_to_move: bool) -> int:
    return cp if white_to_move else -cp


def _analyse(engine, board: chess.Board, depth: int):
    if board.is_game_over(claim_draw=True):
        return []
    info = engine.analyse(board, chess.engine.Limit(depth=depth, time=2.0), multipv=2)
    return info if isinstance(info, list) else [info]


def analyze_pgn(pgn: str, *, depth: int = 10, stockfish: str | None = None, on_progress=None,
                 max_plies: int = 220) -> tuple[list[dict], dict, dict]:
    """Return (rows, headers, summary). Rows use the scene builder's column names."""
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None:
        raise ValueError("PGN could not be read")
    headers = {k: str(v) for k, v in game.headers.items()}
    variant = headers.get("Variant", "Standard")
    if variant not in ("Standard", "Chess", ""):
        raise ValueError(f"unsupported variant: {variant}")
    board = game.board()
    moves = list(game.mainline_moves())
    if not moves:
        raise ValueError("PGN contains no moves")
    if len(moves) > max_plies:
        moves = moves[:max_plies]
    path = stockfish or os.environ.get("STOCKFISH_PATH", "stockfish")
    opening = headers.get("Opening") or headers.get("ECO") or ""
    has_opening = bool(opening)
    raw = []
    try:
        engine = chess.engine.SimpleEngine.popen_uci(path)
    except Exception as e:
        raise RuntimeError(f"Stockfish failed to start ({path}): {e}") from e
    try:
        try:
            engine.configure({"Threads": 1, "Hash": 16})
        except Exception:
            pass
        for ply, mv in enumerate(moves, start=1):
            if on_progress:
                on_progress(ply, len(moves))
            white_to_move = board.turn == chess.WHITE
            legal = board.legal_moves.count()
            sac = sacrifice_points(board, mv)
            gives_check = board.gives_check(mv)
            infos = _analyse(engine, board, depth)
            best_move = ""
            best_cp, played_cp, second_cp = 0, 0, None
            played_text = "0.00"
            if infos:
                best_cp, _ = _white_eval(infos[0]["score"])
                pv = infos[0].get("pv") or []
                if pv:
                    best_move = board.san(pv[0])
                matched = None
                for info in infos:
                    pv = info.get("pv") or []
                    if pv and pv[0] == mv:
                        matched = info
                        break
                if matched is None:
                    extra = engine.analyse(board, chess.engine.Limit(depth=depth, time=2.0), root_moves=[mv])
                    if isinstance(extra, list):
                        extra = extra[0]
                    matched = extra
                played_cp, played_text = _white_eval(matched["score"])
                if len(infos) > 1:
                    second_cp, _ = _white_eval(infos[1]["score"])
            loss = max(0, _mover(best_cp, white_to_move) - _mover(played_cp, white_to_move))
            if second_cp is None:
                gap = 400.0
            else:
                gap = float(_mover(best_cp, white_to_move) - _mover(second_cp, white_to_move))
            after = board.copy()
            after.push(mv)
            is_mate_move = after.is_checkmate()
            label = label_from_features(ply=ply, legal_count=legal, cp_loss=loss, second_gap=gap, sacrifice=sac,
                                        is_mate_move=is_mate_move, gives_check=gives_check, has_opening=has_opening)
            side = "white" if white_to_move else "black"
            num = (ply + 1) // 2
            raw.append({
                "ply": str(ply),
                "move_number": f"{num}." if white_to_move else f"{num}...",
                "side": side,
                "san": board.san(mv),
                "uci": mv.uci(),
                "classification": label,
                "wintrchess_label": label,
                "eval": played_text,
                "best_move": best_move,
                "move_accuracy": str(accuracy_from_loss(loss)),
                "opening": opening if ply <= 20 else "",
                "fen": after.fen(),
                "_loss": loss,
                "_sac": sac,
            })
            board.push(mv)
    finally:
        engine.quit()

    def side_acc(side: str) -> str:
        losses = [r["_loss"] for r in raw if r["side"] == side]
        if not losses:
            return "100.0"
        return str(round(sum(accuracy_from_loss(x) for x in losses) / len(losses), 1))

    w_acc, b_acc = side_acc("white"), side_acc("black")
    overall = str(round((float(w_acc) + float(b_acc)) / 2, 1))
    rows = []
    for r in raw:
        item = {k: r[k] for k in FIELDS if k not in ("white_accuracy", "black_accuracy", "overall_accuracy")}
        item["white_accuracy"] = w_acc
        item["black_accuracy"] = b_acc
        item["overall_accuracy"] = overall
        rows.append(item)
    brilliants = [r for r in raw if r["classification"] == "brilliant"]
    summary = {
        "classifier": "local-stockfish",
        "depth": depth,
        "total_moves": len(rows),
        "total_brilliants": len(brilliants),
        "white_brilliants": sum(1 for r in brilliants if r["side"] == "white"),
        "black_brilliants": sum(1 for r in brilliants if r["side"] == "black"),
        "highest_brilliant_score": max((r["_sac"] * 10 for r in brilliants), default=0),
        "white_accuracy": w_acc,
        "black_accuracy": b_acc,
        "overall_accuracy": overall,
    }
    return rows, headers, summary
