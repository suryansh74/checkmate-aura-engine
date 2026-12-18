"""On-disk library: one folder per game, safe to resume after a crash."""

import csv
import io
import json
import os
from pathlib import Path

FIELDS = ["ply", "move_number", "side", "san", "uci", "classification", "wintrchess_label", "eval", "best_move",
          "move_accuracy", "opening", "fen", "white_accuracy", "black_accuracy", "overall_accuracy"]


def root_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def game_dir(root: Path, game_id: str) -> Path:
    return root / game_id


def has_analysis(root: Path, game_id: str) -> bool:
    return (game_dir(root, game_id) / "analysis.csv").is_file()


def is_failed(root: Path, game_id: str) -> bool:
    d = game_dir(root, game_id)
    return (d / "failed.json").is_file() and not (d / "analysis.csv").is_file()


def _atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def save_game(root: Path, game_id: str, pgn: str, rows: list[dict], headers: dict, summary: dict) -> Path:
    d = game_dir(root, game_id)
    d.mkdir(parents=True, exist_ok=True)
    _atomic(d / "game.pgn", pgn if pgn.endswith("\n") else pgn + "\n")
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: row.get(k, "") for k in FIELDS})
    _atomic(d / "analysis.csv", buf.getvalue())
    meta = {"game_id": game_id, "headers": headers, "summary": summary}
    _atomic(d / "meta.json", json.dumps(meta, indent=2))
    failed = d / "failed.json"
    if failed.exists():
        failed.unlink()
    return d


def mark_failed(root: Path, game_id: str, reason: str) -> None:
    d = game_dir(root, game_id)
    d.mkdir(parents=True, exist_ok=True)
    _atomic(d / "failed.json", json.dumps({"game_id": game_id, "reason": reason}))


def save_score(root: Path, game_id: str, score: dict) -> None:
    d = game_dir(root, game_id)
    meta_path = d / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {"game_id": game_id}
    meta["score"] = score
    _atomic(meta_path, json.dumps(meta, indent=2))


def load_rows(root: Path, game_id: str) -> list[dict]:
    with open(game_dir(root, game_id) / "analysis.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_meta(root: Path, game_id: str) -> dict:
    return json.loads((game_dir(root, game_id) / "meta.json").read_text(encoding="utf-8"))


def load_pgn(root: Path, game_id: str) -> str:
    return (game_dir(root, game_id) / "game.pgn").read_text(encoding="utf-8")


def list_ids(root: Path) -> list[str]:
    if not root.exists():
        return []
    return sorted(p.name for p in root.iterdir() if (p / "analysis.csv").is_file())
