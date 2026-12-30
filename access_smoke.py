"""Regression check for imported links, automatic matching, and local-only play."""
import shutil
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from library_smoke import serve


def tone(path, title, hz):
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    f"sine=frequency={hz}:duration=4", "-metadata", f"title={title}",
                    "-metadata", "artist=Demo Artist", str(path)], check=True)


def run():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw, serve(Path(tmp)) as url:
        root = Path(tmp)
        music = root / "Music"
        music.mkdir(exist_ok=True)
        tone(music / "01.flac", "Valley", 220)
        tone(root / "original.mp3", "Different credit", 260)
        tone(root / "last.m4a", "Sky", 360)
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(service_workers="block")
        errors, external = [], []
        page.on("pageerror", lambda err: errors.append(str(err)))

        def intercept(route):
            if route.request.url.startswith(url):
                route.continue_()
            else:
                external.append(route.request.url)
                route.abort()

        page.route("**/*", intercept)
        page.add_init_script("""
          window.ends = [];
          window.Audio = class extends window.Audio {
            constructor(...args) {
              super(...args);
              this.addEventListener('playing', () => this.playbackRate=4);
              this.addEventListener('ended', () => ends.push(document.querySelector('#current b').innerText));
            }
          };
        """)
        page.goto(url)
        page.click("#add")
        page.get_by_text("Import playlist CSV", exact=True).click()
        csv = """Playlist Title,Video ID,Video Title,Recording Title,Recording Artist,Duration
Demo,aaaaaaaaaaa,01. Valley,Valley,Demo Artist,00:04
Demo,bbbbbbbbbbb,Movie excerpt,Crossing,,00:04
Demo,ccccccccccc,03. Sky,Sky,Demo Artist,00:04
Demo,ddddddddddd,04. Longer song,Sky,Demo Artist,00:55
"""
        page.get_by_label("Playlist CSV", exact=True).set_input_files(
            dict(name="example.csv", mimeType="text/csv", buffer=csv.encode()))
        page.get_by_text("Add playlist", exact=True).click()
        local = page.locator('[data-source="local"]')
        expect(local).to_have_text("Local 1")
        expect(page.locator("#tracks .song").nth(1)).to_contain_text("Crossing")
        page.click("#matchMusic")
        with page.expect_file_chooser() as choose:
            page.get_by_text("Choose music files", exact=True).click()
        choose.value.set_files(root / "last.m4a")
        expect(local).to_have_text("Local 2", timeout=15000)
        expect(page.locator("h1")).to_have_text("Demo")
        page.locator("#tracks .song").first.click()
        page.wait_for_function("ends.length===1")
        # The linked player request is aborted before any external connection.
        expect(page.locator("#videoStatus")).to_contain_text("Could not load YouTube")
        assert external == ["https://www.youtube.com/iframe_api"]
        expect(page.locator("#videoSource")).to_have_attribute("href", "https://www.youtube.com/watch?v=bbbbbbbbbbb")
        page.click("#connectVideo")
        page.get_by_label("Import a recording").set_input_files(root / "original.mp3")
        expect(local).to_have_text("Local 3")
        expect(page.locator("#current")).to_contain_text("Different credit")
        page.click("#toggle")
        page.reload()
        page.locator("#lists").get_by_text("Demo", exact=True).click()
        expect(local).to_have_text("Local 3")
        local.click()
        expect(page.locator("#tracks .song")).to_have_count(3)
        page.click("#playAll")
        page.wait_for_function("ends.length===3", timeout=20000)
        assert [item.splitlines()[0] for item in page.evaluate("ends")] == ["Valley", "Different credit", "Sky"]
        page.locator("#tracks .trackSource").nth(1).click()
        page.get_by_text("Disconnect file", exact=True).click()
        expect(local).to_have_text("Local 2")
        page.click('[data-source="youtube"]')
        expect(page.locator("#tracks .song")).to_have_count(2)
        page.fill("#search", "Valley Demo Artist")
        expect(page.locator("#tracks .song")).to_have_count(1)
        page.press("#search", "Enter")
        page.wait_for_function("ends.length===4")
        assert not errors and len(external) == 1, (errors, external)
        assert (music / "01.flac").is_file()
        assert len(list((root / "Downloads").glob("*.mp3"))) == 2
        browser.close()
        print("Passed scan, local-first playback, error recovery, persistent file connection, filters and search.")


if __name__ == "__main__":
    run()
