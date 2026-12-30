"""Read public media references from a single document, without following them."""

import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

from player_sources import player_setup, player_sources
from remote import LinkError, check_media_source, validate_url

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
    ".mpeg", ".ts", ".mts", ".m2ts", ".mxf", ".vob", ".dv", ".wmv", ".asf",
    ".flv", ".3gp", ".3g2", ".mka", ".m4b", ".weba", ".ogv", ".wma", ".mp2",
    ".aif", ".aifc", ".caf", ".au", ".w64", ".amr", ".ac3", ".eac3", ".dts",
    ".ape", ".wv", ".tta", ".mpc", ".tak", ".dsf", ".voc", ".spx",
)
MAX_TRACKS = 300


def _text(value):
    return " ".join((value or "").split())[:160]


def filename(url: str) -> str:
    parts = urlsplit(url)
    name = unquote(parts.path.rstrip("/").rsplit("/", 1)[-1])
    return _text(name.rsplit(".", 1)[0]) or _text(parts.hostname) or "Untitled"


def _check_size(collection):
    if len(collection) > MAX_TRACKS:
        raise LinkError(f"Import up to {MAX_TRACKS} tracks at a time.")


def _track(base, src, title="", artist=""):
    if not src.strip() or src.strip().startswith("#"):
        raise LinkError("The document contains an empty media link.")
    try:
        url = validate_url(urljoin(base, src.strip()))
    except ValueError as exc:
        raise LinkError(
            "The document contains an invalid or unsupported media link."
        ) from exc
    track = {"url": url, "title": _text(title) or filename(url)}
    if author := _text(artist):
        track["artist"] = author
    return track


def _m3u(url, text):
    title = pending = ""
    tracks = []
    for line in text.splitlines():
        line = line.strip()
        tag, _, value = line.partition(":")
        if tag.upper().startswith("#EXT-X-"):
            raise LinkError(
                "HLS streams are unsupported. Use a playlist of individual files."
            )
        if tag.upper() == "#PLAYLIST":
            title = value
        elif tag.upper() == "#EXTINF":
            pending = value.partition(",")[2]
        elif line and not line.startswith("#"):
            tracks.append(_track(url, line, pending))
            _check_size(tracks)
            pending = ""
    return title, tracks


def _pls(url, text):
    entries = {}
    for line in text.splitlines():
        key, _, value = line.partition("=")
        match = re.fullmatch(r"(file|title)([0-9]{1,6})", key.strip().lower())
        if match:
            field, index = match.groups()
            entries.setdefault(int(index), {})[field] = value.strip()
            _check_size(entries)
    return "", [
        _track(url, entry["file"], entry.get("title"))
        for _, entry in sorted(entries.items())
        if entry.get("file")
    ]


def _feed(url, text):
    if re.search(r"<!\s*(DOCTYPE|ENTITY)\b", text, re.IGNORECASE):
        raise LinkError("Feed declarations and external entities are unsupported.")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise LinkError("This feed is not valid XML.") from exc
    channel = root.find("{*}channel")
    if channel is None:
        channel = root
    base_attr = "{http://www.w3.org/XML/1998/namespace}base"
    base = urljoin(url, root.get(base_attr, ""))
    if channel is not root:
        base = urljoin(base, channel.get(base_attr, ""))
    base = validate_url(base)
    tracks = []
    for item in channel:
        if item.tag.split("}")[-1] not in ("entry", "item"):
            continue
        for link in item:
            tag = link.tag.split("}")[-1]
            if tag == "enclosure":
                src = link.get("url")
            elif tag == "link" and link.get("rel") == "enclosure":
                src = link.get("href")
            else:
                continue
            mime = link.get("type", "").lower()
            if not src or mime.startswith(("image/", "text/")):
                continue
            author = item.findtext("{*}author/{*}name") or item.findtext("{*}author")
            item_url = urljoin(base, item.get(base_attr, ""))
            tracks.append(_track(item_url, src, item.findtext("{*}title"), author))
            _check_size(tracks)
            break
    return channel.findtext("{*}title"), tracks


