"""Record the 5-step demo path as a video fallback (docs/demo/demo-path.webm).

Needs the app running (`make dev`). Usage:  python scripts/record_demo.py
Set PW_CHROME_PATH to use an installed Chrome instead of Playwright's Chromium.
"""
import os
import shutil
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent.parent / "docs" / "demo"
BASE = os.getenv("GL_WEB_URL", "http://localhost:3000")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = OUT / "_raw"
    with sync_playwright() as p:
        exe = os.getenv("PW_CHROME_PATH")
        browser = p.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900},
                                  record_video_dir=str(tmp), record_video_size={"width": 1440, "height": 900})
        page = ctx.new_page()
        pause = lambda s: page.wait_for_timeout(int(s * 1000))

        page.goto(BASE + "/", wait_until="networkidle"); pause(5)
        page.get_by_role("link", name="Why don't the numbers agree?").first.click()
        page.wait_for_load_state("networkidle"); pause(3)
        page.get_by_text("Lakeshore Foods - Quebec").first.scroll_into_view_if_needed(); pause(2)
        page.mouse.wheel(0, 900); pause(4)
        page.mouse.wheel(0, 900); pause(3)
        page.goto(BASE + "/share", wait_until="networkidle"); pause(5)
        page.goto(BASE + "/promotions", wait_until="networkidle"); pause(4)
        page.mouse.wheel(0, 900); pause(4)
        page.get_by_role("link", name="4. Where do we grow?").click()
        page.wait_for_load_state("networkidle"); pause(4)
        page.goto(BASE + "/opportunities", wait_until="networkidle"); pause(3)
        page.goto(BASE + "/reports", wait_until="networkidle"); pause(2)
        page.get_by_test_id("report-run").click()
        page.get_by_test_id("report-headlines").wait_for(timeout=60000); pause(5)
        page.goto(BASE + "/ask", wait_until="networkidle")
        page.get_by_test_id("ask-input").fill("share by brand in Quebec last 13 weeks")
        page.get_by_test_id("ask-submit").click()
        page.get_by_test_id("ask-result").wait_for(); pause(5)
        video = page.video.path()
        ctx.close()
        browser.close()
    shutil.move(video, OUT / "demo-path.webm")
    shutil.rmtree(tmp, ignore_errors=True)
    print(OUT / "demo-path.webm")


if __name__ == "__main__":
    main()
