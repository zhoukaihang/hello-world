"""Rebuild the bundled search index using metadata only. Run from the source tree."""
import argparse
import csv
import hashlib
import html
import io
import json
import re
from collections import Counter
from pathlib import Path
from urllib.request import urlopen

from cc0_music import INDEX, LICENSE_DIGEST, root_url, valid_path

FREEPD_TREE = "https://api.github.com/repos/0lhi/FreePD/git/trees/stream?recursive=1"
CREDITS = re.compile(r'<a href="([a-z0-9-]+)">([^<]+)</a></b><br><sub>by ([^<]+) · '
                     r'<a href="https://opengameart.org/content/\1">')
SKIP = re.compile(r'\b(demos?|excerpts?|preview|samples?|stems?|sfx|voices?|remix|covers?)\b', re.I)


def metadata(part, file, cache):
    if cache:
        return (cache / f"{part}-{file}").read_bytes()
    url = FREEPD_TREE if file == "tree.json" else root_url(part) + file
    with urlopen(url, timeout=30) as response:
        data = response.read(2_000_000)
    if len(data) == 2_000_000:
        raise ValueError("Unexpectedly large catalog")
    return data


def rows(part, cache):
    def read(name):
        return metadata(part, name, cache)

    if hashlib.sha256(read("LICENSE")).hexdigest() != LICENSE_DIGEST:
        raise ValueError(f"Review the updated license for part {part}")
    if part == 0:
        listing = json.loads(read("tree.json"))
        if listing["truncated"]:
            raise ValueError("Incomplete FreePD index")
        for entry in listing["tree"]:
            path = entry["path"]
            if path.endswith(".mp3") and entry["mode"] == "100644" and path.count("/") == 1:
                genre, filename = path.split("/")
                yield path, filename[:-4], "", genre, entry["size"], entry["sha"]
        return

    doc = read("README.md").decode()
    if "This repository is filling itself" in doc:
        return  # The mirror has not published its per-track credits yet.
    if "OpenGameArt entries licensed CC0" not in doc:
        raise ValueError(f"Review the license statement for part {part}")
    credits = {key: (html.unescape(title), html.unescape(artist))
               for key, title, artist in CREDITS.findall(doc)}
    entries = list(csv.DictReader(io.StringIO(read("MANIFEST.tsv").decode()), delimiter="\t"))
    entries = [row for row in entries if Path(row["path"]).suffix.lower() in
               {".mp3", ".ogg", ".wav", ".flac"}]
    counts = Counter(row["path"].split("/")[0] for row in entries)
    preference = [".mp3", ".ogg", ".flac", ".wav"]
    entries.sort(key=lambda row: preference.index(Path(row["path"]).suffix.lower()))
    for row in entries:
        path = row["path"]
        group = path.split("/")[0]
        if group not in credits:
            continue
        album, artist = credits[group]
        title = album
        if counts[group] > 1:
            stem = re.sub(r"_[0-9]$", "", Path(path).stem)
            title = re.sub(r"\s+", " ", stem.replace("_", " ")).strip()
            if title.islower():
                title = title.title()
        yield path, title, artist, album, int(row["bytes"]), row["sha256"]


def build(cache):
    seen = set()
    versions = set()
    counts = Counter()
    with INDEX.with_suffix(".tmp").open("w", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        for part in range(79):
            for path, title, artist, album, size, digest in rows(part, cache):
                label = " ".join([path, title, album]).replace("_", " ")
                if (not valid_path(path) or not title or len(title) > 160 or SKIP.search(label)
                        or not 300_000 <= size <= 100_000_000 or digest in seen
                        or not re.fullmatch("[a-f0-9]{64}" if part else "[a-f0-9]{40}", digest)):
                    continue
                key = (path.split("/")[0], artist, title.casefold())
                if key in versions:
                    continue
                versions.add(key)
                writer.writerow([part, path, title, artist, album, size, digest])
                seen.add(digest)
                counts["OpenGameArt" if part else "FreePD"] += 1
    if len(counts) != 2:
        raise ValueError("Missing a catalog")
    INDEX.with_suffix(".tmp").replace(INDEX)
    print(dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="Read previously retrieved metadata from disk")
    build(parser.parse_args().cache)
