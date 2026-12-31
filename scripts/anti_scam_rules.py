"""防詐騙宣導系列程式閘門（Mo 2026-12-28 定版，依 GROK 企劃
docs/ANTI_SCAM_SERIES_PLAN.md，grokbot repo commit 41d4c69）。

核心訊息：收到詐騙不用慌，先判別真偽再行動。
圖文解說必須非常清楚、越仔細越好（Mo 2026-12-28 補充）：收到簡訊慌張時
判斷力下降，不能只有文字恐怖說明；每集給一句話明確判別方式
（如「Apple 沒有 LINE 客服帳號」），旁白與畫面都要出現。
每集約 10 分鐘（9.5-11 分）＋引流 Shorts（<=45 秒，相關影片連回主片）；
四段式：紅旗 -> 真實截圖拆解 -> 查證自保 -> 止血 SOP；
真實截圖禁偽造、個人資訊實心遮罩、自評 >=95 才公開（Mo 2026-12-31）；
不同題材不限間隔、每天可上線；選題先查頻道與題材帳本避免重複，
翻新題材必須寫明與之前哪裡不一樣。

本模組只做純規則驗證（stdlib），製作管線在渲染前呼叫
assert_episode_ready(plan)，不合格擋交付/擋公開。
"""
from __future__ import annotations

import re
import unicodedata

SERIES_NAME = "防詐騙宣導"
PLAYLIST_NAME = "防詐騙宣導"
CORE_MESSAGE = "收到詐騙不用慌，先判別真偽再行動"
MIN_SCORE = 95
MAIN_DURATION_SEC = (570, 660)  # 9.5-11 分鐘
SHORTS_MAX_SEC = 45
MIN_DYNAMIC_RATIO = 0.70
CTA_RANGE = (2, 3)  # 訂閱/分享提醒次數
# 圖文解說（Mo 2026-12-28）：慌張時判斷力下降，不能只有文字恐怖說明
ONE_LINE_VERDICT_MAX_CHARS = 60      # 一句話判別方式，短到慌張時也記得住
MIN_ANNOTATED_SCREENSHOTS = 3        # 真實詐騙截圖至少 3 張（Mo 2026-12-28 LINE集教訓：圖示重複不合格）
# 紅框標註（Mo 2026-12-28 筆電集教訓：線太粗遮內容、位置偏差）
RED_BOX_WIDTH_PX = (3, 5)            # 細線：原圖座標 3-5px，超過擋下
RED_BOX_BADGE_MAX_R_PX = 24          # 編號徽章半徑上限，置於框外左上不壓內容
RED_BOX_MAX_AREA_RATIO = 0.30        # 單框面積 <= 全圖30%，框太大=沒對準目標
RED_BOX_MAX_W_RATIO = 0.70
RED_BOX_MAX_H_RATIO = 0.50
REAL_SCREENSHOT_KIND = "real_screenshot"  # icon/illustration/news_graphic 一律不合格
MIN_STEP_BY_STEP_VISUAL_SCENES = 4   # 四段每段至少一幕圖文逐步解說
MAX_TEXT_ONLY_RATIO = 0.25           # 純文字幕占比上限

# 四段式固定順序，不得缺段、不得調序
SECTIONS = ("red_flags", "real_screenshot_breakdown", "verify_and_protect", "damage_control_sop")
SECTION_TITLES = {
    "red_flags": "快速分辨紅旗",
    "real_screenshot_breakdown": "真實截圖拆解詐騙手法",
    "verify_and_protect": "如何自行查證與日常自保",
    "damage_control_sop": "遇詐/誤踩後的事後止血 SOP",
}

HOSTS = ("以太喵", "比特汪")

# 縮圖格式（Mo 2026-12-28：嚴格照 GROK 首集 svTGLyM_3FI，格式模仿、
# 文字內容斟酌）：1280x720 深色底、左上黃色「防詐騙宣導」標籤、
# 左側大字高對比、右側真實截圖手機框紅邊、左下雙主持頭像。
# 不符合擋交付/擋公開，不得自創版型（中華電信集初版教訓）。
# 被冒用主體（Mo 2026-12-28 筆電集教訓）：縮圖大字必須寫明利用誰的
# 名義詐騙（被冒用主體/主角，如假冒蔣萬安、何欣純），只寫「當選送
# 筆電」看不出冒用誰不合格。主體須是具體人名/品牌/機關名，泛稱
# （候選人/市長/官方/客服…）不算；每一位主體都須出現在大字裡。
GENERIC_SUBJECT_WORDS = frozenset({
    "候選人", "市長", "官方", "客服", "銀行", "政府", "公司", "平台",
    "賣家", "粉專", "藥局", "名人", "網紅", "老師", "專家", "客服人員",
})

