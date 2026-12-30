"""Local, same-origin Cadence server. Run with python3 server.py."""

import argparse
import http.client
import io
import json
import mimetypes
import select
import socket
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import media
import song_search
import popular
import playlist_csv
import music_store
from downloads import Downloads, download_folder
from library_db import Library
from audio_extract import BITRATES, MIME
from remote import LinkError, enable_proxy

ROOT = Path(__file__).resolve().parent
STATIC = {
    "index.html",
    "app.js",
    "library_files.js",
    "converter.js",
    "converter.css",
    "filter.js",
    "adblock/rules.json",
    "links.js",
    "sound.js",
    "youtube.js",
    "spotify.js",
    "panel.js",
    "styles.css",
    "sw.js",
    "vendor/lamejs.js",
    "icons.svg",
    *(f"images/{i}.jpg" for i in range(8)),
}
DOWNLOADS = Downloads(download_folder())
SLOTS = threading.BoundedSemaphore(3)
BITRATE_ERROR = "Choose a bitrate of 128, 192, 256 or 320 kbps."


def blocker_archive():
    """Only package the reviewed extension files, never local Chromium metadata."""
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        for name in ("manifest.json", "rules.json"):
            bundle.writestr(
                zipfile.ZipInfo(name), (ROOT / "adblock" / name).read_bytes()
            )
    return archive.getvalue()


