"""YAML or JSON config, with environment overrides for secrets and the engine path."""

import json
import os
from pathlib import Path

DEFAULTS = {
    "approval_gate": False,
    "top_k": 1,
    "target_seconds": 20,
    "min_seconds": 15,
    "max_seconds": 42,
    "depth": 10,
    "analyzer": "auto",
    "stockfish": "stockfish",
    "library": "outputs/library",
    "videos": "outputs/videos",
    "state": "outputs/pipeline/state.json",
    "log": "outputs/pipeline/pipeline.log",
    "candidates": "outputs/pipeline/candidates.json",
    "lichess_delay": 1.0,
    "render": {"fps": 30, "with_audio": True, "pack": "auto"},
    "music": {"allow_synth": True},
    "sources": {"users": [], "game_ids": [], "dataset": "data/brilliants_no_stalemates.csv", "dataset_limit": 5},
}


def _merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(path: str | None = None) -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    if path:
        file = Path(path)
        if file.is_file():
            text = file.read_text(encoding="utf-8")
            if file.suffix.lower() in (".yaml", ".yml"):
                import yaml
                loaded = yaml.safe_load(text) or {}
            else:
                loaded = json.loads(text or "{}")
            cfg = _merge(cfg, loaded)
    if os.environ.get("STOCKFISH_PATH"):
        cfg["stockfish"] = os.environ["STOCKFISH_PATH"]
    if os.environ.get("AURA_ANALYZER"):
        cfg["analyzer"] = os.environ["AURA_ANALYZER"]
    return cfg
