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


# --- 第5堂（OKX）接線（2026-12-22）：官方範例圖宣稱必須對位官方圖檔 ---
EP05_OFFICIAL_DIR = "beginner_ep05/"
EP05_CLAIM_RE = re.compile(r"官方(幫助中心)?範例圖|官方範例|OKX 官方")
FORBIDDEN_PHOTO_RE = re.compile(r"max|referral|invite|qr", re.I)

def main_ep05():
    root = pathlib.Path.cwd()
    script = root / "video_engine_v2/beginner_ep05_script.json"
    if not script.exists():
        print("gate FAIL: beginner_ep05_script.json 不存在"); return 1
    beats = json.loads(script.read_text(encoding="utf-8")).get("beats", [])
    failures, claims = [], 0
    for b in beats:
        text = " ".join(str(b.get(k) or "") for k in ("tts", "display_sub", "title"))
        photo = b.get("photo") or ""
        if photo and FORBIDDEN_PHOTO_RE.search(photo):
            failures.append(f"{b.get('id')} 禁用素材圖上片（MAX/推薦碼/QR）: {photo}")
        # 邀請碼只准數字：code 欄位純英數、不得帶連結/QR/圖片
        code = str(b.get("code") or "")
        if code:
            if not re.fullmatch(r"[A-Za-z0-9]+", code):
                failures.append(f"{b.get('id')} 邀請碼不是純數字串: {code!r}")
            if photo or b.get("qr") or "http" in text:
                failures.append(f"{b.get('id')} 邀請碼幕帶連結/QR/圖片，違反只填數字")
        if not EP05_CLAIM_RE.search(text):
            continue
        # 只有宣稱畫面是官方範例圖的幕才要求 photo；b002 是全片預告句（dual host）
        if b.get("shot_type") not in ("ui_official", "max_ui", "ui_callout"):
            continue
        claims += 1
        problems = []
        if not photo.startswith(EP05_OFFICIAL_DIR):
            problems.append(f"素材 {photo or '(無)'} 不在官方範例圖目錄 {EP05_OFFICIAL_DIR}")
        else:
            p = root / "assets" / photo
            if not p.exists() or p.stat().st_size <= 20000:
                problems.append("官方範例圖檔不存在或過小")
        src = str(b.get("source_url") or "")
        if "okx.com" not in src:
            problems.append(f"source_url 不是 OKX 官方: {src or '(無)'}")
        if problems:
            failures.append(f"{b.get('id')} 宣稱官方範例圖: {'; '.join(problems)}")
    # 說明欄：邀請碼只數字、無邀請連結/QR、無 MAX 推薦圖字樣
    desc_path = root / "video_engine_v2/beginner_ep05_description.txt"
    if desc_path.exists():
        desc = desc_path.read_text(encoding="utf-8")
        if re.search(r"okx\.com/(join|invite|referral)|qr\s*code|掃碼|掃描.*註冊", desc, re.I):
            failures.append("說明欄含邀請連結/QR，違反只填數字")
    print(f"claim_screenshot_gate ep05: {claims} 處官方範例圖宣稱, {len(failures)} 處不合格")
    for x in failures:
        print("FAIL", x)
    return 1 if failures else 0



# --- 第6堂（MAX 提 USDT 到 OKX）接線：實拍畫面宣稱必須對位實拍圖檔 ---
EP06_DIR = "beginner_ep06/"
EP06_CLAIM_RE = re.compile(r"(MAX App|OKX App|Authenticator)實拍畫面（敏感資訊已遮蔽）")

