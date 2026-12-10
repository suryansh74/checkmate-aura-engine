"""Two-pass game analysis.

Pass 1 (scan, depth AURA_SCAN_DEPTH, MultiPV 2, every position): eval, best move, classification,
    win-percentage accuracy, and the list of sacrifice candidates.
Pass 2 (verify, depth AURA_VERIFY_DEPTH, MultiPV 2, candidates only): decides aura_brilliant and only_move.

aura_brilliant = sacrifice (sacrifice.py) AND played within gap_cp of the best move AND keeps >= min_adv_cp
                 AND the mover won the game AND NOT mop-up (already >= mopup_cp ahead without a forced mate)
                 OR the move is in assets/brilliant_overrides.json.
Classification uses these labels (chess.com-like names, our own rules):
    brilliant, great (only move, not already winning), best, excellent, good, inaccuracy, mistake, blunder, forced
"""

import csv
import io
import time

import chess
import chess.pgn

from modules.analysis import accuracy as acc
from modules.analysis import overrides as ovr
from modules.analysis import sacrifice
from modules.analysis import game_stats
from modules.analysis.config import AnalysisConfig
from modules.analysis.engine import Engine, Line

CSV_COLUMNS = ["ply", "move_number", "side", "san", "uci", "classification", "wintrchess_label", "eval",
               "best_move", "move_accuracy", "opening", "fen", "white_accuracy", "black_accuracy",
               "overall_accuracy", "aura_brilliant", "sac_kind", "sac_drop", "only_move", "win_loss",
               "verify_depth", "engine_version", "scan_depth"]


def _played_cp(after: chess.Board, lines_after: list[Line]) -> int:
    """Mover-POV value of the played move = minus the engine's eval of the resulting position (Lichess-style).
    Using the next position's own search (not the MultiPV line from before the move) catches blunders that
    the shallower line missed, e.g. Reti-Tartakower 8...Nxe4?? (mate in 3)."""
    if after.is_checkmate():
        return acc.MATE_CP
    if after.is_game_over():
        return 0
    return -lines_after[0].cp if lines_after else 0


def _eval_str_white(cp_mover: int, mover: chess.Color) -> str:
    cp = cp_mover if mover == chess.WHITE else -cp_mover
    if abs(cp) >= acc.MATE_CP - 500:
        n = acc.MATE_CP - abs(cp)
        return f"#{n}" if cp > 0 else f"#-{n}"
    return f"{cp / 100:.2f}"


def _san_of(board: chess.Board, uci: str) -> str:
    try:
        return board.san(chess.Move.from_uci(uci))
    except Exception:
        return ""


