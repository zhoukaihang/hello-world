import unittest

from catalog import MAX_TRACKS, filename, parse_document
from remote import LinkError

BASE = "https://publisher.example/shows/"


def parse(text, path="index", mime="text/html"):
    return parse_document(BASE + path, mime, text.encode())


class DocumentTests(unittest.TestCase):
    def test_media_element_picks_one_source(self):
        page = parse("""
            <title>Recording &amp; Q&amp;A</title>
            <base href="/music/">
            <meta name="author" content="Lee">
            <picture><source src="ignored.jpg"></picture>
            <video><source src="clip one.webm"><source src="two.mp4"></video>
        """)
        self.assertEqual(page["kind"], "track")
        self.assertEqual(page["title"], "Recording & Q&A")
        self.assertEqual(
            page["tracks"],
            [
                {
                    "url": "https://publisher.example/music/clip%20one.webm",
                    "title": "Recording & Q&A",
                    "artist": "Lee",
                }
            ],
        )

    def test_media_collection_ignores_scripts_and_embeds(self):
        page = parse("""
            <title>Set</title>
            <script>let text = '<audio src="never.mp3">'</script>
            <iframe src="video"><audio src="never.mp3"></audio></iframe>
            <audio title="First" src="1.mp3"></audio>
            <video src="Second.webm"></video>
        """)
        self.assertEqual((page["kind"], page["title"]), ("playlist", "Set"))
        self.assertEqual([t["title"] for t in page["tracks"]], ["First", "Second"])

    def test_open_graph(self):
        page = parse("""
            <meta property="og:title" content="A &amp; B">
            <meta property="og:video:secure_url" content="//cdn.example/v.mp4">
        """)
        self.assertEqual(
            page["tracks"],
            [
                {"url": "https://cdn.example/v.mp4", "title": "A & B"},
            ],
        )
        with self.assertRaises(LinkError):
            parse(
                '<meta property="og:video" content="/embed"><meta property="og:video:type" content="text/html">'
            )

    def test_extended_m3u(self):
        playlist = parse(
            "\ufeff#EXTM3U\r\n#PLAYLIST:My set\n#EXTINF:1,First, part 1\n"
            "../one.mp3\n#comment\nA%20song.ogg?token=secret",
            mime="audio/x-mpegurl; charset=utf-8",
        )
        self.assertEqual(playlist["title"], "My set")
        self.assertEqual(
            playlist["tracks"][0],
            {
                "title": "First, part 1",
                "url": "https://publisher.example/one.mp3",
            },
        )
        self.assertEqual(playlist["tracks"][1]["title"], "A song")

    def test_single_entry_playlist(self):
        playlist = parse("only.mp3", "set.m3u", "text/plain")
        self.assertEqual(playlist["kind"], "playlist")
        self.assertEqual(playlist["title"], "set")

    def test_pls_uses_index_order(self):
        playlist = parse(
            "[playlist]\nFile2=/B.ogg\ntitle1=A\nFILE1=/one.mp3\nVersion=2"
        )
        self.assertEqual([t["title"] for t in playlist["tracks"]], ["A", "B"])

    def test_rss_enclosure(self):
        playlist = parse(
            """<?xml version="1.0"?>
            <rss><channel><title>Radio</title>
            <item><link>/article</link></item>
            <item><title>Morning</title><enclosure type="audio/mpeg" url="01.mp3"/></item>
            </channel></rss>""",
            mime="application/rss+xml",
        )
        self.assertEqual(playlist["title"], "Radio")
        self.assertEqual(
            playlist["tracks"], [{"url": BASE + "01.mp3", "title": "Morning"}]
        )

    def test_atom_enclosure(self):
        playlist = parse("""
            <feed xmlns="http://www.w3.org/2005/Atom" xml:base="/episodes/">
            <entry><title>Show 1</title><author><name>DJ</name></author>
            <link href="first.html"/><link rel="enclosure" href="first.mp3"/>
            </entry></feed>""")
        self.assertEqual(
            playlist["tracks"],
            [
                {
                    "url": "https://publisher.example/episodes/first.mp3",
                    "title": "Show 1",
                    "artist": "DJ",
                }
            ],
        )

    def test_rejects_unsafe_or_unsupported_documents(self):
        for text in (
            "#EXTM3U\n#EXT-X-TARGETDURATION:10\nsegment.ts",
            "#EXTM3U\ntrack.mp3\nhttp://127.0.0.1/hidden",
            "<audio src='javascript:alert(1)'></audio>",
            "<base href='file:///'><audio src='hidden.mp3'>",
            "[playlist]\nFile1=ftp://cdn.example/media",
            "<!DOCTYPE rss [<!ENTITY x 'bad'>]><rss>&x;</rss>",
            "<rss><channel>",
            "<script>video.play()</script>",
            "<iframe src='https://video.example/watch'></iframe>",
            "no uploads",
            "#EXTM3U\n",
        ):
            with self.subTest(text=text), self.assertRaises(LinkError):
                parse(text)

    def test_limits(self):
        self.assertLessEqual(len(filename(BASE + "a" * 300 + ".ogg")), 160)
        with self.assertRaisesRegex(LinkError, str(MAX_TRACKS)):
            parse("#EXTM3U\n" + "a.mp3\n" * (MAX_TRACKS + 1))


if __name__ == "__main__":
    unittest.main()
