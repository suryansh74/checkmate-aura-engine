import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from modules.approval import full_dataset_stats as c


class H(BaseHTTPRequestHandler):
    calls = {}

    def log_message(self, *a):
        pass

    def do_GET(self):
        n = H.calls[self.path] = H.calls.get(self.path, 0) + 1
        code, headers = {"/ok": (200, {}), "/404": (404, {}), "/500": (500, {}), "/503": (503, {"Retry-After": "0"}),
                         "/429-then-ok": (429 if n == 1 else 200, {"Retry-After": "0"})}[self.path]
        self.send_response(code)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"hi")


@pytest.fixture
def base(monkeypatch):
    H.calls.clear()
    monkeypatch.setattr(c.time, "sleep", lambda s: None)
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_404_is_a_permanent_game_failure(base):
    with pytest.raises(c.GameFailed):
        c._request("GET", base + "/404")


def test_rate_limit_is_waited_out(base):
    assert c._request("GET", base + "/429-then-ok").text == "hi" and H.calls["/429-then-ok"] == 2


def test_server_errors_are_transient_by_default(base):
    with pytest.raises(c.TransientError):
        c._request("GET", base + "/503", retries=3)
    assert H.calls["/503"] == 3


def test_analyzer_500_becomes_a_game_failure_after_one_retry(base):
    with pytest.raises(c.GameFailed):
        c._request("GET", base + "/500", fail_on_500=True)
    assert H.calls["/500"] == 2                                      # a poison game must not block the run forever


def test_unreachable_service_is_transient():
    with pytest.raises(c.TransientError):
        c._request("GET", "http://127.0.0.1:9/x", timeout=1)
