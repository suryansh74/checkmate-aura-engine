import copy

import pytest

from modules.video import registry, scene as S


@pytest.fixture
def reg(env):
    return registry.load()


def build(rows, reg, **cfg):
    return S.build(rows, {"WhiteElo": "1400"}, "rUaAugU8", cfg, reg)


def test_every_move_arrives_on_a_beat(rows, reg):
    b = build(rows, reg)
    sc = b["scene"]
    for m in sc["moves"]:
        beats = (m["t"] + m["dur"]) / sc["beat"]
        assert abs(beats - round(beats)) < 1e-3, m


def test_default_window_and_climax_timing(rows, reg):
    b = build(rows, reg)
    sc = b["scene"]
    assert b["applied"] == {"climax_ply": 31, "before": 3, "after": 2, "pace": 1}
    assert sc["window"] == [28, 33] and abs(sc["duration"] - 5.0) < 1e-3
    assert abs(sc["climax_t"] - 5 * sc["beat"]) < 1e-3                       # arrives on beat 5 (the drop)
    assert b["hook_text"] == "QUEEN SACRIFICE. MATE IN 2!"
    assert [c["text"] for c in sc["captions"]] == ["QUEEN SACRIFICE. MATE IN 2!", "BRILLIANT!!", "CHECKMATE"]


def test_hook_resolution_order(rows, reg):
    assert build(rows, reg, hook_id="mate")["hook_text"] == "MATE IN 2!"
    assert build(rows, reg, hook_id="nope")["hook_id"] == "sac-mate"          # unknown id -> best option
    assert build(rows, reg, hook_id="mate", hook_text="my own")["hook_text"] == "my own"


def test_style_pack_and_independent_overrides(rows, reg):
    sc = build(rows, reg, pack="night-neon", overrides={"boards": "green"})["scene"]
    assert sc["theme"]["light"] == "#eeeed2"                                  # override wins
    assert sc["caption_style"]["glow"] and sc["effects"]["shake"] == 14       # rest comes from the pack
    assert build(rows, reg, overrides={"effects": "none"})["scene"]["flashes"] == []


def test_black_climax_flips_the_board(rows, reg):
    rows = copy.deepcopy(rows)
    for r in rows:
        r["classification"] = "brilliant" if r["ply"] == "30" else "best"
    assert build(rows, reg, climax_ply=30)["scene"]["flip"] is True


def test_castling_moves_the_rook_too(rows, reg):
    sc = build(rows, reg, climax_ply=24, before=2, after=1)["scene"]         # window contains 12.O-O-O
    rook_moves = [(s["from"], s["to"]) for p in sc["pieces"] for s in p["segs"]]
    assert ("e1", "c1") in rook_moves and ("a1", "d1") in rook_moves


def test_music_plan_places_the_drop_on_the_climax(rows, env, reg):
    env.registry.add_track({"name": "Grid", "bpm": 140, "first_beat": 0, "drop": 12.857142857})
    b = build(rows, registry.load(), music="grid")
    ct = b["scene"]["climax_t"]
    assert b["plan"]["start_at"] == pytest.approx(12.857142857 - ct, abs=0.01) and not b["plan"]["notes"]


def test_music_plan_warns_when_drop_is_too_early_or_off_grid(rows, env):
    env.registry.add_track({"name": "Early", "bpm": 140, "drop": 1.0})
    env.registry.add_track({"name": "Off", "bpm": 140, "drop": 12.5})
    early = build(rows, registry.load(), music="early")
    assert early["plan"]["start_at"] is None and "too early" in early["warnings"][0]
    assert any("off the beat grid" in n for n in build(rows, registry.load(), music="off")["plan"]["notes"])


def test_window_is_clamped_to_the_game(rows, reg):
    b = build(rows, reg, climax_ply=2, before=40, after=99)
    assert b["applied"]["before"] == 1 and b["applied"]["after"] == 20 and b["scene"]["window"][0] == 1
