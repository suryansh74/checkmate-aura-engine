"""Fetch public Lichess games. Sends a User-Agent, which the API requires."""

import csv
import io
import os

import chess.pgn
import requests

from modules.approval.full_dataset_stats import fetch_pgn

UA = "checkmate-aura-engine (local chess shorts; educational)"


def headers(token: str | None = None) -> dict:
    h = {"User-Agent": UA, "Accept": "application/x-chess-pgn"}
    tok = token if token is not None else os.environ.get("LICHESS_TOKEN", "")
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return h


def game_id_from_pgn(pgn: str) -> str:
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None:
        raise ValueError("PGN has no game")
    site = game.headers.get("Site", "")
    gid = site.rstrip("/").split("/")[-1]
    if not gid:
        raise ValueError("PGN has no Site header")
    return gid


def export_game(game_id: str) -> str:
    return fetch_pgn(game_id)


def user_games(username: str, max_games: int = 5, perf: str = "", token: str | None = None) -> list[str]:
    params = {"max": max_games, "moves": "true", "clocks": "false", "evals": "false", "opening": "true",
              "rated": "true", "pgnInJson": "false"}
    if perf:
        params["perfType"] = perf
    resp = requests.get(f"https://lichess.org/api/games/user/{username}", params=params,
                        headers=headers(token), timeout=90)
    if resp.status_code == 404:
        raise ValueError(f"Lichess user not found: {username}")
    resp.raise_for_status()
    out, buf = [], io.StringIO(resp.text)
    while True:
        game = chess.pgn.read_game(buf)
        if game is None:
            break
        sink = io.StringIO()
        print(game, file=sink, end="\n")
        out.append(sink.getvalue())
    return out


def dataset_game_ids(path: str, limit: int, scan_rows: int = 250000) -> list[str]:
    """First `limit` unique Lichess ids from a Kaggle-style CSV (`site` or `game_id` column)."""
    seen, out = set(), []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader):
            if i >= scan_rows or len(out) >= limit:
                break
            raw = (row.get("site") or row.get("game_id") or "").strip()
            gid = raw.rstrip("/").split("/")[-1]
            if gid and gid not in seen:
                seen.add(gid)
                out.append(gid)
    return out
