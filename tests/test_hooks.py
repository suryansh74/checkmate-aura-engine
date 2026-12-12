import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from modules.video import hooks


def facts(rows, ply, elo="1400"):
    return hooks.climax_facts(rows, {"WhiteElo": elo, "BlackElo": "1350"}, ply)


def test_knight_sacrifice_ply19(rows):
    f = facts(rows, 19)                                    # 10.Nxb5 cxb5: wins a pawn, loses a knight
    assert f["sacrifice"]["piece"] == "KNIGHT" and f["sacrifice"]["kind"] == "sacrifice"


def test_exchange_sacrifice_not_called_a_rook_sacrifice(rows):
    f = facts(rows, 25)                                    # 13.Rxd7 Rxd7: rook for knight
    assert f["sacrifice"]["kind"] == "exchange" and f["sacrifice"]["label"] == "EXCHANGE"
    assert any(o["text"] == "EXCHANGE SACRIFICE!!" for o in hooks.options(f))


def test_queen_sacrifice_with_mate_counts_the_move_itself(rows):
    f = facts(rows, 31)                                    # 16.Qb8+ Nxb8 17.Rd8#
    assert f["sacrifice"]["piece"] == "QUEEN" and f["mate_in"] == 2
    texts = [o["text"] for o in hooks.options(f)]
    assert "QUEEN SACRIFICE. MATE IN 2!" in texts and "1400 ELO FINDS A BRILLIANT QUEEN SAC" in texts


def test_an_even_trade_is_not_a_sacrifice(rows):
    f = hooks.climax_facts(rows, {}, 8)                    # 4...Bxf3 5.Qxf3: bishop takes a knight and is taken back
    assert f["san"] == "Bxf3" and f["sacrifice"] is None


def test_no_false_claims_on_a_quiet_move(rows):
    f = facts(rows, 1)
    assert f["sacrifice"] is None and f["mate_in"] is None
    assert not any("SACRIF" in o["text"] or "MATE" in o["text"] for o in hooks.options(f))


def test_validate_idea_rejects_unverified_claims(rows):
    f = facts(rows, 31)
    assert hooks.validate_idea("brilliant queen sac!!", f) == "BRILLIANT QUEEN SAC!!"
    assert hooks.validate_idea("MATE IN 9 FOR 1400 ELO", f) is None        # wrong number
    assert hooks.validate_idea("FIND THE ROOK SAC", f) is None             # wrong piece
    assert hooks.validate_idea("BLACK SACRIFICES THE QUEEN", f) is None    # wrong side
    assert hooks.validate_idea("short", f) is None
    assert hooks.validate_idea("QUEEN SAC INCOMING", facts(rows, 1)) is None   # no sacrifice happened


class _FakeGroq(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        assert self.headers["Authorization"] == "Bearer test-key"
        self.rfile.read(int(self.headers["Content-Length"]))
        ideas = ["QUEEN SACRIFICE. MATE IN 2!", "MATE IN 9 FOR 1400 ELO", "BRILLIANT QUEEN SAC!!", "x"]
        body = json.dumps({"choices": [{"message": {"content": "Sure: " + json.dumps(ideas)}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_llm_ideas_are_fact_checked(rows, monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), _FakeGroq)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_BASE_URL", f"http://127.0.0.1:{srv.server_address[1]}")
    try:
        assert hooks.llm_ideas(facts(rows, 31)) == ["QUEEN SACRIFICE. MATE IN 2!", "BRILLIANT QUEEN SAC!!"]
    finally:
        srv.shutdown()


def test_llm_needs_a_key(rows, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(hooks.HookError):
        hooks.llm_ideas(facts(rows, 31))
