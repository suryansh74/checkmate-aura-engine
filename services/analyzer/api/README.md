# Analyzer API

POST /analyze
Body: { "pgn": "<full pgn string>" }

Returns:
{
  "moves": [
    { "ply": 1, "move_number": "1.", "san": "e4", "side": "white", "classification": "best", "fen": "..." },
    ...
  ],
  "total": 42
}

Currently a stub that labels every move "best".  
Replace the classifyPGN function with a call into wintrchess-lib + Stockfish for real classifications.
