"""Opt-in live network test requiring Chrome and Playwright."""
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright, expect

url = sys.argv[1] if len(sys.argv)>1 else "http://127.0.0.1:8765"
Path(".tmp").mkdir(exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome",headless=True)
    page = browser.new_page(viewport={"width":1440,"height":900})
    errors = []
    page.on("pageerror", lambda err:errors.append(str(err)))
    page.goto(url+"/#live")
    expect(page.locator(".live .runForecast")).to_be_visible(timeout=15000)
    page.wait_for_timeout(900)
    page.screenshot(path=".tmp/live_before.png")
    with page.expect_response("**/api/live/cell/CA_-14_9",timeout=180000) as result:
        page.locator(".runForecast").click()
    r = result.value
    print(r.status,r.text()[:300])
    assert r.ok
    expect(page.locator(".live .prob")).to_be_visible()
    page.screenshot(path=".tmp/live_after.png")
    for width in [1280,820,390,320]:
        page.set_viewport_size({"width":width,"height":844})
        page.wait_for_timeout(200)
        assert page.evaluate("document.documentElement.scrollWidth") == width
        if width==390:
            page.screenshot(path=".tmp/live_mobile.png",full_page=True)
    page.set_viewport_size({"width":1366,"height":768})
    search=page.locator(".live .search input")
    search.fill("OR_-14_17")
    search.press("Enter")
    expect(page.locator(".live .prob")).to_have_count(0)
    expect(page.locator(".live .runForecast")).to_be_enabled()
    page.get_by_role("button",name="Risk explorer").click()
    expect(page.locator(".workspace .prob")).to_be_visible()
    assert not errors,errors
    browser.close()
    print("Live browser checks passed")
