# Checkmate Aura Engine

Private modular engine for generating high-quality chess shorts.

## Modules
1. Game Selector + PNG Checker
2. Analyzer: `modules/analysis` (local Stockfish 17.1, two-pass, brilliant + accuracy)
3. Approval / selection (`make collect`, `make select`)
4. UI + video renderer (`make ui`)

## Setup (low-resource, uses virtualenv)
```bash
git clone https://github.com/suryansh74/checkmate-aura-engine.git
cd checkmate-aura-engine
chmod +x setup.sh
./setup.sh                 # venv + requirements + Stockfish 17.1
source .venv/bin/activate
```

## Analysis (offline, no Docker, no API keys)
The analyzer runs on your machine with python-chess + Stockfish 17.1. Nothing calls an LLM or any web API
while analysing, selecting or rendering; no token is spent.

One-time setup:
```bash
./setup.sh                                  # venv + requirements + Stockfish 17.1 into ./bin (or: make setup)
python scripts/get_stockfish.py             # (again any time) official 17.1 binary, SHA-256 checked
python -m modules.analysis version          # -> ./bin/stockfish: Stockfish 17.1
```
Analyse one game:
```bash
python -m modules.analysis analyze game.pgn --csv game.csv --json game.json
make analyze PGN=game.pgn                   # same thing
```
Prints the brilliant moves, both accuracies and the time taken; `--csv` writes the per-move table the UI and video
modules read. `make collect`, `make select`, `make ui` use the same local analyzer by default (`ANALYZER_MODE=local`).
The old Docker/WintrChess API is still there: `ANALYZER_MODE=api make collect` after `make analyzer-up`.

How it works (`modules/analysis/`):
- **Two passes.** Pass 1 searches every position at depth 13 (MultiPV 2). Pass 2 re-checks only sacrifice
  candidates at depth 22. A 40-move game takes about 5-25 s on one thread.
- **aura_brilliant**: the move gives up material (at least 2 points after the recaptures; a recapture that would
  win it back only counts if the engine actually wants it), it is within 0.30 of the best move, the side keeps at
  least +0.30, the side won the game, and it is not mop-up (already +6 or more without a forced mate).
  Famous sacrifices can be forced in `assets/brilliant_overrides.json` (matched by position + move).
- **only_move**: best move is at least 10 win-percentage points better than the second best.
- **Accuracy**: Lichess-style win-percentage loss per move, averaged per side. Mates no longer give 0%.
- **Cache**: every engine result is stored in `outputs/cache/evals.sqlite`; re-running a game is instant.
- The Stockfish version is checked at start (must be 17.1) and written to every CSV row (`engine_version`).

Settings (env vars or CLI flags; see `.env.example`):

| env | default | meaning |
|---|---|---|
| `AURA_SCAN_DEPTH` / `--scan-depth` | 13 | pass 1 depth |
| `AURA_VERIFY_DEPTH` / `--verify-depth` | 22 | pass 2 depth |
| `AURA_THREADS` / `--threads` | 1 | engine threads (1 = same result every run) |
| `AURA_HASH` / `--hash` | 256 | hash MB |
| `AURA_CACHE` / `--no-cache` | outputs/cache/evals.sqlite | eval cache ("" = off) |
| `STOCKFISH_PATH` | ./bin/stockfish, then PATH | engine binary |
| `AURA_GAP_CP`, `AURA_MIN_ADV_CP`, `AURA_MIN_DROP`, `AURA_MOPUP_CP`, `AURA_ONLY_MOVE_WP` | 30, 30, 2, 600, 10 | brilliant rules |

Tests (about 1 minute, Stockfish 17.1 needed): `make test` or `python -m unittest tests.test_regression -v`.
They check the Immortal (22.Qf6+), Evergreen (20.Rxe7+, 21.Qxd7+), Lasker-Bauer (15.Bxh7+, 17.Bxg7, and that
38.Qxd3 is not brilliant) and Reti-Tartakower (9.Qd8+, sane accuracy).

