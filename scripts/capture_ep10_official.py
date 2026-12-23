#!/usr/bin/env python3
"""Capture REAL official pages for lesson 10 (CoolWallet Earn/ETH/BTC staking,
ethereum.org staking/pools/scams, MOF tax note, 165, Kiln).
No login. Also downloads <img> example images embedded in pages.
Fails loudly per-shot in manifest; never falls back to stock/diagrams."""
import datetime, json, pathlib, shutil, sys, urllib.request
OUT = pathlib.Path("assets/beginner_ep10_raw"); OUT.mkdir(parents=True, exist_ok=True)
TODAY = datetime.date.today().isoformat()
PAGES = [
    ("cw_earn", "https://www.coolwallet.io/pages/staking"),
    ("cw_eth", "https://www.coolwallet.io/zh/blogs/blog/eth-staking"),
    ("eth_staking", "https://ethereum.org/staking/"),
    ("eth_pools", "https://ethereum.org/staking/pools/"),
    ("cw_btc", "https://www.coolwallet.io/zh/blogs/blog/btc-staking"),
    ("mof_tax", "https://www.mof.gov.tw/singlehtml/384fb3077bb349ea973e7fc6f13b6974?cntId=8a1a083b299e49828ecb86da6463b2e0"),
    ("eth_scams", "https://ethereum.org/security/scams/"),
    ("cw_blog", "https://www.coolwallet.io/zh/blogs/blog"),
    ("tw165", "https://165.npa.gov.tw/"),
    ("kiln_pool", "https://www.kiln.fi/post/introducing-kilns-ethereum-staking-pool"),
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
    draw.text((16, img.height + 14), f"真實截圖：{label}｜{TODAY} 擷取｜未登入・官方頁面",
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
        for name, url in PAGES:
            rec = {"name": name, "url": url, "ok": False, "shots": [], "imgs": []}
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(7000)
                body = page.inner_text("body")
                rec["title"] = page.title(); rec["final_url"] = page.url
                rec["body_head"] = body[:900].replace("\n", " | ")
                if any(s in body for s in ("Verify you are human", "正在執行安全驗證", "Access Denied", "Just a moment")):
                    raise RuntimeError("bot wall")
                for txt in ["Accept all", "Accept", "Got it", "同意", "接受", "關閉"]:
                    try: page.get_by_text(txt, exact=False).first.click(timeout=600)
                    except Exception: pass
                page.wait_for_timeout(800)
                height = page.evaluate("document.body.scrollHeight")
                rec["scroll_height"] = height
                positions = [0]
                y = 900
                while y < min(height, 16000) and len(positions) < 18:
                    positions.append(y); y += 900
                for i, pos in enumerate(positions):
                    page.evaluate(f"window.scrollTo(0,{pos})")
                    page.wait_for_timeout(900)
                    fn = f"{name}_{i}.png"; target = OUT / fn
                    page.screenshot(path=str(target))
                    if target.stat().st_size > 20000:
                        annotate(target, f"{name} 官方頁面")
                        rec["shots"].append({"file": fn, "scroll": pos, "bytes": target.stat().st_size})
                srcs = page.evaluate("""() => Array.from(document.images).map(i=>({src:i.currentSrc||i.src,w:i.naturalWidth,h:i.naturalHeight}))""")
                seen = set()
                for j, im in enumerate(srcs):
                    src = im.get("src") or ""
                    if not src.startswith("http") or src in seen: continue
                    seen.add(src)
                    if (im.get("w") or 0) < 200 or (im.get("h") or 0) < 150: continue
                    ext = ".png" if ".png" in src.lower() else ".jpg"
                    fn = f"{name}_img{j}{ext}"; target = OUT / fn
                    try:
                        req = urllib.request.Request(src, headers={"User-Agent": "Mozilla/5.0"})
                        data = urllib.request.urlopen(req, timeout=30).read()
                        if len(data) > 15000:
                            target.write_bytes(data)
                            rec["imgs"].append({"file": fn, "src": src[:300], "w": im.get("w"), "h": im.get("h"), "bytes": len(data)})
                    except Exception as e:
                        rec["imgs"].append({"file": fn, "src": src[:300], "error": str(e)[:200]})
                rec["ok"] = bool(rec["shots"])
                print("OK", name, rec["title"][:60], "shots", len(rec["shots"]), "imgs", len(rec["imgs"]))
            except Exception as e:
                rec["error"] = str(e)[:400]; print("FAIL", name, rec["error"], file=sys.stderr)
            manifest.append(rec)
        browser.close()
    (OUT / "manifest.json").write_text(json.dumps({"date": TODAY, "pages": manifest}, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = sum(1 for m in manifest if m["ok"]); print(f"pages ok {ok}/{len(manifest)}")
    return 0 if ok >= 6 else 1
if __name__ == "__main__":
    raise SystemExit(main())
