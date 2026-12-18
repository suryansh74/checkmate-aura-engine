# Checkmate Aura Engine

Private engine that turns Lichess games with brilliant moves into beat-synced YouTube Shorts.

## How it fits together
1. **Collect** (`make collect`): dataset row -> fetch game -> analyzer -> one summary row in `outputs/approval/full_game_stats.csv`. The game itself is thrown away. Resumable.
2. **Select** (`make select K=10`): best K unused games of the whole CSV, fetched again and analysed move by move into `outputs/selected/`.
3. **Browse and make a Short** (`make ui`, http://localhost:8000): review a game on a board, then **Use for video** to pick the key move, a hook (verified facts only), a look and a music track, preview live and render MP4 versions into `outputs/videos/`.
4. **Analyzer API** (`services/analyzer/api`, Docker): WintrChess's own move classifier + local Stockfish, so labels match the web view.

Everything runs from the repo root, on Linux, macOS or Windows.

## Setup
```bash
git clone https://github.com/suryansh74/checkmate-aura-engine.git
cd checkmate-aura-engine
./setup.sh && source .venv/bin/activate      # Windows: python -m venv .venv, activate it, pip install -r requirements.txt
playwright install chromium                  # draws and renders the video; ffmpeg must also be installed
make wintrchess                              # once: downloads the WintrChess source the analyzer needs
cp .env.example .env                         # optional: GROQ_API_KEY for extra hook ideas (never commit it)
```
Download the Kaggle dataset once and put the CSV in `data/` (default name `data/brilliants_no_stalemates.csv`).

## Commands (Makefile)
```bash
make analyzer-up            # start the analyzer API (Docker, port 3001, local only)
make collect N=500          # PART 1: analyse the next 500 dataset games into the stats CSV
make select K=10            # PART 2: best 10 unused games, fetched + analysed move by move -> outputs/selected/
make ui                     # game browser + "Use for video" page (http://localhost:8000)
make test-top K=10          # print only: which games would be selected
make test-fetch GAME=id     # print only: fetch one game
make test-analyze GAME=id   # print only: fetch + analyse one game, prints the per-move CSV
make status                 # what is done
make test                   # automated tests (no network, Docker or browser needed)
make push m=message         # commit, pull --rebase, push
```
Windows: install GNU make (`winget install ezwinports.make`), activate `.venv`, same commands. More: `modules/approval/README.md`.

## Making a Short
`make ui`, press **Go**, review the game, press **Use for video →**. Pick the key move, a hook, a style pack (each part can be overridden on its
own) and a music track; watch the live preview, **Save**, **Render MP4**. Looks and music tracks live in `assets/registry.json`: add real tracks
(BPM, first beat, drop time) in the Music card, and the **music plan** tells you where to start the sound in the YouTube app so beats and drop line up.

## Layout
| Path | What |
|---|---|
| `modules/approval/` | collect, select, decisions (accepted/rejected), test commands |
| `modules/video/` | asset registry, fact-based hooks, scene builder, HTML scene + MP4 renderer |
| `modules/ui/` | local web app (FastAPI + plain HTML) |
| `services/analyzer/` | Docker: analyzer API (+ optional full WintrChess site) |
| `spikes/renderer/` | the Pillow-vs-Chromium renderer comparison (reference only) |
| `tests/` | pytest suite |

Legacy, superseded by the above and kept only for reference: `modules/game_selector/`, `modules/analyzer/`, `modules/approval/batch_stats.py`, `services/analyzer/web/`.
