"""Build Cadence's metadata index from historical chart snapshots. No media requests."""
import argparse
import csv
import io
import json
import re
from pathlib import Path
from urllib.request import urlopen

from popular import INDEX, REGIONS, normalize

HOT = "https://raw.githubusercontent.com/mhollingshead/billboard-hot-100/main/all.json"
WEEKLY = "https://raw.githubusercontent.com/HipsterVizNinja/Spotify-Top-200/main/Weekly/weekly_{}_merged.csv"


def read(url, local):
    if local:
        return local.read_bytes()
    with urlopen(url, timeout=90) as response:
        return response.read(70000000)


def build(hot, global_chart, regional_dir=None):
    tracks = {}

    def record(title, artist, year, peak, chart, spotify_id=""):
        title, artist = title.strip(), artist.strip()
        key = (normalize(title), normalize(artist))
        if not all(key) or max(len(title), len(artist)) > 240:
            return
        item = tracks.setdefault(key, [title, artist, year, 0, 0, "", {}])
        item[2] = max(item[2], year)
        if chart in REGIONS:
            ranks = item[6]
            ranks[chart] = min(ranks.get(chart, 201), peak)
            if not item[5]:
                item[5] = spotify_id
        else:
            column = 4 if chart == "global" else 3
            if not item[column] or peak < item[column]:
                item[column] = peak
                if spotify_id:
                    item[5] = spotify_id

    for week in json.loads(read(HOT, hot)):
        for row in week["data"]:
            if 1 <= row["this_week"] <= 100:
                record(row["song"], row["artist"], week["date"][:4], row["this_week"], "us")
    for region in ("global", *REGIONS):
        local = global_chart if region == "global" else (
            regional_dir / f"weekly_{region}_merged.csv" if regional_dir else None)
        data = read(WEEKLY.format(region), local).decode("utf-8-sig")
        count = 0
        for row in csv.DictReader(io.StringIO(data)):
            if row["region"] != region:
                raise ValueError(f"Wrong chart supplied for {region}")
            if re.fullmatch("[a-zA-Z0-9]{22}", row["spotify_uri"]):
                record(row["song"], row["performer"], row["chart_date"][:4],
                       int(row["chart_position"]), region, row["spotify_uri"])
                count += 1
        if not count:
            raise ValueError(f"Missing chart data for {region}")
    if not any(t[3] for t in tracks.values()):
        raise ValueError("Missing Billboard metadata")
    with INDEX.with_suffix(".tmp").open("w", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        for *item, ranks in sorted(tracks.values()):
            writer.writerow([*item, *(ranks.get(region, 0) for region in REGIONS)])
    INDEX.with_suffix(".tmp").replace(INDEX)
    print(len(tracks), "title/artist pairs,", sum(bool(t[5]) for t in tracks.values()), "track links")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--billboard", type=Path)
    parser.add_argument("--spotify", type=Path)
    parser.add_argument("--regional-dir", type=Path, help="Directory with weekly_REGION_merged.csv snapshots")
    args = parser.parse_args()
    build(args.billboard, args.spotify, args.regional_dir)
