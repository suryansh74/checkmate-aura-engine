"""
Full-dataset stats collector (parallel + resumable batches).

- Uses ThreadPoolExecutor to hit the Analyzer API with multiple workers
- Tracks progress in a small state file so a graceful stop resumes correctly
- Each run writes a new CSV named with the current datetime
- Already-finished games (from any previous batch) are skipped
"""

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
import pandas as pd
import requests
from io import StringIO

ANALYZER_URL = "http://localhost:3001/analyze"
STATE_PATH = Path("outputs/approval/progress_state.json")
OUTPUT_DIR = Path("outputs/approval")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Tune this to your machine (8 cores / 16 threads → 4–6 workers is usually safe)
MAX_WORKERS = 4

def load_state() -> dict:
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text())
    return {"done_ids": [], "last_index": 0}

def save_state(state: dict):
    STATE_PATH.write_text(json.dumps(state, indent=2))

def load_all_done_ids() -> set:
    """Collect game_ids from every previous batch CSV + state file."""
    done = set()
    state = load_state()
    done.update(state.get("done_ids", []))
    for csv in OUTPUT_DIR.glob("full_game_stats_*.csv"):
        try:
            df = pd.read_csv(csv, usecols=["game_id"])
            done.update(df["game_id"].astype(str))
        except Exception:
            pass
    return done

def analyze_one(site: str) -> dict | None:
    game_id = site.rstrip("/").split("/")[-1]
    try:
        pgn_resp = requests.get(
            f"https://lichess.org/game/export/{game_id}?evals=0&clocks=0",
            timeout=20
        )
        pgn_resp.raise_for_status()
        # retry on 429
        for attempt in range(5):
            resp = requests.post(ANALYZER_URL, json={"pgn": pgn_resp.text}, timeout=600)
            if resp.status_code == 429:
                time.sleep(2 ** attempt)
                continue
            resp.raise_for_status()
            break
        else:
            raise Exception("Too many 429s")
        df = pd.read_csv(StringIO(resp.text))
        if df.empty:
            return None

        brilliants = df[df["classification"].str.contains("brilliant", case=False, na=False)]
        total_b = len(brilliants)
        white_b = len(brilliants[brilliants["side"] == "white"])
        black_b = len(brilliants[brilliants["side"] == "black"])

        total_moves = len(df)
        white_acc = df["white_accuracy"].iloc[0] if "white_accuracy" in df.columns else None
        black_acc = df["black_accuracy"].iloc[0] if "black_accuracy" in df.columns else None
        overall_acc = df["overall_accuracy"].iloc[0] if "overall_accuracy" in df.columns else None

        return {
            "game_id": game_id,
            "total_brilliants": total_b,
            "white_brilliants": white_b,
            "black_brilliants": black_b,
            "highest_brilliant_score": 0.0,  # join from dataset later if needed
            "avg_brilliant_score": 0.0,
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
    df = pd.read_csv(csv_path, usecols=["site"])
    unique_sites = df["site"].dropna().unique().tolist()
    print(f"Unique games in dataset: {len(unique_sites)}")

    done_ids = load_all_done_ids()
    print(f"Already finished (all batches): {len(done_ids)}")

    pending = [s for s in unique_sites if s.rstrip("/").split("/")[-1] not in done_ids]
    if max_games:
        pending = pending[:max_games]
    print(f"This run will process: {len(pending)} games with {MAX_WORKERS} workers\n")

    if not pending:
        print("Nothing left to do.")
        return

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = OUTPUT_DIR / f"full_game_stats_{timestamp}.csv"
    results = []
    state = load_state()

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {executor.submit(analyze_one, site): site for site in pending}
        for i, future in enumerate(as_completed(futures), 1):
            stats = future.result()
            if stats:
                results.append(stats)
                state["done_ids"].append(stats["game_id"])
                # write progress every 10 games
                if i % 10 == 0:
                    save_state(state)
                    pd.DataFrame(results).to_csv(out_path, index=False)
                    print(f"  progress saved ({i}/{len(pending)})")
            print(f"[{i}/{len(pending)}] done")

    # final write
    if results:
        pd.DataFrame(results).to_csv(out_path, index=False)
    save_state(state)
    print(f"\nBatch finished → {out_path}")
    print(f"Total finished so far: {len(load_all_done_ids())}")

if __name__ == "__main__":
    DATASET = "data/brilliants_no_stalemates.csv"
    # Set max_games=None for a full run, or a number for a test batch
    run(DATASET, max_games=None)