THUMBNAIL_SPEC = {
    "width": 1280,
    "height": 720,
    "dark_background": True,
    "label": {"text": "防詐騙宣導", "position": "top_left", "color": "yellow"},
    "headline": {"position": "left", "high_contrast": True, "min_font_px": 72,
                 "text_lines": []},  # 大字原文，須含每一位被冒用主體
    "screenshot_phone_frame": {"position": "right", "red_border": True, "is_real": True},
    "host_avatars": {"position": "bottom_left", "hosts": list(HOSTS)},
    # Mo 2026-12-31：底部定版雙頭像+頻道主持名+黃字內容行，禁紅pill取代
    "bottom_bar": {"position": "bottom", "hosts": list(HOSTS),
                   "channel_name": "以太喵 × 比特汪", "content_line": "先判別真偽",
                   "content_color": "yellow"},
}


def validate_impersonated_subjects(subjects, headline_lines) -> list:
    """被冒用主體閘門：縮圖大字必須寫明利用誰名義詐騙，逐位核對。"""
    errors = []
    subjects = [str(x).strip() for x in (subjects or []) if str(x).strip()]
    if not subjects:
        return ["缺被冒用主體（impersonated_subjects）：縮圖必須寫明利用誰名義詐騙"
                "（被冒用主體/主角，如假冒蔣萬安、何欣純），只寫手法不合格"]
    headline = "".join(str(x) for x in (headline_lines or []))
    if not headline.strip():
        errors.append("縮圖缺大字原文（headline.text_lines），無法核對被冒用主體")
    for subj in subjects:
        if len(subj) < 2 or subj in GENERIC_SUBJECT_WORDS:
            errors.append(f"被冒用主體「{subj}」是泛稱，須寫具體人名/品牌/機關名")
        elif subj not in headline:
            errors.append(f"縮圖大字未寫被冒用主體「{subj}」：必須標明利用誰名義詐騙")
    return errors


def validate_thumbnail(thumb, impersonated_subjects=None, script_text=None, verdict=None) -> list:
    """縮圖規格閘門：照 GROK 首集格式，參數不符逐項擋下。

    impersonated_subjects 給定時（episode 閘門必給）一併核對大字
    是否寫明每一位被冒用主體；單獨驗格式時可不給。"""
    errors = []
    thumb = thumb or {}
    if not thumb:
        return ["缺縮圖規格（須照 GROK 首集格式：1280x720、左標籤左大字右截圖手機框左下頭像）"]
    if thumb.get("width") != THUMBNAIL_SPEC["width"] or thumb.get("height") != THUMBNAIL_SPEC["height"]:
        errors.append("縮圖須 1280x720")
    if not thumb.get("dark_background"):
        errors.append("縮圖須深色底（GROK 首集格式）")
    label = thumb.get("label") or {}
    if label.get("text") != "防詐騙宣導" or label.get("position") != "top_left" or label.get("color") != "yellow":
        errors.append("縮圖左上須黃色「防詐騙宣導」標籤")
    head = thumb.get("headline") or {}
    if head.get("position") != "left" or not head.get("high_contrast"):
        errors.append("縮圖左側須大字高對比標題")
    if int(head.get("min_font_px") or 0) < THUMBNAIL_SPEC["headline"]["min_font_px"]:
        errors.append("縮圖大字字級須 >=72px，小尺寸一眼看懂")
    frame = thumb.get("screenshot_phone_frame") or {}
    if frame.get("position") != "right" or not frame.get("red_border"):
        errors.append("縮圖右側須真實截圖手機框紅邊")
    if not frame.get("is_real"):
        errors.append("縮圖截圖須真實截圖，禁偽造/示意圖冒充")
    avatars = thumb.get("host_avatars") or {}
    if avatars.get("position") != "bottom_left" or set(avatars.get("hosts") or []) != set(HOSTS):
        errors.append("縮圖左下須以太喵x比特汪雙主持頭像")
    bar = thumb.get("bottom_bar") or {}
    if bar.get("position") != "bottom" or set(bar.get("hosts") or []) != set(HOSTS):
        errors.append("縮圖底部須雙頭像定版（以太喵+比特汪，Mo 2026-12-31）")
    if "以太喵" not in str(bar.get("channel_name") or "") or "比特汪" not in str(bar.get("channel_name") or ""):
        errors.append("縮圖底部須頻道主持名「以太喵 × 比特汪」")
    content = str(bar.get("content_line") or "").strip()
    if not content:
        errors.append("縮圖底部須黃字內容行（判別句/第一步），不得缺、不得紅pill取代")
    if bar.get("content_color") not in (None, "yellow"):
        errors.append("縮圖底部內容行須黃字定版")
    if content and script_text is not None:
        hay = str(script_text or "") + str(verdict or "")
        if content.replace(" ", "") not in hay.replace(" ", ""):
            errors.append(f"縮圖底部內容行「{content}」與劇本不一致（劇本未講此句，如查Apple誤寫查銀行）擋下")
    if impersonated_subjects is not None:
        errors.extend(validate_impersonated_subjects(
            impersonated_subjects, head.get("text_lines")))
    return errors