class Cadence(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_request(self, code="-", size="-"):
        # Keep pasted links and any query parameters out of access logs.
        pass

    def _send(self, status, value, mime="application/json", *, song=None):
        if not isinstance(value, bytes):
            value = json.dumps(value).encode()
        self.send_response(status)
        if song:
            self.send_header("X-Cadence-Song", json.dumps(song, ensure_ascii=True))
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(value)))
        self.send_header(
            "Cache-Control", "no-store" if self.path.startswith("/api/") else "no-cache"
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.end_headers()
        try:
            self.wfile.write(value)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _local(self):
        port = self.server.server_port
        host = self.headers.get("Host", "")
        return host in (f"127.0.0.1:{port}", f"localhost:{port}") and (
            self.headers.get("Origin", f"http://{host}") == f"http://{host}"
        )

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "Open Cadence on localhost."})
        route = self.path.partition("?")[0]
        if route.startswith("/api/art/"):
            if self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
                return self._send(403, {"error": "Open artwork through Cadence."})
            library = getattr(self.server, "downloads", DOWNLOADS).library
            try:
                image = library.cover(route.removeprefix("/api/art/"))
            except (LinkError, OSError):
                image = None
            if image:
                return self._send(200, image, "image/jpeg")
            return self._send(404, {"error": "Artwork unavailable."})
        if route == "/api/status":
            return self._send(200, {"cadence": True})
        if route == "/api/cadence-ad-blocker.zip":
            return self._send(200, blocker_archive(), "application/zip")
        name = route[1:] if route != "/" else "index.html"
        if name not in STATIC:
            return self._send(404, {"error": "Not found."})
        self._send(200, (ROOT / name).read_bytes(), mimetypes.guess_type(name)[0])

    def _cancelled(self):
        try:
            readable = select.select([self.connection], [], [], 0)[0]
            return bool(readable) and not self.connection.recv(1, socket.MSG_PEEK)
        except OSError:
            return True

    def do_POST(self):
        if (
            not self._local()
            or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
        ):
            return self._send(403, {"error": "Use the Cadence app on this server."})
        if self.path not in (
            "/api/downloads",
            "/api/library",
            "/api/song",
            "/api/recordings",
            "/api/popular",
            "/api/store-search",
            "/api/direct-matches",
            "/api/playlist-csv",
            "/api/resolve",
            "/api/audio",
            "/api/convert",
            "/api/extract",
        ):
            return self._send(404, {"error": "Not found."})
        lengths = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers or len(lengths) != 1:
            return self._send(400, {"error": "A single content length is required."})
        size = lengths[0]
        if not size.isdecimal() or len(size) > 12:
            return self._send(400, {"error": "Invalid content length."})
        size = int(size)
        if self.path == "/api/playlist-csv":
            if self.headers.get_content_type() != "text/csv":
                return self._send(415, {"error": "Expected playlist CSV."})
            if not 0 < size <= 8 * 1024 * 1024:
                return self._send(413, {"error": "Choose a CSV up to 8 MiB."})
            return self._process(playlist_csv.parse, self.rfile.read(size))
        if self.path in ("/api/downloads", "/api/library"):
            downloads = getattr(self.server, "downloads", DOWNLOADS)
            if self.headers.get("X-Cadence-Library") != "1":
                return self._send(403, {"error": "Use the local Cadence library."})
            if self.path == "/api/downloads" and self.headers.get_content_type() == "audio/mpeg":
                return self._process(
                    downloads.write, self.headers.get("X-Cadence-Id"),
                    self.headers.get("X-Cadence-Title", ""), self.rfile, size,
                )
        if self.path in ("/api/convert", "/api/extract"):
            rates = self.headers.get_all("X-Cadence-Bitrate", ["192"])
            if len(rates) != 1 or rates[0] not in {str(b) for b in BITRATES}:
                return self._send(400, {"error": BITRATE_ERROR})
            options = {"bitrate": int(rates[0])}
            if self.path == "/api/extract":
                formats = self.headers.get_all("X-Cadence-Format", ["mp3"])
                tracks = self.headers.get_all("X-Cadence-Track", ["1"])
                if len(formats) != 1 or formats[0] not in (*MIME, "tracks"):
                    return self._send(
                        400, {"error": "Choose a supported audio format."}
                    )
                if (
                    len(tracks) != 1
                    or not tracks[0].isascii()
                    or not tracks[0].isdecimal()
                    or len(tracks[0]) > 4
                    or tracks[0].startswith("0")
                ):
                    return self._send(400, {"error": "Choose a valid audio track."})
                options.update(fmt=formats[0], track=int(tracks[0]))
            if (
                self.path == "/api/convert"
                or self.headers.get_content_type() == "application/octet-stream"
            ):
                return self._convert(size, **options)
        if self.headers.get_content_type() != "application/json":
            return self._send(415, {"error": "Expected a JSON request."})
        if not 0 < size <= (8 * 1024 * 1024 if self.path in ("/api/library", "/api/direct-matches") else 16384):
            return self._send(413, {"error": "Check the link length."})
        try:
            payload = json.loads(self.rfile.read(size))
        except (ValueError, RecursionError):
            return self._send(400, {"error": "Invalid JSON request."})
        if not isinstance(payload, dict):
            return self._send(400, {"error": "Expected a JSON object."})
        if self.path == "/api/library":
            return self._process(downloads.library.manage, payload)
        if self.path == "/api/downloads":
            return self._process(downloads.manage, payload)
        if self.path == "/api/direct-matches":
            return self._process(song_search.direct_matches, payload.get("entries"))
        if self.path == "/api/store-search":
            return self._process(music_store.search, payload.get("term"), payload.get("country"))
        if self.path == "/api/popular":
            return self._process(popular.search, payload.get("title"))
        if self.path == "/api/recordings":
            return self._process(song_search.search_recordings, payload.get("title"),
                                 catalog=payload.get("catalog"))
        if self.path == "/api/song":
            return self._process(
                song_search.prepare_song, payload.get("title"),
                selection=payload.get("selection"),
            )
        if not isinstance(payload.get("url"), str):
            return self._send(400, {"error": "A link is required."})
        filter_ads = payload.get("filterAds", True)
        if not isinstance(filter_ads, bool):
            return self._send(400, {"error": "filterAds must be a boolean."})
        if self.path == "/api/resolve":
            return self._process(media.resolve, payload["url"], filter_ads=filter_ads)
        if self.path == "/api/extract":
            discover = payload.get("discover", False)
            if not isinstance(discover, bool):
                return self._send(400, {"error": "discover must be a boolean."})
            return self._process(
                media.extract_link, payload["url"], filter_ads=filter_ads,
                discover=discover, **options
            )
        bitrate = payload.get("bitrate")
        if "bitrate" in payload and (
            type(bitrate) is not int or bitrate not in BITRATES
        ):
            return self._send(400, {"error": BITRATE_ERROR})
        return self._process(
            media.prepare_audio, payload["url"], filter_ads=filter_ads, bitrate=bitrate
        )

    def _convert(self, size, **options):
        if self.headers.get_content_type() != "application/octet-stream":
            return self._send(415, {"error": "Upload a raw audio or video file."})
        if not size:
            return self._send(400, {"error": "Select a non-empty audio or video file."})
        if size > media.SOURCE_LIMIT:
            return self._send(413, {"error": "The file exceeds the 128 MiB limit."})
        if self.path == "/api/convert" and self.headers.get("X-Cadence-Import") == "1":
            options["include_tags"] = True
        return self._process(media.convert_file, self.rfile, size, **options)

    def _process(self, action, *args, **kwargs):
        if not SLOTS.acquire(blocking=False):
            return self._send(429, {"error": "Cadence is busy. Try again shortly."})
        try:
            try:
                result = action(*args, cancelled=self._cancelled, **kwargs)
            except LinkError as exc:
                return self._send(422, {"error": str(exc)})
            except (OSError, http.client.HTTPException):
                if self._cancelled():
                    return
                if self.path in ("/api/downloads", "/api/library"):
                    return self._send(500, {"error": "Check Cadence folder permissions and disk space."})
                if action is media.convert_file:
                    return self._send(
                        422, {"error": "Could not read the file. Try again."}
                    )
                return self._send(
                    502,
                    {
                        "error": "Could not load the source. Check your connection or try again."
                    },
                )
            if isinstance(result, tuple):
                item, audio = result
                return self._send(200, audio, MIME[kwargs.get("fmt", "mp3")], song=item)
            mime = (
                "application/json"
                if isinstance(result, dict)
                else MIME[kwargs.get("fmt", "mp3")]
            )
            self._send(200, result, mime)
        finally:
            SLOTS.release()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--music-folder", type=Path, help="Read-only folder to scan for local music")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--desktop",
        action="store_true",
        help="Open a dedicated Cadence window with filtering inside embedded players",
    )
    parser.add_argument(
        "--proxy-host",
        action="append",
        metavar="HOST",
        help="Trust HTTPS_PROXY to resolve this public media hostname (repeatable)",
    )
    args = parser.parse_args()
    if args.proxy_host:
        try:
            enable_proxy(args.proxy_host)
        except ValueError as exc:
            parser.error(str(exc))
    with ThreadingHTTPServer(("127.0.0.1", args.port), Cadence) as server:
        if args.music_folder:
            server.downloads = Downloads(download_folder(), library=Library(
                download_folder().parent, args.music_folder.expanduser()))
        origin = f"http://127.0.0.1:{server.server_port}"
        print(f"Cadence running at {origin}", flush=True)
        try:
            if args.desktop:
                from desktop import run_desktop

                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    run_desktop(origin)
                finally:
                    server.shutdown()
                    thread.join()
            else:
                server.serve_forever()
        except KeyboardInterrupt:
            pass
