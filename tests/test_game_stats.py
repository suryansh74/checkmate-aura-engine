"""Game-level stats, short_score, the stats CSV header upgrade and the ranking. No engine needed (runs in a second).

    python -m unittest tests.test_game_stats -v
The four-famous-games checks of the same fields are in tests/test_regression.py (they need Stockfish).
"""

import csv
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modules.analysis import game_stats, short_score
from modules.approval import rescore, select_top_games as sel, stats_store as store

OLD_FIELDS = ["id", "game_id", "analysis_status", "total_brilliants", "white_brilliants", "black_brilliants",
              "highest_brilliant_score", "avg_brilliant_score", "total_moves", "white_accuracy", "black_accuracy",
              "overall_accuracy"]


def mv(ply, side, san, cls="best", ev="0.20", **kw):
    return {"ply": ply, "side": side, "san": san, "classification": cls, "eval": ev, "fen": "8/8/8/8/8/8/8/K6k w - - 0 1",
            "sac_kind": "", "sac_drop": "", "aura_brilliant": False, "only_move": False, "verify_depth": "", **kw}


class Summarize(unittest.TestCase):
    def game(self):
        return [mv(1, "white", "e4"), mv(2, "black", "e5", ev="-0.10"),
                mv(3, "white", "Qxf7+", "brilliant", "3.00", sac_kind="queen", sac_drop=8, aura_brilliant=True,
                   only_move=True, verify_depth=22),
                mv(4, "black", "Kxf7", "blunder", "9.00"), mv(5, "white", "Nxe5#", "great", "#0")]

    def test_basic_fields(self):
        h = {"Result": "1-0", "White": "A", "Black": "B", "WhiteElo": "1500", "BlackElo": "1800", "Termination": "Normal",
             "Event": "Rated Blitz", "TimeControl": "180+0", "Opening": "Open Game", "ECO": "C20", "UTCDate": "2026.12.01"}
        s = game_stats.summarize(self.game(), h, engine_version="Stockfish 17.1", scan_depth=13, verify_depth=22)
        self.assertEqual((s["winner_brilliants"], s["loser_brilliants"]), (1, 0))
        self.assertEqual((s["best_sac_piece"], s["sac_material"], s["sac_count"]), ("Q", 8.0, 1))
        self.assertEqual(s["only_move_count"], 2)          # the only-move brilliant + the "great" mating move
        self.assertIs(s["ends_in_mate"], True)
        self.assertEqual(s["termination"], "mate")
        self.assertEqual((s["first_brilliant_ply"], s["last_brilliant_ply"], s["plies_brilliant_to_end"]), (3, 3, 2))
        self.assertEqual(s["rating_diff"], -300)           # winner 1500 minus loser 1800
        self.assertEqual((s["loser_blunders"], s["loser_mistakes"]), (1, 0))
        self.assertEqual((s["date"], s["time_control"], s["eco"], s["opening"]), ("2026.12.01", "180+0", "C20", "Open Game"))
        self.assertEqual(s["brilliant_phase"], "opening")  # ply 3 <= 20
        self.assertGreater(s["short_score"], 50)

    def test_comeback_and_draw(self):
        rows = [mv(1, "white", "e4", ev="-3.00"), mv(2, "black", "e5", ev="-3.50"), mv(3, "white", "Qh5", ev="0.00")]
        s = game_stats.summarize(rows, {"Result": "1-0"})
        self.assertIs(s["comeback"], True)
        self.assertLess(s["winner_min_winpct"], 35)
        d = game_stats.summarize(rows, {"Result": "1/2-1/2"})
        self.assertEqual(d["termination"], "draw")
        for k in ("winner_brilliants", "loser_brilliants", "comeback", "rating_diff", "loser_blunders", "decided_by_blunder"):
            self.assertEqual(d[k], "", k)

    def test_time_termination_and_decided_by_blunder(self):
        rows = [mv(1, "white", "e4"), mv(2, "black", "Qh4??", "blunder", "5.00"), mv(3, "white", "Nf3")]
        s = game_stats.summarize(rows, {"Result": "1-0", "Termination": "Time forfeit"})
        self.assertEqual(s["termination"], "time")
        self.assertIs(s["decided_by_blunder"], True)
        self.assertEqual(game_stats.summarize(rows, {"Result": "1-0"})["termination"], "resign")

    def test_phase(self):
        filler = [mv(i, "white" if i % 2 else "black", "a3") for i in range(1, 25)]
        start = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
        kings = "8/8/8/8/8/8/8/K6k w - - 0 1"
        rook_end = "8/8/4k3/8/8/4K3/8/R6R w - - 0 1"
        for fen, want in ((start, "middlegame"), (kings, "endgame"), (rook_end, "endgame")):
            rows = filler + [mv(25, "white", "Rxh7", "brilliant", "3.0", fen=fen), mv(26, "black", "Kd6")]
            self.assertEqual(game_stats.summarize(rows, {"Result": "1-0"})["brilliant_phase"], want)
        self.assertEqual(game_stats.summarize(filler, {"Result": "1-0"})["brilliant_phase"], "")

    def test_eval_to_cp(self):
        self.assertEqual(game_stats.eval_to_cp("1.25"), 125)
        self.assertEqual(game_stats.eval_to_cp("#3"), 9997)
        self.assertEqual(game_stats.eval_to_cp("#-2"), -9998)
        self.assertIsNone(game_stats.eval_to_cp(""))

    def test_api_mode_rows_without_aura_columns(self):
        rows = [{"ply": "1", "side": "white", "san": "e4", "classification": "best", "eval": "0.3", "fen": ""},
                {"ply": "2", "side": "black", "san": "e5", "classification": "brilliant", "eval": "0.3", "fen": ""}]
        s = game_stats.summarize(rows, {"Result": "0-1"})   # must not raise
        self.assertEqual(s["winner_brilliants"], 1)


