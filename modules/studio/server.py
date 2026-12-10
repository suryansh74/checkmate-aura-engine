"""Puzzle Studio (style 3 now; styles 2 and 1 become more tabs later) - routes mounted into the game-browser app.

One app, one server: modules/ui/server.py calls install(app), so the studio lives at http://127.0.0.1:8000/studio
next to the game browser (/). Page /studio, API /studio/api/*, finished videos /studio/files/*, music /studio/music-files/*.

Everything reuses the same code as the CLI: modules.shorts.puzzle.{source,verify,pipeline,render}. The live preview is
the final frame renderer (render_from_config), so what you see is what the MP4 shows.

Security: the app is published on 127.0.0.1 only; every request must carry a localhost Host header; studio writes also
need the page's X-Requested-With header and a same-origin Origin (blocks DNS rebinding and other websites posting to it).
"""

import io
import json
import random
import re
import threading
from pathlib import Path

from fastapi import APIRouter, Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from modules.shorts import config as C
from modules.shorts.common import slug
from modules.shorts.music import library as lib
from modules.shorts.puzzle import pipeline, render, source
from modules.studio import jobs, memes as memes_routes
from modules.shorts import meme as M

STATIC = Path(__file__).parent / "static"
OUT = pipeline.OUT
router = APIRouter(prefix="/studio")
PREFIX = "/studio"

_ENGINE = None
_ENGINE_LOCK = threading.Lock()
_SEEN: set[str] = set()                    # puzzles shown this session (random never repeats them)
_POOLS: dict[str, list[dict]] = {}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac", ".opus"}


# ---- security -----------------------------------------------------------------------------------------------

async def guard(request: Request, call_next):
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
    if host not in ("127.0.0.1", "localhost", "::1"):
        return JSONResponse({"error": "localhost only"}, status_code=403)
    if request.method not in ("GET", "HEAD") and request.url.path.startswith(PREFIX + "/"):
        origin = request.headers.get("origin")
        if (origin and origin.split("://", 1)[-1] != request.headers.get("host")) or \
                request.headers.get("x-requested-with") != "studio":
            return JSONResponse({"error": "blocked cross-site request"}, status_code=403)
    return await call_next(request)


def install(app: FastAPI) -> None:
    """Mount the studio into the game-browser app."""
    app.middleware("http")(guard)
    app.include_router(router)
    app.include_router(memes_routes.router)
    app.mount(PREFIX + "/static", StaticFiles(directory=STATIC), name="studio-static")


def bad(msg: str, code: int = 400):
    raise HTTPException(code, msg)


# ---- helpers ------------------------------------------------------------------------------------------------

def engine():
    global _ENGINE
    if _ENGINE is None:
        from modules.analysis.config import AnalysisConfig
        from modules.analysis.engine import Engine, EngineError
        c = AnalysisConfig()
        try:
            _ENGINE = Engine(threads=c.threads, hash_mb=c.hash_mb, require_version=c.require_version, cache_path=c.cache_path)
        except EngineError as e:
            bad(f"Stockfish problem: {e}. Run: make stockfish", 503)
    return _ENGINE


def make_filter(f: dict | None) -> source.Filter:
    f = f or {}
    d = source.Filter()
    ints = lambda k, dv: int(f[k]) if str(f.get(k, "")).strip() not in ("", "None") else dv
    lst = lambda k, dv: [t.strip() for t in (f[k].split(",") if isinstance(f.get(k), str) else f.get(k, dv)) if t.strip()] \
        if k in f else dv
    return source.Filter(min_rating=ints("min_rating", d.min_rating), max_rating=ints("max_rating", d.max_rating),
                         themes=lst("themes", d.themes), exclude=lst("exclude", d.exclude),
                         min_moves=ints("min_moves", d.min_moves), min_popularity=ints("min_popularity", d.min_popularity),
                         min_plays=ints("min_plays", d.min_plays))


