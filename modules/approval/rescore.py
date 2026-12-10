"""Recompute short_score for every row of the stats CSV from its stored columns (no engine, no network).

    make rescore                                  (= python -m modules.approval.rescore)
    AURA_SHORT_WEIGHTS='{"sac_Q": 20}' make rescore     try other weights (JSON text or path to a JSON file)

Rows without the game-level columns (analysed before they existed) are left alone: run 'make backfill' for those.
"""

from modules.analysis import short_score
from modules.approval import stats_store as store


def run() -> int:
    store.ensure_header()
    with store.locked():
        rows = store.load()
        done = skipped = 0
        for r in rows:
            if r.get("analysis_status") != store.ANALYSIS_OK or r.get("result", "") == "" or r.get("only_move_count", "") == "":
                skipped += 1
                continue
            r["short_score"] = short_score.compute(r)[0]
            done += 1
        if done:
            store.save(rows)
    print(f"rescored {done} rows, {skipped} skipped (no game-level columns yet - run make backfill)")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
