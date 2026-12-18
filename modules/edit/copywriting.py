"""Titles, descriptions, and tags from verified facts. No invented results, ratings, or sacrifices."""

from modules.video import hooks


def _short(name: str, limit: int = 32) -> str:
    name = " ".join(str(name or "").split())
    if not name:
        return "Unknown"
    if len(name) <= limit:
        return name
    return name[: limit - 1].rstrip() + "…"


def title(headers: dict, facts: dict) -> str:
    white = _short(headers.get("White"), 24)
    sac, mate = facts.get("sacrifice"), facts.get("mate_in")
    if sac and mate:
        text = f"{white} sacrifices the {sac['piece'].lower()}. Mate in {mate}"
    elif sac:
        kind = "exchange" if sac.get("kind") == "exchange" else f"the {sac['piece'].lower()}"
        text = f"{white} plays the {kind} sacrifice" if sac.get("kind") == "exchange" else f"{white} sacrifices {kind}"
    elif mate:
        text = f"{white} finds mate in {mate}"
    elif facts.get("cls") == "brilliant":
        text = f"{white} finds a brilliant move"
    else:
        text = f"{white} vs {_short(headers.get('Black'), 24)}"
    return text[:70]


def tags(headers: dict, facts: dict) -> list[str]:
    out = ["chess", "chess shorts", "brilliant move", "chess edit", "lichess"]
    sac = facts.get("sacrifice")
    if sac:
        out.append(f"{sac['piece'].lower()} sacrifice")
        out.append("chess sacrifice")
    if facts.get("mate_in"):
        out.append("checkmate")
    for key in ("White", "Black"):
        part = str(headers.get(key) or "").split(",")[0].strip()
        if part and len(part) <= 24 and part.lower() not in ("unknown", "white", "black"):
            out.append(part)
    opening = facts.get("opening")
    if opening and len(opening) <= 24:
        out.append(opening)
    seen, clean = set(), []
    for tag in out:
        key = tag.lower()
        if key not in seen:
            seen.add(key)
            clean.append(tag)
    return clean[:15]


def description(*, headers: dict, facts: dict, game_id: str, hook: str, pgn: str, music: dict,
                 piece_credit: str) -> str:
    white = headers.get("White") or "White"
    black = headers.get("Black") or "Black"
    w_elo = headers.get("WhiteElo") or "?"
    b_elo = headers.get("BlackElo") or "?"
    result = headers.get("Result") or "*"
    site = headers.get("Site") or f"https://lichess.org/{game_id}"
    event = headers.get("Event") or "Lichess game"
    sac = facts.get("sacrifice")
    moment = facts.get("san") or ""
    lines = [
        f"{white} ({w_elo}) vs {black} ({b_elo})",
        f"{event}  ·  Result {result}",
        site,
        "",
        hook or "A brilliant moment from the game.",
        "",
        f"Impact move: {facts.get('move_number', '')} {moment} ({facts.get('cls', '')})".strip(),
    ]
    if sac:
        lines.append(f"Material: {sac['kind']} of the {sac['piece'].lower()} (net {sac['net']}), taken from the moves that were played.")
    if facts.get("mate_in"):
        lines.append(f"The engine eval at this move is mate in {facts['mate_in']} (counting this move).")
    lines += ["", "PGN:", pgn.strip() or "(PGN unavailable)", "", "Credits:"]
    credit = (music or {}).get("credit") or "Music metadata is in assets/registry.json."
    track = (music or {}).get("name") or "unspecified"
    artist = (music or {}).get("artist") or ""
    who = f"{track} — {artist}".strip(" —")
    lines.append(f"Music: {who}. {credit}")
    lines.append(f"Pieces: {piece_credit or 'Colin M.L. Burnett pieces via python-chess (GPL-3.0+)'}.")
    lines.append("Board and edit rendered locally by Checkmate Aura Engine (Python, Playwright, ffmpeg).")
    lines.append("Game data: Lichess. Not affiliated with Lichess or YouTube.")
    text = "\n".join(lines)
    if len(text) > 4800:
        text = text[:4700].rstrip() + "\n…\n(PGN truncated to fit a YouTube description.)"
    return text


def package(*, headers: dict, facts: dict, game_id: str, hook: str, pgn: str, music: dict,
            piece_credit: str, score: dict) -> dict:
    """Everything a later upload call needs. Facts are passed through hooks.validate_idea when rewritten."""
    hook_text = hook
    checked = hooks.validate_idea(hook, facts) if hook else None
    # Template hooks are already validated by hooks.options. A custom hook that fails the
    # numeric/piece checks is replaced so a description cannot invent a mate or a sacrifice.
    if hook and checked is None and any(ch.isdigit() for ch in hook):
        hook_text = hooks.options(facts)[0]["text"] if hooks.options(facts) else hook
    return {
        "title": title(headers, facts),
        "description": description(headers=headers, facts=facts, game_id=game_id, hook=hook_text, pgn=pgn,
                                   music=music, piece_credit=piece_credit),
        "tags": tags(headers, facts),
        "hook": hook_text,
        "game_id": game_id,
        "players": {"white": headers.get("White", ""), "black": headers.get("Black", ""),
                    "result": headers.get("Result", ""), "white_elo": headers.get("WhiteElo", ""),
                    "black_elo": headers.get("BlackElo", "")},
        "facts": {k: v for k, v in facts.items() if k != "sacrifice"} | (
            {"sacrifice": facts["sacrifice"]} if facts.get("sacrifice") else {}),
        "edit_score": score.get("edit_score"),
        "reasons": score.get("reasons", []),
        "music": {"id": (music or {}).get("id"), "name": (music or {}).get("name"),
                  "artist": (music or {}).get("artist"), "credit": (music or {}).get("credit"),
                  "bpm": (music or {}).get("bpm"), "source": (music or {}).get("source")},
        "piece_credit": piece_credit,
    }
