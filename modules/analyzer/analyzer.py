"""
Module 2: Analyzer (improved WintrCat-style)
- Tighter brilliant detection (real sacrifices only, both sides)
- Accuracy calculation (White / Black / Overall)
- JSON + CSV + simple local HTML frontend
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

PIECE_VALUES = {
    chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3,
    chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0,
}

def get_engine():
    try:
        engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH)
        engine.configure({"Threads": 2, "Hash": 128})
        return engine
    except Exception as e:
        raise RuntimeError(f"Could not start Stockfish at '{STOCKFISH_PATH}'. Error: {e}")

def get_hanging_pieces(board: chess.Board, color: chess.Color):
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

def is_real_sacrifice(board_before, move, board_after, color):
    """Stricter: must lose net material that is not immediately equal-traded."""
    hanging_before = get_hanging_pieces(board_before, color)
    hanging_after = get_hanging_pieces(board_after, color)
    before_val = sum(PIECE_VALUES[p.piece_type] for _, p in hanging_before)
    after_val = sum(PIECE_VALUES[p.piece_type] for _, p in hanging_after)
    if after_val <= before_val:
        return False, 0, []
    # Ignore pure equal trades (e.g. Bxf3 gxf3)
    captured = board_before.piece_at(move.to_square)
    if captured and PIECE_VALUES[captured.piece_type] >= PIECE_VALUES[board_before.piece_at(move.from_square).piece_type]:
        # Equal or better capture, not a sacrifice
        if after_val - before_val < 3:  # only small extra hanging
            return False, 0, []
    # Ignore simple checks with no real hanging material increase
    if board_after.is_check() and (after_val - before_val) < 3:
        return False, 0, []
    score = (after_val - before_val) * 15 + len(hanging_after) * 10
    return True, score, hanging_after

def calculate_accuracy(engine, board, moves, depth=12):
    """Simple accuracy based on centipawn loss vs best move."""
    white_loss = 0
    black_loss = 0
    white_moves = 0
    black_moves = 0
    temp = board.copy()
    for move in moves:
        is_white = temp.turn == chess.WHITE
        try:
            info = engine.analyse(temp, chess.engine.Limit(depth=depth))
            best_score = info["score"].pov(temp.turn).score(mate_score=10000)
            temp.push(move)
            info2 = engine.analyse(temp, chess.engine.Limit(depth=depth))
            played_score = info2["score"].pov(not temp.turn).score(mate_score=10000)
            loss = max(0, best_score - played_score)
            if is_white:
                white_loss += loss
                white_moves += 1
            else:
                black_loss += loss
                black_moves += 1
        except Exception:
            temp.push(move)
    def acc(loss, moves):
        if moves == 0:
            return 100.0
        avg = loss / moves
        return max(0, min(100, 100 - avg / 10))  # rough scale
    w_acc = acc(white_loss, white_moves)
    b_acc = acc(black_loss, black_moves)
    overall = (w_acc + b_acc) / 2
    return round(w_acc, 1), round(b_acc, 1), round(overall, 1)

def ply_to_move_number(ply, is_white):
    n = (ply + 1) // 2
    return f"{n}." if is_white else f"{n}..."

def analyze_game(game_json_path, engine, depth=10):
    with open(game_json_path) as f:
        data = json.load(f)
    game = chess.pgn.read_game(io.StringIO(data["pgn"]))
    board = game.board()
    moves = list(game.mainline_moves())

    # Accuracy
    w_acc, b_acc, o_acc = calculate_accuracy(engine, board, moves, depth=depth)

    key_moments = []
    ply = 0
    temp = board.copy()
    for move in moves:
        ply += 1
        is_white = temp.turn == chess.WHITE
        is_brill, b_score, hanging = is_real_sacrifice(temp, move, temp.copy().push(move) or temp, temp.turn)
        # recompute properly
        board_after = temp.copy()
        board_after.push(move)
        is_brill, b_score, hanging = is_real_sacrifice(temp, move, board_after, temp.turn)
        if is_brill and b_score >= 20:  # minimum score
            san = temp.san(move)
            key_moments.append({
                "ply": ply,
                "move_number": ply_to_move_number(ply, is_white),
                "san": san,
                "side": "white" if is_white else "black",
                "fen": temp.fen(),
                "brilliancy_score": b_score,
                "hanging_count": len(hanging),
            })
        temp.push(move)

    key_moments.sort(key=lambda x: x["ply"])
    white_b = sum(1 for m in key_moments if m["side"] == "white")
    black_b = sum(1 for m in key_moments if m["side"] == "black")

    analysis = {
        "id": data["id"],
        "site": data["site"],
        "white": data.get("white"),
        "black": data.get("black"),
        "white_accuracy": w_acc,
        "black_accuracy": b_acc,
        "overall_accuracy": o_acc,
        "total_brilliants": len(key_moments),
        "white_brilliants": white_b,
        "black_brilliants": black_b,
        "key_moments": key_moments,
        "original_brilliant": data.get("brilliant_san"),
    }
    out_json = ANALYSIS_DIR / f"{data['id']}.json"
    with open(out_json, "w") as f:
        json.dump(analysis, f, indent=2)

    # CSV append
    csv_exists = CSV_PATH.exists()
    with open(CSV_PATH, "a", newline="") as cf:
        fields = ["game_id", "white", "black", "move_number", "ply", "san", "side",
                  "brilliancy_score", "hanging_count", "white_accuracy", "black_accuracy", "overall_accuracy"]
        writer = csv.DictWriter(cf, fieldnames=fields)
        if not csv_exists:
            writer.writeheader()
        for m in key_moments:
            writer.writerow({
                "game_id": data["id"],
                "white": data.get("white", ""),
                "black": data.get("black", ""),
                "move_number": m["move_number"],
                "ply": m["ply"],
                "san": m["san"],
                "side": m["side"],
                "brilliancy_score": m["brilliancy_score"],
                "hanging_count": m["hanging_count"],
                "white_accuracy": w_acc,
                "black_accuracy": b_acc,
                "overall_accuracy": o_acc,
            })

    # Simple HTML page for this game
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{data['id']}</title>
<style>body{{font-family:sans-serif;margin:20px}} table{{border-collapse:collapse}} td,th{{border:1px solid #ccc;padding:6px}} .white{{color:#333}} .black{{color:#000;background:#eee}}</style>
</head><body>
<h1>{data['id']}</h1>
<p><a href="{data['site']}" target="_blank">Open on Lichess</a></p>
<p>White: {data.get('white')} ({w_acc}%) &nbsp; Black: {data.get('black')} ({b_acc}%) &nbsp; Overall: {o_acc}%</p>
<p>Brilliants: {len(key_moments)} (W:{white_b} B:{black_b})</p>
<table><tr><th>Move</th><th>Side</th><th>SAN</th><th>Score</th><th>FEN</th></tr>
"""
    for m in key_moments:
        html += f"<tr class='{m['side']}'><td>{m['move_number']}</td><td>{m['side']}</td><td>{m['san']}</td><td>{m['brilliancy_score']}</td><td><a href='https://lichess.org/analysis/{m['fen'].replace(' ','_')}' target='_blank'>view</a></td></tr>\n"
    html += "</table><p><a href='index.html'>Back to overview</a></p></body></html>"
    with open(HTML_DIR / f"{data['id']}.html", "w") as hf:
        hf.write(html)

    return analysis

