"""Bundled metadata, source isolation and license checks without live requests."""
from contextlib import contextmanager
import hashlib
import io
import unittest
from unittest.mock import patch

import cc0_music
from remote import LinkError
from song_search import direct_matches, find_recording, prepare_song, search_recordings


class CC0Tests(unittest.TestCase):
    def test_scoped_search_uses_only_metadata(self):
        with patch("song_search.open_remote") as remote:
            jazz, = search_recordings("Martini Sunset", catalog="FreePD")["recordings"]
            self.assertEqual(jazz["size"], 5571850)
            self.assertEqual(jazz["license"], "CC0")
            self.assertIn("/stream/Miscellaneous/Martini%20Sunset.mp3", jazz["url"])
            self.assertTrue(search_recordings("upbeat", catalog="FreePD")["recordings"])
            songs = search_recordings("pebonius", catalog="OpenGameArt")["recordings"]
            self.assertTrue(any(t["title"] == "peaceful theme" for t in songs))
            self.assertTrue(all(t["catalog"] == "OpenGameArt" for t in songs))
            self.assertEqual(len(songs), len({t["sha256"] for t in songs}))
            with self.assertRaises(LinkError):
                search_recordings("music", catalog="garbage")
            for selection in (jazz["url"] + "?other", cc0_music.RAW + "other/repo/main/test.mp3"):
                with self.assertRaises(LinkError):
                    find_recording("Martini Sunset", selection=selection)
            remote.assert_not_called()

    def test_inline_search_is_local_and_capped(self):
        with patch("song_search.open_remote") as fetch:
            hits = search_recordings("music", catalog="Indexed")
            self.assertGreater(hits["count"], 8)
            self.assertEqual(len(hits["recordings"]), 8)
            sparks = search_recordings("Sparks", catalog="Indexed")["recordings"]
            self.assertIn(("Sparks", "Zane Little"), [(s["title"], s["artist"]) for s in sparks])
            self.assertEqual(search_recordings("Sparks Coldplay", catalog="Indexed")["count"], 0)
            fetch.assert_not_called()

    def test_more_cc0_audio_sources(self):
        for source, name, artist, folder in [
            ("Freesound", "Fantasy classical themes", "theojt", "freesound.org"),
            ("Chosic", "Roller Fever", "Loyalty Freak Music", "chosic.com"),
            ("Free Music Archive", "2 Hour Delay", "HoliznaCC0", "freemusicarchive.org"),
        ]:
            with patch("song_search.open_remote") as fetch:
                track, = search_recordings(name, catalog=source)["recordings"]
                self.assertEqual(track["artist"], artist)
                self.assertEqual(track["license"], "CC0")
                self.assertGreater(track["size"], 1000000)
                self.assertIn("/main/" + folder + "/", track["url"])
                self.assertEqual(len(track["gitBlob"]), 40)
                self.assertEqual(track, find_recording(name, selection=track["url"]))
                self.assertIn(track, search_recordings("", catalog=source)["recordings"])
                fetch.assert_not_called()

    def test_direct_batch_requires_title_and_artist(self):
        with patch("song_search.open_remote") as fetch:
            rows = [["Roller Fever", "Wrong artist"], ["2 Hour Delay", "HoliznaCC0"],
                    ["roller fever", "Loyalty Freak Music"], ["Roller Fever", ""]]
            result = direct_matches(rows, cancelled=lambda: False)["matches"]
            self.assertIsNone(result[0])
            self.assertEqual(result[1]["catalog"], "Free Music Archive")
            self.assertEqual(result[2]["catalog"], "Chosic")
            self.assertIsNone(result[3])
            for invalid in [[], [None, 1], ["too long" * 50, "artist"]]:
                with self.assertRaises(LinkError):
                    direct_matches([invalid], cancelled=lambda: False)
            fetch.assert_not_called()

    def test_outage_does_not_hide_indexed_results(self):
        with patch("song_search.open_remote", side_effect=LinkError("Unavailable")):
            result = search_recordings("Martini Sunset")
        self.assertEqual(result["recordings"][0]["title"], "Martini Sunset")
        self.assertIn("Wikimedia Commons", result["notice"])

    def test_recheck_license_and_source_fingerprint_before_conversion(self):
        for catalog, title in [("FreePD", "Martini Sunset"), ("OpenGameArt", "peaceful theme")]:
            entry = search_recordings(title, catalog=catalog)["recordings"][0]
            calls = []

            @contextmanager
            def read(url, *, allow_redirects):
                self.assertFalse(allow_redirects)
                calls.append(url)
                data = b"license" if url.endswith("/LICENSE") else bytes(entry["size"])
                with io.BytesIO(data) as response:
                    response.getheader = {"Content-Type": "audio/mpeg"}.get
                    yield url, response

            with self.subTest(catalog=catalog), patch("song_search.open_remote", read), \
                    patch("media._extract") as encode:
                with self.assertRaisesRegex(LinkError, "license changed"):
                    prepare_song(title, selection=entry["url"])
                self.assertEqual(calls, [cc0_music.root_url(entry["part"]) + "LICENSE"])
                with patch("cc0_music.LICENSE_DIGEST", hashlib.sha256(b"license").hexdigest()):
                    with self.assertRaisesRegex(LinkError, "changed|does not match"):
                        prepare_song(title, selection=entry["url"])
                self.assertEqual(calls[-1], entry["url"])
                encode.assert_not_called()
