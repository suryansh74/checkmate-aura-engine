"""API + page for 'Use for video': pick moment, hook, look and music, preview live, save, render MP4 versions."""

import csv
import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import chess.pgn
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from modules.approval import select_top_games as sel
from modules.video import hooks, registry, render_browser
from modules.video import scene as S

router = APIRouter()
STATIC = Path(__file__).parent / "static"
VIDEO_DIR = Path(os.environ.get("VIDEOS_DIR", "outputs/videos"))
ID_RE = re.compile(r"^[A-Za-z0-9]{8}$")

_pool = ThreadPoolExecutor(max_workers=1)          # one render at a time (it uses a whole browser)
_render: dict[str, dict] = {}
_lock = threading.Lock()
_pieces_cache: dict = {}


def _check_id(game_id: str) -> str:
    if not ID_RE.match(game_id):
        raise HTTPException(400, "Bad game id.")
    return game_id


def _load_game(game_id: str) -> tuple[list[dict], dict]:
    pgn_path, csv_path = sel._paths(_check_id(game_id))
    if not csv_path.exists():
        raise HTTPException(404, "This game has not been fetched and analysed yet. Open it in the game browser first (Go).")
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise HTTPException(404, "The analysis of this game is empty.")
    headers = {}
    if pgn_path.exists():
        g = chess.pgn.read_game(open(pgn_path, encoding="utf-8"))
        headers = dict(g.headers) if g else {}
    return rows, headers


class Config(BaseModel):
    climax_ply: int | None = None
    before: int = 3
    after: int = 2
    pace: int = 1
    hook_id: str = ""
    hook_text: str = ""
    pack: str | None = None
    overrides: dict = {}
    music: str | None = None


def _cfg_dict(c: Config) -> dict:
    return c.model_dump()


# ------------------------------------------------------------------ pages ---

@router.get("/video")
def page():
    return FileResponse(STATIC / "video.html")


@router.get("/video/scene.html")
def scene_page():
    return FileResponse(Path(render_browser.HTML))


# -------------------------------------------------------------------- API ---