def pick_random(flt: source.Filter, tries: int = 25, depth: int = 20) -> dict:
    key = flt.key()
    if key not in _POOLS:
        _POOLS[key] = source.pool(flt)
    used = set(source.load_ledger()) | _SEEN
    cands = [r for r in _POOLS[key] if r["PuzzleId"] not in used]
    if not cands:
        bad("no unused puzzles left for these filters - widen the rating range or themes", 404)
    skipped = []
    for i in random.sample(range(len(cands)), min(tries, len(cands))):
        p = source.from_row(cands[i])
        _SEEN.add(p.id)
        with _ENGINE_LOCK:
            prep = pipeline.prepare(p, engine(), depth)
        if prep["ok"]:
            prep["skipped"] = skipped
            return prep
        skipped.append(f"{p.id}: {prep['reason']}")
    bad(f"{tries} random puzzles failed the Stockfish check ({'; '.join(skipped[:3])}...) - try again", 404)


def music_rows() -> list[dict]:
    out = []
    for r in lib.load():
        ok = bool(r.get("file")) and lib.track_path(r).exists()
        out.append({"file": r["file"], "title": r["title"], "artist": r["artist"], "license": r["license"],
                    "credit": r["credit"], "used": int(r.get("used_count") or 0), "available": ok,
                    "url": f"{PREFIX}/music-files/{r['file']}" if ok else None})
    return out


def result_json(res: dict) -> dict:
    d = res["mp4"].parent
    v = int(res["mp4"].stat().st_mtime)
    m = res["meta"]
    return {"id": res["id"], "video_url": f"{PREFIX}/files/{res['id']}/{res['mp4'].name}?v={v}",
            "thumb_url": f"{PREFIX}/files/{res['id']}/{res['thumb'].name}?v={v}", "qc": res["qc"], "secs": round(res["secs"], 1),
            "meta": {k: m[k] for k in ("title", "description", "pinned_comment", "text_source")},
            "mp4_path": str(res["mp4"]), "folder": str(d)}


# ---- pages / catalog ----------------------------------------------------------------------------------------

@router.get("")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@router.get("/api/catalog")
def catalog():
    flt = source.Filter()
    return {"default_config": C.normalize(None), "fonts": C.fonts(), "pieces": C.piece_sets(),
            "board_themes": [{"id": k, "label": v[0], "light": v[1], "dark": v[2]} for k, v in C.BOARD_THEMES.items()],
            "icons": [{"id": k, "label": v[0], "color": v[2]} for k, v in C.MARKER_ICONS.items()],
            "presets": C.list_presets(), "music": music_rows(), "memes": memes_routes.catalog(),
            "meme_modes": [{"id": k, "label": v} for k, v in C.MEME_MODES.items()], "meme_layer": C.MEME_LAYER, "db_ready": source.DB_FILE.exists(),
            "filter_defaults": {"min_rating": flt.min_rating, "max_rating": flt.max_rating,
                                "themes": ",".join(flt.themes), "exclude": ",".join(flt.exclude)}}


# ---- presets ------------------------------------------------------------------------------------------------

@router.get("/api/presets/{name}")
def get_preset(name: str):
    try:
        return C.load_preset(name)
    except (FileNotFoundError, ValueError) as e:
        bad(str(e), 404)


@router.put("/api/presets/{name}")
def put_preset(name: str, cfg: dict = Body(...)):
    try:
        return {"name": C.save_preset(name, cfg), "presets": C.list_presets()}
    except ValueError as e:
        bad(str(e))


@router.delete("/api/presets/{name}")
def del_preset(name: str):
    try:
        C.delete_preset(name)
    except ValueError as e:
        bad(str(e))
    return {"presets": C.list_presets()}


# ---- puzzles ------------------------------------------------------------------------------------------------

def _download(update):
    update(5, "downloading the Lichess puzzle database (~300 MB, once)")
    source.download_db()
    return {"db_ready": True}


@router.post("/api/puzzle/random")
def puzzle_random(body: dict = Body(default={})):
    if not source.DB_FILE.exists():
        return JSONResponse({"download_job": jobs.submit("download puzzle database", _download)}, status_code=202)
    try:
        return pick_random(make_filter(body.get("filters")))
    except (ValueError, OSError) as e:
        bad(str(e))


