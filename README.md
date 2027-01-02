# Cadence

Cadence is a local music player. Use **Add music** to paste a video, media page or playlist link, or several links on separate lines to make one playlist. Select a song or press **Play** to load it. Importing stores references in this browser and leaves the songs on their original hosts. The **…** button on a playlist can save its songs as MP3s for offline playback, rename it or delete it. YouTube and Spotify songs are playback only.

## Run locally

**Mac app** · On macOS 13 or later, unzip `Cadence.app.zip`, drag **Cadence** to Applications and double-click it. The universal app includes Python and FFmpeg. It uses the Mac's WebKit engine and a local server on port 47821. Closing its window stops the server. The Mac app keeps a separate library from your browser. This development build uses an ad hoc signature and has no Apple notarization.

**Source ZIP** · On a Mac, you can also double-click **Launch Cadence.command** in the extracted source folder. It opens Cadence in your default browser. Keep Terminal open while listening and press Control-C there to stop. If the shortcut is unavailable, open Terminal in that folder and use the command below.

Install Python 3.11+ and a current FFmpeg 7+ build with the `fd` input protocol and `libmp3lame` on your PATH. The server uses only the Python standard library. From this directory run

```sh
python3 server.py
```

Open the address printed in the terminal, normally **http://127.0.0.1:8000**. Keep that process running. Use `--port 8001` if the port is occupied. Each browser profile, hostname and port has its own library. Use the same address to return to it.

The server listens on loopback for personal use. A static host such as GitHub Pages cannot run the Python backend. Static mode retains browser playback for direct links, local files and cross-origin enabled M3U files.

## Large YouTube playlists

**One link** · Create a YouTube Data API key in Google Cloud (enable **YouTube Data API v3**, then **Credentials → Create API key**). Paste a playlist link under **Add music** and enter the key in the field that appears. Cadence then lists every video with its title. The key stays in this browser and is sent only to Google. Private playlists and YouTube Mixes cannot be listed.

**CSV file** · YouTube’s embedded player loads only about 200 videos of a playlist. To keep a longer one, export it as CSV and choose that file under **Add music**. The file needs a `Video ID` column. `Video Title`, `Channel Name`, `Duration`, `Playlist Title` and `Availability Status` are used when present, and unavailable videos are skipped.

## Find free music

Under **Add music → Find free music**, search the Internet Archive for audio that lists a Creative Commons or public domain licence. Choosing a result adds its MP3 files as a playlist. **… → Save all as MP3 for offline** keeps them. Licences are set by uploaders, so check them before sharing. You can also select several files at once under **Add music** to import them as one playlist.

## Audio Converter

Open **Library → Converter** and paste a public audio or video link under **From link**. Use a direct media URL or a page with an accessible media file you have permission to convert. For a playlist or podcast feed, choose one item when prompted and click the action again. YouTube links offer playback in the YouTube panel. Protected streams and sign-in pages cannot be extracted.

- **Download to Library** extracts the audio and saves it for offline playback under **Library → Downloads**. Click **Play** to listen. Cadence keeps the audio in app storage and does not create a separate file in Finder.
- **Extract audio** prepares a temporary result. Choose **Save MP3 file** to export a file, or **Download to Library** to save the same result in Cadence without fetching the link again. You can do both. Changing the source or output settings, discarding the result or closing Cadence releases the temporary result. Saved songs stay in the library.
- **Local file** lets you choose or drop a recording for processing on your computer. **Cancel** stops a pending extraction.

The default is the first audio track as a 192 kbps MP3. Choose **Audio track → Find tracks…** to inspect alternate language tracks. This reads the source once for inspection and again for extraction. MP3 and M4A offer 128, 192, 256 or 320 kbps. WAV and FLAC produce larger files. **Original (MKA)** exports the selected encoded track without transcoding and uses a 192 kbps MP3 copy for library playback. The app accepts sources up to 128 MiB and outputs under 64 MiB. Browser-only static mode supports MP3 conversion of browser-readable sources.

