# Analyzer service

Two things live here:

* **`api/`** - the analyzer API used by the pipeline (WintrChess's classifier + local Stockfish). Start it with `make analyzer-up`
  (port 3001, reachable from this machine only). Needs the WintrChess source: run `make wintrchess` once.
* **the full WintrChess website** (optional, http://localhost:8080 plus MongoDB) - `docker compose up --build` in this folder.

```bash
make wintrchess        # once, from the repo root (never use `rm -rf wintrchess`: it deletes the tracked Dockerfile.local)
make analyzer-up       # analyzer API only
make analyzer-down     # stops everything started from this compose file
```
All ports are published on 127.0.0.1 only: the API and MongoDB have no authentication.
