"""Optional browser smoke test with generated audio and a simulated player API."""

import json
import os
import re
import shutil
import threading
import time
import zipfile
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from test_server import AD_LINK, HOST, fixtures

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


SPOTIFY_API = "https://open.spotify.com/embed/iframe-api/v1"
MOCK_SPOTIFY = """
onSpotifyIframeApiReady({
  createController(mount, options, done) {
    const on = {};
    const send = (isPaused, position) => {
      window.spotifyPaused = isPaused;
      on.playback_update({data:{isPaused, position, duration:20000}});
    };
    window.spotifyUri = options.uri;
    window.spotifySend = send;
    mount.textContent = "Mock Spotify player";
    done({
      addListener(name, fn) {
        on[name] = fn;
        if (name === "playback_update") setTimeout(() => on.ready(), 5);
      },
      play() { send(false, 0); },
      togglePlay() { send(!window.spotifyPaused, 5000); },
      seek() {}, destroy() {},
    });
  },
});
"""


def run():
    with fixtures() as (port, requests), sync_playwright() as api:
        browser = api.chromium.launch(
            executable_path=os.getenv("CHROMIUM") or shutil.which("chromium")
        )
        context = browser.new_context()
        page = context.new_page()
        page.set_default_timeout(6000)
        errors, embeds, audio_requests = [], [], []
        page.on("pageerror", lambda e: errors.append(str(e)))

        ad_hits = []

        def block_external(route):
            cors = {"Access-Control-Allow-Origin": "*"}
            if route.request.url.startswith("https://archive.org/advancedsearch.php?"):
                doc = {"identifier": "free-album", "title": "Free <Album>", "creator": "Maker",
                       "licenseurl": "https://creativecommons.org/licenses/by/4.0/"}
                route.fulfill(json={"response": {"docs": [doc]}}, headers=cors)
                return
            if route.request.url == "https://archive.org/metadata/free-album":
                files = [{"name": "disc 1/One #1.mp3"}, {"name": "Two.mp3", "title": "Two"}, {"name": "cover.jpg"}]
                route.fulfill(json={"files": files}, headers=cors)
                return
            if route.request.url.startswith("https://www.googleapis.com/youtube/v3/"):
                # 260 videos over six pages, plus one deleted entry.
                page_no = int(re.search(r"pageToken=(\d+)", route.request.url + "&pageToken=0").group(1))
                items = [
                    {"snippet": {"title": f"Song {n}", "videoOwnerChannelTitle": "Band - Topic",
                                 "resourceId": {"videoId": f"vid{n:08d}"}}}
                    for n in range(page_no * 50, min(page_no * 50 + 50, 260))
                ]
                body = {"items": items}
                if page_no < 5:
                    body["nextPageToken"] = str(page_no + 1)
                else:
                    items.append({"snippet": {"title": "Deleted video", "resourceId": {"videoId": "gone0000000"}}})
                route.fulfill(json=body, headers={"Access-Control-Allow-Origin": "*"})
                return
            if route.request.url == SPOTIFY_API:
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
        page.goto(f"http://127.0.0.1:{port}/")
        page.wait_for_selector("#tracks .song")
        page.wait_for_function(
            "navigator.serviceWorker.getRegistration().then(r => !!r?.active)"
        )

        def paste(url):
            page.click("#add")
            page.fill("dialog textarea", url)
            page.click("dialog .primary")

        panel = page.locator("#videoPanel")
        expect(panel).to_be_hidden()
        page.click("#playAll")
        page.wait_for_selector("#toggle .pause")
        page.click("#openVideoPanel")
        expect(panel).to_be_visible()
        expect(page.locator("#videoLink")).to_be_visible()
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
        # Repeat all must still work once one link has expanded into songs.
        page.click("#repeat")
        page.click("#next")
        expect(page.locator("#current")).to_contain_text("Clip 0")
        page.click("#repeat")
        page.click("#repeat")
        page.click("#next")
        expect(page.locator("#current")).to_contain_text("Clip 1")
        page.click("#toggle")
        page.wait_for_selector("#toggle .play")
        page.click("#closeVideo")
        expect(panel).to_be_hidden()
        expect(page.locator("#video")).to_be_empty()
        page.locator("#tracks .row").first.locator("button").last.click()
        assert "Save offline" not in page.inner_text("dialog")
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

        assert audio_requests == before_video
        assert len(embeds) == 1
        page.click("#closeVideo")

        page.click("#openVideoPanel")
        with patch("media._spotify_title", lambda ref, *a, **k: ref):
            page.fill("#videoLink", "https://open.spotify.com/track/" + "a" * 22)
            page.click("#playVideo")
            expect(page.locator("#panelHeading")).to_have_text("Spotify")
            expect(page.locator("#toggle .pause")).to_be_visible()
            expect(page.locator("#volume")).to_be_disabled()
            page.click("#toggle")
            expect(page.locator("#toggle .play")).to_be_visible()
            page.screenshot(path=os.getenv("SHOT") or os.devnull, type="png")
            # A finished song hands over to the queue, or stops the player.
            page.evaluate("spotifySend(false, 19500); spotifySend(true, 0)")
            expect(page.locator("#video")).not_to_contain_text("Mock Spotify player")
            page.click("#closeVideo")
            expect(page.locator("#volume")).to_be_enabled()
            paste("https://open.spotify.com/playlist/" + "b" * 22 + "?si=x")
            expect(page.locator("h1")).to_have_text("Spotify playlist")
            page.click("#playAll")
            expect(page.locator("#video")).to_contain_text("Mock Spotify player")
            assert page.evaluate("spotifyUri") == "spotify:playlist:" + "b" * 22
            page.click("#closeVideo")

        page.click("#add")
        header = "Playlist Title,Video ID,Video Title,Availability Status\n"
        body = (
            'Mix,aaaaaaaaaaa,"Comma, ""quoted""\nsong",available\n'
            "Mix,bbbbbbbbbbb,Gone,unavailable\n"
            "Mix,ccccccccccc,Last,available\n"
        )
        page.set_input_files(
            "dialog input[type=file]",
            {"name": "mix.csv", "mimeType": "text/csv", "buffer": (header + body).encode()},
        )
        expect(page.locator("h1")).to_have_text("Mix")
        expect(page.locator("#tracks .song")).to_have_count(2)
        expect(page.locator("#tracks")).to_contain_text('Comma, "quoted"')

        # Several links become one playlist; a bad one is reported, not fatal.
        paste(HOST + "/clip.mp4\nnot-a-link\n" + HOST + "/watch")
        expect(page.locator("h1")).to_have_text("My mix")
        expect(page.locator("#tracks .song")).to_have_count(2)
        expect(page.locator("output")).to_contain_text("1 failed")
        page.click("#options")
        page.get_by_text("Rename playlist").click()
        page.fill("dialog input", "Road trip")
        page.get_by_text("Save name").click()
        expect(page.locator("h1")).to_have_text("Road trip")
        page.click("#options")
        page.get_by_text("Save all as MP3 for offline").click()
        expect(page.locator("output")).to_contain_text("Saved 2 of 2")
        page.once("dialog", lambda d: d.accept())
        page.click("#options")
        page.get_by_text("Delete playlist").click()
        expect(page.locator("#lists")).not_to_contain_text("Road trip")
        for mode in ("all", "one", "off"):
            page.click("#repeat")
            expect(page.locator("#repeat")).to_have_attribute("title", "Repeat: " + mode)

        page.click("#add")
        page.fill("dialog textarea", "https://www.youtube.com/playlist?list=PL_big")
        page.fill("dialog input[type=password]", "test-key")
        page.click("dialog .primary")
        expect(page.locator("#tracks .song")).to_have_count(260)
        expect(page.locator("output")).to_contain_text("skipped 1")

        page.click("#add")
        page.get_by_text("Find free music").click()
        page.fill("dialog input[type=search]", "piano")
        page.click("dialog .primary")
        page.get_by_text("Free <Album> · Maker · CC BY").click()
        expect(page.locator("h1")).to_have_text("Free <Album>")
        expect(page.locator("#tracks .song")).to_have_count(2)
        stored = page.evaluate("localStorage.cadence")
        assert "https://archive.org/download/free-album/disc%201/One%20%231.mp3" in stored

        page.click("#add")
        page.set_input_files(
            "dialog input[type=file]",
            [{"name": n, "mimeType": "audio/mpeg", "buffer": b"ID3"} for n in ("a.mp3", "b.mp3")],
        )
        expect(page.locator("h1")).to_have_text("My files")
        expect(page.locator("#tracks .song")).to_have_count(2)

        page.get_by_text("Morning", exact=True).first.click()
        page.locator("#tracks .row").first.locator("button").last.click()
        page.get_by_text("Save offline", exact=True).click()
        expect(page.locator("output")).to_contain_text("Saved for offline")
        count = len(requests)
        context.set_offline(True)
        page.reload()
        page.get_by_text("Downloads", exact=True).click()
        page.click("#playAll")
        page.wait_for_selector("#toggle .pause")
        assert len(requests) == count
        assert not errors, errors
        browser.close()
        print(
            "Passed lazy playback, temporary URL release, simulated YouTube, "
            "queue, playlist editing, batch links and offline replay."
        )


if __name__ == "__main__":
    run()
