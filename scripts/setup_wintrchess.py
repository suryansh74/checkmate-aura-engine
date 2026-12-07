"""Download WintrChess (its `shared` classifier is used by the analyzer API) into services/analyzer/wintrchess.

Keeps the tracked Dockerfile.local there, skips WintrChess's own .git so it can never become a
nested repository, and does nothing if the source is already present.
Override the source with WINTRCHESS_URL (handy for testing)."""

import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "services" / "analyzer" / "wintrchess"
URL = os.environ.get("WINTRCHESS_URL", "https://github.com/WintrCat/wintrchess.git")


def _force_remove(func, path, _exc):  # Windows: git objects are read-only
    os.chmod(path, stat.S_IWRITE)
    func(path)


def main() -> int:
    if (DEST / "shared" / "package.json").exists():
        print(f"WintrChess source already present in {DEST}")
        return 0
    DEST.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=DEST.parent, prefix=".wintrchess-"))
    try:
        subprocess.run(["git", "clone", "--depth", "1", URL, str(tmp / "src")], check=True)
        for item in (tmp / "src").iterdir():
            if item.name == ".git":
                continue
            target = DEST / item.name
            if target.is_dir():
                shutil.rmtree(target, onerror=_force_remove)
            elif target.exists():
                target.unlink()
            shutil.move(str(item), str(target))
    finally:
        shutil.rmtree(tmp, onerror=_force_remove)
    print(f"WintrChess source ready in {DEST}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