## Codex skill

Use `$extract-audio` in a Codex session opened in this project to turn an attached video into an audio file. For example, ask `$extract-audio Save the second audio track from my video as an MP3 at 256 kbps.` The Converter and the skill share the FFmpeg engine in `audio_extract.py`. The app bundles its dependencies. The standalone command requires Python 3.11+ and FFmpeg and FFprobe 7+ for encoding and output verification.

The [skill instructions](.agents/skills/extract-audio/SKILL.md) cover other formats, selecting tracks, and supported public media links. The script can also run directly from this repository.

```sh
python3 -I -B .agents/skills/extract-audio/scripts/extract_audio.py "video.mov" --list-tracks
python3 -I -B .agents/skills/extract-audio/scripts/extract_audio.py "video.mov" --track 2 -o "recording.mp3"
```

## YouTube side panel

The desktop layout has three columns and a bottom playback bar. Click **Player** to open the right column. On smaller screens it opens over the playlist. The bottom controls work with both normal audio and the embedded player.

- Paste a YouTube or Spotify link and press the play button. **Saved links** lists YouTube and Spotify references in your library. **Browse YouTube** opens the full site in a separate tab.
- Use **Add to queue** or **Add to playlist** under the video. Closing the panel stops the embedded player and leaves regular audio alone.

## Built-in ad filtering

Filtering starts on. Use **YouTube → Ad blocker → Block known ad servers** to change it. Cadence remembers this preference in the current browser profile.

| Where you run Cadence | Requests covered by the built-in filter |
| --- | --- |
| Local web app | Cadence page requests, link imports, audio preparation and server redirects |
| Desktop window | All of the above plus requests from embedded players in that window |

Ordinary web pages cannot control network requests made inside a cross-origin YouTube player. To include the player, run Cadence in its own desktop window. Install Playwright and Chromium once in your Python environment.

```sh
python3 -m pip install playwright
python3 -m playwright install chromium
```

If Chromium is already on your PATH as `chromium` or you set `CHROMIUM` to the path of its executable, you can skip the browser installation. Start the desktop window from this directory with

```sh
python3 server.py --desktop
```

Desktop mode starts the local server itself. Stop any previous server on that port or choose another with `--port`. It needs a graphical desktop and a sandbox-capable Chromium installation. It uses a dedicated profile in `~/.cadence/browser`, so existing playlists, preferences and offline copies from other browser profiles stay separate. Closing the Cadence window ends this session.

Cadence checks the six advertising domains in `adblock/rules.json` and their subdomains. The desktop counter reports blocked requests in that window. A single ad can make several requests. Ads served from other hosts or delivered with the video may still play. Filtering leaves playlist entries intact and cannot enable YouTube downloads. If a video stops working, turn filtering off and reopen the video.

### Optional extension for regular tabs

The extension remains available under **YouTube → Ad blocker → Optional browser extension** in the local web app. It runs independently of the built-in switch. On Chrome or Chromium 145+ with unpacked extensions allowed, open `chrome://extensions`, enable **Developer mode** and choose **Load unpacked**. Select the repository’s `adblock/` directory or the extracted ZIP folder, then refresh Cadence. Manage it from that same browser page. Its rules cover YouTube embeds on `127.0.0.1` and `localhost`, including other applications on those hosts.

## Supported links

| Paste a link to | What happens |
| --- | --- |
| A public MP3, M4A, WAV, Ogg, FLAC, MP4, WebM or similar file | Cadence saves the URL. At playback FFmpeg prepares the first audio stream. |
| A public page containing standard HTML audio, video or direct Open Graph media | Cadence reads the page and saves a reference. A single-media page is checked again at play time. Multiple media elements form a playlist. |
| A UTF-8 M3U, non-HLS M3U8, PLS or RSS/Atom podcast feed | Cadence creates a playlist from the listed files or enclosures. Relative paths resolve against the published document. |
| A Spotify track, album, playlist, episode or show on `open.spotify.com` | Spotify’s official embedded player loads on play. |
| A YouTube video, Short, YouTube Music or playlist link | The official visible YouTube player loads on play. Links with a valid `list` parameter select the playlist. Remove that parameter to import just the video. |

