"""No live catalog or media requests. Use synthetic PCM to exercise FFmpeg."""

import io
import json
import subprocess
import unittest
import wave
from contextlib import contextmanager
from unittest.mock import patch

import song_search
from remote import LinkError
from test_server import mp3_bitrate

URL = "https://upload.wikimedia.org/wikipedia/commons/a/af/Signal.wav"


ALT = "https://upload.wikimedia.org/wikipedia/commons/b/bc/Signal_live.wav"


def listing(size):
    return {
        "ns": 6,
        "title": "File:Signal test.wav",
        "imageinfo": [{
            "url": URL,
            "mime": "audio/wav",
            "mediatype": "AUDIO",
            "size": size,
            "extmetadata": {
                "LicenseShortName": {"value": "Public domain"},
                "Copyrighted": {"value": "False"},
                "AttributionRequired": {"value": "false"},
            },
        }],
    }


@contextmanager
def catalog_fixture(*, alternatives=False):
    pcm = subprocess.check_output([
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=4",
        "-f", "s16le", "-",
    ])
    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setparams((1, 2, 44100, 0, "NONE", ""))
        writer.writeframes(pcm)
    wav = output.getvalue()
    calls = []
    page = listing(len(wav))
    pages = [page]
    if alternatives:
        alt = listing(len(wav))
        alt["title"] = "File:Signal live concert.wav"
        alt["imageinfo"][0]["url"] = ALT
        alt["imageinfo"][0]["extmetadata"]["LicenseShortName"]["value"] = "CC0"
        protected = listing(len(wav))
        protected["imageinfo"][0]["extmetadata"]["Copyrighted"]["value"] = "True"
        protected["title"] = "File:Signal restricted.wav"
        protected["imageinfo"][0]["url"] = ALT.replace("live", "restricted")
        pages = [alt, protected, page, page]

    @contextmanager
    def remote(url, *, allow_redirects):
        assert not allow_redirects
        calls.append(url)
        if url.startswith(song_search.API + "?"):
            data = json.dumps({"query": {"pages": pages}}).encode()
            mime = "application/json"
        else:
            assert url == URL or (alternatives and url == ALT)
            data, mime = wav, "audio/wav"
        with io.BytesIO(data) as response:
            response.getheader = {"Content-Type": mime}.get
            yield url, response

    with (patch("song_search.open_remote", remote), patch("song_search._librosa", return_value={}),
          patch("song_search.cc0_music.search", return_value={})):
        yield calls, page


class SongTests(unittest.TestCase):
    def test_fetch_one_eligible_match_and_encode(self):
        with catalog_fixture() as (calls, page):
            item, mp3 = song_search.prepare_song("Signal")
            self.assertEqual(item["title"], "Signal test")
            self.assertEqual(mp3_bitrate(mp3), 192)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[-1], URL)
            page["imageinfo"][0]["size"] += 1
            with self.assertRaisesRegex(LinkError, "incomplete"):
                song_search.prepare_song("Signal")

    def test_reject_unverified_results_before_media_request(self):
        with catalog_fixture() as (calls, page):
            info = page["imageinfo"][0]
            metadata = info["extmetadata"]
            for field, value in [
                ("LicenseShortName", "CC BY"), ("Copyrighted", "True"),
                ("AttributionRequired", "true"), ("Copyrighted", ""),
            ]:
                with patch.dict(metadata, {field: {"value": value}}):
                    with self.assertRaises(LinkError):
                        song_search.prepare_song("Signal")
            with patch.dict(info, url="https://upload.wikimedia.org.invalid/clip.wav"):
                with self.assertRaises(LinkError):
                    song_search.prepare_song("Signal")
            with self.assertRaises(LinkError):
                song_search.prepare_song("completely different title")
            self.assertTrue(all(url.startswith(song_search.API) for url in calls))

    def test_choose_ranked_recording_and_verify_before_transfer(self):
        with catalog_fixture(alternatives=True) as (calls, page):
            matches = song_search.search_recordings("Signal")["recordings"]
            self.assertEqual([m["url"] for m in matches], [URL, ALT])
            self.assertEqual([m["license"] for m in matches], ["Public domain", "CC0"])
            self.assertEqual(len(calls), 1)
            self.assertTrue(calls[0].startswith(song_search.API))
            item, audio = song_search.prepare_song("Signal", selection=ALT)
            self.assertEqual(item["title"], "Signal live concert")
            self.assertEqual(mp3_bitrate(audio), 192)
            self.assertEqual(calls[-1], ALT)
            calls.clear()
            page["imageinfo"][0]["extmetadata"]["Copyrighted"]["value"] = "True"
            for selection in (URL, "https://example.org/unknown.wav", "", 1):
                with self.subTest(selection=selection), self.assertRaises(LinkError):
                    song_search.prepare_song("Signal", selection=selection)
            self.assertTrue(all(url.startswith(song_search.API) for url in calls))

    def test_reject_invalid_queries(self):
        with patch("song_search.open_remote") as remote:
            for query in [None, [], "  ", "https://example.org", "x" * 161]:
                with self.assertRaises(LinkError):
                    song_search.prepare_song(query)
            remote.assert_not_called()


class CatalogTests(unittest.TestCase):
    def test_live_index_filter_and_integrity_checks(self):
        import hashlib

        base = song_search.AUDIO_BASE
        calls = []
        notice = b'license = "CC-PDM-1.0"\nattribution = "Player (performer)"'
        audio = b"sample"
        registry = (f"Demo.toml {hashlib.sha256(notice).hexdigest()}\n"
                    f"Demo.hq.ogg {hashlib.sha256(audio).hexdigest()}\n").encode()
        sources = {
            song_search.INDEX: b'{"demo":{"path":"Demo","desc":"Demo Piece #2"}}',
            song_search.REGISTRY: registry,
            base + "Demo.toml": notice,
            base + "Demo.hq.ogg": b"edited",
        }

        @contextmanager
        def remote(url, *, allow_redirects, method="GET"):
            self.assertFalse(allow_redirects)
            calls.append((url, method))
            with io.BytesIO(sources[url]) as response:
                response.getheader = {"Content-Type": "audio/ogg",
                                      "Content-Length": str(len(sources[url]))}.get
                yield url, response

        with patch("song_search.open_remote", remote), patch(
                "song_search._commons", side_effect=LinkError("Offline")):
            result = song_search.search_recordings("Demo Piece No 2")
            self.assertIn("Offline", result["notice"])
            item, = result["recordings"]
            self.assertEqual(item["artist"], "Player")
            self.assertEqual(calls[-1], (item["url"], "HEAD"))
            with self.assertRaisesRegex(LinkError, "does not match"):
                song_search.prepare_song("Demo", selection=item["url"])
            calls.clear()
            sources[base + "Demo.toml"] = b'license = "CC-BY-4.0"'
            with self.assertRaisesRegex(LinkError, "Unverified"):
                song_search.find_recording("Demo", selection=item["url"])
            sources[song_search.REGISTRY] = registry.replace(
                hashlib.sha256(notice).hexdigest().encode(),
                hashlib.sha256(sources[base + "Demo.toml"]).hexdigest().encode())
            with self.assertRaisesRegex(LinkError, "no longer eligible"):
                song_search.find_recording("Demo", selection=item["url"])
            self.assertFalse(any(url == item["url"] for url, _ in calls))
