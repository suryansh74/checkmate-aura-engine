"""make status - where everything stands.   python -m modules.approval.status [--health]"""

import json
import os
import sys
from pathlib import Path

from modules.approval import stats_store as store

SELECTED_DIR = Path(os.environ.get("SELECTED_DIR", "outputs/selected"))
DATASET = Path(os.environ.get("DATASET", "data/brilliants_no_stalemates.csv"))



def local_engine_status() -> tuple[bool, str]:
    try:
        from modules.analysis.engine import find_stockfish, probe_version
        path = find_stockfish()
        v = probe_version(path)
        return v.startswith("Stockfish 17.1"), f"{v} ({path})"
    except Exception as e:
        return False, str(e)


def analyzer_up() -> bool:
    return local_engine_status()[0]


def main() -> int:
    if "--health" in sys.argv:
        ok, info = local_engine_status()
        print(f"Engine {'is READY' if ok else 'is NOT ready'}: {info}" + ("" if ok else "  -> run: ./setup.sh"))
        return 0 if ok else 1

    print(f"Dataset:         {'found' if DATASET.exists() else 'MISSING'}  {DATASET}")
    ok, info = local_engine_status()
    print(f"Engine:          {'READY' if ok else 'NOT READY  (run ./setup.sh)'}  {info}")

    with store.locked():
        rows = store.load()
    ok = [r for r in rows if r.get("analysis_status") == store.ANALYSIS_OK]
    failed = len(rows) - len(ok)
    ids = [int(store.num(r["id"])) for r in rows if r.get("id")]
    print(f"\nPart 1 - stats CSV ({store.STATS_PATH})")
    print(f"  games analysed: {len(ok)}   failed: {failed}   highest id: {max(ids) if ids else 0}")
    print(f"  with brilliants: {sum(store.num(r.get('total_brilliants')) > 0 for r in ok)}   "
          f"total brilliant moves: {int(sum(store.num(r.get('total_brilliants')) for r in ok))}")

    from modules.approval import decisions
    dec = decisions.load()
    accepted = sum(r["status"] == decisions.ACCEPTED for r in dec.values())
    rejected = sum(r["status"] == decisions.REJECTED for r in dec.values())
    selected = len(list(SELECTED_DIR.glob("*.csv"))) - sum((SELECTED_DIR / n).exists() for n in ("selected_games.csv", "decisions.csv"))
    print(f"\nPart 2 - selection ({SELECTED_DIR})")
    print(f"  accepted: {accepted}   rejected: {rejected}   available for the next `make select`: {len(ok) - accepted - rejected}")
    print(f"  selected + analysed games saved: {max(selected, 0)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
