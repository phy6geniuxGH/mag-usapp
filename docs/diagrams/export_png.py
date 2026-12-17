"""Export diagram HTML files to PNG at 2x with Playwright (Chromium).

Usage: python docs/diagrams/export_png.py improvement-loop system-map   (slugs; default: all .html files)
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent


def main(slugs: list[str]) -> None:
    files = [HERE / f"{s}.html" for s in slugs] if slugs else sorted(HERE.glob("*.html"))
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(device_scale_factor=2, viewport={"width": 1500, "height": 1000})
        for f in files:
            page.goto(f.as_uri())
            page.wait_for_load_state("networkidle")
            page.locator(".frame").screenshot(path=str(f.with_suffix(".png")))
            print(f.with_suffix(".png").name)
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1:])
