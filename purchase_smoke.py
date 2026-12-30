"""Exercise local album import and direct playback without external requests."""
import io
import json
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from library_smoke import serve


@contextmanager
def listing(url, allow_redirects):
    assert not allow_redirects and url.startswith("https://itunes.apple.com/search?")
    assert "country=SG" in url and "term=River+Walk" in url
    item = {"kind": "song", "trackName": "River Walk", "artistName": "Test Artist",
            "collectionName": "Test Game", "trackViewUrl": "https://music.apple.com/sg/album/test",
            "previewUrl": "https://example.org/preview"}
    response = io.BytesIO(json.dumps({"results": [item, {**item, "trackViewUrl": "https://example.org/"}]}).encode())
    response.getheader = lambda name: None
    yield url, response


def run():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw, serve(Path(tmp)) as url:
        files = []
        for i, (ext, title) in enumerate([("m4a", "River Walk"), ("flac", "Sunset"), ("ogg", "月光")]):
            path = Path(tmp) / f"{i}.{ext}"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                            f"sine=frequency={300+i*100}:duration=5", "-metadata", "title="+title,
                            "-metadata", "artist=Test Artist", "-metadata", "album=Test Game", str(path)], check=True)
            files.append(path)
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(service_workers="block")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def block(route):
            if route.request.url.startswith(url):
                route.continue_()
            else:
                errors.append(route.request.url)
                route.abort()

        page.route("**/*", block)
        page.add_init_script("""
          window.played=[];
          window.Audio=class extends window.Audio {
            constructor(...args) {
              super(...args);
              this.addEventListener("playing",()=>this.playbackRate=4);
              this.addEventListener("ended",()=>played.push([document.querySelector("#current").textContent,this.currentTime]));
            }
          };
        """)
        page.goto(url)
        page.click("#add")
        page.get_by_text("Find a release", exact=True).click()
        page.locator("dialog input").fill("River Walk")
        expect(page.locator(".serviceSearches a")).to_have_count(4)
        expect(page.get_by_role("link", name="Deezer ↗")).to_have_attribute(
            "href", "https://www.deezer.com/search/River%20Walk")
        expect(page.get_by_role("link", name="SoundCloud ↗")).to_have_attribute(
            "href", "https://soundcloud.com/search/sounds?q=River%20Walk")
        expect(page.locator("dialog a")).to_have_count(6)
        with patch("music_store.open_remote", listing):
            with page.expect_response("**/api/store-search") as response:
                page.get_by_text("Search iTunes Store", exact=True).click()
            assert response.value.ok and "preview" not in response.value.text()
            expect(page.locator("dialog a")).to_have_count(7)
            expect(page.locator("dialog a").last).to_have_attribute("href", "https://music.apple.com/sg/album/test")
        page.get_by_text("Import purchased music", exact=True).click()
        with page.expect_file_chooser() as picker:
            page.get_by_text("Choose music files", exact=True).click()
        picker.value.set_files(files)
        expect(page.locator("output")).to_contain_text("3 imported", timeout=30000)
        assert len(list((Path(tmp) / "Downloads").glob("*.mp3"))) == 3
        page.reload()
        page.click("#add")
        page.get_by_text("Import playlist CSV", exact=True).click()
        content = """Playlist Title,Video ID,Video Title,Recording Title,Recording Artist,Soundtrack,Duration
Test,aaaaaaaaaaa,001. River Walk,River Walk,Test Artist,Test Game,00:05
Test,bbbbbbbbbbb,002. Sunset,Sunset,Test Artist,Test Game,00:05
Test,ccccccccccc,Wrong credit,Sunset,Another Artist,Test Game,00:05
Test,ddddddddddd,003. Moonlight,月光,Test Artist,Test Game,00:05
Test,eeeeeeeeeee,Long version,River Walk,Test Artist,Test Game,04:00
Test,fffffffffff,Piano version,River Walk,Test Artist,Test Game Piano Collections,00:05
"""
        page.get_by_label("Playlist CSV", exact=True).set_input_files(
            dict(name="demo.csv", mimeType="text/csv", buffer=content.encode()))
        page.get_by_text("Add playlist", exact=True).click()
        page.click("#options")
        page.get_by_text("Check direct audio", exact=True).click()
        expect(page.locator("dialog")).to_contain_text("3 of 6 matched · 3 local")
        page.get_by_text("Play matches", exact=True).click()
        page.wait_for_function("played.length===3", timeout=25000)
        played = page.evaluate("played")
        assert all(title in name and abs(seconds - 5) < .2 for (name, seconds), title in
                   zip(played, ["River Walk", "Sunset", "月光"], strict=True)), played
        assert not errors, errors
        browser.close()
        print("Passed simulated store lookup, M4A, FLAC and Ogg import, direct matching and full local playback.")


if __name__ == "__main__":
    run()