def validate_annotations(shots) -> list:
    """真截圖+紅框閘門：真實截圖必備不可圖示重複；紅框細線精確不遮內容。"""
    errors = []
    shots = shots or []
    real = [s for s in shots if s.get("kind") == REAL_SCREENSHOT_KIND
            and s.get("is_real") and not s.get("fabricated")]
    if len(real) < MIN_ANNOTATED_SCREENSHOTS:
        errors.append(f"真實詐騙截圖至少 {MIN_ANNOTATED_SCREENSHOTS} 張，新聞示意圖/圖示不得冒充（現 {len(real)} 張）")
    hashes = [s.get("content_hash") for s in shots if s.get("content_hash")]
    if len(hashes) != len(set(hashes)):
        errors.append("截圖內容重複（同一圖示/圖片出現多次），每張須不同真截圖")
    files = [s.get("file") for s in shots if s.get("file")]
    if len(files) != len(set(files)):
        errors.append("截圖檔案重複使用，同一截圖不得充當多張證據")
    for i, shot in enumerate(shots, 1):
        if shot.get("kind") != REAL_SCREENSHOT_KIND:
            errors.append(f"截圖{i} kind 須為 real_screenshot，圖示/示意圖不合格")
        width = shot.get("red_box_width_px")
        if width is None or not (RED_BOX_WIDTH_PX[0] <= int(width) <= RED_BOX_WIDTH_PX[1]):
            errors.append(f"截圖{i} 紅框線寬須細線 {RED_BOX_WIDTH_PX[0]}-{RED_BOX_WIDTH_PX[1]}px，太粗遮內容擋下")
        if int(shot.get("badge_radius_px") or 999) > RED_BOX_BADGE_MAX_R_PX:
            errors.append(f"截圖{i} 編號徽章半徑須 <={RED_BOX_BADGE_MAX_R_PX}px 並置框外，不壓內容")
        boxes = shot.get("boxes") or []
        if not boxes:
            errors.append(f"截圖{i} 缺紅框座標，無法驗證精確對位")
        for j, b in enumerate(boxes, 1):
            try:
                x0, y0, x1, y1 = [float(v) for v in b[:4]]
                label = str(b[4]).strip() if len(b) > 4 else ""
            except Exception:
                errors.append(f"截圖{i} 紅框{j} 座標格式錯誤"); continue
            if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
                errors.append(f"截圖{i} 紅框{j} 座標超出畫面或反轉")
            if (x1-x0)*(y1-y0) > RED_BOX_MAX_AREA_RATIO or (x1-x0) > RED_BOX_MAX_W_RATIO or (y1-y0) > RED_BOX_MAX_H_RATIO:
                errors.append(f"截圖{i} 紅框{j} 太大沒對準目標（面積<={RED_BOX_MAX_AREA_RATIO:.0%}），精確框住破綻文字")
            if not label:
                errors.append(f"截圖{i} 紅框{j} 缺目標標籤，須寫明框的是哪段文字")
    return errors


VOICES = {"以太喵": "zh-TW-HsiaoChenNeural", "比特汪": "zh-TW-YunJheNeural"}

