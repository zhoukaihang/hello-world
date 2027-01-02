# Cadence

Cadence is a local music player. Search for a title or artist, browse free recordings or import your own files. Use **Import link** to paste a video, media page or playlist. Give it a name if you like, then click **Import link** in the dialog. Select a song or press **Play** to load it. Importing a playlist stores references in the library and leaves the songs on their original hosts.

## Run locally

**Mac app** · On macOS 13 or later, unzip the Cadence ZIP for your Mac, drag **Cadence** to Applications and double-click it. The standalone app includes Python and FFmpeg. It uses the Mac's WebKit engine and a local server on port 47821. Closing its window stops the server. Local Cadence sessions share library data under the same OS account. Browser preferences stay separate. This development build uses an ad hoc signature and has no Apple notarization.

**Source ZIP** · On a Mac, you can also double-click **Launch Cadence.command** in the extracted source folder. It opens Cadence in your default browser. Keep Terminal open while listening and press Control-C there to stop. If the shortcut is unavailable, open Terminal in that folder and use the command below.

Install Python 3.11+ and a current FFmpeg 7+ build with the `fd` input protocol and `libmp3lame` on your PATH. The server uses only the Python standard library. From this directory run

```sh
python3 server.py
```

Open the address printed in the terminal, normally **http://127.0.0.1:8000**. Keep that process running. Use `--port 8001` if the port is occupied. On first launch, use the same address and browser profile you used previously so Cadence can move your library metadata into SQLite.

The server listens on loopback for personal use. A static host such as GitHub Pages cannot run the Python backend. Static mode retains browser playback for direct links, local files and cross-origin enabled M3U files.

## Search and play

Cadence opens **All Songs**. A new library starts empty. Upgrading removes the seven Cadence Studio demos and their starter playlists if those playlists no longer contain any of your music. Your own songs, custom playlists and files on disk stay in place.

Press **⌘F** on a Mac or **Ctrl+F** on other computers to focus search. Type a title, artist or playlist. Cadence filters your library immediately and searches the bundled catalogs after two characters. Typing alone keeps the query on your computer. Press **Enter** on an exact playlist name to play it in order. A unique partial playlist match also works when no songs match. To create a playlist, click **+** beside **Playlists**.

- **Free recordings** show the artist, collection and rights label. Press **Play** to listen or **Download** to save a 192 kbps MP3. Try **Fantasy classical themes** by theojt. Use **… → Add to playlist** to keep any played recording in a mix.
- **Chart listings** show releases and distinguish them from downloadable recordings. For example, **Sparks** by Zane Little and **Sparks** by Coldplay are different songs. Choose **Add file** beside a chart entry to save and play your copy, or **Find release** for store links.
- Search **OMORI** for the official Bandcamp listing and **Import album** to choose an unpacked album folder.

Press **Enter** to play a matching saved song or an unambiguous free result. When different versions appear, choose a row. If there is no indexed match, Enter can also search the live public-domain catalogs.

For more versions, select **More recordings** or **Add music → Find free recordings**. In this dialog, typing three or more characters starts a live search after a short pause. Use **Source** to select a collection or search them all. Compare results by title, credit, catalog, rights label and source file size. Click a title to review its source or license notice. **Play** keeps a library reference so you can add the song to a playlist without saving audio. **Download** saves the chosen version without interrupting playback. Cadence rechecks the listing and rights before fetching audio.

### Import a playlist CSV

Choose **Add music → Import playlist CSV**, pick a UTF-8 export, check the count and select **Add playlist**. Cadence needs **Video ID** and **Video Title**. Optional fields include **Playlist Title**, **Channel Name**, **Duration**, **Availability Status**, **Chart Title** and **Chart Artist**. Links are constructed locally using validated YouTube IDs. The server ignores descriptions and supplied URLs. Limits are 2,000 rows and 8 MiB per file.

The import uses file order and skips invalid IDs, duplicates, deleted, private and unavailable entries. It reuses existing video entries and preserves custom names. Importing the same ordered list with the same name again reopens it. The main library searches all the imported titles, channel names and supplied chart credits, including music outside the historical charts. A CSV contains references only. YouTube determines whether each video can play in the embedded player.

### Play a linked playlist

