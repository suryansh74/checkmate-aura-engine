# Checkmate Aura Engine

Private modular engine for generating high-quality chess shorts.

## Modules
1. Game Selector + PNG Checker
2. Analyzer: `modules/analysis` (local Stockfish 17.1, two-pass, brilliant + accuracy)
3. Approval / selection (`make collect`, `make select`)
4. Web app on one port: game browser + "Use for video" renderer at `/`, **Puzzle Studio** (style 3 Shorts) at `/studio`; styles 2 and 1 become more tabs

## Run it (Docker is the only way)
Everything runs in one Docker image: Python 3.13, ffmpeg, Stockfish 17.1 (downloaded and SHA-256-checked once, in its own cached
layer), the Python packages and Chromium for the video renderer. You need **Docker (Compose v2.24+) and GNU make** - nothing else,
no Python, no virtualenv, no Stockfish on your machine. Works on Linux, macOS and Windows (Docker Desktop / WSL2), x86-64 and arm64.

```bash
git clone https://github.com/suryansh74/checkmate-aura-engine.git
cd checkmate-aura-engine
make build            # once (about 5-10 min). Later builds take seconds: Stockfish and the packages stay cached
cp .env.example .env  # optional: GROQ_API_KEY, AURA_THREADS, ... (never baked into the image)
```
Daily use:
```bash
make ui               # http://127.0.0.1:8000 (game browser) and http://127.0.0.1:8000/studio (Puzzle Studio) - Ctrl+C stops
make collect N=500    # analyse the next 500 dataset games     make backfill N=2000     make select K=10
make puzzles N_PUZZLES=10      make music      make test      make shell
```
`make help` lists everything. Every target is a thin wrapper around `docker compose`; the web app is the `app` service, one-off jobs run
in the `cli` service of the same image. After `git pull`, every `make` target rebuilds the image first (a cache hit when nothing changed).

**Your files stay in your clone** (bind mounts, so they survive rebuilds): `outputs/` (stats CSV, selected games, videos, the Lichess
puzzle database and the SQLite analysis cache in `outputs/cache/`), `music/`, `presets/`, `assets/` (your own piece sets in
`assets/pieces/<name>/`, fonts, registry), `data/` (dataset CSV, PGNs, anything you pass with `--csv`) and `.env`. Files are created with
your user id. The app listens on 127.0.0.1 only. If you pass a file path to a command, keep the file inside one of those folders.

Docker settings: `WITH_BROWSER=0 make build` drops Chromium (about 600 MB smaller; only "Render MP4" on the game-video page needs it);
`STOCKFISH_ASSET=stockfish-ubuntu-x86-64.tar make build` picks the non-AVX2 Stockfish for old x86 CPUs (the default build uses the AVX2 one when the
build machine has AVX2). On arm64 Stockfish 17.1 is compiled from the pinned source tarball (SHA-256-checked) in the same cached layer.
To add a tool later: apt package -> the apt line in `Dockerfile`, Python package -> `requirements.txt`, big binary -> another stage like the Stockfish one.

**Moving from the old venv setup:** nothing to move - `outputs/approval/full_game_stats.csv`, `music/`, `outputs/cache/` (including the Lichess puzzle
database) and `data/` are the same folders, mounted into the container. Let a running `make collect`/`backfill` finish first (do not run the old and
the Docker version on the same CSV at the same time), then `make build`. After that you can delete `.venv/` and `bin/`. A puzzle database you
stored outside the clone: copy it to `outputs/cache/lichess_db_puzzle.csv.zst` (or into `data/` and use `--csv data/<file>`).

Removed in this setup: the Node analyzer API (Stockfish 15.1), the WintrChess web app, MongoDB and `ANALYZER_MODE=api`. Nothing in the engine used them any more;
analysis is always the local Stockfish 17.1.

## Analysis (offline, no API keys)
The analyzer runs inside the container with python-chess + Stockfish 17.1. Nothing calls an LLM or any web API
while analysing, selecting or rendering; no token is spent.

Analyse one game (put the PGN in `data/`):
```bash
make analyze PGN=data/game.pgn              # writes data/game.csv; or: make shell, then python -m modules.analysis analyze ... --json game.json
make stockfish                              # prints the engine in the image: Stockfish 17.1
```
Prints the brilliant moves, both accuracies and the time taken; `--csv` writes the per-move table the UI and video
modules read. `make collect`, `make select`, `make ui` use the same analyzer.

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
| `STOCKFISH_PATH` | /opt/stockfish/stockfish (set in the image) | engine binary |
| `AURA_GAP_CP`, `AURA_MIN_ADV_CP`, `AURA_MIN_DROP`, `AURA_MOPUP_CP`, `AURA_ONLY_MOVE_WP` | 30, 30, 2, 600, 10 | brilliant rules |

