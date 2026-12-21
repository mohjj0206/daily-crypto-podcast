#!/usr/bin/env python3
"""Capture REAL screenshots of MAX official public pages for beginner lesson 3.

No login, no personal account. Pages: MAX homepage, MAX signup page,
MAX official help-center articles. Each image gets a bottom source banner
stating it is a real screenshot with source URL and capture date.
Fails loudly if a page cannot be captured (never falls back to diagrams).
"""
import datetime
import pathlib
import shutil
import sys

OUT = pathlib.Path("assets/book_deep_dive/beginner_btc_03")
TODAY = datetime.date.today().isoformat()

# 幫助中心優先用 maicoin2.freshdesk.com/zh-TW（舊版曾成功擷取）；
# support.maicoin.com 在 GitHub Actions 上全數 bot wall（test run 50836713404），僅作 fallback。
HELP_IDENTITY = "https://maicoin2.freshdesk.com/zh-TW/support/solutions/articles/32000017799-max-%E5%80%8B%E4%BA%BA%E6%88%B6%E5%AF%A6%E5%90%8D%E5%AF%A9%E6%A0%B8%E9%A0%85%E7%9B%AE"
HELP_IDENTITY_FALLBACK = "https://support.maicoin.com/en/support/solutions/articles/32000017799"
HELP_SIGNUP_ZH = "https://maicoin2.freshdesk.com/zh-TW/support/solutions/articles/32000024419"
HELP_SIGNUP_EN = "https://support.maicoin.com/en/support/solutions/articles/32000024419"
HELP_ANTISCAM = "https://maicoin2.freshdesk.com/zh-TW/support/solutions/articles/32000035459-2024-12-23-%E3%80%90%E9%87%8D%E8%A6%88%E5%AE%89%E5%85%A8%E6%8F%90%E9%86%92%E3%80%91-%E9%98%B2%E7%AF%84%E5%81%88%E5%86%92%E7%B6%B2%E7%AB%99%E8%A9%90%E9%A8%99%E5%85%AC%E5%91%8A"
HELP_ANTISCAM_FALLBACK = "https://support.maicoin.com/en/support/solutions/articles/32000036865--important-security-alert-beware-of-phishing-emails-and-text-messages-impersonating-official-channel"

# fallback 順序：freshdesk 先、support 後
FALLBACKS = {
    HELP_IDENTITY: HELP_IDENTITY_FALLBACK,
    HELP_SIGNUP_ZH: HELP_SIGNUP_EN,
    HELP_ANTISCAM: HELP_ANTISCAM_FALLBACK,
}

# filename, url, scroll-to-text candidates, highlight-text candidates, source label
SHOTS = [
    ("practice_step1_official_site.png", "https://apps.apple.com/tw/app/max-%E8%99%9B%E6%93%AC%E8%B2%A8%E5%B9%A3%E4%BA%A4%E6%98%93%E6%89%80/id1370837255", ["MODERNITY FINANCIAL", "現代財富科技"], ["MODERNITY FINANCIAL", "現代財富科技", "MAX"], "App Store官方MAX App頁（開發者現代財富科技）"),
    ("practice_step2_help_center.png", HELP_SIGNUP_ZH, ["註冊", "sign up", "Sign up"], ["MAX"], "MAX官方幫助中心「註冊教學」"),
    ("practice_step3_checklist.png", HELP_IDENTITY, ["申請資格", "Eligibility", "18 or older"], ["18", "身分證"], "MAX官方幫助中心「個人戶實名審核項目」"),
    ("practice_step4_docs.png", HELP_SIGNUP_ZH, ["身分證正面", "Front of National ID", "National ID"], ["身分證", "National ID"], "MAX官方幫助中心「註冊教學」"),
    ("max_verify.png", "https://play.google.com/store/apps/details?id=com.maicoin.max&hl=zh_TW", ["現代財富科技"], ["現代財富科技"], "Google Play官方MAX App頁開發者資訊（現代財富科技股份有限公司）"),
    ("docs_checklist.png", HELP_IDENTITY, ["第二證件", "Secondary", "second document", "passport"], ["第二證件", "健保卡"], "MAX官方幫助中心「個人戶實名審核項目」"),
    ("levels.png", HELP_IDENTITY, ["等級", "Level 1", "Lv.1"], ["等級 2", "等級2", "Level 2", "等級 1", "Level 1"], "MAX官方幫助中心「個人戶實名審核項目」"),
    ("timeline_wait.png", HELP_IDENTITY, ["3 至 5", "3 to 5", "3-5", "business days"], ["工作天", "business days"], "MAX官方幫助中心「個人戶實名審核項目」"),
    ("reject_reasons.png", HELP_SIGNUP_ZH, ["手持", "Selfie", "selfie"], ["手持", "Selfie", "selfie"], "MAX官方幫助中心「註冊教學」"),
    ("antiscam.png", HELP_ANTISCAM, ["詐騙", "客服", "NEVER", "password"], ["詐騙", "客服", "password"], "MAX官方幫助中心防詐公告"),
]


