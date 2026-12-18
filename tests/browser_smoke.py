"""Optional UI regression check. Start Ember first and install playwright + Chrome."""
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright, expect

url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url)
    button = lambda name: page.get_by_role("button", name=name, exact=True)
    expect(page.locator(".prob strong")).to_have_text("85.7%", timeout=15000)
    expect(page.locator(".chart")).to_be_visible()
    page.wait_for_timeout(800)
    page.screenshot(path=".tmp/explorer.png")
    button("Observed").click()
    expect(page.locator(".legend")).to_contain_text("No report")
    button("Predicted").click()
    button("Zoom in").click()
    button("Reset map").click()
    for region in ["AK", "HI", "US"]:
        page.get_by_label("Map region").select_option(region)
        page.wait_for_timeout(500)
        page.screenshot(path=f".tmp/{region}.png")
        print(region, page.locator(".marker").count())
    search = page.get_by_label("Search by state or grid cell")
    search.fill("OR_-14_17")
    search.press("Enter")
    expect(page.locator("aside h1")).to_have_text("Oregon")
    button("Next day").click()
    expect(page.locator(".observed")).to_contain_text("Jul 16")
    button("Previous day").click()
    expect(page.locator(".observed")).to_contain_text("Jul 15")
    button("Play daily windows").click()
    expect(page.locator(".observed")).to_contain_text("Jul 16")
    button("Pause playback").click()
    with page.expect_download() as download:
        button("Download all cells as CSV").click()
    rows = Path(download.value.path()).read_text().splitlines()
    assert len(rows) == 802 and "OR_-14_17" in "".join(rows)
    button("Explorer guide").click()
    page.keyboard.press("Escape")
    button("Performance").click()
    expect(page.locator(".scores")).to_contain_text("84.70%")
    page.screenshot(path=".tmp/performance.png")
    button("Risk explorer").click()
    for w in [1280, 1024, 820, 390, 360, 320]:
        page.set_viewport_size({"width":w, "height":840})
        page.wait_for_timeout(120)
        assert page.evaluate("document.documentElement.scrollWidth") == w, w
    assert not errors, errors
    browser.close()
    print("Explorer, history, region switch, playback, CSV, performance and layout checks passed.")