# 選題優先序只是排序、不是限制：加密相關優先，其餘日常詐騙也可做
TOPIC_PRIORITY = ("crypto", "daily_life")

# 大型詐欺選題閘門（Mo 2026-12-28）：單一產品/小額不是要的，只做大型詐欺。
# category 必須是下列大型類別之一；單一產品販售、小額購物/點數兌換等
# 一律擋下（假藥局去疣筆集教訓：單一產品小額題材刪除重做）。
LARGE_SCAM_CATEGORIES = {
    "credit_card_fraud": "信用卡盜刷",
    "identity_fraud": "身分冒用/個資外洩冒貸",  # Mo 2026-12-31 MyData外洩45.9萬戶專題
    "high_value_goods": "高單價商品/贈品詐欺",
    "fake_investment": "假投資",
    "app_scam": "APP詐騙",
    "line_account_scam": "LINE帳號詐騙",
}
BLOCKED_TOPIC_CATEGORIES = {
    "single_product", "single_item_sale", "small_amount",
    "small_purchase", "points_redemption", "health_product",
}
BLOCKED_TOPIC_FLAGS = ("is_single_product", "is_small_amount")


def validate_topic_category(topic: dict) -> list:
    """大型選題閘門：category 必須大型，單一產品/小額擋下。"""
    errors = []
    topic = topic or {}
    category = str(topic.get("category") or "").strip()
    if not category:
        errors.append(
            "缺 category：選題必須標明大型詐欺類別（"
            + "、".join(LARGE_SCAM_CATEGORIES.values()) + "）")
    elif category in BLOCKED_TOPIC_CATEGORIES:
        errors.append(
            f"選題類別「{category}」屬單一產品/小額，Mo 明令不做，只做大型詐欺")
    elif category not in LARGE_SCAM_CATEGORIES:
        errors.append(
            f"選題類別「{category}」不是大型詐欺類別，只做："
            + "、".join(f"{k}({v})" for k, v in LARGE_SCAM_CATEGORIES.items()))
    for flag in BLOCKED_TOPIC_FLAGS:
        if topic.get(flag):
            errors.append(
                f"{flag}=True 屬單一產品/小額題材，擋下，只做大型詐欺")
    return errors

EPISODE_TEMPLATE = {
    "series": SERIES_NAME,
    "topic_key": "",            # 正規化題材鍵，選題去重用
    "category": "",             # 大型詐欺類別（LARGE_SCAM_CATEGORIES），必填
    "is_single_product": False, # 單一產品題材一律擋下（Mo 2026-12-28）
    "is_small_amount": False,   # 小額題材一律擋下（Mo 2026-12-28）
    "title": "",                # 不含 EP 編號
    "is_refresh": False,        # 翻新手法
    "refresh_diff": "",         # 翻新必填：和之前哪裡不一樣
    "script_text": "",          # 旁白全文，須含核心訊息與一句話判別方式
    "one_line_verdict": "",     # 一句話明確判別方式，如「Apple 沒有 LINE 客服帳號」
    "visual_explanation": {     # 圖文解說清楚仔細，不得只有文字恐怖說明
        "annotated_screenshots": 0,    # 紅框/箭頭標註破綻的真實截圖數
        "step_by_step_visual_scenes": 0,  # 圖文逐步解說幕數（四段各至少一幕）
        "text_only_scenes": 0,
        "total_scenes": 0,
    },
    "sections": {key: "" for key in SECTIONS},
    "screenshots": [],          # [{source, is_real, fabricated, contains_personal_info, masked}]
    "material_ids": [],         # 同片內不得重複
    "dynamic_ratio": 0.0,       # 動態畫面占比 >= 0.70
    "duration_sec": 0,
    "shorts_duration_sec": 0,
    "shorts_related_video_is_main": False,
    "shorts_description_first_line_is_main_link": False,
    "playlist": PLAYLIST_NAME,
    "hosts": list(HOSTS),
    "impersonated_subjects": [],  # 被冒用主體/主角，縮圖大字須逐位寫明
    "thumbnail": THUMBNAIL_SPEC,  # 照 GROK 首集格式，validate_thumbnail 擋不符者
    "cta_count": 0,
    "self_score": 0,
}


def normalize_topic(text: str) -> str:
    """題材正規化：去空白/標點/全半形差異，供去重比對。"""
    text = unicodedata.normalize("NFKC", str(text or "")).lower()
    return re.sub(r"[\s\W_]+", "", text, flags=re.UNICODE)


