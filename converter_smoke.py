"""Exercise the Converter with generated media and in-memory link fixtures."""

import argparse
import json
import os
import re
import shutil
import subprocess
import threading
import time
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from test_server import HOST, fixtures, tone_video


def check_download(page, codec, bitrate=None):
    with page.expect_download() as download:
        page.click("#convertDownload")
    assert download.value.suggested_filename.endswith("." + codec)
    probe = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_name,bit_rate:format=duration",
            "-of",
            "json",
            str(download.value.path()),
        ]
    )
    info = json.loads(probe)
    (stream,) = info["streams"]
    assert stream["codec_name"] == codec, info
    if bitrate:
        assert int(stream["bit_rate"]) == bitrate * 1000, info
    assert 1.9 < float(info["format"]["duration"]) < 2.2, info


def offline_count(page, mac_storage):
    if mac_storage:
        return page.evaluate("""() => new Promise((resolve, reject) => {
            const open = indexedDB.open("cadence-offline");
            open.onerror = () => reject(open.error);
            open.onsuccess = () => {
                const count = open.result.transaction("songs").objectStore("songs").count();
                count.onsuccess = () => resolve(count.result);
                count.onerror = () => reject(count.error);
                open.result.close();
            };
        })""")
    return page.evaluate(
        "caches.open('cadence-offline').then(c => c.keys()).then(k => k.length)"
    )