Tests (about 1 minute): `make test`.
They check the Immortal (22.Qf6+), Evergreen (20.Rxe7+, 21.Qxd7+), Lasker-Bauer (15.Bxh7+, 17.Bxg7, and that
38.Qxd3 is not brilliant) and Reti-Tartakower (9.Qd8+, sane accuracy), plus the game-level fields of each game (for example
the Immortal ends in mate with a queen sacrifice). tests/test_game_stats.py covers short_score, the CSV header upgrade and the
ranking without an engine.

### Game-level fields and short_score (full_game_stats.csv)
Every analysed game is one row of `outputs/approval/full_game_stats.csv`. Besides the old columns (brilliant counts and scores,
accuracy, total_moves) each row now has the fields below. They are all computed from the per-move analysis that already runs
(no extra engine search; code in `modules/analysis/game_stats.py`). "ply" = half-move (1.e4 is ply 1, 1...e5 is ply 2).
Fields that need a winner are empty for draws / unfinished games.

| Field | Meaning |
|---|---|
| `winner_brilliants`, `loser_brilliants` | brilliant moves played by the side that won / lost (a loser brilliant makes a weak story) |
| `best_sac_piece` | piece of the biggest sacrifice: Q, R, B, N, P or exchange (rook for a minor piece). A "sacrifice" is a brilliant move, i.e. an engine-confirmed sound sac: trades and mop-up sacs (38.Qxd3 in Lasker-Bauer) do not count |
| `sac_material` | the largest net material given up by one sacrifice (pawn 1, minor piece 3, rook 5, queen 9) |
| `sac_count` | number of such sacrifices |
| `only_move_count` | the winner's moves that were the only good move (verified only move, or classified "great") |
| `ends_in_mate` | the last move is checkmate |
| `termination` | mate, resign, time, abandoned, stalemate, draw or unknown. Lichess calls every ending that is not mate or the clock "Normal", so a decisive game that was neither is shown as resign |
| `first_brilliant_ply`, `last_brilliant_ply` | where the action is (helps plan the cut) |
| `plies_brilliant_to_end` | plies from the last brilliant move to the end of the game: small = quick payoff |
| `max_eval_swing` | biggest single-move change of White's win percentage (0-100) |
| `comeback` | the winner's lowest win% was below 35 |
| `winner_min_winpct` | the winner's lowest win% during the game |
| `decided_by_blunder` | the biggest swing (at least 20 points) was the loser's mistake or blunder |
| `brilliant_phase` | phase of the first brilliant: opening (ply 20 or earlier), endgame (non-pawn material of both sides 26 or less), otherwise middlegame |
| `loser_blunders`, `loser_mistakes` | the loser's moves classified blunder / mistake |
| `white`, `black`, `white_elo`, `black_elo`, `rating_diff`, `event`, `date`, `eco`, `opening`, `time_control`, `result` | from the PGN headers; `rating_diff` = winner Elo minus loser Elo (negative: the underdog won) |
| `engine_version`, `scan_depth`, `verify_depth`, `analyzed_at` | which analyzer made the row, so old-logic rows can be told apart |
| `short_score` | 0-100, how edit-worthy the game is as a Short (below) |

**short_score** = rewards minus penalties, clamped to 0..100. All weights are in `DEFAULT_WEIGHTS` in `modules/analysis/short_score.py`.
- Rewards: winner brilliants 15 each (max 2 counted) + best sacrifice (Q 16, R 12, exchange 8, B or N 6, pawn 3) + only moves 4 each
  (max 3) + mate finish 12 + quick payoff up to 10 (full at 6 plies or fewer after the last brilliant, 0 at 40 or more) + comeback 8 +
  underdog win up to 8 (full when the winner was 200 Elo lower rated).
- Penalties: decided by a loser blunder 15 (only 40% of that, 6, when the winner also has a brilliant) + loser blunders 2 each (max 3) +
  very long game 0.25 per ply beyond 110 plies (max 15).

The practical maximum is 96. Change the weights without editing code, for example
`AURA_SHORT_WEIGHTS='{"sac_Q": 20, "mate_finish": 5}' make rescore` (JSON text or a path to a JSON file). `make rescore`
recomputes short_score from the stored columns, no engine needed.

`make select K=10` now ranks by short_score first, with the old criteria (most brilliants, highest brilliant score, accuracy) as
tie-breakers. Old ranking: `make select K=10 RANKING=legacy` or `AURA_RANK=legacy`. The game browser (`make ui`) shows short score,
the winner's brilliants, best sacrifice, only moves, ends in mate and comeback.

**Old rows:** `make collect` skips games that are already in the CSV, so rows collected before this change have empty new columns.
They still load and rank after the scored rows. Fill them once with **`make backfill N=2000`**: it re-fetches those games and
re-analyses them (the eval cache makes that quick) and keeps ids and dataset scores. Run it again until it says no rows are left.
New collects fill every column from the start. An older CSV header is upgraded automatically (the original is kept as `.bak`).

### Optional: LLM hook ideas
The only LLM code is the "More ideas" button on the video page (Groq). It is **off** unless `.env` has both
`AURA_ENABLE_LLM=1` and `GROQ_API_KEY`. Everything works without it; hooks come from verified-fact templates.

