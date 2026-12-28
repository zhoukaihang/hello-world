"""Read public media references from a single document, without following them."""

import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

from remote import LinkError, validate_url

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
    """Only explicit media elements and publisher-provided Open Graph metadata."""

    def __init__(self):
        super().__init__()
        self.base = ""
        self.meta = {}
        self.title_parts = []
        self.in_title = False
        self.hidden = None
        self.media = []
        self.element = None

    def handle_starttag(self, tag, attrs):
        if self.hidden:
            return
        attrs = {k: v.strip() for k, v in attrs if v}
        if tag in ("iframe", "template", "noscript"):
            self.hidden = tag
        elif tag == "base" and not self.base:
            self.base = attrs.get("href", "")
        elif tag == "title":
            self.in_title = True
        elif tag == "meta":
            key = attrs.get("property", attrs.get("name", "")).lower()
            self.meta.setdefault(key, attrs.get("content", ""))
        elif tag in ("audio", "video"):
            self.element = attrs
            self.media.append(attrs)
            _check_size(self.media)
        elif tag == "source" and self.element is not None and attrs.get("src"):
            # Multiple <source> tags are alternative encodings of the same track.
            self.element.setdefault("src", attrs["src"])

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden:
                self.hidden = None
        elif tag == "title":
            self.in_title = False
        elif tag in ("audio", "video"):
            self.element = None

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)

    def read(self, url, text):
        self.feed(text)
        self.close()
        base = validate_url(urljoin(url, self.base))
        title = self.meta.get("og:title") or "".join(self.title_parts)
        artist = _text(self.meta.get("author"))
        media = [m for m in self.media if m.get("src")]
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
            "No playable links found. Use a page with an audio or video file."
        )
    title = tracks[0]["title"] if kind == "track" else _text(title) or filename(url)
    return {"kind": kind, "title": title, "tracks": tracks}
