# Analyzer Service

This service uses the official WintrCat/wintrchess-lib for move classification.

## Setup
```bash
cd services/analyzer/wintrchess-lib
npm install
```

## Current status
The library is cloned. A full Python → Node bridge that feeds Stockfish evaluations into `classify()` still needs to be completed.

## Next steps
- Write a Node script that:
  1. Parses a PGN
  2. Runs Stockfish (or uses precomputed evals) for every position
  3. Builds ClassifyContext objects
  4. Calls `classify()` from wintrchess-lib
  5. Outputs JSON of classifications

The game fetcher (`modules/game_selector`) remains a separate service.
