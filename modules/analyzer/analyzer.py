"""
LEGACY - kept for its HTML report. New work should use the analysis core:
    python -m modules.analysis analyze game.pgn
Engine lookup, Threads/Hash and accuracy now come from modules.analysis (Stockfish 17.1, win% accuracy).

Module 2: Analyzer (stricter + dual scoring)
- Real material drop >= 2 after recapture sequence
- Must be near-best (gap <= 30 cp) AND keep advantage (>= +30 cp)
- WintrCat-style score (material * capture ways + cheaper attacker bonus)
- Both sides
- Accuracy + Pass/Fail
- HTML with chessboard
- CSV + JSON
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

from modules.analysis.accuracy import game_accuracy, move_accuracy, win_loss
from modules.analysis.config import AnalysisConfig
from modules.analysis.engine import find_stockfish, score_cp

_CFG = AnalysisConfig()
STOCKFISH_PATH = os.environ.get("STOCKFISH_PATH") or find_stockfish()
DEPTH = _CFG.verify_depth
GAP_CP = 30
MIN_ADV_CP = 30
MIN_DROP = 2

PIECE_VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}

def get_engine():
    try:
        engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH)
        engine.configure({"Threads": _CFG.threads, "Hash": _CFG.hash_mb})
        return engine
    except Exception as e:
        raise RuntimeError(f"Stockfish error: {e}")

def material(board, color):
    s = 0
    for p in board.piece_map().values():
        v = PIECE_VALUES[p.piece_type]
        s += v if p.color == color else -v
    return s

def is_real_sacrifice(board, move, color):
    before = material(board, color)
    dest = move.to_square
    captured = board.piece_at(dest)
    our = board.piece_at(move.from_square)
    our_val = PIECE_VALUES[our.piece_type] if our else 0
    cap_val = PIECE_VALUES[captured.piece_type] if captured else 0

    b1 = board.copy()
    b1.push(move)
    after = material(b1, color)

    recs = [m for m in b1.legal_moves if m.to_square == dest]
    drop = before - after
    if recs:
        worst = drop
        for rec in recs:
            b2 = b1.copy()
            b2.push(rec)
            d = before - material(b2, color)
            if d > worst:
                worst = d
        drop = worst

    # Require clear down-capture or significant hanging increase
    down_capture = bool(captured) and our_val >= cap_val + MIN_DROP
    if drop < MIN_DROP and not down_capture:
        return False, 0
    if drop < MIN_DROP:
        return False, 0
    return True, drop

def wintrcat_score(board_after, color, drop):
    """WintrCat-inspired: material sacrificed + number of ways + cheaper attacker bonus."""
    score = drop * 10
    hanging = []
    for pt in [chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN]:
        for sq in board_after.pieces(pt, color):
            attackers = list(board_after.attackers(not color, sq))
            if attackers:
                hanging.append((sq, board_after.piece_at(sq), attackers))
    for sq, piece, attackers in hanging:
        val = PIECE_VALUES[piece.piece_type]
        score += len(attackers) * 8
        for a in attackers:
            att = board_after.piece_at(a)
            if att and PIECE_VALUES[att.piece_type] < val:
                score += 12
    return score

def analyse_best_gap(engine, board, played):
    try:
        info = engine.analyse(board, chess.engine.Limit(depth=DEPTH), multipv=2)
        if not isinstance(info, list):
            info = [info]
        best_score = info[0]["score"].pov(board.turn)
        best_cp = best_score.score(mate_score=10000) if not best_score.is_mate() else (10000 if best_score.mate() > 0 else -10000)
        played_info = engine.analyse(board, chess.engine.Limit(depth=DEPTH), root_moves=[played])
        if isinstance(played_info, list):
            played_info = played_info[0]
        played_score = played_info["score"].pov(board.turn)
        played_cp = played_score.score(mate_score=10000) if not played_score.is_mate() else (10000 if played_score.mate() > 0 else -10000)
        gap = best_cp - played_cp
        return gap <= GAP_CP, played_cp, best_cp
    except Exception:
        return False, 0, 0

def calculate_accuracy(engine, board, moves):
    """Win-percentage accuracy (same formula as modules.analysis.accuracy); mates are clamped."""
    accs = {chess.WHITE: [], chess.BLACK: []}
    temp = board.copy()
    for move in moves:
        mover = temp.turn
        info = engine.analyse(temp, chess.engine.Limit(depth=_CFG.scan_depth), game=object())
        best_cp = score_cp(info["score"], mover)
        temp.push(move)
        if temp.is_checkmate():
            played_cp = 10000
        elif temp.is_game_over():
            played_cp = 0
        else:
            info2 = engine.analyse(temp, chess.engine.Limit(depth=_CFG.scan_depth), game=object())
            played_cp = score_cp(info2["score"], mover)
        accs[mover].append(move_accuracy(win_loss(best_cp, played_cp)))
    w = game_accuracy(accs[chess.WHITE]) or 100.0
    b = game_accuracy(accs[chess.BLACK]) or 100.0
    return w, b, game_accuracy(accs[chess.WHITE] + accs[chess.BLACK]) or 100.0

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

    w_acc, b_acc, o_acc = calculate_accuracy(engine, board, moves)

    key_moments = []
    ply = 0
    temp = board.copy()
    for move in moves:
        ply += 1
        is_white = temp.turn == chess.WHITE
        color = temp.turn
        is_sac, drop = is_real_sacrifice(temp, move, color)
        if is_sac:
            near_best, played_cp, best_cp = analyse_best_gap(engine, temp, move)
            keeps_adv = played_cp >= MIN_ADV_CP
            if near_best and keeps_adv:
                board_after = temp.copy()
                board_after.push(move)
                w_score = wintrcat_score(board_after, color, drop)
                san = temp.san(move)
                key_moments.append({
                    "ply": ply,
                    "move_number": ply_to_move_number(ply, is_white),
                    "san": san,
                    "side": "white" if is_white else "black",
                    "fen": temp.fen(),
                    "drop": drop,
                    "wintrcat_score": w_score,
                    "played_cp": played_cp,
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

    # HTML with board
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{data['id']}</title>
<link rel="stylesheet" href="https://unpkg.com/@chrisoakman/chessboardjs@1.0.0/dist/chessboard-1.0.0.min.css">
<script src="https://code.jquery.com/jquery-3.6.0.min.js"></script>
<script src="https://unpkg.com/@chrisoakman/chessboardjs@1.0.0/dist/chessboard-1.0.0.min.js"></script>
<style>body{{font-family:sans-serif;margin:20px}} #board{{width:400px;margin:20px 0}} table{{border-collapse:collapse}} td,th{{border:1px solid #ccc;padding:6px}} .pass{{color:green}} .fail{{color:red}}</style>
</head><body>
<h1>{data['id']} <span class="{result_flag}">[{result_flag.upper()}]</span></h1>
<p><a href="{data['site']}" target="_blank">Open on Lichess</a></p>
<p>White: {data.get('white')} ({w_acc}%) &nbsp; Black: {data.get('black')} ({b_acc}%) &nbsp; Overall: {o_acc}% &nbsp; Result: {winner}</p>
<p>True Brilliants: {len(key_moments)} (W:{white_b} B:{black_b})</p>
<div id="board"></div>
<p id="move-info">Click a move</p>
<table><tr><th>Move</th><th>Side</th><th>SAN</th><th>Drop</th><th>WintrCat Score</th><th></th></tr>
"""
    for m in key_moments:
        fen_js = m["fen"].replace("'", "\\'")
        html += f"""<tr><td>{m['move_number']}</td><td>{m['side']}</td><td>{m['san']}</td><td>{m['drop']}</td><td>{m['wintrcat_score']}</td>
<td><button onclick="showPos('{fen_js}', '{m['move_number']} {m['san']}')">view</button></td></tr>\n"""
    html += """</table>
<p><a href="index.html">Back to overview</a></p>
<script>
var board = Chessboard('board', {position: 'start', pieceTheme: 'https://chessboardjs.com/img/chesspieces/wikipedia/{piece}.png'});
function showPos(fen, label) {
  board.position(fen);
  document.getElementById('move-info').innerText = label;
}
</script>
</body></html>"""
    with open(HTML_DIR / f"{data['id']}.html", "w") as hf:
        hf.write(html)
    return analysis

def generate_overview(analyses):
    html = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Overview</title>
<style>body{font-family:sans-serif;margin:20px} table{border-collapse:collapse;width:100%} td,th{border:1px solid #ccc;padding:8px} .pass{color:green} .fail{color:red}</style>
</head><body><h1>Games Overview</h1><table>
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
    print(f"Analyzing {len(game_files)} games with dual-score stricter rules...")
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
