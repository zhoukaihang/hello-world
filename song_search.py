"""Title search shared by the Cadence server and the find-song skill."""

import hashlib
import json
import re
import tomllib
import unicodedata
from functools import lru_cache
from urllib.parse import urlencode, urlsplit

import cc0_music
import media
from remote import LinkError, open_remote, validate_url

API = "https://commons.wikimedia.org/w/api.php"
LICENSES = {"public domain": "Public domain", "cc0": "CC0"}
AUDIO = {"audio/ogg", "application/ogg", "audio/mpeg", "audio/flac",
         "audio/x-flac", "audio/wav", "audio/x-wav", "audio/webm", "audio/opus"}


def words(text):
    text = unicodedata.normalize("NFKD", text.casefold())
    return re.findall(r"[^\W_]+", "".join(c for c in text if not unicodedata.combining(c)))


def candidate(page, terms):
    """Only accept first-party Commons audio with explicit rights metadata."""
    if not isinstance(page, dict) or page.get("ns") != 6:
        return None
    images = page.get("imageinfo")
    if not isinstance(images, list) or not images or not isinstance(images[0], dict):
        return None
    info = images[0]
    metadata = info.get("extmetadata")
    if not isinstance(metadata, dict):
        return None

    def field(name):
        item = metadata.get(name)
        return str(item.get("value", "")).strip().lower() if isinstance(item, dict) else ""

    license_name = LICENSES.get(field("LicenseShortName"))
    if (not license_name or field("Copyrighted") != "false"
            or field("AttributionRequired") not in ("", "false")):
        return None
    if not isinstance(info.get("mime"), str) or info["mime"] not in AUDIO:
        return None
    if info.get("mediatype") != "AUDIO":
        return None
    size = info.get("size")
    if type(size) is not int or not 0 < size <= media.SOURCE_LIMIT:
        return None
    try:
        url = validate_url(info.get("url"), filter_ads=True)
    except LinkError:
        return None
    if len(url) > 2048 or "?" in url:
        return None
    if not url.startswith("https://upload.wikimedia.org/wikipedia/commons/"):
        return None
    if not re.fullmatch(r"/wikipedia/commons/[0-9a-f]/[0-9a-f]{2}/[^/]+", urlsplit(url).path):
        return None
    name = page.get("title")
    if not isinstance(name, str) or len(name) > 300 or not name.startswith("File:"):
        return None
    title = name[5:].rsplit(".", 1)[0].replace("_", " ").strip()
    tokens = words(title)
    if not set(terms).issubset(tokens):
        return None
    return {
        "title": title,
        "fileName": name,
        "url": url,
        "license": license_name,
        "size": size,
    }


def _terms(title):
    if not isinstance(title, str) or len(title) > 160 or "://" in title:
        raise LinkError("Enter a song title of up to 160 characters.")
    terms = words(title)
    if not terms:
        raise LinkError("Enter a song title.")
    return terms


@lru_cache(maxsize=1)
def _direct_index():
    # No live requests or title-only guesses. A collision needs a manual choice.
    index = {}
    for item in cc0_music.search([], words).values():
        if item.get("short") or item.get("excerpt") or len(item["title"]) > 160:
            continue
        key = (tuple(words(item["title"])), tuple(words(item["artist"])))
        if all(key):
            index[key] = None if key in index else {name: item[name] for name in
                                                    ("title", "artist", "url", "catalog")}
    return index


def direct_matches(entries, *, cancelled):
    """Return one catalog result or null per submitted title and artist, in order."""
    if not isinstance(entries, list) or len(entries) > 2000:
        raise LinkError("Check up to 2,000 songs at once.")
    index = _direct_index()
    matches = []
    for pair in entries:
        if not (isinstance(pair, list) and len(pair) == 2 and
                all(isinstance(v, str) and len(v) <= 250 for v in pair)):
            raise LinkError("Each entry needs a song title and artist.")
        matches.append(index.get((tuple(words(pair[0])), tuple(words(pair[1])))))
    return {"matches": matches}