def main_ep06():
    root = pathlib.Path.cwd()
    script = root / "video_engine_v2/beginner_ep06_script.json"
    if not script.exists():
        print("gate FAIL: beginner_ep06_script.json 不存在"); return 1
    beats = json.loads(script.read_text(encoding="utf-8")).get("beats", [])
    failures, claims = [], 0
    photos = [b.get("photo") for b in beats if b.get("photo")]
    if len(photos) != len(set(photos)):
        failures.append("實拍圖重複使用（一幕一圖不重複）")
    for b in beats:
        text = " ".join(str(b.get(k) or "") for k in ("tts", "display_sub", "title", "source_label"))
        if "官方範例圖" in text:
            failures.append(f"{b.get('id')} ep06 不得宣稱官方範例圖，須用實拍畫面宣稱")
        if "下一堂" in text:
            failures.append(f"{b.get('id')} 禁止預告下一堂")
        photo = b.get("photo") or ""
        if b.get("shot_type") == "ui_callout":
            claims += 1
            if not EP06_CLAIM_RE.search(text):
                failures.append(f"{b.get('id')} ui_callout 缺實拍畫面（敏感資訊已遮蔽）宣稱")
            if not photo.startswith(EP06_DIR):
                failures.append(f"{b.get('id')} 素材 {photo or '(無)'} 不在實拍圖目錄 {EP06_DIR}")
            else:
                p = root / "assets" / photo
                if not p.exists() or p.stat().st_size <= 20000:
                    failures.append(f"{b.get('id')} 實拍圖檔不存在或過小（須 >20KB）")
        elif EP06_CLAIM_RE.search(str(b.get("tts") or "")) and "畫面這張" in str(b.get("tts") or ""):
            failures.append(f"{b.get('id')} 宣稱畫面實拍但 shot_type 不是 ui_callout")
    desc_path = root / "video_engine_v2/beginner_ep06_description.txt"
    if desc_path.exists():
        desc = desc_path.read_text(encoding="utf-8")
        if "官方範例圖" in desc:
            failures.append("說明欄不得宣稱官方範例圖")
        if "下一堂" in desc:
            failures.append("說明欄禁止預告下一堂")
    print(f"claim_screenshot_gate ep06: {claims} 處實拍畫面宣稱, {len(failures)} 處不合格")
    for x in failures:
        print("FAIL", x)
    return 1 if failures else 0


# --- 第7堂（OKX 現貨買 BTC）接線：官方真實截圖宣稱必須對位官方圖檔 ---
EP07_DIR = "beginner_ep07/"
EP07_CLAIM_RE = re.compile(r"OKX 官方(頁面|幫助中心)(真實截圖|範例圖)")

def main_ep07():
    root = pathlib.Path.cwd()
    script = root / "video_engine_v2/beginner_ep07_script.json"
    if not script.exists():
        print("gate FAIL: beginner_ep07_script.json 不存在"); return 1
    beats = json.loads(script.read_text(encoding="utf-8")).get("beats", [])
    failures, claims = [], 0
    photos = [b.get("photo") for b in beats if b.get("photo")]
    if len(photos) != len(set(photos)):
        failures.append("官方圖重複使用（一幕一圖不重複）")
    for b in beats:
        text = " ".join(str(b.get(k) or "") for k in ("tts", "display_sub", "title", "source_label"))
        if "下一堂" in text:
            failures.append(f"{b.get('id')} 禁止預告下一堂")
        if "實拍" in text:
            failures.append(f"{b.get('id')} ep07 不得宣稱實拍（Mo 未提供圖，須用官方真實截圖宣稱）")
        photo = b.get("photo") or ""
        if b.get("shot_type") == "ui_callout":
            claims += 1
            if not EP07_CLAIM_RE.search(text):
                failures.append(f"{b.get('id')} ui_callout 缺 OKX 官方真實截圖/範例圖宣稱")
            if not photo.startswith(EP07_DIR):
                failures.append(f"{b.get('id')} 素材 {photo or '(無)'} 不在官方圖目錄 {EP07_DIR}")
            else:
                p = root / "assets" / photo
                if not p.exists() or p.stat().st_size <= 20000:
                    failures.append(f"{b.get('id')} 官方圖檔不存在或過小（須 >20KB）")
            src = str(b.get("source_url") or "")
            if "okx.com" not in src:
                failures.append(f"{b.get('id')} source_url 不是 OKX 官方: {src or '(無)'}")
            cb = b.get("callout_box")
            if not cb or len(cb) != 4 or (cb[2]-cb[0])*(cb[3]-cb[1]) >= 0.85:
                failures.append(f"{b.get('id')} 紅框缺失或框住整圖（須對位）")
        elif EP07_CLAIM_RE.search(str(b.get("tts") or "")) and "畫面這張" in str(b.get("tts") or ""):
            failures.append(f"{b.get('id')} 宣稱畫面官方截圖但 shot_type 不是 ui_callout")
    desc_path = root / "video_engine_v2/beginner_ep07_description.txt"
    if desc_path.exists():
        desc = desc_path.read_text(encoding="utf-8")
        if "下一堂" in desc:
            failures.append("說明欄禁止預告下一堂")
        if "實拍" in desc:
            failures.append("說明欄不得宣稱實拍")
    print(f"claim_screenshot_gate ep07: {claims} 處官方真實截圖宣稱, {len(failures)} 處不合格")
    for x in failures:
        print("FAIL", x)
    return 1 if failures else 0



