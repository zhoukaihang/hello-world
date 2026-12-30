"""Local library state and an incremental index of read-only audio files."""
import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager, closing
from pathlib import Path

from audio_extract import INPUT, ExtractionError, extract_bytes, list_tracks, run
from media import OUTPUT_LIMIT
from remote import LinkError


# Only the Music folder supports other formats. Downloads remain MP3-only.
_MUSIC_CODECS = {
    ".mp3": {"mp3"},
    ".m4a": {"aac", "alac"},
    ".aac": {"aac"},
    ".flac": {"flac"},
    ".ogg": {"vorbis", "opus", "flac"},
    ".opus": {"opus"},
    ".wav": {"pcm"},
    ".aif": {"pcm"},
    ".aiff": {"pcm"},
}


def inspect_mp3(stream, cancelled):
    stream.seek(0)
    magic = stream.read(3)
    if not (magic == b"ID3" or (len(magic) == 3 and magic[0] == 255 and magic[1] & 224 == 224)):
        raise LinkError("Expected MP3 audio.")
    return _inspect(stream, cancelled, ".mp3")


def _inspect(stream, cancelled, suffix):
    tags = {}
    try:
        tracks = list_tracks(stream, cancelled, metadata=tags)
        codec = tracks[0]["codec"] if len(tracks) == 1 else ""
        if ("pcm" if codec.startswith("pcm_") else codec) not in _MUSIC_CODECS[suffix]:
            raise LinkError("Expected a single supported audio track.")
        if suffix == ".m4a":
            # A protected file can expose credits and a valid codec but no usable audio.
            run([
                "ffmpeg", "-v", "error", "-nostdin", "-xerror", "-abort_on", "empty_output",
                "-max_alloc", "67108864", "-threads", "1", *INPUT, "-map", "0:a:0",
                "-frames:a", "1", "-f", "null", "-",
            ], stream, 10, "Cannot decode this M4A recording.", cancelled=cancelled)
    except ExtractionError as exc:
        raise LinkError(str(exc)) from None
    cover = None
    if tags.pop("picture", False):
        try:
            cover = run([
                "ffmpeg", "-v", "error", "-nostdin", "-max_alloc", "67108864",
                "-threads", "1", *INPUT, "-map", "0:v:0", "-frames:v", "1",
                "-vf", "scale=320:320:force_original_aspect_ratio=decrease",
                "-c:v", "mjpeg", "-f", "image2pipe", "-",
            ], stream, 10, "Unreadable artwork.", cancelled=cancelled)
        except ExtractionError:
            pass  # A malformed picture should not exclude an otherwise valid song.
        if cover and cover.startswith(b"\xff\xd8") and len(cover) <= 512000:
            tags["cover"] = True
        else:
            cover = None
    return tags, cover


def _playback_bytes(stream, suffix, size, cancelled):
    if suffix == ".mp3":
        return stream.read(size)
    # Prepare only the selected song, without writing to the album.
    try:
        return extract_bytes(stream, fmt="mp3", track=1, bitrate=256,
                             limit=OUTPUT_LIMIT, cancelled=cancelled)
    except ExtractionError as exc:
        raise LinkError(str(exc)) from None


def _stamp(stat):
    return f"{stat.st_dev}:{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}"


def _open(path):
    return open(path, "rb", buffering=0, opener=lambda name, flags:
                os.open(name, flags | getattr(os, "O_NOFOLLOW", 0)))