An available row in a YouTube export gives Cadence a video ID. It says nothing about whether the video can play in an embedded player today. The CSV contains no recordings. Cadence shows the playback source beside each imported title. **All** keeps the original order. **Local** shows tracks with files on this device. Select it and press **Play** to queue those files without contacting YouTube. **YouTube** shows video entries without a local match. Selecting a filter changes the list for the next play and leaves the current queue alone.

- Choose **Add local music** to import files or an album folder without leaving the playlist. Matching uses the title and artist tags, or a two-part filename such as `Artist - Title.mp3` when the artist is missing. Cadence skips ambiguous files and checks for large duration differences when durations are known. A match is a suggestion, so check which version you have.
- Select a source in the **Playback** column or **… → Playback options → Connect a file**. Choose a file from your device or an existing local recording. This choice follows the video across the library. **Disconnect file** restores automatic matching and keeps the recording. **Use a local recording** in the main menu replaces just one playlist entry.
- Selecting a title uses its local copy when matched. Other video links use the official player. If a video fails, use **Retry**, **Next**, **Use my file** or the original link. The player never downloads a video to fill a gap.

### Alternatives to YouTube

Open **… → Find a release** for a title to search Deezer, SoundCloud, Apple Music, Spotify, Bandcamp and Steam. The links send your query to the chosen service only when you follow them. A release page may point to an album or a store. Full listening depends on the service, region and account.

If a CSV includes a **Spotify Track ID** column, Cadence accepts only 22-character alphanumeric track IDs. Choose **Spotify matches → Open Spotify playlist** to make a separate playlist in Cadence with just those links, in the order of the source entries. No changes are made to your Spotify account. Press **Play** to try Spotify’s embedded player. Spotify may offer only previews. For a single suggestion, open **Playback options → Try Spotify in Cadence**. These links carry no audio and are excluded from local counts.

### Popular songs

