"""Test the local library in a temporary Cadence home. --live uses real public-domain audio."""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from downloads import Downloads
from remote import enable_proxy
from server import Cadence, ThreadingHTTPServer


@contextmanager
def serve(root):
    with ThreadingHTTPServer(("127.0.0.1", 0), Cadence) as server:
        server.downloads = Downloads(root / "Downloads")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/"
        finally:
            server.shutdown()
            thread.join()


def live_test(page, root, title, catalog, artist, license_name, source_duration):
    before = set((root / "Downloads").glob("*.mp3"))
    page.click("#add")
    page.get_by_text("Find free recordings", exact=True).click()
    page.select_option("#catalogSource", label="OpenGameArt")
    page.fill("#catalogSearch input", "peaceful theme")
    expect(page.locator("#recordings li").first).to_contain_text("pebonius")
    page.fill("#catalogSearch input", "")
    page.select_option("#catalogSource", label=catalog)
    with page.expect_response("**/api/recordings", timeout=60000) as search:
        page.fill("#catalogSearch input", title)
    assert search.value.ok, search.value.text()
    result = page.locator("#recordings li").filter(has_text=title)
    expect(result).to_contain_text(artist)
    expect(result).to_contain_text(license_name)
    with page.expect_response("**/api/song", timeout=60000) as response:
        result.get_by_role("button", name="Play", exact=False).click()
    assert response.value.ok, response.value.status
    page.wait_for_selector("#toggle .pause")
    expect(page.locator("#current")).to_contain_text(title)
    expect(page.locator("#current")).to_contain_text(artist)
    page.wait_for_function("document.querySelector('#elapsed').textContent === '0:01'")
    assert set((root / "Downloads").glob("*.mp3")) == before
    page.click(f'button[title="Options for {title}"]')
    page.locator("dialog").get_by_text("Download MP3", exact=True).click()
    expect(page.locator("output")).to_contain_text("Saved for offline")
    path, = set((root / "Downloads").glob("*.mp3")) - before
    info = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "stream=codec_name,bit_rate:format=duration",
        "-of", "json", str(path)]))
    stream, = info["streams"]
    assert stream["codec_name"] == "mp3" and int(stream["bit_rate"]) == 192000
    duration = float(info["format"]["duration"])
    assert abs(duration - source_duration) < 0.15, duration
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-xerror", "-i", str(path),
                                   "-ac", "1", "-ar", "8000", "-f", "s16le", "-"])
    assert abs(len(pcm) / 16000 - duration) < 0.15
    assert any(pcm[:160000]) and any(pcm[-160000:])
    # Exercise Chromium’s decoder all the way through the final frame.
    page.evaluate("window.finishedAt = 0; window.testAudio.playbackRate = 8")
    page.wait_for_function("t => window.finishedAt > t", arg=source_duration - 0.15, timeout=45000)
    page.wait_for_selector("#toggle .play")
    print(f"Live search, playback and download passed. {path.name}, {duration:.2f}s, "
          f"192 kbps, {path.stat().st_size} bytes.", flush=True)


def check_discovery(page):
    transfers = []
    page.on("request", lambda req: transfers.append(req.url) if req.url.endswith("/api/song") else None)
    page.fill("#search", "Blinding Lights")
    page.click("#browsePopular")
    result = page.locator("#recordings li").filter(has_text="The Weeknd").first
    expect(result).to_contain_text("Blinding Lights")
    expect(result.get_by_text("Spotify track", exact=False)).to_have_attribute(
        "href", "https://open.spotify.com/track/0sf12qNH5qcw8qpgymFOqD")
    expect(result.get_by_text("Download")).to_have_count(0)
    page.fill("#catalogSearch input", "Espresso Sabrina")
    expect(page.locator("#recordings")).to_contain_text("Sabrina Carpenter")
    page.fill("#catalogSearch input", "")
    page.select_option("#catalogSource", label="Vocal classics")
    expect(page.locator("#catalogStatus")).to_contain_text("54 recordings")
    page.fill("#catalogSearch input", "O Sole Mio")
    expect(page.locator("#recordings")).to_contain_text("Enrico Caruso")
    expect(page.get_by_role("button", name="Download O Sole Mio")).to_be_visible()
    assert not transfers
    page.keyboard.press("Escape")
    page.fill("#search", "")


