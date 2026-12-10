"""All analysis knobs in one place. Every field can be set by an environment variable (shown) or the CLI."""

import os
from dataclasses import dataclass, field, asdict


def _i(name: str, default: int) -> int:
    v = os.environ.get(name)
    return int(v) if v not in (None, "") else default


def _f(name: str, default: float) -> float:
    v = os.environ.get(name)
    return float(v) if v not in (None, "") else default


@dataclass
class AnalysisConfig:
    # pass 1: every position, fast
    scan_depth: int = field(default_factory=lambda: _i("AURA_SCAN_DEPTH", 13))
    # pass 2: only sacrifice candidates, deep
    verify_depth: int = field(default_factory=lambda: _i("AURA_VERIFY_DEPTH", 22))
    multipv: int = 2
    # engine resources. Threads=1 keeps results reproducible; more threads are faster but can vary slightly.
    threads: int = field(default_factory=lambda: _i("AURA_THREADS", 1))
    hash_mb: int = field(default_factory=lambda: _i("AURA_HASH", 256))
    # brilliant rules (same numbers as game-library/scripts/find_brilliants.py)
    gap_cp: int = field(default_factory=lambda: _i("AURA_GAP_CP", 30))            # played within 0.30 of best
    min_adv_cp: int = field(default_factory=lambda: _i("AURA_MIN_ADV_CP", 30))    # keeps/wins the advantage
    min_drop: int = field(default_factory=lambda: _i("AURA_MIN_DROP", 2))         # material given up (pawn=1)
    # a sac candidate goes to pass 2 if its scan numbers are within this margin of the rules
    scan_margin_cp: int = field(default_factory=lambda: _i("AURA_SCAN_MARGIN_CP", 150))
    # mop-up guard: already this far ahead (not a forced mate) -> giving material back is not brilliant
    mopup_cp: int = field(default_factory=lambda: _i("AURA_MOPUP_CP", 600))
    # only move: best minus second-best, in win-percentage points
    only_move_wp: float = field(default_factory=lambda: _f("AURA_ONLY_MOVE_WP", 10.0))
    winning_side_only: bool = True
    # cache ("" disables)
    cache_path: str = field(default_factory=lambda: os.environ.get("AURA_CACHE", "outputs/cache/evals.sqlite"))
    # require this Stockfish version ("" = accept any, not recommended)
    require_version: str = field(default_factory=lambda: os.environ.get("AURA_REQUIRE_SF", "17.1"))
    overrides_path: str = field(default_factory=lambda: os.environ.get("AURA_OVERRIDES", "assets/brilliant_overrides.json"))

    def public(self) -> dict:
        d = asdict(self)
        d.pop("cache_path", None)
        return d
