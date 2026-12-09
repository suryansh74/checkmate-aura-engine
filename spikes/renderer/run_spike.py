"""
5-second renderer test: the SAME scene rendered by (A) Pillow + ffmpeg and (B) headless Chromium + ffmpeg.

    python spikes/renderer/run_spike.py [analysis.csv] [--game-id ID] [--around-ply N]

Default input: spikes/renderer/sample_opera.csv. Use your own with e.g. outputs/selected/<game_id>.csv.
Outputs go to outputs/spike/: a_pillow.mp4, b_browser.mp4, comparison.png, scene.json, results.json.
"""

import argparse
import json
import resource
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import audio  # noqa: E402
import render_browser  # noqa: E402
import render_pillow  # noqa: E402
import scene as S  # noqa: E402

OUT = Path("outputs/spike")


class Monitor(threading.Thread):
    """Samples the summed RSS of this process and all its children (ffmpeg, Chromium...)."""

    def __init__(self):
        super().__init__(daemon=True)
        self.peak, self._halt = 0, threading.Event()

    def run(self):
        me = psutil.Process()
        while not self._halt.is_set():
            try:
                total = me.memory_info().rss + sum(c.memory_info().rss for c in me.children(recursive=True))
                self.peak = max(self.peak, total)
            except psutil.Error:
                pass
            time.sleep(0.1)

    def stop(self):
        self._halt.set()
        self.join()


def cpu_seconds() -> float:
    s, c = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    return s.ru_utime + s.ru_stime + c.ru_utime + c.ru_stime


def measure(label: str, fn):
    mon = Monitor()
    mon.start()
    c0, w0 = cpu_seconds(), time.time()
    info = fn()
    wall, cpu = time.time() - w0, cpu_seconds() - c0
    mon.stop()
    info.update({"label": label, "wall_s": round(wall, 2), "cpu_s": round(cpu, 2),
                 "peak_rss_mb": round(mon.peak / 1e6), "ms_per_frame": round(1000 * info["seconds"] / info["frames"], 1)})
    return info


def frame_at(video: Path, t: float, dest: Path):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", str(dest)], check=True)


def ssim(a: Path, b: Path) -> str:
    r = subprocess.run(["ffmpeg", "-i", str(a), "-i", str(b), "-lavfi", "ssim", "-f", "null", "-"], capture_output=True, text=True)
    for line in r.stderr.splitlines():
        if "SSIM" in line and "All:" in line:
            return line.split("All:")[1].split()[0]
    return "n/a"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("analysis_csv", nargs="?", default=str(Path(__file__).parent / "sample_opera.csv"))
    ap.add_argument("--game-id", default="rUaAugU8")
    ap.add_argument("--around-ply", type=int)
    ap.add_argument("--png", action="store_true", help="renderer B: lossless PNG frames instead of JPEG q92")
    a = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    rows = S.read_rows(a.analysis_csv)
    f, t = S.pick_window(rows, a.around_ply)
    sc = S.build(rows, a.game_id, f, t)
    (OUT / "scene.json").write_text(json.dumps(sc))
    audio.synth(sc, str(OUT / "beat.wav"))
    print(f"Scene: plies {f}-{t}, {sc['duration']}s @ {sc['fps']} fps, {sc['w']}x{sc['h']}, climax ply {sc['climax_ply']}, "
          f"{sc['bpm']} BPM ({len(sc['pieces'])} pieces)")

    va, vb = OUT / "a_pillow.mp4", OUT / "b_browser.mp4"
    res_a = measure("A  Pillow + ffmpeg", lambda: render_pillow.render(sc, str(OUT / "beat.wav"), str(va)))
    res_b = measure(f"B  Chromium ({'PNG' if a.png else 'JPEG q92'}) + ffmpeg",
                    lambda: render_browser.render(sc, str(OUT / "beat.wav"), str(vb), "png" if a.png else "jpeg"))

    ct = sc["impacts"][0]
    times = [0.7, ct + 0.12, sc["duration"] - 0.5]
    tiles = []
    for i, tm in enumerate(times):
        for name, v in (("a", va), ("b", vb)):
            dest = OUT / f"frame_{name}{i}.png"
            frame_at(v, tm, dest)
            tiles.append(Image.open(dest).convert("RGB").resize((360, 640)))
    sheet = Image.new("RGB", (360 * 6, 640))
    for i, im in enumerate(tiles):
        sheet.paste(im, (i * 360, 0))
    sheet.save(OUT / "comparison.png")

    res = {"scene": {"seconds": sc["duration"], "fps": sc["fps"], "size": f"{sc['w']}x{sc['h']}"},
           "A": res_a, "B": res_b, "ssim_a_vs_b": ssim(va, vb),
           "size_kb": {"A": round(va.stat().st_size / 1024), "B": round(vb.stat().st_size / 1024)}}
    (OUT / "results.json").write_text(json.dumps(res, indent=2))
    print(f"\n{'renderer':<30}{'ms/frame':>9}{'render s':>9}{'wall s':>8}{'cpu s':>7}{'peak RAM':>10}{'mp4 KB':>8}")
    for r, k in ((res_a, "A"), (res_b, "B")):
        print(f"{r['label']:<30}{r['ms_per_frame']:>9}{r['seconds']:>9.1f}{r['wall_s']:>8}{r['cpu_s']:>7}{r['peak_rss_mb']:>8} MB{res['size_kb'][k]:>8}")
    print(f"browser start-up: {res_b['launch_seconds']:.1f}s | SSIM A vs B: {res['ssim_a_vs_b']} | machine: {psutil.cpu_count()} CPU, "
          f"{psutil.virtual_memory().total / 1e9:.1f} GB")
    per = {k: res[k]["seconds"] / res["scene"]["seconds"] for k in ("A", "B")}
    print("Render time per second of video: A %.1fs, B %.1fs  ->  one 45 s Short: A %.1f min, B %.1f min" %
          (per["A"], per["B"], per["A"] * 45 / 60, per["B"] * 45 / 60))
    print(f"Outputs in {OUT}/")


if __name__ == "__main__":
    main()
