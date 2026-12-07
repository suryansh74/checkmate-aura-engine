"""
Throwaway test commands - they print to the screen and store NOTHING.

    make test-top K=10          which games would be selected (ids only, no fetching)
    make test-fetch GAME=xxxx   fetch one game from Lichess and show it
    make test-analyze GAME=xxxx fetch + analyse one game, print the per-move CSV
"""

import csv
import io
import re
import sys
from collections import Counter

import chess.pgn

from modules.approval import full_dataset_stats as collector
from modules.approval import select_top_games as sel


def game_id(text: str) -> str:
    """Accepts a bare id or a lichess URL (https://lichess.org/AbCdEf12/black)."""
    text = text.strip().rstrip("/")
    seg = text.split("lichess.org/")[-1].split("/")[0].split("?")[0].split("#")[0]
    m = re.match(r"[A-Za-z0-9]{8}", seg)
    if not m:
        raise SystemExit(f"'{text}' does not look like a Lichess game id (8 letters/digits).")
    return m.group(0)


def cmd_top(k: int) -> int:
    ranked, total, excluded = sel.ranked_candidates()
    print(f"{total} analysed games in the CSV, {excluded} already accepted/rejected, {len(ranked)} available\n")
    print(f"{'#':>3}  {'dataset id':>10}  {'game id':<10} {'brilliants':>10} {'best score':>10} {'accuracy':>9}  link")
    for i, r in enumerate(ranked[:k], 1):
        print(f"{i:>3}  {r['id']:>10}  {r['game_id']:<10} {r['total_brilliants']:>10} "
              f"{r['highest_brilliant_score']:>10} {r['overall_accuracy']:>9}  https://lichess.org/{r['game_id']}")
    return 0


def cmd_fetch(raw: str) -> int:
    gid = game_id(raw)
    pgn = collector.fetch_pgn(gid)
    game = chess.pgn.read_game(io.StringIO(pgn))
    h = game.headers if game else {}
    plies = len(list(game.mainline_moves())) if game else 0
    print(f"Fetched {gid}  (not stored)\n")
    print(f"  White : {h.get('White', '?')} ({h.get('WhiteElo', '?')})")
    print(f"  Black : {h.get('Black', '?')} ({h.get('BlackElo', '?')})")
    print(f"  Result: {h.get('Result', '?')}   Date: {h.get('Date', '?')}   Time control: {h.get('TimeControl', '?')}")
    if h.get("Opening"):
        print(f"  Opening: {h['Opening']}")
    print(f"  Moves : {plies} plies ({(plies + 1) // 2} moves)\n")
    print(pgn.strip())
    return 0


def cmd_analyze(raw: str) -> int:
    gid = game_id(raw)
    pgn = collector.fetch_pgn(gid)
    text = collector.analyze_pgn_csv(pgn)
    sys.stdout.write(text if text.endswith("\n") else text + "\n")      # the per-move CSV (redirect with > file.csv)
    rows = list(csv.DictReader(io.StringIO(text)))
    if rows:
        print(f"\n--- {gid}: {len(rows)} plies, nothing stored ---", file=sys.stderr)
        for side in ("white", "black"):
            c = Counter(r["classification"] for r in rows if r["side"] == side)
            print(f"{side:>5}: " + ", ".join(f"{k} {v}" for k, v in c.most_common()), file=sys.stderr)
        print(f"accuracy: white {rows[0].get('white_accuracy')}  black {rows[0].get('black_accuracy')}  "
              f"overall {rows[0].get('overall_accuracy')}", file=sys.stderr)
    return 0


def main() -> int:
    if len(sys.argv) != 3 or sys.argv[1] not in ("top", "fetch", "analyze"):
        print(__doc__)
        return 2
    cmd, arg = sys.argv[1], sys.argv[2]
    try:
        if cmd == "top":
            return cmd_top(int(arg))
        return cmd_fetch(arg) if cmd == "fetch" else cmd_analyze(arg)
    except collector.GameFailed as e:
        print(f"Game problem: {e}")
    except collector.TransientError as e:
        print(f"Service problem: {e}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
