"""Read-only indexing, incremental refresh and durable library writes."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from library_db import Library
from remote import LinkError
from test_server import mp3_bitrate, tone_mp3


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.library = Library(self.root)

    def request(self, action, **values):
        return self.library.manage({"action": action, **values}, cancelled=lambda: False)

    def test_empty_library_and_no_playlists(self):
        state = {"tracks": [], "lists": []}
        self.request("save", revision=0, library=state)
        self.assertEqual(self.request("load")["library"], state)
        state["tracks"].append({"id": "own", "title": "My recording"})
        self.request("save", revision=1, library=state)
        self.assertEqual(self.request("load")["library"], state)

    def test_reopen_and_reject_stale_or_inconsistent_edits(self):
        self.assertEqual(self.request("load")["revision"], 0)
        state = {"tracks": [{"id": "0", "title": "First", "liked": True}],
                 "lists": [{"name": "Mix", "ids": ["0"]}]}
        self.request("save", revision=0, library=state)
        self.library = Library(self.root)
        with self.assertRaisesRegex(LinkError, "Reload"):
            self.request("save", revision=0, library=state)
        with self.assertRaisesRegex(LinkError, "playlist"):
            self.request("save", revision=1, library={
                **state, "lists": [{"name": "Missing", "ids": ["unknown"]}]})
        self.assertEqual(self.request("load")["library"], state)

    def test_incremental_scan_detects_replacement_and_ignores_symlinks(self):
        folder = self.library.music / "Band"
        folder.mkdir(parents=True)
        original = tone_mp3()
        file = folder / "Recording.MP3"
        file.write_bytes(original)
        (folder / "link.mp3").symlink_to(file)
        (folder / "notes.txt").write_text("Local files")
        song, = self.request("scan")["files"]
        self.assertEqual(song["title"], "Recording")
        with patch("library_db.inspect_mp3", side_effect=AssertionError("re-probed")):
            self.assertEqual(self.request("scan")["files"], [song])
        self.assertEqual(self.request("read", id=song["id"]), original)
        file.write_bytes(b"invalid")
        with self.assertRaises(LinkError):
            self.request("read", id=song["id"])
        self.assertEqual(self.request("scan"), {"files": [], "skipped": 1})
        file.write_bytes(original)
        self.assertEqual(self.request("scan")["files"][0]["id"], song["id"])
        file.unlink()
        self.assertEqual(self.request("scan")["files"], [])
        with self.assertRaises(LinkError):
            self.request("read", id=song["id"])
        with self.assertRaises(LinkError):
            self.request("read", id="../Library.sqlite3")

    def test_music_formats_are_read_only_and_converted_on_demand(self):
        folder = self.library.music / "Album"
        folder.mkdir(parents=True)
        originals = {}
        for suffix in ("M4A", "aac", "flac", "ogg", "opus", "wav", "aif", "aiff"):
            path = folder / f"Track {suffix}.{suffix}"
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=1",
                "-metadata", "artist=Cadence tests", "-metadata", "album=Test album",
                "-metadata", "title=" + path.stem, str(path),
            ], check=True)
            originals[path.stem] = (path, path.read_bytes())
        with patch("library_db.extract_bytes", side_effect=AssertionError("encoded during scan")):
            songs = self.request("scan")["files"]
        self.assertEqual({song["title"] for song in songs}, set(originals))
        with patch("library_db.list_tracks", side_effect=AssertionError("re-probed")):
            self.assertEqual(self.request("scan")["files"], songs)
        for song in songs:
            with self.subTest(song=song["title"]):
                path, original = originals[song["title"]]
                if path.suffix in (".M4A", ".flac", ".ogg", ".opus"):
                    self.assertEqual(song["artist"], "Cadence tests")
                    self.assertEqual(song["album"], "Test album")
                self.assertEqual(mp3_bitrate(self.request("read", id=song["id"])), 256)
                self.assertEqual(path.read_bytes(), original)
        self.assertEqual(len(list(folder.iterdir())), len(originals))
        self.assertFalse((self.root / "Downloads").exists())

    def test_invalid_music_files_and_changed_sources_are_excluded(self):
        folder = self.library.music
        folder.mkdir()
        source = folder / "Song.flac"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=1",
                        str(source)], check=True)
        (folder / "link.flac").symlink_to(source)
        (folder / "misnamed.wav").write_bytes(tone_mp3())
        (folder / "unreadable.m4a").write_bytes(b"unreadable")
        with (folder / "large.aac").open("wb") as stream:
            stream.truncate(64 * 1024 * 1024 + 1)
        result = self.request("scan")
        self.assertEqual(result["skipped"], 3)
        song, = result["files"]
        source.write_bytes(b"changed")
        with self.assertRaisesRegex(LinkError, "Rescan"):
            self.request("read", id=song["id"])
