"""Edit scoring, length, labels, and metadata. No network, browser, or Stockfish."""

import csv
from pathlib import Path

import chess

from modules.analysis.classify import label_from_features, sacrifice_points
from modules.edit.copywriting import package
from modules.edit.decide import decide
from modules.edit.score import score_game
from modules.edit.window import choose_window
from modules.publish.youtube import YouTubeUploader
from modules.video import registry
from modules.video import scene as scene_mod
from modules.video.scene import timeline


def test_timeline_default_still_matches_the_original_short():
    tl = timeline(3, 2, 1, 144, 3)
    assert abs(tl["duration"] - 5.0) < 1e-9
    assert tl["climax_beat"] == 5


def test_opera_climax_is_the_queen_sacrifice(rows):
    scored = score_game(rows, {"White": "Paul Morphy", "Black": "Duke of Brunswick and Count Isouard",
                               "WhiteElo": "1400", "BlackElo": "1350"})
    assert scored["climax_ply"] == 31
    assert scored["edit_score"] > 70
    assert "queen sacrifice" in scored["reasons"]
    assert "known player" in scored["reasons"]


def test_quiet_game_scores_below_the_opera(rows):
    board = chess.Board()
    quiet_rows = []
    for san in ("e4", "e5"):
        mv = board.parse_san(san)
        board.push(mv)
        quiet_rows.append({"ply": str(len(quiet_rows) + 1), "san": san, "uci": mv.uci(), "classification": "good",
                           "side": "white" if len(quiet_rows) % 2 == 0 else "black", "fen": board.fen(),
                           "eval": "0.20", "move_number": "1."})
    loud = score_game(rows, {"White": "Paul Morphy", "WhiteElo": "1400"})
    quiet = score_game(quiet_rows, {"White": "Anon", "Black": "Anon", "WhiteElo": "1200", "BlackElo": "1200"})
    assert loud["edit_score"] > quiet["edit_score"]


def test_window_hits_shorts_length_and_respects_the_drop():
    # 33 plies, impact on ply 31, 140 bpm, drop at 12s. Same shape as the Opera Game.
    window = choose_window(33, 31, 140, 12.0, target=18, min_s=15, max_s=42)
    assert window["in_range"]
    assert 15 <= window["duration"] <= 42
    assert window["climax_t"] <= 12.0
    assert window["relaxed_drop"] is False


def test_queen_sac_position_is_detected_and_a_safe_capture_is_not():
    board = chess.Board("4kb1r/p2n1ppp/4q3/4p1B1/4P3/1Q6/PPP2PPP/2KR4 w k - 0 16")
    assert sacrifice_points(board, chess.Move.from_uci("b3b8")) >= 5
    safe = chess.Board("4k3/8/8/8/7p/8/8/4K2Q w - - 0 1")
    assert sacrifice_points(safe, chess.Move.from_uci("h1h4")) == 0


def test_labels_follow_the_documented_rules():
    assert label_from_features(ply=20, legal_count=30, cp_loss=5, second_gap=40, sacrifice=5,
                               is_mate_move=False, gives_check=True, has_opening=False) == "brilliant"
    assert label_from_features(ply=20, legal_count=1, cp_loss=0, second_gap=0, sacrifice=0,
                               is_mate_move=False, gives_check=False, has_opening=False) == "forced"
    assert label_from_features(ply=20, legal_count=20, cp_loss=400, second_gap=10, sacrifice=0,
                               is_mate_move=False, gives_check=False, has_opening=False) == "blunder"
    assert label_from_features(ply=8, legal_count=20, cp_loss=0, second_gap=10, sacrifice=0,
                               is_mate_move=False, gives_check=False, has_opening=True) == "book"


def test_metadata_carries_credits_pgn_and_no_invented_mate(rows):
    from modules.video import hooks
    facts = hooks.climax_facts(rows, {"WhiteElo": "1400"}, 31)
    pgn = Path("examples/opera.pgn").read_text(encoding="utf-8")
    music = {"id": "aura-phonk-140", "name": "Aura phonk 140", "artist": "Checkmate Aura Engine",
             "credit": "Original synthetic bed.", "bpm": 140, "source": "own"}
    meta = package(headers={"White": "Paul Morphy", "Black": "Duke", "Result": "1-0", "WhiteElo": "1400",
                            "BlackElo": "1350", "Site": "https://lichess.org/rUaAugU8"},
                   facts=facts, game_id="rUaAugU8", hook="QUEEN SACRIFICE. MATE IN 2!", pgn=pgn,
                   music=music, piece_credit="Colin M.L. Burnett pieces via python-chess (GPL-3.0+)",
                   score={"edit_score": 90, "reasons": ["queen sacrifice"]})
    assert "https://lichess.org/rUaAugU8" in meta["description"]
    assert "Qb8+" in meta["description"] or "1. e4" in meta["description"]
    assert "Original synthetic bed." in meta["description"]
    assert "Colin M.L. Burnett" in meta["description"]
    assert meta["title"].startswith("Paul Morphy")
    assert "2" in meta["title"]
    assert "chess" in meta["tags"]
    blocked = package(headers={"White": "Paul Morphy"}, facts=facts, game_id="rUaAugU8",
                      hook="MATE IN 99 BY A 3000", pgn=pgn, music=music, piece_credit="pieces",
                      score={"edit_score": 1, "reasons": []})
    assert "99" not in blocked["hook"] and "3000" not in blocked["hook"]


def test_decide_builds_a_short_config(rows, env):
    reg = registry.load()
    decision = decide(rows, {"White": "Paul Morphy", "Black": "Duke", "WhiteElo": "1400", "Result": "1-0"},
                      "rUaAugU8", reg, "1. e4 e5", target=18, min_s=15, max_s=42)
    cfg = decision["cfg"]
    assert cfg["climax_ply"] == 31
    assert cfg["pack"] == "phonk-ember"
    assert decision["window"]["duration"] >= 15
    built = scene_mod.build(rows, {"White": "Paul Morphy"}, "rUaAugU8", cfg, reg)
    assert built["scene"]["players"]["white"] == "Paul Morphy"
    assert built["scene"]["effects"]["particles"] > 0
    assert abs((built["scene"]["moves"][cfg["before"]]["t"] + built["scene"]["moves"][cfg["before"]]["dur"]) - built["scene"]["climax_t"]) < 1e-3


def test_youtube_placeholder_does_not_upload(tmp_path):
    meta = {"title": "A short", "description": "credits", "tags": ["chess"]}
    info = YouTubeUploader().dry_run(str(tmp_path / "short.mp4"), meta)
    assert info["status"] == "not_uploaded"
    assert info["privacy_status"] == "private"
    try:
        YouTubeUploader().upload("x.mp4", meta)
    except NotImplementedError as e:
        assert "YOUTUBE_CLIENT_SECRET" in str(e)
    else:
        raise AssertionError("upload should not be implemented")


def test_sample_csv_is_the_opera_game():
    with Path("tests/sample_opera.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[30]["san"] == "Qb8+" and rows[30]["classification"] == "brilliant"
