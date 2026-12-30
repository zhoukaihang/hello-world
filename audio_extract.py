"""Cadence and the extract-audio skill share one bounded, local FFmpeg pipeline."""

import re
import subprocess
import tempfile
import time
from pathlib import Path

# Exclude manifests and external references. Both tools get only a seekable
# descriptor, even when the user supplies a URL or a filename with punctuation.
DEMUXERS = (
    "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,asf,flv,mpeg,mpegts,mxf,"
    "ogg,rm,dv,nut,bink,smacker,wtv,gxf,ivf,4xm,roq,mp3,aac,wav,flac,aiff,"
    "caf,au,w64,amr,ac3,eac3,dts,truehd,mlp,ape,wv,tta,mpc,mpc8,tak,"
    "dsf,iff,ircam,nistsphere,sox,voc,oma,loas,smjpeg,swf,daud"
)
INPUT = [
    "-protocol_whitelist",
    "fd",
    "-format_whitelist",
    DEMUXERS,
    "-fd",
    "0",
    "-i",
    "fd:",
]
# Extension, encoder, and the codec name FFprobe returns.
FORMATS = {
    "mp3": (".mp3", "libmp3lame", "mp3"),
    "m4a": (".m4a", "aac", "aac"),
    "wav": (".wav", "pcm_s16le", "pcm_s16le"),
    "flac": (".flac", "flac", "flac"),
    "original": (".mka", "copy", None),
}


class ExtractionError(Exception):
    pass


MIME = {
    "mp3": "audio/mpeg",
    "m4a": "audio/mp4",
    "wav": "audio/wav",
    "flac": "audio/flac",
    "original": "audio/x-matroska",
}
BITRATES = (128, 192, 256, 320)


def run(command, source, timeout, message, *, cancelled=lambda: False, report=False):
    source.seek(0)
    try:
        proc = subprocess.Popen(
            command, stdin=source, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
    except FileNotFoundError:
        raise ExtractionError(
            "Install FFmpeg 7 or later with the fd protocol and MP3 encoder."
        ) from None
    with proc:
        deadline = time.monotonic() + timeout
        try:
            while True:
                if cancelled():
                    raise ConnectionAbortedError
                if time.monotonic() >= deadline:
                    raise ExtractionError(
                        "Audio processing timed out. Try a shorter video."
                    )
                try:
                    data, errors = proc.communicate(timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if proc.poll() is None:
                proc.kill()
    if proc.returncode:
        if b"matches no streams" in errors:
            raise ExtractionError(
                "No audio found for that track. Check the video and audio track."
            )
        if b"Option fd not found" in errors or b"Unrecognized option 'fd'" in errors:
            raise ExtractionError(
                "Use FFmpeg and FFprobe 7 or newer with the fd protocol."
            )
        raise ExtractionError(message)
    return errors if report else data


def list_tracks(source, cancelled, *, metadata=None):
    # Map all audio into FFmpeg's null muxer. Its output stream list establishes
    # the audio-only order used by 0:a:N, without another executable on Mac.
    report = run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-nostats",
            "-v",
            "info",
            "-max_alloc",
            "67108864",
            *INPUT,
            "-map",
            "0:a",
            "-c:a",
            "copy",
            "-t",
            "0",
            "-f",
            "null",
            "-",
        ],
        source,
        30,
        "Cannot read the audio tracks. Check the media format.",
        cancelled=cancelled,
        report=True,
    )
    if metadata is not None:
        header = report.split(b"Stream mapping:", 1)[0].decode("utf-8", "replace")
        for name, value in re.findall(r"^ {4,8}(title|artist|album) +: (.+)$", header, re.I | re.M):
            metadata[name.lower()] = value.strip()[:250]
        duration = re.search(r"^  Duration: (\d+):(\d+):([\d.]+),", header, re.M)
        if duration:
            h, m, sec = duration.groups()
            metadata["duration"] = int(h) * 3600 + int(m) * 60 + float(sec)
        if "(attached pic)" in header:
            metadata["picture"] = True
    output = report.rsplit(b"Output #0,", 1)[-1].decode("utf-8", "replace")
    tracks = []
    for match in re.finditer(
        r"^  Stream #0:(\d+)(?:\(([\w-]{1,20})\))?: Audio: ([\w-]+)",
        output,
        re.MULTILINE,
    ):
        index, language, codec = match.groups()
        if int(index) == len(tracks):
            tracks.append(
                {"number": len(tracks) + 1, "language": language or "", "codec": codec}
            )
    if not tracks:
        raise ExtractionError(
            "Could not list audio tracks. Try extracting the first track."
        )
    return tracks


