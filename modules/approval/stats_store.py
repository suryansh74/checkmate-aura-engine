"""
Game Stats store (CSV) shared by the collector and the story services.

The CSV is the single source of truth:
  - resume point  = dataset games whose game_id is not in the file yet (so gaps get filled too)
  - every write goes through a file lock, so the collector (appending) and the
    story services (updating status) can run at the same time safely
  - appends are flushed + fsync'ed per game; updates are atomic (temp file + rename)
So Ctrl+C, kill -9 or a power cut can at worst lose the one game being analysed.
"""

import csv
import os
import shutil
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

STATS_PATH = Path(os.environ.get("STATS_CSV", "outputs/approval/full_game_stats.csv"))
LOCK_PATH = STATS_PATH.with_name(STATS_PATH.name + ".lock")
COUNTER_PATH = STATS_PATH.with_name("last_counter.txt")  # cache only, CSV wins

FIELDS = [
    "id", "game_id", "analysis_status",
    "total_brilliants", "white_brilliants", "black_brilliants",
    "highest_brilliant_score", "avg_brilliant_score",
    "total_moves", "white_accuracy", "black_accuracy", "overall_accuracy",
    "story_status", "story_rank", "story_attempts",
]

ANALYSIS_OK, ANALYSIS_FAILED = "ok", "failed"
PENDING, IN_PROGRESS, APPROVED, REJECTED = "pending", "in_progress", "approved", "rejected"


def _acquire(f) -> None:
    if sys.platform == "win32":
        f.seek(0)
        while True:
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)  # blocks ~10s, then raises
                return
            except OSError:
                time.sleep(0.1)
    else:
        fcntl.flock(f, fcntl.LOCK_EX)


def _release(f) -> None:
    if sys.platform == "win32":
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(f, fcntl.LOCK_UN)


@contextmanager
def locked():
    """Exclusive lock for the stats CSV. Do not nest. Works on Windows and Linux/macOS."""
    STATS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK_PATH, "a+b") as lock:
        _acquire(lock)
        try:
            yield
        finally:
            _release(lock)


