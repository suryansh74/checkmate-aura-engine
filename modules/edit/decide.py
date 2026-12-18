"""Turn an analysed game into a render config: move, length, pack, music, hook, metadata."""

import os
from pathlib import Path

from modules.edit import copywriting
from modules.edit.score import score_game
from modules.edit.window import choose_window
from modules.video import hooks, registry

ROOT = Path(__file__).resolve().parents[2]


def _file_ok(track: dict) -> bool:
    raw = (track.get("file") or "").strip()
    if not raw:
        return False
    return Path(raw).is_file() or (ROOT / raw).is_file()


def pick_pack(facts: dict, components: dict) -> str:
    piece = (facts.get("sacrifice") or {}).get("piece")
    if piece in ("QUEEN", "ROOK") or facts.get("mate_in"):
        return "phonk-ember"
    if components.get("king_hunt", 0) >= 3:
        return "void-neon"
    return "ice-strike"


def _tracks(reg: dict, allow_synth: bool) -> list[dict]:
    files, synths = [], []
    for track in reg.get("music", []):
        if track.get("source") == "test":
            synths.append(track)
        elif _file_ok(track):
            files.append(track)
    files.sort(key=lambda t: (0 if t.get("energy") == "high" else 1, -float(t.get("bpm") or 0)))
    return files or (synths if allow_synth else [])


def decide(rows: list[dict], headers: dict, game_id: str, reg: dict, pgn: str, *,
           target: float = 20.0, min_s: float = 15.0, max_s: float = 42.0, allow_synth: bool = True,
           pack: str | None = None, music: str | None = None, fps: int = 30) -> dict:
    """Rule-based edit decision. Set AURA_USE_LLM=1 to let hooks.llm_ideas replace the hook text."""
    scored = score_game(rows, headers)
    facts = scored["facts"]
    warnings: list[str] = []
    chosen_pack = pack or pick_pack(facts, scored["components"])
    pool = _tracks(reg, allow_synth)
    if music:
        forced = registry.get(reg, "music", music)
        pool = [forced] + [t for t in pool if t["id"] != forced["id"]]
    best = None
    best_key = None
    for track in pool:
        drop = None if track.get("source") == "test" else track.get("drop")
        window = choose_window(len(rows), scored["climax_ply"], float(track["bpm"]), drop,
                               target=target, min_s=min_s, max_s=max_s)
        key = (
            0 if window["in_range"] else 1,
            0 if not window.get("relaxed_drop") else 1,
            0 if track.get("source") != "test" else 1,
            abs(window["duration"] - target),
        )
        if best_key is None or key < best_key:
            best_key = key
            best = (track, window)
    if best is None:
        track = registry.get(reg, "music", None)
        window = choose_window(len(rows), scored["climax_ply"], float(track["bpm"]), None,
                               target=target, min_s=min_s, max_s=max_s)
        warnings.append("No music track available; using the first registry entry.")
    else:
        track, window = best
    if not window["in_range"]:
        warnings.append(f"Clip is {window['duration']:.1f}s, outside {min_s:.0f}–{max_s:.0f}s. The game is too short to pad further.")
    if window.get("relaxed_drop"):
        warnings.append(f"Drop of '{track.get('name')}' is too early for a {min_s:.0f}s cut, so the climax is not forced onto the drop.")
    options = hooks.options(facts)
    hook_id = options[0]["id"] if options else ""
    hook_text = options[0]["text"] if options else ""
    if os.environ.get("AURA_USE_LLM") == "1":
        try:
            ideas = hooks.llm_ideas(facts)
            if ideas:
                hook_text = ideas[0]
                hook_id = ""
        except Exception as e:
            warnings.append(f"LLM hook skipped: {e}")
    piece = registry.get(reg, "pieces", registry.get(reg, "packs", chosen_pack).get("pieces"))
    meta = copywriting.package(headers=headers, facts=facts, game_id=game_id, hook=hook_text, pgn=pgn,
                               music=track, piece_credit=piece.get("credit", ""), score=scored)
    cfg = {
        "climax_ply": scored["climax_ply"],
        "before": window["before"],
        "after": window["after"],
        "pace": window["pace"],
        "tail_beats": window["tail_beats"],
        "hook_id": hook_id,
        "hook_text": hook_text,
        "pack": chosen_pack,
        "music": track["id"],
        "fps": fps,
    }
    return {"cfg": cfg, "score": scored, "window": window, "track": track, "metadata": meta, "warnings": warnings}
