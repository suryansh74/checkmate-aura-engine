"""
Module 1: Game Selector
Lightweight — runs on 4-core CPU.
Input: filter config + local CSV path
Output: outputs/games/<id>.json
"""

import json
import os
from pathlib import Path
import pandas as pd
import requests
import chess.pgn
import io

DATA_DIR = Path("data")
OUTPUT_DIR = Path("outputs/games")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

def fetch_pgn(lichess_url: str) -> str:
    """Fetch full PGN from Lichess export API."""
    game_id = lichess_url.rstrip("/").split("/")[-1]
    url = f"https://lichess.org/game/export/{game_id}?evals=0&clocks=0"
    resp = requests.get(url, timeout=15)
    resp.raise_for_status()
    return resp.text

def select_games(csv_path: str, min_score: float = 5.0, max_games: int = 20, exclude_stalemate: bool = True):
    """
    Select high-score games from the Kaggle CSV.
    Does NOT download the full CSV — you provide the local path.
    """
    df = pd.read_csv(csv_path)
    filtered = df[df["score"] >= min_score].head(max_games)
    
    results = []
    for _, row in filtered.iterrows():
        site = row["site"]
        try:
            pgn_text = fetch_pgn(site)
            game = chess.pgn.read_game(io.StringIO(pgn_text))
            headers = dict(game.headers)
            game_id = site.rstrip("/").split("/")[-1]
            
            game_data = {
                "id": game_id,
                "site": site,
                "fen_before": row["fen"],
                "brilliant_san": row["san"],
                "score": float(row["score"]),
                "pgn": pgn_text,
                "white": headers.get("White", ""),
                "black": headers.get("Black", ""),
                "event": headers.get("Event", ""),
                "date": headers.get("Date", ""),
            }
            out_path = OUTPUT_DIR / f"{game_id}.json"
            with open(out_path, "w") as f:
                json.dump(game_data, f, indent=2)
            results.append(str(out_path))
        except Exception as e:
            print(f"Failed {site}: {e}")
    return results

if __name__ == "__main__":
    # Example usage (edit paths)
    csv = "data/brilliants_no_stalemates.csv"  # you place the file here
    if os.path.exists(csv):
        select_games(csv, min_score=8.0, max_games=10)
    else:
        print("Place the Kaggle CSV in data/ first")
