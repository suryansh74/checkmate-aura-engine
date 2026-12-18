"""Write the original demo beds into assets/music/. Safe to re-run."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules.video.demo_track import ensure_demo_tracks

if __name__ == "__main__":
    for path in ensure_demo_tracks(force=True):
        print(path)
