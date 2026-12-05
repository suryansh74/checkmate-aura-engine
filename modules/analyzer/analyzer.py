"""
Module 2: Analyzer (WintrCat-style)
Reads game.json from Module 1.
Detects brilliant moves using hanging-piece + material sacrifice logic
(similar to WintrCat / Chess.com style).
Uses Stockfish to confirm the position stays good.
Output: outputs/analysis/<id>.json
"""

import json
import os
import time
from pathlib import Path
import chess
import chess.engine
import chess.pgn
import io

try:
    from tqdm import tqdm
except ImportError:
    tqdm = None

GAMES_DIR = Path("outputs/games")
ANALYSIS_DIR = Path("outputs/analysis")
ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)

STOCKFISH_PATH = os.environ.get("STOCKFISH_PATH", "stockfish")

PIECE_VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}

def get_engine():
    try:
        engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH)
        engine.configure({"Threads": 2, "Hash": 64})
        return engine
    except Exception as e:
        raise RuntimeError(f"Could not start Stockfish at '{STOCKFISH_PATH}'. Error: {e}")

def get_hanging_pieces(board: chess.Board, color: chess.Color):
    """Return list of pieces of `color` that are hanging (attacked more than defended, or attacked by lower value)."""
    hanging = []
    for sq in chess.SquareSet(board.occupied_co[color]):
        piece = board.piece_at(sq)
        if not piece or piece.piece_type == chess.KING:
            continue
        attackers = board.attackers(not color, sq)
        defenders = board.attackers(color, sq)
        if not attackers:
            continue
        # Simple hanging check
        if len(attackers) > len(defenders):
            hanging.append((sq, piece))
            continue
        # Attacked by lower value piece
        min_attacker_value = min(
            (PIECE_VALUES[board.piece_at(a).piece_type] for a in attackers if board.piece_at(a)),
            default=99
        )
        if min_attacker_value < PIECE_VALUES[piece.piece_type]:
            hanging.append((sq, piece))
    return hanging

def brilliancy_score(hanging_pieces):
    """WintrCat-inspired score: material sacrificed + number of capture ways."""
    score = 0
    for sq, piece in hanging_pieces:
        value = PIECE_VALUES[piece.piece_type]
        score += value * 10  # base material
        # Approximate number of ways (simplified)
        score += 5
    return score

def is_brilliant_move(board_before: chess.Board, move: chess.Move, engine, depth: int = 10):
    """
    WintrCat-style check:
    - After the move, at least one of mover's pieces is hanging
    - Position remains good according to Stockfish
    - Not just moving a piece to safety from a previous hang
    """
    color = board_before.turn
    board_after = board_before.copy()
    board_after.push(move)

    hanging_before = get_hanging_pieces(board_before, color)
    hanging_after = get_hanging_pieces(board_after, color)

    # Must create or keep significant hanging material
    if not hanging_after:
        return False, 0, []

    # Prefer newly created hanging or increased hanging material
    before_val = sum(PIECE_VALUES[p.piece_type] for _, p in hanging_before)
    after_val = sum(PIECE_VALUES[p.piece_type] for _, p in hanging_after)
    if after_val <= before_val:
        return False, 0, []

    # Confirm with Stockfish that the position is still okay
    try:
        info = engine.analyse(board_after, chess.engine.Limit(depth=depth))
        score = info["score"].white() if color == chess.WHITE else info["score"].black()
        # Allow up to -1 pawn or mate
        if score.is_mate():
            if score.mate() and score.mate() < 0:
                return False, 0, []
        else:
            cp = score.score(mate_score=10000)
            if cp < -100:  # worse than -1 pawn
                return False, 0, []
    except Exception:
        return False, 0, []

    b_score = brilliancy_score(hanging_after)
    return True, b_score, hanging_after

def analyze_game(game_json_path: Path, engine, depth: int = 10):
    with open(game_json_path) as f:
        data = json.load(f)

    pgn_text = data["pgn"]
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    board = game.board()

    key_moments = []
    ply = 0

    for move in game.mainline_moves():
        ply += 1
        is_brill, b_score, hanging = is_brilliant_move(board, move, engine, depth=depth)
        if is_brill:
            san = board.san(move)
            key_moments.append({
                "ply": ply,
                "san": san,
                "fen": board.fen(),
                "type": "brilliant",
                "brilliancy_score": b_score,
                "hanging_count": len(hanging),
            })
        board.push(move)

    # Sort by brilliancy score descending
    key_moments.sort(key=lambda x: x["brilliancy_score"], reverse=True)

    analysis = {
        "id": data["id"],
        "site": data["site"],
        "white": data.get("white"),
        "black": data.get("black"),
        "total_brilliants": len(key_moments),
        "total_key_moments": len(key_moments),
        "key_moments": key_moments,
        "original_brilliant": {
            "san": data.get("brilliant_san"),
            "fen": data.get("fen_before"),
            "score": data.get("score"),
        }
    }

    out_path = ANALYSIS_DIR / f"{data['id']}.json"
    with open(out_path, "w") as f:
        json.dump(analysis, f, indent=2)
    return str(out_path)

def analyze_all(max_games: int = 10, depth: int = 10):
    game_files = list(GAMES_DIR.glob("*.json"))[:max_games]
    if not game_files:
        print("No game JSON files found in outputs/games/")
        return

    print(f"Analyzing {len(game_files)} games with WintrCat-style brilliant detection (depth={depth})...")
    start = time.time()
    engine = get_engine()

    results = []
    iterator = tqdm(game_files, desc="Analyzing", unit="game") if tqdm else game_files
    for gf in iterator:
        try:
            out = analyze_game(gf, engine, depth=depth)
            results.append(out)
        except Exception as e:
            print(f"\nFailed {gf.name}: {e}")

    engine.quit()
    elapsed = time.time() - start
    print(f"\nDone in {elapsed:.1f} seconds.")
    print(f"Analysis files saved in: {ANALYSIS_DIR.resolve()}")
    print(f"Processed: {len(results)} games")
    return results

if __name__ == "__main__":
    analyze_all(max_games=10, depth=10)