def is_duplicate_topic(topic_key: str, existing_topics) -> bool:
    key = normalize_topic(topic_key)
    if not key:
        return True
    return any(normalize_topic(t) == key for t in (existing_topics or []))


def patrol_decision(candidate: dict, existing_topics) -> dict:
    """每日海巡判定：新手法或翻新才製作；無新題材靜默。

    candidate: {topic_key, category, is_refresh, refresh_diff, has_real_screenshot,
                is_single_product, is_small_amount}
    回傳 {produce: bool, silent: bool, reasons: [...]}
    """
    reasons = []
    topic = (candidate or {}).get("topic_key", "")
    if not normalize_topic(topic):
        return {"produce": False, "silent": True, "reasons": ["無候選題材"]}
    dup = is_duplicate_topic(topic, existing_topics)
    if dup and not candidate.get("is_refresh"):
        reasons.append("題材與頻道既有影片重複")
    if candidate.get("is_refresh") and not str(candidate.get("refresh_diff") or "").strip():
        reasons.append("翻新題材未寫明與之前哪裡不一樣")
    if not candidate.get("has_real_screenshot"):
        reasons.append("無真實截圖來源，禁偽造，不得製作")
    reasons.extend(validate_topic_category(candidate))
    produce = not reasons
    return {"produce": produce, "silent": not produce, "reasons": reasons}


