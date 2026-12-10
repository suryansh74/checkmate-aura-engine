# music/

Audio for Shorts. **Audio files are never committed** (see .gitignore); only this README and library.csv are.

library.csv columns: title, artist, file (name in this folder), license, credit (pasted into every video
description), start_offset (seconds; empty = the builder finds the most energetic section with librosa),
used_count (the least-used track is picked next), source_url.

Add tracks:

    python -m modules.shorts.music fetch --limit 5    # NCS phonk from modules/shorts/music/ncs_phonk_seed.csv (yt-dlp)
    python -m modules.shorts.music add song.mp3 --title "..." --artist "..." --license "..." --credit "..."
    python -m modules.shorts.music list

Only use tracks whose license allows use in YouTube videos (e.g. NoCopyrightSounds releases with their credit
text: https://ncs.io/usage-policy). Do not add commercial phonk / songs you have no rights to: they get Content ID
claims or strikes.
