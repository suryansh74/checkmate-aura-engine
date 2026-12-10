"""Local Stockfish wrapper: finds the binary, checks the version, applies Threads/Hash, caches lines.

Binary lookup order: $STOCKFISH_PATH, ./bin/stockfish(.exe) (scripts/get_stockfish.py), then 'stockfish' on PATH.
"""

import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import chess
import chess.engine

from modules.analysis.accuracy import MATE_CP
from modules.analysis.cache import EvalCache

ROOT = Path(__file__).resolve().parent.parent.parent


class EngineError(RuntimeError):
    pass


def find_stockfish() -> str:
    env = os.environ.get("STOCKFISH_PATH")
    if env:
        return env
    for name in ("stockfish.exe", "stockfish") if sys.platform.startswith("win") else ("stockfish",):
        p = ROOT / "bin" / name
        if p.exists():
            return str(p)
    found = shutil.which("stockfish")
    if found:
        return found
    raise EngineError("Stockfish not found. Run: python scripts/get_stockfish.py   (or set STOCKFISH_PATH)")


def probe_version(path: str) -> str:
    eng = chess.engine.SimpleEngine.popen_uci(path)
    try:
        return eng.id.get("name", "unknown")
    finally:
        eng.quit()


def score_cp(score: chess.engine.PovScore, turn: chess.Color) -> int:
    """Side-to-move score as one comparable integer. Mate in n -> 10000-n, mated in n -> -10000+n."""
    s = score.pov(turn)
    if s.is_mate():
        m = s.mate()
        return MATE_CP - m if m > 0 else -MATE_CP - m
    return s.score()


@dataclass
class Line:
    uci: str
    cp: int          # side-to-move POV
    mate: int | None
    depth: int


class Engine:
    def __init__(self, path: str | None = None, threads: int = 1, hash_mb: int = 256,
                 require_version: str = "17.1", cache_path: str = ""):
        self.path = path or find_stockfish()
        try:
            self.sf = chess.engine.SimpleEngine.popen_uci(self.path)
        except Exception as e:
            raise EngineError(f"Could not start Stockfish at {self.path}: {e}") from e
        self.version = self.sf.id.get("name", "unknown")
        if require_version and not self.version.startswith(f"Stockfish {require_version}"):
            self.sf.quit()
            raise EngineError(f"Need Stockfish {require_version}, found '{self.version}' at {self.path}. "
                              f"Run: python scripts/get_stockfish.py   (or set AURA_REQUIRE_SF= to accept any version)")
        self.sf.configure({"Threads": threads, "Hash": hash_mb})
        self.threads, self.hash_mb = threads, hash_mb
        self.cache = EvalCache(cache_path)
        self.searches = 0

    def lines(self, board: chess.Board, depth: int, multipv: int = 1, root_moves: list[chess.Move] | None = None) -> list[Line]:
        """Top lines at a fixed depth. Each search starts from a fresh game (ucinewgame clears the hash),
        so a given position/depth gives the same answer whatever was analysed before."""
        if board.is_game_over():
            return []
        root = [m.uci() for m in root_moves] if root_moves else None
        k = EvalCache.key(self.version, board.epd(), depth, multipv, root)
        hit = self.cache.get(k)
        if hit is not None:
            return [Line(**h) for h in hit]
        infos = self.sf.analyse(board, chess.engine.Limit(depth=depth), multipv=multipv,
                                root_moves=root_moves, game=object())
        self.searches += 1
        if not isinstance(infos, list):
            infos = [infos]
        out = []
        for inf in infos:
            if "pv" not in inf or not inf["pv"] or "score" not in inf:
                continue
            s = inf["score"].pov(board.turn)
            out.append(Line(uci=inf["pv"][0].uci(), cp=score_cp(inf["score"], board.turn),
                            mate=s.mate() if s.is_mate() else None, depth=int(inf.get("depth", depth))))
        self.cache.put(k, [l.__dict__ for l in out])
        return out

    def close(self) -> None:
        try:
            self.sf.quit()
        except Exception:
            pass
        self.cache.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
