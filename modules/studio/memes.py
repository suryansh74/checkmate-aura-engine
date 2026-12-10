"""Meme library routes of the studio (tab "Memes" at /studio/memes, API /studio/api/memes, clips /studio/meme-files/<id>/<file>).
Same guard as the rest of the studio (localhost Host header + X-Requested-With on writes) - installed by server.install()."""

import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import FileResponse

from modules.memes import download, library as L
from modules.studio import jobs

STATIC = Path(__file__).parent / "static"
router = APIRouter(prefix="/studio")
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".gif"}
MAX_UPLOAD = 400 * 1024 * 1024


def bad(msg: str, code: int = 400):
    raise HTTPException(code, msg)


def view(m: dict) -> dict:
    return {**m, "clip_url": f"/studio/meme-files/{m['id']}/{L.CLIP}", "thumb_url": f"/studio/meme-files/{m['id']}/{L.THUMB}"}


def catalog() -> list[dict]:
    return [view(m) for m in L.list_memes()]


def _num(v):
    return None if v in (None, "") else float(v)


def _common(b: dict) -> dict:
    return {"name": str(b.get("name", "")), "tags": b.get("tags", ""), "use_as": b.get("use_as", []), "chroma": b.get("chroma"),
            "notes": str(b.get("notes", "")), "license": str(b.get("license", ""))}


@router.get("/memes")
def page():
    return FileResponse(STATIC / "memes.html", headers={"Cache-Control": "no-store"})


@router.get("/api/memes")
def api_list(q: str = "", tag: str = "", use_as: str = ""):
    return {"memes": [view(m) for m in L.list_memes(q, tag, use_as)], "tags": L.all_tags(), "use_as": L.USE_AS}


@router.get("/api/memes/{mid}")
def api_get(mid: str):
    try:
        return view(L.get(mid))
    except (FileNotFoundError, ValueError) as e:
        bad(str(e), 404)


@router.post("/api/memes/url")
def api_add_url(b: dict = Body(...)):
    try:
        url = download.check_url(b.get("url", ""))
        start, end = _num(b.get("start")), _num(b.get("end"))
        if end is not None and (start or 0) >= end:
            bad("end must be after start")
    except ValueError as e:
        bad(str(e))
    kw = _common(b)

    def work(update):
        return view(download.add_from_url(url, start, end, progress=update, **kw))
    return {"job": jobs.submit("meme from URL", work)}


@router.post("/api/memes/upload")
async def api_upload(request: Request, filename: str, start: str = "", end: str = "", name: str = "", tags: str = "",
                     use_as: str = "", chroma_on: bool = False, chroma_color: str = "#00ff00", notes: str = "", license: str = ""):
    ext = Path(filename).suffix.lower()
    if ext not in VIDEO_EXT:
        bad(f"video file expected ({', '.join(sorted(VIDEO_EXT))})")
    tmp = Path(tempfile.mkdtemp(prefix="aura-meme-up-"))
    dest = tmp / ("upload" + ext)
    size = 0
    with open(dest, "wb") as fh:
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_UPLOAD:
                shutil.rmtree(tmp, ignore_errors=True)
                bad("file larger than 400 MB - trim it first")
            fh.write(chunk)
    if not size:
        shutil.rmtree(tmp, ignore_errors=True)
        bad("empty upload")
    kw = {"name": name or Path(filename).stem, "tags": tags, "use_as": [u for u in use_as.split(",") if u],
          "chroma": {"on": chroma_on, "color": chroma_color}, "notes": notes, "license": license}

    def work(update):
        try:
            update(30, "normalising to 1080-wide h264/aac")
            return view(L.add_clip(dest, start=_num(start) or 0.0, end=_num(end), **kw))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return {"job": jobs.submit("meme upload", work)}


@router.put("/api/memes/{mid}")
def api_update(mid: str, b: dict = Body(...)):
    try:
        return view(L.update(mid, b))
    except (FileNotFoundError, ValueError) as e:
        bad(str(e), 404)


@router.post("/api/memes/{mid}/trim")
def api_trim(mid: str, b: dict = Body(...)):
    try:
        L.get(mid)
        start, end = _num(b.get("start")) or 0.0, _num(b.get("end"))
    except (FileNotFoundError, ValueError) as e:
        bad(str(e), 404)

    def work(update):
        update(30, "re-trimming")
        return view(L.retrim(mid, start, end))
    return {"job": jobs.submit(f"trim {mid}", work)}


@router.delete("/api/memes/{mid}")
def api_delete(mid: str):
    try:
        L.delete(mid)
    except ValueError as e:
        bad(str(e))
    return {"deleted": mid}


@router.get("/meme-files/{mid}/{name}")
def meme_file(mid: str, name: str):
    if name not in (L.CLIP, L.THUMB) or not L.valid_id(mid):
        bad("not found", 404)
    p = L.folder(mid) / name
    if not p.is_file():
        bad("not found", 404)
    return FileResponse(p, headers={"Cache-Control": "no-cache"})
