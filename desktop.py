"""Dedicated Cadence window with per-page request filtering."""

import os
import shutil
from pathlib import Path
from urllib.parse import urlsplit

from adfilter import is_ad_host


def attach_filter(page, origin):
    """Filter ad hosts only in this Cadence page and its child frames."""
    enabled = True
    count = 0

    def configure(source, value):
        nonlocal enabled
        if (
            source["frame"] != page.main_frame
            or not page.url.startswith(origin + "/")
            or not isinstance(value, bool)
        ):
            return None
        enabled = value
        return count

    def handle(route):
        nonlocal count
        if enabled and page.url.startswith(origin + "/"):
            count += 1
            route.abort("blockedbyclient")
        else:
            route.fallback()

    page.expose_binding("cadenceAdFilter", configure)
    page.route(lambda url: is_ad_host(urlsplit(url).hostname or ""), handle)


def run_desktop(origin):
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        raise SystemExit(
            "Desktop mode requires Playwright. Run python3 -m pip install playwright "
            "and python3 -m playwright install chromium."
        ) from None

    profile = Path.home() / ".cadence" / "browser"
    chromium = os.getenv("CHROMIUM") or shutil.which("chromium")
    with sync_playwright() as api:
        try:
            context = api.chromium.launch_persistent_context(
                profile,
                executable_path=chromium,
                chromium_sandbox=True,
                headless=False,
                no_viewport=True,
                args=["--app=about:blank"],
            )
        except Error as exc:
            raise SystemExit(
                "Could not open the Cadence window. Check for an active desktop, "
                "a supported Chromium installation and an unused Cadence profile.\n"
                + str(exc).splitlines()[0]
            ) from None
        with context:
            page = context.pages[0] if context.pages else context.new_page()
            # Retain Chromium's normal download location and filenames, including
            # MP3 exports, instead of Playwright's temporary automation directory.
            session = context.new_cdp_session(page)
            session.send("Browser.setDownloadBehavior", {"behavior": "default"})
            session.detach()
            attach_filter(page, origin)
            page.goto(origin)
            page.wait_for_event("close", timeout=0)
