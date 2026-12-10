"""Meme library + meme layers: config, timeline plan, ffmpeg composite, preview frame, studio routes.   python -m unittest tests.test_memes -v
Needs ffmpeg (skipped without it); no network (the URL download is mocked), no Stockfish."""

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest import mock

from modules.memes import download, library as L
from modules.shorts import config as C, meme as M
from modules.shorts.common import probe
from modules.shorts.puzzle import pipeline, source
from modules.shorts.puzzle.verify import Verdict

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
RETI = "rnb1kb1r/pp3ppp/2p5/4q3/4n3/3Q4/PPPB1PPP/2KR1BNR w kq - 0 9"


def make_clip(path: Path, seconds=3, green=False, audio=True, size="640x360"):
    src = f"color=c={'0x00ff00' if green else 'blue'}:s={size}:r=25:d={seconds}"
    vf = "drawbox=x=40:y=40:w=100:h=100:color=red:t=fill"
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", src]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    cmd += ["-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p"] + (["-c:a", "aac", "-shortest"] if audio else ["-an"]) + [str(path)]
    subprocess.run(cmd, check=True)
    return path


class MemeEnv(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="aura-meme-test-"))
        self.env = mock.patch.dict(os.environ, {"AURA_MEMES_DIR": str(self.tmp / "memes")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class Config(unittest.TestCase):
    def test_default_has_empty_memes_and_old_presets_load(self):
        self.assertEqual(C.normalize(None)["memes"], [])
        self.assertEqual(C.normalize({"board": {"light": "#ffffff"}})["memes"], [])

    def test_layer_sanitised(self):
        c = C.normalize({"memes": [{"meme": "../../etc", "mode": "overlay"}, "x", {"meme": "ok-1", "mode": "weird", "x": 9, "w": 0,
                                    "duck": -3, "duration": "", "chroma": {"on": True, "color": "red"}}] + [{"meme": "a"}] * 10})
        first = c["memes"][0]
        self.assertEqual((first["meme"], first["mode"], first["x"], first["duration"], first["duck"]), ("ok-1", "overlay", 1.0, None, 0.0))
        self.assertEqual(first["w"], 0.05)
        self.assertIsNone(first["chroma"]["color"])
        self.assertTrue(first["chroma"]["on"])
        self.assertEqual(len(c["memes"]), 4)
        self.assertEqual(len(C.normalize({"memes": [{"meme": "a"}] * 10})["memes"]), C.MAX_MEME_LAYERS)
        self.assertEqual(c, C.normalize(c))                       # idempotent

    def test_preset_roundtrip(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(C, "PRESETS_DIR", Path(d)):
            C.save_preset("m", {"memes": [{"meme": "abc", "mode": "cut_after"}]})
            self.assertEqual(C.load_preset("m")["memes"][0]["mode"], "cut_after")


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg needed")
class Library(MemeEnv):
    def test_add_normalises_lists_updates_deletes(self):
        src = make_clip(self.tmp / "a.mp4", 3, size="1280x720")
        m = L.add_clip(src, name="Shocked cat", tags="Reaction, Cat,cat", use_as=["reaction", "bogus"], start=0.5, end=2.5)
        self.assertEqual((m["width"], m["has_audio"], m["tags"], m["use_as"]), (1080, True, ["reaction", "cat"], ["reaction"]))
        self.assertAlmostEqual(m["duration"], 2.0, delta=0.15)
        d = L.folder(m["id"])
        for f in ("clip.mp4", "thumb.jpg", "meta.json"):
            self.assertTrue((d / f).exists(), f)
        codec = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
                                str(d / "clip.mp4")], capture_output=True, text=True).stdout.strip()
        self.assertEqual(codec, "h264")
        self.assertEqual(len(L.list_memes(q="shocked")), 1)
        self.assertEqual(len(L.list_memes(tag="dog")), 0)
        self.assertEqual(L.update(m["id"], {"tags": "x,y", "chroma": {"on": True, "color": "#00FF00"}})["tags"], ["x", "y"])
        t = L.retrim(m["id"], 0.5, 1.5)
        self.assertAlmostEqual(t["duration"], 1.0, delta=0.15)
        self.assertAlmostEqual(t["trim"]["start"], 1.0, delta=0.01)
        L.delete(m["id"])
        self.assertEqual(L.list_memes(), [])

    def test_mute_clip_and_bad_trim(self):
        m = L.add_clip(make_clip(self.tmp / "m.mp4", 2, audio=False), name="mute")
        self.assertFalse(m["has_audio"])
        with self.assertRaises(ValueError):
            L.add_clip(make_clip(self.tmp / "s.mp4", 2), start=1.9, end=2.0)
        self.assertEqual(len(L.list_memes()), 1)                  # failed add left nothing behind
        self.assertFalse([p for p in (self.tmp / "memes").iterdir() if p.name.startswith(".tmp")])

    def test_bad_ids(self):
        for bad in ("../x", "A b", ""):
            with self.assertRaises(ValueError):
                L.folder(bad)


class Download(MemeEnv):
    def test_url_checks(self):
        self.assertTrue(download.check_url("https://www.youtube.com/shorts/abc"))
        for bad in ("file:///etc/passwd", "ftp://x/y", "http://127.0.0.1/a", "http://localhost:8000/a", "notaurl", ""):
            with self.assertRaises(ValueError):
                download.check_url(bad)

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg needed")
    def test_add_from_url_uses_downloader_and_records_source(self):
        def fake_fetch(url, start, end, work):
            return make_clip(Path(work) / "dl.mp4", 3), {"title": "Funny", "webpage_url": url, "license": "Creative Commons"}
        with mock.patch.object(download, "fetch", fake_fetch):
            m = download.add_from_url("https://www.youtube.com/watch?v=abc", 2.0, 5.0, name="")
        self.assertEqual((m["name"], m["source_url"], m["trim"], m["license"]), ("Funny", "https://www.youtube.com/watch?v=abc", {"start": 2.0, "end": 5.0}, "Creative Commons"))

    def test_fetch_command_has_section_and_js_runtime(self):
        seen = []

        def fake_run(cmd, **kw):
            seen.append(cmd)
            return mock.Mock(returncode=1, stdout="", stderr="boom")
        with mock.patch.object(download.subprocess, "run", fake_run), self.assertRaises(RuntimeError):
            download.fetch("https://youtu.be/abc", 3, 8, self.tmp)
        self.assertEqual(len(seen), 2)                             # second try adds --remote-components
        self.assertIn("*3.00-8.00", seen[0])
        self.assertIn("--remote-components", seen[1])
        self.assertIn("--no-playlist", seen[0])


def prepared():
    p = source.custom(RETI, "Qd8+ Kxd8 Bg5+ Kc7 Bd8#")
    v = Verdict(True, "ok", best_uci="d3d8", unique=True, mate_in=3, info_main="WHITE MATES IN 3", threat_text="BLACK THREATENS MATE",
                threat_arrows=[("e4", "f2")])
    return {"ok": True, "reason": "ok", "puzzle": asdict(p), "verdict": asdict(v), "stockfish": {"depth": 0, "engine": "test"}}


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg needed")
class Layers(MemeEnv):
    def setUp(self):
        super().setUp()
        self.snd = L.add_clip(make_clip(self.tmp / "snd.mp4", 3), name="sound")["id"]
        self.green = L.add_clip(make_clip(self.tmp / "g.mp4", 3, green=True), name="green", chroma={"on": True, "color": "#00ff00"})["id"]
        self.mute = L.add_clip(make_clip(self.tmp / "mu.mp4", 3, audio=False), name="mute")["id"]

    def cfg(self, *layers, dur=4.0):
        return C.normalize({"duration": dur, "music": {"track": "none"}, "memes": list(layers)})

    def test_plan_timeline(self):
        c = self.cfg({"meme": self.snd, "mode": "cut_before"}, {"meme": self.mute, "mode": "overlay", "start": 1, "duration": 99},
                     {"meme": self.green, "mode": "cut_after", "clip_start": 1})
        p = M.resolve(c)
        self.assertAlmostEqual(p.pre_dur, 3.0, delta=0.15)
        self.assertAlmostEqual(p.total, p.pre_dur + 4 + 2, delta=0.3)
        ov = p.overlays[0]
        self.assertAlmostEqual(ov.dur, 3.0, delta=0.15)           # clamped to the clip
        self.assertAlmostEqual(ov.t0, p.pre_dur + 1, delta=0.01)
        self.assertFalse(ov.audio)                                 # mute clip never plays sound
        self.assertTrue(p.layers[0].audio)
        self.assertTrue(next(l for l in p.layers if l.id == self.green).chroma["on"])    # library default
        self.assertIsNone(M.resolve(self.cfg({"meme": self.snd, "show": False})))
        with self.assertRaises(ValueError):
            M.resolve(self.cfg({"meme": "nope-1234"}))

    def test_overlay_render_with_ducking(self):
        out = self.tmp / "o"
        res = pipeline.build_one(prepared(), self.cfg({"meme": self.snd, "mode": "overlay", "start": 1, "duration": 2, "w": 0.6}),
                                 out_root=out, ledger=False)
        q = res["qc"]
        self.assertTrue(q["checks"]["resolution_1080x1920"] and q["checks"]["duration_ok"] and q["checks"]["has_audio"], q)
        self.assertEqual(res["meta"]["memes"][0]["id"], self.snd)
        self.assertEqual(res["meta"]["render_config"]["memes"][0]["meme"], self.snd)
        self.assertNotEqual(self.frame(res["mp4"], 0.3), self.frame(res["mp4"], 1.8))     # the overlay appears

    def test_cut_render_adds_length_and_chroma(self):
        res = pipeline.build_one(prepared(), self.cfg({"meme": self.green, "mode": "cut_before"}, {"meme": self.snd, "mode": "cut_after", "duration": 1.5}),
                                 out_root=self.tmp / "c", ledger=False)
        d = float(probe(res["mp4"])["format"]["duration"])
        self.assertAlmostEqual(d, 3 + 4 + 1.5, delta=0.3)
        self.assertTrue(res["qc"]["checks"]["duration_ok"])
        self.assertAlmostEqual(res["meta"]["video_duration"], d, delta=0.3)

    def test_no_memes_is_unchanged_static_short(self):
        res = pipeline.build_one(prepared(), self.cfg(), out_root=self.tmp / "n", ledger=False)
        self.assertEqual(res["meta"]["memes"], [])
        self.assertAlmostEqual(res["qc"]["duration_s"], 4.0, delta=0.2)

    def frame(self, mp4, t):
        p = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(mp4), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           capture_output=True, check=True)
        return hash(p.stdout)

    def test_frame_at_preview(self):
        from PIL import Image
        board = Image.new("RGB", (1080, 1920), (5, 10, 18))
        c = self.cfg({"meme": self.snd, "mode": "cut_before"}, {"meme": self.green, "mode": "overlay", "start": 1, "duration": 2, "x": 0.5, "y": 0.5, "w": 0.5})
        p = M.resolve(c)
        cut = M.frame_at(c, board, 1.0, p)                         # inside the cut: the clip fills the canvas
        self.assertEqual(cut.size, (1080, 1920))
        self.assertNotEqual(cut.getpixel((540, 960)), board.getpixel((540, 960)))
        before = M.frame_at(c, board, p.pre_dur + 0.2, p)          # board before the overlay starts
        self.assertEqual(before.getpixel((540, 960)), (5, 10, 18))
        during = M.frame_at(c, board, p.pre_dur + 1.5, p)
        self.assertNotEqual(during.tobytes(), board.tobytes())     # overlay drawn; the green background is keyed out (red square stays)
        self.assertEqual(during.getpixel((10, 10)), (5, 10, 18))


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg needed")
class Routes(MemeEnv):
    def setUp(self):
        super().setUp()
        from fastapi.testclient import TestClient
        from modules.ui.server import app
        self.c = TestClient(app, base_url="http://127.0.0.1:8000")
        self.h = {"X-Requested-With": "studio"}

    def wait(self, jid):
        for _ in range(200):
            j = self.c.get(f"/studio/api/jobs/{jid}").json()
            if j["state"] in ("done", "error"):
                return j
            time.sleep(0.1)
        self.fail("job timeout")

    def test_page_and_blocked_writes(self):
        self.assertEqual(self.c.get("/studio/memes").status_code, 200)
        self.assertEqual(self.c.post("/studio/api/memes/url", json={"url": "https://youtu.be/x"}).status_code, 403)       # no header
        self.assertEqual(self.c.get("/studio/api/memes", headers={"Host": "evil.com"}).status_code, 403)
        self.assertEqual(self.c.post("/studio/api/memes/url", json={"url": "file:///etc/passwd"}, headers=self.h).status_code, 400)
        self.assertEqual(self.c.get("/studio/meme-files/..%2f..%2fx/clip.mp4").status_code, 404)

    def test_upload_edit_trim_delete_and_catalog(self):
        data = make_clip(self.tmp / "u.mp4", 3).read_bytes()
        r = self.c.post("/studio/api/memes/upload?filename=cat.mp4&name=Cat&tags=a,b&use_as=reaction,blunder&chroma_on=true", content=data, headers=self.h)
        self.assertEqual(r.status_code, 200, r.text)
        j = self.wait(r.json()["job"])
        self.assertEqual(j["state"], "done", j)
        mid = j["result"]["id"]
        lst = self.c.get("/studio/api/memes?q=cat&tag=a&use_as=blunder").json()
        self.assertEqual([m["id"] for m in lst["memes"]], [mid])
        self.assertEqual(self.c.get(f"/studio/meme-files/{mid}/clip.mp4").status_code, 200)
        self.assertEqual(self.c.get(f"/studio/meme-files/{mid}/thumb.jpg").status_code, 200)
        self.assertEqual(self.c.get(f"/studio/meme-files/{mid}/meta.json").status_code, 404)
        self.assertEqual(self.c.put(f"/studio/api/memes/{mid}", json={"tags": "z"}, headers=self.h).json()["tags"], ["z"])
        t = self.wait(self.c.post(f"/studio/api/memes/{mid}/trim", json={"start": 0.5, "end": 1.5}, headers=self.h).json()["job"])
        self.assertAlmostEqual(t["result"]["duration"], 1.0, delta=0.15)
        self.assertIn(mid, [m["id"] for m in self.c.get("/studio/api/catalog").json()["memes"]])
        self.assertEqual(self.c.delete(f"/studio/api/memes/{mid}", headers=self.h).status_code, 200)
        self.assertEqual(self.c.get(f"/studio/api/memes/{mid}").status_code, 404)
        self.assertEqual(self.c.post("/studio/api/memes/upload?filename=x.txt", content=b"hi", headers=self.h).status_code, 400)

    def test_preview_with_meme_at_time(self):
        mid = L.add_clip(make_clip(self.tmp / "p.mp4", 3), name="p")["id"]
        body = {"prepared": prepared(), "config": {"memes": [{"meme": mid, "mode": "cut_before"}]}}
        a = self.c.post("/studio/api/preview?w=270", json={**body, "t": 1.0}, headers=self.h)
        b = self.c.post("/studio/api/preview?w=270", json={**body, "t": 4.5}, headers=self.h)
        self.assertEqual((a.status_code, b.status_code), (200, 200))
        self.assertNotEqual(a.content, b.content)
        bad = self.c.post("/studio/api/preview", json={**body, "config": {"memes": [{"meme": "gone-0000"}]}}, headers=self.h)
        self.assertEqual(bad.status_code, 400)
        self.assertIn("not found", bad.json()["detail"])


if __name__ == "__main__":
    unittest.main()