@router.post("/api/puzzle/custom")
def puzzle_custom(body: dict = Body(...)):
    try:
        p = source.custom(str(body.get("fen", "")).strip(), str(body.get("solution", "")))
    except Exception as e:                              # illegal FEN / move
        bad(f"cannot read that position/solution: {e}")
    with _ENGINE_LOCK:
        prep = pipeline.prepare(p, engine(), 20, 14, require_unique=bool(body.get("require_unique", True)))
    return prep


@router.post("/api/puzzle/arrows")
def puzzle_arrows(prep: dict = Body(...)):
    p, v = pipeline.unpack(prep)
    return {"arrows": [{"from": a, "to": b, "key": k} for a, b, k in render.arrow_items(p, v)]}


@router.post("/api/preview")
def preview(body: dict = Body(...), w: int = 540):
    """The final frame; with meme layers, the frame at time body["t"] (seconds on the final timeline)."""
    try:
        p, v = pipeline.unpack(body["prepared"])
        cfg = C.normalize(body.get("config"))
        img = render.render_from_config(cfg, p, v)
        if cfg["memes"]:
            plan = M.resolve(cfg)
            if plan:
                img = M.frame_at(cfg, img, float(body.get("t") or 0), plan)
    except (KeyError, TypeError) as e:
        bad(f"bad request: {e}")
    except (RuntimeError, ValueError) as e:
        bad(str(e))
    if 0 < w < img.width:
        img = img.resize((w, round(img.height * w / img.width)))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/api/metadata")
def meta_draft(body: dict = Body(...)):
    try:
        return pipeline.draft_metadata(body["prepared"], body.get("config"))
    except (KeyError, ValueError) as e:
        bad(str(e))


# ---- render / batch / jobs ---------------------------------------------------------------------------------

def _render_job(update, prep, cfg, meta, ledger):
    return result_json(pipeline.build_one(prep, cfg, progress=lambda pct, step: update(pct, step),
                                          meta_override=meta, ledger=ledger))


@router.post("/api/render")
def api_render(body: dict = Body(...)):
    if not body.get("prepared", {}).get("ok"):
        bad("no verified puzzle loaded")
    try:
        cfg = C.normalize(body.get("config"))
        pipeline.pick_track(cfg["music"])               # fail fast on a missing track
        M.resolve(cfg)                                  # ... or a missing meme clip
    except ValueError as e:
        bad(str(e))
    return {"job": jobs.submit(f"render {body['prepared']['puzzle']['id']}", _render_job, body["prepared"], cfg,
                               body.get("metadata"), bool(body.get("ledger", True)))}


def _batch_job(update, n, flt, cfg, ledger):
    done, errors, tried = [], [], 0
    while len(done) < n and tried < n * 6:
        tried += 1
        base_pct = int(100 * len(done) / n)
        update(base_pct, f"{len(done) + 1}/{n}: picking + checking a puzzle", results=done)
        try:
            prep = pick_random(flt)
            res = pipeline.build_one(prep, cfg, ledger=ledger, progress=lambda pct, step: update(
                base_pct + int(pct / n), f"{len(done) + 1}/{n}: {step}"))
            done.append(result_json(res))
        except HTTPException as e:
            errors.append(str(e.detail))
            break
        except Exception as e:
            errors.append(f"{type(e).__name__}: {e}")
    return {"results": done, "errors": errors}


@router.post("/api/batch")
def api_batch(body: dict = Body(...)):
    n = int(body.get("n", 3))
    if not 1 <= n <= 50:
        bad("n must be 1-50")
    if not source.DB_FILE.exists():
        return JSONResponse({"download_job": jobs.submit("download puzzle database", _download)}, status_code=202)
    cfg = C.normalize(body.get("config"))
    try:
        pipeline.pick_track(cfg["music"])
    except ValueError as e:
        bad(str(e))
    return {"job": jobs.submit(f"batch {n}", _batch_job, n, make_filter(body.get("filters")), cfg, bool(body.get("ledger", True)))}


