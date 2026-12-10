# Approval modules

Run everything from the repo root with `make` (same on Windows, Linux and macOS).

## Part 1 - grow the persistent stats CSV

    make collect N=500

Dataset row -> fetch game -> Analyzer API -> **one summary row** appended to
`outputs/approval/full_game_stats.csv` -> the game is thrown away. Stop any time and run it again:
it continues where it stopped. Needs the engine image: `make build` once.

Rows collected before the game-level columns existed: `make backfill N=2000` fills them (see the main README).

## Part 2 - best games, move by move

    make select K=10

Takes the best K games of the **whole** persistent CSV that are not accepted/rejected yet
(highest short_score, then most brilliants, then highest brilliant score, then accuracy; `RANKING=legacy` = old order), fetches each complete game, analyses
it and saves `outputs/selected/<game_id>.pgn` + `<game_id>.csv` (every move with its type).
Running it again without finishing the games returns the same games; once a game is accepted
(written by the future story step through `decisions.mark_accepted`) it is skipped for good.
Games Lichess permanently refuses are rejected automatically, with a reason.

## Test commands (print only, store nothing)

    make test-top K=10           # which games would be selected
    make test-fetch GAME=abcd1234    # fetch one game and show it (id or lichess URL)
    make test-analyze GAME=abcd1234  # fetch + analyse, prints the per-move CSV (> file.csv to keep it)
