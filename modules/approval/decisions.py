"""
Which selected games are finished with.  outputs/selected/decisions.csv  (append-only, last row per game wins)

  accepted  story was made -> the game never comes back into the top K   (written by the story step, later)
  rejected  permanently unusable game (e.g. Lichess 404) + a reason      (written automatically)
  pending   re-opens a game

`select` skips every accepted / rejected game, so each run returns the best games not used yet.
"""

import csv
import os
from datetime import datetime
from pathlib import Path

SELECTED_DIR = Path(os.environ.get("SELECTED_DIR", "outputs/selected"))
DECISIONS_PATH = SELECTED_DIR / "decisions.csv"
FIELDS = ["game_id", "status", "reason", "decided_at"]
ACCEPTED, REJECTED, PENDING = "accepted", "rejected", "pending"


def load() -> dict[str, dict]:
    """game_id -> latest decision row."""
    if not DECISIONS_PATH.exists():
        return {}
    with open(DECISIONS_PATH, newline="", encoding="utf-8") as f:
        return {r["game_id"]: r for r in csv.DictReader(f)}


def decided_ids() -> set[str]:
    return {g for g, r in load().items() if r["status"] in (ACCEPTED, REJECTED)}


def mark(game_id: str, status: str, reason: str = "") -> None:
    if status not in (ACCEPTED, REJECTED, PENDING):
        raise ValueError(f"bad status: {status}")
    DECISIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    new = not DECISIONS_PATH.exists() or DECISIONS_PATH.stat().st_size == 0
    with open(DECISIONS_PATH, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow({"game_id": game_id, "status": status, "reason": reason,
                    "decided_at": datetime.now().isoformat(timespec="seconds")})
        f.flush()
        os.fsync(f.fileno())


def mark_accepted(game_id: str) -> None:
    mark(game_id, ACCEPTED)


def mark_rejected(game_id: str, reason: str) -> None:
    mark(game_id, REJECTED, reason)
