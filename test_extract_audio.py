"""Offline integration tests for the extract-audio command."""

import io
import json
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

SCRIPT = (
    Path(__file__).resolve().parent
    / ".agents/skills/extract-audio/scripts/extract_audio.py"
)


def probe(path, entries, *options):
    args = ["ffprobe", "-v", "error", *options, "-show_entries", entries, "-of", "json"]
    return json.loads(subprocess.check_output([*args, path]))


class ExtractAudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(
            cls.enterClassContext(tempfile.TemporaryDirectory(prefix="audio test "))
        )
        cls.video = cls.root / "input" / "two tones.mkv"
        cls.video.parent.mkdir()
        args = (
            "ffmpeg -v error -f lavfi -i color=black:s=64x64 "
            "-f lavfi -i sine=frequency=440 -f lavfi -i sine=frequency=880 "
            "-t 1 -map 0:v -map 1:a -map 2:a -c:v mpeg4 -c:a:0 aac -c:a:1 flac "
            "-metadata:s:a:0 language=eng -metadata:s:a:1 language=fra"
        )
        subprocess.run([*args.split(), cls.video], check=True)

    def cli(self, *args, success=True):
        result = subprocess.run(
            [sys.executable, "-B", SCRIPT, *args],
            check=False,
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=20,
        )
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(result.stderr.strip())
            self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def check_audio(self, path, codec, bitrate=None):
        streams = probe(path, "stream=codec_name,bit_rate,codec_type")["streams"]
        self.assertEqual(len(streams), 1)
        self.assertEqual(streams[0]["codec_type"], "audio")
        self.assertEqual(streams[0]["codec_name"], codec)
        if bitrate:
            self.assertEqual(int(streams[0]["bit_rate"]), bitrate * 1000)

    def test_audio_containers_detected_without_extensions(self):
        import media
        for fmt in ("caf", "au", "w64", "ac3", "wv"):
            with self.subTest(fmt=fmt):
                path = self.root / (fmt + ".bin")
                subprocess.run([
                    "ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "sine=duration=1", "-f", fmt, path,
                ], check=True)
                self.cli(path)
                self.check_audio(path.with_suffix(".mp3"), "mp3", 192)
                with path.open("rb") as source:
                    data = media.convert_file(source, path.stat().st_size)
                out = self.root / (fmt + "-app.mp3")
                out.write_bytes(data)
                self.check_audio(out, "mp3", 192)

    def test_default_output_and_no_clobber(self):
        self.cli(self.video)
        target = self.video.with_suffix(".mp3")
        self.check_audio(target, "mp3", 192)
        target.write_bytes(b"existing file")
        self.cli(self.video, success=False)
        self.cli(self.video, "-o", target, success=False)
        self.assertEqual(target.read_bytes(), b"existing file")

    def test_high_quality_audio_input_and_custom_ffmpeg(self):
        audio = self.root / "source.mp3"
        self.cli(self.video, "-o", audio)
        original = audio.read_bytes()
        self.cli(audio, "--high-quality", "--ffmpeg", shutil.which("ffmpeg"))
        self.assertEqual(audio.read_bytes(), original)
        self.check_audio(self.root / "source-converted.mp3", "mp3", 320)
        self.cli(audio, "--high-quality", "--bitrate", "192", success=False)
        self.cli(audio, "--ffmpeg", self.root / "missing-ffmpeg", success=False)

    def test_track_numbers_and_original_packets(self):
        output = self.cli(self.video, "--list-tracks").lower()
        for number, language, codec in [(1, "eng", "aac"), (2, "fra", "flac")]:
            (line,) = [line for line in output.splitlines() if language in line]
            self.assertRegex(line, rf"\b{number}\b")
            self.assertIn(codec, line)
        target = self.video.with_suffix(".mka")
        self.cli(self.video, "--track", "2", "--format", "original")
        self.check_audio(target, "flac")

        def packets(path, stream):
            return probe(
                path,
                "packet=data_hash",
                "-select_streams",
                stream,
                "-show_data_hash",
                "sha256",
            )["packets"]

        original = packets(self.video, "a:1")
        self.assertTrue(original)
        self.assertEqual(packets(target, "a:0"), original)

    def test_inferred_formats_and_custom_bitrate(self):
        for extension, codec in [
            ("wav", "pcm_s16le"),
            ("flac", "flac"),
            ("m4a", "aac"),
        ]:
            with self.subTest(extension=extension):
                target = self.root / f"my audio.{extension}"
                self.cli(self.video, "-o", target)
                self.check_audio(target, codec)
        target = self.root / "high quality.mp3"
        self.cli(self.video, "--bitrate", "320", "-o", target)
        self.check_audio(target, "mp3", 320)

    def test_public_page_with_one_media_element(self):
        requests = []

        @contextmanager
        def fake_request(url, *, filter_ads):
            self.assertTrue(filter_ads)
            requests.append(url)
            page = url.endswith("/watch")
            body = (
                b"<video src='/my-video.mkv'></video>"
                if page
                else self.video.read_bytes()
            )
            mime = "text/html" if page else "video/x-matroska"
            with io.BytesIO(body) as response:
                response.getheader = {"Content-Type": mime}.get
                yield url, response

        scope = runpy.run_path(str(SCRIPT))
        origin = "https://media.example.org"
        target = self.root / "page.mp3"
        argv = [str(SCRIPT), origin + "/watch", "-o", str(target)]
        with (
            patch.object(sys, "path", sys.path.copy()),
            patch.object(sys, "argv", argv),
            patch("media.open_remote", fake_request),
            patch("sys.stdout", io.StringIO()),
        ):
            scope["main"]()
        self.assertEqual(requests, [origin + "/watch", origin + "/my-video.mkv"])
        self.check_audio(target, "mp3", 192)

    def test_unsupported_links_and_manifest(self):
        target = self.root / "blocked.mp3"
        manifest = self.root / "list.m3u"
        manifest.write_text("#EXTM3U\n" + str(self.video))
        for value in (
            manifest,
            "https://youtu.be/example1234",
            "http://127.0.0.1/clip.mp4",
        ):
            with self.subTest(source=value):
                self.cli(value, "-o", target, success=False)
                self.assertFalse(target.exists())

    def test_invalid_sources_and_tracks_leave_no_output(self):
        silent = self.root / "silent.mkv"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-i", self.video, "-an", "-c:v", "copy", silent],
            check=True,
        )
        bad = self.root / "broken.mkv"
        bad.write_bytes(b"invalid media")
        target = self.root / "unwanted.mp3"
        for args in [
            (silent,),
            (bad,),
            (self.video, "--track", "0"),
            (self.video, "--track", "3"),
        ]:
            with self.subTest(args=args):
                self.cli(*args, "-o", target, success=False)
                self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
