"""Famous sacrifices that must count as brilliant even if a rule or the engine disagrees.

assets/brilliant_overrides.json:
  {"overrides": [{"epd": "<position before the move, EPD>", "uci": "d3h7", "label": "15.Bxh7+",
                  "game": "Lasker - Bauer, Amsterdam 1889", "reason": "..."}]}
Matched by position + move, so it works whatever the game's id or headers are.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def load(path: str) -> dict[tuple[str, str], dict]:
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    if not p.exists():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    return {(o["epd"], o["uci"]): o for o in data.get("overrides", [])}
