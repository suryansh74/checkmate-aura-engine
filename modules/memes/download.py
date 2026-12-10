"""Download a clip (or just the wanted part) from a YouTube / Shorts URL with yt-dlp, then add it to the library.

Approach reused from the Video creator bot's downloader code on this box (t174/dl.sh + vdl.sh, beluga_study/analyze.py,
chess-edits/render/pipeline.py): quiet yt-dlp, --no-playlist, a JS runtime for YouTube's player challenge
(--js-runtimes node, or deno; second try with --remote-components ejs:github), mp4/m4a preferred so nothing is re-encoded
twice, ~/.deno/bin on PATH, retries. Cookies (age-gated / "confirm you're not a bot" videos): set AURA_YTDLP_COOKIES=/path/cookies.txt
or AURA_YTDLP_COOKIES_FROM_BROWSER=chrome in .env. Nothing is ever uploaded anywhere.
"""

import glob
import ipaddress
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from modules.memes import library as L

FORMAT = ("bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/"
          "bv*[height<=1080]+ba/b[height<=1080]/b")


def check_url(url: str) -> str:
    u = urlparse((url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("paste a full http(s) video link, e.g. https://www.youtube.com/shorts/ID")
    h = u.hostname.lower()
    try:
        private = ipaddress.ip_address(h).is_private
    except ValueError:
        private = h == "localhost" or h.endswith(".local")
    if private:
        raise ValueError("local / private addresses are not allowed")
    return u.geturl()


def _base_cmd() -> list[str]:
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    try:
        import yt_dlp  # noqa: F401
    except ImportError:
        raise RuntimeError("yt-dlp is not installed: pip install yt-dlp (or ./setup.sh)")
    return [sys.executable, "-m", "yt_dlp"]


def _env() -> dict:
    return dict(os.environ, PATH=os.path.expanduser("~/.deno/bin") + os.pathsep + os.environ.get("PATH", ""))


def _attempts() -> list[list[str]]:
    js = ["--js-runtimes", "node"] if shutil.which("node") else (["--js-runtimes", "deno"] if shutil.which("deno", path=_env()["PATH"]) else [])
    return [js, ["--remote-components", "ejs:github"] + js]


def _cookie_args() -> list[str]:
    f, b = os.environ.get("AURA_YTDLP_COOKIES"), os.environ.get("AURA_YTDLP_COOKIES_FROM_BROWSER")
    return ["--cookies", f] if f else (["--cookies-from-browser", b] if b else [])


def fetch(url: str, start: float | None = None, end: float | None = None, workdir: Path | None = None) -> tuple[Path, dict]:
    """Download url (only start..end if given) into workdir. Returns (media file, yt-dlp info dict)."""
    url = check_url(url)
    work = Path(workdir or tempfile.mkdtemp(prefix="aura-meme-"))
    if end is not None and start is not None and end - start > L.MAX_SECONDS:
        raise ValueError(f"pick at most {L.MAX_SECONDS:.0f} s")
    sect = []
    if start is not None or end is not None:
        sect = ["--download-sections", f"*{float(start or 0):.2f}-{float(end):.2f}" if end else f"*{float(start or 0):.2f}-inf",
                "--force-keyframes-at-cuts"]
    err = ""
    for extra in _attempts():
        for f in work.glob("dl.*"):
            f.unlink()
        cmd = _base_cmd() + ["-q", "--no-warnings", "--no-playlist", "--retries", "5", "--fragment-retries", "5", "-f", FORMAT,
                             "--merge-output-format", "mp4", "--write-info-json", "-o", str(work / "dl.%(ext)s")] + \
            extra + _cookie_args() + sect + [url]
        p = subprocess.run(cmd, capture_output=True, text=True, env=_env())
        media = [f for f in work.glob("dl.*") if f.suffix not in (".json", ".part", ".ytdl")]
        if p.returncode == 0 and media:
            info = {}
            ij = work / "dl.info.json"
            if ij.exists():
                try:
                    d = json.loads(ij.read_text(encoding="utf-8"))
                    info = {k: d.get(k) for k in ("id", "title", "uploader", "channel", "duration", "license", "webpage_url")}
                except ValueError:
                    pass
            return media[0], info
        err = (p.stderr or p.stdout)[-600:].strip()
    raise RuntimeError("yt-dlp failed: " + (err or "unknown error") +
                       "\n(update it with: .venv/bin/pip install -U yt-dlp; for age/bot checks see AURA_YTDLP_COOKIES in the README)")


def add_from_url(url: str, start: float | None = None, end: float | None = None, progress=None, **meta) -> dict:
    say = progress or (lambda pct, step: None)
    work = Path(tempfile.mkdtemp(prefix="aura-meme-"))
    try:
        say(10, "downloading with yt-dlp" + (f" ({start or 0:.1f}-{end:.1f}s only)" if end else ""))
        media, info = fetch(url, start, end, work)
        say(65, "normalising to 1080-wide h264/aac")
        meta.setdefault("license", (info.get("license") or "")[:200])
        m = L.add_clip(media, source_url=info.get("webpage_url") or url, source_title=info.get("title") or "",
                       source_trim=(start or 0.0, end), **meta)
        say(100, "done")
        return m
    finally:
        shutil.rmtree(work, ignore_errors=True)
