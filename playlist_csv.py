"""Import playlist metadata without visiting URLs or storing the export itself."""
import csv
import io
import re

from remote import LinkError


def parse(data, *, cancelled):
    try:
        rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        if not {"Video ID", "Video Title"}.issubset(rows.fieldnames or ()):
            raise LinkError("Choose a CSV with Video ID and Video Title columns.")
        name = ""
        items = {}
        skipped = 0
        for i, row in enumerate(rows):
            if i >= 2000:
                raise LinkError("Choose a playlist export with at most 2,000 rows.")
            if i % 100 == 0 and cancelled():
                raise ConnectionAbortedError

            def field(key):
                return " ".join((row.get(key) or "").split())[:240]

            name = name or field("Playlist Title")
            video = field("Video ID")
            title = field("Video Title")
            state = field("Availability Status").casefold()
            if (not re.fullmatch(r"[\w-]{11}", video, re.ASCII) or video in items or
                    not title or title.casefold() in ("deleted video", "private video") or
                    state not in ("", "available", "public", "unlisted")):
                skipped += 1
                continue
            # Never accept a URL, HTML, or player options from the file.
            track = {"videoId": video, "title": title,
                     "artist": field("Channel Name") or "YouTube",
                     "url": "https://www.youtube.com/watch?v=" + video}
            duration = field("Duration")
            if re.fullmatch(r"(?:\d{1,2}:)?\d{1,3}:[0-5]\d", duration):
                track["duration"] = sum(int(part)*60**n for n, part in
                                        enumerate(reversed(duration.split(":"))))
            if field("Chart Title") and field("Chart Artist"):
                track.update(chartTitle=field("Chart Title"), chartArtist=field("Chart Artist"))
            if field("Recording Title"):
                track.update(recordingTitle=field("Recording Title"), recordingArtist=field("Recording Artist"))
            spotify = field("Spotify Track ID")
            if re.fullmatch(r"[A-Za-z0-9]{22}", spotify):
                track["spotifyId"] = spotify
            if field("Soundtrack"):
                track["soundtrack"] = field("Soundtrack")
            items[video] = track
    except (UnicodeError, csv.Error) as exc:
        raise LinkError("Choose a valid UTF-8 playlist CSV.") from exc
    if not items:
        raise LinkError("No available video entries in this export.")
    return {"name": name or "Imported playlist", "entries": list(items.values()), "skipped": skipped}
