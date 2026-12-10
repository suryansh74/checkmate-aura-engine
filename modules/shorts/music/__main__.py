"""Music library tools.

    python -m modules.shorts.music list
    python -m modules.shorts.music fetch [--limit 5]      # NCS phonk from the curated seed list (needs yt-dlp)
    python -m modules.shorts.music add song.mp3 --title T --artist A --license "..." --credit "..."

fetch downloads only tracks released by NoCopyrightSounds (NCS), which allows use in YouTube videos when the
credit text is in the description (https://ncs.io/usage-policy). The credit is stored in library.csv and
copied into every video's description automatically. Only add other tracks if their license allows it.
"""

import argparse
import csv
import shutil
import subprocess
import sys
from pathlib import Path

from modules.shorts.common import slug
from modules.shorts.music import library as lib

SEED = Path(__file__).with_name("ncs_phonk_seed.csv")
NCS_LICENSE = "NCS - free to use in YouTube videos with the credit below (ncs.io/usage-policy)"


def ncs_credit(title: str, artist: str, url: str) -> str:
    return f"Track: {artist} - {title} [NCS Release]\nMusic provided by NoCopyrightSounds.\nWatch: {url}"


def fetch(limit: int | None = None, seed: Path = SEED) -> int:
    ytdlp = shutil.which("yt-dlp")
    cmd = [ytdlp] if ytdlp else [sys.executable, "-m", "yt_dlp"]
    if not ytdlp:
        try:
            import yt_dlp  # noqa: F401
        except ImportError:
            raise SystemExit("yt-dlp is not installed: pip install yt-dlp")
    rows = lib.load()
    have = {r.get("source_url") for r in rows}
    with open(seed, newline="", encoding="utf-8") as fh:
        todo = [s for s in csv.DictReader(fh) if s["url"] not in have]
    if limit:
        todo = todo[:limit]
    d = lib.music_dir()
    d.mkdir(parents=True, exist_ok=True)
    got = 0
    for s in todo:
        name = slug(f"{s['artist']}_{s['title']}")[:60]
        print(f"Downloading {s['artist']} - {s['title']} ...", flush=True)
        p = subprocess.run(cmd + ["-q", "--no-playlist", "-x", "--audio-format", "mp3", "--audio-quality", "0",
                                  "-o", str(d / f"{name}.%(ext)s"), s["url"]], capture_output=True, text=True)
        if p.returncode != 0 or not (d / f"{name}.mp3").exists():
            print(f"  failed: {p.stderr.strip()[-300:]}")
            continue
        rows.append({"title": s["title"], "artist": s["artist"], "file": f"{name}.mp3", "license": NCS_LICENSE,
                     "credit": ncs_credit(s["title"], s["artist"], s["url"]), "start_offset": "",
                     "used_count": "0", "source_url": s["url"]})
        lib.save(rows)
        got += 1
    print(f"{got} track(s) added. Library: {lib.lib_path()}")
    return got


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m modules.shorts.music")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="download NCS phonk tracks from the curated seed list")
    f.add_argument("--limit", type=int)
    sub.add_parser("list", help="show the library")
    a = sub.add_parser("add", help="add a local track you have the rights to use")
    a.add_argument("file")
    a.add_argument("--title", required=True)
    a.add_argument("--artist", required=True)
    a.add_argument("--license", required=True)
    a.add_argument("--credit", required=True, help="text that goes into the video description")
    a.add_argument("--start", default="", help="start offset in seconds (default: found automatically)")
    a.add_argument("--url", default="")
    args = ap.parse_args(argv)
    if args.cmd == "fetch":
        fetch(args.limit)
    elif args.cmd == "list":
        rows = lib.load()
        for r in rows:
            ok = "ok " if lib.track_path(r).exists() else "MISSING"
            print(f"{ok:<8} used {r.get('used_count') or 0:>3}  {r['artist']} - {r['title']}  ({r['file']})")
        print(f"{len(rows)} track(s) in {lib.lib_path()}")
    elif args.cmd == "add":
        src = Path(args.file)
        d = lib.music_dir()
        d.mkdir(parents=True, exist_ok=True)
        dest = d / src.name
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        rows = lib.load()
        rows.append({"title": args.title, "artist": args.artist, "file": dest.name, "license": args.license,
                     "credit": args.credit, "start_offset": args.start, "used_count": "0", "source_url": args.url})
        lib.save(rows)
        print(f"added {dest.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
