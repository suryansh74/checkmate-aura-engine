"""
Full-dataset stats collector (resumable).

  dataset CSV (site, score, ...)  ->  Lichess PGN  ->  Analyzer API  ->  outputs/approval/full_game_stats.csv

- Games get a stable `id` = their position in the dataset (first appearance of each game).
  Do not re-order the dataset file between runs.
- Resume = every dataset game not yet in the stats CSV, in dataset order. Stop it any way you like
  (Ctrl+C, kill, crash, reboot): re-run the same command and it carries on, appending to the same CSV.
- highest/avg brilliant score come from the dataset's own `score` column (grouped per game).
- Games that Lichess/Analyzer permanently reject (404, bad PGN) are saved as analysis_status=failed
  and skipped; use --retry-failed to try them again.
- If Lichess/Analyzer is unreachable or rate-limits too long, the run stops cleanly (nothing marked failed).

Usage:
  python -m modules.approval.full_dataset_stats data/brilliants_no_stalemates.csv [--max-games N] [--retry-failed]
"""

import argparse
import os
import time
from io import StringIO

import pandas as pd
import requests

from modules.approval import stats_store as store

ANALYZER_URL = os.environ.get("ANALYZER_URL", "http://localhost:3001/analyze")
LICHESS_EXPORT = "https://lichess.org/game/export/{game_id}?evals=0&clocks=0"
LICHESS_DELAY = float(os.environ.get("LICHESS_DELAY", "0.3"))


class TransientError(Exception):
    """Service unreachable / rate-limited: stop the run, do not mark the game failed."""


class GameFailed(Exception):
    """Permanent problem with this game (404, invalid PGN)."""


def _request(method: str, url: str, *, retries: int = 5, **kwargs) -> requests.Response:
    for attempt in range(retries):
        try:
            resp = requests.request(method, url, **kwargs)
        except (requests.ConnectionError, requests.Timeout) as e:
            raise TransientError(f"{url} unreachable: {e}")
        if resp.status_code == 429 or resp.status_code >= 500:
            wait = float(resp.headers.get("Retry-After", 60 if "lichess" in url else 5 * (attempt + 1)))
            print(f"  {resp.status_code} from {url.split('/')[2]}, waiting {wait:.0f}s ({attempt + 1}/{retries})")
            time.sleep(wait)
            continue
        if resp.status_code in (400, 404):
            raise GameFailed(f"{resp.status_code} {resp.text[:120]!r}")
        resp.raise_for_status()
        return resp
    raise TransientError(f"{url} kept failing, giving up for now")


def fetch_pgn(game_id: str) -> str:
    return _request("GET", LICHESS_EXPORT.format(game_id=game_id), timeout=20).text


def analyze_pgn(pgn: str) -> pd.DataFrame:
    resp = _request("POST", ANALYZER_URL, json={"pgn": pgn}, timeout=600)
    df = pd.read_csv(StringIO(resp.text))
    if df.empty:
        raise GameFailed("analyzer returned no moves")
    return df


def build_stats(df: pd.DataFrame) -> dict:
    brilliants = df[df["classification"].astype(str).str.lower() == "brilliant"]

    def first(col):
        return df[col].iloc[0] if col in df.columns else ""

    return {
        "total_brilliants": len(brilliants),
        "white_brilliants": int((brilliants["side"] == "white").sum()),
        "black_brilliants": int((brilliants["side"] == "black").sum()),
        "total_moves": len(df),
        "white_accuracy": first("white_accuracy"),
        "black_accuracy": first("black_accuracy"),
        "overall_accuracy": first("overall_accuracy"),
    }


def load_games(dataset_path: str) -> list[dict]:
    """One entry per unique game, in dataset order, with its score stats from the dataset."""
    df = pd.read_csv(dataset_path, usecols=lambda c: c in ("site", "score"))
    df = df.dropna(subset=["site"])
    df["game_id"] = df["site"].astype(str).str.rstrip("/").str.split("/").str[-1]
    df["score"] = pd.to_numeric(df["score"], errors="coerce").fillna(0) if "score" in df else 0.0
    grouped = df.groupby("game_id", sort=False)["score"].agg(["max", "mean"])
    return [
        {"id": i, "game_id": gid, "highest": float(row["max"]), "avg": round(float(row["mean"]), 2)}
        for i, (gid, row) in enumerate(grouped.iterrows(), start=1)
    ]


def run(dataset_path: str, max_games: int | None = None, retry_failed: bool = False,
        migrate_only: bool = False) -> None:
    print(f"Reading {dataset_path} ...")
    games = load_games(dataset_path)
    print(f"Unique games in dataset: {len(games)}")

    summary = store.migrate({g["game_id"]: g for g in games})
    if summary["rows"]:
        print(f"Existing CSV: {summary['rows']} rows | ids filled {summary['ids_filled']} | "
              f"scores filled {summary['scores_filled']} | not in dataset {summary['not_in_dataset']}"
              + (" (original saved as .bak)" if summary["changed"] else ""))
    if migrate_only:
        return
    if retry_failed:
        print(f"Re-queued {store.delete_failed()} failed games")
    done = store.done_game_ids()
    todo = [g for g in games if g["game_id"] not in done]   # dataset order, fills any gaps

    print(f"{len(todo)} games remaining" + (f", next id {todo[0]['id']}" if todo else ""))
    if max_games:
        todo = todo[:max_games]

    saved = failed = 0
    try:
        for n, g in enumerate(todo, 1):
            print(f"[{n}/{len(todo)}] id={g['id']} {g['game_id']}")
            row = {"id": g["id"], "game_id": g["game_id"],
                   "highest_brilliant_score": g["highest"], "avg_brilliant_score": g["avg"]}
            try:
                stats = build_stats(analyze_pgn(fetch_pgn(g["game_id"])))
                row.update(stats, analysis_status=store.ANALYSIS_OK)
                print(f"  {stats['total_brilliants']} brilliants, overall accuracy {stats['overall_accuracy']}")
                saved += 1
            except GameFailed as e:
                print(f"  failed (saved as failed): {e}")
                row.update(analysis_status=store.ANALYSIS_FAILED)
                failed += 1
            store.append_row(row)  # flushed to disk right now
            time.sleep(LICHESS_DELAY)
    except TransientError as e:
        print(f"\nStopped: {e}\nProgress is saved - run the same command again to continue.")
        return
    except KeyboardInterrupt:
        print("\nInterrupted. Progress is saved - run the same command again to continue.")
        return
    print(f"\nFinished. saved={saved} failed={failed} next id={store.next_id()}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", nargs="?", default="data/brilliants_no_stalemates.csv")
    ap.add_argument("--max-games", type=int)
    ap.add_argument("--retry-failed", action="store_true")
    ap.add_argument("--migrate-only", action="store_true",
                    help="upgrade an existing CSV (ids, story columns, dataset scores) and exit")
    args = ap.parse_args()
    run(args.dataset, args.max_games, args.retry_failed, args.migrate_only)