def search_recordings(title, cancelled=lambda: False, *, catalog=None):
    """Rank metadata across the selected catalogs before retrieving any audio."""
    terms = [] if catalog in cc0_music.MIRROR.values() and title == "" else _terms(title)
    if catalog not in (None, "Indexed", "Wikimedia Commons", "librosa", *cc0_music.SOURCES):
        raise LinkError("Unknown recording catalog.")
    matches = {}
    if catalog in (None, "Indexed", *cc0_music.SOURCES):
        matches.update(cc0_music.search(terms, words, None if catalog == "Indexed" else catalog))
    errors = []
    for name, provider in [("Wikimedia Commons", _commons), ("librosa", _librosa)]:
        if catalog and catalog != name:
            continue
        if cancelled():
            raise ConnectionAbortedError
        try:
            matches.update(provider(terms, cancelled))
        except (LinkError, OSError) as error:
            detail = str(error) if isinstance(error, LinkError) else "Check your connection."
            errors.append(f"{name} unavailable. {detail}")
    if not matches and errors:
        raise LinkError(" ".join(errors))

    def rank(item):
        tokens = words(item["title"])
        return (bool(item.get("excerpt") or item.get("short")), tokens != terms,
                " ".join(terms) not in " ".join(tokens), len(tokens), item["title"].casefold())

    ordered = sorted(matches.values(), key=rank)
    if catalog == "Indexed":
        # A small local-only preview for the main search box.
        return {"recordings": ordered[:8], "count": len(ordered)}
    result = {"recordings": ordered}
    if errors:
        result["notice"] = " ".join(errors)
    return result


def _commons(terms, cancelled):
    query = urlencode({
        "action": "query", "format": "json", "formatversion": 2,
        "generator": "search", "gsrnamespace": 6, "gsrlimit": 20,
        "gsrsearch": "filetype:audio " + " ".join(terms),
        "prop": "imageinfo", "iiprop": "url|mime|mediatype|size|extmetadata",
        "iiextmetadatalanguage": "en",
        "iiextmetadatafilter": "LicenseShortName|Copyrighted|AttributionRequired",
    })
    with open_remote(API + "?" + query, allow_redirects=False) as (_, response):
        raw = b"".join(media._chunks(response, media.DOCUMENT_LIMIT, cancelled))
    try:
        data = json.loads(raw)
        pages = data.get("query", {}).get("pages", [])
        if "error" in data or not isinstance(pages, list):
            raise ValueError
    except (ValueError, AttributeError, RecursionError):
        raise LinkError("Wikimedia Commons could not complete the search.") from None
    matches = {}
    for page in pages[:20]:
        if item := candidate(page, terms):
            matches.setdefault(item["url"], item)

    return matches


# A second, independent catalog. Read only the live index and matching
# metadata during search. Never infer the recording license from the repo.
BASE = "https://raw.githubusercontent.com/librosa/"
EXAMPLES = BASE + "librosa/main/librosa/util/example_data/"
AUDIO_BASE = BASE + "data/main/audio/"
INDEX = EXAMPLES + "index.json"
REGISTRY = EXAMPLES + "registry.txt"
PUBLIC_LICENSES = {"CC-PDM-1.0": "Public domain", "CC0-1.0": "CC0"}


def _librosa(terms, cancelled):
    def read(url):
        with open_remote(url, allow_redirects=False) as (_, response):
            return b"".join(media._chunks(response, 131072, cancelled))

    try:
        index = json.loads(read(INDEX))
        if not isinstance(index, dict):
            raise ValueError
    except (ValueError, RecursionError):
        raise LinkError("Could not read the recording index.") from None

    # Treat "No. 5", "#5" and "number 5" as equivalent.
    keywords = set(terms) - {"no", "number"}
    candidates = []
    for entry in index.values():
        if not isinstance(entry, dict):
            continue
        name, title = entry.get("path"), entry.get("desc")
        if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_()-]{1,160}", name)
                or not isinstance(title, str) or not 0 < len(title) < 180):
            continue
        if keywords and keywords.issubset(words(title + " " + name)):
            candidates.append((name, title))
    if not candidates:
        return {}

    registry = dict(re.findall(r"^(\S+) +([a-f0-9]{64})$", read(REGISTRY).decode(
        "utf-8", "replace"), re.M))
    matches = {}
    for name, title in candidates[:5]:
        filename = name + ".hq.ogg"
        notice = name + ".toml"
        if filename not in registry or notice not in registry:
            continue
        raw = read(AUDIO_BASE + notice)
        if hashlib.sha256(raw).hexdigest() != registry[notice]:
            raise LinkError("Unverified license notice.")
        try:
            metadata = tomllib.loads(raw.decode())
        except ValueError:
            continue
        license_code = metadata.get("license")
        if not isinstance(license_code, str) or license_code not in PUBLIC_LICENSES:
            continue
        artist = str(metadata.get("attribution", ""))[:250]
        performer = re.search(r"(?:^|, )([^,]+) \(performer\)", artist)
        url = AUDIO_BASE + filename
        with open_remote(url, method="HEAD", allow_redirects=False) as (_, response):
            size = response.getheader("Content-Length", "")
            if not size.isdecimal() or len(size) > 12 or not 0 < int(size) <= media.SOURCE_LIMIT:
                continue
        matches[url] = {
            "title": title, "artist": performer[1] if performer else artist or "librosa",
            "catalog": "librosa", "license": PUBLIC_LICENSES[license_code],
            "size": int(size), "url": url, "sourcePage": AUDIO_BASE + notice,
            "sha256": registry[filename],
            "excerpt": "excerpt" in str(metadata.get("description", "")).lower(),
        }
    return matches