def encode(
    source,
    target,
    fmt,
    track,
    bitrate,
    *,
    cancelled=lambda: False,
    timeout=3600,
    limit=None,
    copy_mp3=False,
    ffmpeg="ffmpeg",
):
    if fmt not in FORMATS or type(track) is not int or track < 1:
        raise ExtractionError("Choose a valid format and audio track.")
    if bitrate is not None and (type(bitrate) is not int or bitrate not in BITRATES):
        raise ExtractionError("Choose a supported bitrate.")
    options = ["-c:a", "copy" if copy_mp3 else FORMATS[fmt][1]]
    if fmt in ("mp3", "m4a") and not copy_mp3:
        options += [
            "-b:a",
            f"{bitrate or 192}k",
            "-ar",
            "44100",
            "-af",
            "aformat=channel_layouts=mono|stereo",
        ]
    if limit is not None:
        options += ["-fs", str(limit)]
    destination = ["-f", "mp3", "pipe:1"] if target is None else [str(target)]
    return run(
        [
            ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-v",
            "error",
            "-xerror",
            "-abort_on",
            "empty_output",
            "-n",
            "-max_alloc",
            "67108864",
            "-threads",
            "1",
            *INPUT,
            "-map",
            f"0:a:{track - 1}",
            "-vn",
            "-sn",
            "-dn",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-threads",
            "1",
            *options,
            *destination,
        ],
        source,
        timeout,
        "Could not copy this codec into MKA. Try FLAC or WAV."
        if fmt == "original"
        else "No readable audio track found. Check the file format and FFmpeg installation.",
        cancelled=cancelled,
    )


LIMIT_ERROR = "The converted audio exceeds the 64 MiB limit. Choose a smaller file or a lower bitrate."


def extract_bytes(source, *, fmt, track, bitrate, limit, cancelled, copy_mp3=False):
    if fmt == "tracks":
        return {"tracks": list_tracks(source, cancelled)}
    options = {"limit": limit, "cancelled": cancelled, "timeout": 90}
    if fmt == "mp3":
        data = encode(source, None, fmt, track, bitrate, copy_mp3=copy_mp3, **options)
    else:
        # Seekable output is required for M4A and for accurate WAV headers.
        with tempfile.TemporaryDirectory(prefix="cadence-audio-") as tmp:
            target = Path(tmp) / ("audio" + FORMATS[fmt][0])
            try:
                encode(source, target, fmt, track, bitrate, **options)
            except ExtractionError:
                # A large header alone can hit -fs before the first audio packet.
                if target.exists() and target.stat().st_size >= limit:
                    raise ExtractionError(LIMIT_ERROR) from None
                raise
            with target.open("rb") as handle:
                data = handle.read(limit)
    if not data:
        raise ExtractionError("This video has no readable audio.")
    if len(data) >= limit:
        raise ExtractionError(LIMIT_ERROR)
    # The app bundle has FFmpeg but may not include FFprobe. Check exports
    # before publishing them, leaving low-latency stream copies alone.
    if fmt == "mp3" and not copy_mp3:
        with tempfile.TemporaryFile() as output:
            output.write(data)
            streams = list_tracks(output, cancelled)
        if len(streams) != 1 or streams[0]["codec"] != "mp3":
            raise ExtractionError("Could not verify the converted MP3.")
    return data
