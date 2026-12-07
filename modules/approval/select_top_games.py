"""
PART 2 - pick the best games from the persistent CSV and analyse them move by move.

    python -m modules.approval.select_top_games BATCH_SIZE TOP_K

  1. Takes the next BATCH_SIZE games from outputs/approval/full_game_stats.csv, starting after the
     counter (outputs/selected/counter.json, initially 0 = start of the file).
  2. Ranks them: most brilliants, then highest brilliant score, then best overall accuracy.
  3. For the top TOP_K: fetches the complete game from Lichess again, runs the Analyzer
     (every move gets a type: book, brilliant, great, best, ... blunder) and saves
        outputs/selected/<game_id>.pgn
        outputs/selected/<game_id>.csv      (per-move analysis, input for the story part)
        outputs/selected/selected_games.csv (index of everything selected so far)
  4. Only when the whole batch is done does the counter move forward.

Example:  `... 100 10` uses games 1-100; then `... 50 3` uses games 101-150.
If a run is interrupted (Lichess/Analyzer down, Ctrl+C) the counter does NOT move: run the same
command again and finished games are skipped.
"""

import argparse
import csv
import json
import os
from datetime import datetime
from pathlib import Path

from modules.approval import stats_store as store
from modules.approval.full_dataset_stats import (
    GameFailed, TransientError, analyze_pgn_csv, fetch_pgn,
)

SELECTED_DIR = Path(os.environ.get("SELECTED_DIR", "outputs/selected"))
COUNTER_PATH = SELECTED_DIR / "counter.json"
INDEX_PATH = SELECTED_DIR / "selected_games.csv"
INDEX_FIELDS = ["game_id", "id", "batch_first_id", "batch_last_id", "rank_in_batch",
                "total_brilliants", "highest_brilliant_score", "overall_accuracy",
                "pgn_file", "analysis_file", "selected_at"]


def read_counter() -> int:
    try:
        return int(json.loads(COUNTER_PATH.read_text())["last_id"])
    except (FileNotFoundError, KeyError, ValueError, json.JSONDecodeError):
        return 0


def write_counter(last_id: int) -> None:
    SELECTED_DIR.mkdir(parents=True, exist_ok=True)
    tmp = COUNTER_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps({"last_id": last_id, "updated": datetime.now().isoformat(timespec="seconds")}))
    os.replace(tmp, COUNTER_PATH)


def priority(r: dict):
    """Best first: most brilliants, then highest brilliant score, then accuracy, then dataset order."""
    return (-store.num(r.get("total_brilliants")), -store.num(r.get("highest_brilliant_score")),
            -store.num(r.get("overall_accuracy")), store.num(r.get("id")))


def next_batch(batch_size: int, last_id: int) -> list[dict]:
    with store.locked():
        rows = store.load()
    ok = [r for r in rows
          if r.get("analysis_status") == store.ANALYSIS_OK and r.get("id") and int(store.num(r["id"])) > last_id]
    ok.sort(key=lambda r: int(store.num(r["id"])))
    return ok[:batch_size]


def _paths(game_id: str) -> tuple[Path, Path]:
    return SELECTED_DIR / f"{game_id}.pgn", SELECTED_DIR / f"{game_id}.csv"


def _indexed() -> set[str]:
    if not INDEX_PATH.exists():
        return set()
    with open(INDEX_PATH, newline="", encoding="utf-8") as f:
        return {r["game_id"] for r in csv.DictReader(f)}


def _append_index(row: dict) -> None:
    new = not INDEX_PATH.exists() or INDEX_PATH.stat().st_size == 0
    with open(INDEX_PATH, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=INDEX_FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)
        f.flush()
        os.fsync(f.fileno())


