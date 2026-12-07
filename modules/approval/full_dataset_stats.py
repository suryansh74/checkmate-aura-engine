"""
Full-dataset stats collector for Style 2 Approval.
- Reads brilliants_no_stalemates.csv (or any large brilliant CSV)
- Groups by game (site)
- Calls Analyzer API for each unique game
- Writes/appends to outputs/approval/full_game_stats.csv
- Resumable: skips games already present in the output CSV
"""

import json
import time
from pathlib import Path
import pandas as pd
import requests
from io import StringIO

ANALYZER_URL = "http://localhost:3001/analyze"
OUTPUT_PATH = Path("outputs/approval/full_game_stats.csv")
OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

def load_existing_ids() -> set:
    if not OUTPUT_PATH.exists():
        return set()
    try:
        df = pd.read_csv(OUTPUT_PATH, usecols=["game_id"])
        return set(df["game_id"].astype(str))
    except Exception:
        return set()

def analyze_one(pgn: str, game_id: str) -> dict | None:
    try:
        resp = requests.post(ANALYZER_URL, json={"pgn": pgn}, timeout=600)
        resp.raise_for_status()
        df = pd.read_csv(StringIO(resp.text))
        if df.empty:
            return None

        brilliants = df[df["classification"].str.contains("brilliant", case=False, na=False)]
        total_b = len(brilliants)
        white_b = len(brilliants[brilliants["side"] == "white"])
        black_b = len(brilliants[brilliants["side"] == "black"])

        # Dataset score is not in Analyzer CSV; leave 0 unless joined later
        highest = 0.0
        avg = 0.0

        total_moves = len(df)
        white_acc = df["white_accuracy"].iloc[0] if "white_accuracy" in df.columns else None
        black_acc = df["black_accuracy"].iloc[0] if "black_accuracy" in df.columns else None
        overall_acc = df["overall_accuracy"].iloc[0] if "overall_accuracy" in df.columns else None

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
        print(f"  failed {game_id}: {e}")
        return None

def run(csv_path: str, max_games: int | None = None):
    print(f"Reading {csv_path} ...")
    # Only need site column for unique games
    df = pd.read_csv(csv_path, usecols=["site"])
    unique_sites = df["site"].dropna().unique()
    print(f"Unique games in dataset: {len(unique_sites)}")

    done = load_existing_ids()
    print(f"Already processed: {len(done)}")

    pending = [s for s in unique_sites if s.rstrip("/").split("/")[-1] not in done]
    if max_games:
        pending = pending[:max_games]
    print(f"Remaining to process: {len(pending)}\n")

    results = []
    for i, site in enumerate(pending, 1):
        game_id = site.rstrip("/").split("/")[-1]
        print(f"[{i}/{len(pending)}] {game_id}")
        try:
            pgn_resp = requests.get(
                f"https://lichess.org/game/export/{game_id}?evals=0&clocks=0",
                timeout=15
            )
            pgn_resp.raise_for_status()
            stats = analyze_one(pgn_resp.text, game_id)
            if stats:
                results.append(stats)
                # append immediately so progress is saved
                pd.DataFrame([stats]).to_csv(
                    OUTPUT_PATH, mode="a", header=not OUTPUT_PATH.exists(), index=False
                )
        except Exception as e:
            print(f"  skip {game_id}: {e}")
        time.sleep(0.3)  # be nice to Lichess

    print(f"\nFinished. Total rows in {OUTPUT_PATH}: {len(load_existing_ids())}")

if __name__ == "__main__":
    # Change the path to your local copy of the dataset
    DATASET = "data/brilliants_no_stalemates.csv"
    run(DATASET, max_games=None)  # set a number if you want to test first
