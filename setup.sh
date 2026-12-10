#!/usr/bin/env bash
# Native setup: creates or updates ./.venv, installs requirements, installs Stockfish 17.1 into ./bin
# (skipped when bin/stockfish already reports 17.1) and installs Playwright's Chromium only if it is missing.
# Works with Python 3.13 and 3.14.  Run: ./setup.sh   (or: make setup)
set -e
cd "$(dirname "$0")"

command -v python3 >/dev/null || { echo "python3 not found. Install Python 3.10+ (Ubuntu: sudo apt install python3 python3-venv)."; exit 1; }
python3 - <<'PY' || { echo "Python 3.10 or newer is needed."; exit 1; }
import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)
PY
command -v ffmpeg >/dev/null || echo "NOTE: ffmpeg is needed for videos: sudo apt install ffmpeg"
python3 -c "import ctypes.util,sys; sys.exit(0 if ctypes.util.find_library('cairo') else 1)" \
    || echo "NOTE: piece sets you add as SVG files need libcairo: sudo apt install libcairo2"

if [ ! -x .venv/bin/python ]; then
    echo "Creating .venv ..."
    python3 -m venv .venv || { echo "Could not create the virtual environment. Ubuntu: sudo apt install python3-venv"; exit 1; }
fi
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -q -r requirements.txt

.venv/bin/python scripts/get_stockfish.py     # official 17.1, SHA-256 checked; does nothing if bin/stockfish is already 17.1

# Chromium for the "Render MP4" button on the game-video page: download only when it is missing.
if .venv/bin/python - <<'PY'
import os, sys
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        sys.exit(0 if os.path.exists(p.chromium.executable_path) else 1)
except Exception:
    sys.exit(1)
PY
then
    echo "Chromium for Playwright is already installed."
else
    echo "Installing Chromium for Playwright (only once) ..."
    .venv/bin/python -m playwright install chromium \
        || echo "NOTE: Chromium could not be downloaded; only the game-video page's Render MP4 needs it."
    echo "If Chromium fails to start later, install its system libraries once: .venv/bin/python -m playwright install-deps chromium"
fi

echo
echo "Ready.  Web app: make ui   (http://127.0.0.1:8000 and http://127.0.0.1:8000/studio)"
