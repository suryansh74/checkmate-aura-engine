"""
Pure WintrCat-style full classification (wintrcat-only branch)
Classifies every move: brilliant / best / excellent / good / inaccuracy / mistake / blunder / forced
Interactive HTML game viewer (step through full game)
Copy PGN button
"""

import json
import os
import csv
import time
from pathlib import Path
import chess
import chess.engine
import chess.pgn
import io
import math

try:
    from tqdm import tqdm
except ImportError:
    tqdm = None

GAMES_DIR = Path("outputs/games")
ANALYSIS_DIR = Path("outputs/analysis")
HTML_DIR = Path("outputs/html")
ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
HTML_DIR.mkdir(parents=True, exist_ok=True)
CSV_PATH = ANALYSIS_DIR / "classifications.csv"

STOCKFISH_PATH = os.environ.get("STOCKFISH_PATH", "stockfish")
DEPTH = 14

# WintrCat WPL thresholds (approximate)
WPL_THRESH = {
    "best": 0.01,
    "excellent": 0.035,
    "good": 0.07,
    "inaccuracy": 0.10,
    "mistake": 0.20,
    "blunder": 1.0,
}

PIECE_VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}

def cp_to_win_pct(cp):
    # Approximate WintrCat / Lichess sigmoid
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)

def get_engine():
    try:
        engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH)
        engine.configure({"Threads": 2, "Hash": 128})
        return engine
    except Exception as e:
        raise RuntimeError(f"Stockfish error: {e}")

def get_hanging(board, color):
    hanging = []
    for pt in [chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN]:
        for sq in board.pieces(pt, color):
            attackers = board.attackers(not color, sq)
            if not attackers:
                continue
            defenders = board.attackers(color, sq)
            piece_val = PIECE_VALUES[pt]
            min_att = min((PIECE_VALUES[board.piece_at(a).piece_type] for a in attackers if board.piece_at(a)), default=99)
            if len(attackers) > len(defenders) or min_att < piece_val:
                hanging.append((sq, board.piece_at(sq)))
    return hanging

def classify_move(board_before, move, engine):
    color = board_before.turn
    # Forced?
    if len(list(board_before.legal_moves)) == 1:
        return "forced", 0, 0

    # Eval before
    try:
        info_before = engine.analyse(board_before, chess.engine.Limit(depth=DEPTH))
        best_cp = info_before["score"].pov(color).score(mate_score=10000)
    except Exception:
        best_cp = 0

    board_after = board_before.copy()
    board_after.push(move)

    try:
        info_after = engine.analyse(board_after, chess.engine.Limit(depth=DEPTH))
        played_cp = info_after["score"].pov(not color).score(mate_score=10000)  # opponent's POV after our move
    except Exception:
        played_cp = 0

    # Win% loss from our perspective
    win_before = cp_to_win_pct(best_cp)
    win_after = cp_to_win_pct(-played_cp)  # flip
    wpl = max(0, (win_before - win_after) / 100)

    # Base classification by WPL
    classification = "blunder"
    for name, thresh in WPL_THRESH.items():
        if wpl < thresh:
            classification = name
            break

    # Brilliant only if best-level and hanging material increased
    if classification in ("best", "excellent") and wpl < 0.02:
        hanging_before = get_hanging(board_before, color)
        hanging_after = get_hanging(board_after, color)
        before_val = sum(PIECE_VALUES[p.piece_type] for _, p in hanging_before)
        after_val = sum(PIECE_VALUES[p.piece_type] for _, p in hanging_after)
        if after_val > before_val and after_val >= 2:
            classification = "brilliant"

    drop = after_val - before_val if 'after_val' in locals() else 0
    return classification, drop, wpl

