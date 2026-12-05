"""
WintrCat-style Analyzer (clean branch)
Based on hanging pieces + material sacrifice ideas from WintrCat.
No Grok-bot 4-rule mixing.
Outputs JSON + CSV + HTML with chessboard + Copy PGN button.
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

try:
    from tqdm import tqdm
except ImportError:
    tqdm = None

GAMES_DIR = Path("outputs/games")
ANALYSIS_DIR = Path("outputs/analysis")
HTML_DIR = Path("outputs/html")
ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
HTML_DIR.mkdir(parents=True, exist_ok=True)
CSV_PATH = ANALYSIS_DIR / "brilliants.csv"

STOCKFISH_PATH = os.environ.get("STOCKFISH_PATH", "stockfish")
DEPTH = 14

PIECE_VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}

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

def wintrcat_score(hanging_pieces, board_after):
    """Closer to WintrCat metric: material + ways to capture + cheaper attacker bonus."""
    score = 0
    for sq, piece in hanging_pieces:
        val = PIECE_VALUES[piece.piece_type]
        attackers = list(board_after.attackers(not piece.color, sq))
        score += val * 8
        score += len(attackers) * 6
        for a in attackers:
            att = board_after.piece_at(a)
            if att and PIECE_VALUES[att.piece_type] < val:
                score += 10
            if board_after.is_check() and board_after.piece_at(a) and board_after.is_attacked_by(not piece.color, sq):
                score += 5  # check bonus
    return score

def is_brilliant(board_before, move, engine):
    color = board_before.turn
    hanging_before = get_hanging(board_before, color)
    board_after = board_before.copy()
    board_after.push(move)
    hanging_after = get_hanging(board_after, color)

    if not hanging_after:
        return False, 0, 0

    before_val = sum(PIECE_VALUES[p.piece_type] for _, p in hanging_before)
    after_val = sum(PIECE_VALUES[p.piece_type] for _, p in hanging_after)
    if after_val <= before_val:
        return False, 0, 0

    # Confirm position stays reasonable
    try:
        info = engine.analyse(board_after, chess.engine.Limit(depth=DEPTH))
        pov = info["score"].pov(color)
        if pov.is_mate():
            if pov.mate() is not None and pov.mate() < 0:
                return False, 0, 0
        else:
            if pov.score(mate_score=10000) < -150:
                return False, 0, 0
    except Exception:
        return False, 0, 0

    drop = after_val - before_val
    score = wintrcat_score(hanging_after, board_after)
    return True, drop, score

def calculate_accuracy(engine, board, moves):
    white_loss = black_loss = 0
    white_moves = black_moves = 0
    temp = board.copy()
    for move in moves:
        is_white = temp.turn == chess.WHITE
        try:
            info = engine.analyse(temp, chess.engine.Limit(depth=12))
            best_cp = info["score"].pov(temp.turn).score(mate_score=10000)
            temp.push(move)
            info2 = engine.analyse(temp, chess.engine.Limit(depth=12))
            played_cp = info2["score"].pov(not temp.turn).score(mate_score=10000)
            loss = max(0, best_cp - played_cp)
            if is_white:
                white_loss += loss
                white_moves += 1
            else:
                black_loss += loss
                black_moves += 1
        except Exception:
            temp.push(move)
    def acc(loss, n):
        if n == 0: return 100.0
        return max(0, min(100, round(100 - (loss / n) / 10, 1)))
    w = acc(white_loss, white_moves)
    b = acc(black_loss, black_moves)
    return w, b, round((w + b) / 2, 1)

def ply_to_move_number(ply, is_white):
    n = (ply + 1) // 2
    return f"{n}." if is_white else f"{n}..."

def get_result_winner(pgn_text):
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    res = game.headers.get("Result", "*")
    if res == "1-0": return "white"
    if res == "0-1": return "black"
    return "draw"

def analyze_game(game_json_path, engine):
    with open(game_json_path) as f:
        data = json.load(f)
    game = chess.pgn.read_game(io.StringIO(data["pgn"]))
    board = game.board()
    moves = list(game.mainline_moves())
    winner = get_result_winner(data["pgn"])
    full_pgn = data["pgn"]

    w_acc, b_acc, o_acc = calculate_accuracy(engine, board, moves)

    key_moments = []
    ply = 0
    temp = board.copy()
    for move in moves:
        ply += 1
        is_white = temp.turn == chess.WHITE
        is_brill, drop, w_score = is_brilliant(temp, move, engine)
        if is_brill and w_score >= 30:  # filter low scores
            san = temp.san(move)
            key_moments.append({
                "ply": ply,
                "move_number": ply_to_move_number(ply, is_white),
                "san": san,
                "side": "white" if is_white else "black",
                "fen": temp.fen(),
                "drop": drop,
                "wintrcat_score": w_score,
            })
        temp.push(move)

    key_moments.sort(key=lambda x: x["ply"])
    white_b = sum(1 for m in key_moments if m["side"] == "white")
    black_b = sum(1 for m in key_moments if m["side"] == "black")

    more_side = "white" if white_b > black_b else ("black" if black_b > white_b else "equal")
    if more_side == "equal" or winner == "draw":
        result_flag = "neutral"
    elif more_side == winner:
        result_flag = "pass"
    else:
        result_flag = "fail"

    analysis = {
        "id": data["id"],
        "site": data["site"],
        "white": data.get("white"),
        "black": data.get("black"),
        "result": winner,
        "result_flag": result_flag,
        "white_accuracy": w_acc,
        "black_accuracy": b_acc,
        "overall_accuracy": o_acc,
        "total_brilliants": len(key_moments),
        "white_brilliants": white_b,
        "black_brilliants": black_b,
        "key_moments": key_moments,
        "pgn": full_pgn,
    }
    with open(ANALYSIS_DIR / f"{data['id']}.json", "w") as f:
        json.dump(analysis, f, indent=2)

    # CSV
    csv_exists = CSV_PATH.exists()
    with open(CSV_PATH, "a", newline="") as cf:
        fields = ["game_id", "white", "black", "result", "result_flag", "move_number", "ply", "san", "side",
                  "drop", "wintrcat_score", "white_accuracy", "black_accuracy", "overall_accuracy"]
        writer = csv.DictWriter(cf, fieldnames=fields)
        if not csv_exists:
            writer.writeheader()
        for m in key_moments:
            writer.writerow({
                "game_id": data["id"], "white": data.get("white",""), "black": data.get("black",""),
                "result": winner, "result_flag": result_flag,
                "move_number": m["move_number"], "ply": m["ply"], "san": m["san"], "side": m["side"],
                "drop": m["drop"], "wintrcat_score": m["wintrcat_score"],
                "white_accuracy": w_acc, "black_accuracy": b_acc, "overall_accuracy": o_acc,
            })

    # HTML with Copy PGN
    pgn_escaped = full_pgn.replace("\\", "\\\\").replace("`", "\\`").replace("$", "\\$")
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{data['id']}</title>
<link rel="stylesheet" href="https://unpkg.com/@chrisoakman/chessboardjs@1.0.0/dist/chessboard-1.0.0.min.css">
<script src="https://code.jquery.com/jquery-3.6.0.min.js"></script>
<script src="https://unpkg.com/@chrisoakman/chessboardjs@1.0.0/dist/chessboard-1.0.0.min.js"></script>
<style>body{{font-family:sans-serif;margin:20px}} #board{{width:400px;margin:20px 0}} table{{border-collapse:collapse}} td,th{{border:1px solid #ccc;padding:6px}} .pass{{color:green}} .fail{{color:red}} button{{margin:4px}}</style>
</head><body>
<h1>{data['id']} <span class="{result_flag}">[{result_flag.upper()}]</span></h1>
<p><a href="{data['site']}" target="_blank">Open on Lichess</a>
<button onclick="copyPGN()">Copy full PGN</button></p>
<p>White: {data.get('white')} ({w_acc}%) &nbsp; Black: {data.get('black')} ({b_acc}%) &nbsp; Overall: {o_acc}% &nbsp; Result: {winner}</p>
<p>Brilliants: {len(key_moments)} (W:{white_b} B:{black_b})</p>
<div id="board"></div>
<p id="move-info">Click a move</p>
<table><tr><th>Move</th><th>Side</th><th>SAN</th><th>Drop</th><th>WintrCat Score</th><th></th></tr>
"""
    for m in key_moments:
        fen_js = m["fen"].replace("'", "\\'")
        html += f"""<tr><td>{m['move_number']}</td><td>{m['side']}</td><td>{m['san']}</td><td>{m['drop']}</td><td>{m['wintrcat_score']}</td>
<td><button onclick="showPos('{fen_js}', '{m['move_number']} {m['san']}')">view</button></td></tr>\n"""
    html += f"""</table>
<p><a href="index.html">Back to overview</a></p>
<script>
var board = Chessboard('board', {{position: 'start', pieceTheme: 'https://chessboardjs.com/img/chesspieces/wikipedia/{{piece}}.png'}});
function showPos(fen, label) {{
  board.position(fen);
  document.getElementById('move-info').innerText = label;
}}
function copyPGN() {{
  navigator.clipboard.writeText(`{pgn_escaped}`);
  alert('PGN copied!');
}}
</script>
</body></html>"""
    with open(HTML_DIR / f"{data['id']}.html", "w") as hf:
        hf.write(html)
    return analysis

