"""Exercise the Converter with generated media and in-memory link fixtures."""

import argparse
import json
import os
import re
import shutil
import subprocess
import threading
import tempfile
from pathlib import Path
import time
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from test_server import HOST, fixtures, mp3_bitrate, seed_test_playlist, tone_video
from test_song_search import ALT, catalog_fixture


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
    with (
        tempfile.TemporaryDirectory() as tmp,
        fixtures(tmp) as (port, requests),
        sync_playwright() as api,
    ):
        folder = Path(tmp)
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
        seed_test_playlist(page)
        page.goto(f"http://127.0.0.1:{port}/")
        page.fill("#search", "Late")
        expect(page.locator("#playlistMatches")).to_contain_text("Late Nights")
        expect(page.locator("#meta")).to_contain_text("1 playlist • 3 songs")
        expect(page.locator("#tracks .song")).to_have_count(3)
        page.fill("#search", "late nights")
        page.press("#search", "Enter")
        expect(page.locator("h1")).to_have_text("Late Nights")
        expect(page.locator("#current")).to_contain_text("Night Drive")
        page.wait_for_selector("#toggle .pause")
        page.click("#next")
        expect(page.locator("#current")).to_contain_text("Velvet Sky")
        page.wait_for_selector("#toggle .pause")
        page.click("#toggle")
        assert not list(folder.iterdir()) and not audio and not requests
        page.click("#openConverter")
        expect(page.locator("#converter")).to_be_visible()
        result = page.locator("#convertDownload")
        save = page.locator("#convertSave")
        expect(save).to_have_text("Convert & save")
        expect(page.locator("#convertFormat")).to_have_value("mp3")

        def convert(link):
            page.fill("#convertLink", link)
            page.click("#convertStart")

        convert("https://open.spotify.com/track/0123456789ABCDEFGHIJKL")
        expect(page.locator("#convertStatus")).to_contain_text("Playback only")
        expect(page.locator("#convertWatch")).to_be_visible()
        expect(page.locator("#attachExport")).to_be_hidden()
        assert not audio and not requests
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
        with page.expect_file_chooser() as chooser:
            page.click("#convertLocal")
        chooser.value.set_files(
            {"name": "tone.mp4", "mimeType": "video/mp4", "buffer": tone_video()},
        )
        expect(result).to_be_hidden()
        page.select_option("#convertRate", "320")
        page.click("#convertStart")
        check_download(page, "mp3", 320)
        page.select_option("#convertFormat", "flac")
        expect(result).to_be_hidden()
        page.click("#convertStart")
        check_download(page, "flac")
        assert requests == [HOST + "/invalid.mp4", HOST + "/clip.mp4"]
        assert not page.evaluate("JSON.parse(localStorage.cadence).tracks.some(t => t.offline)")
        assert offline_count(page, mac_storage) == 0

        # Download directly to the library with no separate extraction or file export.
        page.select_option("#convertFormat", "mp3")
        page.click("#convertRemote")
        requests.clear()
        audio.clear()
        page.fill("#convertLink", HOST + "/clip.mp4")
        page.press("#convertLink", "Enter")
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
        # Resolve a YouTube reference locally. Supply a synthetic export and
        # ensure an equivalent URL retrieves the saved MP3 without refetching.
        audio.clear()
        page.click("#convertRemote")
        page.select_option("#convertFormat", "mp3")
        page.select_option("#convertRate", "320")
        convert("https://youtu.be/test1234567")
        expect(page.locator("#attachExport")).to_be_visible()
        assert not audio and not requests
        page.set_input_files(
            "#videoExport",
            {"name": "my-export.mp4", "mimeType": "video/mp4", "buffer": tone_video()},
        )
        expect(page.locator("#convertName")).to_have_text("my-export.mp3")
        check_download(page, "mp3", 320)
        save.click()
        expect(save).to_have_text("In Library")
        assert len(audio) == 1 and not requests
        page.reload()
        page.click("#openConverter")
        convert("https://www.youtube.com/watch?v=test1234567")
        expect(page.locator("#convertStatus")).to_contain_text("saved MP3")
        expect(page.locator("#convertRate")).to_have_value("320")
        check_download(page, "mp3", 320)
        assert len(audio) == 1 and not requests
        page.click("#openVideoPanel")
        page.fill("#videoLink", "https://youtu.be/test1234567")
        page.press("#videoLink", "Enter")
        expect(page.locator("#current")).to_contain_text("my-export")
        page.wait_for_selector("#toggle .pause")
        expect(page.locator("#video")).to_be_empty()
        page.click("#toggle")
        page.click("#closeVideo")
        convert("https://youtu.be/other123456")
        expect(page.locator("#convertStatus")).to_contain_text("Attach your own")
        expect(result).to_be_hidden()
        assert len(audio) == 1 and not requests

        # A publisher download page and an extensionless file each need one GET.
        requests.clear()
        audio.clear()
        page.select_option("#convertRate", "192")
        convert(HOST + "/download")
        expect(page.locator("#convertName")).to_have_text("Field recording.mp3")
        check_download(page, "mp3", 192)
        assert requests == [HOST + "/download", HOST + "/clip.mp4"]
        assert len(audio) == 1
        requests.clear()
        convert(HOST + "/file")
        check_download(page, "mp3", 192)
        assert requests == [HOST + "/file"]
        requests.clear()
        convert(HOST + "/blocked")
        expect(page.locator("#convertStatus.error")).to_contain_text("YouTube")
        expect(result).to_be_hidden()
        assert requests == [HOST + "/blocked"]

        requests.clear()
        page.fill("#convertLink", HOST + "/watch")
        page.select_option("#convertStream", "list")
        expect(page.locator("#convertStream")).to_contain_text("aac")
        assert requests == [HOST + "/watch", HOST + "/clip.mp4"]

        requests.clear()
        convert(HOST + "/js")
        expect(page.locator("#convertName")).to_have_text("Studio take.mp3")
        check_download(page, "mp3", 192)
        assert requests == [HOST + "/js", HOST + "/clip.mp4"]
        requests.clear()
        convert(HOST + "/js-blocked")
        expect(page.locator("#convertStatus.error")).to_contain_text("YouTube")
        expect(result).to_be_hidden()
        assert requests == [HOST + "/js-blocked"]

        # Add music should use the same conversion without importing a track.
        requests.clear()
        count = offline_count(page, mac_storage)
        page.click("#add")
        page.fill("dialog input[type=url]", HOST + "/download")
        with page.expect_download() as direct:
            page.get_by_text("Convert link to MP3", exact=True).click()
        assert direct.value.suggested_filename == "Field recording.mp3"
        assert mp3_bitrate(direct.value.path().read_bytes()) == 192
        assert requests == [HOST + "/download", HOST + "/clip.mp4"]
        assert offline_count(page, mac_storage) == count

        with catalog_fixture(alternatives=True) as (calls, _):
            page.click("#add")
            page.get_by_text("Find free recordings", exact=True).click()
            expect(page.locator("#catalogSearch input")).to_be_focused()
            assert not calls
            page.fill("#catalogSearch input", "Unknown")
            page.press("#catalogSearch input", "Enter")
            expect(page.locator("#catalogStatus")).to_contain_text("No public-domain")
            page.keyboard.press("Escape")
            calls.clear()
            page.fill("#search", "Signal")
            page.click("#browseRecordings")
            rows = page.locator("#recordings li")
            expect(rows).to_have_count(2)
            expect(rows.first).to_contain_text("Public domain")
            expect(rows.last).to_contain_text("CC0")
            assert len(calls) == 1
            assert len(list(folder.glob("*.mp3"))) == count
            rows.last.get_by_role("button", name="Download Signal live concert").click()
            expect(rows.last).to_contain_text("Downloaded")
            assert len(calls) == 3 and calls[-1] == ALT
            assert offline_count(page, mac_storage) == count + 1
            rows.last.get_by_role("button", name="Play Signal live concert").click()
            expect(page.locator("#current")).to_contain_text("Signal live concert")
            page.wait_for_selector("#toggle .pause")
            page.click("#toggle")
            assert len(calls) == 3
            page.fill("#search", "Signal")
            page.click("#browseRecordings")
            expect(rows.last).to_contain_text("Downloaded")
            assert len(calls) == 4 and offline_count(page, mac_storage) == count + 1
            page.keyboard.press("Escape")

        with catalog_fixture() as (calls, _):
            page.fill("#search", "Signal test")
            assert not calls
            with page.expect_response("**/api/song") as response:
                page.press("#search", "Enter")
            assert response.value.ok
            expect(page.locator("#current")).to_contain_text("Signal test")
            page.wait_for_selector("#toggle .pause")
            page.click("#toggle")
            assert offline_count(page, mac_storage) == count + 1
            assert not list(folder.glob("Signal test *.mp3"))
            page.click('button[title="Options for Signal test"]')
            page.locator("dialog").get_by_text("Download MP3", exact=True).click()
            expect(page.locator("output")).to_contain_text("Saved for offline")
            page.click('button[title="Options for Signal test"]')
            with page.expect_download() as export:
                page.get_by_text("Export MP3", exact=True).click()
            assert mp3_bitrate(export.value.path().read_bytes()) == 192
            assert offline_count(page, mac_storage) == count + 2
            (on_disk,) = folder.glob("Signal test *.mp3")
            assert mp3_bitrate(on_disk.read_bytes()) == 192
            assert len(calls) == 2
            page.reload()
            page.wait_for_selector("#tracks .song")
            page.context.set_offline(True)
            page.fill("#search", "SIGNAL TEST")
            page.click("#findSong button")
            expect(page.locator("#current")).to_contain_text("Signal test")
            page.wait_for_selector("#toggle .pause")
            assert len(calls) == 2 and not errors, errors
        # A separate browser has no localStorage, Cache Storage or IndexedDB entries.
        fresh = browser.new_page(service_workers="block")
        fresh.on("pageerror", lambda e: errors.append(str(e)))
        fresh.route(re.compile(rf"^https?://(?!127\.0\.0\.1:{port}/)"), lambda route: route.abort())
        fresh.goto(f"http://127.0.0.1:{port}/")
        fresh.locator("#library").get_by_text("Downloads", exact=True).click()
        expect(fresh.locator("#downloadFolder")).to_contain_text(tmp)
        expect(fresh.locator("#tracks .song")).to_have_count(count + 2)
        fresh.fill("#search", "Signal test")
        fresh.press("#search", "Enter")
        fresh.wait_for_selector("#toggle .pause")
        expect(fresh.locator("#current")).to_contain_text("Signal test")
        fresh.click('button[title="Options for Signal test"]')
        fresh.once("dialog", lambda dlg: dlg.accept())
        fresh.get_by_text("Remove offline copy", exact=True).click()
        expect(fresh.locator("#tracks .song")).to_have_count(1)
        fresh.locator("#library").get_by_text("Downloads", exact=True).click()
        expect(fresh.locator("#tracks .song")).to_have_count(count + 1)
        assert not on_disk.exists() and not errors, errors
        browser.close()
        print(
            "Converter passed exports, direct library download, playlist, title search and offline replay tests."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mac-storage",
        action="store_true",
        help="Simulate the WebKit bridge to test IndexedDB storage",
    )
    run(mac_storage=parser.parse_args().mac_storage)
