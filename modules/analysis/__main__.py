"""Command line:

    python -m modules.analysis analyze game.pgn [--csv out.csv] [--json out.json] [--scan-depth 13]
                                              [--verify-depth 22] [--threads 1] [--hash 256] [--no-cache]
    python -m modules.analysis version          # which Stockfish is used, and is it the pinned 17.1?

Runs fully offline: python-chess + local Stockfish. No API key, no LLM, no network.
"""

import argparse
import json
import sys
from pathlib import Path

from modules.analysis.analyze import analyze_pgn, to_csv
from modules.analysis.config import AnalysisConfig
from modules.analysis.engine import EngineError, find_stockfish, probe_version


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m modules.analysis")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyze", help="analyse one PGN file (first game in the file)")
    a.add_argument("pgn")
    a.add_argument("--csv", help="write the per-move CSV here")
    a.add_argument("--json", help="write the full JSON result here")
    a.add_argument("--scan-depth", type=int)
    a.add_argument("--verify-depth", type=int)
    a.add_argument("--threads", type=int)
    a.add_argument("--hash", type=int)
    a.add_argument("--no-cache", action="store_true")
    sub.add_parser("version", help="show the Stockfish binary and version")
    args = ap.parse_args(argv)

    try:
        if args.cmd == "version":
            path = find_stockfish()
            v = probe_version(path)
            print(f"{path}: {v}")
            return 0 if v.startswith("Stockfish 17.1") else 1
        cfg = AnalysisConfig()
        if args.scan_depth: cfg.scan_depth = args.scan_depth
        if args.verify_depth: cfg.verify_depth = args.verify_depth
        if args.threads: cfg.threads = args.threads
        if args.hash: cfg.hash_mb = args.hash
        if args.no_cache: cfg.cache_path = ""
        res = analyze_pgn(Path(args.pgn).read_text(encoding="utf-8"), cfg)
    except EngineError as e:
        print(f"Engine problem: {e}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"PGN problem: {e}", file=sys.stderr)
        return 2

    h = res["headers"]
    print(f"{h.get('White', '?')} - {h.get('Black', '?')}  {res['result']}   engine: {res['engine']}  "
          f"(scan d{cfg.scan_depth}, verify d{cfg.verify_depth}, threads {cfg.threads}, hash {cfg.hash_mb} MB)")
    print(f"accuracy  white {res['accuracy']['white']}  black {res['accuracy']['black']}  overall {res['accuracy']['overall']}")
    if res["brilliants"]:
        for b in res["brilliants"]:
            extra = " only move" if b["only_move"] else ""
            print(f"  BRILLIANT {b['label']:<12} {b['kind']:<8} eval {b['eval']:<6} ({b['source']}){extra}")
    else:
        print("  no brilliant moves")
    t = res["timing_s"]
    print(f"time: scan {t['scan']} s, verify {t['verify']} s, total {t['total']} s, engine searches {res['engine_searches']}")
    if args.csv:
        Path(args.csv).write_text(to_csv(res), encoding="utf-8")
        print("CSV:", args.csv)
    if args.json:
        Path(args.json).write_text(json.dumps(res, indent=1), encoding="utf-8")
        print("JSON:", args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