class ShortScore(unittest.TestCase):
    BASE = dict(winner_brilliants=1, best_sac_piece="Q", only_move_count=2, ends_in_mate=True, plies_brilliant_to_end=4,
                comeback=False, rating_diff="", decided_by_blunder=False, loser_blunders=0, total_moves=60)

    def test_range_and_monotonic(self):
        s0, parts = short_score.compute(self.BASE)
        self.assertTrue(0 <= s0 <= 100)
        self.assertAlmostEqual(sum(parts.values()), s0, places=1)
        more = short_score.compute({**self.BASE, "winner_brilliants": 2, "comeback": True, "rating_diff": -400})[0]
        self.assertGreater(more, s0)
        self.assertLess(short_score.compute({**self.BASE, "decided_by_blunder": True})[0], s0)
        self.assertLess(short_score.compute({**self.BASE, "total_moves": 220})[0], s0)
        self.assertLess(short_score.compute({**self.BASE, "plies_brilliant_to_end": 50})[0], s0)
        self.assertLess(short_score.compute({**self.BASE, "ends_in_mate": False})[0], s0)
        self.assertGreater(short_score.compute({**self.BASE, "best_sac_piece": "Q"})[0],
                           short_score.compute({**self.BASE, "best_sac_piece": "N"})[0])
        self.assertEqual(short_score.compute({})[0], 0)

    def test_clamped(self):
        big = short_score.compute({**self.BASE, "winner_brilliants": 9}, {"winner_brilliant": 500})[0]
        self.assertEqual(big, 100)

    def test_overrides(self):
        a = short_score.compute(self.BASE)[0]
        self.assertEqual(short_score.compute(self.BASE, {"mate_finish": 0})[0], a - 12)
        with mock.patch.dict(os.environ, {"AURA_SHORT_WEIGHTS": '{"mate_finish": 0}'}):
            self.assertEqual(short_score.compute(self.BASE)[0], a - 12)
        with self.assertRaises(ValueError):
            short_score.compute(self.BASE, {"nope": 1})


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        p = Path(self.tmp.name) / "full_game_stats.csv"
        self.patches = [mock.patch.object(store, "STATS_PATH", p),
                        mock.patch.object(store, "LOCK_PATH", p.with_name(p.name + ".lock"))]
        for x in self.patches:
            x.start()
        self.path = p

    def tearDown(self):
        for x in self.patches:
            x.stop()
        self.tmp.cleanup()

    def write_old(self):
        with open(self.path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(OLD_FIELDS)
            w.writerow([1, "aaaa1111", "ok", 2, 1, 1, 90.5, 80.0, 70, 88.1, 77.7, 83.0])
            w.writerow([2, "bbbb2222", "failed", "", "", "", 0, 0, "", "", "", ""])

    def test_old_csv_loads_and_header_is_upgraded(self):
        self.write_old()
        rows = store.load()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].get("short_score", ""), "")           # missing column reads as empty, no crash
        self.assertTrue(store.ensure_header())
        self.assertFalse(store.ensure_header())                         # idempotent
        self.assertTrue(self.path.with_name(self.path.name + ".bak").exists())
        with open(self.path, newline="", encoding="utf-8") as f:
            self.assertEqual(next(csv.reader(f)), store.FIELDS)
        rows = store.load()
        self.assertEqual((rows[0]["game_id"], rows[0]["total_brilliants"], rows[0]["overall_accuracy"]), ("aaaa1111", "2", "83.0"))
        for k in game_stats.NEW_FIELDS:
            self.assertEqual(rows[0][k], "")

    def test_append_to_old_file_does_not_misalign(self):
        self.write_old()
        store.append_row({"id": 3, "game_id": "cccc3333", "analysis_status": "ok", "total_brilliants": 1,
                          "short_score": 77.5, "ends_in_mate": True, "best_sac_piece": "Q"})
        rows = store.load()
        self.assertEqual([r["game_id"] for r in rows], ["aaaa1111", "bbbb2222", "cccc3333"])
        self.assertEqual((rows[2]["short_score"], rows[2]["ends_in_mate"], rows[2]["best_sac_piece"]), ("77.5", "True", "Q"))
        self.assertEqual(rows[0]["total_brilliants"], "2")

    def test_migrate_adds_columns(self):
        self.write_old()
        store.migrate({"aaaa1111": {"id": 1, "highest": 90.5, "avg": 80.0}})
        with open(self.path, newline="", encoding="utf-8") as f:
            self.assertEqual(next(csv.reader(f)), store.FIELDS)

    def test_update_row_and_rescore(self):
        self.write_old()
        stats = game_stats.summarize(Summarize().game(), {"Result": "1-0"})
        stats["short_score"] = 1.0
        self.assertTrue(store.update_row("aaaa1111", stats))
        self.assertFalse(store.update_row("zzzz", stats))
        self.assertEqual(rescore.run(), 0)
        rows = {r["game_id"]: r for r in store.load()}
        self.assertEqual(float(rows["aaaa1111"]["short_score"]), game_stats.summarize(Summarize().game(), {"Result": "1-0"})["short_score"])
        self.assertEqual(rows["bbbb2222"]["short_score"], "")           # failed / old row untouched
        self.assertEqual(rows["aaaa1111"]["total_moves"], "70")


