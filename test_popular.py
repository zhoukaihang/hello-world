"""The chart index is metadata only. Vocal classics have separate verified sources."""
import unittest
from unittest.mock import patch

import popular
import song_search
from remote import LinkError


class DiscoveryTests(unittest.TestCase):
    def search(self, title):
        return popular.search(title, cancelled=lambda: False)["songs"]

    def test_direct_ids_and_artist_search(self):
        with patch("song_search.open_remote") as fetch:
            match = self.search("The Weeknd Blinding Lights")[0]
            self.assertEqual(match["spotifyId"], "0sf12qNH5qcw8qpgymFOqD")
            self.assertEqual(match["usPeak"], 1)
            self.assertNotIn("url", match)
            self.assertEqual(self.search("Espresso Sabrina")[0]["artist"], "Sabrina Carpenter")
            self.assertEqual(self.search("bruno mars apt")[0]["title"], "APT.")
            self.assertEqual(self.search("Shape of You")[0]["artist"], "Ed Sheeran")
            fetch.assert_not_called()

    def test_regional_history(self):
        with patch("song_search.open_remote") as fetch:
            song = self.search("群青 YOASOBI")[0]
            self.assertIn("Japan", song["regionalPeaks"])
            self.assertIn("Taiwan", self.search("晴天 Jay Chou")[0]["regionalPeaks"])
            self.assertFalse(song["usPeak"])
            self.assertNotIn("url", song)
            fetch.assert_not_called()

    def test_invalid_queries_and_bounded_results(self):
        for title in (None, {}, "https://example.com/", "a" * 161, "!!"):
            with self.assertRaises(LinkError):
                self.search(title)
        self.assertLessEqual(len(self.search("")), 80)
        self.assertEqual(self.search("xyzzynonexistent"), [])
        with self.assertRaises(LinkError):
            song_search.search_recordings("Espresso", catalog="Popular songs")

    def test_vocal_metadata_and_aliases(self):
        with patch("song_search.open_remote") as fetch:
            def classics(query):
                return song_search.search_recordings(query, catalog="Vocal classics")["recordings"]
            self.assertEqual(len(classics("")), 54)
            self.assertEqual(classics("O Sole Mio")[0]["artist"], "Enrico Caruso")
            self.assertEqual(classics("Take Me Out to the Ballgame"), classics("Take Me Out to the Ball Game"))
            song = classics("Over There")[0]
            self.assertEqual(song["artist"], "Nora Bayes")
            self.assertEqual(song["license"], "Public domain")
            self.assertEqual(song["size"], 2744395)
            self.assertEqual(song_search.find_recording("Over There", selection=song["url"]), song)
            with self.assertRaises(LinkError):
                song_search.find_recording("O Sole Mio", selection=song["url"])
            fetch.assert_not_called()
