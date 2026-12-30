"""Isolated storage tests. No writes to the user's music library."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from downloads import Downloads, download_folder
from remote import LinkError
from test_server import tone_mp3, tone_video

FIRST = "12345678-1234-4abc-a123-123456789001"
SECOND = "12345678-1234-4abc-a123-123456789002"


class DownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.audio = tone_mp3()

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = self.root / "Cadence" / "Downloads"
        self.library = Downloads(self.folder)

    def write(self, uid, title="A%20song", data=None):
        data = self.audio if data is None else data
        self.library.write(uid, title, io.BytesIO(data), len(data), cancelled=lambda: False)

    def manage(self, action, uid=FIRST):
        return self.library.manage({"action": action, "id": uid}, cancelled=lambda: False)

    def test_mac_folder(self):
        with patch("downloads.sys.platform", "darwin"):
            self.assertEqual(download_folder(), Path.home() / "Library/Application Support/Cadence/Downloads")

    def test_reveal_opens_only_the_managed_folder(self):
        with patch("downloads.sys.platform", "darwin"), patch("downloads.subprocess.run") as run:
            self.assertTrue(self.manage("list")["canReveal"])
            self.manage("reveal", "/etc")
            self.assertTrue(self.folder.is_dir())
            run.assert_called_once_with(["/usr/bin/open", str(self.folder)], check=True, timeout=5)

    def test_distinct_files_round_trip_after_restart(self):
        self.assertEqual(self.manage("list")["files"], [])
        self.assertFalse(self.folder.exists())
        for uid in (FIRST, SECOND):
            self.write(uid, "..%2F%F0%9F%8E%B5%3A%20Song")
        self.library = Downloads(self.folder)
        self.assertEqual(len(list(self.folder.glob("*.mp3"))), 2)
        self.assertEqual({f["id"] for f in self.manage("list")["files"]}, {FIRST, SECOND})
        self.assertEqual(self.manage("read"), self.audio)
        with self.assertRaises(LinkError):
            self.write(FIRST)
        self.assertTrue(self.manage("remove")["removed"])
        self.assertEqual(self.manage("read", SECOND), self.audio)
        self.assertEqual(len(list(self.folder.iterdir())), 1)

    def test_reject_unmanaged_and_invalid_files(self):
        with self.assertRaises(LinkError):
            self.write("../outside")
        for payload in (b"", b"ID3not audio", tone_video()):
            with self.assertRaises(LinkError):
                self.write(FIRST, data=payload)
        self.assertEqual(list(self.folder.iterdir()), [])
        other = self.root / "other.mp3"
        other.write_bytes(self.audio)
        (self.folder / f"link [{FIRST}].mp3").symlink_to(other)
        self.assertEqual(self.manage("list")["files"], [])
        with self.assertRaises(LinkError):
            self.manage("read")
        self.assertFalse(self.manage("remove")["removed"])
        self.assertTrue(other.exists())

    def test_cancelled_write_is_cleaned_up(self):
        with self.assertRaises(ConnectionAbortedError):
            self.library.write(FIRST, "title", io.BytesIO(self.audio), len(self.audio),
                               cancelled=lambda: True)
        self.assertEqual(list(self.folder.iterdir()), [])
