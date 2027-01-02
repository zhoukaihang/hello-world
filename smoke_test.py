"""Optional browser smoke test with generated audio and a simulated player API."""

import json
import os
import re
import shutil
import subprocess
import threading
import time
import zipfile
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from test_server import AD_LINK, HOST, fixtures, seed_test_playlist, tone_video

# No YouTube requests leave the browser during this test.
MOCK_API = """
window.YT = {
  PlayerState: { PLAYING:1, ENDED:0, BUFFERING:3 },
  Player: class {
    constructor(mount, config) {
      this.config=config;
      this.index=0;
      this.playing=true;
      this.items=config.videoId ? [config.videoId] : ["abcdefghijk","lmnopqrstuv"];
      mount.textContent="Mock YouTube player";
      setTimeout(()=>config.events.onReady({target:this}),5);
    }
    getVideoData(){
      const video_id=this.items[this.index];
      return {video_id, title:video_id==="test1234567" ? "Test video" : "Clip "+this.index};
    }
    getPlaylist(){return this.items;}
    getPlaylistIndex(){return this.index;}
    getCurrentTime(){return 0;}
    getDuration(){return 20;}
    getPlayerState(){return this.playing ? 1 : 2;}
    setVolume(){} mute(){} unMute(){} destroy(){}
    playVideoAt(i){this.index=i;this.playVideo();}
    playVideo(){this.playing=true;this.config.events.onStateChange({data:1});}
    pauseVideo(){this.playing=false;this.config.events.onStateChange({data:2});}
  }
};
onYouTubeIframeAPIReady();
"""


MOCK_SPOTIFY = """
onSpotifyIframeApiReady({
  createController(mount, options, callback) {
    const listeners = {};
    let paused = true;
    mount.textContent = options.uri;
    function update(position = 0) {
      listeners.playback_update({data:{
        isPaused:paused, isBuffering:false, duration:20000, position
      }});
    }
    window.finishSpotify = () => { paused=true; update(20000); };
    callback({
      addListener(name, fn) { listeners[name] = fn; },
      play() { paused=false; update(); },
      togglePlay() { paused=!paused; update(); },
      seek(seconds) { update(seconds*1000); },
      destroy() { mount.remove(); }
    });
    listeners.ready();
  }
});
"""


def check_mp3_download(page, bitrate=320):
    with page.expect_download() as download:
        page.click("#downloadMP3")
    assert download.value.suggested_filename.lower().endswith(".mp3")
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
    assert info["streams"] == [{"codec_name": "mp3", "bit_rate": str(bitrate * 1000)}], info
    assert 1.9 < float(info["format"]["duration"]) < 2.2, info


