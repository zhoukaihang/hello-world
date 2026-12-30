"""Exercise the real local server and Chromium. No external media is requested."""
import argparse
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from library_smoke import serve
from smoke_test import MOCK_API


def test_playback(link, recording):
    playlist_id = parse_qs(urlsplit(link).query)["list"][0]
    assert re.fullmatch(r"[\w-]{2,128}", playlist_id)
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as api:
        root = Path(directory)
        if not recording:
            recording = root / "Local test.mp3"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "sine=frequency=440:duration=6", str(recording)], check=True)
        duration = float(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "csv=p=0", str(recording)]))
        browser = api.chromium.launch(executable_path=os.getenv("CHROMIUM") or shutil.which("chromium"))
        page = browser.new_page(service_workers="block")
        page.set_default_timeout(10000)
        errors, external, transfers = [], [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda r: transfers.append(r.url)
                if r.url.endswith(("/api/song", "/api/audio", "/api/extract")) else None)
        page.add_init_script("""
          window.Audio = class extends window.Audio {
            constructor(...args) {
              super(...args);
              window.audioTest = this;
              this.addEventListener('ended', () => window.finished = this.currentTime);
            }
          };
        """)

        def intercept(route):
            external.append(route.request.url)
            if route.request.url == "https://www.youtube.com/iframe_api":
                route.fulfill(content_type="text/javascript", body=MOCK_API.replace(
                    "this.config=config;", "this.config=config;window.embed=config;"))
            else:
                route.abort()

        page.route(re.compile(r"^https?://(?!127\.0\.0\.1:)"), intercept)
        with serve(root) as url:
            shortcut = url + "#playlist=" + playlist_id
            page.goto(shortcut)
            expect(page.locator("h1")).to_have_text("My YouTube playlist")
            assert not external and page.url == url
            page.click("#playAll")
            expect(page.locator("#videoTitle")).to_have_text("Clip 0")
            assert page.evaluate("embed.playerVars.list") == playlist_id
            assert page.evaluate("embed.playerVars.listType") == "playlist"
            expect(page.locator("#tracks .song")).to_have_count(2)
            page.click("#next")
            expect(page.locator("#current")).to_contain_text("Clip 1")
            page.click("#toggle")
            expect(page.locator("#toggle .play")).to_be_visible()
            page.click("#closeVideo")
            page.fill("#search", link)
            page.press("#search", "Enter")
            expect(page.locator("#videoTitle")).to_have_text("Clip 0")
            assert page.evaluate("embed.videoId") == "abcdefghijk"
            expect(page.locator("#lists")).to_contain_text("My YouTube playlist")
            assert page.evaluate("JSON.parse(localStorage.cadence).lists.filter(l=>l.playlistId).length") == 1
            page.click("#closeVideo")
            print("Playlist shortcut, paste, order, next, pause and reuse passed (simulated YouTube).", flush=True)

            page.click('[title="Options for Clip 0"]')
            page.get_by_text("Use a local recording", exact=True).click()
            page.get_by_label("Import a recording").set_input_files(recording)
            expect(page.locator("dialog")).not_to_be_visible()
            file, = (root / "Downloads").glob("*.mp3")
            assert file.read_bytes() == recording.read_bytes()
            page.click("#playAll")
            page.wait_for_function("audioTest.currentTime > 0")
            page.evaluate("audioTest.playbackRate = 8")
            page.wait_for_function("duration => window.finished > duration - 0.15",
                                   arg=duration, timeout=int(15000 + duration * 200))
            expect(page.locator("#videoTitle")).to_have_text("Clip 0")
            assert page.evaluate("embed.videoId") == "lmnopqrstuv"
            page.click("#closeVideo")
            print(f"Played {recording.name} to the end ({duration:.2f}s), advanced to second ID.", flush=True)

            def chart():
                page.fill("#search", "Blinding Lights")
                page.click("#browsePopular")
                return page.locator("#recordings li").filter(has_text="The Weeknd").first

            chart().get_by_text("Choose source").click()
            page.fill('dialog input[type=url]', link)
            page.get_by_text("Play YouTube video", exact=True).click()
            expect(page.locator("dialog [role=status]")).to_contain_text("one YouTube video")
            page.fill('dialog input[type=url]', "https://youtu.be/test1234567")
            page.get_by_text("Play YouTube video", exact=True).click()
            expect(page.locator("#videoTitle")).to_have_text("Blinding Lights")
            page.click("#closeVideo")
            page.goto(shortcut)
            expect(page.locator("h1")).to_have_text("My YouTube playlist")
            page.reload()
            page.locator("#lists").get_by_text("My YouTube playlist").click()
            expect(page.locator("#tracks .song")).to_have_count(2)
            state = page.evaluate("JSON.parse(localStorage.cadence)")
            playlist, = [item for item in state["lists"] if item.get("playlistId")]
            first, second = playlist["ids"]
            by_id = {track["id"]: track for track in state["tracks"]}
            assert by_id[first]["local"] and by_id[second]["videoId"] == "lmnopqrstuv"
            chart().get_by_text("Play via YouTube").click()
            expect(page.locator("#videoTitle")).to_have_text("Blinding Lights")
            assert page.evaluate("embed.videoId") == "test1234567"
            assert page.url == url and len(page.context.pages) == 1
            assert not errors and not transfers, (errors, transfers)
            assert set(external) == {"https://www.youtube.com/iframe_api"}, external
            print("Chart source, saved video replay and no redirects passed (simulated YouTube).")
            page.click("#closeVideo")
            page.fill("#search", "https://youtube.com/playlist?list=PL_other")
            page.press("#search", "Enter")
            expect(page.locator("#videoTitle")).to_have_text("Clip 0")
            page.evaluate("embed.events.onError({data:150})")
            expect(page.locator("#videoStatus")).to_contain_text("Press Next")
            page.click("#next")
            expect(page.locator("#videoTitle")).to_have_text("Clip 0")
            assert page.evaluate("embed.videoId") == "lmnopqrstuv"
            assert not errors, errors
            print("Manual skip after an embedding refusal passed.")
            # Simulate metadata learned from a saved video, without a chart association.
            page.evaluate("""() => {
                const player = window.YT.Player.prototype;
                player.getVideoData = () => ({
                    video_id: "lmnopqrstuv", author: "Sabrina Carpenter - Topic",
                    title: "Sabrina Carpenter - Espresso (Official Video)"
                });
                embed.events.onStateChange({data: 1});
            }""")
            page.click("#closeVideo")
            page.fill("#search", "Espresso")
            page.press("#search", "Enter")
            expect(page.locator("#videoTitle")).to_contain_text("Espresso")
            page.click("#closeVideo")
            page.fill("#search", "Espresso Sabrina")
            page.click("#browsePopular")
            row = page.locator("#recordings li").filter(has_text="Sabrina Carpenter").first
            row.get_by_text("Play via YouTube").click()
            expect(page.locator("#videoTitle")).to_contain_text("Espresso")
            assert page.evaluate("embed.videoId") == "lmnopqrstuv"
            assert not errors and not transfers, (errors, transfers)
            assert page.url == url and len(page.context.pages) == 1
            assert set(external) == {"https://www.youtube.com/iframe_api"}
            print("Saved video title search and chart matching passed (simulated metadata).")
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--playlist", default="https://youtube.com/playlist?list=PL_testing&si=example")
    parser.add_argument("--recording", type=Path, help="Local MP3 to play through in place of the test tone")
    args = parser.parse_args()
    test_playback(args.playlist, args.recording)
