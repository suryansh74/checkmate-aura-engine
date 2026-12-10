"""Title / description / pinned comment. Deterministic templates; optional Groq variation
(only when AURA_ENABLE_LLM=1 and GROQ_API_KEY are set; any error falls back to the templates)."""

import hashlib
import json
import os
import re

import chess

MOVE_RE = re.compile(r"\b([KQRBN]?[a-h]?[1-8]?x?[a-h][1-8]|O-O(-O)?)\b")


def solution_san(fen: str, solution: list[str]) -> str:
    """Puzzle-style numbering from 1 (like '1.Qe6+!! Qxe6 2.Nd7'), not the game's move numbers."""
    b = chess.Board(fen)
    out, n = [], 1
    for i, u in enumerate(solution):
        mv = chess.Move.from_uci(u)
        if b.turn == chess.WHITE:
            out.append(f"{n}.{b.san(mv)}")
        else:
            out.append(f"{n}...{b.san(mv)}" if i == 0 else b.san(mv))
            n += 1
        b.push(mv)
    return " ".join(out)


def _pick(options: list[str], key: str) -> str:
    return options[int(hashlib.sha256(key.encode()).hexdigest(), 16) % len(options)]


def templates(p, v) -> dict:
    side = p.side.capitalize()
    titles = ["Can You Find This Brilliant Move? ♟️ Chess Puzzle",
              f"{side} To Move And Win - Can You See It? ♟️",
              "Find The Winning Move In 15 Seconds ⏱️ Chess Puzzle"]
    if v.mate_in:
        titles.append(f"Can You Spot The Mate In {v.mate_in}? ♟️ Chess Puzzle")
    if p.rating:
        titles.append(f"This Chess Puzzle Is Rated {p.rating} - Can You Solve It? ♟️")
    if v.threat_text and "MATE" in v.threat_text:
        titles.append("Can You Find The Winning Move Before You Get Mated? 🤯 Chess Puzzle")
    title = _pick(titles, p.id)
    goal = f"the mate in {v.mate_in}" if v.mate_in else "the winning move"
    threat = f" - and {v.threat_text.split(' THREATENS ')[0].capitalize()} threatens {v.threat_text.split(' THREATENS ')[1].lower()}!" if v.threat_text else "."
    if p.plays:
        pin = (f"Fact: {p.plays:,} players have tried this puzzle on Lichess, where it is rated {p.rating}. "
               f"Did you find it in 15 seconds? Answer in the description 👇")
    else:
        pin = f"Fact: Stockfish 17.1 confirms {goal} is the only clean win here. Did you see it in 15 seconds? 👇"
    hook = f"♟ Chess puzzle: {side} to move{threat} Can you find {goal}?"
    return {"title": title, "hook_line": hook, "pin_comment": pin, "text_source": "template"}


def _valid_title(t: str) -> bool:
    return 10 <= len(t) <= 95 and not MOVE_RE.search(t) and "\n" not in t


def llm_variant(facts: dict) -> dict | None:
    if os.environ.get("AURA_ENABLE_LLM", "0").strip() != "1" or not os.environ.get("GROQ_API_KEY"):
        return None
    try:
        import requests
        base = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
        model = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
        prompt = ("Write a YouTube Shorts title and a pinned comment for a chess puzzle. Facts (do not invent others): "
                  + json.dumps(facts) + ". Rules: title max 80 characters, curiosity hook, end with ♟️ or 🤯 and "
                  "'Chess Puzzle'; NEVER mention any chess move, square or piece move notation; no false claims "
                  "(no made-up percentages). Pinned comment: one fact from the facts above + a question. "
                  'Reply as JSON: {"title": "...", "pin_comment": "..."}')
        r = requests.post(f"{base}/chat/completions", timeout=30,
                          headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"},
                          json={"model": model, "temperature": 0.9, "response_format": {"type": "json_object"},
                                "messages": [{"role": "user", "content": prompt}]})
        r.raise_for_status()
        out = json.loads(r.json()["choices"][0]["message"]["content"])
        title, pin = str(out.get("title", "")).strip(), str(out.get("pin_comment", "")).strip()
        if not _valid_title(title) or not pin or MOVE_RE.search(pin) or len(pin) > 300:
            return None
        return {"title": title, "pin_comment": pin, "text_source": f"groq:{model}"}
    except Exception:
        return None


def build(p, v, track: dict | None) -> dict:
    t = templates(p, v)
    facts = {"side_to_move": p.side, "mate_in": v.mate_in, "rating": p.rating, "plays_on_lichess": p.plays,
             "opponent_threat": v.threat_text, "themes": p.themes[:6]}
    var = llm_variant(facts)
    if var:
        t.update(var)
    sol = solution_san(p.fen, p.solution)
    lines = [t["hook_line"], ""]
    if p.rating:
        lines.append(f"Rated {p.rating} on Lichess" + (f" · {p.plays:,} attempts" if p.plays else ""))
        lines.append("")
    lines += ["⚠️ SPOILER - solution below", ".", ".", ".", ".", ".", f"✅ Solution: {sol}", ""]
    if p.url:
        lines.append(f"Puzzle: {p.url} (Lichess puzzle database, CC0)")
    if p.game_url:
        lines.append(f"From the game: {p.game_url}")
    lines.append(f"Checked with Stockfish 17.1" + (f": forced mate in {v.mate_in}." if v.mate_in else "."))
    if track and track.get("credit"):
        lines += ["", "🎵 Music:", track["credit"]]
    lines += ["", "#chess #chesspuzzle #shorts"]
    return {"title": t["title"], "description": "\n".join(lines), "pinned_comment": t["pin_comment"],
            "text_source": t["text_source"], "solution_san": sol}