def analyze_game(game_json_path, engine):
    with open(game_json_path) as f:
        data = json.load(f)
    game = chess.pgn.read_game(io.StringIO(data["pgn"]))
    board = game.board()
    moves = list(game.mainline_moves())
    full_pgn = data["pgn"]

    classified = []
    ply = 0
    temp = board.copy()
    for move in moves:
        ply += 1
        is_white = temp.turn == chess.WHITE
        classif, drop, wpl = classify_move(temp, move, engine)
        san = temp.san(move)
        classified.append({
            "ply": ply,
            "move_number": f"{(ply+1)//2}." if is_white else f"{(ply+1)//2}...",
            "san": san,
            "side": "white" if is_white else "black",
            "fen_before": temp.fen(),
            "classification": classif,
            "drop": drop,
            "wpl": round(wpl, 3),
        })
        temp.push(move)

    # Counts
    counts = {}
    for m in classified:
        counts[m["classification"]] = counts.get(m["classification"], 0) + 1

    analysis = {
        "id": data["id"],
        "site": data["site"],
        "white": data.get("white"),
        "black": data.get("black"),
        "moves": classified,
        "counts": counts,
        "pgn": full_pgn,
    }
    with open(ANALYSIS_DIR / f"{data['id']}.json", "w") as f:
        json.dump(analysis, f, indent=2)

    # CSV (one row per move)
    csv_exists = CSV_PATH.exists()
    with open(CSV_PATH, "a", newline="") as cf:
        fields = ["game_id", "ply", "move_number", "san", "side", "classification", "drop", "wpl"]
        writer = csv.DictWriter(cf, fieldnames=fields)
        if not csv_exists:
            writer.writeheader()
        for m in classified:
            writer.writerow({
                "game_id": data["id"],
                "ply": m["ply"],
                "move_number": m["move_number"],
                "san": m["san"],
                "side": m["side"],
                "classification": m["classification"],
                "drop": m["drop"],
                "wpl": m["wpl"],
            })

    # Interactive HTML viewer
    pgn_js = full_pgn.replace("\\", "\\\\").replace("`", "\\`").replace("\n", "\\n")
    moves_json = json.dumps(classified)
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{data['id']} Analysis</title>
<link rel="stylesheet" href="https://unpkg.com/@chrisoakman/chessboardjs@1.0.0/dist/chessboard-1.0.0.min.css">
<script src="https://code.jquery.com/jquery-3.6.0.min.js"></script>
<script src="https://unpkg.com/@chrisoakman/chessboardjs@1.0.0/dist/chessboard-1.0.0.min.js"></script>
<style>
body{{font-family:sans-serif;margin:20px}}
#board{{width:480px;float:left;margin-right:20px}}
.controls{{margin:10px 0}}
table{{border-collapse:collapse;width:100%;clear:both}}
td,th{{border:1px solid #ccc;padding:6px;text-align:left}}
.brilliant{{background:#1a73e8;color:white}}
.best{{background:#34a853;color:white}}
.excellent{{background:#0f9d58;color:white}}
.good{{background:#fbbc04}}
.inaccuracy{{background:#ff9800}}
.mistake{{background:#f44336;color:white}}
.blunder{{background:#b71c1c;color:white}}
.forced{{background:#9e9e9e;color:white}}
button{{margin:2px;padding:6px 12px}}
</style>
</head><body>
<h1>{data['id']}</h1>
<p><a href="{data['site']}" target="_blank">Lichess</a>
<button onclick="copyPGN()">Copy full PGN</button></p>
<p>White: {data.get('white')} &nbsp; Black: {data.get('black')}</p>
<div id="board"></div>
<div>
<div class="controls">
<button onclick="goStart()">|<</button>
<button onclick="goPrev()"><</button>
<button onclick="goNext()">></button>
<button onclick="goEnd()">>|</button>
</div>
<p id="info">Move 0</p>
</div>
<table id="movelist"><tr><th>#</th><th>Side</th><th>Move</th><th>Class</th><th>WPL</th><th></th></tr></table>
<script>
const moves = {moves_json};
let current = 0;
const board = Chessboard('board', {{
  position: 'start',
  pieceTheme: 'https://chessboardjs.com/img/chesspieces/wikipedia/{{piece}}.png'
}});

function update() {{
  if (current === 0) {{
    board.position('start');
    document.getElementById('info').innerText = 'Starting position';
  }} else {{
    const m = moves[current-1];
    board.position(m.fen_before);
    // advance one more for after-move view if wanted; for simplicity show before
    document.getElementById('info').innerText = m.move_number + ' ' + m.san + ' (' + m.classification + ')';
  }}
}}

function goStart() {{ current = 0; update(); }}
function goPrev() {{ if (current > 0) current--; update(); }}
function goNext() {{ if (current < moves.length) current++; update(); }}
function goEnd() {{ current = moves.length; update(); }}

// Build table
const table = document.getElementById('movelist');
moves.forEach((m, i) => {{
  const tr = document.createElement('tr');
  tr.className = m.classification;
  tr.innerHTML = `<td>${{m.move_number}}</td><td>${{m.side}}</td><td>${{m.san}}</td><td>${{m.classification}}</td><td>${{m.wpl}}</td><td><button onclick="current=${{i+1}};update()">go</button></td>`;
  table.appendChild(tr);
}});

function copyPGN() {{
  navigator.clipboard.writeText(`{pgn_js}`);
  alert('PGN copied');
}}
update();
</script>
</body></html>"""
    with open(HTML_DIR / f"{data['id']}.html", "w") as hf:
        hf.write(html)
    return analysis

def generate_overview(analyses):
    html = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Overview</title>
<style>body{font-family:sans-serif;margin:20px} table{border-collapse:collapse} td,th{border:1px solid #ccc;padding:8px}</style>
</head><body><h1>Games Overview</h1><table>
<tr><th>ID</th><th>White</th><th>Black</th><th>Brilliants</th><th>Link</th></tr>
"""
    for a in analyses:
        brills = a["counts"].get("brilliant", 0)
        html += f"""<tr><td><a href="{a['id']}.html">{a['id']}</a></td><td>{a['white']}</td><td>{a['black']}</td><td>{brills}</td><td><a href="{a['site']}" target="_blank">Lichess</a></td></tr>\n"""
    html += "</table></body></html>"
    with open(HTML_DIR / "index.html", "w") as f:
        f.write(html)

def analyze_all(max_games=10):
    if CSV_PATH.exists():
        CSV_PATH.unlink()
    game_files = list(GAMES_DIR.glob("*.json"))[:max_games]
    if not game_files:
        print("No games found")
        return
    print(f"Full classification of {len(game_files)} games...")
    start = time.time()
    engine = get_engine()
    analyses = []
    iterator = tqdm(game_files, desc="Analyzing") if tqdm else game_files
    for gf in iterator:
        try:
            analyses.append(analyze_game(gf, engine))
        except Exception as e:
            print(f"Failed {gf.name}: {e}")
    engine.quit()
    generate_overview(analyses)
    print(f"\nDone in {time.time()-start:.1f}s")
    print(f"Open {HTML_DIR / 'index.html'} and click a game for the full viewer")

if __name__ == "__main__":
    analyze_all(max_games=10)
