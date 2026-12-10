"""
Game browser - local web page to review the best game before making a Short. Also hosts the Puzzle Studio (/studio).

    make ui          ->  http://localhost:8000   (Puzzle Studio: http://localhost:8000/studio)

Pick a style, press Go: the best not-yet-decided game of the persistent CSV is fetched, analysed (once,
cached in outputs/selected/) and shown on a board with a chess.com-style move list.
Reject = never suggested again (reason saved). Binds to 127.0.0.1 only.
"""

import csv
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import chess
import chess.pgn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from modules.approval import decisions
from modules.approval import full_dataset_stats as collector
from modules.approval import select_top_games as sel
from modules.approval import stats_store as store
from modules.studio import server as studio
from modules.ui import video_routes
from modules.video import hooks as _hooks

STATIC = Path(__file__).parent / "static"
_hooks.load_dotenv()                          # GROQ_API_KEY etc. from .env (git-ignored)
app = FastAPI(title="Checkmate Aura - game browser")
app.include_router(video_routes.router)
studio.install(app)                           # Puzzle Studio at /studio (same server, same port)
app.mount("/static", StaticFiles(directory=STATIC), name="static")      # shared nav.js

# Styles = content recipes. Only styles that have data behind them are enabled.
STYLES = [
    {"id": "style2", "name": "Style 2 - Lichess game for a general audience", "enabled": True, "note": ""},
    {"id": "style3", "name": "Style 3 - Question post (static position)", "enabled": True,
     "note": "uses the same game suggestions for now"},
    {"id": "style6", "name": "Style 6 - Story angle (experimental)", "enabled": True,
     "note": "uses the same game suggestions for now"},
    {"id": "style1", "name": "Style 1 - Grandmaster game", "enabled": False,
     "note": "needs a verified grandmaster game source (not built yet)"},
]

_pool = ThreadPoolExecutor(max_workers=1)      # the analyzer handles one game at a time
_jobs: dict[str, dict] = {}
_lock = threading.Lock()


@app.middleware("http")
async def only_localhost(request: Request, call_next):
    host = request.headers.get("host", "").split(":")[0]
    if host not in ("localhost", "127.0.0.1"):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    return await call_next(request)


# ---------------------------------------------------------------- helpers ---

def _stats_row(game_id: str) -> dict | None:
    with store.locked():
        for r in store.load():
            if r["game_id"] == game_id:
                return r
    return None


def _files_ready(game_id: str) -> bool:
    pgn, analysis = sel._paths(game_id)
    return pgn.exists() and analysis.exists()


def _run_job(row: dict) -> None:
    gid = row["game_id"]
    try:
        sel.process_game(row, 1)
        state = {"state": "done"}
    except collector.GameFailed as e:       # permanently unusable -> rejected, UI moves on
        decisions.mark_rejected(gid, f"unusable game: {e}")
        state = {"state": "rejected", "message": f"Lichess/analyzer refused this game ({e}); it was rejected."}
    except collector.TransientError as e:   # temporary -> do not reject
        state = {"state": "error", "message": f"Service problem: {e}. Try again in a moment."}
    except Exception as e:
        state = {"state": "error", "message": f"{type(e).__name__}: {e}"}
    with _lock:
        _jobs[gid] = state


def _ensure_game(row: dict) -> str:
    """'ready' if saved, otherwise start (or join) the background job and return 'working'."""
    gid = row["game_id"]
    if _files_ready(gid):
        return "ready"
    with _lock:
        job = _jobs.get(gid)
        if job and job.get("state") == "working":
            return "working"
        _jobs[gid] = {"state": "working"}
    _pool.submit(_run_job, row)
    return "working"


def _candidate_json(r: dict) -> dict:
    d = decisions.load().get(r["game_id"], {})
    return {"game_id": r["game_id"], "id": r["id"], "total_brilliants": r.get("total_brilliants"),
            "white_brilliants": r.get("white_brilliants"), "black_brilliants": r.get("black_brilliants"),
            "highest_brilliant_score": r.get("highest_brilliant_score"),
            "overall_accuracy": r.get("overall_accuracy"), "total_moves": r.get("total_moves"),
            **{k: r.get(k) for k in ("short_score", "winner_brilliants", "best_sac_piece", "sac_material", "only_move_count",
                                     "ends_in_mate", "termination", "comeback", "rating_diff", "brilliant_phase")},
            "decision": d.get("status", "pending")}


