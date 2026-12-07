# Approval modules: two independent commands

Run everything from the repo root. Works the same on Windows, Linux and macOS.

## Part 1 - grow the persistent stats CSV (run whenever you want more games)

    python -m modules.approval.full_dataset_stats data/brilliants_no_stalemates.csv --max-games 500

Dataset row -> fetch game from Lichess -> Analyzer API -> **one summary row** appended to
`outputs/approval/full_game_stats.csv` -> the game is thrown away (nothing else is stored).
Stop it any time (Ctrl+C, crash, reboot); the same command continues where it stopped.
Needs the analyzer service running (`localhost:3001`).

## Part 2 - pick the top games and analyse them move by move

    python -m modules.approval.select_top_games BATCH_SIZE TOP_K
    python -m modules.approval.select_top_games 100 10     # games 1-100 -> best 10
    python -m modules.approval.select_top_games 50 3       # games 101-150 -> best 3

Output in `outputs/selected/`: `<game_id>.pgn`, `<game_id>.csv` (every move with its type),
`selected_games.csv` (index), `counter.json` (where the next batch starts).
The counter only moves when the whole batch succeeded; re-running after an error is safe.
Options: `--allow-partial` (accept a smaller batch), `--from-id N` (ignore the counter).