def run(*, mac_storage=False):
    with fixtures() as (port, requests), sync_playwright() as api:
        browser = api.chromium.launch(
            executable_path=os.getenv("CHROMIUM") or shutil.which("chromium")
        )
        page = browser.new_page(service_workers="block")
        if mac_storage:
            page.add_init_script("""
                window.webkit = {messageHandlers: {cadenceFilter: {postMessage() {}}}};
            """)
        page.set_default_timeout(10000)
        errors, downloads, audio = [], [], []

        def record_audio(request):
            if request.url.endswith(("/api/audio", "/api/extract")):
                audio.append(request.url)

        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("download", lambda item: downloads.append(item))
        page.on("request", record_audio)
        page.route(
            re.compile(rf"^https?://(?!127\.0\.0\.1:{port}/)"),
            lambda route: route.abort(),
        )
        page.goto(f"http://127.0.0.1:{port}/")
        page.click("#openConverter")
        expect(page.locator("#converter")).to_be_visible()
        result = page.locator("#convertDownload")
        save = page.locator("#convertSave")
        expect(save).to_have_text("Download to Library")
        expect(page.locator("#convertFormat")).to_have_value("mp3")

        def convert(link):
            page.fill("#convertLink", link)
            page.click("#convertStart")

        convert("https://youtu.be/test1234567")
        expect(page.locator("#convertWatch")).to_be_visible()
        expect(result).to_be_hidden()
        assert not audio and not requests

        started = threading.Event()
        stopped = threading.Event()

        def pending(url, *, cancelled, filter_ads, **options):
            started.set()
            for _ in range(250):
                if cancelled():
                    stopped.set()
                    raise ConnectionAbortedError
                time.sleep(0.02)
            raise AssertionError("The cancelled conversion was left running")

        with patch("media.extract_link", pending):
            convert(HOST + "/clip.mp4")
            assert started.wait(timeout=3)
            page.click("#convertCancel")
            expect(page.locator("#convertStatus")).to_contain_text("cancelled")
            assert stopped.wait(timeout=4)
            expect(result).to_be_hidden()
        convert(HOST + "/invalid.mp4")
        expect(page.locator("#convertStatus.error")).to_be_visible()
        expect(page.locator("#convertStatus")).to_contain_text(
            re.compile("audio|format", re.IGNORECASE)
        )
        expect(result).to_be_hidden()
        assert requests == [HOST + "/invalid.mp4"]

        page.select_option("#convertRate", "128")
        convert(HOST + "/clip.mp4")
        expect(result).to_be_visible()
        assert not downloads
        check_download(page, "mp3", 128)
        page.click("#convertLocal")
        expect(result).to_be_hidden()
        page.set_input_files(
            "#convertFile",
            {"name": "tone.mp4", "mimeType": "video/mp4", "buffer": tone_video()},
        )
        page.select_option("#convertRate", "320")
        page.click("#convertStart")
        check_download(page, "mp3", 320)
        page.select_option("#convertFormat", "flac")
        expect(result).to_be_hidden()
        page.click("#convertStart")
        check_download(page, "flac")
        assert requests == [HOST + "/invalid.mp4", HOST + "/clip.mp4"]
        assert not page.evaluate("localStorage.cadence")
        assert offline_count(page, mac_storage) == 0

        # Download directly to the library with no separate extraction or file export.
        page.select_option("#convertFormat", "mp3")
        page.click("#convertRemote")
        requests.clear()
        audio.clear()
        page.fill("#convertLink", HOST + "/clip.mp4")
        save.click()
        expect(save).to_have_text("In Library")
        expect(save).to_be_disabled()
        assert requests == [HOST + "/clip.mp4"]
        assert len(audio) == 1 and audio[0].endswith("/api/extract")
        assert len(downloads) == 3 and offline_count(page, mac_storage) == 1
        (saved,) = page.evaluate(
            "JSON.parse(localStorage.cadence).tracks.filter(t => t.offline)"
        )
        page.click("#convertPlay")
        page.wait_for_selector("#toggle .pause")
        expect(page.locator("#current")).to_contain_text(saved["title"])
        assert len(audio) == 1 and requests == [HOST + "/clip.mp4"]

        # Saving an already extracted playlist entry should reuse its bytes.
        page.reload()
        page.click("#openConverter")
        requests.clear()
        convert(HOST + "/set.m3u")
        expect(page.locator("#convertTrack")).to_be_visible()
        assert requests == [HOST + "/set.m3u"]
        page.select_option("#convertTrack", "1")
        page.click("#convertStart")
        expect(result).to_be_visible()
        assert HOST + "/watch" in requests
        assert requests.count(HOST + "/clip.mp4") == 1
        assert offline_count(page, mac_storage) == 1
        requests.clear()
        audio.clear()
        save.click()
        expect(save).to_have_text("In Library")
        expect(save).to_be_disabled()
        assert not requests and not audio
        assert len(downloads) == 3 and offline_count(page, mac_storage) == 2

        page.reload()
        page.locator("#library").get_by_text("Downloads", exact=True).click()
        expect(page.locator("#converter")).to_be_hidden()
        songs = page.locator("#tracks .song")
        expect(songs).to_have_count(2)
        for song in songs.all():
            song.click()
            page.wait_for_selector("#toggle .pause")
            page.click("#toggle")
        assert not requests and not audio and not errors, (requests, audio, errors)
        # Original audio is exported as MKA and saved as a playable MP3.
        page.click("#openConverter")
        page.click("#convertLocal")
        page.set_input_files(
            "#convertFile",
            {"name": "alternate.mp4", "mimeType": "video/mp4", "buffer": tone_video()},
        )
        page.select_option("#convertStream", "list")
        expect(page.locator("#convertStream")).to_contain_text("aac")
        page.select_option("#convertFormat", "original")
        expect(page.locator("#convertRate")).to_be_hidden()
        save.click()
        expect(save).to_have_text("In Library")
        expect(page.locator("#convertName")).to_have_text("alternate.mka")
        assert offline_count(page, mac_storage) == 3
        page.click("#convertPlay")
        page.wait_for_selector("#toggle .pause")
        expect(page.locator("#current")).to_contain_text("alternate")
        assert not requests and len(downloads) == 3 and not errors, errors
        browser.close()
        print(
            "Converter passed exports, direct library download, playlist and offline replay tests."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mac-storage",
        action="store_true",
        help="Simulate the WebKit bridge to test IndexedDB storage",
    )
    run(mac_storage=parser.parse_args().mac_storage)
