# Checkmate Aura Engine - one command per task.  Run `make` or `make help` to list them.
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
COMPOSE := docker compose -f services/analyzer/docker-compose.yml
m       ?= Update

.PHONY: help setup wintrchess analyzer-up analyzer-down analyzer-logs analyzer-health web-up web-down \
        collect collect-migrate collect-retry select status pull push

help:
	@echo Checkmate Aura Engine - commands
	@echo make setup - create .venv and install requirements - Linux/macOS
	@echo make wintrchess - download WintrChess source needed by the analyzer - once
	@echo make analyzer-up - build and start the analyzer API on port 3001
	@echo make analyzer-down - stop it
	@echo make analyzer-logs - follow its logs
	@echo make analyzer-health - check that it answers
	@echo make collect N=500 - PART 1 - analyse the next N dataset games into the stats CSV
	@echo make collect-migrate - upgrade an older stats CSV in place - no analysis
	@echo make collect-retry N=500 - PART 1 - also retry games that failed before
	@echo make select BATCH=100 K=10 - PART 2 - best K of the next BATCH games, analysed move by move
	@echo make status - what is done, where the counters are
	@echo make web-up / web-down - optional - full WintrChess website on port 8080
	@echo make push m=message - commit everything, pull --rebase, push
	@echo make pull - git pull --rebase
	@echo Options: DATASET=path N=games BATCH=size K=top m=commit-message
setup:
ifeq ($(OS),Windows_NT)
	@echo On Windows run these by hand:  python -m venv .venv  then activate it  then  pip install -r requirements.txt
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

analyzer-logs:
	$(COMPOSE) logs -f analyzer-api

analyzer-health:
	$(PY) -m modules.approval.status --health

web-up:
	$(COMPOSE) up -d --build
	@echo WintrChess website: http://localhost:8080

web-down:
	$(COMPOSE) down

collect:
	$(PY) -m modules.approval.full_dataset_stats $(DATASET) --max-games $(N)

collect-migrate:
	$(PY) -m modules.approval.full_dataset_stats $(DATASET) --migrate-only

collect-retry:
	$(PY) -m modules.approval.full_dataset_stats $(DATASET) --max-games $(N) --retry-failed

select:
ifndef BATCH
	$(error Usage: make select BATCH=100 K=10)
endif
ifndef K
	$(error Usage: make select BATCH=100 K=10)
endif
	$(PY) -m modules.approval.select_top_games $(BATCH) $(K)

status:
	$(PY) -m modules.approval.status

pull:
	git pull --rebase

push:
	git add -A
	git diff --cached --quiet || git commit -m "$(m)"
	git pull --rebase
	git push