def validate_episode_plan(plan: dict, existing_topics=()) -> list:
    """回傳錯誤清單；空清單才可渲染/公開。"""
    errors = []
    plan = plan or {}

    if plan.get("series") != SERIES_NAME:
        errors.append(f"series 必須為「{SERIES_NAME}」")
    title = str(plan.get("title") or "")
    if not title.strip():
        errors.append("缺標題")
    if re.search(r"\bEP\s?\d+", title, re.IGNORECASE):
        errors.append("標題不得含 EP 編號")

    topic = plan.get("topic_key", "")
    if not normalize_topic(topic):
        errors.append("缺 topic_key（選題去重鍵）")
    elif is_duplicate_topic(topic, existing_topics) and not plan.get("is_refresh"):
        errors.append("題材與頻道既有影片重複（選題先查頻道避免重複）")
    if plan.get("is_refresh") and not str(plan.get("refresh_diff") or "").strip():
        errors.append("翻新題材必須寫明和之前哪裡不一樣")
    errors.extend(validate_topic_category(plan))

    script = str(plan.get("script_text") or "")
    if "不用慌" not in script or not any(w in script for w in ("判別真偽", "辨別真偽")):
        errors.append(f"旁白缺核心訊息「{CORE_MESSAGE}」")

    verdict = str(plan.get("one_line_verdict") or "").strip()
    if not verdict:
        errors.append("缺一句話明確判別方式（如「Apple 沒有 LINE 客服帳號」）")
    else:
        if len(verdict) > ONE_LINE_VERDICT_MAX_CHARS or re.search(r"[。！？；].+", verdict.rstrip("。！？")):
            errors.append("判別方式必須是一句話、簡短明確，慌張時也記得住")
        if verdict.rstrip("。！？") not in script:
            errors.append("一句話判別方式必須在旁白中講出來（畫面同步大字呈現）")

    visual = plan.get("visual_explanation") or {}
    if int(visual.get("annotated_screenshots") or 0) < MIN_ANNOTATED_SCREENSHOTS:
        errors.append(f"圖文解說不足：紅框/箭頭標註的真實截圖至少 {MIN_ANNOTATED_SCREENSHOTS} 張，越仔細越好")
    if int(visual.get("step_by_step_visual_scenes") or 0) < MIN_STEP_BY_STEP_VISUAL_SCENES:
        errors.append("圖文解說不足：四段每段至少一幕圖文逐步解說，不能只有文字恐怖說明")
    total_scenes = int(visual.get("total_scenes") or 0)
    if total_scenes <= 0:
        errors.append("缺 total_scenes，無法驗證純文字幕占比")
    elif int(visual.get("text_only_scenes") or 0) / total_scenes > MAX_TEXT_ONLY_RATIO:
        errors.append(f"純文字幕占比超過 {MAX_TEXT_ONLY_RATIO:.0%}：慌張時判斷力下降，必須圖文解說清楚")

    sections = plan.get("sections") or {}
    if tuple(sections.keys()) != SECTIONS:
        errors.append("四段式順序/段名不符：" + " -> ".join(SECTION_TITLES[k] for k in SECTIONS))
    for key in SECTIONS:
        if not str(sections.get(key) or "").strip():
            errors.append(f"缺段落內容：{SECTION_TITLES[key]}")

    shots = plan.get("screenshots") or []
    if not shots:
        errors.append("缺真實截圖（禁偽造，示意圖不得冒充真實截圖）")
    for i, shot in enumerate(shots, 1):
        if not str(shot.get("source") or "").strip():
            errors.append(f"截圖{i} 未記錄來源")
        if shot.get("fabricated") or not shot.get("is_real"):
            errors.append(f"截圖{i} 非真實截圖或屬偽造，擋下")
        if shot.get("contains_personal_info") and not shot.get("masked"):
            errors.append(f"截圖{i} 含個人資訊未實心遮罩")
        if not shot.get("annotated"):
            errors.append(f"截圖{i} 未做紅框/箭頭標註破綻（圖文解說要清楚仔細）")

    materials = plan.get("material_ids") or []
    if len(materials) != len(set(materials)):
        errors.append("同片素材重複使用")
    if float(plan.get("dynamic_ratio") or 0) < MIN_DYNAMIC_RATIO:
        errors.append(f"動態畫面占比須 >= {MIN_DYNAMIC_RATIO:.0%}")

    dur = float(plan.get("duration_sec") or 0)
    if not (MAIN_DURATION_SEC[0] <= dur <= MAIN_DURATION_SEC[1]):
        errors.append("主片長度須約 10 分鐘（9.5-11 分鐘）")
    shorts = float(plan.get("shorts_duration_sec") or 0)
    if not (0 < shorts <= SHORTS_MAX_SEC):
        errors.append("引流 Shorts 須 <=45 秒")
    if not plan.get("shorts_related_video_is_main"):
        errors.append("引流 Shorts 相關影片必須連回主片")
    if not plan.get("shorts_description_first_line_is_main_link"):
        errors.append("引流 Shorts 說明第一行必須是主片連結")
    if plan.get("playlist") != PLAYLIST_NAME:
        errors.append(f"主片必須加入「{PLAYLIST_NAME}」播放清單")

    hosts = plan.get("hosts") or []
    if set(hosts) != set(HOSTS):
        errors.append("主持必須是以太喵 x 比特汪雙主持（無老莫）")
    cta = int(plan.get("cta_count") or 0)
    if not (CTA_RANGE[0] <= cta <= CTA_RANGE[1]):
        errors.append("訂閱/分享提醒須自然出現 2-3 次")
    errors.extend(validate_thumbnail(plan.get("thumbnail"),
                                     plan.get("impersonated_subjects") or [],
                                     script_text=script, verdict=verdict))
    errors.extend(validate_annotations(shots))
    if float(plan.get("self_score") or 0) < MIN_SCORE:
        errors.append(f"自評未達 {MIN_SCORE} 分不得公開，自我迭代到合格")

    # 分鏡與 ASS 字幕（學 GROK 首集 f0b3be2，scripts/anti_scam_shotplan.py）：
    # plan 帶 shot_plan+beats 時逐 beat 驗分鏡（素材不重複、evidence 紅框
    # delay 遞增、host-only 占比）；帶 subtitle_ass 時驗樣式/時間/逐字覆蓋。
    if plan.get("shot_plan") is not None or plan.get("beats") is not None:
        try:
            from anti_scam_shotplan import validate_shot_plan
        except ImportError:  # 以 scripts 套件方式匯入時
            from scripts.anti_scam_shotplan import validate_shot_plan
        errors.extend(validate_shot_plan(plan.get("shot_plan") or {}, plan.get("beats") or []))
    if plan.get("subtitle_ass"):
        try:
            from anti_scam_shotplan import validate_ass
        except ImportError:
            from scripts.anti_scam_shotplan import validate_ass
        errors.extend(validate_ass(plan["subtitle_ass"], plan.get("subtitle_kind", "main"), script))

    return errors


def assert_episode_ready(plan: dict, existing_topics=()) -> None:
    errors = validate_episode_plan(plan, existing_topics)
    if errors:
        raise ValueError("防詐騙宣導閘門擋下：" + "；".join(errors))

