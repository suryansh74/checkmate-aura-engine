"""
Module 1: Game Selector
Fetches PGNs and optionally sends them to the Analyzer API.
Default: 2 games for quick testing.
"""

import json
import os
import time
from pathlib import Path
import pandas as pd
import requests
import chess.pgn
import io

try:
    from tqdm import tqdm
except ImportError:
    tqdm = None

DATA_DIR = Path("data")
OUTPUT_DIR = Path("outputs/games")
ANALYSIS_DIR = Path("outputs/analysis")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)

ANALYZER_URL = os.environ.get("ANALYZER_URL", "http://localhost:3001/analyze")

def fetch_pgn(lichess_url: str) -> str:
    game_id = lichess_url.rstrip("/").split("/")[-1]
    url = f"https://lichess.org/game/export/{game_id}?evals=0&clocks=0"
    resp = requests.get(url, timeout=15)
    resp.raise_for_status()
    return resp.text

def send_to_analyzer(pgn: str, game_id: str) -> str | None:
    """Analyse the PGN and save the per-move CSV."""
    try:
        # local Stockfish by default; ANALYZER_MODE=api uses the Node API at ANALYZER_URL
        from modules.approval.full_dataset_stats import analyze_pgn_csv
        text = analyze_pgn_csv(pgn)
        csv_path = ANALYSIS_DIR / f"{game_id}.csv"
        csv_path.write_text(text)
        return str(csv_path)
    except Exception as e:
        print(f"Analyzer failed for {game_id}: {e}")
        return None

def select_games(csv_path: str, min_score: float = 5.0, max_games: int = 2, exclude_stalemate: bool = True, call_analyzer: bool = True):
    start_time = time.time()
    df = pd.read_csv(csv_path)
    filtered = df[df["score"] >= min_score].head(max_games)
    total = len(filtered)
    
    print(f"Found {total} games to process (score >= {min_score}, max_games={max_games})")
    print(f"Analyzer: {os.environ.get('ANALYZER_MODE', 'local') if call_analyzer else 'disabled'}\n")

    results = []
    failed = 0
    
    iterator = tqdm(filtered.iterrows(), total=total, desc="Selecting games", unit="game") if tqdm else filtered.iterrows()
    
    for idx, (_, row) in enumerate(iterator):
        site = row["site"]
        try:
            pgn_text = fetch_pgn(site)
            game = chess.pgn.read_game(io.StringIO(pgn_text))
            headers = dict(game.headers)
            game_id = site.rstrip("/").split("/")[-1]
            
            game_data = {
                "id": game_id,
                "site": site,
                "fen_before": row.get("fen", ""),
                "brilliant_san": row.get("san", ""),
                "score": float(row.get("score", 0)),
                "pgn": pgn_text,
                "white": headers.get("White", ""),
                "black": headers.get("Black", ""),
                "event": headers.get("Event", ""),
                "date": headers.get("Date", ""),
            }
            out_path = OUTPUT_DIR / f"{game_id}.json"
            with open(out_path, "w") as f:
                json.dump(game_data, f, indent=2)
            
            csv_path = None
            if call_analyzer:
                csv_path = send_to_analyzer(pgn_text, game_id)
            
            results.append({"json": str(out_path), "csv": csv_path})
        except Exception as e:
            failed += 1
            print(f"\nFailed {site}: {e}")

    elapsed = time.time() - start_time
    print(f"\nDone in {elapsed:.1f}s — {len(results)} succeeded, {failed} failed")
    print(f"JSON games: {OUTPUT_DIR}")
    print(f"CSV analysis: {ANALYSIS_DIR}")
    return results

if __name__ == "__main__":
    csv_file = DATA_DIR / "brilliant_moves.csv"  # adjust if your CSV name differs
    if not csv_file.exists():
        # try common names
        candidates = list(DATA_DIR.glob("*.csv"))
        if candidates:
            csv_file = candidates[0]
        else:
            print("No CSV found in data/")
            raise SystemExit(1)
    select_games(str(csv_file), max_games=2, call_analyzer=True)
