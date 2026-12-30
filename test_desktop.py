"""Optional Cadence desktop check with a local app and synthetic script requests."""

import os
import shutil
import tempfile
import threading
from pathlib import Path
import unittest
from importlib.util import find_spec

CHROMIUM = os.getenv("CHROMIUM") or shutil.which("chromium")
EMBED = "https://www.youtube.com/embed/fixture"
ADS = (
    "https://ads.example.doubleclick.net/banner.js",
    "https://pagead2.googlesyndication.com/fixture.js",
)
ALLOWED = (
    "https://www.youtube.com/player.js",
    "https://doubleclick.net.example.org/banner.js",
    "https://notdoubleclick.net/banner.js",
)


def load_script(frame, url):
    return frame.evaluate(
        """url => new Promise(resolve => {
            const script = document.createElement("script");
            script.src = url;
            script.onload = () => resolve(window.fixture === url);
            script.onerror = () => resolve(false);
            document.head.append(script);
        })""",
        url,
    )


class DesktopTests(unittest.TestCase):
    @unittest.skipUnless(
        __name__ == "__main__" and CHROMIUM and find_spec("playwright"),
        "Run python3 test_desktop.py with Playwright and Chromium",
    )
    def test_filter_and_settings(self):
        from playwright.sync_api import expect, sync_playwright

        from downloads import Downloads
        from desktop import attach_filter
        from server import Cadence, ThreadingHTTPServer

        server = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), Cadence))
        server.downloads = Downloads(Path(self.enterContext(tempfile.TemporaryDirectory())) / "Downloads")
        origin = f"http://127.0.0.1:{server.server_port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        api = self.enterContext(sync_playwright())
        browser = api.chromium.launch(
            executable_path=CHROMIUM,
            args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
        )
        self.addCleanup(browser.close)
        context = browser.new_context()
        served = []
        errors = []

        # This fallback handles all nonlocal traffic after the real page filter.
        def fixture(route):
            url = route.request.url
            if url.startswith(origin + "/"):
                route.continue_()
            elif url == EMBED:
                route.fulfill(content_type="text/html", body="Mock player")
            elif url in ADS + ALLOWED:
                served.append(url)
                route.fulfill(
                    content_type="application/javascript",
                    body="window.fixture = document.currentScript.src;",
                )
            else:
                errors.append(url)
                route.abort()

        context.route("**/*", fixture)
        page = context.new_page()
        page.set_default_timeout(6000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        attach_filter(page, origin)
        page.goto(origin)

        def check_state(enabled):
            page.click("#openVideoPanel")
            page.evaluate(
                """src => new Promise(resolve => {
                    const frame = document.createElement("iframe");
                    frame.src = src;
                    frame.onload = () => resolve();
                    document.body.append(frame);
                })""",
                EMBED,
            )
            embed = page.frame(url=EMBED)
            self.assertIsNotNone(embed)
            served.clear()
            for url in ALLOWED:
                self.assertTrue(load_script(embed, url), url)
            for ad in ADS:
                if enabled:
                    with page.expect_event(
                        "requestfailed", predicate=lambda r, target=ad: r.url == target
                    ) as failed:
                        self.assertFalse(load_script(embed, ad), ad)
                    self.assertIn("ERR_BLOCKED_BY_CLIENT", failed.value.failure)
                    self.assertNotIn(ad, served)
                else:
                    self.assertTrue(load_script(embed, ad), ad)
                    self.assertIn(ad, served)
            page.click("#blockerHelp")
            expect(page.locator("#filterToggle")).to_be_checked(checked=enabled)
            expect(page.locator("#browserFilterHelp")).to_be_hidden()
            expect(page.locator("#filterCount")).to_contain_text(
                "blocked in this window"
            )

        check_state(True)
        expect(page.locator("#filterCount")).to_contain_text("2 ad requests")
        page.uncheck("#filterToggle")
        page.reload()
        check_state(False)
        page.check("#filterToggle")
        page.reload()
        check_state(True)
        expect(page.locator("#filterCount")).to_contain_text("4 ad requests")
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
