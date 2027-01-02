import io
import unittest
from contextlib import contextmanager
from unittest.mock import patch

import media
from remote import LinkError

ID = "4uLU6hMCjMI75M1A2tKUQC"


def oembed(body):
    @contextmanager
    def opened(url, **_):
        response = io.BytesIO(body)
        response.getheader = lambda name, default=None: default
        yield url, response

    return patch("media.open_remote", opened)


class SpotifyTests(unittest.TestCase):
    def test_links(self):
        for path in ("track", "intl-ja/track", "embed/track"):
            found = media.spotify(f"https://open.spotify.com/{path}/{ID}?si=abc")
            self.assertEqual(found["spotifyUri"], f"spotify:track:{ID}")
        for url in (
            f"https://open.spotify.com.evil.example/track/{ID}",
            "https://open.spotify.com/track/short",
            f"https://open.spotify.com/artist/{ID}",
        ):
            self.assertIsNone(media.spotify(url))

    def test_resolve_uses_title_and_kind(self):
        with patch("media.validate_url", lambda url, **_: url):
            with oembed(b'{"title": "My  Mix"}'):
                result = media.resolve(f"https://open.spotify.com/playlist/{ID}")
            self.assertEqual((result["kind"], result["title"]), ("playlist", "My Mix"))
            with oembed(b"not json"):
                result = media.resolve(f"https://open.spotify.com/track/{ID}")
            self.assertEqual((result["kind"], result["title"]), ("track", "Spotify track"))

    def test_no_audio_extraction(self):
        with self.assertRaises(LinkError):
            media._check_source(f"https://open.spotify.com/track/{ID}")


if __name__ == "__main__":
    unittest.main()