def analyze_game(game: chess.pgn.Game, cfg: AnalysisConfig | None = None, engine: Engine | None = None) -> dict:
    cfg = cfg or AnalysisConfig()
    own = engine is None
    eng = engine or Engine(threads=cfg.threads, hash_mb=cfg.hash_mb, require_version=cfg.require_version,
                           cache_path=cfg.cache_path)
    t0 = time.time()
    s0 = eng.searches
    try:
        result = game.headers.get("Result", "*")
        winner = chess.WHITE if result == "1-0" else chess.BLACK if result == "0-1" else None
        boards = [game.board()]
        moves = list(game.mainline_moves())
        for m in moves:
            b = boards[-1].copy(stack=False)
            b.push(m)
            boards.append(b)
        overrides = ovr.load(cfg.overrides_path)

        # ---- pass 1 ----
        scan = [eng.lines(b, cfg.scan_depth, cfg.multipv) for b in boards]
        t_scan = time.time() - t0

        rows, candidates = [], []
        for i, move in enumerate(moves):
            b, after = boards[i], boards[i + 1]
            mover = b.turn
            lines = scan[i]
            best = lines[0] if lines else None
            second = lines[1] if len(lines) > 1 else None
            played = _played_cp(after, scan[i + 1])
            best_cp = best.cp if best else played
            loss = acc.win_loss(best_cp, played)
            sac = sacrifice.detect(b, move, cfg.min_drop)
            override = overrides.get((b.epd(), move.uci()))
            row = {
                "ply": i + 1,
                "move_number": f"{b.fullmove_number}." if mover == chess.WHITE else f"{b.fullmove_number}...",
                "side": "white" if mover == chess.WHITE else "black",
                "san": b.san(move), "uci": move.uci(), "classification": "", "wintrchess_label": "",
                "eval": _eval_str_white(played, mover),
                "best_move": _san_of(b, best.uci) if best else "",
                "move_accuracy": round(acc.move_accuracy(loss), 1), "opening": "", "fen": after.fen(),
                "aura_brilliant": False, "sac_kind": sac["kind"] if sac else "", "sac_drop": sac["drop"] if sac else "",
                "only_move": False, "win_loss": round(loss, 2), "verify_depth": "", "engine_version": eng.version,
                "scan_depth": cfg.scan_depth,
                # "best" also needs a small loss: a shallow top move that the next search refutes is labelled by its loss
                "_best_is_played": bool(best and best.uci == move.uci()) and loss < 2,
                "_only_scan": bool(best and second and best.uci == move.uci()
                                   and acc.win_pct(best.cp) - acc.win_pct(second.cp) >= cfg.only_move_wp
                                   and acc.win_pct(second.cp) < 90),
                "_legal": b.legal_moves.count(),
            }
            rows.append(row)
            side_ok = (winner is not None and mover == winner) or not cfg.winning_side_only
            loose = (best_cp - played <= cfg.gap_cp + cfg.scan_margin_cp and played >= cfg.min_adv_cp - cfg.scan_margin_cp)
            if override or (sac and side_ok and loose):
                candidates.append((i, sac, override))

        # ---- pass 2 ----
        t1 = time.time()
        brilliants = []
        for i, sac, override in candidates:
            b, move, row = boards[i], moves[i], rows[i]
            lines = eng.lines(b, cfg.verify_depth, cfg.multipv)
            played_line = next((l for l in lines if l.uci == move.uci()), None)
            if played_line is None:
                pl = eng.lines(b, cfg.verify_depth, 1, root_moves=[move])
                played_line = pl[0] if pl else None
            best = lines[0] if lines else played_line
            second = lines[1] if len(lines) > 1 else None
            played_cp = played_line.cp if played_line else 0
            gap = best.cp - played_cp
            within = gap <= cfg.gap_cp
            keeps = played_cp >= cfg.min_adv_cp
            played_mate = played_line is not None and played_line.mate is not None and played_line.mate > 0
            mopup = best.cp >= cfg.mopup_cp and not played_mate
            only = bool(second and best.uci == move.uci()
                        and acc.win_pct(best.cp) - acc.win_pct(second.cp) >= cfg.only_move_wp)
            recapture_ok = True
            rc = sac.get("recapture_check") if sac else None
            if rc:  # our recapture would win the material back: still a sac only if the engine prefers another move
                rb = chess.Board(rc["fen"])
                rl = eng.lines(rb, cfg.verify_depth, 1)
                recapture_ok = not (rl and rl[0].uci == rc["uci"])
            rule = bool(sac) and recapture_ok and within and keeps and not mopup
            verdict = rule or bool(override)
            row.update(aura_brilliant=verdict, only_move=only, verify_depth=cfg.verify_depth,
                       eval=_eval_str_white(played_cp, b.turn), best_move=_san_of(b, best.uci))
            row["_verify"] = {"best_cp": best.cp, "played_cp": played_cp, "second_cp": second.cp if second else None,
                              "gap_cp": gap, "within": within, "recapture_ok": recapture_ok, "keeps": keeps, "mopup": mopup, "rule": rule,
                              "override": override.get("label") if override else None}
            if verdict:
                brilliants.append({"ply": row["ply"], "label": f"{row['move_number']}{row['san']}", "side": row["side"],
                                   "kind": sac["kind"] if sac else "override", "drop": sac["drop"] if sac else None,
                                   "eval": row["eval"], "best": row["best_move"], "gap_cp": gap, "only_move": only,
                                   "source": "rules" if rule else "override"})
        t_verify = time.time() - t1

        # ---- labels + accuracy ----
        for r in rows:
            if r["_legal"] == 1:
                cls = "forced"
            elif r["aura_brilliant"]:
                cls = "brilliant"
            elif r["_best_is_played"] and (r["only_move"] or r["_only_scan"]):
                cls = "great"
            elif r["_best_is_played"]:
                cls = "best"
            else:
                l = r["win_loss"]
                cls = ("excellent" if l < 2 else "good" if l < 5 else "inaccuracy" if l < 10
                       else "mistake" if l < 20 else "blunder")
            r["classification"] = cls
        w = acc.game_accuracy([r["move_accuracy"] for r in rows if r["side"] == "white"])
        bl = acc.game_accuracy([r["move_accuracy"] for r in rows if r["side"] == "black"])
        overall = acc.game_accuracy([r["move_accuracy"] for r in rows])
        for r in rows:
            r.update(white_accuracy=w, black_accuracy=bl, overall_accuracy=overall)
        verify = {r["ply"]: r.pop("_verify") for r in rows if "_verify" in r}
        for r in rows:
            for k in [k for k in r if k.startswith("_")]:
                r.pop(k)
        summary = game_stats.summarize(rows, dict(game.headers), engine_version=eng.version,
                                       scan_depth=cfg.scan_depth, verify_depth=cfg.verify_depth)
        return {
            "engine": eng.version, "threads": eng.threads, "hash_mb": eng.hash_mb, "config": cfg.public(),
            "headers": dict(game.headers), "result": result,
            "accuracy": {"white": w, "black": bl, "overall": overall},
            "brilliants": brilliants, "summary": summary, "candidates_verified": verify, "moves": rows,
            "timing_s": {"scan": round(t_scan, 2), "verify": round(t_verify, 2), "total": round(time.time() - t0, 2)},
            "engine_searches": eng.searches - s0,
        }
    finally:
        if own:
            eng.close()


def analyze_pgn(pgn: str, cfg: AnalysisConfig | None = None, engine: Engine | None = None) -> dict:
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None or not list(game.mainline_moves()):
        raise ValueError("PGN contains no moves")
    return analyze_game(game, cfg, engine)


def to_csv(result: dict) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in result["moves"]:
        w.writerow(r)
    return buf.getvalue()