# 版型輪替（Mo 2026-12-31：防詐系列看不到版型替換）。
# 盤點實證：8 集全同一版型（深藍卡左上48,118、主播右下、黃框），
# host 43-60% + steps 9-53% 霸榜，bignum/compare/timeline 僅台電/
# ZIP/iMessage 各 1-2 幕。故：4 主題輪替（卡片側/主播角/強調色/底色
# 全換），與上一集相同擋下；分佈閘門 steps<=25%、host<=45%、技巧幕
# (bignum/compare/timeline) 至少 3 幕且至少 2 種，技巧須匹配數據形狀
# （bignum 要單一數字、compare 要兩欄、timeline 要 >=3 節點），
# 不匹配擋下改安全預設，不得為輪替亂配。
LAYOUT_THEMES = (
    {"name": "navy_left", "card_side": "left", "host_corner": "right",
     "accent": (255, 209, 102), "card_bg": (10, 16, 34, 235)},
    {"name": "teal_right", "card_side": "right", "host_corner": "left",
     "accent": (64, 224, 208), "card_bg": (6, 32, 36, 235)},
    {"name": "plum_left", "card_side": "left", "host_corner": "left",
     "accent": (255, 150, 200), "card_bg": (34, 12, 44, 235)},
    {"name": "forest_right", "card_side": "right", "host_corner": "right",
     "accent": (140, 255, 170), "card_bg": (10, 36, 20, 235)},
)
TECHNIQUE_VISUALS = ("bignum", "compare", "timeline")
MAX_STEPS_RATIO = 0.25
MAX_HOST_RATIO = 0.45
MIN_TECHNIQUE_SCENES = 3
MIN_TECHNIQUE_KINDS = 2


def choose_layout_theme(history):
    """依歷史選最久未用主題；歷史全同版型時下一集必明顯不同。"""
    used = [h.get("theme") for h in (history or [])]
    for theme in LAYOUT_THEMES:
        if theme["name"] not in used:
            return theme
    # 全用過：選最近一次出現最久遠者
    return min(LAYOUT_THEMES,
               key=lambda t: max(i for i, u in enumerate(used) if u == t["name"]))


def validate_layout_rotation(lines, theme_name, history):
    """版型輪替+分佈+技巧匹配閘門，回傳錯誤清單。"""
    errors = []
    names = [t["name"] for t in LAYOUT_THEMES]
    if theme_name not in names:
        errors.append(f"版型主題 {theme_name!r} 不在輪替表 {names}")
    prev = (history or [])[-1].get("theme") if history else None
    if prev and theme_name == prev:
        errors.append(f"版型與上一集相同（{theme_name}），必須輪替明顯不同")
    total = len(lines or [])
    if not total:
        return errors + ["缺 lines，無法驗證版型分佈"]
    from collections import Counter
    c = Counter(l.get("visual", "?") for l in lines)
    if c.get("steps", 0) / total > MAX_STEPS_RATIO:
        errors.append(f"steps 卡占比 {c['steps']}/{total} 超過 {MAX_STEPS_RATIO:.0%}，版型單調")
    if c.get("host", 0) / total > MAX_HOST_RATIO:
        errors.append(f"host 幕占比 {c['host']}/{total} 超過 {MAX_HOST_RATIO:.0%}，資訊幕不足")
    tech = [l for l in lines if l.get("visual") in TECHNIQUE_VISUALS]
    if len(tech) < MIN_TECHNIQUE_SCENES:
        errors.append(f"技巧幕僅 {len(tech)}，至少 {MIN_TECHNIQUE_SCENES}（bignum/compare/timeline）")
    if len({l['visual'] for l in tech}) < MIN_TECHNIQUE_KINDS:
        errors.append(f"技巧種類不足 {MIN_TECHNIQUE_KINDS} 種，不得單一技巧湊數")
    for l in tech:  # 技巧匹配數據形狀，不匹配擋下
        v = l["visual"]
        if v == "bignum" and not str(l.get("big_number") or "").strip():
            errors.append("bignum 幕缺 big_number 單一關鍵數字")
        if v == "compare" and len(l.get("compare") or []) < 2:
            errors.append("compare 幕缺真假兩欄數據")
        if v == "timeline" and len(l.get("steps") or []) < 3:
            errors.append("timeline 幕節點少於 3，事件鏈不成立")
    return errors
