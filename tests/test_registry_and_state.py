import pytest

from conftest import write_stats


def test_add_track_validation(env):
    add = env.registry.add_track
    for bad in ({"bpm": 140}, {"name": "x", "bpm": "abc"}, {"name": "x", "bpm": 10}, {"name": "x", "bpm": 140, "drop": -1},
                {"name": "x", "bpm": 140, "source": "radio"}, {"name": "Test metronome", "id": "metronome-144", "bpm": 140}):
        with pytest.raises(ValueError):
            add(bad)
    t = add({"name": "My Phonk #1", "bpm": "140", "first_beat": "0.3", "drop": "", "source": "shorts-library"})
    assert t["id"] == "my-phonk-1" and t["bpm"] == 140 and t["drop"] is None and t["status"] == "approved"
    assert any(x["id"] == "my-phonk-1" for x in env.registry.load()["music"])


def test_registry_unknown_id_falls_back_to_first_item(env):
    reg = env.registry.load()
    assert env.registry.get(reg, "packs", "does-not-exist")["id"] == reg["packs"][0]["id"]


def test_decisions_exclude_and_reopen(env):
    d = env.decisions
    d.mark_accepted("aaaaaaaa")
    d.mark_rejected("bbbbbbbb", "boring")
    assert d.decided_ids() == {"aaaaaaaa", "bbbbbbbb"}
    d.mark("bbbbbbbb", d.PENDING)                                   # re-open: last row wins
    assert d.decided_ids() == {"aaaaaaaa"}
    with pytest.raises(ValueError):
        d.mark("x", "maybe")


def test_ranking_and_exclusions(env):
    write_stats(env.store, [(1, "g1", 1, 10, 90, "ok"), (2, "g2", 3, 5, 80, "ok"), (3, "g3", 3, 9, 70, "ok"),
                            (4, "g4", 9, 99, 99, "failed"), (5, "g5", 3, 9, 95, "ok")])
    ranked, total, excluded = env.sel.ranked_candidates()
    assert [r["game_id"] for r in ranked] == ["g5", "g3", "g2", "g1"]   # brilliants, then score, then accuracy; failed ignored
    assert (total, excluded) == (4, 0)
    env.decisions.mark_accepted("g5")
    ranked, total, excluded = env.sel.ranked_candidates()
    assert ranked[0]["game_id"] == "g3" and excluded == 1


def test_migrate_drops_old_columns_and_is_idempotent(env):
    store = env.store
    old = ["id", "game_id", "analysis_status", "total_brilliants", "white_brilliants", "black_brilliants", "highest_brilliant_score",
           "avg_brilliant_score", "total_moves", "white_accuracy", "black_accuracy", "overall_accuracy", "story_status", "story_rank", "story_attempts"]
    store.STATS_PATH.write_text(",".join(old) + "\n,aaa,,2,1,1,0,0,50,90,90,90,pending,,0\n", encoding="utf-8")
    look = {"aaa": {"id": 7, "highest": 40.5, "avg": 30.0}}
    s1 = store.migrate(look)
    assert s1["ids_filled"] == 1 and s1["scores_filled"] == 1 and s1["changed"]
    text = store.STATS_PATH.read_text(encoding="utf-8")
    assert "story_status" not in text and "7" in text and store.STATS_PATH.with_name("stats.csv.bak").exists()
    assert store.migrate(look)["changed"] is False


def test_append_and_resume_helpers(env):
    store = env.store
    store.append_row({"id": 1, "game_id": "aaa", "analysis_status": "ok"})
    store.append_row({"id": 2, "game_id": "bbb", "analysis_status": "failed"})
    assert store.done_game_ids() == {"aaa", "bbb"} and store.next_id() == 3
    assert store.delete_failed() == 1 and store.done_game_ids() == {"aaa"}
