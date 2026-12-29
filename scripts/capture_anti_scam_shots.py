"""Capture real page screenshots for anti-scam episode shots with page_url.
CI only. Never installs the malicious packages; only renders public pages."""
import json, os
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parent.parent
EP_DIR = ROOT / os.environ.get("ANTI_SCAM_EP_DIR", "assets/anti_scam/fake_bitget_wallet_2026-12-29")
ep = json.loads((EP_DIR / "episode.json").read_text("utf-8"))
out = EP_DIR / "shots"; out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page(viewport={"width": 1280, "height": 1600})
    for key, shot in ep["shots"].items():
        url = shot.get("page_url")
        if not url:
            continue
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4000)
        page.screenshot(path=str(out / shot["file"]), type="jpeg", quality=88)
        print("captured", key, url, (out / shot["file"]).stat().st_size)
    browser.close()
