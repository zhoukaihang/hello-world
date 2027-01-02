"""Exercise first launch, demo cleanup and inline search. Only --live fetches CC0 audio."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from playwright.sync_api import expect, sync_playwright

from library_db import Library
from library_smoke import serve
from remote import enable_proxy
from test_server import tone_mp3


def migration(browser, root):
    state = {
        "tracks": [
            {"id": str(i), "title": "Starter", "seed": i+1, "artist": "Cadence Studio"}
            for i in range(7)
        ] + [{"id": "mine", "title": "Night Drive", "artist": "Me", "liked": True}],
        "lists": [
            {"name": "Afterglow", "art": 0, "ids": list("0123456")},
            {"name": "Slow Mornings", "art": 4, "ids": list("035")},
            {"name": "Late Nights", "art": 2, "ids": ["1", "mine"]},
            {"name": "My mix", "art": 4, "ids": ["2"]},
        ],
    }
    db = Library(root)
    db.manage({"action": "save", "library": state, "revision": 0}, cancelled=lambda: False)
    folder = root / "Downloads"
    folder.mkdir()
    old_export = folder / "Starter [0].mp3"
    sample = tone_mp3()
    old_export.write_bytes(sample)
    with serve(root) as url:
        page = browser.new_page(service_workers="block")
        page.goto(url)
        expect(page.locator("#tracks .song")).to_have_count(1)
        expect(page.locator("#tracks")).to_contain_text("Night Drive")
        expect(page.locator("#lists button")).to_have_count(2)
        page.wait_for_function("JSON.parse(localStorage.cadence).tracks.length === 1")
        page.reload()
        expect(page.locator("#tracks .song")).to_have_count(1)
        page.close()
    saved = db.manage({"action": "load"}, cancelled=lambda: False)["library"]
    assert [(t["id"], t["liked"]) for t in saved["tracks"]] == [("mine", True)]
    assert [(p["name"], p["ids"]) for p in saved["lists"]] == [
        ("Late Nights", ["mine"]), ("My mix", [])]
    assert old_export.read_bytes() == sample
    print("Removed seven starters, preserved custom tracks, playlists and exported audio.", flush=True)


def live_recording(page, root, title, artist):
    page.fill("#search", title)
    row = page.locator("#discovery li").filter(has_text=artist)
    expect(row).to_contain_text("CC0")
    before = set((root / "Downloads").glob("*.mp3"))
    page.evaluate("window.endTime = 0")
    with page.expect_response("**/api/song", timeout=65000) as response:
        row.get_by_role("button", name="Play " + title, exact=True).click()
    assert response.value.ok, response.value.status
    expect(page.locator("#toggle .pause")).to_be_visible(timeout=10000)
    expect(page.locator("#current")).to_contain_text(artist)
    assert set((root / "Downloads").glob("*.mp3")) == before
    row.get_by_role("button", name="Download " + title, exact=True).click()
    expect(row).to_contain_text("Downloaded")
    path, = set((root / "Downloads").glob("*.mp3")) - before
    info = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "stream=codec_name,bit_rate:format=duration",
        "-of", "json", str(path)]))
    stream, = info["streams"]
    assert stream["codec_name"] == "mp3" and int(stream["bit_rate"]) == 192000
    seconds = float(info["format"]["duration"])
    assert seconds > 60
    page.evaluate("window.testAudio.playbackRate = 12")
    page.wait_for_function("min => window.endTime > min", arg=seconds - 0.2, timeout=45000)
    print(f"{title} by {artist} played to the end, {seconds:.2f}s, saved at 192 kbps.", flush=True)


def run(live):
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as api:
        browser = api.chromium.launch(executable_path=os.getenv("CHROMIUM") or shutil.which("chromium"))
        root = Path(tmp)
        migration(browser, root / "upgrade")
        errors, transfers = [], []
        with serve(root) as url:
            page = browser.new_page(service_workers="block")
            page.set_default_timeout(10000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda req: transfers.append(req.url)
                    if req.url.endswith(("/api/song", "/api/audio")) or not req.url.startswith((url, "blob:" + url)) else None)
            page.add_init_script("""
                window.Audio = class extends window.Audio {
                  constructor(...args) {
                    super(...args);
                    window.testAudio = this;
                    this.addEventListener("ended", () => window.endTime = this.currentTime);
                  }
                };
            """)
            page.goto(url)
            expect(page.locator("#welcome")).to_be_visible()
            expect(page.locator("#lists button, #tracks .song")).to_have_count(0)
            expect(page.locator("#toggle")).to_be_disabled()
            page.keyboard.press("Control+f")
            expect(page.locator("#search")).to_be_focused()
            page.fill("#search", "Sparks")
            page.press("#search", "Enter")
            results = page.locator("#discovery")
            expect(results).to_contain_text("Coldplay")
            expect(results).to_contain_text("Zane Little")
            expect(results).to_contain_text("megupets")
            coldplay = results.locator("li").filter(has_text="Coldplay")
            expect(coldplay).to_contain_text("No MP3")
            expect(coldplay.get_by_role("button", name="Download")).to_have_count(0)
            expect(results.get_by_role("button", name="Download Sparks", exact=True)).to_be_visible()
            expect(page.locator("dialog")).to_be_hidden()
            page.fill("#search", "omori")
            page.press("#search", "Enter")
            expect(results.get_by_role("link", name="View release")).to_have_attribute(
                "href", "https://omori.bandcamp.com/album/omori-ost")
            expect(results).to_contain_text("Import album")
            expect(results).not_to_contain_text("Coldplay")
            page.fill("#search", "Sparks Coldplay")
            page.press("#search", "Enter")
            expect(results.locator("li")).to_have_count(1)
            expect(coldplay).to_be_visible()
            expect(page.locator("#toggle")).to_be_disabled()
            assert not transfers, transfers
            with page.expect_file_chooser() as chooser:
                coldplay.get_by_text("Add file").click()
            chooser.value.set_files({"name": "test-tone.mp3", "mimeType": "audio/mpeg", "buffer": tone_mp3()})
            expect(page.locator("#current")).to_contain_text("Coldplay")
            expect(page.locator("#tracks")).to_contain_text("Sparks")
            expect(page.locator("#toggle .pause")).to_be_visible()
            assert not transfers, transfers
            print("Empty library, title disambiguation, OMORI release and direct file import passed.", flush=True)
            if live:
                for title, artist in [("Fantasy classical themes", "theojt"), ("Sparks", "Zane Little")]:
                    live_recording(page, root, title, artist)
                assert len(transfers) == 2 and all(t.endswith("/api/song") for t in transfers), transfers
                page.reload()
                page.locator("#library").get_by_text("Downloads", exact=True).click()
                expect(page.locator("#tracks .song")).to_have_count(3)
                page.fill("#search", "Sparks")
                page.press("#search", "Enter")
                expect(page.locator("#songNotice")).to_contain_text("Choose a saved version")
                page.fill("#search", "Sparks Zane Little")
                page.press("#search", "Enter")
                expect(page.locator("#current")).to_contain_text("Zane Little")
                expect(page.locator("#toggle .pause")).to_be_visible()
                assert len(transfers) == 2
                print("Replayed from disk after reload without another audio request.", flush=True)
            assert not errors, errors
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--proxy-host", action="append")
    args = parser.parse_args()
    if args.proxy_host:
        enable_proxy(args.proxy_host)
    run(args.live)
