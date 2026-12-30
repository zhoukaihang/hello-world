"""Optional iTunes Store lookup. No previews or audio URLs are returned."""
import json
from urllib.parse import urlencode, urlsplit

import media
from remote import LinkError, open_remote

COUNTRIES = ("SG", "US", "JP", "TW", "HK", "GB", "AU", "CA")


def search(term, country, *, cancelled):
    if not isinstance(term, str) or not term.strip() or len(term) > 180 or country not in COUNTRIES:
        raise LinkError("Enter a song or album and choose a storefront.")
    params = urlencode({"country": country, "media": "music", "entity": "song",
                        "term": term.strip(), "limit": 12})
    try:
        with open_remote("https://itunes.apple.com/search?" + params, allow_redirects=False) as (_, response):
            payload = json.loads(b"".join(media._chunks(response, 1048576, cancelled)))
        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise ValueError
    except (ValueError, OSError, RecursionError) as exc:
        raise LinkError("The iTunes Store could not be reached. Local import is still available.") from exc
    results = []
    for item in payload["results"][:12]:
        fields = ["trackName", "artistName", "collectionName", "trackViewUrl"]
        if not isinstance(item, dict) or item.get("kind") != "song" or not all(
                isinstance(item.get(key), str) and item[key] for key in fields):
            continue
        try:
            url = urlsplit(item["trackViewUrl"])
        except ValueError:
            continue
        if url.scheme != "https" or url.netloc not in ("music.apple.com", "itunes.apple.com"):
            continue
        results.append({key: item[key] for key in fields})
    return {"results": results}