@router.get("/api/video/options")
def options():
    reg = registry.load()
    return {"registry": reg, "sources": registry.SOURCES, "llm_available": bool(os.environ.get("GROQ_API_KEY")),
            "llm_model": os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b"), "render_problem": render_browser.available()}


@router.get("/api/video/pieces")
def pieces():
    if not _pieces_cache:
        _pieces_cache.update(S.piece_data_urls())
    return _pieces_cache


class TrackIn(BaseModel):
    name: str
    artist: str = ""
    source: str = "own"
    bpm: float | str | None = None
    first_beat: float | str | None = None
    drop: float | str | None = None
    credit: str = ""
    file: str = ""
    approved: bool = True


@router.post("/api/video/music")
def add_music(t: TrackIn):
    try:
        return registry.add_track(t.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/api/video/{game_id}/scene")
def scene(game_id: str, cfg: Config):
    rows, headers = _load_game(game_id)
    result = S.build(rows, headers, game_id, _cfg_dict(cfg), registry.load())
    result["game"] = {"white": headers.get("White", ""), "black": headers.get("Black", ""), "result": headers.get("Result", ""),
                      "white_elo": headers.get("WhiteElo", ""), "black_elo": headers.get("BlackElo", ""),
                      "date": headers.get("Date", "")}
    return result


class IdeasIn(BaseModel):
    climax_ply: int


@router.post("/api/video/{game_id}/hook-ideas")
def hook_ideas(game_id: str, body: IdeasIn):
    rows, headers = _load_game(game_id)
    facts = hooks.climax_facts(rows, headers, min(max(body.climax_ply, 1), len(rows)))
    try:
        return {"ideas": hooks.llm_ideas(facts), "model": os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")}
    except hooks.HookError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"Could not reach the language model: {e}")


def _project_dir(game_id: str) -> Path:
    return VIDEO_DIR / _check_id(game_id)


def _versions(game_id: str) -> list[dict]:
    d = _project_dir(game_id)
    out = []
    for p in sorted(d.glob("v*.mp4"), key=lambda x: int(re.sub(r"\D", "", x.stem) or 0)):
        meta = {}
        mp = p.with_suffix(".json")
        if mp.exists():
            meta = json.loads(mp.read_text(encoding="utf-8"))
        out.append({"name": p.name, "size_kb": round(p.stat().st_size / 1024), "made": meta.get("made", ""),
                    "summary": meta.get("summary", "")})
    return out


@router.get("/api/video/{game_id}/project")
def get_project(game_id: str):
    p = _project_dir(game_id) / "project.json"
    return {"project": json.loads(p.read_text(encoding="utf-8")) if p.exists() else None, "versions": _versions(game_id)}


@router.post("/api/video/{game_id}/project")
def save_project(game_id: str, cfg: Config):
    d = _project_dir(game_id)
    d.mkdir(parents=True, exist_ok=True)
    data = {"config": _cfg_dict(cfg), "saved_at": datetime.now().isoformat(timespec="seconds")}
    (d / "project.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    return {"ok": True, "saved_at": data["saved_at"]}


class RenderIn(BaseModel):
    config: Config
    with_beat: bool = False


def _do_render(game_id: str, cfg: dict, with_beat: bool, name: str, summary: str):
    key = game_id
    try:
        rows, headers = _load_game(game_id)
        built = S.build(rows, headers, game_id, cfg, registry.load())
        d = _project_dir(game_id)
        out = d / name

        def progress(i, n):
            with _lock:
                _render[key].update({"done": i, "total": n})

        info = render_browser.render(built["scene"], str(out), with_beat=with_beat, on_progress=progress)
        out.with_suffix(".json").write_text(json.dumps(
            {"config": cfg, "plan": built["plan"], "hook": built["hook_text"], "summary": summary,
             "made": datetime.now().isoformat(timespec="seconds"), "seconds": info["seconds"]}, indent=2), encoding="utf-8")
        with _lock:
            _render[key] = {"state": "done", "name": name, "seconds": info["seconds"], "plan": built["plan"]}
    except Exception as e:
        with _lock:
            _render[key] = {"state": "error", "message": f"{type(e).__name__}: {e}"}


@router.post("/api/video/{game_id}/render")
def start_render(game_id: str, body: RenderIn):
    problem = render_browser.available()
    if problem:
        raise HTTPException(501, problem)
    _load_game(game_id)
    with _lock:
        if _render.get(game_id, {}).get("state") == "working":
            raise HTTPException(409, "A render for this game is already running.")
    d = _project_dir(game_id)
    d.mkdir(parents=True, exist_ok=True)
    n = max([int(re.sub(r"\D", "", p.stem) or 0) for p in d.glob("v*.mp4")] + [0]) + 1
    name = f"v{n}.mp4"
    cfg = _cfg_dict(body.config)
    (d / "project.json").write_text(json.dumps({"config": cfg, "saved_at": datetime.now().isoformat(timespec="seconds")}, indent=2),
                                    encoding="utf-8")
    reg = registry.load()
    summary = "; ".join(f"{k}: {registry.get(reg, 'packs' if k == 'pack' else 'music', cfg.get(k) if k != 'pack' else cfg.get('pack'))['name']}"
                        for k in ("pack", "music"))
    with _lock:
        _render[game_id] = {"state": "working", "name": name, "done": 0, "total": 0}
    _pool.submit(_do_render, game_id, cfg, body.with_beat, name, summary)
    return {"name": name}


@router.get("/api/video/{game_id}/render/status")
def render_status(game_id: str):
    _check_id(game_id)
    with _lock:
        return dict(_render.get(game_id, {"state": "idle"}))


@router.get("/api/video/{game_id}/file/{name}")
def get_file(game_id: str, name: str):
    _check_id(game_id)
    if not re.fullmatch(r"v\d+\.mp4", name):
        raise HTTPException(400, "bad name")
    p = _project_dir(game_id) / name
    if not p.exists():
        raise HTTPException(404, "not found")
    return FileResponse(p, media_type="video/mp4")
