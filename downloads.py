"""Local, app-managed MP3 files. Only Cadence track IDs cross the API."""
import os
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from urllib.parse import unquote

from library_db import Library, inspect_mp3
from media import OUTPUT_LIMIT
from remote import LinkError

# The seven built-in recordings use numeric IDs. Imports get crypto.randomUUID().
_TRACK = r"(?:[0-6]|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})"
_FILE = re.compile(r"(.+) \[(" + _TRACK + r")\]\.mp3")


def download_folder():
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "Cadence" / "Downloads"


def _title(encoded):
    name = unquote(encoded)
    name = "".join(c if c.isprintable() and c not in '/\\:*?"<>|' else "-" for c in name)
    return name.encode()[:155].decode(errors="ignore").strip(" .") or "Recording"


class Downloads:
    def __init__(self, folder, *, library=None):
        self.folder = Path(folder)
        self.lock = threading.Lock()
        self.library = library or Library(self.folder.parent)

    def _files(self):
        if self.folder.is_symlink():
            raise LinkError("The Cadence Downloads folder cannot be a symbolic link.")
        if not self.folder.exists():
            return
        for path in self.folder.glob("*.mp3"):
            match = _FILE.fullmatch(path.name)
            if match and not path.is_symlink() and path.is_file():
                yield match[2], match[1], path

    def _path(self, key):
        if not isinstance(key, str) or not re.fullmatch(_TRACK, key):
            raise LinkError("Invalid download ID.")
        return next((path for uid, _, path in self._files() if uid == key), None)

    def manage(self, payload, *, cancelled):
        action = payload.get("action")
        with self.lock:
            if action == "list":
                items = []
                for uid, name, path in self._files():
                    try:
                        tags = self.library.index(path, uid, cancelled)
                    except (OSError, LinkError):
                        continue
                    items.append({"id": uid, "title": name, **tags})
                return {"folder": str(self.folder), "files": items, "canReveal": sys.platform == "darwin"}
            if action == "reveal" and sys.platform == "darwin":
                if self.folder.is_symlink():
                    raise LinkError("The Cadence Downloads folder cannot be a symbolic link.")
                self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
                try:
                    subprocess.run(["/usr/bin/open", str(self.folder)], check=True, timeout=5)
                except subprocess.SubprocessError:
                    raise LinkError("Could not open the Downloads folder in Finder.") from None
                return {"opened": True}
            path = self._path(payload.get("id"))
            if action == "remove":
                if path:
                    path.unlink()
                    self.library.forget(payload["id"])
                return {"removed": bool(path)}
            if action != "read" or not path:
                raise LinkError("Could not find this download.")
            with open(path, "rb", opener=_no_follow) as stream:
                data = stream.read(OUTPUT_LIMIT + 1)
            if not 0 < len(data) <= OUTPUT_LIMIT:
                raise LinkError("Invalid download size.")
            return data

    def write(self, key, title, stream, size, *, cancelled):
        if not 0 < size <= OUTPUT_LIMIT:
            raise LinkError("Choose a nonempty MP3 up to 64 MiB.")
        with self.lock:
            if self._path(key):
                raise LinkError("Already downloaded. Reload Cadence to see it.")
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self.folder / f"{_title(title)} [{key}].mp3"
        tmp = tempfile.NamedTemporaryFile(dir=self.folder, delete=False, buffering=0)
        temp = Path(tmp.name)
        try:
            with tmp as output:
                while size:
                    if cancelled():
                        raise ConnectionAbortedError
                    block = stream.read(min(size, 65536))
                    if not block:
                        raise LinkError("Incomplete MP3 upload.")
                    if output.write(block) != len(block):
                        raise LinkError("Could not finish writing the MP3.")
                    size -= len(block)
                inspected = inspect_mp3(output, cancelled)
            with self.lock:
                if cancelled():
                    raise ConnectionAbortedError
                if self._path(key):
                    raise LinkError("Already downloaded. Reload Cadence to see it.")
                os.link(temp, path)
                try:
                    tags = self.library.index(path, key, cancelled, inspected=inspected)
                except Exception:
                    path.unlink(missing_ok=True)
                    raise
            return {"saved": True, "tags": tags}
        finally:
            temp.unlink(missing_ok=True)


def _no_follow(path, flags):
    return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0))
