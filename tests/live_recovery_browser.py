"""Local UI failure-path tests with intercepted requests. No external data calls."""
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright, expect

url = sys.argv[1] if len(sys.argv)>1 else "http://127.0.0.1:8765"
Path(".tmp").mkdir(exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width":1366, "height":768})
    errors, held, archive = [], [], []
    page.on("pageerror", lambda err:errors.append(str(err)))
    page.route("**/api/map?*", lambda route: archive.append(route))
    page.route("**/api/live/cell/*", lambda route: held.append(route))
    page.route("**/api/live/status/*", lambda route:route.fulfill(json={
        "running":True, "stages":{"weather":"30 days","fires":"2,000 / 7,479",
                                  "drought":"Checked","snow":"Checked","model":"Waiting"}}))
    page.clock.install()
    page.goto(url+"/#live")
    button = lambda label: page.get_by_role("button",name=label,exact=True)
    run = button("Run live forecast")
    run.click(timeout=12000)
    expect(page.locator(".intro")).to_contain_text("2,000 / 7,479")
    page.screenshot(path=".tmp/checking.png")
    assert not archive
    button("Cancel").click()
    expect(run).to_be_enabled()
    run.click()
    search = page.locator(".live .search input")
    search.fill("OR_-14_17")
    search.press("Enter")
    expect(page.locator(".live h1")).to_have_text("Oregon")
    expect(run).to_be_enabled()
    run.click()
    page.clock.fast_forward(66000)
    alert = page.locator(".live [role=alert]")
    expect(alert).to_contain_text("No response")
    for request in held:
        request.abort()
    page.unroute("**/api/live/cell/*")
    page.route("**/api/live/cell/*", lambda route:route.fulfill(
        status=503, json={"detail":"NIFC fire reports are unavailable."}))
    retry = button("Retry live forecast")
    retry.click()
    expect(alert).to_contain_text("NIFC")
    expect(page.locator(".live .prob")).to_have_count(0)
    expect(retry).to_be_enabled()
    page.set_viewport_size({"width":320,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth")==320
    assert not errors,errors
    browser.close()
    print("Cancellation, switching cells, timeout, retry and offline checks passed.")
