"""
PART 1 - grow the persistent overall-stats CSV.

  dataset row -> fetch game from Lichess -> Analyzer -> ONE summary row appended -> game thrown away

Nothing but that one row per game is saved (no PGN, no per-move analysis is kept).
Output: outputs/approval/full_game_stats.csv

- Games get a stable `id` = their position in the dataset (first appearance of each game).
  Do not re-order the dataset file between runs.
- The dataset is sorted best-first and holds millions of games: each run analyses the next --max-games
  games (default 2000) that are not in the CSV yet. Stop it any way you like (Ctrl+C, crash, reboot):
  run the same command again and it carries on from where it stopped, appending to the same CSV.
- highest/avg brilliant score come from the dataset's own `score` column (grouped per game).
- Games that Lichess/Analyzer permanently reject (404, bad PGN) are saved as analysis_status=failed
  and skipped; use --retry-failed to try them again.
- If Lichess/Analyzer is unreachable or rate-limits too long, the run stops cleanly (nothing marked failed).

Usage:
  python -m modules.approval.full_dataset_stats data/brilliants_no_stalemates.csv [--max-games N] [--retry-failed]
  python -m modules.approval.full_dataset_stats data/brilliants_no_stalemates.csv --migrate-only
  python -m modules.approval.full_dataset_stats --backfill --max-games 2000   (fills the game-level columns of old rows)
"""

import argparse
import csv
import json
import os
import time
from pathlib import Path
from io import StringIO

import pandas as pd
import requests

from modules.approval import stats_store as store

ANALYZER_URL = os.environ.get("ANALYZER_URL", "http://localhost:3001/analyze")
# local (default): python-chess + Stockfish 17.1 in this process (modules.analysis), no Docker/Mongo/API.
# api: the old WintrChess Node API (make analyzer-up). Its CSV has WintrChess labels only (no aura_* columns).
ANALYZER_MODE = os.environ.get("ANALYZER_MODE", "local").strip().lower()
_LOCAL_ENGINE = None
LICHESS_EXPORT = "https://lichess.org/game/export/{game_id}?evals=0&clocks=0"
LICHESS_DELAY = float(os.environ.get("LICHESS_DELAY", "0.3"))


class TransientError(Exception):
    """Service unreachable / rate-limited: stop the run, do not mark the game failed."""


class GameFailed(Exception):
    """Permanent problem with this game (404, invalid PGN)."""


def _request(method: str, url: str, *, retries: int = 5, **kwargs) -> requests.Response:
    for attempt in range(retries):
        try:
            resp = requests.request(method, url, **kwargs)
        except (requests.ConnectionError, requests.Timeout) as e:
            raise TransientError(f"{url} unreachable: {e}")
        if resp.status_code == 429 or resp.status_code >= 500:
            wait = float(resp.headers.get("Retry-After", 60 if "lichess" in url else 5 * (attempt + 1)))
            print(f"  {resp.status_code} from {url.split('/')[2]}, waiting {wait:.0f}s ({attempt + 1}/{retries})")
            time.sleep(wait)
            continue
        if resp.status_code in (400, 404):
            raise GameFailed(f"{resp.status_code} {resp.text[:120]!r}")
        resp.raise_for_status()
        return resp
    raise TransientError(f"{url} kept failing, giving up for now")


def fetch_pgn(game_id: str) -> str:
    return _request("GET", LICHESS_EXPORT.format(game_id=game_id), timeout=20).text


def _local_engine():
    """One Stockfish process for the whole run (started on first use, closed at exit)."""
    global _LOCAL_ENGINE
    if _LOCAL_ENGINE is None:
        import atexit
        from modules.analysis.config import AnalysisConfig
        from modules.analysis.engine import Engine
        cfg = AnalysisConfig()
        _LOCAL_ENGINE = (cfg, Engine(threads=cfg.threads, hash_mb=cfg.hash_mb, require_version=cfg.require_version,
                                     cache_path=cfg.cache_path))
        atexit.register(_LOCAL_ENGINE[1].close)
    return _LOCAL_ENGINE