def run():
    with fixtures() as (port, requests), sync_playwright() as api:
        browser = api.chromium.launch(
            executable_path=os.getenv("CHROMIUM") or shutil.which("chromium")
        )
        context = browser.new_context()
        page = context.new_page()
        page.set_default_timeout(6000)
        errors, embeds, audio_requests, extractions = [], [], [], []
        page.on("pageerror", lambda e: errors.append(str(e)))

        ad_hits = []
        spotify_scripts = []

        def block_external(route):
            if route.request.url == "https://open.spotify.com/embed/iframe-api/v1":
                spotify_scripts.append(True)
                route.fulfill(content_type="application/javascript", body=MOCK_SPOTIFY)
                return
            if route.request.url == AD_LINK:
                ad_hits.append(AD_LINK)
                route.fulfill(content_type="text/plain", body="mock ad")
                return
            if route.request.url != "https://www.youtube.com/iframe_api":
                errors.append("Unexpected external request: " + route.request.url)
                route.abort()
                return
            embeds.append(True)
            route.fulfill(content_type="application/javascript", body=MOCK_API)

        def record_audio(request):
            if request.url.endswith("/api/extract"):
                if request.headers["content-type"] == "application/json":
                    extractions.append(request.post_data_json["url"])
                else:
                    extractions.append("local")
            if request.url.endswith("/api/audio"):
                audio_requests.append(request.post_data_json["url"])

        page.on("request", record_audio)
        context.route(
            re.compile(rf"^https?://(?!127\.0\.0\.1:{port}/)"), block_external
        )
        page.add_init_script("""
          const urls = new Set();
          window.liveURLs = urls;
          const create = URL.createObjectURL.bind(URL), revoke = URL.revokeObjectURL.bind(URL);
          URL.createObjectURL = blob => {const u=create(blob);urls.add(u);return u;};
          URL.revokeObjectURL = u => {urls.delete(u);revoke(u);};
        """)
        seed_test_playlist(page)
        page.goto(f"http://127.0.0.1:{port}/")
        page.wait_for_selector("#tracks .song")
        page.wait_for_function(
            "navigator.serviceWorker.getRegistration().then(r => !!r?.active)"
        )

        def paste(url):
            page.click("#importBtn")
            page.fill("dialog input[type=url]", url)
            page.click("dialog .primary")

        panel = page.locator("#videoPanel")
        expect(panel).to_be_hidden()
        page.click("#playAll")
        page.wait_for_selector("#toggle .pause")
        page.click("#openVideoPanel")
        expect(panel).to_be_visible()
        expect(page.locator("#videoLink")).to_be_visible()
        expect(page.locator("#downloadMP3")).to_be_disabled()
        page.click("#blockerHelp")
        expect(page.locator("dialog h2")).to_have_text("Cadence Ad Blocker")
        expect(page.locator("#filterToggle")).to_be_checked()
        expect(page.locator("#filterStatus")).to_contain_text("Cadence requests only")
        page.wait_for_function("navigator.serviceWorker.controller !== null")
        ad_probe = """url => fetch(url, {mode:'no-cors', cache:'no-store'})
            .then(() => true, () => false)"""
        resolve_probe = """async url => {
            const {resolveLink} = await import('./links.js');
            return resolveLink(url).then(() => true, () => false);
        }"""
        for enabled in (True, False, True):
            page.locator("#filterToggle").set_checked(enabled)
            status = "Cadence requests only" if enabled else "Filtering is off"
            expect(page.locator("#filterStatus")).to_contain_text(status)
            assert page.evaluate(ad_probe, AD_LINK) is not enabled
            assert page.evaluate(resolve_probe, AD_LINK) is not enabled
        assert ad_hits == [AD_LINK]
        page.click("#browserFilterHelp summary")
        with page.expect_download() as package:
            page.click(".blockerDownload")
        assert package.value.suggested_filename == "cadence-ad-blocker.zip"
        with zipfile.ZipFile(package.value.path()) as archive:
            assert sorted(archive.namelist()) == ["manifest.json", "rules.json"]
            for name in archive.namelist():
                assert (
                    archive.read(name)
                    == (Path(__file__).parent / "adblock" / name).read_bytes()
                )
        page.keyboard.press("Escape")
        expect(panel).to_be_visible()
        page.click("#closeVideo")
        expect(panel).to_be_hidden()
        # Closing the panel must leave a normal audio track playing.
        expect(page.locator("#toggle .pause")).to_be_visible()
        page.click("#toggle")
        assert not embeds and not requests and not audio_requests

        paste(HOST + "/set.m3u")
        expect(page.locator("h1")).to_have_text("Morning")
        expect(page.locator("#tracks .song")).to_have_count(2)
        assert requests == [HOST + "/set.m3u"]
        page.click("#playAll")
        page.wait_for_selector("#toggle .pause")
        assert requests[-1] == HOST + "/clip.mp4"
        assert page.evaluate("liveURLs.size") == 1
        page.click("#next")
        expect(page.locator("#current")).to_contain_text("Second")
        page.wait_for_selector("#toggle .pause")
        assert requests[-2:] == [HOST + "/watch", HOST + "/clip.mp4"]
        assert page.evaluate("liveURLs.size") == 1
        page.wait_for_function("liveURLs.size === 0")
        assert not page.evaluate("JSON.stringify(localStorage).includes('blob:')")
        assert (
            page.evaluate(
                "caches.open('cadence-offline').then(async c=>(await c.keys()).length)"
            )
            == 0
        )

        paste(HOST + "/watch")
        expect(page.locator("output")).to_contain_text("Field recording")
        started = threading.Event()
        aborted = threading.Event()

        def pending(url, cancelled, *, filter_ads, bitrate):
            assert filter_ads
            assert bitrate is None
            started.set()
            for _ in range(150):
                if cancelled():
                    aborted.set()
                    raise ConnectionAbortedError
                time.sleep(0.02)
            raise AssertionError("Playback request stayed open")

        with patch("media.prepare_audio", pending):
            page.click("output button")
            assert started.wait(timeout=2)
            page.click("#toggle.loading")
            assert aborted.wait(timeout=3)
        assert page.evaluate("liveURLs.size") == 0
        before_video = audio_requests.copy()
        playlist_url = "https://www.youtube.com/playlist?list=PL_testing"
        paste(playlist_url)
        expect(page.locator("h1")).to_have_text("YouTube playlist")
        assert not embeds
        page.click("#playAll")
        expect(page.locator("#videoTitle")).to_have_text("Clip 0")
        expect(page.locator("#tracks .song")).to_have_count(2)
        page.click("#next")
        expect(page.locator("#current")).to_contain_text("Clip 1")
        page.click("#toggle")
        page.wait_for_selector("#toggle .play")
        page.click("#closeVideo")
        expect(panel).to_be_hidden()
        expect(page.locator("#video")).to_be_empty()
        page.locator("#tracks .row").first.locator("button").last.click()
        assert "Download MP3" not in page.inner_text("dialog")
        assert "Export MP3" not in page.inner_text("dialog")
        page.keyboard.press("Escape")

        page.set_viewport_size({"width": 390, "height": 844})
        page.click("#openVideoPanel")
        expect(panel).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        video_url = "https://youtu.be/test1234567"
        page.fill("#videoLink", video_url)
        page.click("#playVideo")
        expect(page.locator("#videoTitle")).to_have_text("Test video")
        expect(page.locator("#toggle .pause")).to_be_visible()
        page.click("#videoQueue")
        page.click("#videoSave")
        expect(page.locator("dialog h2")).to_have_text("Choose playlist")
        page.locator("dialog").get_by_text("Late Nights", exact=True).click()
        saved = page.evaluate("JSON.parse(localStorage.cadence)")
        (video,) = [t for t in saved["tracks"] if t.get("videoId") == "test1234567"]
        playlist = next(
            item for item in saved["lists"] if item["name"] == "Late Nights"
        )
        assert video["id"] in playlist["ids"]
        page.click("#closeVideo")
        expect(panel).to_be_hidden()
        expect(page.locator("#toggle .play")).to_be_visible()
        page.click("#queue")
        expect(page.locator("dialog")).to_contain_text("Test video")
        page.keyboard.press("Escape")
        page.set_viewport_size({"width": 1280, "height": 720})

        page.click("#openVideoPanel")
        page.click("#videoLibrary")
        expect(page.locator("dialog")).to_contain_text("Test video")
        page.keyboard.press("Escape")
        # Reopening a playlist from the panel should reuse its expanded entries.
        page.fill("#videoLink", playlist_url)
        page.click("#playVideo")
        expect(page.locator("#videoTitle")).to_have_text("Clip 0")
        expect(page.locator("#toggle .pause")).to_be_visible()
        reopened = page.evaluate("JSON.parse(localStorage.cadence)")
        assert len(reopened["tracks"]) == len(saved["tracks"])
        assert len(reopened["lists"]) == len(saved["lists"])

        page.set_input_files(
            "#mp3File",
            {"name": "tone.mp4", "mimeType": "video/mp4", "buffer": tone_video()},
        )
        check_mp3_download(page)
        assert extractions == ["local"]
        page.click("#useLink")
        page.fill("#mp3Link", video_url)
        page.click("#downloadMP3")
        expect(page.locator("#mp3Status")).to_contain_text("YouTube")
        assert audio_requests == before_video
        assert len(embeds) == 1
        page.fill("#mp3Link", HOST + "/clip.mp4")
        page.select_option("#mp3Rate", "256")
        check_mp3_download(page, 256)
        assert audio_requests == before_video
        assert extractions == ["local", HOST + "/clip.mp4"]
        page.click("#closeVideo")

        spotify_url = "https://open.spotify.com/track/0123456789ABCDEFGHIJKL"
        page.click("#create")
        page.fill("dialog input", "Link mix")
        page.fill("dialog textarea", spotify_url + "\nhttps://open.spotify.com.evil.test/")
        page.get_by_text("Create playlist", exact=True).click()
        expect(page.locator("dialog [role=status]")).to_contain_text("link 2")
        assert page.evaluate("JSON.parse(localStorage.cadence)") == reopened
        page.fill("dialog textarea", spotify_url + "?si=x\n" + video_url + "\n" + spotify_url)
        page.get_by_text("Create playlist", exact=True).click()
        expect(page.locator("h1")).to_have_text("Link mix")
        expect(page.locator("#tracks .row")).to_have_count(2)
        assert not spotify_scripts
        page.reload()
        page.get_by_text("Link mix", exact=True).click()
        page.click("#playAll")
        expect(page.locator("#video")).to_have_text("spotify:track:0123456789ABCDEFGHIJKL")
        expect(page.locator("#toggle .pause")).to_be_visible()
        page.click("#toggle")
        expect(page.locator("#toggle .play")).to_be_visible()
        page.click("#toggle")
        page.evaluate("finishSpotify()")
        expect(page.locator("#videoTitle")).to_have_text("Test video")
        page.fill("#videoLink", spotify_url)
        page.press("#videoLink", "Enter")
        expect(page.locator("#toggle .pause")).to_be_visible()
        expect(page.locator("#videoSource")).to_have_attribute("href", spotify_url)
        page.click("#closeVideo")
        page.locator("#tracks .row").first.locator("button").last.click()
        assert "Download MP3" not in page.inner_text("dialog")
        assert "Export MP3" not in page.inner_text("dialog")
        page.keyboard.press("Escape")
        assert len(spotify_scripts) == 1
        assert audio_requests == before_video
        assert extractions == ["local", HOST + "/clip.mp4"]

        page.get_by_text("Morning", exact=True).first.click()
        page.locator("#tracks .row").first.locator("button").last.click()
        page.locator("dialog").get_by_text("Download MP3", exact=True).click()
        expect(page.locator("output")).to_contain_text("Saved for offline")
        count = len(requests)
        context.set_offline(True)
        page.reload()
        page.get_by_text("Downloads", exact=True).click()
        page.click("#playAll")
        page.wait_for_selector("#toggle .pause")
        assert len(requests) == count
        assert not errors, errors
        # With the SDK unavailable, a real paste should still open the
        # standard embed. Simulate both responses without contacting Spotify.
        fallback = browser.new_context(
            service_workers="block", permissions=["clipboard-write", "clipboard-read"]
        )
        manual = fallback.new_page()
        manual.set_default_timeout(6000)
        manual.on("pageerror", lambda e: errors.append(str(e)))
        embed_url = spotify_url.replace("/track/", "/embed/track/")

        def simulate_blocked_sdk(route):
            if route.request.url == embed_url:
                route.fulfill(content_type="text/html", body="Mock Spotify frame")
            else:
                route.abort()

        fallback.route(re.compile(rf"^https?://(?!127\.0\.0\.1:{port}/)"), simulate_blocked_sdk)
        manual.goto(f"http://127.0.0.1:{port}/")
        manual.click("#openVideoPanel")
        manual.evaluate("url => navigator.clipboard.writeText(url)", spotify_url)
        manual.press("#videoLink", "Control+v")
        expect(manual.locator("#video iframe")).to_have_attribute("src", embed_url)
        expect(manual.locator("#toggle")).to_be_disabled()
        manual.click("#videoSave")
        manual.get_by_text("New playlist", exact=True).click()
        manual.fill("dialog input", "Saved mix")
        manual.fill("dialog textarea", video_url)
        manual.get_by_text("Create playlist", exact=True).click()
        expect(manual.locator("h1")).to_have_text("Saved mix")
        manual.click("#closeVideo")
        expect(manual.locator("#tracks .row")).to_have_count(2)
        expect(manual.locator("#toggle")).to_be_enabled()
        expect(manual.locator("#video")).to_be_empty()
        assert not errors, errors
        browser.close()
        print(
            "Passed lazy playback, temporary URL release, simulated YouTube and Spotify, "
            "queue and playlist saving, MP3 downloads, and offline replay."
        )


if __name__ == "__main__":
    run()
