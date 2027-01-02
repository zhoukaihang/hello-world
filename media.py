"""Cadence link resolution and on-demand audio preparation."""

import json
import os
import re
import tempfile
import time
from contextlib import contextmanager
from urllib.parse import parse_qs, urlencode, urlsplit

from audio_extract import ExtractionError, extract_bytes
from catalog import filename, parse_document
from remote import LinkError, open_remote, validate_url

MEDIA = (
    ".mp3",
    ".wav",
    ".aac",
    ".m4a",
    ".m4v",
    ".mp4",
    ".webm",
    ".oga",
    ".ogg",
    ".opus",
    ".flac",
    ".mov",
    ".mkv",
    ".aiff",
    ".avi",
    ".mpg",
)
DOCUMENT_LIMIT = 2 * 1024 * 1024
SOURCE_LIMIT = 128 * 1024 * 1024
OUTPUT_LIMIT = 64 * 1024 * 1024
YOUTUBE = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "www.youtube-nocookie.com",
    "youtube-nocookie.com",
}


def spotify(url):
    """Return the official embed URI for a public Spotify link."""
    parts = urlsplit(url)
    if parts.hostname != "open.spotify.com":
        return None
    match = re.fullmatch(
        r"(?:/intl-[A-Za-z-]+)?(?:/embed)?(?:/user/[^/]+)?"
        r"/(track|album|playlist|episode|show)/([A-Za-z0-9]{22})/?",
        parts.path,
    )
    if not match:
        return None
    kind, key = match.groups()
    return {
        "spotifyUri": f"spotify:{kind}:{key}",
        "url": f"https://open.spotify.com/{kind}/{key}",
        "title": f"Spotify {kind}",
        "artist": "Spotify",
    }


def _spotify_title(reference, cancelled, *, filter_ads):
    """Ask Spotify's public oEmbed endpoint for the name. Playback works without it."""
    query = urlencode({"url": reference["url"]})
    try:
        with open_remote(
            f"https://open.spotify.com/oembed?{query}", filter_ads=filter_ads
        ) as (_, response):
            body = b"".join(_chunks(response, DOCUMENT_LIMIT, cancelled))
        title = json.loads(body).get("title")
    except (LinkError, ValueError, AttributeError):
        return reference
    if isinstance(title, str) and title.strip():
        reference["title"] = " ".join(title.split())[:160]
    return reference


def youtube(url):
    """Return official player IDs without accessing a video or its audio."""
    parts = urlsplit(url)
    if parts.hostname not in YOUTUBE:
        return None
    path = parts.path.strip("/").split("/")
    query = parse_qs(parts.query)
    video = None
    if parts.hostname in {"youtu.be", "www.youtu.be"}:
        video = path[0]
    elif path[0] == "watch":
        video = query.get("v", [None])[0]
    elif len(path) == 2 and path[0] in {"embed", "shorts", "live"}:
        video = path[1]
    playlist = query.get("list", [""])[0]
    if re.fullmatch(r"[A-Za-z0-9_-]{2,128}", playlist):
        return {
            "playlistId": playlist,
            "url": f"https://www.youtube.com/playlist?list={playlist}",
            "title": "YouTube playlist",
            "artist": "YouTube",
        }
    if video and re.fullmatch(r"[A-Za-z0-9_-]{11}", video):
        return {
            "videoId": video,
            "url": f"https://www.youtube.com/watch?v={video}",
            "title": f"YouTube · {video}",
            "artist": "YouTube",
        }
    raise LinkError("Paste a YouTube video or playlist link.")


def _check_source(url):
    host = urlsplit(url).hostname
    if host in YOUTUBE or host.endswith((".youtube.com", ".googlevideo.com")):
        raise LinkError("YouTube links play in the embedded player only.")
    if host in {"open.spotify.com", "spotify.link", "music.apple.com"}:
        raise LinkError(
            "Subscription catalogs are unsupported. Use a public media page or playlist."
        )


def _is_media(url, mime):
    if (
        "mpegurl" in mime
        or "scpls" in mime
        or urlsplit(url).path.lower().endswith((".m3u", ".m3u8", ".pls"))
    ):
        return False
    return (
        mime.startswith(("audio/", "video/"))
        or mime
        in (
            "application/ogg",
            "application/mp4",
            "application/octet-stream",
            "binary/octet-stream",
        )
        or (not mime and urlsplit(url).path.lower().endswith(MEDIA))
    )


def _content_type(response):
    return response.getheader("Content-Type", "").split(";")[0].lower().strip()


def _chunks(response, limit, cancelled):
    message = f"The source exceeds the {limit // 1048576} MiB limit."
    size = response.getheader("Content-Length")
    if size is not None and (
        not size.isdecimal() or len(size) > 12 or int(size) > limit
    ):
        raise LinkError(message)
    deadline = time.monotonic() + (90 if limit == SOURCE_LIMIT else 20)
    count = 0
    while True:
        if cancelled():
            raise ConnectionAbortedError
        if time.monotonic() >= deadline:
            raise LinkError("The source took too long to load.")
        chunk = response.read1(65536)
        if not chunk:
            if size and count != int(size):
                raise LinkError("The host ended the download early.")
            return
        count += len(chunk)
        if count > limit:
            raise LinkError(message)
        yield chunk


