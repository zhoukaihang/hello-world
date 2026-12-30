#!/usr/bin/env python3
"""Convert a local audio/video file or an authorized media URL using FFmpeg and FFprobe 7+."""

import argparse
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

# A packaged skill includes its dependencies. In the Cadence checkout, use
# the application's modules so fixes apply to the CLI and Converter together.
HERE = Path(__file__).resolve().parent
HELPERS = HERE / "cadence"
if (
    not HELPERS.is_dir()
    and len(HERE.parents) >= 4
    and HERE.parents[2].name == ".agents"
):
    HELPERS = HERE.parents[3]
if not (HELPERS / "audio_extract.py").is_file():
    sys.exit("Reinstall the complete extract-audio skill with its Cadence helpers.")
sys.path.insert(0, str(HELPERS))
from audio_extract import BITRATES, FORMATS, INPUT, ExtractionError, encode, run


@contextmanager
def open_input(value, remote):
    if not remote:
        path = Path(value).expanduser()
        if not path.is_file():
            raise ExtractionError(
                "Choose a local audio or video file or a public HTTP(S) media link."
            )
        with path.open("rb") as source:
            yield source
        return

    from media import open_media_input
    from remote import LinkError

    try:
        with open_media_input(value) as (source, _mime):
            yield source
    except LinkError as exc:
        raise ExtractionError(str(exc)) from None
    except http.client.HTTPException:
        raise ExtractionError(
            "The media host ended the transfer unexpectedly."
        ) from None


def probe(source, ffprobe, verify=False):
    raw = run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name,channels,sample_rate,nb_read_packets:stream_tags=language:format=duration",
            "-of",
            "json",
            *(["-count_packets"] if verify else []),
            *INPUT,
        ],
        source,
        120 if verify else 30,
        "Cannot read the media. Check its format, encryption and file integrity.",
    )
    return json.loads(raw)


def describe(stream):
    fields = [stream.get("codec_name", "unknown codec")]
    if language := stream.get("tags", {}).get("language"):
        fields.append(ascii(language)[:32])
    if channels := stream.get("channels"):
        fields.append(f"{channels} ch")
    if rate := stream.get("sample_rate"):
        fields.append(f"{rate} Hz")
    return " · ".join(fields)


def destination(args, remote):
    target = Path(args.output).expanduser() if args.output else None
    fmt = args.format
    if not fmt and target:
        fmt = next(
            (k for k, v in FORMATS.items() if v[0] == target.suffix.lower()), None
        )
    fmt = fmt or "mp3"
    suffix = FORMATS[fmt][0]
    if not target:
        base = Path("audio") if remote else Path(args.input).expanduser()
        target = base.with_suffix(suffix)
        if not remote and base.suffix.lower() == suffix:
            target = base.with_name(base.stem + "-converted" + suffix)
    if target.suffix.lower() != suffix:
        raise ExtractionError(
            f"Use an output filename ending in {suffix} for {fmt} audio."
        )
    if args.bitrate and fmt not in ("mp3", "m4a"):
        raise ExtractionError("Bitrate applies only to MP3 and M4A.")
    if target.exists() or target.is_symlink():
        raise ExtractionError("Output already exists. Choose a different path with -o.")
    if not target.parent.is_dir():
        raise ExtractionError("Choose an existing output directory.")
    return target.absolute(), fmt


def extract(source, track, stream, target, fmt, bitrate, ffmpeg, ffprobe):
    expected = FORMATS[fmt][2]
    # Publish only a verified file. Linking from the same directory cannot
    # overwrite another writer's output, even if it appeared during encoding.
    with tempfile.TemporaryDirectory(
        dir=target.parent, prefix=".extract-audio-"
    ) as tmp:
        stage = Path(tmp) / ("audio" + FORMATS[fmt][0])
        encode(source, stage, fmt, track, bitrate, ffmpeg=ffmpeg)
        with stage.open("rb") as result:
            info = probe(result, ffprobe, verify=True)
        streams = info.get("streams", [])
        if (
            len(streams) != 1
            or streams[0].get("codec_type") != "audio"
            or streams[0].get("codec_name") != (expected or stream.get("codec_name"))
            or not int(streams[0].get("nb_read_packets", 0))
        ):
            raise ExtractionError(
                "The result did not contain the expected audio track."
            )
        os.link(stage, target)
        duration = info.get("format", {}).get("duration")
        length = f" · {float(duration):.2f} s" if duration else ""
        print(
            f"{target}\nTrack {track} · {describe(streams[0])}{length} · {target.stat().st_size} bytes"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input", metavar="INPUT", help="Audio/video file or authorized public media URL"
    )
    parser.add_argument(
        "-o",
        "--output",
        help="New output path, defaults to adjacent MP3 or audio.mp3 for URLs",
    )
    parser.add_argument(
        "--format",
        choices=FORMATS,
        help="Infer from output extension, or use original for an MKA stream copy",
    )
    parser.add_argument(
        "-f", "--ffmpeg", metavar="PATH",
        help="Path to a trusted FFmpeg executable. Look for FFprobe beside it first.",
    )
    quality = parser.add_mutually_exclusive_group()
    quality.add_argument(
        "--high-quality", dest="bitrate", action="store_const", const=320,
        help="Use the 320 kbps preset for MP3 or M4A",
    )
    quality.add_argument(
        "--bitrate",
        type=int,
        choices=BITRATES,
        help="MP3 or M4A kbps, default 192",
    )
    parser.add_argument(
        "--list-tracks",
        action="store_true",
        help="List the audio tracks without writing a file",
    )
    parser.add_argument(
        "--track", type=int, default=1, help="Audio track number, starting at 1"
    )
    args = parser.parse_args()
    if args.track < 1:
        parser.error("Audio track numbers start at 1.")
    ffmpeg = shutil.which(os.path.expanduser(args.ffmpeg or "ffmpeg"))
    if not ffmpeg:
        parser.error("Install FFmpeg 7+ or specify its executable with --ffmpeg.")
    sibling = Path(ffmpeg).absolute().with_name(
        "ffprobe.exe" if os.name == "nt" else "ffprobe"
    )
    ffprobe = shutil.which(str(sibling)) or shutil.which("ffprobe")
    if not ffprobe:
        parser.error("Install FFprobe 7+ alongside FFmpeg or on PATH.")
    remote = args.input.lower().startswith(("https://", "http://"))
    try:
        if not args.list_tracks:
            target, fmt = destination(args, remote)
        with open_input(args.input, remote) as source:
            tracks = [
                s
                for s in probe(source, ffprobe).get("streams", [])
                if s.get("codec_type") == "audio"
            ]
            if not tracks:
                raise ExtractionError("This file has no audio tracks.")
            if args.list_tracks:
                for i, stream in enumerate(tracks, 1):
                    print(f"Track {i} · {describe(stream)}")
                return
            if args.track > len(tracks):
                raise ExtractionError(
                    f"Audio track {args.track} unavailable. Found {len(tracks)} audio track(s)."
                )
            extract(
                source, args.track, tracks[args.track - 1], target, fmt, args.bitrate,
                ffmpeg, ffprobe,
            )
    except subprocess.TimeoutExpired:
        parser.exit(1, "Audio processing timed out. Try a shorter recording.\n")
    except (ExtractionError, OSError, ValueError) as exc:
        parser.exit(1, f"Could not extract audio. {exc}\n")


if __name__ == "__main__":
    main()
