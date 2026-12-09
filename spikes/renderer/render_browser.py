"""Renderer B: headless Chromium draws each frame from the same scene (HTML/CSS), screenshots are piped to ffmpeg."""

import base64
import json
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

import scene as S


def piece_data_urls() -> dict:
    return {sym: "data:image/svg+xml;base64," + base64.b64encode(S.piece_svg(sym).encode()).decode()
            for sym in "KQRBNPkqrbnp"}


def render(sc: dict, audio_path: str, out_path: str, fmt: str = "jpeg", on_tick=None) -> dict:
    n = int(round(sc["duration"] * sc["fps"]))
    codec = "mjpeg" if fmt == "jpeg" else "png"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", codec, "-framerate", str(sc["fps"]),
           "-i", "-", "-i", audio_path, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-shortest", out_path]
    t_launch = time.time()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": sc["w"], "height": sc["h"]}, device_scale_factor=1)
        page.add_init_script("window.SCENE=%s;window.PIECES=%s;" % (json.dumps(sc), json.dumps(piece_data_urls())))
        page.goto((Path(__file__).parent / "scene.html").resolve().as_uri())
        page.wait_for_function("typeof window.render==='function'")
        page.evaluate("document.fonts.ready")
        launch_s = time.time() - t_launch
        ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        t0 = time.time()
        for i in range(n):
            page.evaluate("t=>render(t)", i / sc["fps"])
            kw = {"type": "jpeg", "quality": 92} if fmt == "jpeg" else {"type": "png"}
            ff.stdin.write(page.screenshot(**kw))
            if on_tick:
                on_tick(i)
        ff.stdin.close()
        ff.wait()
        elapsed = time.time() - t0
        browser.close()
    return {"frames": n, "seconds": elapsed, "launch_seconds": launch_s}
