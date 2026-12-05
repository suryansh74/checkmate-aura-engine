"""
PNG / Render Checker
Checks if a game has already been rendered so we skip it.
"""

from pathlib import Path

RENDERED_DIR = Path("outputs/rendered")
FRAMES_DIR = Path("outputs/frames")

def is_already_rendered(game_id: str) -> bool:
    """Return True if final video or frame folder exists for this game."""
    video = RENDERED_DIR / f"{game_id}.mp4"
    frames = FRAMES_DIR / game_id
    return video.exists() or frames.exists()

def list_pending_games(games_dir: Path = Path("outputs/games")) -> list:
    """Return list of game.json paths that have not been rendered yet."""
    pending = []
    for p in games_dir.glob("*.json"):
        game_id = p.stem
        if not is_already_rendered(game_id):
            pending.append(str(p))
    return pending

if __name__ == "__main__":
    pending = list_pending_games()
    print(f"Pending games: {len(pending)}")
    for p in pending[:5]:
        print(p)