def find_recording(title, cancelled=lambda: False, *, selection=None):
    if selection is not None and (not isinstance(selection, str) or not selection):
        raise LinkError("Choose a recording from the search results.")
    if selection and selection.startswith(AUDIO_BASE):
        matches = _librosa(_terms(title), cancelled).values()
    elif selection and selection.startswith(cc0_music.RAW):
        # Never fetch a URL supplied by a client. Resolve it against the index.
        matches = cc0_music.search(_terms(title), words).values()
    else:
        matches = search_recordings(title, cancelled)["recordings"]
    if selection is not None:
        # Use the submitted value only as a lookup key. Recheck the catalog
        # and its license metadata before opening a catalog-provided URL.
        for item in matches:
            if item and item["url"] == selection:
                return item
        raise LinkError("That recording is no longer eligible or available. Search again.")
    if not matches:
        raise LinkError("No public-domain or CC0 match found. Try a shorter title.")
    return matches[0]


def prepare_song(title, cancelled=lambda: False, *, selection=None):
    item = find_recording(title, cancelled, selection=selection)
    if cancelled():
        raise ConnectionAbortedError
    indexed = item.get("catalog") in cc0_music.SOURCES
    if indexed:
        license_url = cc0_music.root_url(item["part"]) + "LICENSE"
        with open_remote(license_url, allow_redirects=False) as (_, response):
            license_text = b"".join(media._chunks(response, 16384, cancelled))
        if hashlib.sha256(license_text).hexdigest() != cc0_music.LICENSE_DIGEST:
            raise LinkError("The catalog’s CC0 license changed. Check for an updated index.")
    # Never follow another page or redirect from the search result.
    with media._temporary_input() as source:
        with open_remote(item["url"], allow_redirects=False) as (_, response):
            mime = media._content_type(response)
            if mime not in AUDIO and not (indexed and mime == "application/octet-stream"):
                raise LinkError("The catalog result was not an audio file.")
            for chunk in media._chunks(response, media.SOURCE_LIMIT, cancelled):
                if source.tell() + len(chunk) > item["size"]:
                    raise LinkError("The recording changed or was incomplete. Search again.")
                source.write(chunk)
        if source.tell() != item["size"]:
            raise LinkError("The recording changed or was incomplete. Search again.")
        if "gitBlob" in item:
            # The FreePD and SoundSafari trees record Git blob IDs, which include a length prefix.
            source.seek(0)
            digest = hashlib.sha1(f"blob {item['size']}\0".encode(), usedforsecurity=False)
            for block in iter(lambda: source.read(65536), b""):
                digest.update(block)
            if digest.hexdigest() != item["gitBlob"]:
                raise LinkError("The recording changed. Check for an updated index.")
        if "sha256" in item:
            source.seek(0)
            if hashlib.file_digest(source, "sha256").hexdigest() != item["sha256"]:
                raise LinkError("The recording does not match the verified public-domain file.")
        source.seek(0)
        mp3 = media._extract(source, cancelled, "mp3", 1, 192)
    return item, mp3
