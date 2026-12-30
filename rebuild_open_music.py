"""Build metadata for two CC0 collections mirrored by SoundSafari, without downloading songs."""
import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path

from cc0_music import INDEX, valid_path
from popular import normalize

# Restrict this selection to original work from CC0 music projects.
ARTISTS = {
    "Monplaisir", "HoliznaCC0", "Komiku", "John Bartmann", "TRG Banks",
    "Loyalty Freak Music", "Soft and Furious", "Kimiko Ishizaka",
}
SKIP = re.compile(r"\b(sample|loop|cover|remix|demo|intro|outro|preview|teaser|excerpt|trailer|instrumental version|karaoke|mashup|snippet|short|sfx)\b", re.I)


def selections(tree):
    if tree.get("truncated"):
        raise ValueError("Incomplete SoundSafari manifest")
    for entry in tree["tree"]:
        path = entry["path"]
        part, _, filename = path.partition("/")
        if (entry["mode"] != "100644" or not valid_path(path) or "/" in filename
                or not filename.endswith(".mp3") or not 1000000 <= entry["size"] <= 64*1024*1024
                or not re.fullmatch("[a-f0-9]{40}", entry["sha"])):
            continue
        if part == "chosic.com":
            name = filename[:-4].removesuffix("(chosic.com)").replace("_", " ")
            code, label = -3, "Chosic"
        elif part == "freemusicarchive.org":
            name = filename[:-4]
            code, label = -2, "Free Music Archive"
        else:
            continue
        artist, _, title = name.partition(" - ")
        title = " ".join(re.sub(r"^\d{1,3} - ", "", title).split())
        if artist not in ARTISTS or not normalize(title) or len(title) > 160 or SKIP.search(title):
            continue
        yield (code, path, title, artist, label, entry["size"], entry["sha"])


def build(manifest):
    seen = set()
    rows = []
    for row in sorted(selections(json.loads(manifest.read_bytes()))):
        key = normalize(row[2]), normalize(row[3])
        if row[-1] not in seen and key not in seen:
            rows.append(row)
            seen.update((key, row[-1]))
    counts = Counter(r[4] for r in rows)
    if len(counts) != 2:
        raise ValueError("Missing a source")
    with INDEX.with_name("open_music.tsv").open("w", encoding="utf-8", newline="") as output:
        csv.writer(output, delimiter="\t", lineterminator="\n").writerows(rows)
    print(dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="Recursive Git tree JSON for SoundSafari/CC0-1.0-Music")
    build(parser.parse_args().manifest)
