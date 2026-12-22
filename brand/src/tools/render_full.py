import sys, pathlib
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b=pw.chromium.launch(channel="msedge", headless=True)
    pg=b.new_page(viewport={"width":int(sys.argv[3]),"height":900})
    pg.goto(pathlib.Path(sys.argv[1]).resolve().as_uri()); pg.wait_for_load_state("networkidle"); pg.evaluate("document.fonts.ready"); pg.wait_for_timeout(300)
    pg.screenshot(path=sys.argv[2], full_page=True); print("ok", pg.evaluate("document.body.scrollHeight"))
    b.close()
