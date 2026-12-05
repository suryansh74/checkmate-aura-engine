"""
Module 2: Analyzer (WintrCat-style, both sides)
Detects brilliant moves for White AND Black.
Outputs both JSON and CSV (one row per brilliant move).
"""

import json
import os
import csv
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
CSV_PATH = ANALYSIS_DIR / "brilliants.csv"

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
    hanging = []
    for piece_type in [chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN]:
        for sq in board.pieces(piece_type, color):
            piece = board.piece_at(sq)
            attackers = board.attackers(not color, sq)
            if not attackers:
                continue
            defenders = board.attackers(color, sq)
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
    score = 0
    for sq, piece in hanging_pieces:
        val = PIECE_VALUES[piece.piece_type]
        attackers = list(board_after.attackers(not piece.color, sq))
        score += val * 10
        score += len(attackers) * 8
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
    if after_val <= before_val:
        return False, 0, []

    try:
        info = engine.analyse(board_after, chess.engine.Limit(depth=depth))
        pov_score = info["score"].pov(color)
        if pov_score.is_mate():
            if pov_score.mate() is not None and pov_score.mate() < 0:
                return False, 0, []
        else:
            cp = pov_score.score(mate_score=10000)
            if cp < -200:
                return False, 0, []
    except Exception:
        return False, 0, []

    b_score = brilliancy_score(hanging_after, board_after)
    return True, b_score, hanging_after

def ply_to_move_number(ply: int, is_white: bool) -> str:
    """Convert ply to chess move number string like '25.' or '25...'"""
    move_num = (ply + 1) // 2
    return f"{move_num}." if is_white else f"{move_num}..."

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
            is_white = board.turn == chess.WHITE
            san = board.san(move)
            move_number = ply_to_move_number(ply, is_white)
            side = "white" if is_white else "black"
            key_moments.append({
                "ply": ply,
                "move_number": move_number,
                "san": san,
                "side": side,
                "fen": board.fen(),
                "type": "brilliant",
                "brilliancy_score": b_score,
                "hanging_count": len(hanging),
            })
        board.push(move)

    # Sort by ply (game order)
    key_moments.sort(key=lambda x: x["ply"])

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

    # Append to CSV
    csv_exists = CSV_PATH.exists()
    with open(CSV_PATH, "a", newline="") as csvfile:
        fieldnames = [
            "game_id", "site", "white", "black",
            "move_number", "ply", "san", "side",
            "brilliancy_score", "hanging_count", "fen", "type"
        ]
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        if not csv_exists:
            writer.writeheader()
        for m in key_moments:
            writer.writerow({
                "game_id": data["id"],
                "site": data["site"],
                "white": data.get("white", ""),
                "black": data.get("black", ""),
                "move_number": m["move_number"],
                "ply": m["ply"],
                "san": m["san"],
                "side": m["side"],
                "brilliancy_score": m["brilliancy_score"],
                "hanging_count": m["hanging_count"],
                "fen": m["fen"],
                "type": m["type"],
            })

    return str(out_path)

def analyze_all(max_games: int = 10, depth: int = 10):
    # Clear old CSV
    if CSV_PATH.exists():
        CSV_PATH.unlink()

    game_files = list(GAMES_DIR.glob("*.json"))[:max_games]
    if not game_files:
        print("No game JSON files found in outputs/games/")
        return

    print(f"Analyzing {len(game_files)} games (both sides + CSV output)...")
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
    print(f"JSON files in: {ANALYSIS_DIR.resolve()}")
    print(f"CSV file: {CSV_PATH.resolve()}")
    print(f"Processed: {len(results)} games")
    return results

if __name__ == "__main__":
    analyze_all(max_games=10, depth=10)