Open **Add music → Popular songs**, or search in the main field and select **Browse charts**. Try **Blinding Lights** or **Espresso Sabrina**. Cadence searches 41,488 song and artist pairs locally using `chart_titles.tsv`. The index combines all 100 positions from [Billboard Hot 100 history](https://github.com/mhollingshead/billboard-hot-100) with [Spotify Global Top 200 weekly history](https://github.com/HipsterVizNinja/Spotify-Top-200) and the weekly charts for Taiwan, Hong Kong, Japan and Singapore. Spotify data covers portions of 2016–2022 with dates varying by region. The ranks are historical peaks. The chart sources include instrumental tracks and have no verified vocal filter.

If Cadence recognizes the artist and title, **Play local** uses your own saved audio and **Play via YouTube** opens a matching saved YouTube video in the visible player. Use **Add file** to import a recording from your device. **Link YouTube** is optional for a single video URL. After that, you can search the saved title directly. The chart index supplies metadata only. **External links** is optional and opens Spotify or Apple Music only when clicked. Run `python3 rebuild_charts.py` to refresh the index from the two public metadata archives.

### Direct playlist playback

Open a playlist and choose **… → Check direct audio**. Cadence checks local copies, explicitly linked exports, and indexed public-domain and CC0 recordings. It looks for the title and artist together. Duplicate names and missing credits can prevent a match. **Play matches** queues just the matched audio in playlist order without using embedded players. This leaves the original playlist intact. Catalog matches still require a successful file check and download before playback, and a match does not verify runtime. This check does not query the live Wikimedia or librosa services.

### Purchased music and game soundtracks

Choose **Add music → Find a release** or use **… → Find a release** on a playlist video. Select a storefront and press **Search iTunes Store** to send the search text and region to Apple for listings. Bandcamp and Steam links open in your browser. Availability and purchase options depend on the region and release. These searches provide links only.

Use **Add music → Import purchased music** with local, DRM-free files from a store purchase or an unpacked soundtrack folder. Cadence copies MP3 files and uses FFmpeg to convert single-track M4A, AAC, FLAC, WAV, AIFF, Ogg or Opus files to 256 kbps MP3 in Downloads. Source files stay in place. Subscription downloads are unsupported. For converted files, Cadence saves title, artist and album tags in its library database. Limits are 128 MiB per input and 64 MiB per saved MP3.

Open the playlist and choose **… → Check direct audio → Play matches**. Optional CSV columns `Recording Title`, `Recording Artist` and `Soundtrack` let you supply credits separately from video names and channel names. Check the list for the correct version before playing. Exact credit matching can miss variations in artist names or translated titles.

### Recording catalogs

For full recordings with singing, open **Add music → Find free recordings → Source → Vocal classics**. Leave the field empty to browse or try **Over There** by Nora Bayes, **O Sole Mio** by Enrico Caruso, or **Take Me Out to the Ball Game** by the Haydn Quartet. These are historical performances. Recording quality reflects the original era.

Try **Martini Sunset** in FreePD for a full track of about 2 minutes 54 seconds, or **peaceful theme** by pebonius on OpenGameArt. Search **Upbeat** for a FreePD genre. Exact matches come first among tracks of the same kind. Known excerpts and tracks labeled short or loop appear later. Titles and credits come from catalog metadata, which can be incomplete. Some entries are loops or variations.

| Source | Search coverage |
| --- | --- |
| [Vocal classics](https://github.com/SoundSafari/CC0-1.0-Music/tree/main/freemusicarchive.org) | 54 historical vocal selections from the Free Music Archive collection mirrored by SoundSafari |
| [Free Music Archive](https://github.com/SoundSafari/CC0-1.0-Music/tree/main/freemusicarchive.org) | 1,176 additional CC0 recordings from the SoundSafari collection. Try **2 Hour Delay** by HoliznaCC0 |
| [Chosic](https://github.com/SoundSafari/CC0-1.0-Music/tree/main/chosic.com) | 483 CC0 recordings from the same mirror. Try **Roller Fever** by Loyalty Freak Music |
| [Freesound](https://github.com/SoundSafari/CC0-1.0-Music/tree/main/freesound.org) | 59 CC0 selections from the SoundSafari mirror. Try **Fantasy classical themes** by theojt |
| [FreePD](https://github.com/0lhi/FreePD/tree/stream) | 1,033 CC0 tracks indexed by title and category, including electronic, epic, comedy, romance and world music |
| [OpenGameArt](https://github.com/zuujis-cc0/opengameart-music) | 5,916 CC0 recordings indexed by title, artist and collection, including acoustic, chiptune, ambient and orchestral music |
| [Wikimedia Commons](https://commons.wikimedia.org/) | Up to 20 live matches with all title words in the filename and explicit public-domain or CC0 and noncopyrighted labels |
| [librosa](https://github.com/librosa/data) | Public-domain and CC0 recordings in the live example index, including the US Army Strings excerpt of **Hungarian Dance No. 5** |

The bundled `cc0_tracks.tsv`, `open_music.tsv` and `vocal_classics.tsv` contain metadata only. Cadence searches 8,721 entries in these six collections locally. Rebuild the Free Music Archive, Freesound and Chosic selections with `python3 rebuild_open_music.py manifest.json` using the recursive Git tree for SoundSafari/CC0-1.0-Music (snapshot `655388f987eacf6d08d73080fcc3e727f267bfde`). Playing or downloading requires access to `raw.githubusercontent.com`. Cadence checks the live [CC0 license](https://creativecommons.org/publicdomain/zero/1.0/) and verifies the selected file against its indexed size and Git blob ID or SHA-256 digest before conversion. The OpenGameArt index is derived from the Zuujis CC0 mirror manifests and credits. Maintain the index by running `python3 rebuild_cc0.py` with network access to the GitHub API and raw files. This is optional and retrieves metadata only.

All-source searches also send query words to Commons and fetch the librosa index. Selecting Vocal classics, Free Music Archive, Chosic, Freesound, FreePD or OpenGameArt limits search to the local index. If one service is unreachable, Cadence shows available matches and a notice. Catalog labels are supplied by contributors and do not guarantee rights in every jurisdiction.

Cadence buffers one eligible recording, converts it to a 192 kbps MP3, checks the codec and starts playback. Playback alone keeps the audio temporarily. Choose **… → Download MP3** to keep it offline. This path loads no third-party player or advertising scripts. Editing the query cancels a pending lookup. If your browser blocks automatic playback, press **Play**.

Live search requires the Python server. Wikimedia requires HTTPS access to `commons.wikimedia.org` and `upload.wikimedia.org`. Each catalog can work independently. If a recording is unavailable, use **Add music** to import your own file.

## Music folder and library database

**Library → Music folder** scans music files in place at launch, including subfolders. Select **Rescan** after adding or changing files. On a Mac, use Finder’s **Go → Go to Folder** to open `~/Library/Application Support/Cadence/Music/`. To scan another folder in place instead, start the server with your chosen path.

```sh
python3 server.py --music-folder "$HOME/Music"
```

Scanned originals stay in place. The scanner skips symlinks, unreadable files and files larger than 64 MiB. It supports MP3, unprotected M4A, AAC, FLAC, Ogg, Opus, PCM WAV and AIFF. Cadence prepares a temporary 256 kbps MP3 on playback for other supported formats. This can take a moment and the prepared file must fit within 64 MiB. It reads embedded title, artist, album, duration and cover art when available. It reuses indexed metadata for unchanged files. A moved file can appear as a new track. Restoring the original path restores its playlist associations.

**Add music → Import music folder** makes one-time copies in Downloads from a folder you pick. The importer skips exact duplicates of previous folder imports. You can also import one file through **Add music**.

Cadence stores tracks, playlists, favorites, indexed metadata and artwork thumbnails in `Library.sqlite3` alongside the Music and Downloads folders. On Mac the database is at `~/Library/Application Support/Cadence/Library.sqlite3`. The first profile to open the upgraded app seeds the database. Other profiles use that shared library on subsequent launches. Separate older browser libraries do not merge automatically. If another session changes the library, reload before editing again. Close Cadence before backing up its data folder. Back up external music folders separately.

## Downloads

Open **Library → Downloads** to play saved songs and see where Cadence keeps them. **Download MP3** on a song and **Download** in search results write ordinary MP3 files with a track ID in each filename. Keep the ID so Cadence can recognize the file after a restart. On macOS, click **Show in Finder** or use **Go → Go to Folder** in Finder.

| System | MP3 folder |
| --- | --- |
| macOS | `~/Library/Application Support/Cadence/Downloads/` |
| Linux | `$XDG_DATA_HOME/Cadence/Downloads/` or `~/.local/share/Cadence/Downloads/` |
| Windows | `%LOCALAPPDATA%\Cadence\Downloads\` |

Local Cadence profiles under the same OS account share that folder. A fresh profile can play those files and use the shared playlists, favorites and source details. **MP3 on disk** indicates a file in the folder. **Browser copy** indicates browser-only storage, including older saves or sessions without access to the local server. Open the local version and choose **Download MP3** on a browser copy to save it to disk.

## Audio Converter

The shared converter detects file contents, including files with missing or unfamiliar extensions. In addition to common MP4, MOV, WebM, MKV, WAV, MP3, M4A, Ogg and FLAC files, it handles formats such as CAF, AU, Wave64, AC-3, WavPack, WMA and MPEG transport streams when supported by the installed FFmpeg build. **Add music** uses the same converter for non-MP3 files. Standalone browser support depends on browser codecs. Silent files, protected streams and media that require an external player cannot be converted directly.

Open **Library → Converter**. Paste a link or file into **Audio or video source**, click **Browse**, or drop a file onto the converter. Press Enter in the URL field or click **Convert & save** to convert the first audio track and save it to Downloads. Use a direct media URL or a page with an accessible media file you have permission to convert. For a playlist or podcast feed, choose one item when prompted and click the action again. YouTube and Spotify links offer playback in the Play link panel. Protected streams and sign-in pages cannot be extracted.

For a direct MP3 file download, open **Add music**, paste the URL and select **Convert link to MP3**. The local server reads a direct file once, even if its URL has no extension. On a page it checks HTML audio and video elements first, then explicit media downloads (`download` or `rel="enclosure"`), then Open Graph media. Download links must identify media by file extension, suggested filename or media type. Use **Converter** to choose among multiple items.

Some JavaScript players work directly from a pasted page URL. When the page has no standard media link, Cadence checks media elements for `data-src` and `data-setup`, reads Schema.org `AudioObject` and `VideoObject` content URLs, and recognizes simple inline `new Audio()`, `.src` and `setAttribute("src", …)` assignments. It can combine string constants within one script. Each inline script is limited to 128 KiB of text. Cadence checks the resulting links and redirects before downloading media.

Cadence never runs page scripts or loads external JavaScript. Players that calculate URLs through arbitrary code, require an API call or sign-in, or expose only blob URLs or streaming manifests need a separate media file. YouTube and Spotify links remain playback-only. You can convert a local export of your own recording.

- **Convert & save** extracts the audio and saves it for offline playback under **Library → Downloads**. Click **Play** to listen. With the local server, Cadence also writes an MP3 to the folder above.
- **Extract audio** prepares a temporary result. Choose **Save MP3 file** to export a file, or **Save to Library** to save the same result in Cadence without fetching the link again. You can do both. Changing the source or output settings, discarding the result or closing Cadence releases the temporary result. Saved songs stay in the library.
- **Remove file** returns to the link field. **Cancel** stops a pending extraction.

The default is the first audio track as a 192 kbps MP3. Choose **Audio track → Find tracks…** to inspect alternate language tracks. This reads the source once for inspection and again for extraction. MP3 and M4A offer 128, 192, 256 or 320 kbps. WAV and FLAC produce larger files. **Original (MKA)** exports the selected encoded track without transcoding and uses a 192 kbps MP3 copy for library playback. The app accepts sources up to 128 MiB and outputs under 64 MiB. Browser-only static mode supports MP3 conversion of browser-readable sources.

### Use your own YouTube export

Paste a single YouTube video URL under **Audio or video source**, select **MP3** and click **Extract audio**. Choose **Use my exported file** and select your local video or audio file. For your own upload you can obtain the file from [YouTube Studio](https://support.google.com/youtube/answer/56100). Cadence encodes only the supplied file. Click **Save to Library** to remember its MP3 under the video ID in your library.

After saving, paste that video link into **Play link** to play your copy, or submit it in **Converter** to export the saved MP3 at its stored bitrate. **Use my exported file** lets you supply a replacement. The newest saved copy takes priority. Playlists and Spotify URLs remain online references.

## Codex skill

Use `$extract-audio` in a Codex session opened in this project to convert a supplied audio/video file or authorized media URL. For example, ask `$extract-audio Save the second audio track from my video as an MP3 at 256 kbps.` The Converter and the skill share the FFmpeg engine in `audio_extract.py`. The app bundles its dependencies. The standalone command requires Python 3.11+ and FFmpeg and FFprobe 7+ for encoding and output verification.

The [skill instructions](.agents/skills/extract-audio/SKILL.md) cover other formats, selecting tracks, and supported public media links. The script can also run directly from this repository.

```sh
python3 -I -B .agents/skills/extract-audio/scripts/extract_audio.py "recording.wav" --high-quality -o "recording.mp3"
python3 -I -B .agents/skills/extract-audio/scripts/extract_audio.py "video.mov" --list-tracks
python3 -I -B .agents/skills/extract-audio/scripts/extract_audio.py "video.mov" --track 2 -o "recording.mp3"
```

Use `--high-quality` for 320 kbps or `--bitrate` for an explicit rate. Specify a trusted FFmpeg executable with `--ffmpeg PATH` if needed. The skill checks for FFprobe beside it and then on PATH. Converting an MP3 to MP3 without an explicit destination adds `-converted` to the name. The source file is preserved.

## Play YouTube and Spotify links

Paste a YouTube playlist URL in the main search field and press **Enter**. Cadence keeps you on the same page. To open a playlist without playing it, use `http://127.0.0.1:8000/#playlist=PLAYLIST_ID`, replacing `PLAYLIST_ID` with the value after `list=` in your link. The Mac source launcher also accepts the ID as its first argument. Click **Play** to load the official YouTube player.

The player can play full videos when YouTube permits embedding. Ads, sign-in requirements and regional restrictions may apply. Cadence learns titles as videos play. Search those titles later to replay saved videos. If the player has supplied a track list, **Next** can skip a blocked video. To use your own audio, choose **… → Use a local recording** on a video in the expanded playlist, select a library track or import a file, then restart the playlist. The original video stays in **Saved links**.

1. Click **Play link** beside **Import link**. Paste a YouTube video or playlist URL or a Spotify track, album or playlist URL to start playback. If typing the URL, press Enter. For Spotify, use the full `open.spotify.com` link.
2. Use **Add to playlist** or **Add to queue** under the player. **Saved links** lists references in your library. Closing the panel stops embedded playback.
3. To build a mix in one step, click **+** next to **Playlists** or use **Playlist options → New playlist**. Give it a name and paste up to 300 YouTube and Spotify URLs, one per line. Click **Create playlist**, then **Play**. Cadence keeps the first occurrence of each canonical URL. Use **Import link** to add one song to the open playlist without starting playback.

Both services require internet access and may require a click inside the player. Spotify may offer only a preview. Spotify albums and playlists stay in one embed. Use individual track URLs for a mixed queue and **Next** if the player does not report the end of a track. Adjust Spotify volume on your device. If the Spotify API is unavailable, use the embedded controls or the original link. To replace a Spotify ID with a recognizable title, use the song menu’s **Rename link** option.

- **File or link to MP3** accepts an explicit audio/video file or an authorized link. Select a bitrate and click **Download MP3**. The quick converter defaults to 320 kbps and uses the same local FFmpeg backend as the main Converter. For a YouTube link with a saved local MP3, it exports that copy without re-encoding. A higher bitrate cannot restore missing detail.

## Built-in ad filtering

Filtering starts on. Use **Play link → Ad blocker → Block known ad servers** to change it. Cadence remembers this preference in the current browser profile.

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

Desktop mode starts the local server itself. Stop any previous server on that port or choose another with `--port`. It needs a graphical desktop and a sandbox-capable Chromium installation. It uses a dedicated profile in `~/.cadence/browser`, so preferences and browser caches from other profiles stay separate. Closing the Cadence window ends this session.

Cadence checks the six advertising domains in `adblock/rules.json` and their subdomains. The desktop counter reports blocked requests in that window. A single ad can make several requests. Ads served from other hosts or delivered with the video may still play. Filtering leaves playlist entries intact and cannot enable YouTube downloads. If a video stops working, turn filtering off and reopen the video.

### Optional extension for regular tabs

The extension remains available under **Play link → Ad blocker → Optional browser extension** in the local web app. It runs independently of the built-in switch. On Chrome or Chromium 145+ with unpacked extensions allowed, open `chrome://extensions`, enable **Developer mode** and choose **Load unpacked**. Select the repository’s `adblock/` directory or the extracted ZIP folder, then refresh Cadence. Manage it from that same browser page. Its rules cover YouTube embeds on `127.0.0.1` and `localhost`, including other applications on those hosts.

## Supported links

| Paste a link to | What happens |
| --- | --- |
| A public MP3, M4A, WAV, Ogg, FLAC, MP4, WebM or similar file | Cadence saves the URL. At playback FFmpeg prepares the first audio stream. |
| A public page containing HTML audio, video, explicit media downloads, Open Graph media or supported player sources | Cadence reads the page and saves a reference. A single-media page is checked again at play time. Multiple media elements form a playlist. |
| A UTF-8 M3U, non-HLS M3U8, PLS or RSS/Atom podcast feed | Cadence creates a playlist from the listed files or enclosures. Relative paths resolve against the published document. |
| A Spotify track, album or playlist URL | Cadence saves a link and loads the official Spotify embed on play. |
| A YouTube video, Short, YouTube Music or playlist link | The official visible YouTube player loads on play. Links with a valid `list` parameter select the playlist. Remove that parameter to import just the video. |

YouTube playlists start as one linked entry. When the player returns up to 300 video IDs, Cadence expands them into songs and fills in titles as you play them. Otherwise the playlist stays in the embedded player. YouTube controls availability, advertising, buffering and embedding permissions. Playback requires internet access and may require an extra click. YouTube items have no MP3 or offline option.

Use only links you have permission to play or convert. Private pages, subscription catalogs, DRM, HLS and sites requiring JavaScript execution are unsupported outside the official YouTube and Spotify players. The backend does not sign into hosts or reuse browser cookies. Avoid sensitive links, since full source URLs can be saved in the library. An expired or deleted source may need to be imported again.

## Temporary and offline storage

- The browser sends a link to `POST /api/resolve` to read track or playlist details. Recognized direct file URLs and YouTube or Spotify IDs need no remote lookup. For other URLs Cadence inspects the response type and reads supported pages or playlist documents.
- Link conversion uses `POST /api/extract` with `discover: true` to retrieve and convert in one operation. The server returns audio with title and artist metadata when available, or a JSON collection for selection. A playlist lookup retrieves no tracks. The same source and redirect checks apply throughout.
- Selecting a remote file calls `POST /api/audio`. Only the requested file is prepared. Cadence buffers the complete selected file before playback, so large videos can take time to start. Click the loading spinner to cancel. A skip cancels pending playback as well.
- The server uses an anonymous in-memory file on Linux or an automatically deleted temporary file on other platforms. It sends the prepared MP3 with `Cache-Control: no-store`. Cadence releases the browser playback URL on track change, completion or page exit. Pausing keeps it available for seeking. The app shell cache excludes the media API.
- **Remove offline copy** deletes the shared MP3 and this profile’s cached audio, keeping the online source. **Delete local song** also removes the song from the shared playlists. Other profiles may retain cached audio. **Export MP3** saves a separate file to your chosen location. Importing a local file saves an offline copy. Clearing browser data leaves the MP3 folder and SQLite database intact, but can remove browser-only copies.

## Limits and networking

The backend accepts public HTTP and HTTPS URLs on standard ports. It checks destinations and redirects, pins validated public IPs and restricts FFmpeg to a supplied descriptor. Limits are 300 playlist entries, 2 MiB per document, 128 MiB per source and 64 MiB per audio output. Up to three backend jobs can run at once.

On a managed network that requires a trusted HTTP CONNECT proxy, set `HTTPS_PROXY` and pass `--proxy-host media.example.org` for each approved HTTPS source, redirect and CDN hostname. Only those exact hosts delegate DNS and public-address enforcement to the proxy. Use this option only with a proxy that blocks private destinations. Network policy must also permit the hosts. YouTube and Spotify playback uses the browser’s own network access.

## Verify

```sh
python3 -m unittest
python3 smoke_test.py
python3 converter_smoke.py
python3 converter_smoke.py --mac-storage
python3 library_smoke.py
python3 search_smoke.py
python3 playlist_smoke.py
python3 purchase_smoke.py
python3 access_smoke.py
python3 test_desktop.py
```

The unit and API tests use FFmpeg and FFprobe with synthetic media. The optional browser tests need Python Playwright and Chromium on PATH or its executable in `CHROMIUM`. They check playlist loading, skipping, cancellation, object URL cleanup, simulated YouTube and Spotify controls, bulk link playlists, simulated Commons lookup, playlist search, play without saving, MP3 verification, fresh-profile recovery from disk and offline title replay, panel layout and actions, file export, direct library downloads, track selection and offline replay. The desktop test exercises blocking in a simulated cross-origin player, permitted player assets, deceptive lookalike domains and saved toggle settings. The commands above make no live media requests.

The playlist test uses a simulated YouTube player and generated audio. To verify a specific URL and play an entire local recording in Chromium, run `python3 playlist_smoke.py --playlist 'YOUR_PLAYLIST_URL' --recording '/path/to/song.mp3'`. This exercises the playlist ID, navigation, saved files and the queue without reading actual playlist contents or contacting YouTube.

For a live check of the new search bar, run `python3 search_smoke.py --live`. It plays the CC0 recordings **Fantasy classical themes** by theojt and **Sparks** by Zane Little to the end at accelerated speed, checks their saved MP3s and replays from disk.

For an additional live test, run `python3 library_smoke.py --live`. It checks chart links and source filters, plays **Roller Fever**, **2 Hour Delay**, **Over There** and **Martini Sunset** to the end at accelerated speed, verifies the MP3s’ bitrates and durations against the originals, decodes them and replays **Over There** in a fresh browser after restarting the server without a catalog request. The test accepts the same repeatable `--proxy-host` option as the server.

Icons come from lucide-static. The Converter uses FFmpeg on the loopback server. Browser-only encoding uses @breezystack/lamejs. See `vendor/` for licenses.