YouTube playlists start as one linked entry. When the player returns up to 300 video IDs, Cadence expands them into songs and fills in titles as you play them. Otherwise the playlist stays in the embedded player. YouTube controls availability, advertising, buffering and embedding permissions. Playback requires internet access and may require an extra click. YouTube items have no MP3 or offline option.

Spotify plays online only, in its own player. Full songs need a Spotify login in the same browser; otherwise you may hear previews. The player has no volume control, and a playlist, album or show stays one entry that does not advance the Cadence queue when it ends. Short `spotify.link` addresses are unsupported.

Use only links you have permission to play or convert. Private pages, subscription catalogs, DRM, HLS and sites requiring their own JavaScript players are unsupported outside the official YouTube and Spotify players. The backend does not sign into hosts or reuse browser cookies. Avoid sensitive links, since full source URLs can be saved in the library. An expired or deleted source may need to be imported again.

## Temporary and offline storage

- The browser sends a link to `POST /api/resolve` to read track or playlist details. Recognized direct file URLs and YouTube IDs need no remote lookup. For other URLs Cadence inspects the response type and reads supported pages or playlist documents.
- Selecting a remote file calls `POST /api/audio`. Only the requested file is prepared. Cadence buffers the complete selected file before playback, so large videos can take time to start. Click the loading spinner to cancel. A skip cancels pending playback as well.
- The server uses an anonymous in-memory file on Linux or an automatically deleted temporary file on other platforms. It sends the prepared MP3 with `Cache-Control: no-store`. Cadence releases the browser playback URL on track change, completion or page exit. Pausing keeps it available for seeking. The app shell cache excludes the media API.
- **Save offline** stores a separate copy in this browser. **Remove offline copy** retains the source. **Export MP3** writes an ordinary download. Importing a local file explicitly saves its audio offline. Keep originals since clearing browser data or storage eviction can remove the library and downloads.

## Limits and networking

The backend accepts public HTTP and HTTPS URLs on standard ports. It checks destinations and redirects, pins validated public IPs and restricts FFmpeg to a supplied descriptor. Limits are 300 playlist entries, 2 MiB per document, 128 MiB per source and 64 MiB per audio output. Up to three backend jobs can run at once.

On a managed network that requires a trusted HTTP CONNECT proxy, set `HTTPS_PROXY` and pass `--proxy-host media.example.org` for each approved HTTPS source, redirect and CDN hostname. Only those exact hosts delegate DNS and public-address enforcement to the proxy. Use this option only with a proxy that blocks private destinations. Network policy must also permit the hosts. YouTube playback uses the browser’s own network access.

## Verify

```sh
python3 -m unittest
python3 smoke_test.py
python3 converter_smoke.py
python3 converter_smoke.py --mac-storage
python3 test_desktop.py
```

The unit and API tests use FFmpeg and FFprobe with synthetic media. The optional browser tests need Python Playwright and Chromium on PATH or its executable in `CHROMIUM`. They check playlist loading, skipping, cancellation, object URL cleanup, simulated YouTube controls, panel layout and actions, file export, direct library downloads, track selection and offline replay. The desktop test exercises blocking in a simulated cross-origin player, permitted player assets, deceptive lookalike domains and saved toggle settings. Tests make no live media requests.

Seven original synthesized previews run locally via `sound.js`. Icons come from lucide-static. The Converter uses FFmpeg on the loopback server. Browser-only encoding uses @breezystack/lamejs. See `vendor/` for licenses.