## Style 3 puzzle Shorts (one command, offline)
Static puzzle image (blue/cream board in a gold frame, "WHITE TO MOVE / CAN YOU FIND IT?", info line such as
"BLACK THREATENS MATE" / "WHITE MATES IN 5", red threat arrows) over ~15 s of music at -14 LUFS, 1080x1920.

Everything needed (ffmpeg, Stockfish, packages) is in the image (`make build`). Add music:
```bash
make music                  # optional: NCS phonk (free to use with credit)
```
Make videos:
```bash
make puzzles N_PUZZLES=10                       # PRESET=classic_wood for a saved look
make shell    # then, inside: python -m modules.shorts.puzzle make --n 3 --fetch   (downloads NCS tracks first if music/ is empty)
make shell    # then: python -m modules.shorts.puzzle make --fen "rnb1kb1r/pp3ppp/2p5/4q3/4n3/3Q4/PPPB1PPP/2KR1BNR w kq - 0 9" --solution "Qd8+ Kxd8 Bg5+ Kc7 Bd8#"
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
Tests: `make test`.

## Puzzle Studio (Shorts, no terminal needed)
```bash
make studio                 # same app as make ui:  http://127.0.0.1:8000/studio  (the game browser is at /; a shared top bar switches between them)
```
One app, one server, one port: the studio's API is mounted into the game-browser FastAPI app (`modules/ui/server.py` calls `modules/studio/server.install(app)`).
Add a new tab for style 2 / style 1 by adding a router the same way and one line to `TABS` in `modules/ui/static/nav.js`.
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

CLI with a look: `make puzzles N_PUZZLES=10 PRESET=classic_wood` (create presets in the studio).
Add your own piece set: drop a folder with `wK.svg … bP.svg` (or .png) into `assets/pieces/<name>/` (SVG needs `cairosvg`);
extra fonts: drop .ttf/.otf files into `assets/fonts/`; reload the page.
Piece-set licenses are in each `assets/pieces/<set>/LICENSE.txt`. **california and staunty are CC BY-NC-SA (non-commercial)**: fine for tests, do not use them on a monetised channel
(the studio shows a warning). cburnett/merida are GPLv2+, chessnut Apache-2.0, fantasy MIT, rhosgfx CC0. "alpha" is not bundled (free for personal non-commercial use only; add it yourself if you want it).
Fonts: Poppins, Bebas Neue, Anton, Archivo Black (SIL OFL, see `assets/fonts/`).
Code layout for the next styles: `modules/shorts/config.py` (shared render-config schema + presets), `modules/shorts/draw.py` (board, pieces, arrows, badges, captions),
`modules/shorts/puzzle/pipeline.py` (style-3 steps), `modules/studio/` (FastAPI router + plain HTML/JS, no Node build). Style 2 and 1 add their own builder next to `puzzle/` and a section in the page.
Tests: `make test` (tests/test_studio.py covers both pages on :8000).

## Dataset
Download the Kaggle dataset once and place the CSV in `data/` (it is mounted into the container).

## Commands (Makefile = thin wrappers around docker compose)
```bash
make build                  # build the image (once, and after changing Dockerfile/requirements)
make ui                     # web app: game browser http://127.0.0.1:8000, Puzzle Studio http://127.0.0.1:8000/studio (make studio is the same)
make up / down / logs       # the same app in the background / stop / log
make collect N=500          # PART 1: analyse the next 500 dataset games into outputs/approval/full_game_stats.csv
make select K=10            # PART 2: best 10 unused games (by short_score), fetched + analysed move by move -> outputs/selected/
make backfill N=2000        # fill the game-level columns (short_score, sacrifices, ...) of rows collected earlier
make rescore                # recompute short_score from the stored columns (after changing AURA_SHORT_WEIGHTS)
make puzzles N_PUZZLES=10   # style 3: 10 puzzle Shorts -> outputs/shorts/puzzle/   (PRESET=name)
make music LIMIT=5          # optional: download NCS phonk tracks into music/
make analyze PGN=data/game.pgn   # analyse one PGN, writes data/game.csv
make test                   # unit tests + regression tests (4 famous games, ~1 min), inside the image
make status / stockfish     # what is done / which Stockfish is in the image
make shell                  # bash inside the image (run any python -m ... command)
make test-top K=10 / test-fetch GAME=id / test-analyze GAME=id   # dev checks
make push m=message         # commit everything, pull --rebase, push (runs on your machine)
```
Details: `modules/approval/README.md`.

### Making a Short (the "Use for video" page)
Chromium and ffmpeg are in the image. `make ui`, press Go, review the
game, press **Use for video →**. Choose the key move, a hook (verified facts only), a style pack (+ per-part overrides) and a music track,
watch the live preview, **Save**, **Render MP4** (versions are kept in `outputs/videos/<game_id>/`). Looks and music tracks live in
`assets/registry.json`; add real tracks (BPM, first beat, drop) in the Music card. Optional hook ideas need `AURA_ENABLE_LLM=1` and `GROQ_API_KEY` in `.env` (off by default).