def generate_overview(analyses):
    html = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Overview</title>
<style>body{font-family:sans-serif;margin:20px} table{border-collapse:collapse;width:100%} td,th{border:1px solid #ccc;padding:8px} .pass{color:green} .fail{color:red}</style>
</head><body><h1>Games Overview (WintrCat-style)</h1><table>
<tr><th>ID</th><th>White</th><th>Black</th><th>W Acc</th><th>B Acc</th><th>Overall</th><th>Brills W/B</th><th>Result</th><th>Flag</th><th></th></tr>
"""
    for a in analyses:
        html += f"""<tr><td><a href="{a['id']}.html">{a['id']}</a></td><td>{a['white']}</td><td>{a['black']}</td>
<td>{a['white_accuracy']}</td><td>{a['black_accuracy']}</td><td>{a['overall_accuracy']}</td>
<td>{a['white_brilliants']}/{a['black_brilliants']}</td><td>{a['result']}</td>
<td class="{a['result_flag']}">{a['result_flag']}</td>
<td><a href="{a['site']}" target="_blank">Lichess</a></td></tr>\n"""
    html += "</table></body></html>"
    with open(HTML_DIR / "index.html", "w") as f:
        f.write(html)

def analyze_all(max_games=10):
    if CSV_PATH.exists():
        CSV_PATH.unlink()
    game_files = list(GAMES_DIR.glob("*.json"))[:max_games]
    if not game_files:
        print("No games")
        return
    print(f"Analyzing {len(game_files)} games (WintrCat-style only)...")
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
    print(f"Open {HTML_DIR / 'index.html'}")
    print(f"CSV: {CSV_PATH}")

if __name__ == "__main__":
    analyze_all(max_games=10)
