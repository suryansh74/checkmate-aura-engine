"""MP4 render: headless Chromium draws every frame of scene.html, screenshots are piped to ffmpeg."""

import json
import subprocess
import time
from pathlib import Path

from modules.video import audio as beat_audio
from modules.video import scene as S

HTML = Path(__file__).parent / "scene.html"


def available() -> str | None:
    """None if rendering can run, else a human-readable reason."""
    try:
        import playwright  # noqa: F401
    except ImportError:
        return "Playwright is not installed. Run: pip install playwright && playwright install chromium"
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return "ffmpeg was not found. Install ffmpeg and make sure it is on your PATH."
    return None


def render(scene: dict, out_path: str, with_beat: bool = False, on_progress=None, fmt: str = "jpeg") -> dict:
    from playwright.sync_api import sync_playwright
    n = int(round(scene["duration"] * scene["fps"]))
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wav = out.with_suffix(".beat.wav")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg" if fmt == "jpeg" else "png",
           "-framerate", str(scene["fps"]), "-i", "-"]
    if with_beat:
        beat_audio.synth(scene, str(wav))
        cmd += ["-i", str(wav), "-c:a", "aac", "-b:a", "192k", "-shortest"]
    else:
        cmd += ["-an"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    t0 = time.time()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": scene["w"], "height": scene["h"]}, device_scale_factor=1)
        page.add_init_script("window.SCENE=%s;window.PIECES=%s;" % (json.dumps(scene), json.dumps(S.piece_data_urls())))
        page.goto(HTML.resolve().as_uri())
        page.wait_for_function("window.__ready===true")
        ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        try:
            for i in range(n):
                page.evaluate("t=>render(t)", i / scene["fps"])
                kw = {"type": "jpeg", "quality": 92} if fmt == "jpeg" else {"type": "png"}
                ff.stdin.write(page.screenshot(**kw))
                if on_progress:
                    on_progress(i + 1, n)
            ff.stdin.close()
            if ff.wait() != 0:
                raise RuntimeError("ffmpeg failed")
        finally:
            browser.close()
    if wav.exists():
        wav.unlink()
    return {"frames": n, "seconds": round(time.time() - t0, 1), "path": str(out)}
