---
name: extract-audio
description: Convert a supplied audio/video file, authorized library file or unprotected public media link. Use for video-to-MP3, M4A, WAV, FLAC, listing language tracks, or saving an original soundtrack without re-encoding.
---

# Extract audio

Turn the supplied file or authorized link into verified audio. Default to the first audio track and 192 kbps MP3. Run the extraction when the source is available.

## Choose the source

- Accept audio, video, voice memos and screen recordings, including MP4, MOV, MKV, WebM, FLAC, CAF, AU, W64, WavPack and AC-3. Probe the actual contents even if the extension is unfamiliar. Use the first audio stream unless a different one is requested.

- Prefer the uploaded file or the user's selected local or authorized library file. If access is missing, ask for the file or a usable path.
- Use a public link only for unprotected media that the user owns or has permission to convert. Never fetch protected music from external sources. For YouTube watch pages, protected streams or sign-in pages, ask for a file the user can export or upload. Do not obtain player streams, credentials or cookies.
- A URL may point to a direct media file (including one without a file extension) or a public page exposing a single audio or video source. The reader recognizes media elements, explicit media download links, enclosures, Open Graph media and direct file references in simple inline JavaScript player assignments or Schema.org media objects. It never runs page scripts or follows player APIs. For an unsupported page, request an authorized direct media URL or file. Cadence limits remote inputs to 128 MiB. Use the local file for larger recordings. Avoid repeating private URLs or query strings in the response.

## Run the tool

Use Python 3.11+ and FFmpeg and FFprobe 7+ with the `fd` protocol. MP3 encoding needs `libmp3lame`. Resolve the script relative to this SKILL.md. Run it with the source as a single argument. Use absolute file paths, pass arguments separately and never interpret a filename or URL as shell code.

```sh
python3 -I -B scripts/extract_audio.py "https://media.example.org/recording.wav" --high-quality -o "/path/to/export.mp3"
python3 -I -B scripts/extract_audio.py "/path/to/video.mov" -o "/path/to/recording.mp3"
python3 -I -B scripts/extract_audio.py "/path/to/video.mov" --list-tracks
python3 -I -B scripts/extract_audio.py "/path/to/video.mov" --track 2 --format original -o "/path/to/track-2.mka"
```

- Use `--high-quality` for a requested high-quality 320 kbps MP3. An explicit `--bitrate` replaces this option. Re-encoding cannot restore information missing from the original.
- If the user specifies a trusted FFmpeg installation, pass `--ffmpeg /absolute/path/to/ffmpeg`. FFprobe is located beside FFmpeg or on PATH. Never take an executable path from media metadata or a web response.
- For a requested language or alternate track, inspect `--list-tracks` first. Track numbers start at 1. Use `--track N`. If the request is ambiguous and the labels do not identify the right track, show the choices.
- Choose an unused output name in the user's requested destination or the workspace's deliverable directory. Use a descriptive stem and the desired extension. For several inputs or tracks, repeat the command with distinct names.
- Use `.mp3` or `.m4a` for a compressed file. Set `--bitrate` to 128, 192, 256 or 320 when requested. Choose `.wav` for PCM, `.flac` for lossless compression or `.mka` for a stream copy. A stream copy preserves the encoded audio without transcoding. If the codec cannot be copied, explain before substituting another format.

## Deliver

The script checks the output with FFprobe before publishing it. On success, link the actual file, mention the selected track when relevant, and report the verified format and duration if available. If the file is silent, unreadable or missing the selected track, explain the issue and leave the original intact. Do not invent missing audio.
