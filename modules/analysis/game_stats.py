"""Game-level fields (one row per game) computed from the per-move analysis that already runs: no extra engine work.

    summarize(rows, headers) -> dict      rows = the per-move rows (analyze_game()["moves"] or the per-move CSV as dicts)
                                          headers = the PGN headers

All fields are listed in NEW_FIELDS (the order used by outputs/approval/full_game_stats.csv). README has the glossary.
Fields that need a winner (winner_*, loser_*, comeback, rating_diff, decided_by_blunder) are "" for draws / unfinished games.
"""

import time

import chess

from modules.analysis import accuracy as acc
from modules.analysis import short_score as ss

NEW_FIELDS = [
    "winner_brilliants", "loser_brilliants",
    "best_sac_piece", "sac_material", "sac_count",
    "only_move_count",
    "ends_in_mate", "termination",
    "first_brilliant_ply", "last_brilliant_ply", "plies_brilliant_to_end",
    "max_eval_swing", "comeback", "winner_min_winpct", "decided_by_blunder",
    "brilliant_phase",
    "loser_blunders", "loser_mistakes",
    "white", "black", "white_elo", "black_elo", "rating_diff", "event", "date", "eco", "opening", "time_control", "result",
    "engine_version", "scan_depth", "verify_depth", "analyzed_at",
    "short_score",
]

OPENING_MAX_PLY = 20          # a brilliant on ply <= 20 is "opening"
ENDGAME_MAX_MATERIAL = 26     # non-pawn, non-king material of BOTH sides together (Q9 R5 B3 N3); start position = 62
BIG_SWING = 20.0              # a biggest swing smaller than this (win% points) never counts as "decided by a blunder"
_PIECE_RANK = {"Q": 5, "R": 4, "exchange": 3, "B": 2, "N": 2, "P": 1}
_VAL = {chess.QUEEN: 9, chess.ROOK: 5, chess.BISHOP: 3, chess.KNIGHT: 3}


def _truthy(v) -> bool:
    return v is True or str(v).strip().lower() in ("true", "1", "yes")


