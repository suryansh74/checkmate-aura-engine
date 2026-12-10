"""Download the official Stockfish 17.1 release binary, verify its SHA-256, install it as bin/stockfish.

    python scripts/get_stockfish.py              # pick the build for this OS/CPU
    python scripts/get_stockfish.py --asset stockfish-ubuntu-x86-64.tar   # force a build (e.g. old CPU without AVX2)
    python scripts/get_stockfish.py --list

Only official GitHub release assets of tag sf_17.1 are used, and every download is checked against the
SHA-256 pinned below (computed from the release files). A mismatch aborts and nothing is installed.
No account, token or API key is needed. Standard library only.
"""

import argparse
import hashlib
import io
import os
import platform
import shutil
import stat
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

VERSION = "17.1"
TAG = "sf_17.1"
BASE = f"https://github.com/official-stockfish/Stockfish/releases/download/{TAG}/"
ROOT = Path(__file__).resolve().parent.parent
BIN_DIR = ROOT / "bin"

# asset name -> sha256 (pinned)
ASSETS = {
    "stockfish-ubuntu-x86-64-avx2.tar": "09e953222dbe80aaea5c33dab265413b295cb8376418445c877708c61e31987d",
    "stockfish-ubuntu-x86-64.tar": "4dafdd04f71e70755a327b5be258937b281e60ba87bc0a5801399908240d4a73",
    "stockfish-windows-x86-64-avx2.zip": "92a77f8d8116b4331696eeb7b232bd03db30d6641a6ce1be1759478b8931d28b",
    "stockfish-windows-x86-64.zip": "8b5c6ebd90684ea0900729d955eb9a426557b5f88fa05772404ac7bbe8e9b5cb",
    "stockfish-macos-m1-apple-silicon.tar": "4e23165eb8f353c221ff7ab6716f0a160c3993dadf90d0c0ad982a7ade4091c9",
    "stockfish-macos-x86-64-avx2.tar": "5438769678323fecbb582a6c232a0e905490bc568088e4d4f8bbb9f1fb530245",
}


def has_avx2() -> bool:
    try:
        if sys.platform.startswith("linux"):
            return "avx2" in Path("/proc/cpuinfo").read_text()
        if sys.platform == "darwin":
            import subprocess
            out = subprocess.run(["sysctl", "-n", "machdep.cpu.leaf7_features"], capture_output=True, text=True).stdout
            return "AVX2" in out.upper()
    except Exception:
        return False
    return True  # Windows: almost every x86-64 CPU since 2013 has AVX2; use --asset ...x86-64.zip if it crashes


def pick_asset() -> str:
    machine = platform.machine().lower()
    if sys.platform == "darwin":
        if machine in ("arm64", "aarch64"):
            return "stockfish-macos-m1-apple-silicon.tar"
        return "stockfish-macos-x86-64-avx2.tar"
    if machine not in ("x86_64", "amd64"):
        raise SystemExit(f"No pinned build for {sys.platform}/{machine}. Install Stockfish 17.1 yourself and set STOCKFISH_PATH.")
    avx2 = has_avx2()
    if sys.platform.startswith("win"):
        return "stockfish-windows-x86-64-avx2.zip" if avx2 else "stockfish-windows-x86-64.zip"
    return "stockfish-ubuntu-x86-64-avx2.tar" if avx2 else "stockfish-ubuntu-x86-64.tar"


def download(asset: str) -> bytes:
    url = BASE + asset
    print(f"Downloading {url}")
    with urllib.request.urlopen(url, timeout=300) as r:
        data = r.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != ASSETS[asset]:
        raise SystemExit(f"SHA-256 mismatch for {asset}: got {digest}, expected {ASSETS[asset]}. Nothing installed.")
    print(f"SHA-256 OK ({digest})")
    return data


def extract_binary(asset: str, data: bytes) -> bytes:
    stem = asset.rsplit(".", 1)[0]
    if asset.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            name = next(n for n in z.namelist() if n.endswith(stem + ".exe"))
            return z.read(name)
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        member = next(m for m in t.getmembers() if m.isfile() and m.name.endswith("/" + stem))
        return t.extractfile(member).read()


def install(asset: str, dest_dir: Path = BIN_DIR) -> Path:
    if asset not in ASSETS:
        raise SystemExit(f"Unknown asset {asset}. Use --list.")
    binary = extract_binary(asset, download(asset))
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / ("stockfish.exe" if asset.endswith(".zip") else "stockfish")
    dest.write_bytes(binary)
    dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print(f"Installed Stockfish {VERSION} -> {dest}")
    return dest


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--asset", help="release asset to install (default: auto-detect)")
    ap.add_argument("--dest", default=str(BIN_DIR), help="install directory (default: ./bin)")
    ap.add_argument("--list", action="store_true", help="list the pinned assets and exit")
    a = ap.parse_args()
    if a.list:
        for k, v in ASSETS.items():
            print(f"{k}  {v}")
        return 0
    dest = install(a.asset or pick_asset(), Path(a.dest))
    # quick self-check
    sys.path.insert(0, str(ROOT))
    try:
        from modules.analysis.engine import probe_version
        print("Engine reports:", probe_version(str(dest)))
    except Exception as e:  # python-chess missing etc.
        print("(version check skipped:", e, ")")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
