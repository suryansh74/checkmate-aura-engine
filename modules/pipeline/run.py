"""One command for the whole Short.

    python -m modules.pipeline.run demo
    python -m modules.pipeline.run auto --config config/pipeline.yaml
    python -m modules.pipeline.run auto --gate
    python -m modules.pipeline.run auto --approve rUaAugU8
"""

import argparse
import csv
import io
import json
import logging
import os
import time
from pathlib import Path

import chess.pgn

from modules.pipeline.config import load_config
from modules.video import hooks

log = logging.getLogger("aura.pipeline")


def _setup_log(path: str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    log.setLevel(logging.INFO)
    log.handlers.clear()
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    file_handler = logging.FileHandler(path, encoding="utf-8")
    file_handler.setFormatter(fmt)
    stream = logging.StreamHandler()
    stream.setFormatter(fmt)
    log.addHandler(file_handler)
    log.addHandler(stream)
    log.propagate = False


def _atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _load_state(path: str) -> dict:
    file = Path(path)
    if file.is_file():
        return json.loads(file.read_text(encoding="utf-8"))
    return {"rendered": {}, "failed": {}}


def _headers_of(pgn: str) -> dict:
    game = chess.pgn.read_game(io.StringIO(pgn))
    return {k: str(v) for k, v in game.headers.items()} if game else {}


def analyze(pgn: str, cfg: dict):
    """WintrChess API when it answers, otherwise local Stockfish."""
    mode = cfg.get("analyzer", "auto")
    if mode in ("auto", "api"):
        try:
            import requests
            url = os.environ.get("ANALYZER_URL", "http://localhost:3001/analyze")
            health = url.rsplit("/", 1)[0] + "/health"
            response = requests.get(health, timeout=1.5)
            if response.ok:
                from modules.approval.full_dataset_stats import analyze_pgn_csv
                rows = list(csv.DictReader(io.StringIO(analyze_pgn_csv(pgn))))
                if not rows:
                    raise RuntimeError("analyzer returned no moves")
                headers = _headers_of(pgn)
                brilliants = [r for r in rows if str(r.get("classification", "")).lower() == "brilliant"]
                summary = {
                    "classifier": "wintrchess",
                    "total_moves": len(rows),
                    "total_brilliants": len(brilliants),
                    "white_brilliants": sum(1 for r in brilliants if r.get("side") == "white"),
                    "black_brilliants": sum(1 for r in brilliants if r.get("side") == "black"),
                    "overall_accuracy": rows[0].get("overall_accuracy", ""),
                    "white_accuracy": rows[0].get("white_accuracy", ""),
                    "black_accuracy": rows[0].get("black_accuracy", ""),
                }
                log.info("analyzed with the WintrChess API")
                return rows, headers, summary
            raise RuntimeError(f"health {response.status_code}")
        except Exception as e:
            if mode == "api":
                raise
            log.info("WintrChess API not used (%s); local Stockfish instead", e)
    from modules.analysis.local_engine import analyze_pgn
    depth = int(cfg.get("depth", 10))

    def progress(i, n):
        if i == 1 or i == n or i % 10 == 0:
            log.info("stockfish %s/%s", i, n)

    return analyze_pgn(pgn, depth=depth, stockfish=cfg.get("stockfish"), on_progress=progress)


def ingest(pgn: str, cfg: dict, retry: bool = False) -> str | None:
    from modules.data import library
    from modules.data.lichess_source import game_id_from_pgn
    root = library.root_dir(cfg["library"])
    try:
        gid = game_id_from_pgn(pgn)
    except Exception as e:
        log.error("could not read a game id: %s", e)
        return None
    if library.has_analysis(root, gid):
        log.info("already analyzed %s", gid)
        return gid
    if library.is_failed(root, gid) and not retry:
        log.info("skipping failed game %s (pass --retry-failed to try again)", gid)
        return None
    try:
        rows, headers, summary = analyze(pgn, cfg)
        library.save_game(root, gid, pgn, rows, headers, summary)
        log.info("saved %s  moves=%s brilliants=%s", gid, summary.get("total_moves"), summary.get("total_brilliants"))
        return gid
    except Exception as e:
        library.mark_failed(root, gid, f"{type(e).__name__}: {e}")
        log.error("failed %s: %s", gid, e)
        return None


def collect(cfg: dict, retry: bool = False) -> int:
    import time as _time
    from modules.data.lichess_source import dataset_game_ids, export_game, user_games
    sources = cfg.get("sources") or {}
    found = 0
    for user in sources.get("users") or []:
        name = user.get("name") or user.get("username")
        if not name:
            continue
        log.info("lichess user %s", name)
        try:
            games = user_games(name, int(user.get("max_games", 5)), user.get("perf", ""))
        except Exception as e:
            log.error("user %s: %s", name, e)
            continue
        for pgn in games:
            if ingest(pgn, cfg, retry=retry):
                found += 1
        _time.sleep(float(cfg.get("lichess_delay", 1.0)))
    for gid in sources.get("game_ids") or []:
        log.info("lichess game %s", gid)
        try:
            if ingest(export_game(str(gid)), cfg, retry=retry):
                found += 1
        except Exception as e:
            log.error("game %s: %s", gid, e)
        _time.sleep(float(cfg.get("lichess_delay", 1.0)))
    dataset = sources.get("dataset") or ""
    if dataset and Path(dataset).is_file():
        limit = int(sources.get("dataset_limit", 5))
        log.info("dataset %s (first %s games)", dataset, limit)
        for gid in dataset_game_ids(dataset, limit):
            try:
                if ingest(export_game(gid), cfg, retry=retry):
                    found += 1
            except Exception as e:
                log.error("dataset game %s: %s", gid, e)
            _time.sleep(float(cfg.get("lichess_delay", 1.0)))
    elif dataset:
        log.info("no dataset at %s; skipping that source", dataset)
    log.info("collect done, %s games ready in %s", found, cfg["library"])
    return found


def score_library(cfg: dict) -> list[dict]:
    from modules.data import library
    from modules.edit.score import score_game
    root = library.root_dir(cfg["library"])
    ranked = []
    for gid in library.list_ids(root):
        rows = library.load_rows(root, gid)
        meta = library.load_meta(root, gid)
        headers = meta.get("headers") or {}
        scored = score_game(rows, headers)
        library.save_score(root, gid, scored)
        ranked.append({"game_id": gid, "edit_score": scored["edit_score"], "climax_ply": scored["climax_ply"],
                       "reasons": scored["reasons"], "white": headers.get("White", ""), "black": headers.get("Black", ""),
                       "brilliants": scored["components"].get("brilliants", 0)})
    ranked.sort(key=lambda item: -item["edit_score"])
    _atomic(Path(cfg["candidates"]), json.dumps({"candidates": ranked}, indent=2))
    for row in ranked[:10]:
        log.info("score %6.1f  %s  %s", row["edit_score"], row["game_id"], ", ".join(row["reasons"][:4]))
    log.info("wrote %s (%s games)", cfg["candidates"], len(ranked))
    return ranked


def render_game(gid: str, cfg: dict, *, force: bool = False, pack: str | None = None, music: str | None = None,
                out_dir: Path | None = None) -> dict | None:
    from modules.data import library
    from modules.edit.decide import decide
    from modules.publish.youtube import YouTubeUploader
    from modules.video import registry
    from modules.video import scene as scene_builder
    from modules.video import render_browser
    root = library.root_dir(cfg["library"])
    state = _load_state(cfg["state"])
    previous = (state.get("rendered") or {}).get(gid) or {}
    if previous.get("path") and Path(previous["path"]).is_file() and not force and out_dir is None:
        log.info("already rendered %s -> %s", gid, previous["path"])
        return previous
    if not library.has_analysis(root, gid):
        log.error("no analysis for %s", gid)
        return None
    problem = render_browser.available()
    if problem:
        raise RuntimeError(problem)
    rows = library.load_rows(root, gid)
    meta = library.load_meta(root, gid)
    headers = meta.get("headers") or {}
    pgn = library.load_pgn(root, gid)
    reg = registry.load()
    pack_cfg = pack or (cfg.get("render") or {}).get("pack") or "auto"
    decision = decide(
        rows, headers, gid, reg, pgn,
        target=float(cfg.get("target_seconds", 20)),
        min_s=float(cfg.get("min_seconds", 15)),
        max_s=float(cfg.get("max_seconds", 42)),
        allow_synth=bool((cfg.get("music") or {}).get("allow_synth", True)),
        pack=None if pack_cfg in ("", "auto", None) else pack_cfg,
        music=music,
        fps=int((cfg.get("render") or {}).get("fps", 30)),
    )
    for warning in decision["warnings"]:
        log.warning("%s: %s", gid, warning)
    built = scene_builder.build(rows, headers, gid, decision["cfg"], reg)
    for warning in built["warnings"]:
        log.warning("%s: %s", gid, warning)
    folder = out_dir or (Path(cfg["videos"]) / gid)
    folder.mkdir(parents=True, exist_ok=True)
    video = folder / "short.mp4"
    scene = built["scene"]
    log.info("rendering %s  %.1fs  %s frames  pack=%s  music=%s",
             gid, scene["duration"], int(round(scene["duration"] * scene["fps"])),
             decision["cfg"]["pack"], decision["cfg"]["music"])

    def progress(i, n):
        if i == 1 or i == n or i % max(1, n // 10) == 0:
            log.info("frame %s/%s", i, n)

    with_audio = bool((cfg.get("render") or {}).get("with_audio", True))
    info = render_browser.render(scene, str(video), with_audio=with_audio, on_progress=progress)
    metadata = dict(decision["metadata"])
    metadata.update({
        "made": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "video": str(video),
        "duration": scene["duration"],
        "fps": scene["fps"],
        "width": scene["w"],
        "height": scene["h"],
        "climax_t": scene["climax_t"],
        "pack": decision["cfg"]["pack"],
        "config": decision["cfg"],
        "plan": built["plan"],
        "warnings": decision["warnings"] + built["warnings"],
        "render_seconds": info["seconds"],
        "audio": info.get("audio"),
        "upload": YouTubeUploader().dry_run(str(video), metadata),
    })
    _atomic(folder / "metadata.json", json.dumps(metadata, indent=2))
    _atomic(folder / "scene.json", json.dumps(scene, indent=2))
    state.setdefault("rendered", {})[gid] = {"path": str(video), "at": metadata["made"], "score": decision["score"]["edit_score"]}
    _atomic(Path(cfg["state"]), json.dumps(state, indent=2))
    log.info("wrote %s (%ss encode+capture)", video, info["seconds"])
    return {"path": str(video), "metadata": str(folder / "metadata.json"), "duration": scene["duration"],
            "audio": info.get("audio"), "title": metadata["title"]}


def run_auto(cfg: dict, *, gate: bool, approve: list[str], top: int | None, force: bool, skip_collect: bool,
             retry: bool) -> int:
    if not skip_collect:
        collect(cfg, retry=retry)
    ranked = score_library(cfg)
    if not ranked and not approve:
        log.error("library is empty. Add sources in config/pipeline.yaml or run: python -m modules.pipeline.run demo")
        return 1
    if gate and not approve:
        log.info("approval gate: candidates are in %s. Render with --approve id,id", cfg["candidates"])
        return 0
    ids = approve or [row["game_id"] for row in ranked[: top or int(cfg.get("top_k", 1))]]
    ok = 0
    for gid in ids:
        try:
            if render_game(gid, cfg, force=force):
                ok += 1
        except Exception as e:
            log.error("render %s failed: %s", gid, e)
            state = _load_state(cfg["state"])
            state.setdefault("failed", {})[gid] = str(e)
            _atomic(Path(cfg["state"]), json.dumps(state, indent=2))
    log.info("rendered %s/%s", ok, len(ids))
    return 0 if ok else 1


def run_demo(cfg: dict, *, render: bool) -> int:
    from modules.data import library
    from modules.video.demo_track import ensure_demo_tracks
    paths = ensure_demo_tracks()
    log.info("demo music: %s", ", ".join(str(p.name) for p in paths))
    pgn_path = Path("examples/opera.pgn")
    csv_path = Path("examples/opera.csv")
    if not pgn_path.is_file() or not csv_path.is_file():
        raise FileNotFoundError("examples/opera.pgn and examples/opera.csv are required for the demo")
    pgn = pgn_path.read_text(encoding="utf-8")
    with csv_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    headers = _headers_of(pgn)
    gid = "rUaAugU8"
    root = library.root_dir(cfg["library"])
    summary = {"classifier": "sample", "total_moves": len(rows),
               "total_brilliants": sum(1 for r in rows if r.get("classification") == "brilliant")}
    library.save_game(root, gid, pgn, rows, headers, summary)
    if not render:
        from modules.edit.decide import decide
        from modules.video import registry
        decision = decide(rows, headers, gid, registry.load(), pgn, music="aura-phonk-140", pack="phonk-ember")
        log.info("demo plan %s", json.dumps({"cfg": decision["cfg"], "window": decision["window"], "title": decision["metadata"]["title"]}))
        return 0
    result = render_game(gid, cfg, force=True, pack="phonk-ember", music="aura-phonk-140",
                         out_dir=Path(cfg["videos"]) / "demo-opera")
    if not result:
        return 1
    log.info("demo ready: %s", result["path"])
    print(result["path"])
    return 0


def main(argv: list[str] | None = None) -> int:
    hooks.load_dotenv()
    parser = argparse.ArgumentParser(description="Autonomous chess Shorts pipeline")
    parser.add_argument("--config", default="config/pipeline.yaml")
    sub = parser.add_subparsers(dest="cmd", required=True)

    demo = sub.add_parser("demo", help="render the bundled Opera Game short")
    demo.add_argument("--no-render", action="store_true")

    auto = sub.add_parser("auto", help="collect, score, and render")
    auto.add_argument("--gate", action="store_true", help="stop after candidates for a human pick")
    auto.add_argument("--no-gate", action="store_true")
    auto.add_argument("--approve", default="", help="comma-separated game ids to render")
    auto.add_argument("--top", type=int, default=None)
    auto.add_argument("--force", action="store_true")
    auto.add_argument("--skip-collect", action="store_true")
    auto.add_argument("--retry-failed", action="store_true")

    sub.add_parser("collect", help="fetch and analyze new games only")
    sub.add_parser("score", help="rank the library and write candidates.json")
    render = sub.add_parser("render", help="render games already in the library")
    render.add_argument("games", nargs="*")
    render.add_argument("--top", type=int, default=1)
    render.add_argument("--force", action="store_true")
    beats = sub.add_parser("beats", help="estimate bpm / drop with librosa")
    beats.add_argument("track")

    args = parser.parse_args(argv)
    cfg = load_config(args.config if Path(args.config).is_file() else None)
    _setup_log(cfg["log"])
    try:
        if args.cmd == "demo":
            return run_demo(cfg, render=not args.no_render)
        if args.cmd == "collect":
            collect(cfg)
            return 0
        if args.cmd == "score":
            score_library(cfg)
            return 0
        if args.cmd == "beats":
            from modules.video.beats import detect
            print(json.dumps(detect(args.track), indent=2))
            return 0
        if args.cmd == "render":
            ranked = score_library(cfg)
            ids = args.games or [row["game_id"] for row in ranked[: args.top]]
            return run_auto(cfg, gate=False, approve=ids, top=len(ids), force=args.force, skip_collect=True, retry=False)
        gate = bool(cfg.get("approval_gate"))
        if args.gate:
            gate = True
        if args.no_gate:
            gate = False
        approve = [part.strip() for part in args.approve.split(",") if part.strip()]
        return run_auto(cfg, gate=gate, approve=approve, top=args.top, force=args.force,
                        skip_collect=args.skip_collect, retry=args.retry_failed)
    except KeyboardInterrupt:
        log.warning("interrupted. Finished games stay in the library; run the same command to resume.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