def run(live):
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as api:
        root = Path(tmp)
        album = root / "Music" / "Album"
        album.mkdir(parents=True)
        song = album / "01.MP3"
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=12",
            "-i", "images/2.jpg", "-map", "0:a", "-map", "1:v",
            "-metadata", "artist=The ensemble", "-metadata", "title=Tagged piece",
            "-metadata", "album=Test album", "-disposition:v", "attached_pic",
            "-c:v", "copy", str(song)], check=True)
        original = song.read_bytes()
        browser = api.chromium.launch(executable_path=os.getenv("CHROMIUM") or shutil.which("chromium"))
        errors = []

        def open_page(url):
            page = browser.new_page(service_workers="block")
            page.set_default_timeout(10000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            if live:
                page.add_init_script("""
                    const Player = window.Audio;
                    window.Audio = class extends Player {
                      constructor(...args) {
                        super(...args);
                        window.testAudio = this;
                        this.addEventListener("ended", () => window.finishedAt = this.currentTime);
                      }
                    };
                """)
            page.goto(url)
            page.locator("#library").get_by_text("Music folder", exact=True).click()
            expect(page.locator("#tracks .song")).to_have_count(1)
            return page

        with serve(root) as url:
            page = open_page(url)
            expect(page.locator("#tracks")).to_contain_text("The ensemble")
            expect(page.locator("#tracks")).to_contain_text("Test album")
            page.wait_for_function("document.querySelector('#tracks img').naturalWidth === 320")
            page.click('button[title="Play Tagged piece"]')
            page.wait_for_selector("#toggle .pause")
            page.click("#toggle")
            page.click('#tracks [title="Like"]')
            page.click('button[title="Options for Tagged piece"]')
            assert "Delete local song" not in page.inner_text("dialog")
            page.locator("dialog").get_by_text("Add to playlist", exact=True).click()
            page.get_by_text("New playlist", exact=True).click()
            page.fill("dialog input", "Test mix")
            with page.expect_response("**/api/library") as response:
                page.get_by_text("Create playlist", exact=True).click()
            assert response.value.ok
            page.click("#options")
            page.get_by_text("Check direct audio", exact=True).click()
            expect(page.locator("dialog")).to_contain_text("1 of 1 matched · 1 local")
            page.get_by_text("Play matches", exact=True).click()
            page.wait_for_selector("#toggle .pause")
            expect(page.locator("#current")).to_contain_text("Tagged piece")
            page.click("#toggle")
            extra = root / "Pick me"
            extra.mkdir()
            (extra / "sample.mp3").write_bytes(original)
            (extra / "same.mp3").write_bytes(original)
            page.click("#add")
            with page.expect_file_chooser() as chooser:
                page.get_by_text("Import music folder", exact=True).click()
            chooser.value.set_files(str(extra))
            expect(page.locator("output")).to_contain_text("1 imported")
            expect(page.locator("#tracks .song")).to_have_count(1)
            expect(page.locator("#tracks")).to_contain_text("Tagged piece")
            page.wait_for_function("document.querySelector('#tracks img').naturalWidth === 320")
            page.click('button[title="Options for Tagged piece"]')
            page.once("dialog", lambda dlg: dlg.accept())
            page.get_by_text("Delete local song", exact=True).click()
            expect(page.locator("#tracks .song")).to_have_count(0)
            check_discovery(page)
            if live:
                # Independent FFprobe durations from each complete original.
                live_test(page, root, "Roller Fever", "Chosic", "Loyalty Freak Music",
                          "CC0", 145.684898)
                live_test(page, root, "2 Hour Delay", "Free Music Archive", "HoliznaCC0",
                          "CC0", 131.976)
                live_test(page, root, "Over There", "Vocal classics", "Nora Bayes",
                          "Public domain", 171.4235)
                live_test(page, root, "Martini Sunset", "All free recordings", "FreePD",
                          "CC0", 174.054)
            page.close()
        assert (root / "Library.sqlite3").exists() and song.read_bytes() == original
        with serve(root) as url:
            page = open_page(url)
            page.fill("#search", "Test mix")
            page.press("#search", "Enter")
            expect(page.locator("#current")).to_contain_text("Tagged piece")
            page.wait_for_selector("#toggle .pause")
            expect(page.locator('#tracks [title="Unlike"]')).to_have_count(1)
            if live:
                requests = []
                page.on("request", lambda req: requests.append(req.url))
                page.fill("#search", "Over There")
                page.press("#search", "Enter")
                expect(page.locator("#current")).to_contain_text("Nora Bayes")
                page.wait_for_selector("#toggle .pause")
                assert not any(u.endswith(("/song", "/recordings")) for u in requests)
                assert any(u.endswith("/api/downloads") for u in requests)
                print("Downloaded song replayed from disk after restart without a catalog request.")
            assert not errors, errors
        browser.close()
        print("Passed MP3 scanning, artwork, tags, folder import, favorites and playlist recovery.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--proxy-host", action="append")
    args = parser.parse_args()
    if args.proxy_host:
        enable_proxy(args.proxy_host)
    run(args.live)
