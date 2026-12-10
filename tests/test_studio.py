"""Tests for the render config, the shared renderer and the Puzzle Studio routes inside the web app (modules.ui.server).   python -m unittest tests.test_studio -v
No network, no Stockfish, no ffmpeg needed."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import chess

from modules.shorts import config as C
from modules.shorts.puzzle import render, source
from modules.shorts.puzzle.verify import Verdict

RETI = "rnb1kb1r/pp3ppp/2p5/4q3/4n3/3Q4/PPPB1PPP/2KR1BNR w kq - 0 9"


def puzzle_and_verdict():
    p = source.custom(RETI, "Qd8+ Kxd8 Bg5+ Kc7 Bd8#")
    v = Verdict(True, "ok", best_uci="d3d8", unique=True, mate_in=3, info_main="WHITE MATES IN 3",
                threat_text="BLACK THREATENS MATE", threat_arrows=[("e4", "f2")])
    return p, v


class Config(unittest.TestCase):
    def test_defaults_are_complete_and_idempotent(self):
        c = C.normalize(None)
        self.assertEqual(c, C.normalize(c))
        self.assertEqual(c["board"]["light"], "#ebdfc3")
        self.assertEqual(c["pieces"]["set"], "cburnett")

    def test_bad_values_fall_back(self):
        c = C.normalize({"board": {"light": "red", "flip": "sideways"}, "pieces": {"set": "../../etc"},
                         "duration": 9999, "captions": {"hook1": {"font": "nope", "size": "x"}},
                         "markers": [{"square": "z9"}, {"square": "e4", "icon": "mate"}],
                         "music": {"volume": 7}})
        self.assertEqual(c["board"]["light"], "#ebdfc3")
        self.assertEqual(c["board"]["flip"], "auto")
        self.assertEqual(c["pieces"]["set"], "cburnett")
        self.assertEqual(c["duration"], 60)
        self.assertEqual(c["captions"]["hook1"]["font"], "Poppins-Black")
        self.assertEqual(len(c["markers"]), 1)
        self.assertEqual(c["music"]["volume"], 1.0)

    def test_bundled_piece_sets_have_licenses(self):
        sets = {s["id"]: s for s in C.piece_sets()}
        for want in ("cburnett", "merida", "california", "staunty"):
            self.assertIn(want, sets)
            self.assertTrue(sets[want]["license"])
            self.assertTrue((C.PIECES_DIR / want / "LICENSE.txt").exists())
        self.assertFalse(sets["staunty"]["commercial_ok"])

    def test_presets_roundtrip(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(C, "PRESETS_DIR", Path(d)):
            name = C.save_preset("my look!", {"board": {"light": "#ffffff"}})
            self.assertEqual(name, "my_look")
            self.assertEqual(C.load_preset("my_look")["board"]["light"], "#ffffff")
            self.assertEqual(C.list_presets(), ["my_look"])
            with self.assertRaises(ValueError):
                C.delete_preset("default")

    def test_shipped_default_preset_is_the_default_look(self):
        self.assertEqual(C.load_preset("default"), C.normalize(None))


class Renderer(unittest.TestCase):
    def test_default_look_unchanged(self):
        p, v = puzzle_and_verdict()
        img = render.render_from_config(None, p, v)
        self.assertEqual(img.size, (1080, 1920))
        self.assertEqual(img.getpixel((render.BX + 3, render.BY + render.SQ - 3)), render.LIGHT)
        self.assertEqual(img.getpixel((540, 1700)), render.BG)

    def test_customisation_changes_the_frame(self):
        p, v = puzzle_and_verdict()
        base = render.render_from_config(None, p, v)
        sq = (render.BX + 3, render.BY + render.SQ - 3)
        themed = render.render_from_config({"board": {"light": "#ffffff", "dark": "#000000"}}, p, v)
        self.assertEqual(themed.getpixel(sq), (255, 255, 255))
        self.assertNotEqual(base.tobytes(), render.render_from_config({"pieces": {"set": "merida"}}, p, v).tobytes())
        self.assertNotEqual(base.tobytes(), render.render_from_config(
            {"captions": {"hook1": {"color": "#ff00ff", "text": "HELLO {SIDE}"}}}, p, v).tobytes())
        no_arrow = render.render_from_config({"arrows": {"per": {"e4f2": {"show": False}}}}, p, v)
        self.assertNotEqual(base.tobytes(), no_arrow.tobytes())
        self.assertNotEqual(base.tobytes(), render.render_from_config(
            {"markers": [{"square": "$to", "icon": "brilliant"}]}, p, v).tobytes())

    def test_hidden_caption_and_empty_variable(self):
        p, v = puzzle_and_verdict()
        v.threat_text = None
        img = render.render_from_config({"captions": {"hook2": {"show": False}}}, p, v)
        self.assertEqual(img.getpixel((540, 363)), render.BG)       # hook2 hidden
        self.assertEqual(render.text_ctx(p, v)["threat"], "")

    def test_black_to_move_flips(self):
        b = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 2 3"
        p = source.custom(b, "Nf6")
        v = Verdict(True, "ok", best_uci="g8f6", info_main="x")
        self.assertEqual(chess.Board(p.fen).turn, chess.BLACK)
        flipped = render.render_from_config(None, p, v)
        forced = render.render_from_config({"board": {"flip": "white"}}, p, v)
        self.assertNotEqual(flipped.tobytes(), forced.tobytes())


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from fastapi.testclient import TestClient
        except Exception as e:                                  # httpx missing
            raise unittest.SkipTest(f"TestClient unavailable: {e}")
        from modules.ui.server import app
        cls.c = TestClient(app, base_url="http://127.0.0.1:8000")

    def test_one_app_serves_both_pages_with_shared_navigation(self):
        home, studio = self.c.get("/"), self.c.get("/studio")
        self.assertEqual((home.status_code, studio.status_code), (200, 200))
        self.assertIn("game browser", home.text)
        self.assertIn("Puzzle Studio", studio.text)
        for page in (home, studio, self.c.get("/video")):
            self.assertIn("/static/nav.js", page.text)          # same nav on every page
        nav = self.c.get("/static/nav.js").text
        self.assertIn('href: "/studio"', nav)
        self.assertIn("Game browser", nav)
        self.assertEqual(self.c.get("/studio/static/app.js").status_code, 200)
        self.assertEqual(self.c.get("/api/styles").status_code, 200)   # game-browser API still there

    def test_catalog(self):
        j = self.c.get("/studio/api/catalog").json()
        self.assertIn("default", j["presets"])
        self.assertTrue(any(f["id"] == "Poppins-Black" for f in j["fonts"]))

    def test_preview_png(self):
        from dataclasses import asdict
        p, v = puzzle_and_verdict()
        prep = {"ok": True, "puzzle": asdict(p), "verdict": asdict(v)}
        r = self.c.post("/studio/api/preview?w=270", headers={"X-Requested-With": "studio"},
                        json={"prepared": prep, "config": {"board": {"light": "#ffffff"}}})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"\x89PNG"))

    def test_blocks_foreign_host_and_cross_site_writes(self):
        self.assertEqual(self.c.get("/studio/api/catalog", headers={"Host": "evil.example"}).status_code, 403)
        self.assertEqual(self.c.post("/studio/api/presets/x", json={}).status_code, 403)                  # no header
        self.assertEqual(self.c.post("/studio/api/presets/x", json={}, headers={
            "X-Requested-With": "studio", "Origin": "http://evil.example"}).status_code, 403)

    def test_game_browser_api_keeps_working_without_studio_header(self):
        self.assertEqual(self.c.post("/api/decision", json={}).status_code, 422)     # reaches the handler, not blocked by the studio guard

    def test_files_reject_traversal(self):
        self.assertEqual(self.c.get("/studio/files/..%2f..%2f/x").status_code, 404)


if __name__ == "__main__":
    unittest.main()
