"""Puzzles from the Lichess puzzle database (CC0, https://database.lichess.org/#puzzles).

The full database (~300 MB .zst) is downloaded once to outputs/cache/. Each filter setting builds a small
"pool" CSV next to it, so later runs start in a second. Selection is deterministic: puzzles are ordered by
sha256(seed:id), and ids in outputs/puzzles/used.json are skipped.
"""

import csv
import hashlib
import io
import json
import time
import urllib.request
from dataclasses import dataclass, field, asdict
from pathlib import Path

import chess

from modules.shorts.common import ROOT

DB_URL = "https://database.lichess.org/lichess_db_puzzle.csv.zst"
CACHE = ROOT / "outputs" / "cache"
DB_FILE = CACHE / "lichess_db_puzzle.csv.zst"
LEDGER = ROOT / "outputs" / "puzzles" / "used.json"

# "attractive" themes: a puzzle needs at least one of these ...
DEFAULT_THEMES = ["mateIn2", "mateIn3", "mateIn4", "mateIn5", "sacrifice", "smotheredMate", "doubleCheck",
                  "attraction", "deflection"]
# ... and none of these (slow endgames and "only equalise" puzzles make dull Shorts)
DEFAULT_EXCLUDE = ["pawnEndgame", "equality", "rookEndgame", "knightEndgame", "bishopEndgame"]


@dataclass
class Filter:
    min_rating: int = 1800
    max_rating: int = 2600
    themes: list[str] = field(default_factory=lambda: list(DEFAULT_THEMES))   # any of these
    exclude: list[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDE))  # none of these
    min_moves: int = 3          # solution length in plies (after the opponent's set-up move)
    min_popularity: int = 80    # Lichess up/down vote score, -100..100
    min_plays: int = 1000

    def key(self) -> str:
        return hashlib.sha1(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()[:10]


@dataclass
class Puzzle:
    id: str
    fen: str                    # position shown in the video (solver to move)
    solution: list[str]         # UCI, solver first
    rating: int | None = None
    themes: list[str] = field(default_factory=list)
    plays: int | None = None
    popularity: int | None = None
    url: str = ""
    game_url: str = ""
    source: str = "lichess"

    @property
    def side(self) -> str:
        return "white" if chess.Board(self.fen).turn == chess.WHITE else "black"


def download_db(dest: Path = DB_FILE) -> Path:
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    print(f"Downloading the Lichess puzzle database (CC0, ~300 MB, once) -> {dest}")
    t0 = time.time()
    with urllib.request.urlopen(DB_URL, timeout=120) as r, open(part, "wb") as out:
        total = int(r.headers.get("Content-Length") or 0)
        done, last = 0, 0.0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if time.time() - last > 5:
                last = time.time()
                pct = f" {100 * done / total:.0f}%" if total else ""
                print(f"  {done >> 20} MB{pct}", flush=True)
    part.rename(dest)
    print(f"  done in {time.time() - t0:.0f} s")
    return dest


def _rows(path: Path):
    if path.suffix == ".zst":
        import zstandard
        with open(path, "rb") as fh:
            reader = zstandard.ZstdDecompressor().stream_reader(fh)
            yield from csv.DictReader(io.TextIOWrapper(reader, encoding="utf-8"))
    else:
        with open(path, newline="", encoding="utf-8") as fh:
            yield from csv.DictReader(fh)


def _keep(row: dict, flt: Filter) -> bool:
    try:
        rating = int(row["Rating"])
        if not flt.min_rating <= rating <= flt.max_rating:
            return False
        if int(row.get("Popularity") or 0) < flt.min_popularity or int(row.get("NbPlays") or 0) < flt.min_plays:
            return False
    except (KeyError, ValueError):
        return False
    if len(row["Moves"].split()) - 1 < flt.min_moves:
        return False
    themes = set(row.get("Themes", "").split())
    if themes & set(flt.exclude):
        return False
    return not flt.themes or bool(themes & set(flt.themes))


def pool(flt: Filter, csv_path: Path | None = None) -> list[dict]:
    """Rows of the Lichess CSV format that pass the filter (cached per filter + source file)."""
    src = Path(csv_path) if csv_path else download_db()
    stamp = hashlib.sha1(f"{src.resolve()}:{src.stat().st_size}".encode()).hexdigest()[:8]
    cache = CACHE / f"puzzle_pool_{flt.key()}_{stamp}.csv"
    if cache.exists():
        with open(cache, newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))
    print(f"Filtering {src.name} (rating {flt.min_rating}-{flt.max_rating}, themes {','.join(flt.themes) or 'any'}, "
          f">= {flt.min_moves} plies) - once per filter setting...")
    t0 = time.time()
    keep, cols = [], None
    for row in _rows(src):
        cols = cols or list(row.keys())
        if _keep(row, flt):
            keep.append(row)
    cache.parent.mkdir(parents=True, exist_ok=True)
    with open(cache, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols or ["PuzzleId", "FEN", "Moves", "Rating", "Themes"])
        w.writeheader()
        w.writerows(keep)
    print(f"  {len(keep)} puzzles in the pool ({time.time() - t0:.0f} s) -> {cache.name}")
    return keep


def from_row(row: dict) -> Puzzle:
    """Lichess rows start one ply early: FEN is before the opponent's move, Moves[0] is that move."""
    board = chess.Board(row["FEN"])
    moves = row["Moves"].split()
    board.push(chess.Move.from_uci(moves[0]))
    pid = row["PuzzleId"]
    return Puzzle(id=pid, fen=board.fen(), solution=moves[1:], rating=int(row["Rating"]),
                  themes=row.get("Themes", "").split(), plays=int(row.get("NbPlays") or 0),
                  popularity=int(row.get("Popularity") or 0), url=f"https://lichess.org/training/{pid}",
                  game_url=row.get("GameUrl", ""))


def custom(fen: str, solution: str) -> Puzzle:
    """--fen/--solution: FEN of the position to show (solver to move); solution in SAN or UCI, space separated."""
    board = chess.Board(fen)
    ucis = []
    for tok in solution.replace(",", " ").split():
        tok = tok.strip()
        if not tok or tok.rstrip(".").isdigit():
            continue
        tok = tok.split(".")[-1] if "." in tok else tok
        try:
            mv = chess.Move.from_uci(tok)
            if mv not in board.legal_moves:
                raise ValueError
        except ValueError:
            mv = board.parse_san(tok)
        ucis.append(mv.uci())
        board.push(mv)
    if not ucis:
        raise ValueError("empty --solution")
    pid = "custom_" + hashlib.sha1(f"{fen}|{' '.join(ucis)}".encode()).hexdigest()[:8]
    return Puzzle(id=pid, fen=chess.Board(fen).fen(), solution=ucis, source="custom")


def order(rows: list[dict], seed: str) -> list[dict]:
    return sorted(rows, key=lambda r: hashlib.sha256(f"{seed}:{r['PuzzleId']}".encode()).hexdigest())


def load_ledger(path: Path = LEDGER) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def mark_used(pid: str, info: dict, path: Path = LEDGER) -> None:
    led = load_ledger(path)
    led[pid] = info
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(led, indent=1, ensure_ascii=False), encoding="utf-8")