def _num(value, default=0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _read() -> list[dict]:
    if not STATS_PATH.exists() or STATS_PATH.stat().st_size == 0:
        return []
    with open(STATS_PATH, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _write_atomic(rows: list[dict]) -> None:
    fd, tmp = tempfile.mkstemp(dir=STATS_PATH.parent, prefix=".stats-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
            writer.writeheader()
            for r in rows:
                writer.writerow({k: r.get(k, "") for k in FIELDS})
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(8):
            try:
                os.replace(tmp, STATS_PATH)
                break
            except PermissionError:  # Windows: file briefly open elsewhere
                if attempt == 7:
                    raise
                time.sleep(0.25)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _write_counter(next_id: int) -> None:
    tmp = COUNTER_PATH.with_suffix(".tmp")
    tmp.write_text(str(next_id))
    os.replace(tmp, COUNTER_PATH)


def _next_id(rows: list[dict]) -> int:
    return max((int(_num(r.get("id"))) for r in rows), default=0) + 1


# Public aliases: use inside `with locked():` (they do not lock by themselves)
load = _read
save = _write_atomic


def backup(keep: int = 10) -> Path | None:
    """Copy the current CSV into backups/ with a timestamp; keep only the newest `keep`."""
    if not STATS_PATH.exists():
        return None
    folder = STATS_PATH.parent / "backups"
    folder.mkdir(exist_ok=True)
    dest = folder / f"{STATS_PATH.stem}-{datetime.now():%Y%m%d-%H%M%S}.csv"
    shutil.copy2(STATS_PATH, dest)
    for old in sorted(folder.glob(f"{STATS_PATH.stem}-*.csv"))[:-keep]:
        old.unlink()
    return dest


def summary() -> dict:
    with locked():
        rows = _read()
    out = {"path": str(STATS_PATH), "rows": len(rows),
           "analysis_ok": sum(r.get("analysis_status") == ANALYSIS_OK for r in rows),
           "analysis_failed": sum(r.get("analysis_status") == ANALYSIS_FAILED for r in rows)}
    for st in (PENDING, IN_PROGRESS, APPROVED, REJECTED):
        out[st] = sum(r.get("story_status") == st for r in rows)
    return out


# ------------------------------------------------------------- migration ---

def migrate(game_lookup: dict[str, dict]) -> dict:
    """
    Upgrade an existing stats CSV in place, WITHOUT re-analysing anything:
      - adds the new columns (id, analysis_status, story_*)
      - fills `id` from the dataset order, and the brilliant scores from the dataset
        for rows that still have 0 / 0
    game_lookup: game_id -> {"id": int, "highest": float, "avg": float}
    Idempotent. The original file is kept once as <name>.bak before the first change.
    """
    summary = {"rows": 0, "ids_filled": 0, "scores_filled": 0, "not_in_dataset": 0, "changed": False}
    with locked():
        rows = _read()
        summary["rows"] = len(rows)
        if not rows:
            return summary
        with open(STATS_PATH, newline="", encoding="utf-8") as f:
            header = next(csv.reader(f), [])
        changed = header != FIELDS
        for r in rows:
            r["analysis_status"] = r.get("analysis_status") or ANALYSIS_OK
            r["story_status"] = r.get("story_status") or PENDING
            r["story_attempts"] = r.get("story_attempts") or 0
            g = game_lookup.get(r.get("game_id", ""))
            if g is None:
                summary["not_in_dataset"] += 1
                continue
            if not r.get("id"):
                r["id"] = g["id"]
                summary["ids_filled"] += 1
                changed = True
            if (_num(r.get("highest_brilliant_score")) == 0 and _num(r.get("avg_brilliant_score")) == 0
                    and g["highest"] > 0):
                r["highest_brilliant_score"] = g["highest"]
                r["avg_brilliant_score"] = g["avg"]
                summary["scores_filled"] += 1
                changed = True
        if changed:
            bak = STATS_PATH.with_name(STATS_PATH.name + ".bak")
            if not bak.exists():
                bak.write_bytes(STATS_PATH.read_bytes())
            _write_atomic(rows)
        summary["changed"] = changed
        return summary


# ---------------------------------------------------------- collector side ---

def next_id() -> int:
    """Where the collector resumes: highest id in the CSV + 1 (initially 1)."""
    with locked():
        return _next_id(_read())


def done_game_ids() -> set[str]:
    with locked():
        return {r["game_id"] for r in _read()}


def append_row(row: dict) -> None:
    """Append one finished game and flush it to disk immediately."""
    row = {**row, "story_status": row.get("story_status", PENDING),
           "story_attempts": row.get("story_attempts", 0), "story_rank": row.get("story_rank", "")}
    with locked():
        new_file = not STATS_PATH.exists() or STATS_PATH.stat().st_size == 0
        with open(STATS_PATH, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
            if new_file:
                writer.writeheader()
            writer.writerow({k: row.get(k, "") for k in FIELDS})
            f.flush()
            os.fsync(f.fileno())
        _write_counter(int(_num(row["id"])) + 1)


def delete_failed() -> int:
    with locked():
        rows = _read()
        keep = [r for r in rows if r.get("analysis_status") != ANALYSIS_FAILED]
        if len(keep) != len(rows):
            _write_atomic(keep)
        return len(rows) - len(keep)


# ------------------------------------------------------------- story side ---

def _priority(r: dict):
    """Best game first: most brilliants, then highest score, then accuracy, then dataset order."""
    return (-_num(r.get("total_brilliants")), -_num(r.get("highest_brilliant_score")),
            -_num(r.get("overall_accuracy")), _num(r.get("id")))


def claim_next_pending() -> dict | None:
    """Return the best game whose story_status is `pending` and mark it `in_progress`."""
    with locked():
        rows = _read()
        candidates = [r for r in rows
                      if r.get("analysis_status") == ANALYSIS_OK and r.get("story_status") == PENDING]
        if not candidates:
            return None
        best = min(candidates, key=_priority)
        best["story_status"] = IN_PROGRESS
        best["story_attempts"] = int(_num(best.get("story_attempts"))) + 1
        _write_atomic(rows)
        return dict(best)


def update_story(game_id: str, status: str) -> None:
    """Story approval service calls this with approved / rejected (or pending to retry)."""
    if status not in (PENDING, IN_PROGRESS, APPROVED, REJECTED):
        raise ValueError(f"bad story status: {status}")
    with locked():
        rows = _read()
        for r in rows:
            if r["game_id"] == game_id:
                r["story_status"] = status
                _write_atomic(rows)
                return
        raise KeyError(game_id)


def requeue_in_progress() -> int:
    """After a crash: put games stuck in `in_progress` back to `pending`."""
    with locked():
        rows = _read()
        n = 0
        for r in rows:
            if r.get("story_status") == IN_PROGRESS:
                r["story_status"] = PENDING
                n += 1
        if n:
            _write_atomic(rows)
        return n


def rank_approved() -> None:
    """Number the approved stories 1..N by the same priority (1 = best)."""
    with locked():
        rows = _read()
        approved = sorted((r for r in rows if r.get("story_status") == APPROVED), key=_priority)
        for rank, r in enumerate(approved, 1):
            r["story_rank"] = rank
        _write_atomic(rows)
