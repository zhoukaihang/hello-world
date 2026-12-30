"""Playlist import is metadata-only and preserves the order of the first usable rows."""
import unittest
from unittest.mock import patch

from playlist_csv import parse
from remote import LinkError


class PlaylistCSVTests(unittest.TestCase):
    def read(self, text):
        return parse(text.encode("utf-8-sig"), cancelled=lambda: False)

    def test_export_with_multiline_and_unavailable_rows(self):
        with patch("remote.open_remote") as fetch:
            result = self.read(
                "Playlist Title,Video ID,Video Title,Channel Name,Duration,Availability Status,Description,Video URL\r\n"
                'mix,abcdefghijk,"晴天, live",Jay Chou,04:30,available,"line 1\nline 2",https://example.com/\r\n'
                "mix,abcdefghijk,Duplicate,,,,,\r\n"
                "mix,12345678901,Hidden,,,unavailable,,\r\n"
                "mix,12345678902,Private video,,,,,\r\n"
                "mix,../bad,Invalid,,,,,\r\n"
                "mix,abcdefghij-,群青,YOASOBI,01:01:01,available,,\r\n")
            fetch.assert_not_called()
        self.assertEqual(result["name"], "mix")
        self.assertEqual(result["skipped"], 4)
        first, second = result["entries"]
        self.assertEqual(first["title"], "晴天, live")
        self.assertEqual(first["url"], "https://www.youtube.com/watch?v=abcdefghijk")
        self.assertEqual([first["duration"], second["duration"]], [270, 3661])

    def test_alternatives_take_ids_only(self):
        result = self.read(
            "Video ID,Video Title,Recording Title,Spotify Track ID\n"
            "abcdefghijk,Demo,Example,0123456789ABCDEFGHIJKL\n"
            "lmnopqrstuv,Other,,https://example.org/track\n")
        first, second = result["entries"]
        self.assertEqual(first["spotifyId"], "0123456789ABCDEFGHIJKL")
        self.assertEqual(first["recordingTitle"], "Example")
        self.assertNotIn("spotifyId", second)
        self.assertNotIn("spotifyUri", first)

    def test_bad_input(self):
        for text in ["", "Video URL\nhttps://example.com/", "Video ID,Video Title\n123,Test",
                     'Video ID,Video Title\nabcdefghijk,"unclosed']:
            with self.assertRaises(LinkError):
                self.read(text)