# --- 第8堂（CoolWallet 冷錢包設定）接線：官方圖/實拍宣稱必須對位 ---
EP08_DIR = "beginner_ep08/"
EP08_OFFICIAL_RE = re.compile(r"(CoolWallet 官方(產品圖|幫助中心範例圖|包裝內含圖)|CoolWallet 官網(頁面截圖|公告截圖)|CFTC 官方公告截圖|Elliptic 報告截圖|Ledger 官方公告截圖|BIP39 數字對照表)")
EP08_REAL_RE = re.compile(r"實拍畫面")

def main_ep08():
    root = pathlib.Path.cwd()
    script = root / "video_engine_v2/beginner_ep08_script.json"
    if not script.exists():
        print("gate FAIL: beginner_ep08_script.json 不存在"); return 1
    data = json.loads(script.read_text(encoding="utf-8"))
    beats = data.get("beats", [])
    failures, claims = [], 0
    photos = [b.get("photo") for b in beats if b.get("photo")]
    if len(photos) != len(set(photos)):
        failures.append("圖檔重複使用（一幕一圖不重複）")
    full_text = json.dumps(data, ensure_ascii=False)
    for kw in ("0 被駭紀錄", "不保證永遠安全", "不是推薦", "二零二六年十一月十一日", "未授權存取", "熱錢包", "交易所錢包", "FTX", "Atomic", "Ledger", "BIP39", "賺幣", "沒有原生質押", "截圖當下"):
        if kw not in full_text:
            failures.append(f"劇本缺必要交代：{kw}")
    for bad in ("下一堂", "至今尚未有被盜紀錄", "從未發生資安事件", "從未有資安事件", "敏感資訊已遮蔽", "重要資訊已遮蔽", "實拍已遮蔽", "餘額已遮蔽"):
        if bad in full_text:
            failures.append(f"劇本含禁用宣稱：{bad}")
    for b in beats:
        text = " ".join(str(b.get(k) or "") for k in ("tts", "display_sub", "title", "source_label"))
        photo = b.get("photo") or ""
        if b.get("shot_type") == "ui_callout":
            claims += 1
            is_real = bool(EP08_REAL_RE.search(text))
            is_official = bool(EP08_OFFICIAL_RE.search(text))
            if is_real == is_official:
                failures.append(f"{b.get('id')} ui_callout 宣稱須恰為官方圖或實拍其一")
            if not photo.startswith(EP08_DIR):
                failures.append(f"{b.get('id')} 素材 {photo or '(無)'} 不在圖目錄 {EP08_DIR}")
            else:
                p = root / "assets" / photo
                if not p.exists() or p.stat().st_size <= 20000:
                    failures.append(f"{b.get('id')} 圖檔不存在或過小（須 >20KB）")
            if is_official and not any(d in str(b.get("source_url") or "") for d in ("coolwallet.io", "cftc.gov", "elliptic.co", "ledger.com")):
                failures.append(f"{b.get('id')} source_url 不是案例/官方來源")
            if is_real and "masked" not in photo:
                failures.append(f"{b.get('id')} 實拍圖檔名須含 masked（只准遮蔽版）: {photo}")
            cb = b.get("callout_box")
            if not cb or len(cb) != 4 or (cb[2]-cb[0])*(cb[3]-cb[1]) >= 0.85:
                failures.append(f"{b.get('id')} 紅框缺失或框住整圖（須對位）")
        elif "畫面這張" in str(b.get("tts") or "") and (EP08_OFFICIAL_RE.search(text) or EP08_REAL_RE.search(text)):
            failures.append(f"{b.get('id')} 宣稱畫面官方圖/實拍但 shot_type 不是 ui_callout")
    desc_path = root / "video_engine_v2/beginner_ep08_description.txt"
    if desc_path.exists():
        desc = desc_path.read_text(encoding="utf-8")
        for kw in ("0 被駭紀錄", "2026-11-11", "不是推薦"):
            if kw not in desc:
                failures.append(f"說明欄缺必要交代：{kw}")
        if "下一堂" in desc or "至今尚未有被盜紀錄" in desc or "已遮蔽" in desc:
            failures.append("說明欄含禁用宣稱")
    print(f"claim_screenshot_gate ep08: {claims} 處官方圖/實拍宣稱, {len(failures)} 處不合格")
    for x in failures:
        print("FAIL", x)
    return 1 if failures else 0

# --- 第9堂（BTC 轉入冷錢包）接線：官方範例圖/實拍/瀏覽器宣稱必須對位 ---
EP09_DIR = "beginner_ep09/"
EP09_OFFICIAL_RE = re.compile(r"(OKX 官方幫助中心範例圖|CoolWallet 官方幫助中心範例圖|區塊瀏覽器真實截圖|區塊瀏覽器 mempool\.space 真實截圖)")
EP09_REAL_RE = re.compile(r"實拍畫面")

