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

    def test_explicit_downloads_and_enclosures(self):
        page = parse("""
            <a href="ordinary.mp3">Other page</a>
            <a download href="cover.png">Cover</a>
            <a download href="concert.mp4?edition=2">Video</a>
            <link rel="enclosure" href="concert.mp4?edition=2" type="video/mp4">
            <link rel="alternate ENCLOSURE" href="track" type="audio/ogg">
            <a download="talk.wav" href="/download/1" title="Talk"></a>
        """)
        self.assertEqual(page["kind"], "playlist")
        self.assertEqual(page["tracks"], [
            {"url": BASE + "concert.mp4?edition=2", "title": "concert"},
            {"url": BASE + "track", "title": "track"},
            {"url": "https://publisher.example/download/1", "title": "Talk"},
        ])

    def test_download_requires_media_and_public_destination(self):
        for url in ("notes.pdf", "http://127.0.0.1/private.wav", "file:///clip.mp4"):
            with self.subTest(url=url), self.assertRaises(LinkError):
                parse(f'<a download href="{url}">File</a>')

    def test_inline_player_elements(self):
        page = parse("""
            <base href="/events/"><video id="broadcast"></video>
            <script type="module">
              const root = "../files/"
              document.addEventListener("DOMContentLoaded", () => {
                const player = document.getElementById('broadcast')
                player.setAttribute("src", root + "first.mp4")
              })
            </script>
            <script>
              const audio = new Audio("second.wav");
              const other = document.createElement("audio");
              other.src = "third.m4a";
              document.querySelector("video").src = "/files/first.mp4";
            </script>
        """)
        self.assertEqual(page["kind"], "playlist")
        self.assertEqual([t["title"] for t in page["tracks"]], ["first", "second", "third"])
        self.assertEqual(page["tracks"][0]["url"], "https://publisher.example/files/first.mp4")

    def test_lazy_sources_and_constant_template(self):
        page = parse("""
            <audio><source data-src="song.wav"></audio>
            <script>const folder = "album"; new Audio(`${folder}/sample.mp3`);</script>
        """)
        self.assertEqual([t["url"] for t in page["tracks"]], [BASE + "song.wav", BASE + "album/sample.mp3"])

    def test_structured_player_sources(self):
        page = parse("""
            <script type="application/ld+json">
            {"@graph":[{"@type":"WebPage","video":{"@type":"VideoObject",
                "name":"Concert","contentUrl":"recording.mp4","embedUrl":"player"}},
                {"@type":"ImageObject","contentUrl":"cover.jpg"}]}
            </script>
        """)
        self.assertEqual(page["tracks"], [{"title": "Concert", "url": BASE + "recording.mp4"}])
        configured = parse("""
            <video title="Talk" data-setup='{"sources":[{"src":"a.mp4"},{"src":"b.mp4"}]}'></video>
        """)
        self.assertEqual(configured["tracks"], [{"title": "Talk", "url": BASE + "a.mp4"}])

    def test_skip_unrelated_or_dynamic_scripts(self):
        for markup in (
            """<script src="/external.js">new Audio("ignored.mp3")</script>""",
            """<script>/* new Audio('comment.mp3'); */ const text = "new Audio('fake.mp3')";</script>""",
            """<script>if (false) { new Audio('unused.mp3'); }</script>""",
            """<script>const x = document.createElement('img'); x.src = 'cover.jpg';</script>""",
            """<script>const a = new Audio("prefix/" + getToken());</script>""",
            """<script>const a = new Audio(`file-${dynamic}.mp3`);</script>""",
            """<script>fetch('/api'); setupPlayer();</script>""",
            """<script type="application/ld+json">{"@type":"AudioObject","embedUrl":"player"}</script>""",
            """<script>""" + " " * 131072 + """new Audio("large.mp3")</script>""",
        ):
            with self.subTest(markup=markup[:80]), self.assertRaises(LinkError):
                parse(markup)
        page = parse("""<audio src="main.mp3"></audio><script>new Audio("other.mp3")</script>""")
        self.assertEqual([t["title"] for t in page["tracks"]], ["main"])

    def test_player_source_limits(self):
        for src in ("http://127.0.0.1/x", "file:///test.mp4", "blob:https://example.org/id",
                    "https://music.apple.com/a", "https://cdn.spotifycdn.com/test.mp3",
                    "https://www.youtube.com/watch?v=test1234567", "index.m3u8", "dash.mpd"):
            with self.subTest(src=src), self.assertRaises(LinkError):
                parse(f'<script>new Audio("{src}")</script>')
        with self.assertRaisesRegex(LinkError, str(MAX_TRACKS)):
            parse('<script>' + 'new Audio("x.mp3");' * (MAX_TRACKS + 1) + '</script>')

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
