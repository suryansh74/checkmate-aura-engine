"""
Module 2: Analyzer (WintrCat-style, both sides)
Reads game.json from Module 1.
Detects brilliant moves for BOTH White and Black using hanging-piece
+ material sacrifice logic (inspired by WintrCat).
Stockfish confirms the position stays reasonable.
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
    """Pieces of `color` that are hanging after a move."""
    hanging = []
    for sq in board.pieces(chess.PAWN, color) | board.pieces(chess.KNIGHT, color) | \
              board.pieces(chess.BISHOP, color) | board.pieces(chess.ROOK, color) | \
              board.pieces(chess.QUEEN, color):
        piece = board.piece_at(sq)
        attackers = board.attackers(not color, sq)
        if not attackers:
            continue
        defenders = board.attackers(color, sq)
        # Hanging if more attackers than defenders OR attacked by cheaper piece
        if len(attackers) > len(defenders):
            hanging.append((sq, piece))
            continue
        min_att_val = min(
            (PIECE_VALUES[board.piece_at(a).piece_type] for a in attackers if board.piece_at(a)),
            default=99
        )
        if min_att_val < PIECE_VALUES[piece.piece_type]:
            hanging.append((sq, piece))
    return hanging

def brilliancy_score(hanging_pieces, board_after: chess.Board):
    """Score based on material sacrificed and capture options."""
    score = 0
    for sq, piece in hanging_pieces:
        val = PIECE_VALUES[piece.piece_type]
        attackers = list(board_after.attackers(not piece.color, sq))
        score += val * 10
        score += len(attackers) * 8          # more ways to capture = more brilliant
        # Bonus if any attacker is much cheaper
        for a in attackers:
            att_piece = board_after.piece_at(a)
            if att_piece and PIECE_VALUES[att_piece.piece_type] < val:
                score += 15
    return score

def is_brilliant_move(board_before: chess.Board, move: chess.Move, engine, depth: int = 10):
    color = board_before.turn
    board_after = board_before.copy()
    board_after.push(move)

    hanging_before = get_hanging_pieces(board_before, color)
    hanging_after = get_hanging_pieces(board_after, color)

    if not hanging_after:
        return False, 0, []

    before_val = sum(PIECE_VALUES[p.piece_type] for _, p in hanging_before)
    after_val = sum(PIECE_VALUES[p.piece_type] for _, p in hanging_after)
    # Must increase hanging material (real sacrifice)
    if after_val <= before_val:
        return False, 0, []

    # Stockfish check: position should not become clearly bad
    try:
        info = engine.analyse(board_after, chess.engine.Limit(depth=depth))
        pov_score = info["score"].pov(color)
        if pov_score.is_mate():
            if pov_score.mate() is not None and pov_score.mate() < 0:
                return False, 0, []
        else:
            cp = pov_score.score(mate_score=10000)
            if cp < -150:  # allow a bit more leeway than before
                return False, 0, []
    except Exception:
        return False, 0, []

    b_score = brilliancy_score(hanging_after, board_after)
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
            side = "white" if board.turn == chess.WHITE else "black"
            key_moments.append({
                "ply": ply,
                "san": san,
                "side": side,
                "fen": board.fen(),
                "type": "brilliant",
                "brilliancy_score": b_score,
                "hanging_count": len(hanging),
            })
        board.push(move)

    key_moments.sort(key=lambda x: x["brilliancy_score"], reverse=True)

    white_brills = sum(1 for m in key_moments if m["side"] == "white")
    black_brills = sum(1 for m in key_moments if m["side"] == "black")

    analysis = {
        "id": data["id"],
        "site": data["site"],
        "white": data.get("white"),
        "black": data.get("black"),
        "total_brilliants": len(key_moments),
        "white_brilliants": white_brills,
        "black_brilliants": black_brills,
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

    print(f"Analyzing {len(game_files)} games (WintrCat-style, both sides, depth={depth})...")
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
