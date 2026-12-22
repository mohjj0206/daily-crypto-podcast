#!/usr/bin/env python3
"""Capture REAL screenshots of official announcement / report pages for lesson 8 cases.
No login. Fails loudly per-shot in manifest; never falls back to stock/diagrams."""
import datetime, json, pathlib, shutil, sys
OUT = pathlib.Path("assets/beginner_ep08_raw"); OUT.mkdir(parents=True, exist_ok=True)
TODAY = datetime.date.today().isoformat()
SHOTS = [
    ("case_ftx_cftc.png", "https://www.cftc.gov/PressRoom/PressReleases/8638-22",
     ["loss of over $8 billion", "CFTC Charges"], "CFTC官方公告 FTX客戶存款損失逾80億美元"),
], "SEC官方公告 FTX挪用客戶資金"),
    ("case_atomic_elliptic.png", "https://www.elliptic.co/insights/north-korea-linked-atomic-wallet-heist-tops-100-million//",
     ["more than $100 million", "5,000 crypto"], "Elliptic報告 Atomic Wallet失竊逾1億美元"),
    ("case_ledger_official.png", "https://www.ledger.com/message-ledgers-ceo-data-leak",
     ["272,000", "no link nor impact"], "Ledger官方公告 2020資料外洩"),
    ("case_coolwallet_incident.png", "https://www.coolwallet.io/blogs/blog/important-notice-internal-data-system-access-incident-anti-phishing-reminder",
     ["does not affect your CoolWallet hardware wallet", "unauthorized access"], "CoolWallet官網公告 2026-11-11內部系統未授權存取"),
]
def annotate(path, label):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.open(path).convert("RGB"); banner_h = 56
    canvas = Image.new("RGB", (img.width, img.height + banner_h), (255, 243, 224))
    canvas.paste(img, (0, 0)); draw = ImageDraw.Draw(canvas); font = None
    for cand in ["/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
                 "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"]:
        if pathlib.Path(cand).exists():
            font = ImageFont.truetype(cand, 24); break
    draw.text((16, img.height + 14), f"真實截圖：{label}｜{TODAY} 擷取｜未登入・無個人帳號畫面",
              fill=(120, 53, 15), font=font)
    canvas.save(path)
def main():
    from playwright.sync_api import sync_playwright
    manifest = []
    exe = next((shutil.which(n) for n in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable") if shutil.which(n)), None)
    print("chromium:", exe)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else pw.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1400, "height": 1000}, locale="zh-TW")
        for filename, url, scrolls, label in SHOTS:
            target = OUT / filename
            rec = {"file": filename, "url": url, "label": label, "ok": False}
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(6000)
                body = page.inner_text("body")[:4000]
                rec["title"] = page.title(); rec["final_url"] = page.url
                rec["body_head"] = body[:600].replace("\n", " | ")
                if any(s in body for s in ("Verify you are human", "正在執行安全驗證", "Access Denied")):
                    raise RuntimeError("bot wall")
                for txt in ["Accept all", "Accept", "Got it", "同意", "接受"]:
                    try: page.get_by_text(txt, exact=False).first.click(timeout=700)
                    except Exception: pass
                page.wait_for_timeout(800)
                for txt in scrolls:
                    try:
                        page.get_by_text(txt, exact=False).first.scroll_into_view_if_needed(timeout=3000)
                        page.wait_for_timeout(700); rec["scrolled"] = txt; break
                    except Exception: continue
                page.screenshot(path=str(target))
                if target.stat().st_size <= 20000:
                    raise RuntimeError(f"too small {target.stat().st_size}")
                annotate(target, label)
                rec.update(ok=True, bytes=target.stat().st_size)
                print("OK", filename, rec["bytes"], rec["title"][:60])
            except Exception as e:
                rec["error"] = str(e)[:400]; print("FAIL", filename, rec["error"], file=sys.stderr)
            manifest.append(rec)
        browser.close()
    (OUT / "manifest.json").write_text(json.dumps({"date": TODAY, "shots": manifest}, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = sum(1 for m in manifest if m["ok"]); print(f"shots ok {ok}/{len(manifest)}")
    return 0 if ok >= 1 else 1
if __name__ == "__main__":
    raise SystemExit(main())
