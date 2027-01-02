# Cadence 1.2.1 handover

Cadence is a music player for macOS 13+ and browsers. The goal is to find a song by title, play the right recording inside Cadence, and save an MP3 for offline listening when the source permits it.

**Start on [zhoukaihang/cadence · work](https://github.com/zhoukaihang/cadence/tree/work).** The tested app is at [`6320acc`](https://github.com/zhoukaihang/cadence/commit/6320acc09fd0ddaaa75da4c0612c7577b0f42413). GitHub still opens `master` by default. The repository was renamed from `hello-world`.

## What to check first

| Search or action | Expected behavior |
| --- | --- |
| **Sparks** | Search shows the artist beside each result. Zane Little’s CC0 track has **Play** and **Download**. Coldplay’s listing offers **Add file** and **Find release** when there is no saved match. |
| **OMORI** | **View release** opens the official Bandcamp listing. **Import album** accepts an unpacked album folder. |
| **Fantasy classical themes** | Play theojt’s recording, choose **Download**, restart Cadence and replay it from **Downloads** without a network connection. |
| **All Songs** | New libraries start empty. Upgrades remove seven Cadence Studio demos and any starter playlists left empty by that cleanup. Personal files and custom playlists stay intact. |

Press **⌘F** or **Ctrl+F** to search the library, 8,721 indexed public-domain or CC0 recordings and 41,488 chart listings. The charts provide metadata only. Press **Enter** to play a single clear match, or pick a row when several artists share a title. **More recordings** also searches Wikimedia Commons and librosa. **Play** keeps a reference to a catalog track. **Download** saves a 192 kbps MP3.

## What still needs work

**Playlist coverage is the main gap.** Cadence imported all 100 links from `Cadence-100-retest.csv`. In an empty library, **Check direct audio** found **0 of 100** exact title and artist matches in the bundled index. No tracks qualified for a full playback test. The check excludes live catalogs and embedded players. A Mac with matching local files can give a different result.

1. **Verify the Apple Silicon app.** Test a clean install and an upgrade with an existing library. Check favorites, playlist order, file selection, export and offline replay after relaunch. The bundle passed integrity checks on Linux. Native launch, Developer ID signing and Apple notarization remain open.
2. **Recheck the playlist with local audio.** Use **Add music → Import playlist CSV** with the sample in `/workspace/shared/downloads/`. Scan a music folder, then choose **Playlist options → Check direct audio → Play matches**. Use **Connect a file** for ambiguous versions. Count local matches, catalog matches and completed plays separately. Keep personal CSVs and audio outside Git.
3. **Check conversion and playback separately.** **Convert & save** writes to Downloads. **Extract audio** prepares an export. Test with a local file or a permitted media URL. YouTube and Spotify links use embedded players with possible ads or previews. For a YouTube export, the converter encodes the supplied file.

## Run and verify

Use the existing Codex checkout at `/workspace/cadence`. The saved environment draft pins the tested commit. Confirm `work` after a refresh or select it explicitly in a fresh clone.

```sh
cd /workspace/cadence
git status -sb
git remote get-url origin
python3 server.py --port 8002
```

Expect `work...origin/work` and `https://github.com/zhoukaihang/cadence.git`. Open `http://127.0.0.1:8002/` in a browser. In another terminal, run `curl -fsS http://127.0.0.1:8002/api/status` and check that `cadence` is true.

**Dependencies.** Use Python 3.11+, FFmpeg 7+ with the `fd` protocol and `libmp3lame`, and FFprobe. Browser tests use Python Playwright and Chromium. For a [trusted managed proxy](https://github.com/zhoukaihang/cadence/blob/work/README.md#limits-and-networking), pass `--proxy-host raw.githubusercontent.com` for indexed audio. For Commons, repeat `--proxy-host` for `commons.wikimedia.org` and `upload.wikimedia.org`.

**Regression results.** All ten commands in [README → Verify](https://github.com/zhoukaihang/cadence/blob/work/README.md#verify) succeeded at handover. Unit discovery ran 96 tests with 94 passes and two optional skips. Start with `python3 search_smoke.py` for search and migration. The playlist tests simulate streaming providers.

**Earlier live tests.** In Chromium, `python3 search_smoke.py --live` and `python3 library_smoke.py --live` verified six full recordings at accelerated speed and checked their saved MP3s. They covered Fantasy classical themes, Sparks by Zane Little, Roller Fever, 2 Hour Delay, Over There and Martini Sunset. Offline replay was also verified.

## Code map

| Area | Start here |
| --- | --- |
| Search and matching | `app.js` handles `showChoices`, `indexLocalRecordings` and `checkDirect`. `song_search.py` and `cc0_music.py` check catalog rights and file integrity. `popular.py` and `music_store.py` provide listings. |
| Playlists and storage | `playlist_csv.py` imports references from `Video ID` and `Video Title`. `library_files.js`, `library_db.py` and `downloads.py` handle the SQLite library, read-only scans and saved MP3s. |
| Conversion | `converter.js` calls `server.py`. `remote.py` and `media.py` validate sources. The app and `$extract-audio` skill share `audio_extract.py`. Inputs can be up to 128 MiB. Outputs must be under 64 MiB. |

## Mac release notes

**Protect the library.** Quit Cadence before backing up `~/Library/Application Support/Cadence/`. It contains `Library.sqlite3`, `Music/` and `Downloads/`. Back up external folders separately. Keep the native server on port `47821` in `macos/mac_main.py` so WebKit retains its storage origin.

**Build and delivery.** Unzip `Cadence-1.2.1-Apple-Silicon.zip` and drag **Cadence.app** to Applications. It bundles Python and FFmpeg and uses an ad hoc signature. Run `python3 macos/build.py INPUTS NEW_OUTPUT --per-chip` with a fresh output directory. The staged `mactools`, `macpython`, `macffmpeg` and `macicon` inputs are outside Git. This workspace has them under `/workspace/scratch/macbuild`.
