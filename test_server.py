"""API tests. Source requests use in-memory fixtures, never an external host."""

import http.client
import io
import json
import subprocess
import tempfile
import threading
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import patch

import media
from downloads import Downloads
from library_db import Library
from server import Cadence, ThreadingHTTPServer

HOST = "https://media.example.org"
AD_LINK = "https://ads.example.doubleclick.net/spot.mp4"
PAGE = b"<title>Field recording</title><video><source src='/clip.mp4'></video>"
LIST = b"""#EXTM3U
#PLAYLIST:Morning
#EXTINF:-1,First
clip.mp4
#EXTINF:-1,Second
/watch
"""


def seed_test_playlist(page):
    """Give playback and queue tests a private fixture on an empty profile."""
    page.add_init_script("""
        if (!localStorage.cadence) {
          const tracks = ["Night Drive", "Velvet Sky", "Drift Away"].map((title, i) =>
            ({title, id: "fixture-" + i, artist: "Test Artist", seed: i + 1, art: 1, duration: 24}));
          const lists = [{name: "Late Nights", art: 2, ids: tracks.map(t => t.id)}];
          localStorage.cadence = JSON.stringify({tracks, lists});
        }
    """)


def tone_video():
    return subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=64x64",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440",
            "-t",
            "2",
            "-c:v",
            "mpeg4",
            "-movflags",
            "frag_keyframe+empty_moov",
            "-c:a",
            "aac",
            "-f",
            "mp4",
            "-",
        ]
    )


def tone_mp3():
    # Low sample rate to exercise 256/320 kbps exports from MPEG-2 audio.
    return subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=sample_rate=22050:duration=1",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "64k",
            "-f",
            "mp3",
            "-",
        ]
    )


def mp3_bitrate(data):
    info = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_name,bit_rate",
            "-of",
            "json",
            "-",
        ],
        input=data,
    )
    (stream,) = json.loads(info)["streams"]
    if stream["codec_name"] != "mp3":
        raise AssertionError(stream)
    return int(stream["bit_rate"]) // 1000


