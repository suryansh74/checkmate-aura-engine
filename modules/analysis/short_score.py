"""short_score: a 0-100 heuristic for "how edit-worthy is this game as a Short".

It is computed ONLY from the stored game-level columns (see game_stats.py), so it can be recomputed for every row of
outputs/approval/full_game_stats.csv without any engine run:   python -m modules.approval.rescore

    short_score = clamp( sum of rewards - sum of penalties , 0, 100 )

Rewards                                                   (default weights, see DEFAULT_WEIGHTS)
    winner brilliants       15 each, at most 2 counted          -> up to 30
    best sacrifice piece    Q 16 | R 12 | exchange 8 | B/N 6 | pawn 3
    only moves              4 each, at most 3 counted           -> up to 12
    mate finish             12 if the game ends in checkmate
    quick payoff            up to 10: full marks when the game ends <= payoff_fast_plies (6) plies after the last
                            brilliant, falling linearly to 0 at payoff_slow_plies (40)
    comeback                8 if the winner's lowest win% was below comeback_below (35)
    underdog win            up to 8: scaled by how much lower-rated the winner was (full marks at underdog_full = 200 Elo)
Penalties
    decided by a blunder    -15 if the biggest single-move swing was the loser's mistake/blunder (and >= 20 win% points);
                            only 40% of that (-6) when the winner also played a brilliant move
    loser blunders          -2 each, at most 3 counted (-6)
    very long game          -0.25 per ply beyond long_game_plies (110 plies = 55 moves), at most -15

Draws / unfinished games have no winner: the winner-based rewards and penalties do not apply, so they score low.
The practical maximum with the default weights is 96.

Override the weights without editing code: set AURA_SHORT_WEIGHTS to a JSON object or to the path of a JSON file, e.g.
    AURA_SHORT_WEIGHTS='{"winner_brilliant": 20, "sac_Q": 20, "long_game_plies": 90}'
then run  make rescore  to refresh the stored scores.
"""

import json
import os

DEFAULT_WEIGHTS: dict[str, float] = {
    # rewards
    "winner_brilliant": 15.0, "winner_brilliant_cap": 2,
    "sac_Q": 16.0, "sac_R": 12.0, "sac_exchange": 8.0, "sac_B": 6.0, "sac_N": 6.0, "sac_P": 3.0,
    "only_move": 4.0, "only_move_cap": 3,
    "mate_finish": 12.0,
    "payoff": 10.0, "payoff_fast_plies": 6, "payoff_slow_plies": 40,
    "comeback": 8.0, "comeback_below": 35.0,
    "underdog": 8.0, "underdog_full": 200.0,
    # penalties (positive numbers, subtracted)
    "decided_by_blunder": 15.0, "decided_by_blunder_brilliant_factor": 0.4,
    "loser_blunder": 2.0, "loser_blunder_cap": 3,
    "long_game_per_ply": 0.25, "long_game_plies": 110, "long_game_cap": 15.0,
}


def get_weights(overrides: dict | None = None) -> dict[str, float]:
    """DEFAULT_WEIGHTS, then AURA_SHORT_WEIGHTS (JSON text or file path), then the 'overrides' argument."""
    w = dict(DEFAULT_WEIGHTS)
    env = (os.environ.get("AURA_SHORT_WEIGHTS") or "").strip()
    layers = []
    if env:
        layers.append(json.load(open(env, encoding="utf-8")) if os.path.isfile(env) else json.loads(env))
    if overrides:
        layers.append(overrides)
    for layer in layers:
        unknown = set(layer) - set(w)
        if unknown:
            raise ValueError(f"unknown short_score weight(s): {sorted(unknown)}; valid: {sorted(w)}")
        w.update({k: float(v) for k, v in layer.items()})
    return w


def _num(v, default=None):
    try:
        if v is None or v == "":
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


def _bool(v) -> bool:
    return v is True or str(v).strip().lower() in ("true", "1", "yes")


def compute(stats: dict, weights: dict | None = None) -> tuple[float, dict]:
    """(score 0-100, breakdown {component: points}) from the stored game-level fields."""
    w = get_weights(weights)
    parts: dict[str, float] = {}

    wb = _num(stats.get("winner_brilliants"), 0)
    parts["winner_brilliants"] = w["winner_brilliant"] * min(wb, w["winner_brilliant_cap"])

    piece = str(stats.get("best_sac_piece") or "")
    parts["sacrifice"] = w.get(f"sac_{piece}", 0.0) if piece else 0.0

    om = _num(stats.get("only_move_count"), 0)
    parts["only_moves"] = w["only_move"] * min(om, w["only_move_cap"])

    parts["mate_finish"] = w["mate_finish"] if _bool(stats.get("ends_in_mate")) else 0.0

    gap = _num(stats.get("plies_brilliant_to_end"))
    if gap is not None and wb > 0:
        span = max(1.0, w["payoff_slow_plies"] - w["payoff_fast_plies"])
        parts["quick_payoff"] = w["payoff"] * max(0.0, min(1.0, (w["payoff_slow_plies"] - gap) / span))
    else:
        parts["quick_payoff"] = 0.0

    if stats.get("comeback") not in (None, ""):
        parts["comeback"] = w["comeback"] if _bool(stats.get("comeback")) else 0.0
    else:
        parts["comeback"] = 0.0

    diff = _num(stats.get("rating_diff"))
    parts["underdog"] = (w["underdog"] * min(1.0, -diff / w["underdog_full"])) if diff is not None and diff < 0 else 0.0

    factor = w["decided_by_blunder_brilliant_factor"] if wb > 0 else 1.0   # a brilliancy still makes a story
    parts["decided_by_blunder"] = -w["decided_by_blunder"] * factor if _bool(stats.get("decided_by_blunder")) else 0.0
    lb = _num(stats.get("loser_blunders"), 0)
    parts["loser_blunders"] = -w["loser_blunder"] * min(lb, w["loser_blunder_cap"])
    plies = _num(stats.get("total_moves"), 0)
    parts["long_game"] = -min(w["long_game_cap"], max(0.0, plies - w["long_game_plies"]) * w["long_game_per_ply"])

    score = max(0.0, min(100.0, sum(parts.values())))
    return round(score, 1), {k: round(v, 2) for k, v in parts.items()}
