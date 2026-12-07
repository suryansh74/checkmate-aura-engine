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
make help                   # list everything
make wintrchess             # once: download the WintrChess source the analyzer needs
make analyzer-up            # start the analyzer API (needs Docker)
make collect N=500          # PART 1: analyse the next 500 dataset games into the stats CSV
make select BATCH=100 K=10  # PART 2: best 10 of the next 100 games, analysed move by move
make status                 # what is done, where the counters are
make push m="message"       # commit, pull --rebase, push
```
Windows: install GNU make (`winget install ezwinports.make` or `choco install make`), create and activate `.venv`,
then use the same commands. Details: `modules/approval/README.md`.