class _Page(HTMLParser):
    """Read explicit media, download links and Open Graph metadata."""

    def __init__(self):
        super().__init__()
        self.base = ""
        self.meta = {}
        self.title_parts = []
        self.in_title = False
        self.hidden = None
        self.media = []
        self.downloads = {}
        self.scripts = []
        self.script_type = None
        self.selectors = set()
        self.element = None

    def handle_starttag(self, tag, attrs):
        if self.hidden:
            return
        download = tag == "a" and any(k == "download" for k, _ in attrs)
        attrs = {k: v.strip() for k, v in attrs if v}
        if tag in ("iframe", "template", "noscript"):
            self.hidden = tag
        elif tag == "script" and "src" not in attrs:
            self.script_type = attrs.get("type", "").partition(";")[0].strip().lower()
        elif tag == "base" and not self.base:
            self.base = attrs.get("href", "")
        elif tag == "title":
            self.in_title = True
        elif tag == "meta":
            key = attrs.get("property", attrs.get("name", "")).lower()
            self.meta.setdefault(key, attrs.get("content", ""))
        elif download or (
            tag in ("link", "a") and "enclosure" in attrs.get("rel", "").lower().split()
        ):
            src = attrs.get("href", "")
            mime = attrs.get("type", "").lower().partition(";")[0].strip()
            if src and (
                urlsplit(src).path.lower().endswith(MEDIA)
                or attrs.get("download", "").lower().endswith(MEDIA)
                or mime.startswith(("audio/", "video/"))
                or mime in ("application/ogg", "application/mp4")
            ):
                self.downloads.setdefault(src, {**attrs, "src": src})
                _check_size(self.downloads)
        elif tag in ("audio", "video"):
            self.selectors.add(tag)
            if attrs.get("id"):
                self.selectors.add("#" + attrs["id"])
            self.element = attrs
            self.media.append(attrs)
            _check_size(self.media)
        elif tag == "source" and self.element is not None:
            # Multiple <source> tags are alternative encodings of the same track.
            for key in ("src", "data-src"):
                if attrs.get(key):
                    self.element.setdefault(key, attrs[key])

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden:
                self.hidden = None
        elif tag == "script":
            self.script_type = None
        elif tag == "title":
            self.in_title = False
        elif tag in ("audio", "video"):
            self.element = None

    def handle_data(self, data):
        if self.script_type is not None:
            self.scripts.append((self.script_type, data))
        elif self.in_title:
            self.title_parts.append(data)

    def _player_media(self):
        for element in self.media:
            src = element.get("data-src") or player_setup(element.get("data-setup", ""))
            if src:
                yield {**element, "src": src}
        yield from player_sources(self.scripts, self.selectors)

    def read(self, url, text):
        self.feed(text)
        self.close()
        base = validate_url(urljoin(url, self.base))
        title = self.meta.get("og:title") or "".join(self.title_parts)
        artist = _text(self.meta.get("author"))
        media = [m for m in self.media if m.get("src")]
        if not media:
            media = list(self.downloads.values())
        if not media:
            for key in ("og:audio", "og:video"):
                if self.meta.get(key + ":type", "").lower().startswith("text/html"):
                    continue
                src = (
                    self.meta.get(key + ":secure_url")
                    or self.meta.get(key + ":url")
                    or self.meta.get(key)
                )
                if src:
                    media.append({"src": src})
                    break
        # Inline initializers are a fallback. A page with an ordinary HTML
        # source never gains extra tracks from scripts or metadata.
        if not media:
            unique = {}
            for count, item in enumerate(self._player_media(), 1):
                if count > MAX_TRACKS:
                    raise LinkError(f"Import up to {MAX_TRACKS} tracks at a time.")
                src = validate_url(urljoin(base, item["src"].strip()))
                check_media_source(src)
                if urlsplit(src).path.lower().endswith((".m3u", ".m3u8", ".mpd", ".pls")):
                    raise LinkError("Stream manifests are unsupported. Choose a direct media file.")
                unique.setdefault(src, item)
            media = list(unique.values())
        tracks = []
        for item in media:
            name = item.get("title") or item.get("aria-label") or item.get("data-title")
            if not name and len(media) == 1:
                name = title
            tracks.append(_track(base, item["src"], name, artist))
        return title, tracks


def parse_document(url: str, content_type: str, body: bytes) -> dict:
    url = validate_url(url)
    path = urlsplit(url).path.lower()
    mime = content_type.partition(";")[0].lower().strip()
    try:
        text = body.decode("utf-8-sig").strip()
    except UnicodeDecodeError as exc:
        raise LinkError("Use a UTF-8 playlist, feed or web page.") from exc
    if "\x00" in text:
        raise LinkError("This document is not a supported media page or playlist.")
    kind = "playlist"
    try:
        if text.startswith("<"):
            if re.search(r"<(?:rss|feed|\w+:feed)\b", text, re.IGNORECASE):
                title, tracks = _feed(url, text)
            else:
                title, tracks = _Page().read(url, text)
                if len(tracks) == 1:
                    kind = "track"
        elif (
            path.endswith(".pls")
            or "scpls" in mime
            or text[:10].lower() == "[playlist]"
        ):
            title, tracks = _pls(url, text)
        elif (
            path.endswith((".m3u", ".m3u8"))
            or "mpegurl" in mime
            or text[:7].upper() == "#EXTM3U"
        ):
            title, tracks = _m3u(url, text)
        else:
            raise LinkError("Use a media page, M3U or PLS playlist, or podcast feed.")
    except LinkError:
        raise
    except (ValueError, AssertionError) as exc:
        raise LinkError("The document contains invalid markup or links.") from exc
    if not tracks:
        raise LinkError(
            "No playable links found. Use a direct audio or video link. "
            "Cadence cannot run a site's player or sign in."
        )
    title = tracks[0]["title"] if kind == "track" else _text(title) or filename(url)
    return {"kind": kind, "title": title, "tracks": tracks}