@contextmanager
def fixtures(download_folder=None):
    sources = {
        "/watch": ("text/html", PAGE),
        "/js": ("text/html", (
            b"<title>Studio take</title><script src='/unrelated.js'></script>"
            b"<script>const path='/clip'; const player=document.createElement('video');"
            b"player.src=path+'.mp4'; document.body.append(player);</script>"
        )),
        "/js-set": ("text/html", b"<script>new Audio('/clip.mp3'); new Audio('/clip.mp4');</script>"),
        "/js-blocked": ("text/html", b"<script>new Audio('https://cdn.googlevideo.com/x.mp4')</script>"),
        "/js-private": ("text/html", b"<script>new Audio('http://127.0.0.1/private.wav')</script>"),
        "/js-only": ("text/html", b"<script>fetch('/config'); setupPlayer();</script>"),
        "/download": ("text/html", (
            b"<title>Field recording</title><meta name='author' content='Lee'>"
            b"<a download href='/clip.mp4'>Get recording</a>"
        )),
        "/blocked": ("text/html", (
            b"<a download href='https://cdn.googlevideo.com/clip.mp4'>Get file</a>"
        )),
        "/player": ("text/html", (
            b"<video src='https://youtu.be/test1234567'></video>"
        )),
        "/set.m3u": ("audio/x-mpegurl", LIST),
        "/mixed.m3u": ("audio/x-mpegurl", LIST + AD_LINK.encode() + b"\n"),
        "/clip.mp4": ("video/mp4", tone_video()),
        "/clip.mp3": ("audio/mpeg", tone_mp3()),
        "/invalid.mp4": ("video/mp4", b"not media"),
    }
    sources["/file"] = sources["/clip.mp4"]
    requests = []

    @contextmanager
    def fake_remote(url, *, filter_ads):
        requests.append(url)
        if url == AD_LINK:
            assert filter_ads is False
            mime, data = sources["/clip.mp4"]
        else:
            assert url.startswith(HOST + "/"), url
            mime, data = sources[url[len(HOST) :]]
        with io.BytesIO(data) as response:
            response.getheader = {
                "Content-Type": mime,
                "Content-Length": str(len(data)),
            }.get
            yield url, response

    with (
        patch("media.open_remote", fake_remote),
        tempfile.TemporaryDirectory() as temp,
        ThreadingHTTPServer(("127.0.0.1", 0), Cadence) as server,
    ):
        server.downloads = Downloads(download_folder or temp, library=Library(temp))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port, requests
        finally:
            server.shutdown()
            thread.join()


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port, cls.requests = cls.enterClassContext(fixtures())

    def setUp(self):
        self.requests.clear()

    def api(self, op, link, expected=200, *, filter_ads=None, bitrate=..., **headers):
        payload = {"url": link}
        if filter_ads is not None:
            payload["filterAds"] = filter_ads
        if bitrate is not ...:
            payload["bitrate"] = bitrate
        return self.post(
            op, json.dumps(payload), "application/json", expected, **headers
        )

    def upload(self, data, expected=200, **headers):
        return self.post(
            "convert", data, "application/octet-stream", expected, **headers
        )

    def post(self, op, data, mime, expected, **headers):
        with closing(http.client.HTTPConnection("127.0.0.1", self.port)) as conn:
            conn.request(
                "POST",
                "/api/" + op,
                data,
                {"Content-Type": mime, **headers},
            )
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(expected, response.status, body[:200])
            self.assertEqual("no-store", response.getheader("Cache-Control"))
            if response.getheader("Content-Type").startswith("audio/"):
                return body
            return json.loads(body)

    def test_downloads_require_local_request_and_specific_header(self):
        body = json.dumps({"action": "list"})
        self.post("downloads", body, "application/json", 403)
        headers = {"X-Cadence-Library": "1"}
        self.post("downloads", body, "application/json", 403,
                  Origin="https://foreign.example", **headers)
        index = self.post("downloads", body, "application/json", 200, **headers)
        self.assertEqual(index["files"], [])

    def test_library_origin_and_header(self):
        body = json.dumps({"action": "load"})
        self.post("library", body, "application/json", 403)
        headers = {"X-Cadence-Library": "1"}
        self.post("library", body, "application/json", 403,
                  Origin="https://foreign.example", **headers)
        result = self.post("library", body, "application/json", 200, **headers)
        self.assertEqual(result["revision"], 0)

    def test_scanned_m4a_uses_local_player_without_fetching(self):
        def request(**payload):
            return self.post("library", json.dumps(payload), "application/json", 200,
                             **{"X-Cadence-Library": "1"})
        music = Path(request(action="load")["music"])
        music.mkdir(exist_ok=True)
        source = music / "Local.m4a"
        self.addCleanup(source.unlink, missing_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=1",
                        "-metadata", "title=In the library", str(source)], check=True)
        entry, = request(action="scan")["files"]
        self.assertEqual(entry["title"], "In the library")
        self.assertEqual(mp3_bitrate(request(action="read", id=entry["id"])), 256)
        self.assertFalse(self.requests)

    def test_extract_rejects_invalid_options_and_playback_only_links(self):
        for name, value in [
            ("Format", "../mp3"),
            ("Track", "0"),
            ("Track", "-1"),
            ("Track", "1,2"),
            ("Track", "10000"),
            ("Bitrate", "128k"),
        ]:
            with self.subTest(header=name, value=value):
                self.api(
                    "extract", HOST + "/clip.mp4", 400, **{"X-Cadence-" + name: value}
                )
        self.api("extract", "https://youtu.be/test1234567", 422)
        self.api("extract", HOST + "/clip.mp4", 403, Origin="https://other.example")
        self.assertEqual(self.requests, [])

    def discover(self, url, expected=200, discover=True):
        return self.post(
            "extract", json.dumps({"url": url, "discover": discover, "filterAds": False}),
            "application/json", expected,
        )

    def test_discover_converts_single_response_and_waits_for_playlists(self):
        self.assertEqual(mp3_bitrate(self.discover(HOST + "/file")), 192)
        self.assertEqual(self.requests, [HOST + "/file"])
        self.requests.clear()
        self.assertEqual(mp3_bitrate(self.discover(HOST + "/download")), 192)
        self.assertEqual(self.requests, [HOST + "/download", HOST + "/clip.mp4"])
        self.requests.clear()
        result = self.discover(HOST + "/set.m3u")
        self.assertEqual(result["kind"], "playlist")
        self.assertEqual(len(result["tracks"]), 2)
        self.assertEqual(self.requests, [HOST + "/set.m3u"])

    def test_scripted_page_retrieval(self):
        item = self.api("resolve", HOST + "/js")["tracks"][0]
        self.assertEqual(item, {"url": HOST + "/js", "title": "Studio take"})
        self.assertEqual(self.requests, [HOST + "/js"])
        self.requests.clear()
        self.assertEqual(mp3_bitrate(self.discover(item["url"])), 192)
        self.assertEqual(self.requests, [HOST + "/js", HOST + "/clip.mp4"])
        self.requests.clear()
        collection = self.discover(HOST + "/js-set")
        self.assertEqual(collection["kind"], "playlist")
        self.assertEqual(len(collection["tracks"]), 2)
        self.assertEqual(self.requests, [HOST + "/js-set"])

    def test_scripted_page_cannot_contact_restricted_hosts_or_execute_code(self):
        for path in ("/js-blocked", "/js-private", "/js-only"):
            with self.subTest(path=path):
                self.requests.clear()
                self.discover(HOST + path, 422)
                self.assertEqual(self.requests, [HOST + path])

    def test_discover_keeps_playback_restrictions(self):
        self.discover(HOST + "/file", 400, discover="yes")
        for url in (
            "https://youtu.be/test1234567",
            "https://open.spotify.com/track/0123456789ABCDEFGHIJKL",
            "https://music.apple.com/track",
            "https://127.0.0.1/test.mp4",
        ):
            with self.subTest(url=url):
                self.discover(url, 422)
        self.assertEqual(self.requests, [])
        self.discover(HOST + "/blocked", 422)
        result = self.discover(HOST + "/player")
        self.assertEqual(result["tracks"][0]["videoId"], "test1234567")
        self.assertEqual(self.requests, [HOST + "/blocked", HOST + "/player"])

    def test_extract_link_and_output_limits(self):
        self.assertEqual(mp3_bitrate(self.api("extract", HOST + "/watch")), 192)
        self.assertEqual(self.requests, [HOST + "/watch", HOST + "/clip.mp4"])
        for fmt in ("wav", "m4a", "flac"):
            with self.subTest(fmt=fmt), patch("media.OUTPUT_LIMIT", 1024):
                message = self.api(
                    "extract", HOST + "/clip.mp4", 422, **{"X-Cadence-Format": fmt}
                )
                self.assertIn("limit", message["error"])

    def test_extract_lists_and_copies_only_selected_audio_stream(self):
        data = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=black:s=64x64",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=880",
                "-t",
                "1",
                "-map",
                "0:v",
                "-map",
                "1:a",
                "-map",
                "2:a",
                "-c:v",
                "mpeg4",
                "-c:a:0",
                "aac",
                "-c:a:1",
                "flac",
                "-metadata:s:a:0",
                "language=eng",
                "-metadata:s:a:1",
                "language=fra",
                "-f",
                "matroska",
                "-",
            ]
        )

        def extract(fmt, track, expected=200):
            return self.post(
                "extract",
                data,
                "application/octet-stream",
                expected,
                **{"X-Cadence-Format": fmt, "X-Cadence-Track": str(track)},
            )

        self.assertEqual(
            extract("tracks", 1)["tracks"],
            [
                {"number": 1, "language": "eng", "codec": "aac"},
                {"number": 2, "language": "fra", "codec": "flac"},
            ],
        )
        self.assertIn("audio", extract("mp3", 3, 422)["error"])
        for fmt, codec in [("original", "flac"), ("wav", "pcm_s16le"), ("m4a", "aac")]:
            with self.subTest(fmt=fmt):
                info = subprocess.check_output(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-show_entries",
                        "stream=codec_name",
                        "-of",
                        "json",
                        "-",
                    ],
                    input=extract(fmt, 2),
                )
                self.assertEqual(json.loads(info)["streams"], [{"codec_name": codec}])
        self.assertFalse(self.requests)

    def test_explicit_bitrate_reencodes_mp3_but_playback_still_copies(self):
        link = HOST + "/clip.mp3"
        self.assertEqual(mp3_bitrate(self.api("audio", link)), 64)
        for rate in (128, 192, 256, 320):
            with self.subTest(bitrate=rate):
                data = self.api("audio", link, bitrate=rate)
                self.assertEqual(mp3_bitrate(data), rate)
        self.assertEqual(
            mp3_bitrate(self.api("audio", HOST + "/watch", bitrate=128)), 128
        )

    def test_invalid_bitrate_is_rejected_before_fetch_or_conversion(self):
        for invalid in (None, 192.0, "192", True, 64, [], {}):
            with self.subTest(bitrate=invalid):
                msg = self.api("audio", HOST + "/clip.mp3", 400, bitrate=invalid)
                self.assertIn("bitrate", msg["error"])
        for raw in ("", "192.0", "0192", "192k", "192,320", "64"):
            msg = self.upload(b"test", 400, **{"X-Cadence-Bitrate": raw})
            self.assertIn("bitrate", msg["error"])
        self.assertEqual(self.requests, [])

    def test_convert_audio_and_video_without_network_access(self):
        self.assertEqual(mp3_bitrate(self.upload(tone_video())), 192)
        data = self.upload(tone_mp3(), **{"X-Cadence-Bitrate": "320"})
        self.assertEqual(mp3_bitrate(data), 320)
        self.assertEqual(self.requests, [])

    def test_convert_checks_origin_type_size_and_readability(self):
        self.upload(b"test", 403, Origin="https://other.example")
        self.upload(b"test", 403, **{"Sec-Fetch-Site": "cross-site"})
        self.upload(b"test", 415, **{"Content-Type": "application/json"})
        self.upload(b"test", 400, **{"Content-Length": "-1"})
        self.upload(b"test", 400, **{"Transfer-Encoding": "chunked"})
        self.upload(b"", 400)
        self.upload(b"test", 413, **{"Content-Length": str(media.SOURCE_LIMIT + 1)})
        self.assertIn("audio", self.upload(b"not a file", 422)["error"])
        self.upload(LIST, 422)
        with patch("media.OUTPUT_LIMIT", 1024):
            self.assertIn("limit", self.upload(tone_video(), 422)["error"])
        self.assertEqual(self.requests, [])

    def test_convert_aborts_before_ffmpeg_on_short_or_cancelled_upload(self):
        with patch("audio_extract.subprocess.Popen") as spawn:
            with self.assertRaisesRegex(media.LinkError, "ended early"):
                media.convert_file(io.BytesIO(b"abc"), 4)
            with self.assertRaises(ConnectionAbortedError):
                media.convert_file(io.BytesIO(b"abc"), 3, lambda: True)
            with patch("server.SLOTS", threading.BoundedSemaphore(0)):
                self.upload(b"test", 429)
            spawn.assert_not_called()

    def test_ad_filter_applies_to_requests_without_editing_playlists(self):
        result = self.api("resolve", HOST + "/mixed.m3u")
        link = result["tracks"][-1]["url"]
        self.assertEqual(link, AD_LINK)
        for op in ("resolve", "audio"):
            self.assertIn("advertising", self.api(op, link, 422)["error"])
        self.assertEqual(self.requests, [HOST + "/mixed.m3u"])

    def test_ad_filter_opt_out_is_per_request(self):
        self.api("resolve", AD_LINK, 400, filter_ads="false")
        result = self.api("resolve", AD_LINK, filter_ads=False)
        self.assertEqual(result["tracks"][0]["url"], AD_LINK)
        self.assertTrue(self.api("audio", AD_LINK, filter_ads=False))
        self.api("audio", AD_LINK, 422)
        self.api("audio", "http://127.0.0.1/clip.mp4", 422, filter_ads=False)
        self.assertEqual(self.requests, [AD_LINK])

    def test_playlist_is_lazy_even_after_one_play(self):
        result = self.api("resolve", HOST + "/set.m3u")
        self.assertEqual([t["title"] for t in result["tracks"]], ["First", "Second"])
        self.assertEqual(self.requests, [HOST + "/set.m3u"])
        data = self.api("audio", result["tracks"][0]["url"])
        self.assertEqual(self.requests, [HOST + "/set.m3u", HOST + "/clip.mp4"])
        codec = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_name",
                "-of",
                "csv=p=0",
                "-",
            ],
            input=data,
        )
        self.assertEqual(codec.strip(), b"mp3")

    def test_refreshes_page_reference_only_when_played(self):
        doc = self.api("resolve", HOST + "/watch")
        self.assertEqual(doc["tracks"][0]["url"], HOST + "/watch")
        self.assertEqual(self.requests, [HOST + "/watch"])
        self.api("audio", HOST + "/watch")
        self.assertEqual(self.requests, [HOST + "/watch"] * 2 + [HOST + "/clip.mp4"])

    def test_direct_reference_and_official_player_do_not_fetch(self):
        self.api("resolve", HOST + "/clip.mp4")
        video = self.api("resolve", "https://youtu.be/abcdefghijk?t=4")
        self.assertEqual(video["tracks"][0]["videoId"], "abcdefghijk")
        link = "https://music.youtube.com/watch?v=abcdefghijk&list=PL_testing"
        result = self.api("resolve", link)
        self.assertEqual(result["kind"], "playlist")
        self.assertEqual(result["tracks"][0]["playlistId"], "PL_testing")
        self.api("audio", link, 422)
        self.assertEqual(self.requests, [])

    def test_spotify_links_are_player_references_only(self):
        identifier = "0123456789ABCDEFGHIJKL"
        for kind in ("track", "album", "playlist"):
            url = f"https://open.spotify.com/intl-fr/{kind}/{identifier}?si=test"
            result = self.api("resolve", url)
            track, = result["tracks"]
            self.assertEqual(track["spotifyUri"], f"spotify:{kind}:{identifier}")
            self.assertEqual(track["url"], f"https://open.spotify.com/{kind}/{identifier}")
            self.api("audio", url, 422)
        self.api("resolve", "https://open.spotify.com/track/bad", 422)
        self.api("resolve", "https://spotify.link/example", 422)
        self.assertEqual(self.requests, [])

    def test_bad_and_cross_site_requests(self):
        self.api("resolve", "file:///etc/example.mp4", 422)
        self.api("audio", "https://localhost/clip", 422)
        self.api("audio", HOST + "/clip.mp4", 403, Origin="https://other.example")
        self.api("resolve", HOST + "/set.m3u", 403, Host="other.example")
        self.api("audio", HOST + "/clip.mp4", 415, **{"Content-Type": "text/plain"})
        self.assertEqual(self.requests, [])

    def test_limits_and_invalid_audio(self):
        with patch("media.SOURCE_LIMIT", 1024):
            self.assertIn("limit", self.api("audio", HOST + "/clip.mp4", 422)["error"])
        self.api("audio", HOST + "/invalid.mp4", 422)
        self.api("audio", HOST + "/set.m3u", 422)
        with self.assertRaises(ConnectionAbortedError):
            media.prepare_audio(HOST + "/clip.mp4", lambda: True)
