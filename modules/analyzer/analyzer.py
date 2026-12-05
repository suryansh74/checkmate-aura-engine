"""
Module 2: Analyzer
Reads game.json from Module 1.
Analyzes full game with Stockfish to find all key/brilliant moments.
Lightweight — runs on 4-core CPU (Stockfish must be installed).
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

# Path to Stockfish binary — change if needed
STOCKFISH_PATH = os.environ.get("STOCKFISH_PATH", "stockfish")

def get_engine():
    try:
        engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH)
        engine.configure({"Threads": 2, "Hash": 64})  # light settings for 4-core
        return engine
    except Exception as e:
        raise RuntimeError(f"Could not start Stockfish at '{STOCKFISH_PATH}'. Install it and set STOCKFISH_PATH if needed. Error: {e}")

def is_brilliant(prev_score, curr_score, move, board):
    """Simple brilliant detector based on evaluation swing + sacrifice heuristic."""
    if prev_score is None or curr_score is None:
        return False
    # Mate scores
    if curr_score.is_mate() or prev_score.is_mate():
        return True
    # Big centipawn swing in player's favor after a non-obvious move
    delta = curr_score.score(mate_score=10000) - prev_score.score(mate_score=10000)
    if abs(delta) > 200:  # 2+ pawn swing
        # Extra check for material sacrifice
        if board.is_capture(move) and delta > 100:
            return True
        if delta > 300:
            return True
    return False

def analyze_game(game_json_path: Path, engine, depth: int = 12):
    with open(game_json_path) as f:
        data = json.load(f)
    
    pgn_text = data["pgn"]
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    board = game.board()
    
    key_moments = []
    prev_info = None
    ply = 0
    
    for move in game.mainline_moves():
        ply += 1
        # Analyze position before the move
        info = engine.analyse(board, chess.engine.Limit(depth=depth))
        score = info["score"].white() if board.turn == chess.WHITE else info["score"].black()
        
        san = board.san(move)
        is_brill = False
        if prev_info is not None:
            prev_score = prev_info["score"].white() if not board.turn else prev_info["score"].black()
            is_brill = is_brilliant(prev_score, score, move, board)
        
        if is_brill or (score.is_mate() and score.mate() and abs(score.mate()) <= 5):
            key_moments.append({
                "ply": ply,
                "san": san,
                "fen": board.fen(),
                "type": "brilliant" if is_brill else "mate",
                "score_cp": score.score(mate_score=10000) if not score.is_mate() else None,
                "mate": score.mate() if score.is_mate() else None,
            })
        
        board.push(move)
        prev_info = info
    
    analysis = {
        "id": data["id"],
        "site": data["site"],
        "white": data.get("white"),
        "black": data.get("black"),
        "total_brilliants": len([m for m in key_moments if m["type"] == "brilliant"]),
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

def analyze_all(max_games: int = 10, depth: int = 12):
    game_files = list(GAMES_DIR.glob("*.json"))[:max_games]
    if not game_files:
        print("No game JSON files found in outputs/games/")
        return
    
    print(f"Analyzing {len(game_files)} games with Stockfish (depth={depth})...")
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
    analyze_all(max_games=10, depth=12)
