# Checkmate Aura Engine

Private modular engine for generating high-quality chess shorts.

## Modules
1. Game Selector + PNG Checker
2. Analyzer (next)
3. Renderer
...

## Setup (low-resource, uses virtualenv)
```bash
git clone https://github.com/suryansh74/checkmate-aura-engine.git
cd checkmate-aura-engine
chmod +x setup.sh
./setup.sh
source .venv/bin/activate
```

Download the Kaggle dataset once and place the CSV in `data/`.

Then run:
```bash
python -m modules.game_selector.selector
```

## Commands (Makefile)
```bash
make collect N=500          # PART 1: analyse the next 500 dataset games into outputs/approval/full_game_stats.csv
make select K=10            # PART 2: best 10 unused games, fetched + analysed move by move -> outputs/selected/
make ui                     # game browser: pick a style, Go, review the best game on a board (http://localhost:8000)
make test-top K=10          # test: which games would be selected (ids only)
make test-fetch GAME=id     # test: fetch one game
make test-analyze GAME=id   # test: fetch + analyse one game, prints the per-move CSV
make analyzer-up            # start the analyzer API (Docker); make wintrchess once before the first time
make push m=message         # commit, pull --rebase, push
```
Windows: install GNU make (`winget install ezwinports.make`), create and activate `.venv`, same commands.
Details: `modules/approval/README.md`.