def _write_text_atomic(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    os.replace(tmp, path)


def process_game(r: dict, rank: int, first_id: int, last_id: int) -> str:
    """Fetch the full game, analyse it, save both. Returns 'done' / 'skipped'. Raises on failure."""
    gid = r["game_id"]
    SELECTED_DIR.mkdir(parents=True, exist_ok=True)
    pgn_path, csv_path = _paths(gid)
    if pgn_path.exists() and csv_path.exists():
        return "skipped"
    pgn = fetch_pgn(gid)
    analysis = analyze_pgn_csv(pgn)
    _write_text_atomic(pgn_path, pgn)
    _write_text_atomic(csv_path, analysis)       # written last: its existence marks the game as done
    if gid not in _indexed():
        _append_index({"game_id": gid, "id": r["id"], "batch_first_id": first_id, "batch_last_id": last_id,
                       "rank_in_batch": rank, "total_brilliants": r.get("total_brilliants"),
                       "highest_brilliant_score": r.get("highest_brilliant_score"),
                       "overall_accuracy": r.get("overall_accuracy"),
                       "pgn_file": str(pgn_path), "analysis_file": str(csv_path),
                       "selected_at": datetime.now().isoformat(timespec="seconds")})
    return "done"


def run(batch_size: int, top_k: int, allow_partial: bool = False, from_id: int | None = None) -> int:
    if top_k > batch_size:
        print(f"TOP_K ({top_k}) cannot be bigger than BATCH_SIZE ({batch_size}).")
        return 2
    last_id = read_counter() if from_id is None else from_id
    batch = next_batch(batch_size, last_id)
    if not batch:
        print(f"No new games after id {last_id}. Run the collector (full_dataset_stats) to add more.")
        return 1
    if len(batch) < batch_size and not allow_partial:
        print(f"Only {len(batch)} new games after id {last_id}, need {batch_size}. "
              f"Run the collector for more, or add --allow-partial.")
        return 1

    first_id, batch_last = int(store.num(batch[0]["id"])), int(store.num(batch[-1]["id"]))
    ranked = sorted(batch, key=priority)
    print(f"Batch: {len(batch)} games, ids {first_id}..{batch_last}  ->  picking top {top_k}")

    picked, rank = [], 0
    try:
        for r in ranked:
            if len(picked) >= top_k:
                break
            rank += 1
            gid = r["game_id"]
            print(f"#{rank} {gid}  brilliants={r.get('total_brilliants')} score={r.get('highest_brilliant_score')} "
                  f"accuracy={r.get('overall_accuracy')}", flush=True)
            try:
                state = process_game(r, len(picked) + 1, first_id, batch_last)
            except GameFailed as e:
                print(f"   cannot use this game ({e}); trying the next best")
                continue
            print(f"   {'already saved' if state == 'skipped' else 'fetched + analysed + saved'}")
            picked.append(r)
    except TransientError as e:
        print(f"\nStopped: {e}\nCounter NOT moved (still {last_id}). Run the same command again to continue.")
        return 1
    except KeyboardInterrupt:
        print(f"\nInterrupted. Counter NOT moved (still {last_id}). Run the same command again to continue.")
        return 1

    if len(picked) < top_k:
        print(f"Warning: only {len(picked)} of {top_k} games were usable in this batch.")
    write_counter(batch_last)
    print(f"\nSelected {len(picked)} games -> {SELECTED_DIR}{os.sep}   Counter is now {batch_last}; "
          f"the next run starts after id {batch_last}.")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Pick the top K games out of the next BATCH_SIZE games and analyse them.")
    ap.add_argument("batch_size", type=int, help="how many games of the persistent CSV to look at")
    ap.add_argument("top_k", type=int, help="how many of those to keep (best first)")
    ap.add_argument("--allow-partial", action="store_true", help="accept a batch smaller than BATCH_SIZE")
    ap.add_argument("--from-id", type=int, help="ignore the counter and start after this id")
    a = ap.parse_args()
    raise SystemExit(run(a.batch_size, a.top_k, a.allow_partial, a.from_id))