### Optional: LLM hook ideas
The only LLM code is the "More ideas" button on the video page (Groq). It is **off** unless `.env` has both
`AURA_ENABLE_LLM=1` and `GROQ_API_KEY`. Everything works without it; hooks come from verified-fact templates.

## Style 3 puzzle Shorts (one command, offline)
Static puzzle image (blue/cream board in a gold frame, "WHITE TO MOVE / CAN YOU FIND IT?", info line such as
"BLACK THREATENS MATE" / "WHITE MATES IN 5", red threat arrows) over ~15 s of music at -14 LUFS, 1080x1920.

One-time setup (Linux): `sudo apt install ffmpeg`, then `./setup.sh` (installs Python deps + Stockfish 17.1). Add music:
```bash
python -m modules.shorts.music fetch --limit 5     # optional: NCS phonk (free to use with credit), needs yt-dlp
```
Make videos:
```bash
python -m modules.shorts.puzzle make --n 10        # or: make puzzles N_PUZZLES=10
python -m modules.shorts.puzzle make --n 3 --fetch # downloads NCS tracks first if music/ is empty
python -m modules.shorts.puzzle make --fen "rnb1kb1r/pp3ppp/2p5/4q3/4n3/3Q4/PPPB1PPP/2KR1BNR w kq - 0 9" --solution "Qd8+ Kxd8 Bg5+ Kc7 Bd8#"
```
Each video goes to `outputs/shorts/puzzle/<puzzle id>/`: the MP4, `thumbnail.png`, `metadata.json` and
`metadata.txt` (title, description with the solution behind a spoiler + Lichess link + music credit + hashtags,
pinned comment), and a QC result (duration, resolution, loudness). Only videos that pass QC are recorded in
`outputs/puzzles/used.json`, so the next run picks new puzzles.

What happens:
1. Puzzles come from the Lichess puzzle database (CC0). It is downloaded once (~300 MB) to `outputs/cache/`; or
   use your own file with `--csv`. Filters: `--min-rating 1800 --max-rating 2600`, `--themes` (default: mates in 2-5,
   sacrifice, smothered mate, double check, attraction, deflection), `--exclude-themes` (default: slow endgames),
   `--min-moves 3`, `--min-popularity 80`, `--min-plays 1000`. Order is fixed by `--seed` (default "aura").
2. Stockfish 17.1 checks that the first move is the best and the only good one (`--depth 20`), reads "MATES IN N" from
   the mate score, and finds the opponent's threat with a null move (mate threats, or a capture of a piece).
3. The frame is drawn with Pillow (fonts and pieces are in `assets/`), then ffmpeg makes the MP4.
4. Music: the least-used track in `music/library.csv`; librosa finds the most energetic ~15 s (or use start_offset);
   ffmpeg loudnorm brings it to -14 LUFS with a fade-out. See `music/README.md`.
5. Titles, descriptions and pinned comments come from fixed templates. Optional: with `AURA_ENABLE_LLM=1` and
   `GROQ_API_KEY` in `.env`, Groq writes the title and pinned comment (checked: no move notation; any error falls back
   to the templates). Nothing else uses an LLM.

About 4-7 s per video on one thread after the first run (the first run also builds the puzzle pool: ~20 s).
Tests: `python -m unittest tests.test_puzzle -v` (under 2 s).

## Web studio (Shorts, no terminal needed)
```bash
make studio                 # or: python -m modules.studio [--open]   ->  http://127.0.0.1:8765 (this computer only)
```
A local page with a **live preview** (drawn by the same renderer as the final MP4) and every look setting in one place:
board colours (9 theme presets + colour pickers), coordinates, border, background solid/gradient and frame; **piece sets**
(cburnett, merida, chessnut, fantasy, rhosgfx, california, staunty); arrows (colour, opacity, thickness, on/off per arrow, optional
solution arrow); **move badges** (!!, !, ?, +, #, custom text) on any square; **captions** (hook 1/2, two info lines, call to action: text
with variables, font, size, colour, vertical position, outline, shadow, show/hide); **music** (library with audio preview, start offset,
volume, loudness target, fade, "Fetch more NCS tracks", upload your own file); duration; editable title / description / pinned comment;
named **presets** (`presets/*.json`, "default" is the approved look); **Render MP4** with progress, in-page player and download
(`outputs/shorts/puzzle/<id>/`, same files as the CLI); **Batch**: N random puzzles with the current look.
Puzzle source: a random unused Lichess puzzle (rating / theme filters; the 300 MB database downloads once on the first click) or a pasted
FEN + solution; both are checked with Stockfish 17.1 and the arrows are derived automatically.

