# Analyzer API

Uses WintrChess's own `classify()` (from `wintrchess/shared`) + local Stockfish, so labels match the web view.

    POST /analyze            JSON {"pgn": "...", "depth": 14}   or raw PGN as text/plain
    POST /analyze?format=json   same, JSON response
    GET  /health

Returns `text/csv`. Columns: ply, move_number, side, san, uci, classification, wintrchess_label,
eval (White POV; `#N` = mate), best_move, accuracy, opening, fen.

classification: book, brilliant, great, best, excellent, good, inaccuracy, mistake, blunder, forced, risky
(wintrchess_label has the raw names: theory, critical, okay, ...)

    curl -X POST localhost:3001/analyze -H "Content-Type: application/json" \
         -d '{"pgn":"1. e4 e5 2. Nf3 Nc6","depth":14}' -o analysis.csv
