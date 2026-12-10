"""Tiny SQLite cache of engine lines, keyed by engine version + position (EPD) + depth + multipv + searchmoves."""

import json
import sqlite3
import threading
from pathlib import Path


class EvalCache:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        self.hits = self.misses = 0
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(path, check_same_thread=False)
            self.db.execute("CREATE TABLE IF NOT EXISTS evals (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
            self.db.commit()
        else:
            self.db = None

    @staticmethod
    def key(engine: str, epd: str, depth: int, multipv: int, root: list[str] | None) -> str:
        return "|".join([engine, epd, str(depth), str(multipv), ",".join(sorted(root or []))])

    def get(self, k: str):
        if not self.db:
            return None
        with self._lock:
            row = self.db.execute("SELECT v FROM evals WHERE k = ?", (k,)).fetchone()
        if row:
            self.hits += 1
            return json.loads(row[0])
        self.misses += 1
        return None

    def put(self, k: str, value) -> None:
        if not self.db:
            return
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO evals (k, v) VALUES (?, ?)", (k, json.dumps(value)))
            self.db.commit()

    def close(self) -> None:
        if self.db:
            self.db.close()
            self.db = None
