# Cadence 1.2.1 handoff

Cadence is a music player for macOS 13+ and browsers. Users build playlists from links, stream on demand and choose what to keep offline.

## Working now

- Main search previews up to eight free recordings from the local indexes and shows chart listings separately. Search for OMORI to see the album link and folder importer. Run `python3 search_smoke.py --live` for the empty library, demo migration, artist selection and two real CC0 downloads.

- Imported videos use explicit local connections or automatic title and artist matches before the embedded player. `app.js` shares the index across source labels, play and direct checks. Test with `python3 access_smoke.py`. The optional `/#listen` launcher opens a bundled playlist from `library.csv` on a server that explicitly includes the file. No audio starts automatically.

- `music_store.py` provides optional Apple store listings at `/api/store-search`. Bandcamp and Steam links use the browser. `python3 purchase_smoke.py` tests a simulated listing and real local audio conversion, matching and playback without external requests. Local purchase imports use `X-Cadence-Import` on `/api/convert` for file tags.

- Paste a YouTube playlist into search, or open `/#playlist=ID` to select it without autoplay. Chart hits can reuse saved videos and local files. Run `python3 playlist_smoke.py` for simulated player integration and real local audio playback.
- Library, favorites, shuffle, queue, offline playback and a YouTube panel with optional ad filtering.
- **Converter → Convert & save** saves audio from supported links, playlist entries or local files. **Extract audio** prepares a temporary export. Both actions reuse the same result.
- MP3 defaults to 192 kbps. Users can select alternate tracks or export M4A, WAV, FLAC or original audio in MKA.
- `song_search.py` searches Vocal classics, Free Music Archive, Chosic, Freesound, FreePD, OpenGameArt, Wikimedia Commons and librosa. Include `cc0_music.py`, `cc0_tracks.tsv`, `open_music.tsv` and `vocal_classics.tsv` in the server package. Run `python3 library_smoke.py --live` for an end-to-end public-domain audio test.
- `playlist_csv.py` handles local YouTube export imports through `/api/playlist-csv`. Include it in server packages.
- `popular.py` reads `chart_titles.tsv` for chart discovery. The separate `/api/popular` route returns metadata and official track IDs.
- `library_db.py` handles shared SQLite state, read-only recursive music scans and artwork. Include sqlite3 and tomllib in any staged Python runtime. The library can be empty. The client retires starter IDs 0–6 on upgrade without deleting files.

## Key files and decisions

- `app.js` stores playlist references to avoid bulk downloads. Search plays songs and playlists without automatically saving audio. Browser copies use IndexedDB on Mac and Cache Storage in browsers.
- `library_files.js` and `downloads.py` manage MP3 files through the local `/api/downloads` endpoint. On macOS the folder is `~/Library/Application Support/Cadence/Downloads/`. Browser profiles share these files.
- `converter.js` calls `/api/extract` in `server.py`. The app and `extract-audio` skill share `audio_extract.py` for consistent encoding.
- `remote.py` and `media.py` validate links and isolate FFmpeg from the network.
- `macos/build.py` packages Cadence. Keep port 47821 stable in `macos/mac_main.py` so WebKit retains access to existing libraries.

## Known issues and limits

- YouTube is playback-only. Ads may appear. Disable filtering if playback breaks.
- Track discovery and extraction each fetch the source. Inputs are capped at 128 MiB and outputs must be under 64 MiB.

## Next steps

1. Test launch, upgrade from 1.1, export and offline replay on real Macs. Builds are ad hoc signed. Developer ID signing and Apple notarization remain pending.
2. Run `python3 server.py` locally. See **Verify** in `README.md` for regression tests.
