"""Regression tests for modules.analysis on four famous games.

    python -m unittest tests.test_regression -v        (or: make test)

The engine tests need Stockfish 17.1 (python scripts/get_stockfish.py) and take about a minute on one thread.
They use a fresh temporary cache, so they measure real engine time. Fully offline.
"""

import os
import tempfile
import time
import unittest
from pathlib import Path

import chess

from modules.analysis import accuracy as acc
from modules.analysis import sacrifice
from modules.analysis.config import AnalysisConfig

DATA = Path(__file__).parent / "data"

EXPECTED = {
    "anderssen_kieseritzky_immortal_1851": {"22.Qf6+"},
    "anderssen_dufresne_evergreen_1852": {"20.Rxe7+", "21.Qxd7+"},
    "lasker_bauer_amsterdam_1889": {"15.Bxh7+", "17.Bxg7"},
    "reti_tartakower_vienna_1910": {"9.Qd8+"},
}
NEVER = {"lasker_bauer_amsterdam_1889": {"38.Qxd3", "30.Rxf6+"}}


class NoEngine(unittest.TestCase):
    def test_qxd3_net_material(self):
        b = chess.Board("8/8/Qp1rk3/8/7P/1P1p4/P1PP2P1/6K1 w - - 0 38")
        info = sacrifice.detect(b, chess.Move.from_uci("a6d3"))
        # Q for R + P after 38...Rxd3 39.cxd3: net 3, not the 8 the old script reported
        self.assertEqual(info["drop"], 3)

    def test_quiet_move_is_not_a_sac(self):
        b = chess.Board()
        self.assertIsNone(sacrifice.detect(b, chess.Move.from_uci("e2e4")))

    def test_accuracy_formula(self):
        self.assertAlmostEqual(acc.win_pct(0), 50.0)
        self.assertAlmostEqual(acc.move_accuracy(0), 100.0, places=2)
        self.assertLess(acc.move_accuracy(acc.win_loss(10000, -10000)), 1.0)
        # mates are clamped: a "mate in 1" vs "mate in 3" choice costs (almost) nothing
        self.assertGreater(acc.move_accuracy(acc.win_loss(9999, 9997)), 99.9)


def _engine_or_skip():
    from modules.analysis.engine import Engine, EngineError
    tmp = tempfile.mkdtemp(prefix="aura-test-")
    cfg = AnalysisConfig()
    cfg.cache_path = os.path.join(tmp, "evals.sqlite")
    try:
        eng = Engine(threads=cfg.threads, hash_mb=cfg.hash_mb, require_version=cfg.require_version,
                     cache_path=cfg.cache_path)
    except EngineError as e:
        raise unittest.SkipTest(str(e))
    return cfg, eng


class FamousGames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg, cls.eng = _engine_or_skip()
        cls.results = {}

    @classmethod
    def tearDownClass(cls):
        cls.eng.close()
        if cls.results:
            print("\n  game                                   brilliants                   W acc  B acc  scan  verify  total")
            for name, r in cls.results.items():
                t = r["timing_s"]
                labels = ", ".join(b["label"] for b in r["brilliants"])
                print(f"  {name:<38} {labels:<28} {r['accuracy']['white']:>5}  {r['accuracy']['black']:>5}  "
                      f"{t['scan']:>4}s  {t['verify']:>5}s  {t['total']:>5}s")

    def _run(self, name):
        from modules.analysis.analyze import analyze_pgn
        r = analyze_pgn((DATA / f"{name}.pgn").read_text(encoding="utf-8"), self.cfg, self.eng)
        self.results[name] = r
        self.assertTrue(r["engine"].startswith("Stockfish 17.1"))
        got = {b["label"] for b in r["brilliants"]}
        self.assertEqual(got, EXPECTED[name], f"{name}: got {sorted(got)}")
        self.assertFalse(got & NEVER.get(name, set()))
        return r

    def test_immortal(self):
        self._run("anderssen_kieseritzky_immortal_1851")

    def test_evergreen(self):
        self._run("anderssen_dufresne_evergreen_1852")

    def test_lasker_bauer(self):
        r = self._run("lasker_bauer_amsterdam_1889")
        by = {f"{m['move_number']}{m['san']}": m for m in r["moves"]}
        self.assertEqual(by["38.Qxd3"]["classification"] != "brilliant", True)

    def test_reti(self):
        r = self._run("reti_tartakower_vienna_1910")
        # the old mate-scoring bug gave Black ~0.2%; Black lost to a mating attack after one blunder
        self.assertGreater(r["accuracy"]["black"], 60)
        self.assertLess(r["accuracy"]["black"], 97)
        by = {f"{m['move_number']}{m['san']}": m for m in r["moves"]}
        self.assertIn(by["8...Nxe4"]["classification"], {"mistake", "blunder"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