def annotate(path: pathlib.Path, label: str, url: str) -> None:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.open(path).convert("RGB")
    banner_h = 72
    canvas = Image.new("RGB", (img.width, img.height + banner_h), (255, 243, 224))
    canvas.paste(img, (0, 0))
    draw = ImageDraw.Draw(canvas)
    text = f"真實截圖：{label}｜{TODAY} 擷取｜無個人帳號畫面"
    font = None
    for cand in [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ]:
        if pathlib.Path(cand).exists():
            # 橫幅文字縮字級到完整落在圖寬內，不截斷右端
            # （2026-12-22 test 自檢：Google Play 橫幅「無個」被裁）。
            size = 28
            font = ImageFont.truetype(cand, size)
            while size > 14 and draw.textbbox((0, 0), text, font=font)[2] > img.width - 36:
                size -= 1
                font = ImageFont.truetype(cand, size)
            break
    draw.text((18, img.height + (banner_h - 28) // 2), text, fill=(120, 53, 15), font=font)
    canvas.save(path)


def main() -> int:
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    failures = []
    with sync_playwright() as pw:
        exe = next((shutil.which(n) for n in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable") if shutil.which(n)), None)
        print(f"chromium executable: {exe}")
        browser = pw.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else pw.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1280, "height": 900}, locale="zh-TW")
        for filename, url, scroll_texts, highlight_texts, label in SHOTS:
            target = OUT / filename
            ok = False
            urls = [url]
            if url in FALLBACKS:
                urls.append(FALLBACKS[url])
            for attempt_url in urls:
                try:
                    page.goto(attempt_url, wait_until="domcontentloaded", timeout=45000)
                    page.wait_for_timeout(3500)
                    body_text = page.inner_text("body")[:2000]
                    if "正在執行安全驗證" in body_text or "Verify you are human" in body_text:
                        raise RuntimeError("bot wall page, not real content")
                    for txt in ["接受", "同意", "Accept", "Got it"]:
                        try:
                            page.get_by_text(txt, exact=False).first.click(timeout=800)
                        except Exception:
                            pass
                    for txt in scroll_texts:
                        try:
                            page.get_by_text(txt, exact=False).first.scroll_into_view_if_needed(timeout=3000)
                            page.wait_for_timeout(600)
                            break
                        except Exception:
                            continue
                    for txt in highlight_texts:
                        try:
                            loc = page.get_by_text(txt, exact=False).first
                            loc.evaluate(
                                "el => { el.style.outline = '4px solid #dc2626'; el.style.outlineOffset = '3px'; }"
                            )
                            break
                        except Exception:
                            continue
                    page.screenshot(path=str(target))
                    if target.stat().st_size > 20000:
                        annotate(target, label, attempt_url)
                        print(f"OK {filename} <- {attempt_url} ({target.stat().st_size} bytes)")
                        ok = True
                        break
                except Exception as exc:  # noqa: BLE001
                    print(f"FAIL {filename} {attempt_url}: {exc}", file=sys.stderr)
            if not ok:
                failures.append(filename)
        browser.close()
    if failures:
        print(f"SCREENSHOT CAPTURE FAILED: {failures}", file=sys.stderr)
        return 1
    print("All real official screenshots captured.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
