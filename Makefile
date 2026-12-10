# Checkmate Aura Engine.  Run `make` or `make help`.
# Works on Linux/macOS and on Windows (GNU make + activated .venv).

# Python: the activated venv if any, else ./.venv on Linux/macOS, else system python.
ifdef VIRTUAL_ENV
  PY := python
else ifeq ($(OS),Windows_NT)
  PY := python
else ifneq ($(wildcard .venv/bin/python),)
  PY := .venv/bin/python
else
  PY := python3
endif

DATASET ?= data/brilliants_no_stalemates.csv
N       ?= 500
N_PUZZLES ?= 10
m       ?= Update
# lowercase works too:  make select k=10   make test-fetch game=abcd1234
K       ?= $(k)
GAME    ?= $(game)
COMPOSE := docker compose -f services/analyzer/docker-compose.yml

.PHONY: help setup stockfish analyze analyzer-local test studio puzzles music-fetch wintrchess analyzer-up analyzer-down collect select ui test-top test-fetch test-analyze status push spike-render spike-render

help:
	@echo Checkmate Aura Engine
	@echo   make collect N=500 - PART 1 - analyse the next N dataset games and append them to the stats CSV
	@echo   make select K=10 - PART 2 - best K unused games from the whole CSV, fetched and analysed move by move
	@echo   make ui - game browser in your browser at http://localhost:8000 - pick a style, press Go, review the best game
	@echo   make test-top K=10 - test - show which games would be selected, ids only
	@echo   make test-fetch GAME=id - test - fetch one game from Lichess and show it
	@echo   make test-analyze GAME=id - test - fetch and analyse one game, print the per-move CSV
	@echo   make stockfish - once - download Stockfish 17.1 into ./bin, SHA-256 checked
	@echo   make analyze PGN=game.pgn - analyse one PGN locally, no Docker - brilliants, accuracy, CSV next to it
	@echo   make analyzer-local - check the local analyzer - Stockfish version
	@echo   make test - regression tests on 4 famous games, about 1 minute
	@echo   make studio - web studio for Shorts at http://127.0.0.1:8765 - live preview, board/pieces/captions/music, presets, render, batch
	@echo   make puzzles N_PUZZLES=10 - style 3 puzzle Shorts, finished MP4s in outputs/shorts/puzzle
	@echo   make music-fetch - optional - download NCS phonk tracks into music/
	@echo   make analyzer-up / analyzer-down - optional old Docker analyzer API on port 3001 - use with ANALYZER_MODE=api
	@echo   make wintrchess - once - download the WintrChess source the analyzer needs
	@echo   make status - what is done
	@echo   make push m=message - commit everything, pull --rebase, push
	@echo Test commands print only and store nothing.

setup:
ifeq ($(OS),Windows_NT)
	@echo On Windows: python -m venv .venv then activate it then pip install -r requirements.txt
else
	bash setup.sh
endif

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
	$(PY) -m unittest tests.test_puzzle tests.test_regression -v

studio:
	$(PY) -m modules.studio

puzzles:
	$(PY) -m modules.shorts.puzzle make --n $(N_PUZZLES)

music-fetch:
	$(PY) -m modules.shorts.music fetch --limit 5

wintrchess:
	$(PY) scripts/setup_wintrchess.py

analyzer-up:
	$(COMPOSE) up -d --build analyzer-api
	@echo Analyzer API: http://localhost:3001/health

analyzer-down:
	$(COMPOSE) down

collect:
	$(PY) -m modules.approval.full_dataset_stats $(DATASET) --max-games $(N)

select:
ifeq ($(strip $(K)),)
	$(error Usage: make select K=10)
endif
	$(PY) -m modules.approval.select_top_games $(K)

ui:
	$(PY) -m modules.ui.server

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

status:
	$(PY) -m modules.approval.status

push:
	git add -A
	git diff --cached --quiet || git commit -m "$(m)"
	git pull --rebase
	git push