def main_ep09():
    root = pathlib.Path.cwd()
    script = root / "video_engine_v2/beginner_ep09_script.json"
    if not script.exists():
        print("gate FAIL: beginner_ep09_script.json 不存在"); return 1
    data = json.loads(script.read_text(encoding="utf-8"))
    beats = data.get("beats", [])
    failures, claims = [], 0
    photos = [b.get("photo") for b in beats if b.get("photo")]
    if len(photos) != len(set(photos)):
        failures.append("圖檔重複使用（一幕一圖不重複）")
    full_text = json.dumps(data, ensure_ascii=False)
    for kw in ("不是推薦", "比特幣主網", "bc1p", "小額測試", "TXID", "前四碼", "剪貼簿", "以你按下確認前頁面顯示為準", "2026-12-23", "不可逆" if "不可逆" in full_text else "沒有撤回鍵"):
        if kw not in full_text:
            failures.append(f"劇本缺必要交代：{kw}")
    for bad in ("下一堂", "敏感資訊已遮蔽", "重要資訊已遮蔽", "已遮蔽"):
        if bad in full_text:
            failures.append(f"劇本含禁用宣稱：{bad}")
    if full_text.count("訂閱") < 3:
        failures.append("訂閱 CTA 少於 3 處")
    for b in beats:
        text = " ".join(str(b.get(k) or "") for k in ("tts", "display_sub", "title", "source_label"))
        photo = b.get("photo") or ""
        if b.get("shot_type") == "ui_callout":
            claims += 1
            is_real = bool(EP09_REAL_RE.search(text))
            is_official = bool(EP09_OFFICIAL_RE.search(text))
            if is_real == is_official:
                failures.append(f"{b.get('id')} ui_callout 宣稱須恰為官方圖或實拍其一")
            if not photo.startswith(EP09_DIR):
                failures.append(f"{b.get('id')} 素材 {photo or '(無)'} 不在圖目錄 {EP09_DIR}")
            else:
                p = root / "assets" / photo
                if not p.exists() or p.stat().st_size <= 20000:
                    failures.append(f"{b.get('id')} 圖檔不存在或過小（須 >20KB）")
            if is_official and not any(d in str(b.get("source_url") or "") for d in ("okx.com", "coolwallet.io", "mempool.space")):
                failures.append(f"{b.get('id')} source_url 不是官方來源")
            if is_real and "masked" not in photo:
                failures.append(f"{b.get('id')} 實拍圖檔名須含 masked（只准遮蔽版）: {photo}")
            cb = b.get("callout_box")
            if not cb or len(cb) != 4 or (cb[2]-cb[0])*(cb[3]-cb[1]) >= 0.85:
                failures.append(f"{b.get('id')} 紅框缺失或框住整圖（須對位）")
        elif "畫面這張" in str(b.get("tts") or "") and (EP09_OFFICIAL_RE.search(text) or EP09_REAL_RE.search(text)):
            failures.append(f"{b.get('id')} 宣稱畫面官方圖/實拍但 shot_type 不是 ui_callout")
    desc_path = root / "video_engine_v2/beginner_ep09_description.txt"
    if desc_path.exists():
        desc = desc_path.read_text(encoding="utf-8")
        for kw in ("不是推薦", "2026-12-23", "比特幣主網"):
            if kw not in desc:
                failures.append(f"說明欄缺必要交代：{kw}")
        if "下一堂" in desc or "已遮蔽" in desc:
            failures.append("說明欄含禁用宣稱")
    print(f"claim_screenshot_gate ep09: {claims} 處官方圖/實拍宣稱, {len(failures)} 處不合格")
    for x in failures:
        print("FAIL", x)
    return 1 if failures else 0


# --- 第10堂（長期持有/賺幣/防詐）接線：官方截圖/示意圖宣稱必須對位 ---
EP10_DIR = "beginner_ep10/"
EP10_OFFICIAL_RE = re.compile(r"(CoolWallet 官方(頁面截圖|說明截圖|示意圖)|ethereum\.org 官方頁面截圖|財政部官方頁面截圖|165 官方頁面截圖)")

