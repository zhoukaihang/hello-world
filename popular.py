"""Chart discovery is metadata-only. Its records never enter the audio API."""
import csv
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from remote import LinkError

# Column order after the original six fields in chart_titles.tsv.
REGIONS = {"tw": "Taiwan", "hk": "Hong Kong", "jp": "Japan", "sg": "Singapore"}
INDEX = Path(__file__).with_name("chart_titles.tsv")


def normalize(value):
    value = unicodedata.normalize("NFKD", value.casefold()).replace("’", "").replace("'", "")
    return " ".join(re.findall(r"[^\W_]+", "".join(c for c in value if not unicodedata.combining(c))))


@lru_cache(maxsize=1)
def entries():
    rows = []
    with INDEX.open(encoding="utf8", newline="") as stream:
        for title, artist, year, hot, global_peak, spotify_id, *regional in csv.reader(stream, delimiter="\t"):
            if spotify_id and not re.fullmatch("[a-zA-Z0-9]{22}", spotify_id):
                raise LinkError("Invalid track identifier in chart data.")
            item = {"title": title, "artist": artist, "year": int(year), "usPeak": int(hot),
                    "globalPeak": int(global_peak), "spotifyId": spotify_id}
            item["regionalPeaks"] = {name: int(rank) for name, rank in zip(REGIONS.values(), regional)
                                     if int(rank)}
            rows.append((normalize(title), normalize(artist), item))
    return rows


def search(title, *, cancelled):
    if not isinstance(title, str) or len(title) > 160 or "://" in title:
        raise LinkError("Enter a title or artist.")
    query = normalize(title)
    if title.strip() and not query:
        raise LinkError("Enter a title or artist.")
    words = query.split()
    matches = []
    for song, artist, item in entries():
        if not all(word in song or word in artist for word in words):
            continue
        peak = min(item["usPeak"] or 201, item["globalPeak"] or 201, *item["regionalPeaks"].values())
        rank = (query not in (song, artist, song + " " + artist, artist + " " + song),
                not song.startswith(query), peak, -item["year"])
        matches.append((rank, item))
    matches.sort(key=lambda row: row[0])
    return {"songs": [item for _, item in matches[:80]], "count": len(matches)}