class Ranking(unittest.TestCase):
    def rows(self):
        return [
            {"id": "1", "game_id": "old_many", "total_brilliants": "5", "highest_brilliant_score": "99", "overall_accuracy": "90"},
            {"id": "2", "game_id": "lowscore", "short_score": "30", "total_brilliants": "9", "highest_brilliant_score": "99"},
            {"id": "3", "game_id": "top", "short_score": "80", "total_brilliants": "1", "highest_brilliant_score": "10"},
            {"id": "4", "game_id": "tie_b", "short_score": "50", "total_brilliants": "1", "highest_brilliant_score": "10"},
            {"id": "5", "game_id": "tie_a", "short_score": "50", "total_brilliants": "3", "highest_brilliant_score": "10"},
        ]

    def test_score_ranking_with_legacy_tiebreak(self):
        order = [r["game_id"] for r in sorted(self.rows(), key=lambda r: sel.priority(r, "score"))]
        self.assertEqual(order, ["top", "tie_a", "tie_b", "lowscore", "old_many"])   # unscored rows last

    def test_legacy_ranking(self):
        order = [r["game_id"] for r in sorted(self.rows(), key=lambda r: sel.priority(r, "legacy"))]
        self.assertEqual(order[0], "lowscore")                                       # most brilliants (9), then highest score 99
        self.assertEqual(order[1], "old_many")

    def test_env_switch(self):
        with mock.patch.object(sel, "RANKING", "legacy"):
            order = [r["game_id"] for r in sorted(self.rows(), key=sel.priority)]
        self.assertEqual(order[0], "lowscore")


if __name__ == "__main__":
    unittest.main(verbosity=2)
