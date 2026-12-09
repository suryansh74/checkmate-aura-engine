# Renderer test (5 seconds, two ways)

    make spike-render                                  # uses the bundled sample (Opera Game)
    make spike-render CSV=outputs/selected/<game_id>.csv ID=<game_id>   # your own selected game

Builds ONE declarative scene (spikes/renderer/scene.py) from a per-move analysis CSV: 6 plies around the
brilliant move, moves on the beats of a 144 BPM grid, the brilliant move on the drop, move-type badge pop,
ring + flash, camera zoom, captions, synthetic beat audio. Then renders it with
A) Pillow + ffmpeg and B) headless Chromium + ffmpeg, and prints time / CPU / RAM / file size / SSIM.
Outputs: outputs/spike/{a_pillow.mp4, b_browser.mp4, comparison.png, results.json}.

Needs: ffmpeg, `pip install -r spikes/renderer/requirements.txt`, `playwright install chromium`.
