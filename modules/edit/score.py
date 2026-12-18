"""Rank a game by how well it will hold a Short: sacrifice, swing, king hunt, names, visuals."""

import chess

from modules.video import hooks

FAMOUS = (
    "morphy", "carlsen", "nakamura", "hikaru", "fischer", "kasparov", "anand", "karpov",
    "capablanca", "alekhine", "tal", "polgar", "caruana", "nepomniachtchi", "firouzja",
    "gukesh", "praggnanandhaa", "aronian", "ivanchuk", "anderssen", "steinitz", "lasker",
    "botvinnik", "spassky", "kramnik", "topalov", "ding liren", "wei yi", "gotham",
)


def parse_eval(value) -> float:
    """White-point-of-view eval in pawns. Mates become a large but finite swing."""
    text = str(value or "").strip()
    if not text:
        return 0.0
    if text.startswith("#"):
        try:
            n = int(text[1:])
        except ValueError:
            return 0.0
        if n == 0:
            return 0.0
        return 12.0 if n > 0 else -12.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def check_streak(rows: list[dict]) -> int:
    """Longest run of checks by one side, ignoring the defender's non-checking replies."""
    best = cur = 0
    attacker = None
    for r in rows:
        san = str(r.get("san") or "")
        side = r.get("side")
        checking = san.endswith("+") or san.endswith("#")
        if checking:
            cur = cur + 1 if side == attacker or attacker is None else 1
            attacker = side
            best = max(best, cur)
        elif side == attacker:
            cur = 0
            attacker = None
    return best


def _famous(headers: dict) -> tuple[float, list[str]]:
    blob = f"{headers.get('White', '')} {headers.get('Black', '')}".lower()
    bonus, reasons = 0.0, []
    if any(name in blob for name in FAMOUS):
        bonus += 18
        reasons.append("known player")
    titles = f"{headers.get('WhiteTitle', '')} {headers.get('BlackTitle', '')}".upper()
    if any(tok in titles.split() for tok in ("GM", "IM", "FM", "WGM", "WIM")):
        bonus += 8
        reasons.append("titled player")
    for key in ("WhiteElo", "BlackElo"):
        raw = str(headers.get(key, ""))
        if raw.isdigit() and int(raw) >= 2500:
            bonus += 10
            reasons.append(f"rating {raw}")
            break
        if raw.isdigit() and int(raw) >= 2200:
            bonus += 5
            reasons.append(f"rating {raw}")
            break
    return min(28.0, bonus), reasons


def _visual(rows: list[dict], ply: int) -> float:
    captures = checks = dist = 0
    for r in rows:
        p = int(r["ply"])
        if not ply - 6 <= p <= ply + 4:
            continue
        san = str(r.get("san") or "")
        if "x" in san:
            captures += 1
        if san.endswith("+") or san.endswith("#"):
            checks += 1
        if p == ply and r.get("uci"):
            mv = chess.Move.from_uci(r["uci"])
            dist = chess.square_distance(mv.from_square, mv.to_square)
    return float(min(24, captures * 3 + checks * 3 + dist))


def moment_score(rows: list[dict], headers: dict, ply: int) -> tuple[float, dict]:
    facts = hooks.climax_facts(rows, headers, ply)
    r = rows[ply - 1]
    cls = r.get("classification")
    score = {"brilliant": 50, "great": 24, "best": 8, "excellent": 4}.get(cls, 0)
    if facts.get("sacrifice"):
        score += 20 + min(30, abs(int(facts["sacrifice"]["net"])) * 4)
    if facts.get("mate_in"):
        score += 24
    san = str(r.get("san") or "")
    if san.endswith("#"):
        score += 16
    prev = parse_eval(rows[ply - 2]["eval"]) if ply > 1 else 0.0
    score += min(20, abs(parse_eval(r.get("eval")) - prev) * 2)
    score += ply * 0.03
    return score, facts


def score_game(rows: list[dict], headers: dict) -> dict:
    """Higher edit_score means the game is a better Short. climax_ply is the impact move."""
    if not rows:
        return {"edit_score": 0, "climax_ply": 1, "facts": {}, "components": {}, "reasons": ["empty game"]}
    best_ply, best_s, best_facts = 1, -1.0, {}
    for r in rows:
        ply = int(r["ply"])
        s, facts = moment_score(rows, headers, ply)
        if s > best_s:
            best_ply, best_s, best_facts = ply, s, facts
    n_brill = sum(1 for r in rows if r.get("classification") == "brilliant")
    n_great = sum(1 for r in rows if r.get("classification") == "great")
    swings = [abs(parse_eval(rows[i]["eval"]) - parse_eval(rows[i - 1]["eval"])) for i in range(1, len(rows))]
    swing = max(swings) if swings else 0.0
    streak = check_streak(rows)
    visual = _visual(rows, best_ply)
    famous, famous_reasons = _famous(headers)
    sac = best_facts.get("sacrifice") or {}
    unique = 0
    reasons = []
    if sac.get("piece") == "QUEEN":
        unique += 10
        reasons.append("queen sacrifice")
    elif sac.get("piece") == "ROOK":
        unique += 6
        reasons.append("rook sacrifice")
    elif sac:
        unique += 4
        reasons.append(f"{sac.get('piece', '').lower()} sacrifice")
    if best_facts.get("mate_in"):
        reasons.append(f"mate in {best_facts['mate_in']}")
    if n_brill:
        reasons.append(f"{n_brill} brilliant")
    if streak >= 3:
        reasons.append(f"king hunt x{streak}")
    if swing >= 3:
        reasons.append(f"eval swing {swing:.1f}")
    reasons.extend(famous_reasons)
    if n_brill == 0 and n_great == 0:
        unique -= 12
        reasons.append("no standout move")
    edit = (12 * n_brill + 5 * n_great + min(28, swing * 3) + min(20, streak * 5)
            + visual + famous + unique + min(40, best_s * 0.35))
    return {
        "edit_score": round(max(0, edit), 2),
        "climax_ply": best_ply,
        "facts": best_facts,
        "components": {
            "brilliants": n_brill, "greats": n_great, "eval_swing": round(swing, 2),
            "king_hunt": streak, "visual": visual, "famous": famous, "moment": round(best_s, 2),
        },
        "reasons": reasons,
    }
