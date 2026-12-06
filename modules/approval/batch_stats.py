"""
Batch stats for Style 2 Approval.
Calls the Analyzer API for each game and collects:
- total_brilliants, white_brilliants, black_brilliants
- highest_brilliant_score, avg_brilliant_score
- total_moves
- white_accuracy, black_accuracy, overall_accuracy
"""

import json
import time
from pathlib import Path
import pandas as pd
import requests

ANALYZER_URL = "http://localhost:3001/analyze"
OUTPUT_DIR = Path("outputs/approval")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

def analyze_game(pgn: str, game_id: str) -> dict | None:
    try:
        resp = requests.post(ANALYZER_URL, json={"pgn": pgn}, timeout=600)
        resp.raise_for_status()
        # API returns CSV
        lines = resp.text.strip().splitlines()
        if len(lines) < 2:
            return None
        header = lines[0].split(",")
        rows = [line.split(",") for line in lines[1:]]
        df = pd.DataFrame(rows, columns=[h.strip('"') for h in header])
        
        # Count brilliants
        brilliants = df[df["classification"].str.contains("brilliant", case=False, na=False)]
        total_b = len(brilliants)
        white_b = len(brilliants[brilliants["side"] == "white"])
        black_b = len(brilliants[brilliants["side"] == "black"])
        
        # Scores (if present; otherwise 0)
        scores = pd.to_numeric(brilliants.get("score", pd.Series([0]*total_b)), errors="coerce").fillna(0)
        highest = float(scores.max()) if total_b else 0.0
        avg = float(scores.mean()) if total_b else 0.0
        
        total_moves = len(df)
        
        # Real accuracies from Analyzer CSV (same value on every row)
        white_acc = df["white_accuracy"].iloc[0] if "white_accuracy" in df.columns and len(df) else None
        black_acc = df["black_accuracy"].iloc[0] if "black_accuracy" in df.columns and len(df) else None
        overall_acc = df["overall_accuracy"].iloc[0] if "overall_accuracy" in df.columns and len(df) else None

        return {
            "game_id": game_id,
            "total_brilliants": total_b,
            "white_brilliants": white_b,
            "black_brilliants": black_b,
            "highest_brilliant_score": highest,
            "avg_brilliant_score": avg,
            "total_moves": total_moves,
            "white_accuracy": white_acc,
            "black_accuracy": black_acc,
            "overall_accuracy": overall_acc,
        }
    except Exception as e:
        print(f"Failed {game_id}: {e}")
        return None

def run_batch(games_dir: Path = Path("outputs/games"), max_games: int = 2):
    json_files = list(games_dir.glob("*.json"))[:max_games]
    print(f"Processing {len(json_files)} games via Analyzer API...\n")
    
    results = []
    for jf in json_files:
        data = json.loads(jf.read_text())
        game_id = data["id"]
        pgn = data["pgn"]
        print(f"Analyzing {game_id}...")
        stats = analyze_game(pgn, game_id)
        if stats:
            results.append(stats)
            print(f"  → {stats['total_brilliants']} brilliants")
    
    if results:
        out = OUTPUT_DIR / "game_stats.csv"
        pd.DataFrame(results).to_csv(out, index=False)
        print(f"\nSaved → {out}")
    return results

if __name__ == "__main__":
    run_batch(max_games=2)
