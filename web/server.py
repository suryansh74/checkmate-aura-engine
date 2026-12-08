"""
Tiny local server for the Style 2/3 review page.
- GET /top          -> next pending game (claims it)
- POST /decide      -> {"game_id": "...", "status": "approved"|"rejected"}
- Serves index.html
"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules.approval import stats_store as store

class Handler(BaseHTTPRequestHandler):
    def _json(self, data, code=200):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/top":
            game = store.claim_next_pending()
            if not game:
                return self._json({"error": "No pending games"}, 404)
            self._json(game)
        elif self.path in ("/", "/index.html"):
            html = Path(__file__).parent.joinpath("index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path == "/decide":
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length) or b"{}")
            game_id = body.get("game_id")
            status = body.get("status")
            if game_id and status in ("approved", "rejected"):
                store.update_story(game_id, status)
                return self._json({"ok": True})
            return self._json({"error": "bad request"}, 400)
        self.send_error(404)

    def log_message(self, *args):
        pass

if __name__ == "__main__":
    print("Review server → http://localhost:8081")
    ThreadingHTTPServer(("127.0.0.1", 8081), Handler).serve_forever()
