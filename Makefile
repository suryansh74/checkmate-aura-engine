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
m       ?= Update
# lowercase works too:  make select k=10   make test-fetch game=abcd1234
K       ?= $(k)
GAME    ?= $(game)
COMPOSE := docker compose -f services/analyzer/docker-compose.yml

.PHONY: help setup wintrchess analyzer-up analyzer-down collect select ui test-top test-fetch test-analyze status push spike-render test demo auto music

help:
	@echo Checkmate Aura Engine
	@echo   make collect N=500 - PART 1 - analyse the next N dataset games and append them to the stats CSV
	@echo   make select K=10 - PART 2 - best K unused games from the whole CSV, fetched and analysed move by move
	@echo   make ui - game browser in your browser at http://localhost:8000 - pick a style, press Go, review the best game
	@echo   make test-top K=10 - test - show which games would be selected, ids only
	@echo   make test-fetch GAME=id - test - fetch one game from Lichess and show it
	@echo   make test-analyze GAME=id - test - fetch and analyse one game, print the per-move CSV
	@echo   make analyzer-up / analyzer-down - start or stop the analyzer API on port 3001
	@echo   make wintrchess - once - download the WintrChess source the analyzer needs
	@echo   make test - automated tests
	@echo   make status - what is done
	@echo   make demo - render the bundled Opera Game short into outputs/videos/demo-opera/
	@echo   make auto - collect, score, and render from config/pipeline.yaml
	@echo   make music - write the original demo beds into assets/music/
	@echo   make push m=message - commit everything, pull --rebase, push
	@echo Test commands print only and store nothing.

setup:
ifeq ($(OS),Windows_NT)
	@echo On Windows: python -m venv .venv then activate it then pip install -r requirements.txt
else
	bash setup.sh
endif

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

test:
	$(PY) -m pytest -q

music:
	$(PY) scripts/make_demo_track.py

demo:
	$(PY) -m modules.pipeline.run demo

auto:
	$(PY) -m modules.pipeline.run auto --config config/pipeline.yaml

push:
	git add -A
	git diff --cached --quiet || git commit -m "$(m)"
	git pull --rebase
	git push
