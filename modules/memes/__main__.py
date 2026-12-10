"""Meme library CLI.

    python -m modules.memes add-url URL [--start 3 --end 9] [--name N] [--tags a,b] [--use-as reaction,blunder] [--chroma #00ff00]
    python -m modules.memes add-file clip.mp4 [--start S --end E] [...]
    python -m modules.memes list [--q text] [--tag t]
    python -m modules.memes delete ID
Only use clips you have the rights to (README, "Meme clips").
"""

import argparse
from pathlib import Path

from modules.memes import download, library as L
from modules.shorts.common import load_env, need_ffmpeg


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m modules.memes")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("add-url", "add-file"):
        a = sub.add_parser(n)
        a.add_argument("src")
        a.add_argument("--start", type=float)
        a.add_argument("--end", type=float)
        a.add_argument("--name", default="")
        a.add_argument("--tags", default="")
        a.add_argument("--use-as", default="")
        a.add_argument("--chroma", help="key colour, e.g. #00ff00 (marks the clip as a green-screen clip)")
        a.add_argument("--notes", default="")
    ls = sub.add_parser("list")
    ls.add_argument("--q", default="")
    ls.add_argument("--tag", default="")
    sub.add_parser("delete").add_argument("id")
    args = ap.parse_args(argv)
    load_env()
    if args.cmd == "list":
        for m in L.list_memes(args.q, args.tag):
            print(f"{m['id']:<28} {m['duration']:>5.1f}s {'audio' if m['has_audio'] else 'mute ':<5} {','.join(m['tags']):<30} {m['name']}")
        return 0
    if args.cmd == "delete":
        L.delete(args.id)
        print("deleted", args.id)
        return 0
    need_ffmpeg()
    kw = dict(name=args.name, tags=args.tags, use_as=[u for u in args.use_as.split(",") if u], notes=args.notes,
              chroma={"on": bool(args.chroma), "color": args.chroma or "#00ff00"})
    if args.cmd == "add-url":
        m = download.add_from_url(args.src, args.start, args.end, **kw)
    else:
        m = L.add_clip(Path(args.src), start=args.start or 0.0, end=args.end, source_url="", **kw)
    print(f"added {m['id']}  {m['duration']}s  {m['width']}x{m['height']}  audio={m['has_audio']}  -> {L.folder(m['id'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
