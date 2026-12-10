"""python -m modules.studio [--port 8765] [--open]      (or: make studio)

Serves the studio on 127.0.0.1 only - nothing is reachable from other machines.
"""

import argparse
import threading
import webbrowser

from modules.shorts.common import load_env


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m modules.studio")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--open", action="store_true", help="open the page in your browser")
    args = ap.parse_args(argv)
    load_env()
    import uvicorn
    from modules.studio.server import app
    url = f"http://127.0.0.1:{args.port}"
    print(f"Checkmate Aura Studio: {url}   (Ctrl+C to stop; reachable from this computer only)")
    if args.open:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
