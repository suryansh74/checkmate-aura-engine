"""Placeholder for a YouTube Data API v3 resumable upload.

The pipeline writes a metadata JSON next to every MP4. Wiring OAuth and the
upload call belongs here, and only here, so the renderer never talks to YouTube.

Environment (never commit the files):
  YOUTUBE_CLIENT_SECRET   path to the OAuth client json from Google Cloud
  YOUTUBE_TOKEN           path where the user token should be stored
"""

import os


class YouTubeUploader:
    def __init__(self, client_secret: str | None = None, token_path: str | None = None):
        self.client_secret = client_secret or os.environ.get("YOUTUBE_CLIENT_SECRET") or ""
        self.token_path = token_path or os.environ.get("YOUTUBE_TOKEN") or ""

    def upload(self, video_path: str, metadata: dict) -> str:
        raise NotImplementedError(
            "YouTube upload is not implemented. Add the Data API v3 resumable upload in "
            "modules/publish/youtube.py. Set YOUTUBE_CLIENT_SECRET and YOUTUBE_TOKEN. "
            f"The video and title are ready: {video_path} / {metadata.get('title')!r}"
        )

    def dry_run(self, video_path: str, metadata: dict) -> dict:
        """What an upload call would send. Nothing leaves the machine."""
        return {
            "status": "not_uploaded",
            "video_path": str(video_path),
            "title": metadata.get("title", ""),
            "description": metadata.get("description", ""),
            "tags": list(metadata.get("tags") or []),
            "category_id": "24",
            "privacy_status": "private",
            "module": "modules.publish.youtube.YouTubeUploader.upload",
            "credentials_present": bool(self.client_secret and self.token_path),
        }