def generate_overview(all_analyses):
    html = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Brilliant Games Overview</title>
<style>body{font-family:sans-serif;margin:20px} table{border-collapse:collapse;width:100%} td,th{border:1px solid #ccc;padding:8px;text-align:left}</style>
</head><body><h1>Games Overview</h1><table>
<tr><th>Game ID</th><th>White</th><th>Black</th><th>W Acc</th><th>B Acc</th><th>Overall</th><th>Brilliants (W/B)</th><th>Link</th></tr>
"""
    for a in all_analyses:
        html += f"<tr><td><a href='{a['id']}.html'>{a['id']}</a></td><td>{a['white']}</td><td>{a['black']}</td><td>{a['white_accuracy']}</td><td>{a['black_accuracy']}</td><td>{a['overall_accuracy']}</td><td>{a['total_brilliants']} ({a['white_brilliants']}/{a['black_brilliants']})</td><td><a href='{a['site']}' target='_blank'>Lichess</a></td></tr>\n"
    html += "</table></body></html>"
    with open(HTML_DIR / "index.html", "w") as f:
        f.write(html)

def analyze_all(max_games=10, depth=10):
    if CSV_PATH.exists():
        CSV_PATH.unlink()
    game_files = list(GAMES_DIR.glob("*.json"))[:max_games]
    if not game_files:
        print("No games found")
        return
    print(f"Analyzing {len(game_files)} games...")
    start = time.time()
    engine = get_engine()
    analyses = []
    iterator = tqdm(game_files, desc="Analyzing") if tqdm else game_files
    for gf in iterator:
        try:
            analyses.append(analyze_game(gf, engine, depth))
        except Exception as e:
            print(f"Failed {gf.name}: {e}")
    engine.quit()
    generate_overview(analyses)
    print(f"\nDone in {time.time()-start:.1f}s")
    print(f"CSV: {CSV_PATH}")
    print(f"HTML overview: {HTML_DIR / 'index.html'}")
    print(f"Open the HTML files in a browser for review.")

if __name__ == "__main__":
    analyze_all(max_games=10, depth=10)