def analyze_pgn_csv(pgn: str) -> str:
    """PGN in, per-move CSV text out. ANALYZER_MODE=local (default) or api."""
    if ANALYZER_MODE == "api":
        return _request("POST", ANALYZER_URL, json={"pgn": pgn}, timeout=600).text
    from modules.analysis.analyze import analyze_pgn as _analyze, to_csv
    cfg, eng = _local_engine()
    try:
        return to_csv(_analyze(pgn, cfg, eng))
    except ValueError as e:
        raise GameFailed(str(e))


def analyze_pgn(pgn: str) -> pd.DataFrame:
    df = pd.read_csv(StringIO(analyze_pgn_csv(pgn)))
    if df.empty:
        raise GameFailed("analyzer returned no moves")
    return df


def build_stats(df: pd.DataFrame, pgn: str = "") -> dict:
    """One CSV row of stats from the per-move analysis (+ the PGN headers for the game-level fields)."""
    import io
    import chess.pgn
    from modules.analysis import game_stats
    game = chess.pgn.read_game(io.StringIO(pgn)) if pgn else None
    base = _basic_stats(df)
    base.update(game_stats.summarize(df.fillna("").to_dict("records"), dict(game.headers) if game else {},
                                     verify_depth=_verify_depth()))
    return base


def _verify_depth():
    if ANALYZER_MODE == "api":
        return ""
    from modules.analysis.config import AnalysisConfig
    return AnalysisConfig().verify_depth


def _basic_stats(df: pd.DataFrame) -> dict:
    brilliants = df[df["classification"].astype(str).str.lower() == "brilliant"]

    def first(col):
        return df[col].iloc[0] if col in df.columns else ""

    return {
        "total_brilliants": len(brilliants),
        "white_brilliants": int((brilliants["side"] == "white").sum()),
        "black_brilliants": int((brilliants["side"] == "black").sum()),
        "total_moves": len(df),
        "white_accuracy": first("white_accuracy"),
        "black_accuracy": first("black_accuracy"),
        "overall_accuracy": first("overall_accuracy"),
    }


def _game_id(site: str) -> str:
    return site.rstrip("/").split("/")[-1]


# --------------------------------------------------------------------------------------
# Dataset index.  The dataset can have tens of millions of games and is sorted by score
# (best first), so we never index all of it: we index a WINDOW = the first K unique games
# (K grows in blocks of BLOCK).  Result is cached on disk; later runs are instant.
# --------------------------------------------------------------------------------------
BLOCK = 50_000          # window grows in steps of this many games
CAP = 2_000_000         # never index more than this many games
DEFAULT_BATCH = 2_000   # games analysed per run unless --max-games is given
CHUNK_ROWS = 500_000
INDEX_VERSION = 2


def _fingerprint(dataset: Path) -> dict:
    st = dataset.stat()
    return {"version": INDEX_VERSION, "path": str(dataset.resolve()), "size": st.st_size, "mtime_ns": st.st_mtime_ns}


def _cache_paths():
    folder = store.STATS_PATH.parent
    return folder / "dataset_index.csv", folder / "dataset_index.json"


def _read_cache(fp: dict):
    cache_csv, cache_meta = _cache_paths()
    if not (cache_csv.exists() and cache_meta.exists()):
        return None
    try:
        meta = json.loads(cache_meta.read_text())
        if {k: meta.get(k) for k in fp} != fp:
            return None
        with open(cache_csv, newline="", encoding="utf-8") as f:
            games = [{"id": int(r["id"]), "game_id": r["game_id"],
                      "highest": float(r["highest"]), "avg": float(r["avg"])} for r in csv.DictReader(f)]
        return games, bool(meta.get("complete"))
    except Exception:
        return None


def _write_cache(fp: dict, games: list[dict], complete: bool) -> None:
    cache_csv, cache_meta = _cache_paths()
    cache_csv.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_csv.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "game_id", "highest", "avg"])
        w.writerows((g["id"], g["game_id"], g["highest"], g["avg"]) for g in games)
    os.replace(tmp, cache_csv)
    cache_meta.write_text(json.dumps({**fp, "count": len(games), "complete": complete}))


