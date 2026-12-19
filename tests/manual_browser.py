"""Check offline scenarios. Pass --live to run a real New Mexico request as well."""
from pathlib import Path
import argparse
from playwright.sync_api import sync_playwright, expect

parser = argparse.ArgumentParser()
parser.add_argument("--url", default="http://127.0.0.1:8765")
parser.add_argument("--live", action="store_true")
args = parser.parse_args()
Path(".tmp").mkdir(exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome",headless=True)
    page = browser.new_page(viewport={"width":1440,"height":900})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(args.url + ("/#live" if args.live else "/#manual"))
    search = page.locator(".live .search input")
    search.fill("NM_-5_8")
    search.press("Enter")
    expect(page.locator(".live h1")).to_have_text("New Mexico")
    if args.live:
        with page.expect_response("**/api/live/cell/NM_-5_8",timeout=210000) as pending:
            page.get_by_role("button",name="Run live forecast").click()
        r = pending.value
        print(r.status,r.text()[:380],flush=True)
        assert r.ok and len(r.json()["inputs"])==159
        expect(page.locator(".live .prob")).to_be_visible()
        page.screenshot(path=".tmp/new_live.png")
        page.get_by_role("button",name="Manual",exact=True).click()
        expect(page.get_by_label("Base conditions")).to_have_value("live")
    editor = page.get_by_label("Max temp",exact=True)
    expect(editor).to_be_visible()
    old = editor.input_value()
    editor.fill("43")
    page.get_by_label("Humidity",exact=True).fill("14")
    page.get_by_label("Wind speed",exact=True).fill("11")
    with page.expect_response("**/api/manual/NM_-5_8") as result:
        page.get_by_role("button",name="Run scenario").click()
    print(result.value.text(),flush=True)
    assert result.value.ok and result.value.json()["changed"]
    expect(page.locator(".manual .tag")).to_be_visible()
    page.screenshot(path=".tmp/manual.png")
    for width in [1050,820,390,320]:
        page.set_viewport_size({"width":width,"height":844})
        page.wait_for_timeout(250)
        assert page.evaluate("document.documentElement.scrollWidth") == width,width
        if width==390:
            page.screenshot(path=".tmp/manual_mobile.png",full_page=True)
    page.get_by_role("button",name="Reset",exact=True).click()
    expect(editor).to_have_value(old)
    expect(page.locator(".manual .tag")).to_have_count(0)
    assert not errors,errors
    browser.close()
    print("Manual checks passed")
