# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0
"""Real browser acceptance of the portal-style LMS login.

Build first with VITE_API_BASE_URL=/lms/api npm run build.
Requires Python playwright + Chromium; set PLAYWRIGHT_CHROMIUM_EXECUTABLE
when using an installed browser. Optional LMS_LOGIN_SCREENSHOT_DIR saves
desktop, phone and validation screenshots. All requests are intercepted;
only static local build files and a synthetic login rejection are used.
"""
import mimetypes
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[1] / "dist"
URL = "http://lms-login.test"


def main():
    if not __debug__:
        raise RuntimeError("Run with Python assertions enabled")
    options = {}
    if executable := os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"):
        options["executable_path"] = executable
    screenshot_dir = os.environ.get("LMS_LOGIN_SCREENSHOT_DIR")
    if screenshot_dir:
        Path(screenshot_dir).mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**options)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            calls, errors, unexpected = [], [], []
            page.on("pageerror", lambda error: errors.append(str(error)))

            def intercept(route):
                url = urlsplit(route.request.url)
                # The existing index.html uses optional Google Fonts; the
                # offline acceptance deliberately uses the system fallback.
                if url.netloc in {"fonts.googleapis.com", "fonts.gstatic.com"}:
                    route.abort()
                    return
                if url.netloc != "lms-login.test":
                    unexpected.append("unexpected host")
                    route.abort()
                    return
                if url.path == "/lms/api/auth/login/":
                    calls.append(route.request.post_data_json)
                    route.fulfill(status=400, json={"detail": "Invalid credentials."})
                    return
                if url.path.startswith("/lms/api/"):
                    unexpected.append(url.path)
                    route.abort()
                    return
                asset = DIST / url.path.removeprefix("/lms/").lstrip("/")
                if asset.is_file():
                    route.fulfill(body=asset.read_bytes(), content_type=mimetypes.guess_type(asset.name)[0])
                    return
                if url.path.rstrip("/") in ("/lms/login", "/lms/forgot-password"):
                    route.fulfill(path=str(DIST / "index.html"))
                    return
                unexpected.append(url.path)
                route.abort()

            def screenshot(name):
                if screenshot_dir:
                    page.screenshot(path=str(Path(screenshot_dir) / (name + ".png")), full_page=True)

            page.route("**/*", intercept)
            page.goto(URL + "/lms/login")
            expect(page.get_by_role("heading", name="Sign in to LMS")).to_be_visible()
            expect(page.get_by_text("VSPH LMS", exact=True)).to_be_visible()
            art = page.locator("img[src$='lms-login-artwork.webp']")
            expect(art).to_be_visible()
            page.wait_for_function("document.querySelector(\"img[src$='lms-login-artwork.webp']\").naturalWidth > 0")
            assert art.evaluate("img => img.naturalWidth === 800 && img.naturalHeight === 380")
            assert art.evaluate("img => img.getBoundingClientRect().right") < page.locator("form").evaluate("el => el.getBoundingClientRect().left")
            expect(page.get_by_role("img", name="VSPH")).to_be_visible()
            assert not calls
            screenshot("desktop")

            sign_in = page.get_by_role("button", name="Sign in", exact=True)
            sign_in.click()
            expect(page.get_by_text("Enter your email address.")).to_be_visible()
            expect(page.get_by_label("Email", exact=True)).to_be_focused()
            expect(page.get_by_label("Email", exact=True)).to_have_attribute("aria-invalid", "true")
            expect(page.get_by_text("Enter your password.")).to_be_visible()
            assert not calls
            screenshot("validation")
            page.get_by_label("Email", exact=True).fill("student@example.invalid")
            password = page.locator("#password")
            password.fill("synthetic-password")
            toggle = page.get_by_role("button", name="Show password")
            toggle.click()
            expect(password).to_have_attribute("type", "text")
            toggle.click()
            expect(password).to_have_attribute("type", "password")
            sign_in.click()
            expect(page.get_by_role("alert")).to_have_text("Invalid credentials.")
            assert calls == [{"email": "student@example.invalid", "password": "synthetic-password"}]
            assert page.evaluate("localStorage.getItem('lms-token') === null")
            page.get_by_role("link", name="Forgot password?").click()
            expect(page).to_have_url(URL + "/lms/forgot-password")

            for width, height in ((768, 1000), (390, 844), (320, 568)):
                page.set_viewport_size({"width": width, "height": height})
                page.goto(URL + "/lms/login")
                expect(page.get_by_role("heading", name="Sign in to LMS")).to_be_visible()
                expect(page.get_by_role("button", name="Sign in", exact=True)).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                assert page.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth")
                if width <= 660:
                    expect(art).not_to_be_visible()
                else:
                    expect(art).to_be_visible()
                if width == 390:
                    screenshot("phone")
            assert len(calls) == 1, calls
            assert not unexpected, unexpected
            assert not errors, errors
        finally:
            browser.close()
    print("PASS: portal-style desktop and responsive login, real asset loading, validation, reveal, unchanged synthetic login API and reset route.")


if __name__ == "__main__":
    main()