@router.get("/api/jobs/{jid}")
def job(jid: str):
    j = jobs.JOBS.get(jid)
    if not j:
        bad("unknown job", 404)
    return j


# ---- finished videos -----------------------------------------------------------------------------------------

def _out_dir(pid: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_\-]{1,40}", pid) or not (OUT / pid).is_dir():
        bad("not found", 404)
    return OUT / pid


@router.get("/files/{pid}/{name}")
def files(pid: str, name: str):
    p = _out_dir(pid) / name
    if "/" in name or "\\" in name or not p.is_file():
        bad("not found", 404)
    return FileResponse(p, headers={"Cache-Control": "no-store"})


@router.get("/api/outputs")
def outputs():
    rows = []
    for d in sorted(OUT.glob("*/metadata.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]:
        m = json.loads(d.read_text(encoding="utf-8"))
        rows.append({"id": d.parent.name, "title": m.get("title"), "video_url": f"{PREFIX}/files/{d.parent.name}/{m.get('video')}",
                     "thumb_url": f"{PREFIX}/files/{d.parent.name}/{m.get('thumbnail')}", "qc": m.get("qc", {}).get("pass")})
    return rows


@router.put("/api/outputs/{pid}/metadata")
def save_meta(pid: str, body: dict = Body(...)):
    d = _out_dir(pid)
    mp = d / "metadata.json"
    if not mp.exists():
        bad("render this puzzle first", 404)
    meta = json.loads(mp.read_text(encoding="utf-8"))
    for k in ("title", "description", "pinned_comment"):
        if isinstance(body.get(k), str) and body[k].strip():
            if body[k] != meta.get(k):
                meta[k], meta["text_source"] = body[k], "edited"
    pipeline.write_metadata_files(d, meta)
    return {"saved": True}


# ---- music ---------------------------------------------------------------------------------------------------

@router.get("/music-files/{name}")
def music_file(name: str):
    row = next((r for r in lib.load() if r["file"] == name), None)
    if not row or not lib.track_path(row).exists():
        bad("not found", 404)
    return FileResponse(lib.track_path(row))


@router.post("/api/music/fetch")
def music_fetch(body: dict = Body(default={})):
    limit = max(1, min(int(body.get("limit", 3)), 20))

    def work(update):
        from modules.shorts.music.__main__ import fetch
        update(10, f"downloading up to {limit} NCS track(s) with yt-dlp")
        return {"added": fetch(limit)}
    return {"job": jobs.submit("music fetch", work)}


@router.post("/api/music/upload")
async def music_upload(request: Request, filename: str, title: str = "", artist: str = "", license: str = "",
                       credit: str = ""):
    ext = Path(filename).suffix.lower()
    if ext not in AUDIO_EXT:
        bad(f"audio file expected ({', '.join(sorted(AUDIO_EXT))})")
    data = await request.body()
    if not data or len(data) > 80 * 1024 * 1024:
        bad("file empty or larger than 80 MB")
    name = slug(Path(filename).stem)[:60] or "track"
    d = lib.music_dir()
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"{name}{ext}"
    n = 2
    while dest.exists():
        dest = d / f"{name}_{n}{ext}"
        n += 1
    dest.write_bytes(data)
    try:
        info = pipeline.probe(dest)
        if not any(s.get("codec_type") == "audio" for s in info["streams"]):
            raise ValueError("no audio stream")
    except Exception as e:
        dest.unlink(missing_ok=True)
        bad(f"not a readable audio file: {e}")
    rows = lib.load()
    rows.append({"title": title or Path(filename).stem, "artist": artist or "me", "file": dest.name,
                 "license": license or "own / user-provided - you are responsible for the rights",
                 "credit": credit, "start_offset": "", "used_count": "0", "source_url": ""})
    lib.save(rows)
    return {"file": dest.name, "music": music_rows()}
