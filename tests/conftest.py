import csv
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).parent
GID = "rUaAugU8"
PGN = '''[Event "Opera Game"]
[White "Paul Morphy"]
[Black "Duke of Brunswick and Count Isouard"]
[Result "1-0"]
[WhiteElo "1400"]
[BlackElo "1350"]

1. e4 e5 2. Nf3 d6 3. d4 Bg4 4. dxe5 Bxf3 5. Qxf3 dxe5 6. Bc4 Nf6 7. Qb3 Qe7 8. Nc3 c6 9. Bg5 b5 10. Nxb5 cxb5 11. Bxb5+ Nbd7 12. O-O-O Rd8 13. Rxd7 Rxd7 14. Rd1 Qe6 15. Bxd7+ Nxd7 16. Qb8+ Nxb8 17. Rd8# 1-0
'''


def read_rows():
    with open(HERE / "sample_opera.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture
def rows():
    return read_rows()


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Every path the app writes to is redirected into tmp_path; a fully 'fetched' sample game is in place."""
    from modules.approval import decisions, select_top_games as sel, stats_store as store
    from modules.ui import video_routes
    from modules.video import registry
    sel_dir = tmp_path / "selected"
    sel_dir.mkdir()
    monkeypatch.setattr(store, "STATS_PATH", tmp_path / "stats.csv")
    monkeypatch.setattr(store, "LOCK_PATH", tmp_path / "stats.csv.lock")
    monkeypatch.setattr(decisions, "SELECTED_DIR", sel_dir)
    monkeypatch.setattr(decisions, "DECISIONS_PATH", sel_dir / "decisions.csv")
    monkeypatch.setattr(sel, "SELECTED_DIR", sel_dir)
    monkeypatch.setattr(sel, "INDEX_PATH", sel_dir / "selected_games.csv")
    monkeypatch.setattr(registry, "REGISTRY_PATH", tmp_path / "registry.json")
    monkeypatch.setattr(video_routes, "VIDEO_DIR", tmp_path / "videos")
    shutil.copy(HERE / "sample_opera.csv", sel_dir / f"{GID}.csv")
    (sel_dir / f"{GID}.pgn").write_text(PGN, encoding="utf-8")
    return SimpleNamespace(tmp=tmp_path, sel_dir=sel_dir, store=store, decisions=decisions, sel=sel, registry=registry, gid=GID)


def write_stats(store, games):
    """games: list of (id, game_id, brilliants, score, accuracy, status)"""
    rows = [{"id": i, "game_id": g, "analysis_status": st, "total_brilliants": b, "highest_brilliant_score": sc,
             "overall_accuracy": acc, "total_moves": 40} for i, g, b, sc, acc, st in games]
    store.save(rows)
