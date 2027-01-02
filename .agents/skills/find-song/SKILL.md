---
name: find-song
description: Find public-domain or CC0 audio by title in Vocal classics, Free Music Archive, Chosic, Freesound, FreePD, OpenGameArt, Wikimedia Commons and librosa using the same lookup Cadence uses for ad-free MP3 playback.
---

# Find a song

Use the existing Cadence checkout. Type a title or artist in the main field. Choose the correct artist under **Free recordings** and press **Play** or **Download**. The app calls `POST /api/song` with a JSON title. This runs `song_search.prepare_song`, checks the source and license, converts and verifies the MP3 and returns it for temporary playback. Choose **Download MP3** in the song menu for offline storage.

To compare eligible matches and save a particular one, use **Add music → Find free recordings**. The app uses `POST /api/recordings` with `catalog` set to `Indexed` for up to eight local results. Set the optional `catalog` field to `Vocal classics`, `Free Music Archive`, `Chosic`, `Freesound`, `FreePD`, `OpenGameArt`, `Wikimedia Commons` or `librosa` for a single source. Cadence rechecks the selection before fetching it for playback or download.

For a playlist, use **Playlist options → Check direct audio**. The app checks local copies and indexed recordings by title and artist. **Play matches** skips embedded links. Report a full play only after observing playback to the end.

For chart titles, use **Popular songs** or `POST /api/popular` with a JSON title. This returns metadata for official listening links. Offer matching offline audio when present.

For free recording metadata only, run this command from the repository root with the requested title as one argument.

```sh
python3 -c 'import sys, song_search; print(song_search.search_recordings(sys.argv[1]))' "Song title"
```

Report the matched title, rights label and source link. Identify known excerpts and loops and any catalog outage reported in the results. If there is no eligible match, say so and offer import of a user-provided file. Do not substitute protected streaming sources or guess a recording URL.
