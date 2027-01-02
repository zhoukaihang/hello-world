# Cadence 1.2 handoff

Cadence is a music player for macOS 13+ and browsers. Users build playlists from links, stream on demand and choose what to keep offline.

## Working now

- Spotify tracks, albums, playlists, episodes and shows play in Spotify’s official embed (`spotify.js`). Tested with a simulated player only.
- YouTube playlist CSV import (`csv.js`). Unplayable videos are skipped during playback.
- One **Add music** dialog (accepts several links), repeat, playlist rename/delete and save-all-offline. MP3 conversion lives only under **Converter**.
- Full YouTube playlist import with the listener’s own Data API key (`ytapi.js`). Tested with a simulated API only.
- Internet Archive search (`archive.js`), tested with a simulated API only, and multi-file import.
- Library, favorites, shuffle, queue, offline playback and a YouTube panel with optional ad filtering.
- **Converter → Download to Library** saves audio from supported links, playlist entries or local files. **Extract audio** prepares a temporary export. Both actions reuse the same result.
- MP3 defaults to 192 kbps. Users can select alternate tracks or export M4A, WAV, FLAC or original audio in MKA.
- Intel, Apple Silicon and universal ZIPs passed integrity checks. Chromium tests verified conversion and offline replay with simulated Mac storage.

## Key files and decisions

- `app.js` stores playlist references to avoid bulk downloads. Offline audio uses IndexedDB on Mac and Cache Storage in browsers.
- `converter.js` calls `/api/extract` in `server.py`. The app and `extract-audio` skill share `audio_extract.py` for consistent encoding.
- `remote.py` and `media.py` validate links and isolate FFmpeg from the network.
- `macos/build.py` packages Cadence. Keep port 47821 stable in `macos/mac_main.py` so WebKit retains access to existing libraries.

## Known issues and limits

- YouTube is playback-only. Ads may appear. Disable filtering if playback breaks.
- Track discovery and extraction each fetch the source. Inputs are capped at 128 MiB and outputs must be under 64 MiB.

## Next steps

0. Check Spotify playback with a real account in a browser and in the Mac app, where WebKit may allow previews only.
1. Test launch, upgrade from 1.1, export and offline replay on real Macs. Builds are ad hoc signed. Developer ID signing and Apple notarization remain pending.
2. Run `python3 server.py` locally. See **Verify** in `README.md` for regression tests.
