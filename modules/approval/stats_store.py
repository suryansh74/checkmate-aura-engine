"""
Persistent overall-stats CSV: one row per analysed game (outputs/approval/full_game_stats.csv).

- The CSV is the only state. Resume point = dataset games not in the file yet.
- Every row is appended and fsync'ed the moment its game is finished, so a crash or Ctrl+C
  loses at most the game being analysed.
- All access goes through a file lock (works on Windows, Linux and macOS).
"""

import csv
import os
import shutil
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from modules.analysis.game_stats import NEW_FIELDS as GAME_FIELDS

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

STATS_PATH = Path(os.environ.get("STATS_CSV", "outputs/approval/full_game_stats.csv"))
LOCK_PATH = STATS_PATH.with_name(STATS_PATH.name + ".lock")

FIELDS = [
    "id", "game_id", "analysis_status",
    "total_brilliants", "white_brilliants", "black_brilliants",
    "highest_brilliant_score", "avg_brilliant_score",
    "total_moves", "white_accuracy", "black_accuracy", "overall_accuracy",
]
# game-level fields added later (modules/analysis/game_stats.py). Old CSVs without them still load (missing = "").
FIELDS += GAME_FIELDS
ANALYSIS_OK, ANALYSIS_FAILED = "ok", "failed"


# ------------------------------------------------------------------ locking ---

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
    """Exclusive lock for the stats CSV. Do not nest."""
    STATS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK_PATH, "a+b") as lock:
        _acquire(lock)
        try:
            yield
        finally:
            _release(lock)


# --------------------------------------------------------------- read / write ---

def num(value, default=0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def load() -> list[dict]:
    """Read all rows. Call inside `with locked():` if a writer may be running."""
    if not STATS_PATH.exists() or STATS_PATH.stat().st_size == 0:
        return []
    with open(STATS_PATH, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save(rows: list[dict]) -> None:
    """Atomically replace the CSV (temp file + rename)."""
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
            except PermissionError:  # Windows: file briefly open elsewhere (Excel, antivirus)
                if attempt == 7:
                    raise
                time.sleep(0.25)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _header_on_disk() -> list[str]:
    with open(STATS_PATH, newline="", encoding="utf-8") as f:
        return next(csv.reader(f), [])


def _upgrade_header_unlocked() -> bool:
    """If the CSV on disk has an older/different header, rewrite it with the current FIELDS (old values kept,
    new columns empty). The original is kept once as .bak. Call with the lock held. True if it rewrote the file."""
    if not STATS_PATH.exists() or STATS_PATH.stat().st_size == 0 or _header_on_disk() == FIELDS:
        return False
    bak = STATS_PATH.with_name(STATS_PATH.name + ".bak")
    if not bak.exists():
        shutil.copy2(STATS_PATH, bak)
    save(load())
    return True


def ensure_header() -> bool:
    with locked():
        return _upgrade_header_unlocked()


def update_row(game_id: str, values: dict) -> bool:
    """Set columns on the row of one game (atomic rewrite). False if the game is not in the CSV."""
    with locked():
        rows = load()
        hit = False
        for r in rows:
            if r.get("game_id") == game_id:
                r.update(values)
                hit = True
        if hit:
            if STATS_PATH.exists() and _header_on_disk() != FIELDS:
                _upgrade_header_unlocked()
            save(rows)
        return hit


def append_row(row: dict) -> None:
    """Append one finished game and flush it to disk immediately."""
    with locked():
        _upgrade_header_unlocked()   # an older header would misalign the appended columns
        new_file = not STATS_PATH.exists() or STATS_PATH.stat().st_size == 0
        with open(STATS_PATH, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
            if new_file:
                writer.writeheader()
            writer.writerow({k: row.get(k, "") for k in FIELDS})
            f.flush()
            os.fsync(f.fileno())


# ---------------------------------------------------------- collector helpers ---

def done_game_ids() -> set[str]:
    with locked():
        return {r["game_id"] for r in load()}


def next_id() -> int:
    with locked():
        return max((int(num(r.get("id"))) for r in load()), default=0) + 1


def delete_failed() -> int:
    with locked():
        rows = load()
        keep = [r for r in rows if r.get("analysis_status") != ANALYSIS_FAILED]
        if len(keep) != len(rows):
            save(keep)
        return len(rows) - len(keep)


def migrate(game_lookup: dict[str, dict]) -> dict:
    """
    Bring an older CSV up to the current format without re-analysing anything:
    drops obsolete columns (e.g. story_*), fills `id` and the dataset scores where missing.
    game_lookup: game_id -> {"id", "highest", "avg"}. Idempotent; the original is kept once as .bak.
    """
    summary = {"rows": 0, "ids_filled": 0, "scores_filled": 0, "not_in_dataset": 0, "changed": False}
    with locked():
        rows = load()
        summary["rows"] = len(rows)
        if not rows:
            return summary
        with open(STATS_PATH, newline="", encoding="utf-8") as f:
            header = next(csv.reader(f), [])
        changed = header != FIELDS
        for r in rows:
            r["analysis_status"] = r.get("analysis_status") or ANALYSIS_OK
            g = game_lookup.get(r.get("game_id", ""))
            if g is None:
                summary["not_in_dataset"] += 1
                continue
            if not r.get("id"):
                r["id"] = g["id"]
                summary["ids_filled"] += 1
                changed = True
            if num(r.get("highest_brilliant_score")) == 0 and num(r.get("avg_brilliant_score")) == 0 and g["highest"] > 0:
                r["highest_brilliant_score"] = g["highest"]
                r["avg_brilliant_score"] = g["avg"]
                summary["scores_filled"] += 1
                changed = True
        if changed:
            bak = STATS_PATH.with_name(STATS_PATH.name + ".bak")
            if not bak.exists():
                shutil.copy2(STATS_PATH, bak)
            save(rows)
        summary["changed"] = changed
        return summary
