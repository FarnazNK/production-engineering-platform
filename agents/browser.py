"""Read-only browser journey for the local reference application."""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

ORIGIN = "http://127.0.0.1:8080"


def run(output: Path):
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            context = browser.new_context(viewport={"width": 1280, "height": 800}, service_workers="block", accept_downloads=False)
            context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(ORIGIN + "/") and route.request.method in ("GET", "HEAD") else route.abort())
            page = context.new_page()
            page.set_default_timeout(10000)
            response = page.goto(ORIGIN + "/ui", wait_until="domcontentloaded")
            if response is None or not response.ok:
                raise RuntimeError("UI unavailable")
            page.get_by_role("heading", name="Production Engineering Platform").wait_for()
            page.get_by_test_id("service-status").get_by_text("Operational", exact=True).wait_for()
            page.screenshot(path=str(output / "desktop.png"), timeout=10000)
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=str(output / "mobile.png"), timeout=10000)
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("artifacts/browser"))
    run(parser.parse_args().output)