def _first_games(dataset: Path, limit: int):
    """Pass 1: the first `limit` unique games in file order. Cheap: stops reading early."""
    first_site: dict[str, str] = {}
    complete = True
    for chunk in pd.read_csv(dataset, usecols=["site"], chunksize=CHUNK_ROWS, dtype={"site": "string"}):
        for site in chunk["site"].dropna().drop_duplicates():
            gid = _game_id(site)
            if gid not in first_site:
                first_site[gid] = site
                if len(first_site) >= limit:
                    return first_site, False
    return first_site, complete


def _score_stats(dataset: Path, wanted_sites: set[str]) -> dict[str, list]:
    """Pass 2: exact max/mean score for the wanted games. Memory stays tiny (only wanted games kept)."""
    agg: dict[str, list] = {}
    rows_read, started = 0, time.time()
    for chunk in pd.read_csv(dataset, usecols=["site", "score"], chunksize=CHUNK_ROWS, dtype={"site": "string"}):
        rows_read += len(chunk)
        chunk = chunk[chunk["site"].isin(wanted_sites)].copy()
        if len(chunk):
            chunk["score"] = pd.to_numeric(chunk["score"], errors="coerce").fillna(0)
            part = chunk.groupby("site", sort=False)["score"].agg(["max", "sum", "count"])
            for site, mx, sm, ct in zip(part.index, part["max"], part["sum"], part["count"]):
                cur = agg.get(site)
                if cur is None:
                    agg[site] = [float(mx), float(sm), int(ct)]
                else:
                    cur[0] = max(cur[0], float(mx)); cur[1] += float(sm); cur[2] += int(ct)
        print(f"  scanned {rows_read:,} rows ({time.time() - started:.0f}s)", flush=True)
    return agg


