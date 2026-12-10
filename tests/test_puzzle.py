"""Quick tests for the style-3 puzzle builder.   python -m unittest tests.test_puzzle -v
No network. The engine test is skipped when Stockfish 17.1 is not installed."""

import os
import tempfile
import unittest
from pathlib import Path

import chess

from modules.shorts.puzzle import source, metadata, render
from modules.shorts.puzzle.verify import Verdict

ROW = {"PuzzleId": "o9lBV", "FEN": "6k1/5ppp/8/8/8/8/5PPP/1q3RK1 w - - 0 1", "Moves": "g1h1 b1f1", "Rating": "1900",
       "Themes": "mate mateIn1", "NbPlays": "1234", "Popularity": "90", "GameUrl": "https://lichess.org/abc#1"}
RETI = "rnb1kb1r/pp3ppp/2p5/4q3/4n3/3Q4/PPPB1PPP/2KR1BNR w kq - 0 9"


class Source(unittest.TestCase):
    def test_lichess_row_applies_setup_move(self):
        p = source.from_row(ROW)
        self.assertEqual(p.solution, ["b1f1"])
        self.assertEqual(p.side, "black")
        self.assertEqual(p.url, "https://lichess.org/training/o9lBV")

    def test_filter(self):
        flt = source.Filter(min_moves=1, min_plays=0)
        self.assertTrue(source._keep(ROW, flt) is False)          # mateIn1 not in default themes
        flt.themes = ["mateIn1"]
        self.assertTrue(source._keep(ROW, flt))
        flt.exclude = ["mate"]
        self.assertFalse(source._keep(ROW, flt))

    def test_custom_san_and_order_is_seeded(self):
        p = source.custom(RETI, "Qd8+ Kxd8 Bg5+ Kc7 Bd8#")
        self.assertEqual(p.solution[0], "d3d8")
        rows = [{"PuzzleId": x} for x in "abcdef"]
        self.assertEqual(source.order(rows, "s1"), source.order(list(reversed(rows)), "s1"))
        self.assertNotEqual([r["PuzzleId"] for r in source.order(rows, "s1")],
                            [r["PuzzleId"] for r in source.order(rows, "s2")])


class Render(unittest.TestCase):
    def test_frame(self):
        img = render.render_frame(RETI, "WHITE TO MOVE", "CAN YOU FIND IT?", [("WHITE MATES IN 3", render.GOLD)],
                                  [("e4", "f2")])
        self.assertEqual(img.size, (1080, 1920))
        self.assertEqual(img.getpixel((render.BX + 3, render.BY + render.SQ - 3)), render.LIGHT)   # a8 is light
        self.assertEqual(img.getpixel((540, 1700)), render.BG)

    def test_black_is_flipped(self):
        self.assertEqual(render.sq_xy(chess.H1, True), (render.BX, render.BY))


class Metadata(unittest.TestCase):
    def test_titles_have_no_moves_and_solution_is_hidden(self):
        p = source.custom(RETI, "Qd8+ Kxd8 Bg5+ Kc7 Bd8#")
        v = Verdict(True, "ok", best_uci="d3d8", unique=True, mate_in=3, info_main="WHITE MATES IN 3")
        m = metadata.build(p, v, {"credit": "Track: X - Y [NCS Release]"})
        self.assertIsNone(metadata.MOVE_RE.search(m["title"]))
        self.assertIn("1.Qd8+", m["description"])
        self.assertLess(m["description"].index("SPOILER"), m["description"].index("1.Qd8+"))
        self.assertIn("#chesspuzzle", m["description"])
        self.assertIn("NCS Release", m["description"])


class Music(unittest.TestCase):
    def test_least_used_track(self):
        from modules.shorts.music import library as lib
        with tempfile.TemporaryDirectory() as d:
            os.environ["AURA_MUSIC_DIR"] = d
            try:
                for n in ("a.mp3", "b.mp3"):
                    Path(d, n).write_bytes(b"x")
                lib.save([{"title": "A", "file": "a.mp3", "used_count": "2"},
                          {"title": "B", "file": "b.mp3", "used_count": "1"},
                          {"title": "C", "file": "missing.mp3", "used_count": "0"}])
                self.assertEqual(lib.pick()["title"], "B")
                lib.mark_used(lib.pick())                    # B -> 2, tie with A: alphabetical
                self.assertEqual(lib.pick()["title"], "A")
                self.assertEqual(lib.find_section(Path(d, "a.mp3"), 15, "12.5"), 12.5)
            finally:
                del os.environ["AURA_MUSIC_DIR"]


class Engine(unittest.TestCase):
    def test_reti_mate_in_3(self):
        from modules.analysis.engine import Engine as E, EngineError
        from modules.shorts.puzzle.verify import verify
        try:
            eng = E(cache_path="")
        except EngineError as e:
            raise unittest.SkipTest(str(e))
        try:
            v = verify(RETI, ["d3d8"], eng, depth=16)
            self.assertTrue(v.ok, v.reason)
            self.assertEqual(v.mate_in, 3)
            self.assertEqual(v.info_main, "WHITE MATES IN 3")
            self.assertFalse(verify(RETI, ["d3d4"], eng, depth=16).ok)
        finally:
            eng.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