def _num(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def eval_to_cp(s) -> float | None:
    """White-POV eval string ('1.25', '-0.40', '#3', '#-2') -> centipawns; mates become +-(10000-n)."""
    s = str(s or "").strip()
    if not s:
        return None
    try:
        if s.startswith("#"):
            n = abs(int(s[1:].lstrip("-+") or 0))
            return float(acc.MATE_CP - n) * (-1 if s[1:].startswith("-") else 1)
        return float(s) * 100
    except ValueError:
        return None


def _material(fen: str) -> int:
    try:
        b = chess.Board(fen)
    except ValueError:
        return 99
    return sum(_VAL.get(p.piece_type, 0) for p in b.piece_map().values())


def _elo(v) -> int | str:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return ""


def _sac_piece(row: dict) -> str:
    if row.get("sac_kind") == "exchange":
        return "exchange"
    san = str(row.get("san", ""))
    if san[:1] in ("Q", "R", "B", "N"):
        return san[0]
    return "P" if san else ""


def _termination(headers: dict, result: str, ends_in_mate: bool, last_fen: str) -> str:
    if ends_in_mate:
        return "mate"
    term = str(headers.get("Termination", "")).lower()
    if result in ("1-0", "0-1"):
        if "time" in term:
            return "time"
        if "abandon" in term:
            return "abandoned"
        return "resign"            # Lichess marks resignations (and adjudications) as "Normal"
    if result == "1/2-1/2":
        try:
            return "stalemate" if chess.Board(last_fen).is_stalemate() else "draw"
        except ValueError:
            return "draw"
    return "unknown"


def summarize(rows: list[dict], headers: dict | None = None, *, engine_version: str = "", scan_depth="", verify_depth="",
              analyzed_at: str | None = None, weights: dict | None = None) -> dict:
    headers = headers or {}
    result = headers.get("Result", "*")
    winner = "white" if result == "1-0" else "black" if result == "0-1" else None
    loser = {"white": "black", "black": "white"}.get(winner)
    n = len(rows)
    cls = lambda r: str(r.get("classification", "")).strip().lower()

    # ---- brilliants, sacrifices, only moves
    brill = [r for r in rows if cls(r) == "brilliant"]
    bply = [int(float(r["ply"])) for r in brill]
    # a "sacrifice" here = a brilliant move: the engine-confirmed sound sacrifice (not a trade, not mop-up). Sacrifices
    # that fail those checks (e.g. 38.Qxd3 in Lasker-Bauer, Q for R+P) are deliberately not counted.
    sound = [r for r in rows if _truthy(r.get("aura_brilliant")) or cls(r) == "brilliant"]
    sacs = [(_num(r.get("sac_drop")) or 0, _sac_piece(r)) for r in sound]
    best_sac = max(sacs, key=lambda s: (s[0], _PIECE_RANK.get(s[1], 0)), default=None)
    pool = [r for r in rows if winner is None or r.get("side") == winner]
    only_moves = sum(1 for r in pool if _truthy(r.get("only_move")) or cls(r) == "great")

    # ---- eval path (White POV win%), swings, comeback
    wp, last = [], 50.0
    for r in rows:
        cp = eval_to_cp(r.get("eval"))
        last = acc.win_pct(cp) if cp is not None else last
        wp.append(last)
    series = [50.0] + wp
    swings = [abs(series[i + 1] - series[i]) for i in range(n)]
    big_i = max(range(n), key=lambda i: swings[i]) if n else None
    max_swing = round(swings[big_i], 1) if n else ""
    decided = ""
    min_wp = comeback = ""
    if winner:
        win_series = wp if winner == "white" else [100 - x for x in wp]
        min_wp = round(min(win_series), 1) if win_series else ""
        w_all = ss.get_weights(weights)
        comeback = bool(win_series) and min(win_series) < w_all["comeback_below"]
        decided = bool(n and swings[big_i] >= BIG_SWING and rows[big_i].get("side") == loser
                       and cls(rows[big_i]) in ("blunder", "mistake"))

    # ---- ending, phase
    last_san = str(rows[-1].get("san", "")) if n else ""
    ends_mate = last_san.endswith("#")
    last_fen = str(rows[-1].get("fen", "")) if n else ""
    phase = ""
    if brill:
        first = brill[0]
        phase = ("opening" if int(float(first["ply"])) <= OPENING_MAX_PLY
                 else "endgame" if _material(str(first.get("fen", ""))) <= ENDGAME_MAX_MATERIAL else "middlegame")

    we, be = _elo(headers.get("WhiteElo")), _elo(headers.get("BlackElo"))
    elo = {"white": we, "black": be}
    rdiff = (elo[winner] - elo[loser]) if winner and elo[winner] != "" and elo[loser] != "" else ""
    date = headers.get("UTCDate") or headers.get("Date") or ""

    out = {
        "winner_brilliants": sum(1 for r in brill if r.get("side") == winner) if winner else "",
        "loser_brilliants": sum(1 for r in brill if r.get("side") == loser) if winner else "",
        "best_sac_piece": best_sac[1] if best_sac else "",
        "sac_material": best_sac[0] if best_sac else 0,
        "sac_count": len(sound),
        "only_move_count": only_moves,
        "ends_in_mate": ends_mate,
        "termination": _termination(headers, result, ends_mate, last_fen) if n else "",
        "first_brilliant_ply": min(bply) if bply else "",
        "last_brilliant_ply": max(bply) if bply else "",
        "plies_brilliant_to_end": (n - max(bply)) if bply else "",
        "max_eval_swing": max_swing, "comeback": comeback, "winner_min_winpct": min_wp, "decided_by_blunder": decided,
        "brilliant_phase": phase,
        "loser_blunders": sum(1 for r in rows if r.get("side") == loser and cls(r) == "blunder") if winner else "",
        "loser_mistakes": sum(1 for r in rows if r.get("side") == loser and cls(r) == "mistake") if winner else "",
        "white": headers.get("White", ""), "black": headers.get("Black", ""), "white_elo": we, "black_elo": be,
        "rating_diff": rdiff, "event": headers.get("Event", ""), "date": date, "eco": headers.get("ECO", ""),
        "opening": headers.get("Opening", "") or next((r.get("opening") for r in reversed(rows) if r.get("opening")), ""),
        "time_control": headers.get("TimeControl", ""), "result": result,
        "engine_version": engine_version or (str(rows[0].get("engine_version", "")) if n else ""),
        "scan_depth": scan_depth if scan_depth != "" else (str(rows[0].get("scan_depth", "")) if n else ""),
        "verify_depth": verify_depth if verify_depth != "" else max(
            (int(float(r["verify_depth"])) for r in rows if str(r.get("verify_depth") or "") != ""), default=""),
        "analyzed_at": analyzed_at or time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    out["short_score"] = ss.compute({**out, "total_moves": n}, weights)[0]
    return out
