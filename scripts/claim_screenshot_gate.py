#!/usr/bin/env python3
"""嚴格審查閘門（Mo 2026-12-22）：宣稱真實截圖的幕，素材必須是官方截圖檔。

旁白/字幕說「畫面這張是…真實截圖」「畫面出官方真實截圖」時，
該幕 assets 條目必須指向官方截圖檔（capture 腳本擷取、檔存在、>20KB、
research_notes 標真實截圖、非 library stock、非自製卡），否則擋交付。
教訓：beginner EP04 v2 tuple 解包順序錯誤，截圖全未配上、stock 冒充。
"""
import json, pathlib, re, sys

OFFICIAL_SHOTS = {
    "levels2.png","bank_bind_help.png","supported_banks.png","deposit_help.png",
    "limits_help.png","trade_page.png","fees_page.png","withdraw_help.png",
    "max_home.png","max_signup.png","app_store.png","google_play.png",
    "identity_help.png","antiscam_help.png",
}
CLAIM_RE = re.compile(r"(畫面這張|畫面出|這張是|這張).{0,30}(真實截圖|官方.{0,12}截圖|截圖可以對照)")

def main(episode_id):
    root = pathlib.Path.cwd()
    assets_path = root / "assets/book_deep_dive" / episode_id / "assets.json"
    if not assets_path.exists():
        print(f"gate skip: no assets.json for {episode_id}"); return 0
    data = json.loads(assets_path.read_text(encoding="utf-8"))
    failures, claims = [], 0
    for i, a in enumerate(data.get("assets", []), 1):
        anchor = a.get("anchor_text") or ""
        if not CLAIM_RE.search(anchor):
            continue
        claims += 1
        f = a.get("file") or ""
        base = pathlib.PurePosixPath(f).name
        problems = []
        if a.get("media_source") == "library" or a.get("library_asset_key"):
            problems.append("stock/library 素材冒充截圖")
        if base not in OFFICIAL_SHOTS:
            problems.append(f"素材檔 {base or '(無)'} 不是官方截圖檔")
        p = root / f
        if base in OFFICIAL_SHOTS and (not p.exists() or p.stat().st_size <= 20000):
            problems.append("官方截圖檔不存在或過小（擷取失敗）")
        if "真實截圖" not in (a.get("research_notes") or ""):
            problems.append("research_notes 未標真實截圖來源")
        if problems:
            failures.append(f"幕{i} 宣稱「{anchor[-40:]}」: {'; '.join(problems)}")
    print(f"claim_screenshot_gate: {claims} 處截圖宣稱, {len(failures)} 處不合格")
    for x in failures:
        print("FAIL", x)
    return 1 if failures else 0

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "beginner_btc_04"))
