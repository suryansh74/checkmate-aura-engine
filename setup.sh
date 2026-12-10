#!/usr/bin/env bash
set -e
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
python scripts/get_stockfish.py   # Stockfish 17.1 -> ./bin (official release, SHA-256 checked)
echo "Virtual environment ready. Activate with: source .venv/bin/activate"
