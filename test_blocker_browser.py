"""Check the unpacked extension with synthetic pages, scripts and an isolated profile."""

import json
import os
import shutil
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

EXTENSION = Path(__file__).resolve().parent / "adblock"
CHROMIUM = os.getenv("CHROMIUM") or shutil.which("chromium")
CADENCE = "http://127.0.0.1:8000/"
EMBED = "https://www.youtube.com/embed/fixture"
AD = "https://ads.example.doubleclick.net/banner.js"
PLAYER = "https://www.youtube.com/player.js"
SITE = "https://unrelated.example/"


def serve(route):
    url = route.request.url
    headers = {"Cache-Control": "no-store"}
    if url in (CADENCE, SITE, EMBED):
        body = f'<iframe src="{EMBED}"></iframe>' if url != EMBED else "Mock player"
        route.fulfill(content_type="text/html", headers=headers, body=body)
    elif url in (PLAYER, AD):
        route.fulfill(
            content_type="application/javascript",
            headers=headers,
            body="window.fixture = document.currentScript.src;",
        )
    else:
        route.abort()


def load(frame, url):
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


class BlockerTests(unittest.TestCase):
    def test_rule_scope(self):
        manifest = json.loads((EXTENSION / "manifest.json").read_text())
        self.assertEqual(manifest["manifest_version"], 3)
        self.assertGreaterEqual(int(manifest["minimum_chrome_version"]), 145)
        self.assertEqual(manifest["permissions"], ["declarativeNetRequest"])
        (resource,) = manifest["declarative_net_request"]["rule_resources"]
        self.assertTrue(resource["enabled"])
        (rule,) = json.loads((EXTENSION / resource["path"]).read_text())
        self.assertEqual(rule["action"], {"type": "block"})
        condition = rule["condition"]
        self.assertCountEqual(condition["topDomains"], ["127.0.0.1", "localhost"])
        self.assertCountEqual(
            condition["initiatorDomains"], ["youtube.com", "youtube-nocookie.com"]
        )
        hosts = condition["requestDomains"]
        self.assertIn("doubleclick.net", hosts)
        player_hosts = {
            "com",
            "net",
            "youtube.com",
            "www.youtube.com",
            "googlevideo.com",
            "ytimg.com",
        }
        self.assertTrue(player_hosts.isdisjoint(hosts))

    @unittest.skipUnless(
        __name__ == "__main__" and CHROMIUM and find_spec("playwright"),
        "Optional Chromium check. Run python3 test_blocker_browser.py on a browser that permits extensions.",
    )
    def test_chromium(self):
        from playwright.sync_api import sync_playwright

        profile = self.enterContext(tempfile.TemporaryDirectory())
        api = self.enterContext(sync_playwright())
        context = api.chromium.launch_persistent_context(
            profile,
            executable_path=CHROMIUM,
            channel="chromium",
            headless=True,
            ignore_default_args=["--disable-extensions"],
            args=[
                f"--load-extension={EXTENSION}",
                "--host-resolver-rules=MAP * ~NOTFOUND",
                "--disable-background-networking",
            ],
        )
        self.addCleanup(context.close)
        page = context.new_page()
        page.set_default_timeout(6000)
        page.goto("chrome://extensions/")
        allowed = page.evaluate(
            "async () => (await chrome.developerPrivate.getProfileConfiguration()).canLoadUnpacked"
        )
        context.route("**/*", serve)
        page.goto(SITE)
        self.assertTrue(load(page, AD), "Extension affected an unrelated page")
        self.assertTrue(load(page.frame(url=EMBED), AD), "Affected an unrelated embed")
        page.goto(CADENCE)
        embed = page.frame(url=EMBED)
        self.assertIsNotNone(embed, "Synthetic YouTube frame did not load")
        self.assertTrue(load(embed, PLAYER), "Player asset was blocked")
        if allowed is False:
            self.skipTest("Chromium policy disables unpacked extensions")
        with page.expect_event(
            "requestfailed", predicate=lambda r: r.url == AD
        ) as failed:
            self.assertFalse(load(embed, AD), "Ad script loaded inside the embed")
        self.assertIn("ERR_BLOCKED_BY_CLIENT", failed.value.failure)


if __name__ == "__main__":
    unittest.main(verbosity=2)
