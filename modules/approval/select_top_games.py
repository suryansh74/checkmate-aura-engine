"""
PART 2 - take the best games of the WHOLE persistent CSV and analyse them move by move.

    make select K=10          (= python -m modules.approval.select_top_games 10)

  1. Reads outputs/approval/full_game_stats.csv, drops games already accepted/rejected
     (outputs/selected/decisions.csv) and ranks the rest: highest short_score first, then most brilliants,
     then highest brilliant score, then best overall accuracy. (--ranking legacy / AURA_RANK=legacy: only the old
     criteria; rows without a short_score rank last until 'make backfill'.)
  2. For the top K: fetches the complete game from Lichess, runs the Analyzer (every move gets a
     type: book, brilliant, great, best, ... blunder) and saves
        outputs/selected/<game_id>.pgn
        outputs/selected/<game_id>.csv        per-move analysis = input for the story maker
        outputs/selected/selected_games.csv   index
  3. Games whose files already exist are reused, so running it again is cheap.
  A game Lichess/Analyzer permanently refuses (404, bad PGN) is rejected with a reason and the
  next best game takes its place. If Lichess/Analyzer is down the run just stops: run it again.
"""

import argparse
import csv
import os
from datetime import datetime
from pathlib import Path

from modules.approval import decisions
from modules.approval import full_dataset_stats as collector
from modules.approval import stats_store as store
from modules.approval.full_dataset_stats import GameFailed, TransientError

SELECTED_DIR = decisions.SELECTED_DIR
INDEX_PATH = SELECTED_DIR / "selected_games.csv"
INDEX_FIELDS = ["game_id", "id", "rank", "total_brilliants", "highest_brilliant_score",
                "overall_accuracy", "pgn_file", "analysis_file", "selected_at"]


RANKING = os.environ.get("AURA_RANK", "score").strip().lower()      # "score" (default) or "legacy"


def legacy_priority(r: dict):
    """Old ranking: most brilliants, then highest brilliant score, then accuracy, then dataset order."""
    return (-store.num(r.get("total_brilliants")), -store.num(r.get("highest_brilliant_score")),
            -store.num(r.get("overall_accuracy")), store.num(r.get("id")))


def priority(r: dict, mode: str | None = None):
    """Best first. Default: highest short_score, ties broken by the legacy criteria. Rows that have no short_score
    yet (analysed before the game-level fields existed; run 'make backfill') come after all scored rows, legacy order.
    mode="legacy" or AURA_RANK=legacy / '--ranking legacy' gives the old ranking only."""
    if (mode or RANKING) == "legacy":
        return legacy_priority(r)
    if r.get("short_score") in (None, ""):
        return (1, 0.0) + legacy_priority(r)
    return (0, -store.num(r.get("short_score"))) + legacy_priority(r)


def ranked_candidates(mode: str | None = None) -> tuple[list[dict], int, int]:
    """(ranked games still available, total analysed games, how many are excluded as decided)."""
    with store.locked():
        rows = store.load()
    ok = [r for r in rows if r.get("analysis_status") == store.ANALYSIS_OK]
    done = decisions.decided_ids()
    available = [r for r in ok if r["game_id"] not in done]
    return sorted(available, key=lambda r: priority(r, mode)), len(ok), len(ok) - len(available)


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


def process_game(r: dict, rank: int) -> str:
    """Fetch the full game, analyse it, save both. Returns 'done' or 'skipped'. Raises on failure."""
    gid = r["game_id"]
    SELECTED_DIR.mkdir(parents=True, exist_ok=True)
    pgn_path, csv_path = _paths(gid)
    if pgn_path.exists() and csv_path.exists():
        state = "skipped"
    else:
        pgn = collector.fetch_pgn(gid)
        analysis = collector.analyze_pgn_csv(pgn)
        _write_text_atomic(pgn_path, pgn)
        _write_text_atomic(csv_path, analysis)       # written last: its existence marks the game as done
        state = "done"
    if gid not in _indexed():
        _append_index({"game_id": gid, "id": r["id"], "rank": rank,
                       "total_brilliants": r.get("total_brilliants"),
                       "highest_brilliant_score": r.get("highest_brilliant_score"),
                       "overall_accuracy": r.get("overall_accuracy"),
                       "pgn_file": str(pgn_path), "analysis_file": str(csv_path),
                       "selected_at": datetime.now().isoformat(timespec="seconds")})
    return state


def run(top_k: int, mode: str | None = None) -> int:
    ranked, total, excluded = ranked_candidates(mode)
    unscored = sum(1 for r in ranked if r.get("short_score") in (None, ""))
    if unscored and (mode or RANKING) != "legacy":
        print(f"Note: {unscored} of {len(ranked)} available games have no short_score yet (they rank last). "
              f"Run 'make backfill N=2000' to fill the new columns.")
    print(f"{total} analysed games in the CSV, {excluded} already accepted/rejected, {len(ranked)} available "
          f"-> picking the top {top_k}")
    if not ranked:
        print("Nothing available. Run `make collect` to add more games.")
        return 1

    picked = []
    try:
        for r in ranked:
            if len(picked) >= top_k:
                break
            gid = r["game_id"]
            print(f"#{len(picked) + 1} {gid}  short_score={r.get('short_score') or '-'} brilliants={r.get('total_brilliants')} "
                  f"score={r.get('highest_brilliant_score')} accuracy={r.get('overall_accuracy')}", flush=True)
            try:
                state = process_game(r, len(picked) + 1)
            except GameFailed as e:
                decisions.mark_rejected(gid, f"unusable game: {e}")
                print(f"   cannot use this game ({e}) -> rejected, trying the next best")
                continue
            print(f"   {'already saved' if state == 'skipped' else 'fetched + analysed + saved'}")
            picked.append(r)
    except TransientError as e:
        print(f"\nStopped: {e}\nNothing is lost - run the same command again.")
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted. Finished games are saved - run the same command again.")
        return 1

    if len(picked) < top_k:
        print(f"Warning: only {len(picked)} of {top_k} games were available.")
    print(f"\nSelected {len(picked)} games -> {SELECTED_DIR}{os.sep}  (index: selected_games.csv)")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Best K not-yet-used games of the persistent CSV, fetched and analysed.")
    ap.add_argument("top_k", type=int, help="how many games to select")
    ap.add_argument("--ranking", choices=["score", "legacy"], help="score (default): by short_score; legacy: old ranking "
                    "(also AURA_RANK=legacy)")
    args = ap.parse_args()
    raise SystemExit(run(args.top_k, args.ranking))