class Library:
    def __init__(self, root, music=None):
        self.path = Path(root).absolute() / "Library.sqlite3"
        self.music = Path(music).absolute() if music else self.path.parent / "Music"

    @contextmanager
    def connect(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.path.is_symlink():
            raise LinkError("Invalid library database location.")
        try:
            with closing(sqlite3.connect(self.path, timeout=8)) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS library (id INTEGER PRIMARY KEY, "
                           "revision INTEGER, state TEXT)")
                db.execute("CREATE TABLE IF NOT EXISTS files (id TEXT PRIMARY KEY, "
                           "relative TEXT, stamp TEXT, tags TEXT, cover BLOB)")
                yield db
        except sqlite3.Error as exc:
            raise LinkError("Could not access the Cadence library database.") from exc

    def manage(self, payload, *, cancelled):
        action = payload.get("action")
        if action == "scan":
            return self.scan(cancelled)
        with self.connect() as db:
            if action == "load":
                row = db.execute("SELECT revision,state FROM library WHERE id=1").fetchone()
                return {"revision": row[0] if row else 0,
                        "library": json.loads(row[1]) if row else None, "music": str(self.music)}
            if action == "save":
                library = payload.get("library")
                if (not isinstance(library, dict) or not isinstance(library.get("tracks"), list)
                        or not isinstance(library.get("lists"), list)):
                    raise LinkError("Invalid library.")
                tracks, lists = library["tracks"], library["lists"]
                if (not tracks or not lists or any(
                    not isinstance(track, dict) or not isinstance(track.get("id"), str)
                    or not isinstance(track.get("title"), str) for track in tracks
                )):
                    raise LinkError("Invalid track data.")
                keys = {track["id"] for track in tracks}
                if len(keys) != len(tracks) or any(
                    not isinstance(group, dict) or not isinstance(group.get("name"), str)
                    or not isinstance(group.get("ids"), list)
                    or any(not isinstance(key, str) or key not in keys for key in group["ids"])
                    for group in lists
                ):
                    raise LinkError("Invalid playlist data.")
                db.execute("BEGIN IMMEDIATE")
                revision, = db.execute("SELECT COALESCE(MAX(revision),0) FROM library").fetchone()
                if payload.get("revision") != revision:
                    raise LinkError("Another Cadence window changed the library. Reload to sync.")
                try:
                    state = json.dumps(library, ensure_ascii=True, allow_nan=False)
                except (ValueError, RecursionError):
                    raise LinkError("Invalid library data.") from None
                db.execute("INSERT OR REPLACE INTO library VALUES (1,?,?)", (revision+1, state))
                return {"revision": revision + 1}
            if action == "read":
                row = db.execute("SELECT relative,stamp FROM files WHERE id=? AND relative IS NOT NULL",
                                 (str(payload.get("id")),)).fetchone()
                if row:
                    path = self.music / row[0]
                    suffix = path.suffix.lower()
                    if (not self.music.is_symlink() and path.resolve().is_relative_to(self.music.resolve())
                            and not path.is_symlink() and path.is_file() and suffix in _MUSIC_CODECS):
                        with _open(path) as stream:
                            stat = os.fstat(stream.fileno())
                            if _stamp(stat) == row[1] and 0 < stat.st_size <= OUTPUT_LIMIT:
                                return _playback_bytes(stream, suffix, stat.st_size, cancelled)
                raise LinkError("The song moved or changed. Rescan the music folder.")
            raise LinkError("Unknown library request.")

    def cover(self, uid):
        with self.connect() as db:
            row = db.execute("SELECT cover FROM files WHERE id=?", (uid,)).fetchone()
            return row[0] if row else None

    def forget(self, uid):
        with self.connect() as db:
            db.execute("DELETE FROM files WHERE id=? AND relative IS NULL", (uid,))

    def index(self, path, uid, cancelled, *, relative=None, inspected=None):
        stat = path.stat()
        stamp = _stamp(stat)
        if not 0 < stat.st_size <= OUTPUT_LIMIT:
            raise LinkError("File outside the 64 MiB music library limit.")
        if inspected is None:
            with self.connect() as db:
                row = db.execute("SELECT tags FROM files WHERE id=? AND stamp=?", (uid, stamp)).fetchone()
            if row:
                return json.loads(row[0])
            with _open(path) as stream:
                suffix = path.suffix.lower()
                if relative is None or suffix == ".mp3":
                    inspected = inspect_mp3(stream, cancelled)
                else:
                    inspected = _inspect(stream, cancelled, suffix)
        tags, cover = inspected
        if cover:
            tags["cover"] = hashlib.sha256(cover).hexdigest()[:16]
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?)",
                       (uid, relative, stamp, json.dumps(tags), cover))
        return tags

    def scan(self, cancelled):
        if self.music.is_symlink():
            raise LinkError("Choose a regular music folder.")
        if not self.music.exists() and self.music == self.path.parent / "Music":
            self.music.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not self.music.is_dir():
            raise LinkError("The music folder is unavailable.")
        items = []
        skipped = 0
        for path in sorted(self.music.rglob("*")):
            if cancelled():
                raise ConnectionAbortedError
            if path.suffix.lower() not in _MUSIC_CODECS or path.is_symlink() or not path.is_file():
                continue
            if not path.resolve().is_relative_to(self.music.resolve()):
                continue
            relative = str(path.relative_to(self.music))
            uid = str(uuid.uuid5(uuid.NAMESPACE_URL, path.as_uri()))
            try:
                tags = self.index(path, uid, cancelled, relative=relative)
            except (LinkError, OSError):
                skipped += 1
                continue
            items.append({"id": uid, "title": path.stem, **tags})
        with self.connect() as db:
            active = {item["id"] for item in items}
            stale = [(key,) for key, in db.execute("SELECT id FROM files WHERE relative IS NOT NULL")
                     if key not in active]
            db.executemany("DELETE FROM files WHERE id=?", stale)
        return {"files": items, "skipped": skipped}