def _single(track):
    return {
        "kind": (
            "playlist"
            if "playlistId" in track
            or track.get("spotifyUri", "").startswith(
                ("spotify:playlist:", "spotify:album:", "spotify:show:")
            )
            else "track"
        ),
        "title": track["title"],
        "tracks": [track],
    }


def resolve(url, cancelled=lambda: False, *, filter_ads=True):
    url = validate_url(url, filter_ads=filter_ads)
    reference = youtube(url)
    if reference:
        return _single(reference)
    if reference := spotify(url):
        return _single(_spotify_title(reference, cancelled, filter_ads=filter_ads))
    _check_source(url)
    direct = _single({"url": url, "title": filename(url)})
    if urlsplit(url).path.lower().endswith(MEDIA):
        return direct
    # Inspect only the supplied document, never the items it references.
    with open_remote(url, filter_ads=filter_ads) as (final, response):
        if reference := youtube(final):
            return _single(reference)
        if reference := spotify(final):
            return _single(reference)
        _check_source(final)
        mime = _content_type(response)
        if _is_media(final, mime):
            return direct
        body = b"".join(_chunks(response, DOCUMENT_LIMIT, cancelled))
        result = parse_document(final, mime, body)
    for track in result["tracks"]:
        if reference := youtube(track["url"]):
            track.update(reference, title=track["title"])
        elif reference := spotify(track["url"]):
            track.update(reference, title=track["title"])
        elif result["kind"] == "track":
            # Refresh the publisher's media URL each time the page is played.
            track["url"] = url
    return result


def _read_source(url, target, cancelled, *, filter_ads):
    # One HTML page may point to a file. Never let FFmpeg fetch a URL itself.
    for depth in range(2):
        _check_source(url)
        with open_remote(url, filter_ads=filter_ads) as (final, response):
            _check_source(final)
            mime = _content_type(response)
            if _is_media(final, mime):
                for chunk in _chunks(response, SOURCE_LIMIT, cancelled):
                    target.write(chunk)
                return mime
            if depth:
                break
            page = parse_document(
                final, mime, b"".join(_chunks(response, DOCUMENT_LIMIT, cancelled))
            )
            if page["kind"] != "track":
                raise LinkError("Import this playlist first, then select a song.")
            url = page["tracks"][0]["url"]
    raise LinkError("This link did not lead to an audio or video file.")


@contextmanager
def _temporary_input():
    # MP4 files can store their index at the end. Use a seekable, anonymous
    # descriptor, in RAM on Linux and automatically deleted elsewhere.
    if hasattr(os, "memfd_create"):
        with os.fdopen(os.memfd_create("cadence-input"), "w+b") as handle:
            yield handle
    else:
        with tempfile.TemporaryFile() as handle:
            yield handle


@contextmanager
def open_media_input(url, cancelled=lambda: False, *, filter_ads=True):
    """Expose a single validated source as an anonymous, seekable input."""
    url = validate_url(url, filter_ads=filter_ads)
    with _temporary_input() as source:
        mime = _read_source(url, source, cancelled, filter_ads=filter_ads)
        source.seek(0)
        yield source, mime


def prepare_audio(url, cancelled=lambda: False, *, filter_ads=True, bitrate=None):
    """Prepare only the selected track. No media paths or persistent cache."""
    return extract_link(url, cancelled, filter_ads=filter_ads, bitrate=bitrate)


def extract_link(
    url, cancelled=lambda: False, *, filter_ads=True, fmt="mp3", track=1, bitrate=192
):
    with open_media_input(url, cancelled, filter_ads=filter_ads) as (source, mime):
        return _extract(source, cancelled, fmt, track, bitrate, mime=mime)


def convert_file(
    stream, size, cancelled=lambda: False, *, fmt="mp3", track=1, bitrate=192
):
    """Read exactly the declared file bytes without trusting a name or media type."""
    if not 0 < size <= SOURCE_LIMIT:
        raise LinkError("Choose a non-empty audio or video file up to 128 MiB.")
    deadline = time.monotonic() + 90
    with _temporary_input() as source:
        while size:
            if cancelled():
                raise ConnectionAbortedError
            if time.monotonic() >= deadline:
                raise LinkError("The file took too long to load. Try a smaller file.")
            chunk = stream.read1(min(65536, size))
            if not chunk:
                raise LinkError("The file upload ended early. Select the file again.")
            source.write(chunk)
            size -= len(chunk)
        return _extract(source, cancelled, fmt, track, bitrate)


def _extract(source, cancelled, fmt, track, bitrate, *, mime=None):
    try:
        return extract_bytes(
            source,
            fmt=fmt,
            track=track,
            bitrate=bitrate,
            limit=OUTPUT_LIMIT,
            cancelled=cancelled,
            copy_mp3=fmt == "mp3" and mime == "audio/mpeg" and bitrate is None,
        )
    except ExtractionError as exc:
        raise LinkError(str(exc)) from exc
