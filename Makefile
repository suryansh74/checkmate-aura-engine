# Checkmate Aura Engine - Docker is the only way to run it. Every target is a thin wrapper around docker compose.
# First time:  make build      Daily:  make ui   (http://127.0.0.1:8000 and /studio)   make collect N=500   make puzzles N_PUZZLES=10
# Needs: Docker with Compose v2.24+, and GNU make. Run `make` or `make help`.

COMPOSE ?= docker compose
export AURA_UID := $(shell id -u 2>/dev/null || echo 1000)
export AURA_GID := $(shell id -g 2>/dev/null || echo 1000)
RUN := $(COMPOSE) run --rm cli

DATASET   ?= data/brilliants_no_stalemates.csv
N         ?= 500
N_PUZZLES ?= 10
LIMIT     ?= 5
m         ?= Update
# lowercase works too:  make select k=10   make test-fetch game=abcd1234
K         ?= $(k)
GAME      ?= $(game)

.PHONY: help build image dirs ui studio up down logs collect backfill rescore select status stockfish analyze puzzles music \
        test shell test-top test-fetch test-analyze spike-render push

help:
	@echo 'Checkmate Aura Engine - Docker only'
	@echo 'make build                 - build the image (first time ~5-10 min; later builds re-use the cached Stockfish and packages)'
	@echo 'make ui / make studio      - the web app on http://127.0.0.1:8000 - game browser at / and Puzzle Studio at /studio (Ctrl+C stops)'
	@echo 'make up / down / logs      - same app in the background / stop it / follow its log'
	@echo 'make collect N=500         - PART 1 - analyse the next N dataset games into outputs/approval/full_game_stats.csv'
	@echo 'make backfill N=2000       - fill the game-level columns of rows collected earlier'
	@echo 'make rescore               - recompute short_score from the stored columns (no engine)'
	@echo 'make select K=10           - PART 2 - best K unused games, fetched and analysed move by move'
	@echo 'make puzzles N_PUZZLES=10  - style 3 puzzle Shorts into outputs/shorts/puzzle   (PRESET=name for a saved look)'
	@echo 'make music LIMIT=5         - download NCS tracks into music/'
	@echo 'make analyze PGN=data/game.pgn - analyse one PGN, writes game.csv next to it'
	@echo 'make status / stockfish    - what is done / which Stockfish the image has'
	@echo 'make test                  - unit + regression tests inside the image'
	@echo 'make shell                 - a bash shell in the image'
	@echo 'make test-top K=10 / test-fetch GAME=id / test-analyze GAME=id - dev checks'
	@echo 'Your files stay in this folder: outputs/ music/ presets/ assets/ data/ and .env are mounted into the container.'

# make sure the mounted folders exist (Docker would create them owned by root) and the image is current
dirs:
	@mkdir -p outputs music presets assets data

image: dirs
	@$(COMPOSE) build -q app

build: dirs
	$(COMPOSE) build app

ui studio: image
	@echo 'Game browser: http://127.0.0.1:8000    Puzzle Studio: http://127.0.0.1:8000/studio    Ctrl+C stops'
	$(COMPOSE) up app

up: image
	$(COMPOSE) up -d app
	@echo 'http://127.0.0.1:8000   and   http://127.0.0.1:8000/studio'

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f app

collect: image
	$(RUN) python -m modules.approval.full_dataset_stats $(DATASET) --max-games $(N)

backfill: image
	$(RUN) python -m modules.approval.full_dataset_stats $(DATASET) --backfill --max-games $(N)

rescore: image
	$(RUN) python -m modules.approval.rescore

select: image
ifeq ($(strip $(K)),)
	$(error Usage: make select K=10)
endif
	$(RUN) python -m modules.approval.select_top_games $(K) $(if $(RANKING),--ranking $(RANKING),)

status: image
	$(RUN) python -m modules.approval.status

stockfish: image
	$(RUN) python -m modules.approval.status --health

analyze: image
ifeq ($(strip $(PGN)),)
	$(error Usage: make analyze PGN=data/game.pgn   (the file must be inside data/ or outputs/))
endif
	$(RUN) python -m modules.analysis analyze $(PGN) --csv $(basename $(PGN)).csv

puzzles: image
	$(RUN) python -m modules.shorts.puzzle make --n $(N_PUZZLES) $(if $(PRESET),--preset $(PRESET),)

music: image
	$(RUN) python -m modules.shorts.music fetch --limit $(LIMIT)

test: image
	$(RUN) python -m unittest tests.test_game_stats tests.test_puzzle tests.test_studio tests.test_regression -v

shell: image
	$(RUN) bash

test-top: image
ifeq ($(strip $(K)),)
	$(error Usage: make test-top K=10)
endif
	$(RUN) python -m modules.approval.dev_tools top $(K)

test-fetch: image
ifeq ($(strip $(GAME)),)
	$(error Usage: make test-fetch GAME=abcd1234)
endif
	$(RUN) python -m modules.approval.dev_tools fetch $(GAME)

test-analyze: image
ifeq ($(strip $(GAME)),)
	$(error Usage: make test-analyze GAME=abcd1234)
endif
	$(RUN) python -m modules.approval.dev_tools analyze $(GAME)

spike-render: image
	$(RUN) python spikes/renderer/run_spike.py $(if $(CSV),$(CSV),) $(if $(ID),--game-id $(ID),)

# git helper (runs on your machine, not in Docker)
push:
	git add -A
	git diff --cached --quiet || git commit -m "$(m)"
	git pull --rebase
	git push
