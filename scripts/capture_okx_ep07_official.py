#!/usr/bin/env python3
"""Capture REAL screenshots of OKX official public pages for beginner lesson 7.
No login, no personal account, no order placed. Also downloads official
help-center example images (CDN originals) with a manifest.
Fails loudly per-shot in manifest; never falls back to diagrams.
"""
import datetime, hashlib, json, pathlib, re, shutil, sys, urllib.request

OUT = pathlib.Path("assets/beginner_ep07_raw")
OUT.mkdir(parents=True, exist_ok=True)
TODAY = datetime.date.today().isoformat()

# filename, url, scroll-to texts, click texts (public UI only), label
SHOTS = [
    ("shot_trade_spot_btc.png", "https://www.okx.com/zh-hant/trade-spot/btc-usdt", [], [], "OKX官網 BTC/USDT 現貨交易頁"),
    ("shot_trade_spot_btc_market.png", "https://www.okx.com/zh-hant/trade-spot/btc-usdt", [], ["市價", "Market"], "OKX官網 BTC/USDT 現貨頁切市價"),
    ("shot_fees.png", "https://www.okx.com/zh-hant/fees", [], [], "OKX官網交易手續費頁"),
    ("shot_fees_spot.png", "https://www.okx.com/zh-hant/fees", ["現貨", "普通用戶", "0.0800%"], [], "OKX官網手續費頁現貨費率"),
    ("shot_help_spot.png", "https://www.okx.com/zh-hant/help/cryptocurrency-trading-app-web", [], [], "OKX官方幫助中心現貨交易教學"),
    ("shot_help_spot_buy.png", "https://www.okx.com/zh-hant/help/cryptocurrency-trading-app-web", ["如何買入", "買入加密貨幣", "How do I buy"], [], "OKX官方幫助中心買入步驟"),
    ("shot_help_beginner.png", "https://www.okx.com/zh-hant/help/okx-beginners-guide", ["開始交易", "Start trading"], [], "OKX官方幫助中心新手指南開始交易"),
    ("shot_help_order_types.png", "https://www.okx.com/zh-hant/help/x-basic-order-types", [], [], "OKX官方幫助中心基本委託類型"),
    ("shot_help_limit.png", "https://www.okx.com/zh-hant/help/what-a-limit-order", [], [], "OKX官方幫助中心限價單說明"),
    ("shot_markets_spot.png", "https://www.okx.com/zh-hant/markets/spot-list", [], [], "OKX官網現貨市場列表"),
]

HELP_PAGES = [
    ("beginner-guide", "https://www.okx.com/help/okx-beginners-guide"),
    ("beginner-guide-zh", "https://www.okx.com/zh-hant/help/okx-beginners-guide"),
    ("spot-trading", "https://www.okx.com/help/cryptocurrency-trading-app-web"),
    ("spot-trading-zh", "https://www.okx.com/zh-hant/help/cryptocurrency-trading-app-web"),
    ("fee-faq", "https://www.okx.com/en-gb/help/trading-fee-rules-faq"),
    ("order-types", "https://www.okx.com/help/x-basic-order-types"),
]

def annotate(path, label):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.open(path).convert("RGB")
    banner_h = 56
    canvas = Image.new("RGB", (img.width, img.height + banner_h), (255, 243, 224))
    canvas.paste(img, (0, 0))
    draw = ImageDraw.Draw(canvas)
    font = None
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
        page = browser.new_page(viewport={"width": 1600, "height": 1000}, locale="zh-TW")
        for filename, url, scrolls, clicks, label in SHOTS:
            target = OUT / filename
            rec = {"file": filename, "url": url, "label": label, "ok": False}
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(6000)
                body = page.inner_text("body")[:3000]
                rec["title"] = page.title(); rec["final_url"] = page.url
                rec["body_head"] = body[:600].replace("\n", " | ")
                if any(s in body for s in ("Verify you are human", "正在執行安全驗證", "Access Denied")):
                    raise RuntimeError("bot wall")
                for txt in ["接受所有", "接受", "同意", "Accept all", "Accept", "Got it", "我知道了"]:
                    try: page.get_by_text(txt, exact=False).first.click(timeout=700)
                    except Exception: pass
                page.wait_for_timeout(800)
                for txt in clicks:
                    try:
                        page.get_by_text(txt, exact=True).first.click(timeout=2500)
                        page.wait_for_timeout(1500); rec["clicked"] = txt; break
                    except Exception as e:
                        rec.setdefault("click_fail", []).append(f"{txt}:{str(e)[:120]}")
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
        # official help-center example images: extract img srcs
        img_recs = []
        for slug, url in HELP_PAGES:
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(4000)
                imgs = page.evaluate("""() => Array.from(document.images).map(i => ({src: i.currentSrc || i.src, alt: i.alt || '', w: i.naturalWidth, h: i.naturalHeight}))""")
                print(slug, "imgs", len(imgs))
                for i, im in enumerate(imgs):
                    src = im.get("src") or ""
                    if "okx.com/cdn" not in src and "contentful" not in src:
                        continue
                    if (im.get("w") or 0) < 200:
                        continue
                    ext = ".png" if ".png" in src else (".jpeg" if (".jpg" in src or ".jpeg" in src) else ".png")
                    fn = f"helpimg_{slug}_{i:02d}{ext}"
                    try:
                        req = urllib.request.Request(src, headers={"User-Agent": "Mozilla/5.0"})
                        data = urllib.request.urlopen(req, timeout=30).read()
                        if len(data) <= 20000:
                            continue
                        (OUT / fn).write_bytes(data)
                        img_recs.append({"file": fn, "page": slug, "page_url": url, "asset_url": src,
                                         "alt": im.get("alt"), "w": im.get("w"), "h": im.get("h"),
                                         "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()[:16]})
                        print("IMG OK", fn, len(data), im.get("alt", "")[:60])
                    except Exception as e:
                        print("IMG FAIL", fn, str(e)[:150], file=sys.stderr)
            except Exception as e:
                print("PAGE FAIL", slug, str(e)[:200], file=sys.stderr)
        browser.close()
    (OUT / "manifest.json").write_text(json.dumps({"date": TODAY, "shots": manifest, "help_images": img_recs},
                                                  ensure_ascii=False, indent=2), encoding="utf-8")
    ok = sum(1 for m in manifest if m["ok"])
    print(f"shots ok {ok}/{len(manifest)}, help images {len(img_recs)}")
    return 0 if ok >= 4 else 1

if __name__ == "__main__":
    raise SystemExit(main())
