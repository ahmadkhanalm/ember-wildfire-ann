"""Capture the real app in Chrome. Pass --live to query public providers."""
import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

DEST = Path(__file__).resolve().parents[1] / "docs" / "screenshots"


def capture(page, url, include_live):
    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def save(name):
        page.mouse.move(2, 2)
        page.evaluate("document.fonts.ready")
        page.screenshot(path=DEST / f"{name}.png", animations="disabled", full_page=True)

    def select_cell(cell):
        search = page.locator(".live .search input")
        search.fill(cell)
        search.press("Enter")
        expect(page.locator(".live .meta")).to_contain_text(cell)

    page.goto(url + "/#map")
    expect(page.locator(".chart")).to_be_visible(timeout=30000)
    # The terrain is projected into a canvas after its raster finishes loading.
    page.wait_for_function("""() => {
      const c = document.querySelector('main:not([hidden]) canvas');
      return c?.getContext('2d').getImageData(c.width/2, c.height/2, 1, 1).data[3] > 0;
    }""")
    save("explorer")
    button("Observed").click()
    expect(page.locator(".legend")).to_contain_text("No report")
    save("observed")
    button("Performance").click()
    expect(page.locator(".scores")).to_contain_text("84.70%")
    save("performance")

    button("Manual").click()
    select_cell("NM_-5_8")
    expect(page.get_by_label("Max temp", exact=True)).to_have_value("31.04")
    for key, value in (("Max temp", "43"), ("Humidity", "14"), ("Wind speed", "11")):
        page.get_by_label(key, exact=True).fill(value)
    button("Run scenario").click()
    expect(page.locator(".manual .tag")).to_be_visible()
    save("manual")

    if include_live:
        button("Live forecast").click()
        select_cell("CA_-14_9")
        button("Reset map").last.click()
        with page.expect_response("**/api/live/cell/CA_-14_9", timeout=70000) as response:
            button("Run live forecast").click()
        result = response.value.json()
        if not response.value.ok:
            raise RuntimeError(result["detail"])
        print("Live snapshot", result["requested_utc"], "through", result["input_end"])
        expect(page.locator(".live .prob")).to_be_visible()
        save("live")
        page.locator(".feeds summary").click()
        page.locator(".live .feeds").screenshot(path=DEST / "sources.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    parser.add_argument("--live", action="store_true")
    options = parser.parse_args()
    DEST.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        try:
            capture(browser.new_page(viewport={"width":1440, "height":1020}),
                    options.url.rstrip("/"), options.live)
        finally:
            browser.close()
