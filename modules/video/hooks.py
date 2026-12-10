"""
Hook captions from VERIFIED facts (never invented): sacrifice detection, mate-in-N, mover rating, opening.
Optional LLM rewording (Groq, OpenAI-compatible API) is validated against the same facts.
"""

import json
import os
import re
from pathlib import Path

import chess

PIECE_NAMES = {"Q": "QUEEN", "R": "ROOK", "B": "BISHOP", "N": "KNIGHT", "K": "KING"}
VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
TYPE_NAMES = {chess.PAWN: "PAWN", chess.KNIGHT: "KNIGHT", chess.BISHOP: "BISHOP", chess.ROOK: "ROOK",
              chess.QUEEN: "QUEEN", chess.KING: "KING"}


class HookError(Exception):
    pass


def load_dotenv(path: str = ".env") -> None:
    """Minimal .env reader (KEY=VALUE lines); real environment variables win."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _material(board: chess.Board, color: bool) -> int:
    return sum(VALUES[t] * (len(board.pieces(t, color)) - len(board.pieces(t, not color))) for t in VALUES)


def climax_facts(rows: list[dict], headers: dict, ply: int) -> dict:
    """Everything a hook may claim about the move at `ply`, computed from the analysis rows + PGN headers."""
    idx = ply - 1
    r = rows[idx]
    side = r["side"]
    san = r["san"]
    facts = {"ply": ply, "san": san, "side": side, "cls": r["classification"],
             "piece": PIECE_NAMES.get(san[0], "PAWN"), "sacrifice": None, "mate_in": None,
             "elo": None, "opening": None, "who": side.upper(), "move_number": r.get("move_number", "")}

    # sacrifice = what the GAME shows: the mover gave up more material than the move itself won,
    # because the opponent's actual reply captured one of the mover's pieces
    try:
        prev_fen = rows[idx - 1]["fen"] if idx > 0 else chess.STARTING_FEN
        board = chess.Board(prev_fen)
        mover = board.turn
        mv = chess.Move.from_uci(r["uci"])
        gain_piece = board.piece_at(mv.to_square)
        gain = VALUES.get(gain_piece.piece_type, 0) if gain_piece else (1 if board.is_en_passant(mv) else 0)
        board.push(mv)
        if idx + 1 < len(rows):
            rep = chess.Move.from_uci(rows[idx + 1]["uci"])
            lost_piece = board.piece_at(rep.to_square)
            if lost_piece is not None and lost_piece.color == mover and lost_piece.piece_type != chess.KING:
                lost = VALUES.get(lost_piece.piece_type, 0)
                if lost - gain >= 2:
                    exchange = lost == 5 and gain == 3
                    name = TYPE_NAMES[lost_piece.piece_type]
                    facts["sacrifice"] = {"piece": name, "net": gain - lost, "kind": "exchange" if exchange else "sacrifice",
                                          "label": "EXCHANGE" if exchange else name}
    except Exception:
        pass

    ev = str(r.get("eval", ""))
    if ev.startswith("#"):
        try:
            n = int(ev[1:])
            if (side == "white" and n >= 0) or (side == "black" and n <= 0):
                facts["mate_in"] = abs(n) + 1            # the move itself counts: mate in N more moves after it
        except ValueError:
            pass

    elo = headers.get("WhiteElo" if side == "white" else "BlackElo", "")
    if str(elo).isdigit():
        facts["elo"] = int(elo)
    names = [x.get("opening") for x in rows[:ply] if x.get("opening")]
    if names:
        short = names[-1].split(":")[0].strip()
        facts["opening"] = short if len(short) <= 26 else short[:26].rsplit(" ", 1)[0]
    return facts


def options(facts: dict) -> list[dict]:
    """Hook candidates, best-evidence first. Each says which verified facts it uses."""
    who, piece = facts["who"], facts["piece"]
    sac, mate, elo, opening = facts["sacrifice"], facts["mate_in"], facts["elo"], facts["opening"]
    out = []

    def add(id_, kind, text, uses):
        out.append({"id": id_, "kind": kind, "text": text.upper(), "uses": uses})

    uses_sac = [f"{sac['kind']}: {sac['piece'].lower()} (net {sac['net']})"] if sac else []
    if sac and mate:
        add("sac-mate", "fact", f"{sac['label']} SACRIFICE. MATE IN {mate}!", uses_sac + [f"mate in {mate}"])
    if sac:
        target = "THE EXCHANGE" if sac["kind"] == "exchange" else f"THE {sac['piece']}"
        add("sac", "fact", f"{who} SACRIFICES {target}!", uses_sac)
        add("sac-short", "fact", f"{sac['label']} SACRIFICE!!", uses_sac)
    if mate:
        add("mate", "fact", f"MATE IN {mate}!", [f"mate in {mate}"])
    if elo:
        what = f"A BRILLIANT {sac['label']} SAC" if sac else "A BRILLIANT MOVE"
        add("elo", "fact", f"{elo} ELO FINDS {what}", [f"mover rating {elo}"] + uses_sac)
    if opening:
        add("opening", "fact", f"{opening} - BUT WATCH THIS", [f"opening: {opening}"])
    add("question", "question", "CAN YOU FIND THE BRILLIANT MOVE?", [])
    word = "BRILLIANT" if facts["cls"] == "brilliant" else "GREAT"
    add("generic", "fact", f"{who} FINDS A {word} MOVE", [f"move classified {facts['cls']}"])
    return out


def allowed_numbers(facts: dict) -> set[str]:
    return {str(v) for v in (facts.get("elo"), facts.get("mate_in")) if v}


def validate_idea(text: str, facts: dict) -> str | None:
    """Keep an LLM-written hook only if it makes no numeric claim outside the verified facts."""
    t = re.sub(r"\s+", " ", str(text)).strip().upper()
    if not 8 <= len(t) <= 48:
        return None
    if any(n not in allowed_numbers(facts) for n in re.findall(r"\d+", t)):
        return None
    if facts.get("mate_in") is None and "MATE" in t and "CHECKMATE" not in facts.get("san", ""):
        return None                                     # do not claim a mate that is not there
    if facts.get("sacrifice") is None and "SAC" in t:
        return None                                     # do not claim a sacrifice that is not there
    pieces_ok = {facts.get("piece")} | ({facts["sacrifice"]["piece"]} if facts.get("sacrifice") else set())
    for name in ("QUEEN", "ROOK", "BISHOP", "KNIGHT", "PAWN", "KING"):
        if re.search(rf"\b{name}S?\b", t) and name not in pieces_ok:
            return None                                 # a piece that has nothing to do with this move
    other = "BLACK" if facts.get("side") == "white" else "WHITE"
    if re.search(rf"\b{other}\b", t):
        return None                                     # wrong side
    return t


def llm_enabled() -> bool:
    """The only LLM call in the project. Off unless AURA_ENABLE_LLM=1 AND GROQ_API_KEY are set.
    Everything else (analysis, selection, hooks from templates, rendering) is deterministic and offline."""
    return os.environ.get("AURA_ENABLE_LLM", "0").strip() == "1" and bool(os.environ.get("GROQ_API_KEY"))


def llm_ideas(facts: dict, n: int = 6) -> list[str]:
    import requests
    if os.environ.get("AURA_ENABLE_LLM", "0").strip() != "1":
        raise HookError("LLM ideas are off. Set AURA_ENABLE_LLM=1 and GROQ_API_KEY in .env to enable (optional).")
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise HookError("GROQ_API_KEY is not set. Put it in a .env file (never in chat or git).")
    base = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
    model = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
    verified = {k: v for k, v in facts.items() if v not in (None, "")}
    prompt = (
        "Write short hook captions (max 8 words, ALL CAPS) for a chess YouTube Short about this moment. "
        "Use ONLY these verified facts; do not invent players, numbers, moves or results. "
        f"Facts: {json.dumps(verified)}. Reply with a JSON array of {n} different strings and nothing else.")
    r = requests.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {key}"}, timeout=40,
                      json={"model": model, "temperature": 0.9, "max_tokens": 500,
                            "messages": [{"role": "user", "content": prompt}]})
    if r.status_code >= 400:
        raise HookError(f"Groq returned {r.status_code}: {r.text[:200]}")
    content = r.json()["choices"][0]["message"]["content"] or ""
    m = re.search(r"\[.*\]", content, re.S)
    if not m:
        raise HookError("The model did not return a JSON list.")
    try:
        raw = json.loads(m.group(0))
    except json.JSONDecodeError:
        raise HookError("The model's JSON could not be parsed.")
    seen, out = set(), []
    for item in raw:
        v = validate_idea(item, facts)
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    return out[:n]