def main_ep10():
    root = pathlib.Path.cwd()
    script = root / "video_engine_v2/beginner_ep10_script.json"
    if not script.exists():
        print("gate FAIL: beginner_ep10_script.json 不存在"); return 1
    data = json.loads(script.read_text(encoding="utf-8"))
    beats = data.get("beats", [])
    failures, claims = [], 0
    photos = [b.get("photo") for b in beats if b.get("photo")]
    if len(photos) != len(set(photos)):
        failures.append("圖檔重複使用（一幕一圖不重複）")
    full_text = json.dumps(data, ensure_ascii=False)
    for kw in ("不是推薦", "私鑰在手", "不等於資產沒離開", "0.1", "Kiln", "32", "2.64", "會變動", "非保證",
               "官方沒有公開", "約三十天", "全部解除", "slashing", "沒有原生質押", "LBTC", "Lombard",
               "covered call", "七到十天", "財產交易所得", "官方沒有專門講法", "一六五", "2026-12-23"):
        if kw not in full_text:
            failures.append(f"劇本缺必要交代：{kw}")
    for bad in ("下一堂", "敏感資訊已遮蔽", "重要資訊已遮蔽", "已遮蔽", "3.60", "保證收益的質押教學，一律"):
        # 「保證收益…一律先當詐騙」是防詐宣稱，允許；只擋把保證收益當賣點的寫法
        if bad == "保證收益的質押教學，一律":
            continue
        if bad in full_text:
            failures.append(f"劇本含禁用宣稱：{bad}")
    if full_text.count("訂閱") < 3:
        failures.append("訂閱 CTA 少於 3 處")
    for b in beats:
        text = " ".join(str(b.get(k) or "") for k in ("tts", "display_sub", "title", "source_label"))
        photo = b.get("photo") or ""
        if b.get("shot_type") == "ui_callout":
            claims += 1
            if not EP10_OFFICIAL_RE.search(text):
                failures.append(f"{b.get('id')} ui_callout 缺官方截圖/示意圖宣稱")
            if "實拍" in text:
                failures.append(f"{b.get('id')} ep10 不得宣稱實拍")
            if not photo.startswith(EP10_DIR):
                failures.append(f"{b.get('id')} 素材 {photo or '(無)'} 不在官方圖目錄 {EP10_DIR}")
            else:
                p = root / "assets" / photo
                if not p.exists() or p.stat().st_size <= 20000:
                    failures.append(f"{b.get('id')} 官方圖檔不存在或過小（須 >20KB）")
            src = str(b.get("source_url") or "")
            if not any(d in src for d in ("coolwallet.io", "ethereum.org", "mof.gov.tw", "165.npa.gov.tw")):
                failures.append(f"{b.get('id')} source_url 不是官方來源: {src or '(無)'}")
            cb = b.get("callout_box")
            if not cb or len(cb) != 4 or (cb[2]-cb[0])*(cb[3]-cb[1]) >= 0.85:
                failures.append(f"{b.get('id')} 紅框缺失或框住整圖（須對位）")
        elif "畫面這張" in str(b.get("tts") or "") and EP10_OFFICIAL_RE.search(text):
            failures.append(f"{b.get('id')} 宣稱畫面官方截圖但 shot_type 不是 ui_callout")
    desc_path = root / "video_engine_v2/beginner_ep10_description.txt"
    if desc_path.exists():
        desc = desc_path.read_text(encoding="utf-8")
        for kw in ("不是推薦", "2026-12-23", "無原生質押", "2.64"):
            if kw not in desc:
                failures.append(f"說明欄缺必要交代：{kw}")
        if "下一堂" in desc or "已遮蔽" in desc or "3.60" in desc:
            failures.append("說明欄含禁用宣稱")
    print(f"claim_screenshot_gate ep10: {claims} 處官方截圖宣稱, {len(failures)} 處不合格")
    for x in failures:
        print("FAIL", x)
    return 1 if failures else 0


if __name__ == "__main__":
    _ep = sys.argv[1] if len(sys.argv) > 1 else "beginner_btc_04"
    if _ep in ("beginner_btc_10", "ep10", "EP110"):
        raise SystemExit(main_ep10())
    if _ep in ("beginner_btc_09", "ep09", "EP109"):
        raise SystemExit(main_ep09())
    if _ep in ("beginner_btc_08", "ep08", "EP108"):
        raise SystemExit(main_ep08())
    if _ep in ("beginner_btc_07", "ep07", "EP107"):
        raise SystemExit(main_ep07())
    if _ep in ("beginner_btc_06", "ep06", "EP106"):
        raise SystemExit(main_ep06())
    raise SystemExit(main_ep05() if _ep in ("beginner_btc_05", "ep05", "EP105") else main(_ep))
