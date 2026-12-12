import pytest
from fastapi.testclient import TestClient

from conftest import GID, write_stats


@pytest.fixture
def client(env):
    from modules.ui import server
    write_stats(env.store, [(1, GID, 3, 46.4, 91.5, "ok")])
    return TestClient(server.app, base_url="http://localhost")


def test_only_localhost_hosts_are_served(client):
    assert client.get("/api/styles").status_code == 200
    assert client.get("/api/styles", headers={"Host": "evil.example"}).status_code == 403


def test_go_returns_best_game_then_respects_skip_and_reject(client):
    r = client.post("/api/go", json={"style": "style2"}).json()
    assert r["candidate"]["game_id"] == GID and r["state"] == "ready"
    assert client.post("/api/go", json={"style": "style2", "skip": [GID]}).status_code == 404
    assert client.post("/api/go", json={"style": "style1"}).status_code == 400        # style not available
    assert client.post("/api/decision", json={"game_id": GID, "status": "rejected", "reason": "test"}).status_code == 200
    assert client.post("/api/go", json={"style": "style2"}).status_code == 404
    assert [x["game_id"] for x in client.get("/api/rejected").json()] == [GID]


def test_game_payload_has_moves_with_best_move_arrows(client):
    g = client.get(f"/api/game/{GID}").json()
    assert g["state"] == "ready" and len(g["moves"]) == 33 and g["headers"]["White"] == "Paul Morphy"
    assert g["moves"][30]["classification"] == "brilliant" and len(g["moves"][30]["best_uci"]) == 4
    assert client.get("/api/game/ZZZZZZZZ").status_code == 404


def test_video_scene_endpoint_and_input_validation(client):
    r = client.post(f"/api/video/{GID}/scene", json={}).json()
    assert r["scene"]["window"] == [28, 33] and r["hook_options"][0]["id"] == "sac-mate" and r["game"]["white"] == "Paul Morphy"
    assert client.post("/api/video/not-an-id/scene", json={}).status_code == 400
    assert client.post("/api/video/AAAAAAAA/scene", json={}).status_code == 404
    assert client.get(f"/api/video/{GID}/file/..%2Fproject.json").status_code in (400, 404)
    assert client.get(f"/api/video/{GID}/file/v1.mp4").status_code == 404


def test_music_assets_and_project_roundtrip(client):
    assert client.post("/api/video/music", json={"name": "Bad", "bpm": 5}).status_code == 400
    assert client.post("/api/video/music", json={"name": "Good", "bpm": 150, "source": "own"}).status_code == 200
    assert any(t["id"] == "good" for t in client.get("/api/video/options").json()["registry"]["music"])
    cfg = {"climax_ply": 25, "before": 2, "pack": "night-neon", "music": "good"}
    assert client.post(f"/api/video/{GID}/project", json=cfg).status_code == 200
    saved = client.get(f"/api/video/{GID}/project").json()["project"]["config"]
    assert saved["pack"] == "night-neon" and saved["music"] == "good" and saved["climax_ply"] == 25
