"""Local metadata for public-domain and CC0 music collections. No audio is bundled."""
import csv
import re
from functools import lru_cache
from itertools import chain
from pathlib import Path
from urllib.parse import quote

from remote import LinkError

INDEX = Path(__file__).with_name("cc0_tracks.tsv")
LICENSE_DIGEST = "a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499"
RAW = "https://raw.githubusercontent.com/"
FREEPD = "0lhi/FreePD"
OGA = "zuujis-cc0/opengameart-music"
SAFARI = "SoundSafari/CC0-1.0-Music"
CLASSICS = "Vocal classics"
MIRROR = {-1: CLASSICS, -2: "Free Music Archive", -3: "Chosic", -4: "Freesound"}
SOURCES = ("FreePD", "OpenGameArt", *MIRROR.values())


def root_url(part):
    if part in MIRROR:
        return RAW + SAFARI + "/main/"
    if not 0 <= part <= 78:
        raise ValueError("Unknown music collection")
    if part == 0:
        return RAW + FREEPD + "/stream/"
    return RAW + OGA + (f"-{part}" if part > 1 else "") + "/main/"


def valid_path(path):
    return (not re.search(r"[\x00-\x1f\\]", path)
            and not set(path.split("/")).intersection({"", ".", ".."})
            and path.lower().endswith((".mp3", ".ogg", ".flac", ".wav")))


@lru_cache(maxsize=1)
def load(tokenize):
    tracks = []
    vocals = INDEX.with_name("vocal_classics.tsv")
    with (INDEX.open(encoding="utf8", newline="") as stream,
          vocals.open(encoding="utf8", newline="") as classic,
          INDEX.with_name("open_music.tsv").open(encoding="utf8", newline="") as open_music):
        for number, path, title, artist, album, size, digest in csv.reader(chain(stream, classic, open_music), delimiter="\t"):
            part = int(number)
            if not valid_path(path):
                raise LinkError("Invalid path in the music index.")
            aliases = Path(path).stem if part == -1 else ""
            tokens = frozenset(tokenize(f"{title} {artist} {album} {aliases}"))
            tracks.append((tokens, part, path, title, artist, album, int(size), digest))
    return tracks


def search(terms, tokenize, catalog=None):
    matches = {}
    query = set(terms)
    for tokens, part, path, title, artist, album, size, digest in load(tokenize):
        name = MIRROR.get(part, "OpenGameArt" if part else "FreePD")
        if (catalog and name != catalog) or not query.issubset(tokens):
            continue
        url = root_url(part) + quote(path)
        if part in MIRROR:
            page = "https://github.com/" + SAFARI + "/blob/main/" + quote(path)
        elif part == 0:
            page = "https://github.com/" + FREEPD + "/blob/stream/" + quote(path)
        else:
            page = "https://opengameart.org/content/" + quote(path.split("/")[0])
        item = {"title": title, "artist": artist or name, "album": album, "catalog": name,
                "part": part, "url": url, "sourcePage": page, "license": "Public domain" if part == -1 else "CC0",
                "size": size, "gitBlob" if part <= 0 else "sha256": digest}
        if re.search(r"\b(loop|looping|jingle|intro|outro|short|snippet|teaser)\b", title, re.I):
            item["short"] = True
        matches[url] = item
    return matches