def _moves_and_summary(game_id: str) -> dict:
    pgn_path, csv_path = sel._paths(game_id)
    game = chess.pgn.read_game(open(pgn_path, encoding="utf-8"))
    h = dict(game.headers) if game else {}
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    moves, prev_fen = [], chess.STARTING_FEN
    counts = {"white": {}, "black": {}}
    for r in rows:
        best_uci = ""
        try:
            b = chess.Board(prev_fen)
            best_uci = b.parse_san(r["best_move"]).uci() if r.get("best_move") else ""
        except Exception:
            pass
        cls = r.get("classification", "")
        counts[r["side"]][cls] = counts[r["side"]].get(cls, 0) + 1
        moves.append({"ply": int(r["ply"]), "move_number": r.get("move_number", ""), "side": r["side"],
                      "san": r["san"], "uci": r["uci"], "classification": cls, "eval": r.get("eval", ""),
                      "best_move": r.get("best_move", ""), "best_uci": best_uci,
                      "move_accuracy": r.get("move_accuracy", ""), "opening": r.get("opening", ""),
                      "fen": r["fen"]})
        prev_fen = r["fen"]
    first = rows[0] if rows else {}
    return {"headers": {k: h.get(k, "") for k in ("White", "Black", "WhiteElo", "BlackElo", "Event", "Site",
                                                  "Date", "Result", "Termination", "TimeControl", "Opening")},
            "summary": {"white_accuracy": first.get("white_accuracy"), "black_accuracy": first.get("black_accuracy"),
                        "overall_accuracy": first.get("overall_accuracy"), "counts": counts},
            "start_fen": chess.STARTING_FEN, "moves": moves}


# -------------------------------------------------------------------- API ---

class GoRequest(BaseModel):
    style: str = "style2"
    skip: list[str] = []


class DecisionRequest(BaseModel):
    game_id: str
    status: str
    reason: str = ""


@app.get("/api/styles")
def styles():
    return STYLES


@app.get("/api/status")
def status():
    ranked, total, excluded = sel.ranked_candidates()
    return {"analysed_games": total, "decided": excluded, "available": len(ranked)}


@app.post("/api/go")
def go(req: GoRequest):
    """Best not-yet-decided game (not skipped in this session). Starts fetching/analysing it if needed."""
    if not any(s["id"] == req.style and s["enabled"] for s in STYLES):
        raise HTTPException(400, "This style is not available yet.")
    ranked, total, excluded = sel.ranked_candidates()
    skip = set(req.skip)
    for r in ranked:
        if r["game_id"] in skip:
            continue
        return {"candidate": _candidate_json(r), "state": _ensure_game(r),
                "available": len(ranked), "analysed_games": total}
    raise HTTPException(404, "No suggestion left. Run `make collect` to add more games, or clear your skips.")


@app.get("/api/game/{game_id}")
def game(game_id: str, fetch: bool = False):
    row = _stats_row(game_id)
    if row is None:
        raise HTTPException(404, "Unknown game id (not in the persistent CSV).")
    state = "ready" if _files_ready(game_id) else None
    if state is None:
        with _lock:
            job = _jobs.get(game_id)
        if job is None and fetch:
            _ensure_game(row)
            job = {"state": "working"}
        state = (job or {}).get("state", "missing")
        if state in ("error", "rejected"):
            return {"state": state, "message": job.get("message", ""), "candidate": _candidate_json(row)}
        if state != "done":
            return {"state": state if state != "done" else "ready", "candidate": _candidate_json(row)}
    return {"state": "ready", "candidate": _candidate_json(row), **_moves_and_summary(game_id)}


@app.post("/api/decision")
def decision(req: DecisionRequest):
    if req.status not in (decisions.REJECTED, decisions.PENDING, decisions.ACCEPTED):
        raise HTTPException(400, "bad status")
    decisions.mark(req.game_id, req.status, req.reason)
    return {"ok": True}


@app.get("/api/rejected")
def rejected():
    out = []
    for gid, d in decisions.load().items():
        if d["status"] != decisions.REJECTED:
            continue
        row = _stats_row(gid)
        out.append({"game_id": gid, "reason": d.get("reason", ""), "decided_at": d.get("decided_at", ""),
                    "total_brilliants": (row or {}).get("total_brilliants"),
                    "highest_brilliant_score": (row or {}).get("highest_brilliant_score")})
    return out


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


def main():
    import os
    import uvicorn
    host = os.environ.get("AURA_HOST", "127.0.0.1")          # the Docker image sets 0.0.0.0; compose publishes it on 127.0.0.1 only
    print("Checkmate Aura: http://localhost:8000 (game browser)   http://localhost:8000/studio (puzzle studio)   Ctrl+C to stop")
    uvicorn.run(app, host=host, port=8000, log_level="warning")


if __name__ == "__main__":
    main()