CLI with a look: `python -m modules.shorts.puzzle make --n 10 --preset classic_wood` (create presets in the studio).
Add your own piece set: drop a folder with `wK.svg … bP.svg` (or .png) into `assets/pieces/<name>/` (SVG needs `cairosvg`);
extra fonts: drop .ttf/.otf files into `assets/fonts/`; reload the page.
Piece-set licenses are in each `assets/pieces/<set>/LICENSE.txt`. **california and staunty are CC BY-NC-SA (non-commercial)**: fine for tests, do not use them on a monetised channel
(the studio shows a warning). cburnett/merida are GPLv2+, chessnut Apache-2.0, fantasy MIT, rhosgfx CC0. "alpha" is not bundled (free for personal non-commercial use only; add it yourself if you want it).
Fonts: Poppins, Bebas Neue, Anton, Archivo Black (SIL OFL, see `assets/fonts/`).
Code layout for the next styles: `modules/shorts/config.py` (shared render-config schema + presets), `modules/shorts/draw.py` (board, pieces, arrows, badges, captions),
`modules/shorts/puzzle/pipeline.py` (style-3 steps), `modules/studio/` (FastAPI server + plain HTML/JS, no Node build). Style 2 and 1 add their own builder next to `puzzle/` and a section in the page.
Tests: `python -m unittest tests.test_studio -v` (needs httpx for the server tests).

## Dataset
Download the Kaggle dataset once and place the CSV in `data/`.

Then run:
```bash
python -m modules.game_selector.selector
```

## Commands (Makefile)
```bash
make collect N=500          # PART 1: analyse the next 500 dataset games into outputs/approval/full_game_stats.csv
make select K=10            # PART 2: best 10 unused games, fetched + analysed move by move -> outputs/selected/
make ui                     # game browser (http://localhost:8000): pick a style, Go, review the game, then "Use for video" to pick moment / hook / look / music, preview live, render MP4
make test-top K=10          # test: which games would be selected (ids only)
make test-fetch GAME=id     # test: fetch one game
make test-analyze GAME=id   # test: fetch + analyse one game, prints the per-move CSV
make stockfish              # once: Stockfish 17.1 into ./bin (setup.sh does this too)
make analyze PGN=game.pgn   # analyse one PGN locally, writes game.csv
make test                   # regression tests (4 famous games, ~1 min)
make analyzer-local         # is the local analyzer ready? (Stockfish version)
make studio                 # web studio for Shorts: http://127.0.0.1:8765 (preview, looks, music, presets, render, batch)
make puzzles N_PUZZLES=10   # style 3: 10 puzzle Shorts -> outputs/shorts/puzzle/
make music-fetch            # optional: download NCS phonk tracks into music/
make analyzer-up            # optional: old Docker WintrChess API (use with ANALYZER_MODE=api; make wintrchess first)
make push m=message         # commit, pull --rebase, push
```
Windows: install GNU make (`winget install ezwinports.make`), create and activate `.venv`, same commands.
Details: `modules/approval/README.md`.

### Making a Short (the "Use for video" page)
`pip install -r requirements.txt && playwright install chromium` (once; ffmpeg must be installed). Then `make ui`, press Go, review the
game, press **Use for video →**. Choose the key move, a hook (verified facts only), a style pack (+ per-part overrides) and a music track,
watch the live preview, **Save**, **Render MP4** (versions are kept in `outputs/videos/<game_id>/`). Looks and music tracks live in
`assets/registry.json`; add real tracks (BPM, first beat, drop) in the Music card. Optional hook ideas need `AURA_ENABLE_LLM=1` and `GROQ_API_KEY` in `.env` (off by default).