def load_games(dataset_path: str, upto: int = BLOCK) -> tuple[list[dict], bool]:
    """
    First `upto` (rounded up to BLOCK) unique games of the dataset, in dataset order, with exact score stats.
    Returns (games, complete) - `complete` means the dataset has no more games than listed.
    """
    dataset = Path(dataset_path)
    fp = _fingerprint(dataset)
    cached = _read_cache(fp)
    if cached and (cached[1] or len(cached[0]) >= upto):
        print(f"Dataset index loaded from cache ({len(cached[0]):,} games)")
        return cached

    limit = min(-(-upto // BLOCK) * BLOCK, CAP)
    started = time.time()
    print(f"Building dataset index for the first {limit:,} games (one-time per block, cached afterwards) ...")
    first_site, complete = _first_games(dataset, limit)
    stats = _score_stats(dataset, set(first_site.values()))
    games = []
    for gid, site in first_site.items():
        mx, sm, ct = stats.get(site, [0.0, 0.0, 1])
        games.append({"id": len(games) + 1, "game_id": gid, "highest": mx, "avg": round(sm / ct, 2)})
    _write_cache(fp, games, complete)
    print(f"Index ready: {len(games):,} games in {time.time() - started:.0f}s")
    return games, complete


def find_games(dataset_path: str, wanted: set[str]) -> tuple[list[dict], bool]:
    """Smallest window (growing x4) that contains all `wanted` game ids, or the cap."""
    upto = BLOCK
    while True:
        games, complete = load_games(dataset_path, upto)
        have = {g["game_id"] for g in games}
        if wanted <= have or complete or len(games) >= CAP:
            return games, complete
        upto = min(max(upto, len(games)) * 4, CAP)


def backfill(max_games: int = DEFAULT_BATCH) -> None:
    """Fill the game-level columns (short_score, sacrifices, ...) of rows analysed before they existed.
    Re-fetches each game and re-analyses it (engine results are cached, so it is much faster than the first run)."""
    if store.ensure_header():
        print("CSV header upgraded to the new columns (original saved as .bak)")
    with store.locked():
        rows = store.load()
    todo = [r for r in rows if r.get("analysis_status") == store.ANALYSIS_OK and not r.get("short_score")][:max_games]
    print(f"{len(todo)} rows without game-level fields (of {len(rows)} rows); filling up to {max_games}")
    ok = failed = 0
    try:
        for n, r in enumerate(todo, 1):
            gid = r["game_id"]
            print(f"[{n}/{len(todo)}] id={r.get('id')} {gid}", flush=True)
            try:
                pgn = fetch_pgn(gid)
                stats = build_stats(analyze_pgn(pgn), pgn)
            except GameFailed as e:
                print(f"  skipped: {e}")
                failed += 1
                continue
            store.update_row(gid, stats)
            ok += 1
            print(f"  short_score {stats['short_score']}")
            time.sleep(LICHESS_DELAY)
    except TransientError as e:
        print(f"\nStopped: {e}\nProgress is saved - run the same command again to continue.")
        return
    except KeyboardInterrupt:
        print("\nInterrupted. Progress is saved - run the same command again to continue.")
        return
    left = len(todo) - ok - failed
    print(f"\nBackfilled {ok}, skipped {failed}" + (f", {left} not reached" if left else "") + ". Run again for more rows if any remain.")


def run(dataset_path: str, max_games: int | None = DEFAULT_BATCH, retry_failed: bool = False,
        migrate_only: bool = False, backfill_old: bool = False) -> None:
    max_games = max_games or DEFAULT_BATCH
    if backfill_old:
        return backfill(max_games)
    done = store.done_game_ids()
    games, complete = find_games(dataset_path, done) if done else load_games(dataset_path, BLOCK)
    print(f"Dataset window: {len(games):,} games indexed" + ("" if complete else " (the dataset has more)"))

    summary = store.migrate({g["game_id"]: g for g in games})
    if summary["rows"]:
        print(f"Existing CSV: {summary['rows']} rows | ids filled {summary['ids_filled']} | "
              f"scores filled {summary['scores_filled']} | not found in index {summary['not_in_dataset']}"
              + (" (original saved as .bak)" if summary["changed"] else ""))
    if migrate_only:
        return
    if retry_failed:
        print(f"Re-queued {store.delete_failed()} failed games")
        done = store.done_game_ids()

    pos = {g["game_id"]: g["id"] for g in games}
    furthest = max((pos[d] for d in done if d in pos), default=0)
    need = furthest + max_games + 200
    if len(games) < need and not complete:
        games, complete = load_games(dataset_path, need)
    todo = [g for g in games if g["game_id"] not in done][:max_games]
    print(f"Analysing {len(todo)} games" + (f" (ids {todo[0]['id']}..{todo[-1]['id']})" if todo else ""))

    saved = failed = 0
    try:
        for n, g in enumerate(todo, 1):
            print(f"[{n}/{len(todo)}] id={g['id']} {g['game_id']}")
            row = {"id": g["id"], "game_id": g["game_id"],
                   "highest_brilliant_score": g["highest"], "avg_brilliant_score": g["avg"]}
            try:
                pgn = fetch_pgn(g["game_id"])
                stats = build_stats(analyze_pgn(pgn), pgn)
                row.update(stats, analysis_status=store.ANALYSIS_OK)
                print(f"  {stats['total_brilliants']} brilliants, overall accuracy {stats['overall_accuracy']}, "
                      f"short_score {stats['short_score']}")
                saved += 1
            except GameFailed as e:
                print(f"  failed (saved as failed): {e}")
                row.update(analysis_status=store.ANALYSIS_FAILED)
                failed += 1
            store.append_row(row)  # flushed to disk right now
            time.sleep(LICHESS_DELAY)
    except TransientError as e:
        print(f"\nStopped: {e}\nProgress is saved - run the same command again to continue.")
        return
    except KeyboardInterrupt:
        print("\nInterrupted. Progress is saved - run the same command again to continue.")
        return
    print(f"\nFinished. saved={saved} failed={failed} next id={store.next_id()}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", nargs="?", default="data/brilliants_no_stalemates.csv")
    ap.add_argument("--max-games", type=int, default=DEFAULT_BATCH,
                    help=f"new games to analyse in this run (default {DEFAULT_BATCH}; the dataset is huge)")
    ap.add_argument("--retry-failed", action="store_true")
    ap.add_argument("--migrate-only", action="store_true",
                    help="upgrade an existing CSV (ids, story columns, dataset scores) and exit")
    ap.add_argument("--backfill", action="store_true",
                    help="fill the new game-level columns (short_score, sacrifices, ...) of already analysed rows")
    args = ap.parse_args()
    run(args.dataset, args.max_games, args.retry_failed, args.migrate_only, args.backfill)
