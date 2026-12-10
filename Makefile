# Checkmate Aura Engine - native setup (Python venv + Stockfish 17.1 in ./bin).  Run ./setup.sh once, then `make` or `make help`.
# Linux/macOS; on Windows use GNU make with the venv activated.

# Python: the activated venv if any, else ./.venv (setup.sh), else system python.
ifdef VIRTUAL_ENV
  PY := python
else ifeq ($(OS),Windows_NT)
  PY := python
else ifneq ($(wildcard .venv/bin/python),)
  PY := .venv/bin/python
else
  PY := python3
endif

DATASET   ?= data/brilliants_no_stalemates.csv
N         ?= 500
N_PUZZLES ?= 10
LIMIT     ?= 5
m         ?= Update
# lowercase works too:  make select k=10   make test-fetch game=abcd1234
K         ?= $(k)
GAME      ?= $(game)

.PHONY: help setup stockfish analyze analyzer-local test ui studio collect backfill rescore select status puzzles music \
        music-fetch test-top test-fetch test-analyze spike-render push

help:
	@echo 'Checkmate Aura Engine'
	@echo 'make setup              - once - create/update .venv, install requirements, Stockfish 17.1 into ./bin (skipped if already there), Chromium if missing'
	@echo 'make ui / make studio   - web app: http://127.0.0.1:8000 game browser, http://127.0.0.1:8000/studio Puzzle Studio'
	@echo 'make collect N=500      - PART 1 - analyse the next N dataset games into outputs/approval/full_game_stats.csv'
	@echo 'make backfill N=2000    - fill the game-level columns - short_score, sacrifices and more - of rows collected earlier'
	@echo 'make rescore            - recompute short_score from the stored columns, no engine - after changing AURA_SHORT_WEIGHTS'
	@echo 'make select K=10        - PART 2 - best K unused games, fetched and analysed move by move'
	@echo 'make puzzles N_PUZZLES=10 - style 3 puzzle Shorts into outputs/shorts/puzzle   (PRESET=name for a saved look)'
	@echo 'make music LIMIT=5      - optional - download NCS tracks into music/  (make music-fetch is the same)'
	@echo 'make analyze PGN=game.pgn - analyse one PGN, writes game.csv next to it'
	@echo 'make stockfish / analyzer-local / status - install Stockfish 17.1 if missing / is it ready / what is done'
	@echo 'make test               - unit + regression tests (about 1 minute)'
	@echo 'make test-top K=10 / test-fetch GAME=id / test-analyze GAME=id - dev checks'

setup:
	bash setup.sh

stockfish:
	$(PY) scripts/get_stockfish.py

analyze:
ifeq ($(strip $(PGN)),)
	$(error Usage: make analyze PGN=game.pgn)
endif
	$(PY) -m modules.analysis analyze $(PGN) --csv $(basename $(PGN)).csv

analyzer-local:
	$(PY) -m modules.approval.status --health

test:
	$(PY) -m unittest tests.test_game_stats tests.test_puzzle tests.test_studio tests.test_memes tests.test_regression -v

ui studio:
	$(PY) -m modules.ui.server

collect:
	$(PY) -m modules.approval.full_dataset_stats $(DATASET) --max-games $(N)

backfill:
	$(PY) -m modules.approval.full_dataset_stats $(DATASET) --backfill --max-games $(N)

rescore:
	$(PY) -m modules.approval.rescore

select:
ifeq ($(strip $(K)),)
	$(error Usage: make select K=10)
endif
	$(PY) -m modules.approval.select_top_games $(K) $(if $(RANKING),--ranking $(RANKING),)

status:
	$(PY) -m modules.approval.status

puzzles:
	$(PY) -m modules.shorts.puzzle make --n $(N_PUZZLES) $(if $(PRESET),--preset $(PRESET),)

music music-fetch:
	$(PY) -m modules.shorts.music fetch --limit $(LIMIT)

test-top:
ifeq ($(strip $(K)),)
	$(error Usage: make test-top K=10)
endif
	$(PY) -m modules.approval.dev_tools top $(K)

test-fetch:
ifeq ($(strip $(GAME)),)
	$(error Usage: make test-fetch GAME=abcd1234)
endif
	$(PY) -m modules.approval.dev_tools fetch $(GAME)

test-analyze:
ifeq ($(strip $(GAME)),)
	$(error Usage: make test-analyze GAME=abcd1234)
endif
	$(PY) -m modules.approval.dev_tools analyze $(GAME)

spike-render:
	$(PY) spikes/renderer/run_spike.py $(if $(CSV),$(CSV),) $(if $(ID),--game-id $(ID),)

push:
	git add -A
	git diff --cached --quiet || git commit -m "$(m)"
	git pull --rebase
	git push
