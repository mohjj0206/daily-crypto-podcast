import os
import re
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from media.storyboard import apply_storyboard
from media.slide_design import normalize_slide_design
from scripts.content_integrity import build_integrity_report, write_integrity_report, spoken_char_count
from scripts.narration_rules import (
    HOOK_FORMULA_RULE,
    KEY_POINT_RULE,
    META_BAN_RULE,
    OPENING_TRANSITION_RULE,
    HANDOFF_RULE,
    BEGINNER_FRIENDLY_RULE,
    SELF_LEARNING_RULE,
    SUBSCRIBE_CTA_RULE,
    JOKE_FLAVOR_RULE,
    check_joke_flavor,
    strip_joke_markers,
    check_subscribe_cta,
    check_counterpoint,
    check_hook_formula,
    check_invalidation_condition,
    check_opening_evidence_structure,
    check_title_no_hype,
    check_no_meta_announcements,
    find_meta_announcements,
    OPENING_NO_PREAMBLE_RULE,
    check_opening_no_preamble,
)

from presentation import (
    EXCLUDED_PLATFORMS,
    assign_broll_query,
    assign_daily_layout,
    build_tutorial_cards,
    fill_story_slide_bodies,
    fill_slide_bodies_from_narration,
    fit_complete_phrase,
    format_usd,
    plan_daily_slides,
    sanitize_text,
    strip_bracket_tags,
    visual_style_for_format,
)


# ── 文字清理與格式工具 ──────────────────────────────────────────

from scripts.text import (
    INCOMPLETE_METRIC,
    LEAK_SENTENCE,
    _custom_reference_block,
    _metric_bullet,
    clean_slide_text,
    clean_slide_title,
    clean_txt,
    normalize_long_term_terms,
    present_metric,
    remove_publish_time,
    silence_gap_leaks,
    split_news_summary,
)


# ── Gemini API 調用（由 scripts.ai_provider 提供）──────────────────────────

SCRIPT_CACHE_PATH = "cache_last_script.json"
# 快取劇本的寫入日期欄位（Asia/Taipei，ISO YYYY-MM-DD）。重用守衛只接受
# 「今天」的快取：過期劇本永遠不能被重用，沒寫日期的舊快取也一樣拒絕。
SCRIPT_CACHE_DATE_FIELD = "cache_date"


def _today_taipei_iso():
    """今天的日期（Asia/Taipei，ISO YYYY-MM-DD）。"""
    return datetime.now(ZoneInfo("Asia/Taipei")).date().isoformat()

from scripts.ai_provider import (
    PRODUCTION_MODELS,
    TEST_MODELS,
    _call_openrouter_fallback,
    call_gemini,
    reuse_script_enabled,
)


from scripts.tutorial import (
    TUTORIAL_CACHE_PATH,
    _dialogue_lines,
    _json_object,
    _load_tutorial_cache,
    _normalize_tutorial,
    _structured_tutorial_cards,
    _tutorial_char_count,
)

from scripts.editorial import (
    BANNED_SLIDE_TITLES,
    CATCHPHRASE_CATEGORIES,
    _clean_dynamic_title,
    _learning_prompt_line,
    _opening_hook,
    align_slide_titles,
    choose_show_format,
    dca_performance_guidance,
    fallback_slide_titles,
    load_show_angle,
    sample_host_catchphrases,
    suggest_editorial_lead,
)

from scripts.youtube_metadata import (
    _generate_yt_chapters,
    _generate_yt_highlights,
    _generate_yt_title,
)

from scripts.production_learning import check_episode_differentiation

AUDIENCE_FEEDBACK_PATH = "assets/audience_feedback.json"


def read_audience_feedback(path=None):
    """讀取每週觀眾數據回流檔（scripts/production_learning 產出）。

    檔案不存在或格式錯誤時回傳空 dict，不讓寫稿流程因此中斷；
    沒有 Studio/Analytics 數據時回流檔本身就是空狀態，呼叫端如實處理。
    """
    target = path or os.environ.get("AUDIENCE_FEEDBACK_PATH") or AUDIENCE_FEEDBACK_PATH
    try:
        with open(target, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _audience_feedback_prompt_line(feedback=None):
    """把回流檔轉成總編輯 prompt 去重區的一行：低 CTR 題目／包裝自動降權。"""
    data = feedback if isinstance(feedback, dict) else read_audience_feedback()
    if not data:
        return "觀眾數據回流：尚無回流檔，依今日證據開題。"
    if data.get("status") != "ok":
        return (
            "觀眾數據回流：尚無 YouTube Analytics 數據"
            f"（{data.get('reason') or '未接 Studio'}），無低 CTR 禁用題目；依今日證據開題。"
        )
    banned = "、".join(data.get("banned_topics_next_week") or []) or "無"
    patterns = "、".join(data.get("downgraded_packaging_patterns") or []) or "無"
    directions = "；".join(data.get("suggested_next_directions") or []) or "無"
    return (
        f"觀眾數據回流（低 CTR 自動降權）：下週禁用的題目：{banned}；"
        f"被降權的包裝模式／標題句式：{patterns}，不得再用相同句式包裝；"
        f"建議的下一集方向：{directions}。"
    )


def _attach_differentiation(result, title, slide_titles, visual_queries=None, **kwargs):
    """差異化檢查結果寫進回傳 dict：differentiation_check 欄位，阻擋時同步
    併入 packaging_check 的 block_reasons 與 publish_blocked。"""
    differentiation = check_episode_differentiation(
        title, slide_titles, visual_queries=visual_queries, **kwargs)
    result["differentiation_check"] = differentiation
    packaging = result.get("packaging_check")
    if isinstance(packaging, dict):
        packaging["differentiation"] = differentiation
        if differentiation.get("blocked"):
            packaging["block_reasons"] = (
                list(packaging.get("block_reasons") or [])
                + list(differentiation.get("reasons") or [])
            )
            packaging["publish_blocked"] = True
    return differentiation

def _is_btc_spot_fact_entity(entity):
    """facts 實體是否為 BTC 現價（2026-12-26 教訓）：劇本寫的是
    「BTC現價約」，精確比對「BTC現價」漏認，包裝退回即時行情／口播
    正則抓到 Zcash 806。正規化去空白與尾綴「約」後只認
    BTC現價／比特幣現價，盤中最高／成本／結算等一律不認。"""
    normalized = "".join(str(entity or "").split()).replace("　", "")
    while normalized.endswith("約"):
        normalized = normalized[:-1]
    return normalized in ("BTC現價", "比特幣現價")


def align_packaging_market_data(mdata, sdata):
    """reuse_script 時包裝數據以劇本 facts 為準，與口播一致。

    說明欄寫「本集數據（與口播一致）」、縮圖底欄同源 mdata；即時
    行情在渲染時重抓，與清晨劇本快照不同就會出現縮圖／說明欄
    「BTC 現價 $49,975（24H +0.00%）」vs 口播「48,346、漲約
    2.6%」的宣稱不一致（2026-12-25 日報 run 51682067212）。
    facts 有 BTC 現價／24 小時漲幅就覆蓋 mdata 的 cur_p／btc_pct；
    沒有就原樣回傳並由呼叫端 log，不得編造。
    回傳 (mdata, aligned_bool)。
    """
    facts = (sdata or {}).get("facts") or []
    price = pct = None
    for fact in facts:
        if not isinstance(fact, dict):
            continue
        entity = str(fact.get("entity") or "")
        value = fact.get("value")
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        if _is_btc_spot_fact_entity(entity):
            price = value
        elif "".join(entity.split()).startswith("BTC") and "24小時漲" in entity:
            pct = value
    if price is None:
        return mdata, False
    # 誤標守衛：facts 現價與口播 BTC 量級價位差 >25%（如 Zcash 806
    # 誤標 BTC現價）不採信，不覆蓋 mdata。
    _levels = []
    for _m in re.finditer(r"([\d,]+(?:\.\d+)?)\s*(?:美元|USD)",
                          str((sdata or {}).get("full_script") or "")):
        try:
            _v = float(_m.group(1).replace(",", ""))
        except ValueError:
            continue
        if _v >= 10000:
            _levels.append(_v)
    if _levels and not any(abs(float(price) - _v) <= 0.25 * _v
                           for _v in _levels):
        print(f"[Packaging] facts BTC現價 {price} 與口播 BTC 價位 "
              f"{_levels[:3]} 差異過大，疑似誤標其他幣，不對齊包裝。")
        return mdata, False
    aligned = dict(mdata or {})
    aligned["cur_p"] = str(int(round(price))) if float(price).is_integer() else str(price)
    if pct is not None:
        aligned["btc_pct"] = float(pct)
    return aligned, True


from scripts.brief import (
    _ensure_slide_anchors,
    _log_length_gate,
    _pad_slide_news,
    _pad_slide_week,
    _parse_editorial_brief,
    _reference_news,
    _spoken_chars,
    _slide_narration_metrics,
)

from scripts.youtube_metadata import (
    _generate_yt_chapters,
    _generate_yt_highlights,
    _generate_yt_title,
)

# ── DCA 績效指導語 ──────────────────────────────────────────

# ── 每日晨報長度分檔、發布建議與包裝先行 ─────────────────────────────
# 頻道精神（2026-12-11 更正版）：內容、數據、判斷、來源必須專業、準確、
# 有根據；表達可以有趣生動、有冷笑話與捧哏逗哏互動，但專業度不能打折，
# 不能為了搞笑刪掉必要的數據口徑、來源與限制，也不能用聳動標題誤導。
# 淡日不硬湊：禁止為達最低頁數或最低字數製造重複內容。

BRAND_NAME = "幣看深潛"
DAILY_SERIES_SUBTITLE = "幣看深潛｜每日晨報"
VIDEO_TITLE_MAX_CHARS = 50
OPENING_30S_CHARS = 150  # 開頭 30 秒口播約 150 字（中文口播約每秒 5 字）

# 頻道檢討改進（Mo 2026-12-15 核准）：留存 14.2%→20%+、CTR 2.3%→約 4%。
# 開頭重排：前 30 秒直接講結論＋最衝突數字，再進細節；每段結論在前。
# Mo 2026-12-16：旁白禁止「先講結論」式 meta 宣告，直接講內容；
# hook 不能只有事實，要加疑問／評論製造張力，問題片中必須回答。
# 標題前置：數字與衝突放標題前段，手機列表一眼看懂跟自己有關。
OPENING_CONCLUSION_RULE = (
    "開頭重排（留存規則）：前 30 秒口播直接講本集結論和最衝突的一個數字，"
    "讓觀眾立刻知道跟自己有什麼關係，再進細節；禁止先寒暄、"
    "先鋪陳背景。每個段落同樣結論在前、再給證據與限制。"
    + OPENING_NO_PREAMBLE_RULE + META_BAN_RULE + HOOK_FORMULA_RULE
    + KEY_POINT_RULE + OPENING_TRANSITION_RULE + HANDOFF_RULE + BEGINNER_FRIENDLY_RULE + SELF_LEARNING_RULE
)
TITLE_FRONTLOAD_RULE = (
    "標題前置（CTR 規則）：標題前 15 字內必須出現關鍵數字或明確衝突"
    "（例如金額、百分比、漲跌對比），不要把數字埋在標題後段；"
    "縮圖大字最多 5 字、手機 360px 可讀。"
    + HOOK_FORMULA_RULE
)
_TITLE_FRONTLOAD_CHARS = 15
_CONFLICT_MARKERS = ("跌", "漲", "爆", "洗", "破", "守", "反", "卻", "但", "誰", "？", "?")
_NUMBER_RE = re.compile(r"[0-9０-９]|億|萬|%|％")


def check_title_frontload(title):
    """標題前段是否含數字或衝突（CTR 規則，警告級不阻擋發布）。"""
    head = _clean_title_for_keywords(title)[:_TITLE_FRONTLOAD_CHARS]
    has_number = bool(_NUMBER_RE.search(head))
    has_conflict = any(m in head for m in _CONFLICT_MARKERS)
    ok = has_number or has_conflict
    return {"ok": ok, "head": head, "has_number": has_number,
            "has_conflict": has_conflict,
            "reason": "" if ok else "標題前 15 字無關鍵數字或衝突，CTR 規則未達標"}


def check_opening_conclusion_first(full_script):
    """開頭 30 秒是否含數字（結論＋衝突數字先行，警告級）。"""
    opening = _opening_spoken_text(full_script)
    has_number = bool(_NUMBER_RE.search(opening))
    return {"ok": has_number, "has_number": has_number,
            "reason": "" if has_number else "開頭 30 秒口播無關鍵數字，結論先行規則未達標"}
SUBSTANTIVE_NEWS_MIN_CHARS = 120  # 實質新聞：正文或摘要至少 120 字

# 誇大承諾用語：標題不得出現保證漲跌、必定創新高之類說法。頻道立場是
# 「終將創新高」為長期信念表達，不是保證或時間預言。
OVERPROMISE_PHRASES = (
    "必定創新高", "一定創新高", "一定會創新高",
    "保證獲利", "保證上漲", "保證下跌", "保證賺錢",
    "一定會漲", "一定會跌", "穩賺", "必漲", "必跌",
    "百分之百上漲", "100%上漲", "百分之百賺錢",
)

_TITLE_STOPWORDS = {
    "今日", "今天", "最新", "市場", "焦點", "解析", "快訊", "新聞",
    "晨報", "每日", "幣看深潛",
}


def count_substantive_news(entries):
    """計算當日實質新聞篇數：正文或摘要至少 120 字的才算一篇。"""
    count = 0
    for item in entries or []:
        entry = item[1] if isinstance(item, tuple) and len(item) == 2 else item
        if not isinstance(entry, dict):
            continue
        text = clean_txt(entry.get("full_text") or entry.get("summary") or "")
        if len(text) >= SUBSTANTIVE_NEWS_MIN_CHARS:
            count += 1
    return count


def compute_daily_length_targets(substantive_count):
    """依當日實質新聞篇數分三檔，決定本集字數與投影片張數。

    豐盛日（>=6 篇）：5500-6500 字、10 張；一般日（3-5 篇）：3500-4500 字、
    6-8 張；淡日（<3 篇）：2000-3000 字、4-5 張、8-12 分鐘短版。
    """
    try:
        count = max(0, int(substantive_count or 0))
    except (TypeError, ValueError):
        count = 0
    if count >= 6:
        tier = "rich"
        targets = {"min_chars": 5500, "max_chars": 6500, "min_slides": 10,
                   "max_slides": 10, "short_version": False,
                   "duration_label": "約 18–22 分鐘"}
    elif count >= 3:
        tier = "standard"
        targets = {"min_chars": 3500, "max_chars": 4500, "min_slides": 6,
                   "max_slides": 8, "short_version": False,
                   "duration_label": "約 12–15 分鐘"}
    else:
        tier = "light"
        targets = {"min_chars": 2000, "max_chars": 3000, "min_slides": 4,
                   "max_slides": 5, "short_version": True,
                   "duration_label": "8–12 分鐘短版"}
    return {"tier": tier, "substantive_count": count, **targets}


def daily_episode_should_publish(substantive_count):
    """淡日閘門：實質新聞 <2 篇時只存預覽不發布；其餘依分檔製作並發布。"""
    try:
        count = max(0, int(substantive_count or 0))
    except (TypeError, ValueError):
        count = 0
    if count < 2:
        return {
            "should_publish": False,
            "publish_recommendation": "preview_only",
            "substantive_count": count,
            "reason": f"當日實質新聞僅 {count} 篇（少於 2 篇），只存預覽不發布",
        }
    return {
        "should_publish": True,
        "publish_recommendation": "publish",
        "substantive_count": count,
        "reason": f"當日實質新聞 {count} 篇，依分檔製作並發布",
    }


def _clean_title_for_keywords(title):
    text = re.sub(r"^【[^】]*】\s*", "", str(title or "")).strip()
    text = re.sub(r"\s*\([^)]*\)\s*$", "", text).strip()
    return text


def _extract_title_keywords(title, max_chars=30):
    """取標題前 30 字的實詞：每段取前 6 字核心詞與英文／數字代號，最多 3 個。"""
    text = _clean_title_for_keywords(title)[:max_chars]
    keywords = []
    for segment in re.split(r"[，。！？、；：\s]+", text):
        if not segment:
            continue
        # 小數是一個 token：「10.6%」不得切成「10」＋「6%」，否則
        # 關鍵詞「6%」在口播「10.57%」永遠找不到而誤擋發布
        # （2026-12-18 日報標題「以太幣漲10.6%…」實例）。
        for token in re.findall(
                r"[A-Za-z]{2,}|[0-9]+(?:\.[0-9]+)?%?|[\u4e00-\u9fff]+",
                segment):
            if token in _TITLE_STOPWORDS:
                continue
            keyword = token if len(token) <= 6 else token[:6]
            if keyword and keyword not in keywords:
                keywords.append(keyword)
        if len(keywords) >= 3:
            break
    return keywords[:3]


def _opening_spoken_text(full_script, chars=OPENING_30S_CHARS):
    """開頭約 30 秒的口播文字：去掉錨點、語氣標籤與角色前綴後的前 N 字。"""
    text = str(full_script or "")
    text = re.sub(r"\[SLIDE_\d+\]", "", text)
    text = re.sub(r"\[[^\]]*\]", "", text)
    text = re.sub(r"^[男女]：", "", text, flags=re.M)
    text = re.sub(r"\s+", "", text)
    return text[:chars]


def check_title_overpromise(title):
    """檢查標題是否含誇大承諾用語（保證漲跌、必定創新高等）。"""
    text = str(title or "")
    flagged = [phrase for phrase in OVERPROMISE_PHRASES if phrase in text]
    return {
        "ok": not flagged,
        "flagged_phrases": flagged,
        "reason": ("標題含誇大承諾用語：" + "、".join(flagged)) if flagged else "",
    }


# 數量／程度修飾詞：口播常說「洗掉超過一百億」、標題寫「槓桿洗掉一百億」，
# 差的只是修飾詞，不是文不對題（第六輪 run 49162120923 正式模式會誤擋）。
_TITLE_MODIFIER_WORDS = (
    "超過了", "超過", "逾", "高達", "至少", "將近", "接近", "不到",
    "突破", "跌破", "約", "近", "達", "共", "總共", "合計",
)


def _strip_title_modifiers(text):
    value = str(text or "")
    for word in _TITLE_MODIFIER_WORDS:
        value = value.replace(word, "")
    return value


# 方向反義詞：標題說漲、口播說跌是文不對題，詞幹再像也不得放行。
_TITLE_DIRECTION_PAIRS = (
    ("暴漲", "暴跌"), ("上漲", "下跌"), ("漲", "跌"), ("創新高", "創新低"),
    ("流入", "流出"), ("買入", "賣出"), ("做多", "做空"),
)


def _title_keyword_matches_opening(keyword, opening):
    """語意／關鍵詞幹比對：容忍修飾詞差異與標題主詞前綴，文不對題仍擋。

    通過條件（任一）：原文命中；剝除修飾詞後命中；或關鍵詞去掉至多
    3 字主詞前綴後的詞幹（至少 4 字）出現在剝除修飾詞的開頭口播。
    例如標題關鍵詞「槓桿洗掉一百」vs 口播「洗掉超過一百億」：去前綴
    「槓桿」得詞幹「洗掉一百」，命中。反例「比特幣暴漲創」vs 口播
    「比特幣暴跌創新低」：方向反義（暴漲／暴跌）直接不通過。
    """
    if keyword in opening:
        return True
    # 幣種代號與中文名同義：標題「BTC 47,120」vs 口播「比特幣
    # 47,120美元」是同一主詞，不得誤擋（2026-12-24 日報實例）。
    for code, zh in (("BTC", "比特幣"), ("ETH", "以太幣"),
                     ("SOL", "索拉納"), ("XRP", "瑞波幣")):
        if keyword.upper() == code and zh in opening:
            return True
        if keyword == zh and code in opening.upper():
            return True
    for word, opposite in _TITLE_DIRECTION_PAIRS:
        if word in keyword and opposite in opening and word not in opening:
            return False
        if opposite in keyword and word in opening and opposite not in opening:
            return False
    stripped_keyword = _strip_title_modifiers(keyword)
    stripped_opening = _strip_title_modifiers(opening)
    if stripped_keyword and stripped_keyword in stripped_opening:
        return True
    # 數字關鍵詞容忍標題四捨五入：標題「10.6%」vs 口播「10.57%」
    # 是同一個數字，差在最後一位小數的半個單位內即算命中；
    # 差更多（如標題 20.6% vs 口播 10.57%）仍擋。
    numeric = re.fullmatch(r"([0-9]+(?:\.([0-9]+))?)(%?)", keyword)
    if numeric:
        target = float(numeric.group(1))
        decimals = len(numeric.group(2) or "")
        tolerance = 0.5 * (10 ** -decimals) + 1e-9
        for found in re.findall(r"[0-9]+(?:\.[0-9]+)?%?", opening):
            if bool(numeric.group(3)) != found.endswith("%"):
                continue
            if abs(float(found.rstrip("%")) - target) <= tolerance:
                return True
        # 標題阿拉伯數字 vs 口播中文數字是同一個數字（標題「睡6年」
        # vs 口播「睡了六年多」，2026-12-22 日報誤擋實例）。
        zh_digits = "零一二三四五六七八九十"
        if not numeric.group(3) and target == int(target) \
                and 0 <= int(target) <= 10 \
                and zh_digits[int(target)] in opening:
            return True
        return False
    for drop in range(1, 4):
        stem = stripped_keyword[drop:]
        if len(stem) >= 4 and stem in stripped_opening:
            return True
    # 標題關鍵詞是整段截前 6 字，尾字常是被截斷的半個詞
    # （「億空單清算推」尾字「推」來自「推上」）：容忍去掉尾端
    # 至多 2 字後、至少 4 字的詞幹以字元依序小窗命中口播
    # （2026-12-20 日報標題誤擋發布實例）。
    for drop in range(1, 3):
        stem = stripped_keyword[:-drop]
        if len(stem) < 4:
            continue
        if stem in stripped_opening:
            return True
        if all("\u4e00" <= ch <= "\u9fff" for ch in stem):
            window = len(stem) + 8
            for start, ch in enumerate(stripped_opening):
                if ch != stem[0]:
                    continue
                pos = start
                for want in stem[1:]:
                    pos = stripped_opening.find(want, pos + 1, start + window)
                    if pos < 0:
                        break
                else:
                    return True
    # 三字中文關鍵詞尾字常是標題壓縮出的單字動詞（「差25美元碰5萬」
    # 抽出「美元碰」，口播說「衝到49,975美元…只差25美元」沒有
    # 「碰」字，2026-12-25 日報 run 51678668542 誤擋上傳）：前兩字
    # 詞幹在開頭口播原文命中即算對題；方向反義已在上方擋下
    # （漲/跌等），尾字是方向詞時不適用此容忍。
    if len(stripped_keyword) == 3 and all(
            "\u4e00" <= ch <= "\u9fff" for ch in stripped_keyword) \
            and stripped_keyword[-1] not in "漲跌流入出買賣多空" \
            and stripped_keyword[:2] in stripped_opening:
        return True
    # 中文關鍵詞容忍口播插入時間/數字等短語：標題「以太幣漲」vs
    # 口播「以太幣24小時漲10.57%」字元依序出現、跨度在關鍵詞長
    # +8 字內即算命中（2026-12-18 實例）；方向反義已在上方擋下，
    # 文不對題的詞字元不會依序擠在小窗內。
    if len(stripped_keyword) >= 3 and all(
            "\u4e00" <= ch <= "\u9fff" for ch in stripped_keyword):
        window = len(stripped_keyword) + 8
        for start, ch in enumerate(stripped_opening):
            if ch != stripped_keyword[0]:
                continue
            pos = start
            for want in stripped_keyword[1:]:
                pos = stripped_opening.find(want, pos + 1, start + window)
                if pos < 0:
                    break
            else:
                return True
    return False


def check_title_content_consistency(title, full_script):
    """標題與內容一致性檢查：標題前 30 字的實詞是否出現在開頭 30 秒口播裡。

    比對為語意／關鍵詞幹比對（容忍「超過」等修飾詞與主詞前綴差異），
    真正文不對題仍阻擋發布（publish_blocked=True），由上游決定是否放行。
    """
    keywords = _extract_title_keywords(title)
    opening = _opening_spoken_text(full_script)
    missing = [
        keyword for keyword in keywords
        if not _title_keyword_matches_opening(keyword, opening)
    ]
    blocked = bool(missing)
    return {
        "ok": not blocked,
        "publish_blocked": blocked,
        "keywords": keywords,
        "missing_keywords": missing,
        "opening_chars_checked": len(opening),
        "reason": (
            f"標題關鍵詞未出現在開頭 30 秒口播：{'、'.join(missing)}"
            if blocked else ""
        ),
    }


def generate_title_candidates(editorial_brief, use_api=True):
    """包裝先行：寫稿前先用 Gemini 產 3 個標題候選（每候選含標題、鉤子句）。

    候選標題須以鉤子句開頭、50 字以內，且不得用聳動或誇大承諾誤導。
    API 失敗或測試模式時，回退為總編輯標題組成的單一候選。
    """
    brief = editorial_brief if isinstance(editorial_brief, dict) else {}
    fallback_title = str(
        brief.get("title") or brief.get("editorial_lead") or "加密市場焦點調查"
    ).strip()
    fallback_hook = str(brief.get("opening_hook") or "").strip()
    fallback = [{"title": fallback_title, "hook": fallback_hook or fallback_title[:12]}]
    if not use_api:
        return fallback
    prompt = (
        "你是【幣看深潛】的資深財經 YouTube 總編輯。請依本集主軸產出 3 個繁體中文標題候選，"
        "每個候選含 title 與 hook（hook 是標題開頭的鉤子句，title 必須以 hook 開頭、50 字以內）。"
        "內容必須專業、準確、有根據：標題可以生動有趣，但不能聳動誤導、不能保證漲跌、"
        "不能寫「必定創新高」「保證獲利」這類誇大承諾，也不能為了搞笑刪掉必要的數據口徑與限制。"
        + TITLE_FRONTLOAD_RULE
        + f"本集主軸：{brief.get('editorial_lead') or ''}；"
        + f"核心矛盾：{brief.get('core_conflict') or ''}；"
        f"原標題：{fallback_title}。"
        + "只輸出合法 JSON：{\"candidates\": [{\"title\": \"...\", \"hook\": \"...\"}]}"
    )
    try:
        raw = str(
            call_gemini(prompt, max_output_tokens=2048, timeout=120, json_mode=True)
        ).strip()
        cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", raw, flags=re.I)
        payload_start = cleaned.find("{")
        payload_end = cleaned.rfind("}")
        if payload_start < 0 or payload_end <= payload_start:
            raise ValueError("標題候選沒有回傳完整 JSON 物件")
        payload = json.loads(cleaned[payload_start:payload_end + 1])
        parsed = []
        for item in payload.get("candidates") or []:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            hook = str(item.get("hook") or "").strip()
            if title:
                parsed.append({"title": title, "hook": hook})
        if parsed:
            return parsed[:3]
        raise ValueError("標題候選為空")
    except Exception as error:
        print(f"[Packaging] 標題候選生成失敗，改用總編輯標題：{error}")
        return fallback


def select_packaging_title(candidates):
    """從標題候選中自動選一組：優先鉤子在前、50 字以內、無誇大承諾者，取最短者。

    選不到合格的就用最短的一個並記錄警告；回傳含警告與選用原因的 dict。
    """
    normalized = []
    for item in candidates or []:
        if not isinstance(item, dict):
            continue
        title = _clean_title_for_keywords(item.get("title") or "")
        hook = str(item.get("hook") or "").strip()
        if title:
            normalized.append({"title": title, "hook": hook})
    warnings = []
    if not normalized:
        warnings.append("沒有可用標題候選，使用預設標題。")
        for warning in warnings:
            print(f"[Packaging] 警告：{warning}")
        return {
            "title": "加密市場焦點調查", "hook": "", "candidates": [],
            "qualified": False, "warnings": warnings,
            "selection_reason": "fallback_default",
        }

    def _is_qualified(item):
        overpromise = check_title_overpromise(item["title"])
        return (bool(item["hook"]) and len(item["title"]) <= VIDEO_TITLE_MAX_CHARS
                and overpromise["ok"] and check_title_no_hype(item["title"])["ok"])

    def _hook_leading(item):
        return bool(item["hook"]) and item["title"].startswith(item["hook"])

    hook_leading = [item for item in normalized if _hook_leading(item) and _is_qualified(item)]
    qualified = [item for item in normalized if _is_qualified(item)]
    if hook_leading:
        pool = hook_leading
        reason = "hook_leading_qualified"
    elif qualified:
        pool = qualified
        reason = "qualified_no_hook_lead"
        warnings.append("沒有鉤子在前且合格的候選，改選合格候選中最短者。")
    else:
        pool = sorted(normalized, key=lambda item: len(item["title"]))
        reason = "fallback_shortest"
        warnings.append("沒有 50 字以內、無誇大承諾且含鉤子的合格候選，改用最短候選並記錄警告。")
    frontloaded = [i for i in pool if check_title_frontload(i["title"])["ok"]]
    chosen = min(frontloaded or pool, key=lambda item: len(item["title"]))
    overpromise = check_title_overpromise(chosen["title"])
    if not overpromise["ok"]:
        warnings.append("選用標題含誇大承諾用語：" + "、".join(overpromise["flagged_phrases"]))
    if len(chosen["title"]) > VIDEO_TITLE_MAX_CHARS:
        warnings.append(f"選用標題 {len(chosen['title'])} 字，超過 50 字上限。")
    for warning in warnings:
        print(f"[Packaging] 警告：{warning}")
    return {
        "title": chosen["title"],
        "hook": chosen["hook"],
        "candidates": normalized,
        "qualified": _is_qualified(chosen),
        "warnings": warnings,
        "selection_reason": reason,
    }


def build_packaging_check(title, full_script, selection=None):
    """包裝 QA 匯總：標題長度、誇大承諾、標題與開頭口播一致性。

    任一項未通過即 publish_blocked=True；是否真的阻擋發布由上游決定。
    """
    selection = selection if isinstance(selection, dict) else {}
    consistency = check_title_content_consistency(title, full_script)
    overpromise = check_title_overpromise(title)
    title_chars = len(_clean_title_for_keywords(title))
    block_reasons = []
    if consistency["publish_blocked"]:
        block_reasons.append(consistency["reason"])
    if not overpromise["ok"]:
        block_reasons.append(overpromise["reason"])
    if title_chars > VIDEO_TITLE_MAX_CHARS:
        block_reasons.append(f"標題 {title_chars} 字，超過 50 字上限")
    frontload = check_title_frontload(title)
    opening_first = check_opening_conclusion_first(full_script)
    meta_check = check_no_meta_announcements(full_script)
    hook_check = check_hook_formula(selection.get("hook") or title)
    hype_check = check_title_no_hype(title)
    if not hype_check["ok"]:
        block_reasons.append(hype_check["reason"])
    if not meta_check["ok"]:
        block_reasons.append(meta_check["reason"])
    # 開頭不鋪陳閘門（Mo 2026-12-31，全部影片）：第一句情境/衝突、
    # 標題承諾開頭30秒兌現，鋪陳句擋下重寫（非警告級）。
    opening_no_preamble = check_opening_no_preamble(
        _opening_spoken_text(full_script), title)
    if not opening_no_preamble["ok"]:
        block_reasons.append("開頭不鋪陳閘門：" + opening_no_preamble["reason"])
    opening_structure = check_opening_evidence_structure(full_script)
    invalidation = check_invalidation_condition(full_script)
    counterpoint = check_counterpoint(full_script)
    # 訂閱 CTA 次數生產接線（2026-12-22 下午審計：check_subscribe_cta
    # 原本只有測試呼叫，長片 2-3 次規則寫進 prompt 卻從未在成品稿
    # 核對）。警告級：進 growth_warnings，不阻擋發布。
    subscribe_cta = check_subscribe_cta(full_script)
    # 笑話梗閘門（Mo 2026-12-26）：日報≥3鬥嘴+≥1冷笑話，標記計數，
    # 缺了擋下重寫（進 block_reasons，非警告級）。
    joke_flavor = check_joke_flavor(full_script, line="daily")
    if not joke_flavor["ok"]:
        block_reasons.append(joke_flavor["reason"])
    growth_warnings = [r["reason"] for r in (
        frontload, opening_first, hook_check,
        opening_structure, invalidation, counterpoint,
        subscribe_cta) if not r["ok"]]
    # 縮圖×標題兌現（合理性 (g) 2026-12-25 下午審計）：縮圖文字原
    # 不在 packaging check 內，通用兜底句/未查證數字/同文重複無人查。
    # 警告級進 growth_warnings，不擋出片；縮圖數字未查證另列欄位供
    # 逐幕證據判讀（事實硬擋待連續成品分布證明不誤報）。
    packaging_reasons = []
    try:
        from media.packaging_gate import (
            thumb_title_reasons, title_number_unit_reasons)
        packaging_reasons += title_number_unit_reasons(title)
        thumb_text = (selection.get("thumb_text")
                      or selection.get("thumbnail_hook") or "")
        if thumb_text:
            packaging_reasons += thumb_title_reasons(
                title, thumb_text, _opening_spoken_text(full_script),
                facts=selection.get("facts"))
    except Exception as exc:  # 檢查失敗不擋寫稿
        packaging_reasons.append(f"packaging_gate_error:{exc}")
    growth_warnings += packaging_reasons
    return {
        "title": title,
        "title_chars": title_chars,
        "title_frontload": frontload,
        "opening_conclusion_first": opening_first,
        "meta_announcements": meta_check,
        "hook_formula": hook_check,
        "title_no_hype": hype_check,
        "opening_evidence_structure": opening_structure,
        "invalidation_condition": invalidation,
        "counterpoint": counterpoint,
        "subscribe_cta": subscribe_cta,
        "joke_flavor": joke_flavor,
        "packaging_reasons": packaging_reasons,
        "growth_warnings": growth_warnings,
        "brand_prefix": f"【{BRAND_NAME}】",
        "series_subtitle": DAILY_SERIES_SUBTITLE,
        "selected_hook": selection.get("hook", ""),
        "selection_reason": selection.get("selection_reason", ""),
        "warnings": list(selection.get("warnings") or []),
        "overpromise": overpromise,
        "consistency": consistency,
        "publish_blocked": bool(block_reasons),
        "block_reasons": block_reasons,
    }


def repair_title_for_opening(ai_title, candidates, editorial_title, full_script):
    """選用標題關鍵詞不在開頭口播時，改用其他合格候選／總編輯標題。

    包裝標題在寫稿前選定，Gemini 寫稿未必把鉤子原句放進開頭
    （2026-12-19 run 50439615566：標題「恐慌指數摜破12！空頭真的
    勝券在握了嗎？」開頭口播沒有這兩組關鍵詞，整集被 publish
    gate 擋下未公開）。不放寬一致性閘門：依序試其他包裝候選與
    總編輯標題，第一個通過一致性＋無誇大＋無聳動者採用；全不
    過就保留原標題，讓閘門照常擋下（文不對題不得公開）。
    回傳 (title, repaired_from_or_None)。
    """
    def _passes(title):
        title = str(title or "").strip()
        return bool(title) and \
            check_title_content_consistency(title, full_script)["ok"] and \
            check_title_overpromise(title)["ok"] and \
            check_title_no_hype(title)["ok"]

    if _passes(ai_title):
        return ai_title, None
    pool = []
    for item in candidates or []:
        if isinstance(item, dict):
            pool.append(item.get("title"))
        else:
            pool.append(item)
    pool.append(editorial_title)
    for title in pool:
        title = str(title or "").strip()
        if title and title != ai_title and _passes(title):
            return title, ai_title
    return ai_title, None


def load_cached_script():
    if not reuse_script_enabled() or not os.path.isfile(SCRIPT_CACHE_PATH):
        return None
    try:
        with open(SCRIPT_CACHE_PATH, encoding="utf-8") as handle:
            cached = json.load(handle)
    except (OSError, json.JSONDecodeError) as error:
        print(f"[REUSE_SCRIPT] 快取讀取失敗，改走正常產稿：{error}")
        return None
    required = (
        "script_structure_version", "part1_raw", "part2_raw", "full_script", "ai_title", "video_title",
        "slide_news_details", "slide_news", "slide_24h_conditions",
        "dca_slide_caption", "dca_slide_body", "visual_slides", "slide_count",
    )
    if not isinstance(cached, dict) or cached.get("script_structure_version") != 5 or any(key not in cached for key in required):
        print("[REUSE_SCRIPT] 快取欄位不完整，改走正常產稿。")
        return None
    # 日期新鮮度守衛（安全底線）：只有今天寫的快取可以重用。過期或沒有
    # 日期欄位的快取一律拒絕，走正常產稿（Gemini 路線完全不動）。
    cache_date = cached.get(SCRIPT_CACHE_DATE_FIELD)
    if cache_date != _today_taipei_iso():
        print(
            "[REUSE_SCRIPT] 快取非今日劇本，拒絕重用並重新產稿："
            f"cache_date={cache_date!r}，today={_today_taipei_iso()}"
        )
        return None

    cached_script = str(cached.get("full_script") or "")
    # meta 宣告句守衛（Mo 2026-12-16）：快取旁白含「先講結論」等
    # 宣告句式一律拒絕重用，改走正常產稿（新 prompt 已禁用）。
    meta_found = find_meta_announcements(cached_script)
    if meta_found:
        print(f"[REUSE_SCRIPT] 快取旁白含 meta 宣告句 {meta_found}，拒絕重用並重新產稿。")
        return None
    cached_slides = cached.get("visual_slides")
    if not isinstance(cached_slides, list) or not cached_slides:
        print("[REUSE_SCRIPT] 快取缺少有效投影片清單，改走正常產稿。")
        return None
    cached_anchors = [int(value) for value in re.findall(r"\[SLIDE_(\d+)\]", cached_script)]
    expected_anchors = list(range(1, len(cached_slides) + 1))
    if cached_anchors != expected_anchors or int(cached.get("slide_count") or 0) != len(cached_slides):
        print(
            "[REUSE_SCRIPT] 快取逐頁錨點與投影片數量不一致，拒絕重用並重新產稿："
            f"expected={expected_anchors}, actual={cached_anchors}, "
            f"slides={len(cached_slides)}, declared={cached.get('slide_count')}"
        )
        return None
    cached_metrics = _slide_narration_metrics(cached_script, len(cached_slides))
    if len(cached_metrics) != len(cached_slides) or any(item.get("spoken_chars", 0) <= 0 for item in cached_metrics):
        print("[REUSE_SCRIPT] 快取含空白口播頁面，拒絕重用並重新產稿。")
        return None

    print("[REUSE_SCRIPT] 已載入 cache_last_script.json；逐頁錨點與口播完整性通過。")
    return cached


def save_cached_script(result):
    # 寫入時蓋上今天的日期（Asia/Taipei），供 load_cached_script 的新鮮度守衛判斷。
    result[SCRIPT_CACHE_DATE_FIELD] = _today_taipei_iso()
    with open(SCRIPT_CACHE_PATH, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(f"[REUSE_SCRIPT] 已備份劇本至 {SCRIPT_CACHE_PATH}（cache_date={result[SCRIPT_CACHE_DATE_FIELD]}）。")


def _merge_slide_expansions(full_script, additions, expected_anchors):
    """Append validated, source-grounded dialogue additions to their owning slide."""
    matches = list(re.finditer(r"\[SLIDE_(\d+)\]", full_script or ""))
    actual = [int(match.group(1)) for match in matches]
    if actual != list(expected_anchors):
        raise ValueError(
            f"原始逐字稿錨點不完整，無法安全擴寫：expected={list(expected_anchors)}, actual={actual}"
        )
    if not isinstance(additions, list):
        raise ValueError("逐頁擴寫結果必須是陣列。")
    by_slide = {}
    for item in additions:
        if not isinstance(item, dict):
            continue
        try:
            number = int(item.get("slide"))
        except (TypeError, ValueError):
            continue
        dialogue = str(item.get("dialogue") or "").strip()
        if number not in expected_anchors or not dialogue:
            continue
        if number in by_slide:
            raise ValueError(f"投影片 {number} 收到重複的擴寫段落。")
        by_slide[number] = dialogue
    missing = [number for number in expected_anchors if number not in by_slide]
    if missing:
        raise ValueError(f"逐頁擴寫缺少投影片：{missing}")
    output = []
    cursor = 0
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(full_script)
        output.append(full_script[cursor:match.end()])
        existing = full_script[match.end():end].rstrip()
        output.append(existing)
        output.append("\n" + by_slide[int(match.group(1))] + "\n")
        cursor = end
    output.append(full_script[cursor:])
    merged = "".join(output)
    merged_anchors = [int(value) for value in re.findall(r"\[SLIDE_(\d+)\]", merged)]
    if merged_anchors != list(expected_anchors):
        raise ValueError(f"逐頁擴寫改變錨點順序：{merged_anchors}")
    return merged


def generate_script(mdata, dca_data, config):
    cached = load_cached_script()
    if cached is not None:
        # B-R1：重用路徑也要補 _body_timeline。Gemini 路徑產稿時一定會跑
        # fill_slide_bodies_from_narration（:1223），渲染器硬性要求每張投影片
        # 帶非空 _body_timeline 且與揭示時間戳一一對應（media/main_renderer.py）。
        # Muse 寫的快取只有 title/body；不補這一步，主片在第一張投影片就拒絕輸出。
        # 補不上去的快取視為不可用，改走正常產稿（Gemini 路線不動），不讓整集死掉。
        try:
            fill_slide_bodies_from_narration(
                cached.get("visual_slides") or [], cached.get("full_script") or ""
            )
        except (RuntimeError, ValueError) as error:
            print(
                "[REUSE_SCRIPT] 快取補 _body_timeline 失敗，改走正常產稿："
                f"{error}"
            )
            cached = None
    if cached is not None:
        if not config["is_test"]:
            import daily_learner
            daily_learner.remember_catchphrases(cached.get("catchphrases"), is_test=False)
        cached_script = cached.get("full_script") or ""
        cached_slides = cached.get("visual_slides") or []
        for cached_index, cached_slide in enumerate(cached_slides, 1):
            if isinstance(cached_slide, dict):
                cached_slide.update(normalize_slide_design(cached_slide, cached_index))
        cached_entries = mdata.get("entries") or []
        news_rows = []
        for index, item in enumerate(cached_entries, 1):
            entry = item[1] if isinstance(item, tuple) and len(item) == 2 else item
            if isinstance(entry, dict):
                summary = clean_txt(entry.get("summary") or "")
                body = clean_txt(entry.get("full_text") or "")
                news_rows.append({
                    "index": index, "title": clean_txt(entry.get("title") or ""),
                    "summary_chars": len(summary), "full_text_chars": len(body),
                    "prompt_chars": len(body or summary[:300]), "has_full_text": bool(body),
                    "event_source_count": int(entry.get("event_source_count") or 1),
                    "event_cluster_size": int(entry.get("event_cluster_size") or 1),
                    "event_sources": list(entry.get("event_sources") or [entry.get("source_name") or ""]),
                })
        cached_matches = list(re.finditer(r"\[SLIDE_(\d+)\]", cached_script))
        cached_slide_rows = []
        for anchor_index, match in enumerate(cached_matches):
            slide_number = int(match.group(1))
            end = cached_matches[anchor_index + 1].start() if anchor_index + 1 < len(cached_matches) else len(cached_script)
            if 1 <= slide_number <= len(cached_slides):
                cached_slide_rows.append({
                    "big": cached_slides[slide_number - 1].get("title") or "",
                    "dialogue": [{"text": cached_script[match.end():end].strip()}],
                })
        cached_report = build_integrity_report(
            "daily_main",
            {"news_count": len(news_rows), "news": news_rows,
             "distinct_event_count": len(news_rows),
             "corroborated_event_count": sum(1 for row in news_rows if row["event_source_count"] > 1),
             "syndicated_articles_merged": sum(max(0, row["event_cluster_size"] - 1) for row in news_rows)},
            {"cache_hit": True, "spoken_chars": spoken_char_count(cached_script),
             "selected_slide_count": len(cached_slides), "slide_anchor_count": len(cached_matches),
             "tts_chars_pending": True, "tts_duration_pending": True},
            slides=cached_slide_rows,
            metadata={"cache_hit": True, "video_title": cached.get("video_title", "")},
        )
        cached["content_integrity"] = cached_report
        write_integrity_report(cached_report)
        cached_substantive = count_substantive_news(mdata.get("entries") or [])
        cached["substantive_news_count"] = cached_substantive
        cached["length_targets"] = compute_daily_length_targets(cached_substantive)
        cached_decision = daily_episode_should_publish(cached_substantive)
        cached["publish_decision"] = cached_decision
        cached["publish_recommendation"] = cached_decision["publish_recommendation"]
        cached["brand_name"] = BRAND_NAME
        cached["series_subtitle"] = DAILY_SERIES_SUBTITLE
        cached["packaging_check"] = build_packaging_check(
            cached.get("ai_title") or "", cached_script
        )
        cached["audience_feedback"] = read_audience_feedback()
        _attach_differentiation(
            cached, cached.get("ai_title") or "",
            [slide.get("title") or "" for slide in cached_slides if isinstance(slide, dict)],
            visual_queries=[slide.get("visual_query") or slide.get("broll_query") or ""
                            for slide in cached_slides if isinstance(slide, dict)],
        )
        return cached

    is_test = config["is_test"]
    show_dca = config["show_dca"]
    today_str = config["today_str"]
    entries = mdata["entries"]
    cur_p = mdata["cur_p"]
    btc_pct = mdata["btc_pct"]
    ma100d = mdata["ma100d"]
    ma200d = mdata["ma200d"]
    ma100w = mdata["ma100w"]
    ma200w = mdata["ma200w"]
    spot_prices = mdata["spot_prices"]
    cdata = mdata["cdata"]

    # 淡日閘門與浮動長度：依當日實質新聞篇數分檔，不再固定 4800 字／10 張。
    substantive_news_count = count_substantive_news(entries)
    length_targets = compute_daily_length_targets(substantive_news_count)
    publish_decision = daily_episode_should_publish(substantive_news_count)
    print(
        f"[Daily Length] 實質新聞 {substantive_news_count} 篇｜分檔 {length_targets['tier']}｜"
        f"{length_targets['min_chars']}–{length_targets['max_chars']} 字｜"
        f"{length_targets['min_slides']}–{length_targets['max_slides']} 張｜"
        f"{length_targets['duration_label']}｜發布建議：{publish_decision['publish_recommendation']}"
    )

    # 組裝新聞字串（優先引用抓到的完整正文 1,200～2,500 字細節）
    news_items = []
    for index, item in enumerate(entries):
        published_at, entry = (
            item if isinstance(item, tuple) and len(item) == 2
            else (datetime.now(), item)
        )
        title = clean_slide_title(clean_txt(entry.get("title")))
        pub_time = (
            published_at.strftime("%Y-%m-%d %H:%M")
            if hasattr(published_at, "strftime")
            else str(published_at)
        )
        full_text = entry.get("full_text")
        if full_text:
            content_desc = (
                f"【完整網頁新聞正文（真實細節、人物引述、機構數據與脈絡）】：\n{full_text}"
            )
        else:
            summary = clean_txt(entry.get("summary", "")).replace(chr(10), " ")[:300]
            content_desc = f"【新聞摘要】：\n{summary}"
        event_sources = entry.get("event_sources") or [entry.get("source_name") or "未標示來源"]
        corroboration = (
            f"\n交叉來源：{ '、'.join(str(name) for name in event_sources) }"
            f"（{int(entry.get('event_source_count') or len(event_sources))} 個來源；"
            f"同事件合併 {int(entry.get('event_cluster_size') or 1)} 則報導）"
        )
        news_items.append(
            f"{index + 1}. 【{title}】\n發布時間：{pub_time} CST"
            f"{corroboration}\n{content_desc}"
        )
    news_list = "\n\n".join(news_items)

    dca_report = dca_data.get("dca_report", "")
    dca_slide_body = dca_data.get("dca_slide_body", "")

    metric_lines = [
        f"- BTC 即時報價：{format_usd(cur_p)} USD (24H: {'+' if btc_pct >= 0 else ''}{btc_pct:.2f}%)",
        f"- 短中期均線：100日 {format_usd(ma100d)} | 200日 {format_usd(ma200d)}",
        f"- 長期週線：100週 {format_usd(ma100w)} | 200週 {format_usd(ma200w)}",
    ]
    for label, value in (
        ("波段結構", mdata.get("btc_technical_report")),
        ("ETH 波段結構", mdata.get("eth_technical_report")),
        ("BTC RSI 歷史", mdata.get("btc_oversold_report")),
        ("全網穩定幣總市值變化", mdata.get("stablecoin_report")),
        ("大戶與全體帳戶持倉代理", mdata.get("trader_position_report")),
        ("近30日現貨成交量", mdata.get("spot_volume_report")),
        ("鏈上轉帳活躍度代理", mdata.get("onchain_activity_report")),
        ("恐慌、回撤與成交量交叉判讀", mdata.get("chip_sentiment_report")),
        ("市場恐慌與貪婪指數", mdata.get("fear_report")),
        ("MVRV Z-Score", (mdata.get("mvrv") or {}).get("report")),
    ):
        bullet = _metric_bullet(label, value)
        if bullet:
            metric_lines.append(bullet)
    reference_block = _custom_reference_block(mdata.get("custom_references"))
    full_report = (
        f"【今日日期】：{today_str}\n【數據抓取時間】：{mdata['data_fetched_at']}\n"
        "【比特幣核心技術指標】\n"
        + "\n".join(metric_lines)
        + f"\n\n{dca_report}\n\n【主流幣即時報價與RSI掃描】\n{mdata['coins_summary']}\n\n"
        f"【近36小時通過時效驗證的焦點新聞（已合併同事件跨媒體報導；含前4則完整正文）】\n{news_list}\n\n編輯選稿規則：同一事件即使有多家媒體報導，也只作為一個新聞主題；優先分析有多個獨立來源交叉佐證、原始正文較完整、且對市場或協議有實質影響的事件。每則重要新聞至少交代「事件事實、關鍵數據或機制、影響路徑、反方／限制、仍待驗證之處」。不要把同一事件拆成多頁重複播報；也不可因新聞篇數較少就刪掉必要的技術背景。"
    )
    if reference_block:
        full_report += "\n\n" + reference_block
    full_report = sanitize_text(full_report)

    dca_performance_state = ""
    dca_prompt_guidance = ""
    dca_slide_caption = ""
    if show_dca and dca_data:
        usd_view = dca_data.get("usd_view") or {}
        pnl_usd = float(usd_view.get("current_value", 0) - usd_view.get("total_invested", 0))
        dca_performance_state, dca_prompt_guidance, dca_slide_caption = (
            dca_performance_guidance(pnl_usd)
        )

    show_format = choose_show_format()
    visual_style = visual_style_for_format(show_format.get("id"))
    print(f"[節目視覺模板] {show_format.get('title')}｜format={show_format.get('id')}｜style={visual_style}")
    visual_candidates = plan_daily_slides(mdata, show_dca, show_format, dca_slide_body)
    candidate_count = len(visual_candidates)
    dca_candidate_slot = next(
        (index for index, slide in enumerate(visual_candidates, 1) if slide.get("role") == "dca"),
        None,
    )

    # 候選卡只是素材池；實際張數、主題取捨與順序由本集總編輯重新決定。
    slide_slots = "；".join(
        f"{index}.{slide.get('role')}｜{slide['title']}｜圖表={slide.get('chart') or 'none'}"
        for index, slide in enumerate(visual_candidates, 1)
    )

    if show_dca:
        dca_prompt_section = (
            "【DCA 定投帳本播報要求】：由比特汪以第一人稱播報「比特汪的 BTC 定期定額模擬帳本」，"
            "清楚說明自2025年10月25日起，按節目設定每月25日模擬投入一筆固定美元部位，"
            "並非真實成交。只用一句話交代這項模擬規則，再報最近一次買進日期、BTC 美元價、"
            "該期美元投入、買進數量、累計美元投入、累計BTC（8位小數）、美元平均成本、"
            "目前美元總市值、未實現賺賠金額及百分比；不可遺漏或改寫帳本數字，禁止出現台幣。\n"
            f"目前績效狀態：{dca_performance_state}。\n"
            f"依狀態調整雙人互動：{dca_prompt_guidance}\n"
            "合規要求：強調這是長期分批建倉的模擬紀律示範，不構成投資建議；"
            "不鼓勵借貸、高槓桿或盲目追高殺低。不得保證獲利、回本或週期必然翻正。\n"
            f"帳本數字：{dca_report}\n"
        )
    else:
        dca_prompt_section = ""

    angle_title, vocab_line, recent_angles, angle_id = load_show_angle()
    catchphrase_line, catchphrases = sample_host_catchphrases()
    banned_terms = "、".join(EXCLUDED_PLATFORMS)
    mvrv_line = present_metric((mdata.get("mvrv") or {}).get("report"))
    mvrv_prompt = (
        f"【MVRV Z-Score】：{mvrv_line}。這是以 CoinMetrics 歷史市值與已實現市值、歷史市值標準差計算的 Z 分數；必須完整說出 Z-Score 名稱、實際數值、資料日期與區間判讀，不得稱為 MVRV 比率，也不得用回撤代理值替代。它不是買賣指令。\n"
        if mvrv_line else ""
    )

    common_rules = f"""【寫作鐵律｜資深加密資產研究與財經節目標準】
1. 證據先於觀點：每個重要結論都必須能回指本次輸入中的新聞、行情、鏈上指標、協議資料或歷史數據。來源名稱、日期、觀察期間、樣本與統計口徑只可使用已提供資訊；未提供者不得自行補造。
2. 事實分級：明確區分「已確認事實」「數據支持的解釋」「尚待驗證的推論」。不可把新聞標題當成原始證據，不可把相關性說成因果，不可把鏈上地址直接等同真實個人或機構。
3. 口徑檢查：交易所流入／流出不必然等於買進／賣出；TVL 不等於收入；交易量不等於真實需求；協議收入不必然歸代幣持有人；總供給、流通供給、解鎖與排放不可混用；質押毛收益不可直接當成扣除稀釋後的淨收益。
4. 依資產選擇研究方法，不堆砌指標：BTC 可在資料存在時檢查 ETF 資金流、長短期持有者、休眠供給、交易所淨流量、成本基礎、礦工經濟與衍生品槓桿；ETH 可檢查費用、銷毀、發行、質押、L2 活動與價值捕獲；SOL 可檢查真實交易需求、費用、應用收入、驗證者經濟與通膨；XRP 可區分支付／流動性用途、實際結算需求、託管供給與市場投機；ADA 可檢查開發活動、實際鏈上使用、DeFi、生態留存與質押經濟；其他資產依其協議特性選擇。以上只是研究方向，輸入沒有資料就完全不推測。
5. 數字必須有解釋：重要數字需說明時間範圍、比較基準、單位、代表意義及限制。不要連續兩句只報數字；比喻只在能幫助理解時使用，不得每個數字都硬塞比喻。
6. 反方審查：每個核心推論至少檢查一個合理替代解釋或可能推翻結論的證據。若沒有足夠資料支持反方，直接說明證據偏向與不確定性，不可為了平衡而捏造多空論點。
7. 結論有條件：說明目前證據支持什麼、尚有哪些未知，以及什麼新證據會使判斷改變。判斷句優先用「證據顯示……」「還需要觀察……」的報導語氣；主持人是報導與整理研究新聞的角色，不是給投資建議的財經專家。不得只喊看多、看空、給沒有依據的價格目標或把情境推演寫成預言。
8. 研究深度而非術語堆砌：依本集主題分析 Tokenomics、費用與收入、價值捕獲、鏈上活躍與留存、資金流、衍生品槓桿、流動性、治理、安全、競爭格局或宏觀環境；不相關或資料不足的維度不要硬塞。
9. 嚴禁萬用廢話：禁止「謹慎觀望」「注意風險」「投資需謹慎」「請自行評估」「市場瞬息萬變」等空話。風險必須說清楚觸發條件、傳導路徑或可能推翻原結論的證據。
10. 不得露出系統流程：口播禁止提及抓取失敗、API 異常、資料缺失、連線失敗等系統描述。輸入沒有的指標視為本集不採用，不猜測、不補值。
11. 敘事自由：不得套用固定三幕、固定段落數或每日固定節目流程。不得預設每集必須有行情快篩、多空辯論、鏈上分析、預測或定投結尾；由當日最重要的證據決定順序、比重與收束。
12. 口播自然：禁止早安、午安、晚安、大家好等時間問候；禁止「休息一下」「下一段」「前半段」「後半段」等製作流程字眼；不得在口播提及媒體或網站名稱。
13. 雙主播與頻道立場：女聲「以太喵」冷靜精準，擅長拆解證據、技術與風險；男聲「比特汪」熱情直率，擅長提出一般觀眾的直覺疑問。頻道支持比特幣長期發展與長期持有觀念，相關議題應自然表達此立場；不相關時不硬塞。支持比特幣不等於替比特幣掩蓋風險，也不預設 ETH 或其他資產必然好壞；最終判斷必須服從證據。兩位主持人是頻道精神核心：一逗一捧互相吐槽接梗。比特汪是逗哏，熱情直率、用一般觀眾的直覺疑問與比喻丟梗；以太喵是捧哏，冷靜接梗、吐槽一句再拆解證據（偶爾互換角色也可以）。全集至少 5 處明確逗捧互動：開頭 1 處、每個段落轉折至少 1 處、結尾 1 處；冷笑話點綴，笑點後用「……」停頓再由另一位接話。互動必須帶資訊（梗要扣住該段數據或結論），不是輪流朗讀、也不是為了搞笑犧牲專業。語氣詞與主持人對應：以太喵可說「喵」，比特汪說「汪」、絕不說「喵」；外國人名用中文譯名、不念英文名；話題切換要有橋接句。
14. 角色與禁忌詞：每句發言以「男：」或「女：」開頭，角色名後可接 [excited]、[serious]、[analytical] 或 [debate]，標籤不可念出。男主播唯一名稱是「比特汪」，禁止寫成「位元汪」或「位元犬」。禁止 HODL 縮寫。避開禁忌詞：{banned_terms}。
15. 金額與數字：所有價格、市值、成交量一律美元 USD，禁止台幣、NT$、TWD。BTC、ETH、SOL、ZEC 幣價取整數；XRP、ADA 保留小數點後 4 位；其他美元金額四捨五入至整數並加千分位。年份、百分比、比率、RSI、MVRV Z-Score 使用阿拉伯數字及原始精度。
16. 避免重複：同一觀點只完整解釋一次；後續必須增加新證據、因果或不同角度，不得換句話重述。
17. 簡報與口播同步：每個 [SLIDE_n] 後的口播直到下一錨點，只講該頁標題與同一主題的證據。先講清楚該頁主題，再說明事件、數據、機制與影響；不得把無關新聞、其他幣種或指標塞入同一頁。下一錨點出現時立即切換主題。
18. 輸出格式：只輸出雙人繁體中文純文字逐字稿，不要 Markdown、JSON、旁白說明或未要求的標題。
19. 數據算術與期間正規化（強制）：凡比較不同長度的累計期間（例如 30 日與 7 日），不得只比較累計總額就推論速度變快或變慢；必須先換算同單位的每日平均（期間總變化 ÷ 天數），並清楚區分「累計變化」與「每日變化率」。若 30 日與 7 日資料來自同一序列、同一統計口徑且端點相容，才可用 30 日總變化減去最近 7 日總變化推算前 23 日變化；再分別計算前 23 日與最近 7 日每日平均。必須核對加減乘除、百分比、比率、單位換算、期間長度與方向是否一致；若每日平均與累計變化方向不同，必須明確說明，不可寫成「減速」「加速」「腰斬」等相反結論。所有衍生數字須能由輸入資料重算；無法確認口徑或端點時，刪除衍生結論並說明限制，不得猜算。
21. Meta 宣告句、Hook 公式與開頭重點段說法（強制，Mo 2026-12-16）：{META_BAN_RULE}{HOOK_FORMULA_RULE}{KEY_POINT_RULE}{OPENING_TRANSITION_RULE}{BEGINNER_FRIENDLY_RULE}{SELF_LEARNING_RULE}{SUBSCRIBE_CTA_RULE}{JOKE_FLAVOR_RULE}
20. 單頁主題與時長（強制）：每個 [SLIDE_n] 只能涵蓋一個核心主題及其直接證據；當敘事從市場數據轉到另一則新聞、另一項協議、不同資產或不同因果機制時，必須新增投影片錨點，不得讓同一頁承載多個不相關主題。每頁口播以約 90～150 秒為目標；若同一主題需要更長篇幅，應依證據、機制、反方限制拆成不同子頁，並給每頁不同且具體的標題與合適版型。禁止為達最低頁數製造重複內容；若候選素材不足，只保留真正有證據支持的主題。"""


    target_length = (
        "測試模式約 200 字，保留全部投影片錨點，每頁至少一句有效對話"
        if is_test else
        f"全篇約 {length_targets['min_chars']:,} 至 {length_targets['max_chars']:,} 字，"
        "依主題重要性自由分配篇幅；不可平均分配各頁，也不可為達字數重複灌水"
    )

    # ── 步驟 A：總編輯建立本集專屬主題地圖 ───────────────────────────
    print("[腳本步驟 A] 總編輯建立本集專屬主題地圖，依事件決定敘事順序與比重...")
    # 觀眾數據回流：寫稿前讀檔，低 CTR 題目／包裝在總編輯去重區自動降權。
    audience_feedback = read_audience_feedback()
    brief_prompt = f"""你是【幣看深潛】的資深加密資產研究主管兼財經 YouTube 總編輯，具備區塊鏈協議、鏈上數據、Tokenomics、衍生品市場、宏觀流動性與財經敘事經驗。
你的第一責任不是把新聞講得刺激，而是判斷資料真正能證明什麼、不能證明什麼，再找出最值得觀眾理解的問題。請針對今日完整市場數據與焦點新聞建立本集專屬研究與編輯地圖；每集依證據重新選擇研究方法，不套用固定節目流程。

【NotebookLM／自動研究核對補充】
{config.get('research_context') or '本次沒有可用的額外研究核對資料；仍須嚴格依今日輸入資料寫作。'}
使用規則：
- 先辨識 research_provider、research_status、research_quality 與 citations；不可把 Gemini fallback 或單純來源同步說成 NotebookLM 已完成研究。
- 研究品質 status=pass 代表結構與引用可追溯性檢查通過，不代表事實已被證實；status=review 時只可當待核對線索，不可作為單獨事實依據。
- 將研究底稿用於選題、事件時間線、數據比較、反方解釋、因果流程與後續觀察指標；優先轉成能支撐敘事的視覺證據，而非照抄研究報告或逐條朗讀。
- 每個從研究底稿採用的重要數字／主張，都必須能回到今日完整輸入或可辨識的來源引用；若口徑、日期、單位或引用對不上，捨棄該主張或標示未知。
- 研究底稿與今日即時市場數據衝突時，不可自行混用；先辨識時間差、資料口徑與來源，再採用與本集觀察時間相符且可追溯的資料。
- 研究資料不足時，不得為了讓影片看起來深入而補造反方、事件關係、時間線或數字。
- Mini Story 核准旁白不受 Daily 研究底稿規則影響；本流程不得改寫其他節目的既有核准稿。

【今日切入視角】{angle_title}，只是分析透鏡，不是必須硬套的題目；若今日新聞或數據出現更強烈、可驗證的異常，優先以真實事件決定主軸。近 7 日已用視角（今日必須避免重複）：{recent_angles}。
【今日節目模式】{show_format.get("title")}（{show_format.get("id")}）。{show_format.get("instruction")}
【近 7 日內容去重規則】{_learning_prompt_line()}
【觀眾數據回流】{_audience_feedback_prompt_line(audience_feedback)}
【可自然帶入的術語】{vocab_line}
【雙主播口頭禪】{catchphrase_line}

{full_report}

請完成：
1. 找出今日最值得觀眾花時間的核心事件、數據異常或市場背離；若沒有重大事件，選擇最值得追查的一個問題，不得捏造。
2. 列出支持核心問題的關鍵證據，優先交叉驗證不同來源；注意來源是否為原始資料、統計口徑、時間範圍及資料延遲。若只有單一來源或來源品質有限，明確降低結論強度，不可把「至少兩個來源」當成形式門檻，也不可補造證據。
3. 對每個重要推論找出至少一個替代解釋或反證方向；特別避免把鏈上地址直接等同真實主體、把相關性說成因果、把協議使用量直接等同代幣價值。
4. 決定敘事應從哪個問題或事件開始、如何推進、在哪裡收束；不必包含傳統開場、行情快篩、多空辯論、預測或投資心法。
5. 從以下 {candidate_count} 個候選視覺素材中，依敘事需要挑選至少 {length_targets['min_slides']} 張（候選不足 {length_targets['min_slides']} 張時全數保留）並重新排序，不可為湊數選無關素材。每張回傳 source_slot 與具體 title，source_slot 不可重複，並指定 visual_type、composition、visual_query（英文具體搜尋詞，對應本頁事件／機制／數據）、visual_prompt、motion、overlay_text、emphasis_words。visual_type 僅可為 broll、photo、chart、infographic、native；嚴禁 vector、illustration、icon pack、flat vector、卡通插畫或抽象圖示。視覺素材一律優先真實事件影片／攝影照片；先搜尋影片，影片無合格素材時才搜尋真實照片並製作緩慢推鏡，不可用向量圖或插畫補位。composition 僅可為 full_bleed、split_panel、chart_support、none：真實事件影片與攝影照片預設必須使用 full_bleed，讓實景成為畫面主角；禁止把每一頁都做成「左側文字卡＋右側小影片」或「影片只當裝飾背景」。只有同時存在兩組必須並列比較的視覺證據時才使用 split_panel；原生圖表以 chart_support／none 為主。每頁採電影式視覺敘事：一個主視覺、一個清楚的編輯主標、最多 1～3 個短證據標註；避免把口播逐字稿搬上畫面、避免重複標題、避免堆疊圓角卡片。視覺要呈現事件的規模、風險、衝突或因果，不要只搜尋泛用的幣圈螢幕或交易員畫面。數據頁優先 chart 或 infographic；visual_query 不得只寫 bitcoin、crypto、finance 等泛詞。若本頁確實需要統計圖，額外提供 chart_spec，只能選用已存在的真實資料集：btc_price（BTC 日線收盤價）、eth_price（ETH 日線收盤價）、btc_rsi（BTC RSI 時序）、major_coin_24h（六大幣種 24H 漲跌幅）、btc_eth_relative（BTC/ETH 同期價格指數化比較）、stablecoin_mcap（穩定幣總市值日序列）、btc_spot_volume（BTC 現貨成交額日序列）、onchain_transfer_volume（估算鏈上交易量日序列）、onchain_transactions（鏈上交易筆數日序列）。chart_type 依資料結構選 line、bar 或 area；不可輸出自行估算的 points、數字或新資料集。資料集與本頁論點不直接相關時，chart_spec 留空或省略。 每張分鏡還必須輸出 layout_type、highlight_keywords、visual_elements：layout_type 只能是 quote_impact（金句主視覺）、versus_split（兩側觀點比較）、news_highlight（新聞佐證與重點標記）、metric_cards（2～4 張關鍵數據卡）、process_flow（有明確先後順序的流程圖）、timeline（事件時間線）、bar_comparison（同單位數據橫向比較）、metric_spotlight（單一關鍵數字主視覺）；highlight_keywords 必須是 1～3 個確實出現在本頁標題／正文／數據中的字詞或數字；visual_elements 必須依版型提供結構化內容。process_flow 必須提供 2～4 個 steps，每個 step 含 label 與 detail；versus_split 必須提供 left_title、left_points、right_title、right_points；左側固定呈現支持／看漲論點（綠色），右側固定呈現風險／反方論點（紅色）；news_highlight 必須提供 source、headline、excerpt、takeaway；metric_cards 必須提供 cards 陣列，每張含 label、value、trend、detail；timeline 必須提供 2～4 個 events，每個含 time、title、detail；bar_comparison 必須提供 2～4 個同一單位、同一統計期間且可直接比較的 bars，每個含 label、value、unit、period、detail，value 必須是可解析數字，所有 bars 必須使用完全相同的 unit 與 period，不得混用不同口徑；metric_spotlight 必須提供 label、value，可選 unit、comparison_label、comparison_value、comparison_unit、period、context；quote_impact 可提供 quote、supporting_points、speaker_tag（主播／講者標籤）與 asset_tag（幣種／主題標籤）。不得捏造來源、數字或對照立場；資料不足時改選 quote_impact。標題必須是完整、可獨立理解的編輯主標，直接點出本頁事件、核心衝突、關鍵數字或結論至少一項；不可只取原始新聞標題或口播句子的前 6～10 個字，不可用半句、泛稱或「市場焦點」等模板。標題以 8～18 個中文字為佳，採具體主詞＋事件／轉折／影響的結構；相鄰頁標題不得重複句型。候選素材：{slide_slots}。若本集啟用 DCA，必須保留候選編號 {dca_candidate_slot} 的模擬帳本圖卡。
6. narrative_flow 用自然語言描述本集實際敘事順序、主題間因果關係、哪些主題應深入、哪些只需帶過；不得用第一幕、第二幕、第三幕或任何固定段落數。
7. slide_news：最多 3 筆真正適合做新聞圖卡的新聞摘要；每筆必須提供 source_news_number（對應下方新聞清單編號）及 source_title（原始新聞標題），不可自行創造來源或把不同事件合併；沒有足夠新聞就回傳較少筆，不要硬湊。
8. slide_week：只有當今日資料足以支持未來 24 小時條件推演時才提供，最多 3 條；不適用時回傳空陣列。
9. 每日選題必須差異化，不可因固定數據欄位存在就每天照同一順序講恐慌指數、均線、六幣、新聞、多空和預測。
10. 建立 evidence_notes：列出 3～8 項本集真正用到的關鍵證據，每項標示「主張｜資料來源或輸入欄位｜日期/觀察期間｜統計口徑｜限制」。只能引用本次資料中實際存在的來源名稱與數字；來源未提供就寫明「來源標示未提供」，不得自行補來源。
11. 建立 counter_evidence：列出最有力的反方證據、替代解釋或可能推翻主結論的觀察；若目前沒有足夠反證，明確寫「尚無足夠資料判定」，不可為了平衡而捏造。
12. 建立 unknowns：列出會影響結論、但本次資料無法確認的關鍵未知；不要把系統抓取失敗或資料缺漏寫進口播。
13. 投影片文案必須有層次且具資訊量：主標是完整編輯標題，不得只是內文第一句的開頭；畫面不追求文字塞滿：每頁只保留 1 個主標與 1～3 個最能支撐論點的短證據，其他細節交給口播；能用大型數字、原生圖表、事件實景、時間軸或因果流程呈現時，優先使用視覺物件而不是文字卡。每個文字區塊仍須是有上下文的完整短語，不得只放孤立數字或殘句。版型需依內容在單一關鍵數字主視覺、同口徑橫向長條比較、事件時間線、因果流程、新聞證據、雙方論點、數據卡與重點引言間輪替，連續頁不得使用相同版型；鏡頭動態也不得連續重複，依場景主體選擇推近、拉遠、平移或視差，沒有明確理由時使用 auto 讓系統按頁序輪替。若有 2～4 個可比較且單位、期間一致的數值，優先 bar_comparison；單一最重要指標搭配基準值或解讀，優先 metric_spotlight；事件有明確日期或先後次序，優先 timeline；有因果步驟才用 process_flow。禁止把不同比例、不同期間或不同單位的數字放在同一長條圖；沒有可靠數據就不要畫圖，改用新聞證據或引言。主內容充分利用畫面中央可用區域，避免大面積空白，也不可為塞字而密密麻麻。
14. 建立 facts：本集真正用到、且能在今日輸入資料中找到的關鍵查證數字，3～12 項。每項含 value（純數字，不帶單位與逗號）、entity（主體，如 Bitwise、恐懼貪婪指數、比特幣）、period（資料期間，如 2026-11、24H、2026-12-24）、source（來源名稱，輸入未提供就寫 unknown）、unit（%、美元、億美元、顆等）、sign（方向：流入/上漲 1、流出/下跌 -1、無方向 0）、kind（index/percent_change/percent_share/price_usd/amount_usd/count 擇一）、published_period（公布期間與資料期間不同時才填，如 PCE 資料月 2026-11、公布月 2026-12）。只能列輸入中實際存在的數字，不得估算、不得把日期數字當指數值；查不到的欄位寫 unknown，不要編造。

只輸出合法 JSON：
{{
  "title": "32字內新聞級標題",
  "editorial_lead": "一句話核心主軸",
  "core_conflict": "最重要的矛盾或調查問題",
  "smart_money_intent": "有證據才提出資金意圖，否則留空",
  "bull_case": "有證據才提出多方論點，否則留空",
  "bear_case": "有證據才提出空方論點，否則留空",
  "opening_hook": "必填開場鉤子：衝突數字／事實＋一句疑問或評論（例：60.7%比特幣在虧損——這是底部，還是還沒跌完？），問題必須在片中真的回答",
  "hook_title": "Hook 卡主標：事實大字（衝突數字＋事件，12字內）",
  "hook_subtitle": "Hook 卡副標：疑問或評論一句（與 opening_hook 同一問題，片中必須回答）",
  "narrative_flow": "本集動態敘事流程與篇幅分配",
  "evidence_notes": "本集證據清單，標示資料來源、日期/期間、口徑與限制",
  "counter_evidence": "最強反方證據或替代解釋",
  "unknowns": "尚未能確認、會影響結論的關鍵未知",
  "slide_plan": [{{"source_slot": 1, "title": "完整編輯主標", "layout_type": "quote_impact|versus_split|news_highlight|metric_cards|process_flow|timeline|bar_comparison|metric_spotlight", "chart_spec": {{"dataset":"btc_price|eth_price|btc_rsi|major_coin_24h|btc_eth_relative|stablecoin_mcap|btc_spot_volume|onchain_transfer_volume|onchain_transactions","chart_type":"line|bar|area","title":"圖表標題","y_label":"縱軸單位","period":"統計期間"}}, "highlight_keywords": ["關鍵字或數字"], "visual_elements": {{"quote": "金句", "supporting_points": [], "speaker_tag": "以太喵", "asset_tag": "BTC", "left_title": "左側標題", "left_points": [], "right_title": "右側標題", "right_points": [], "source": "已提供來源", "headline": "新聞標題", "excerpt": "新聞佐證摘要", "takeaway": "核心結論", "cards": [{{"label": "指標", "value": "數值", "trend": "變化", "detail": "口徑"}}], "steps": [{{"label": "步驟", "detail": "說明"}}], "events": [{{"time": "日期/階段", "title": "事件", "detail": "影響"}}], "bars": [{{"label": "項目", "value": 12.5, "unit": "%", "period": "同一觀察期間", "detail": "統計口徑"}}], "label": "指標名稱", "value": "主數值", "unit": "%", "comparison_label": "比較基準", "comparison_value": "基準值", "comparison_unit": "%", "period": "觀察期間", "context": "數值解讀"}}, "visual_type": "broll|photo|chart|infographic|native", "composition": "full_bleed|split_panel|chart_support|none", "visual_query": "具體英文搜尋詞", "visual_prompt": "構圖與視覺主體描述", "motion": "auto|slow_zoom_in|slow_zoom_out|pan_left|pan_right|pan_up|pan_down|parallax|static", "overlay_text": "畫面重點短句", "emphasis_words": ["重點詞"], "transition": "fade|cut|dissolve|wipe"}}],
  "slide_news": [{{"source_news_number": 1, "source_title": "原始新聞標題", "slide_title": "圖卡標題", "positive": "有來源支持的事實", "risk": "限制或反方"}}],
  "slide_week": [],
  "facts": [{{"value": 10, "entity": "恐懼貪婪指數", "period": "2026-12-24", "source": "unknown", "unit": "", "sign": 0, "kind": "index", "published_period": ""}}]
}}"""

    brief_raw = call_gemini(brief_prompt, max_output_tokens=8192, timeout=120, json_mode=True)
    editorial_brief = _parse_editorial_brief(brief_raw, mdata, candidate_count)

    # 包裝先行：寫稿前先產 3 個標題候選再寫稿；測試模式不呼叫 Gemini，沿用總編輯標題。
    packaging_candidates = generate_title_candidates(editorial_brief, use_api=not is_test)
    packaging_selection = select_packaging_title(packaging_candidates)
    print(
        f"[Packaging] 選用標題：{packaging_selection['title']}｜"
        f"鉤子：{packaging_selection['hook']}｜{packaging_selection['selection_reason']}"
    )

    selected_plan = []
    used_slots = set()
    for item in editorial_brief.get("slide_plan") or []:
        if not isinstance(item, dict):
            continue
        try:
            source_slot = int(item.get("source_slot"))
        except (TypeError, ValueError):
            continue
        if source_slot < 1 or source_slot > candidate_count or source_slot in used_slots:
            continue
        slide = dict(visual_candidates[source_slot - 1])
        title = clean_slide_title(str(item.get("title") or slide.get("title") or ""))
        if title:
            slide["title"] = title
        for field in ("visual_type", "composition", "visual_query", "visual_prompt", "motion", "overlay_text", "emphasis_words", "transition", "layout_type", "highlight_keywords", "visual_elements", "chart_spec"):
            if field in item:
                slide[field] = item[field]
        # Explicit editorial layouts must survive the handoff into main_renderer;
        # otherwise normalize_slide_design treats the requested layout as inferred
        # and silently falls back to the legacy layout assigned upstream.
        if "layout_type" in item:
            slide["_layout_type_explicit"] = True
        selected_plan.append(slide)
        used_slots.add(source_slot)

    # 舊版或格式不完整的編輯 JSON 不會造成空簡報；只有完全沒有有效選項時才回退。
    if not selected_plan:
        selected_plan = [dict(slide) for slide in visual_candidates]
        used_slots = set(range(1, candidate_count + 1))
        print("總編輯 slide_plan 無有效選項，回退候選素材；不強制最低張數。")

    # 定投帳本是週期性固定資訊，只在該集有啟用時保留；不讓模型誤刪。
    if dca_candidate_slot and dca_candidate_slot not in used_slots:
        selected_plan.append(dict(visual_candidates[dca_candidate_slot - 1]))
        print("已將本集必要的 DCA 模擬帳本圖卡加入動態簡報。")

    # A daily main episode must not collapse to one or two slides merely
    # because the editorial model returned an over-aggressive shortlist.
    # Restore omitted source candidates in their original ranking until a
    # minimum narrative breadth is reached; never fabricate new subjects.
    # 最低張數依當日實質新聞分檔浮動（豐盛 10／一般 6／淡日 4），不硬湊。
    minimum_daily_slides = min(candidate_count, length_targets["min_slides"])
    if len(selected_plan) < minimum_daily_slides:
        for source_slot, candidate in enumerate(visual_candidates, 1):
            if source_slot in used_slots:
                continue
            selected_plan.append(dict(candidate))
            used_slots.add(source_slot)
            if len(selected_plan) >= minimum_daily_slides:
                break
        print(
            f"[Content Integrity] 編輯選題過度縮減：補回原始候選素材，"
            f"{len(selected_plan)}/{candidate_count} 張；最低保留 {minimum_daily_slides} 張。"
        )

    visual_plan = selected_plan
    slide_count = len(visual_plan)
    for index, slide in enumerate(visual_plan):
        slide["layout"] = assign_daily_layout(slide, index)
        slide.update(normalize_slide_design(slide, index + 1))
        slide["broll_query"] = assign_broll_query(slide)
    layout_mix = {}
    for slide in visual_plan:
        layout_name = str(slide.get("layout_type") or "unknown")
        layout_mix[layout_name] = layout_mix.get(layout_name, 0) + 1
    print(
        "[Daily Layout Mix] "
        + "｜".join(f"{name}:{count}" for name, count in sorted(layout_mix.items()))
    )
    storyboard = apply_storyboard(
        visual_plan,
        fallback_query_builder=lambda slide: slide.get("broll_query") or assign_broll_query(slide),
    )
    print(f"[Storyboard] schema=v{storyboard['schema_version']} scenes={storyboard['scene_count']}")
    editorial_brief["slide_titles"] = [slide["title"] for slide in visual_plan]
    slide_anchors = "；".join(
        f"[SLIDE_{index}]{slide['title']}" for index, slide in enumerate(visual_plan, 1)
    )
    print(f"[總編輯定調完成] 標題：{editorial_brief['title']} ｜ 核心主軸：{editorial_brief['editorial_lead']}")
    print(f"[核心矛盾] {editorial_brief['core_conflict']}")
    print(f"[動態敘事地圖] {editorial_brief.get('narrative_flow') or '依投影片主題順序自由展開'}")

    # ── 步驟 B：依動態主題地圖一次生成完整逐字稿 ───────────────────────
    print(f"[腳本步驟 B] 依本集主題地圖生成完整口播（{slide_count} 個同步錨點；{target_length}）...")
    script_prompt = f"""你是財經播客【幣看深潛】主編。請依本集專屬主題地圖，寫出完整、自然、有深度的雙人財經播客逐字稿。
篇幅要求：{target_length}。

【本集核心主軸】{editorial_brief.get('editorial_lead')}
【核心矛盾／調查問題】{editorial_brief.get('core_conflict')}
【編輯敘事地圖】{editorial_brief.get('narrative_flow')}
【總編輯證據備忘錄】{editorial_brief.get('evidence_notes') or '未提供獨立證據備忘錄；只能依下方原始資料分析。'}
【反方證據與替代解釋】{editorial_brief.get('counter_evidence') or '依現有資料審慎檢查，不可捏造反方。'}
【尚未確認的關鍵未知】{editorial_brief.get('unknowns') or '只標示會實質影響結論的未知，不補造數據。'}
【開場鉤子】{editorial_brief.get('opening_hook')}
【包裝標題與鉤子｜硬性】本集標題已定為「{packaging_selection.get('title')}」，鉤子句是「{packaging_selection.get('hook')}」。開頭前兩句口播（約 30 秒內）必須原句或近原句講出鉤子句的關鍵詞與衝突數字（例如標題寫「恐慌指數摜破12」，開頭就要講「恐慌指數摜破12」這組詞），讓觀眾點進來立刻聽到標題承諾的內容；鉤子的疑問必須在片中真的回答。不得只講同義改寫、不得把鉤子關鍵詞拖到後段才出現。
【開頭重排｜留存規則】{OPENING_CONCLUSION_RULE}
【雙主播口頭禪】{catchphrase_line}
【雙主持人互動節奏｜HOST_PERSONA_BIBLE 第 4 節】
對話依「比特汪逗哏丟梗提問→以太喵捧哏接梗吐槽→拆解證據→比特汪追問→以太喵補限制與反方→共同判斷」的節奏推進；開頭與段落轉折必須有逗捧互動，全集至少 5 處，每次互動都要推進理解，不是兩人輪流念稿。冷笑話只在不影響專業判斷處出現，笑點後寫「……」停頓，再由另一位主持人接一句自然反應（吐槽或接話），不要連續堆疊笑點；嚴肅風險段落不講冷笑話。判斷句用報導語氣：「證據顯示……」「還需要觀察……」，不得寫成專家給建議的口吻。不要使用 [pause] 標記，停頓只用「……」。
【可自然帶入術語】{vocab_line}
{mvrv_prompt}
{dca_prompt_section}

【本集必須對應的投影片主題，依序逐頁處理】：
{slide_anchors}

每個錨點必須且只能出現一次，嚴格依序。錨點要放在該頁第一句發言開頭（角色名與情緒標籤之後），例如「男：[analytical][SLIDE_1]...」。每個錨點後的口播只談該頁主題，直到下一個錨點才切換。每頁依資料重要性分配篇幅，不可平均分配；同一頁若證據豐富可深入拆解，若證據有限就精簡，不可用空話填滿。不可新增沒有對應投影片的新聞或指標段落。

【敘事自由度】不得將內容切成固定三幕或任何固定段落數。不得為了符合既定節目流程而硬塞行情快篩、多空辯論、鏈上分析、未來 24 小時預測、定投心法或固定收尾。某項內容只有在今日證據與主題確實需要時才可出現。可依本集題材採用調查報導、事件追蹤、數據拆解、歷史比較、機制教學、觀點辯論、風險情境或其他最合適的敘事方式；也可以混合使用。開場與結尾形式由內容決定。

{common_rules}

【數據與新聞資料庫】：
{full_report}

只輸出完整雙人逐字稿，不要說明、不要標題、不要 Markdown。"""

    full_script = str(call_gemini(script_prompt, max_output_tokens=16384, timeout=360)).strip()
    expected_anchors = list(range(1, slide_count + 1))
    actual_anchors = [int(value) for value in re.findall(r"\[SLIDE_(\d+)\]", full_script)]
    if actual_anchors != expected_anchors:
        print(
            f"完整逐字稿錨點驗收未通過：expected={expected_anchors}, actual={actual_anchors}；"
            "重新生成完整稿一次，不自動補塞錨點。"
        )
        retry_prompt = f"""{script_prompt}

【上次生成未通過分鏡驗收】
必須且只能依序出現以下錨點：{ "、".join(f"[SLIDE_{n}]" for n in expected_anchors) }。
上次實際錨點：{actual_anchors}。
請重新生成完整逐字稿，逐頁對應每一個錨點，不可省略、重複或改序。不要把稿件拆成固定幕數。"""
        full_script = str(call_gemini(retry_prompt, max_output_tokens=16384, timeout=360)).strip()
        actual_anchors = [int(value) for value in re.findall(r"\[SLIDE_(\d+)\]", full_script)]
    if actual_anchors != expected_anchors:
        print(
            f"第二次生成仍未通過錨點驗收：expected={expected_anchors}, actual={actual_anchors}；"
            "啟動獨立 OpenRouter 修復，不直接把重複錨點交給剪輯流程。"
        )
        repair_prompt = f"""{script_prompt}

【最終分鏡結構修復】
以下是上次生成的完整逐字稿，但錨點有重複或缺漏。請重新整理並輸出完整逐字稿。
必須且只能依序出現以下錨點，每個恰好一次：
{"、".join(f"[SLIDE_{n}]" for n in expected_anchors)}
不得新增任何其他 [SLIDE_n]，不得把錨點放在引用、說明或程式碼中。
每個錨點後必須有該頁完整雙人對話，保留事實與數據，不可把不同頁內容合併。
【待修復原稿】
{full_script}
只輸出修復後的完整逐字稿，不要解釋。"""
        try:
            repaired_script = _call_openrouter_fallback(
                repair_prompt, max_output_tokens=16384, timeout=360
            )
            repaired_script = str(repaired_script or "").strip()
            repaired_anchors = [
                int(value) for value in re.findall(r"\[SLIDE_(\d+)\]", repaired_script)
            ]
            if repaired_anchors == expected_anchors:
                full_script = repaired_script
                actual_anchors = repaired_anchors
                print("[OpenRouter 錨點修復] 通過：每個分鏡錨點恰好一次且順序正確。")
            else:
                print(
                    "[OpenRouter 錨點修復] 未通過，拒絕使用不完整稿件："
                    f"expected={expected_anchors}, actual={repaired_anchors}"
                )
        except Exception as error:
            print(f"[OpenRouter 錨點修復] 服務失敗：{error}")

    if actual_anchors != expected_anchors:
        raise RuntimeError(
            "完整逐字稿分鏡錨點缺失、重複或順序錯誤，停止製作以避免口播與簡報錯位。"
            f" expected={expected_anchors}, actual={actual_anchors}"
        )

    total_chars = _spoken_chars(full_script)
    if not is_test and total_chars < length_targets["min_chars"]:
        missing_chars = length_targets["min_chars"] - total_chars
        per_slide_chars = max(120, -(-missing_chars // slide_count))
        print(
            f"完整逐字稿目前 {total_chars} 字，低於本檔最低 {length_targets['min_chars']:,} 字；"
            "改採逐頁增補，保留已驗證的原始分鏡，不再整篇重寫。"
        )
        expansion_prompt = f"""你是《幣看深潛》的資深財經研究主筆。請對已通過錨點驗收的逐字稿做「逐頁內容增補」，不可重寫原稿。

【硬性任務】
- 原稿目前 {total_chars} 個口播字元，至少還需要 {missing_chars} 字；請額外產生 {missing_chars}～{missing_chars + 600} 字的有效增補內容。
- 每張投影片都必須提供一段新增雙人對話，每段約 {per_slide_chars}～{per_slide_chars + 150} 個中文字元；內容只屬於該頁，且必須直接補足該頁原本未充分解釋的證據、技術機制、因果路徑、反方或限制。
- 只能使用下方原始研究資料與已提供稿件，不可新增未提供的數字、來源或事實；不可重複改寫既有段落、不可灌水。
- 每段以「男：」或「女：」開頭，可適量使用 [analytical]、[serious]、[debate] 語氣標記。
- 不要輸出 [SLIDE_n] 錨點，不要輸出完整原稿，只輸出 JSON。

【JSON 格式】
{{"slide_additions":[{{"slide":1,"dialogue":"男：[analytical]... 女：[serious]..."}}]}}

【既有逐字稿】
{full_script}

【本集原始資料與證據】
{full_report}

只輸出完整合法 JSON。"""

        try:
            expansion_raw = str(call_gemini(
                expansion_prompt, max_output_tokens=12000, timeout=360, json_mode=True
            )).strip()
            cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", expansion_raw, flags=re.I)
            payload_start = cleaned.find("{")
            payload_end = cleaned.rfind("}")
            if payload_start < 0 or payload_end <= payload_start:
                raise ValueError("逐頁擴寫沒有回傳完整 JSON 物件")
            expansion_data = json.loads(cleaned[payload_start:payload_end + 1])
            full_script = _merge_slide_expansions(
                full_script, expansion_data.get("slide_additions"), expected_anchors
            )
            expanded_chars = _spoken_chars(full_script)
            added_chars = expanded_chars - total_chars
            print(f"[逐頁口播增補] 新增 {added_chars} 字；總計 {expanded_chars} 字。")
            if expanded_chars < length_targets["min_chars"]:
                raise ValueError(
                    f"逐頁增補後仍只有 {expanded_chars} 字，未達本檔最低 {length_targets['min_chars']:,} 字門檻"
                )
            total_chars = expanded_chars
        except Exception as error:
            raise RuntimeError(
                f"每日主片口播完整性驗收失敗：原稿 {total_chars} 字，"
                f"逐頁增補未能產生至少 {length_targets['min_chars']:,} 字的完整稿；{error}"
            ) from error

    full_script = silence_gap_leaks(normalize_long_term_terms(full_script))
    _ensure_slide_anchors(full_script, slide_count)

    # A healthy total word count can still hide nearly empty slides. Repair only
    # thin sections once, preserving the validated anchor order and all source facts.
    slide_narration_metrics = _slide_narration_metrics(full_script, slide_count)
    thin_slides = [
        item for item in slide_narration_metrics
        if item["spoken_chars"] < 80
    ]
    if not is_test and thin_slides:
        thin_labels = "、".join(
            f"第{item['slide_number']}頁（{item['spoken_chars']}字）"
            for item in thin_slides
        )
        print(f"[Slide Coverage] 偵測到口播過薄頁面：{thin_labels}；啟動一次定點補強。")
        coverage_repair_prompt = f"""{script_prompt}

【逐頁口播完整性補強】
整份稿件總字數可能已達標，但以下投影片的實際口播不足 80 字：{thin_labels}。
請只針對這些頁面補上與該頁標題直接相關的來源事實、數據／技術機制、影響路徑與限制；
不得加入新事件、不得重複其他頁內容、不得捏造來源或數字。
其他頁面盡量保留原稿。最重要：完整輸出全稿，所有 [SLIDE_n] 錨點必須各出現一次且順序不變。
【原始完整逐字稿】
{full_script}
只輸出修訂後的完整逐字稿，不要解釋。"""
        try:
            repaired = str(
                call_gemini(coverage_repair_prompt, max_output_tokens=16384, timeout=360)
            ).strip()
            repaired_anchors = [
                int(value) for value in re.findall(r"\[SLIDE_(\d+)\]", repaired)
            ]
            if repaired_anchors == expected_anchors:
                repaired = silence_gap_leaks(normalize_long_term_terms(repaired))
                repaired_metrics = _slide_narration_metrics(repaired, slide_count)
                remaining_thin = [
                    item for item in repaired_metrics if item["spoken_chars"] < 80
                ]
                if not remaining_thin:
                    full_script = repaired
                    slide_narration_metrics = repaired_metrics
                    print("[Slide Coverage] 定點補強通過：每頁至少 80 字有效口播。")
                else:
                    print(f"[Slide Coverage] 補強後仍有薄頁：{remaining_thin}；保留原稿並拒絕放行。")
            else:
                print(
                    "[Slide Coverage] 補強稿錨點不合格，拒絕覆蓋原稿："
                    f"expected={expected_anchors}, actual={repaired_anchors}"
                )
        except Exception as error:
            print(f"[Slide Coverage] 定點補強失敗：{error}")
        if any(item["spoken_chars"] < 80 for item in slide_narration_metrics):
            raise RuntimeError(
                "每日主片逐頁口播完整性驗收失敗：至少一頁少於 80 字；"
                f"metrics={slide_narration_metrics}"
            )

    # 舊欄位保留給既有快取與外部流程相容；僅按字元位置切分，不代表節目段落或固定結構。
    split_anchor = max(1, (slide_count + 1) // 2)
    split_match = re.search(rf"\[SLIDE_{split_anchor}\]", full_script)
    split_at = split_match.start() if split_match else len(full_script) // 2
    part1_raw = full_script[:split_at].strip()
    part2_raw = full_script[split_at:].strip()
    part3_raw = ""
    print(f"=== 動態主題逐字稿完成！總字數：{_spoken_chars(full_script)} 繁中字 ===")
    if not is_test:
        _log_length_gate(_spoken_chars(full_script), "每日動態主題逐字稿")

    # ── 後處理與整合：沿用上方已完成錨點驗收的完整逐字稿 ────────────────
    slide_news_details = _pad_slide_news(editorial_brief.get("slide_news"), mdata)
    for item in slide_news_details:
        item["slide_title"] = silence_gap_leaks(item.get("slide_title"))
        item["positive"] = silence_gap_leaks(item.get("positive"))
        item["risk"] = silence_gap_leaks(item.get("risk"))
    slide_news = [
        f"利多：{item['positive']}；風險：{item['risk']}"
        for item in slide_news_details
    ]

    editorial_lead = editorial_brief.get("editorial_lead") or suggest_editorial_lead(mdata)
    if any(banned in editorial_lead for banned in BANNED_SLIDE_TITLES):
        editorial_lead = suggest_editorial_lead(mdata)

    # 包裝先行選出的標題優先；沒有合格候選時回退總編輯標題。品牌前綴統一為【幣看深潛】。
    ai_title = silence_gap_leaks(sanitize_text(packaging_selection.get("title") or editorial_brief.get("title") or editorial_lead or "加密市場焦點調查"))
    if not ai_title:
        ai_title = editorial_lead or "加密市場焦點調查"
    ai_title, _repaired_from = repair_title_for_opening(
        ai_title, packaging_selection.get("candidates"),
        editorial_brief.get("title"), full_script)
    if _repaired_from:
        print(f"[Packaging] 選用標題關鍵詞未進開頭口播，改用通過一致性"
              f"檢查的標題：{_repaired_from} -> {ai_title}")
    video_title = f"【{BRAND_NAME}】{ai_title} ({today_str})"

    slide_24h_conditions = _pad_slide_week(editorial_brief.get("slide_week"), mdata)
    cleaned_week = []
    for item in slide_24h_conditions:
        cleaned = silence_gap_leaks(item)
        if cleaned:
            cleaned_week.append(cleaned)
    slide_24h_conditions = cleaned_week or list(slide_24h_conditions)

    slide_titles = align_slide_titles(
        editorial_brief.get("slide_titles"),
        [slide["title"] for slide in visual_plan],
    )
    for slide, title in zip(visual_plan, slide_titles):
        slide["title"] = title
    # 笑話梗標記先計數（packaging_check 內含閘門），再剝除標記，
    # 之後 full_script 進簡報/TTS/字幕都不帶內部標記。
    packaging_check = build_packaging_check(ai_title, full_script, packaging_selection)
    full_script = strip_joke_markers(full_script)
    fill_story_slide_bodies(visual_plan, editorial_lead, slide_news_details, slide_24h_conditions)
    fill_slide_bodies_from_narration(visual_plan, full_script)
    opening_hook = editorial_brief.get("opening_hook") or _opening_hook(full_script)
    hook_title = str(editorial_brief.get("hook_title") or "").strip()
    hook_subtitle = str(editorial_brief.get("hook_subtitle") or "").strip()
    if not hook_title or not hook_subtitle:
        from media.branding import split_hook_title as _split_hook
        _main, _sub = _split_hook(opening_hook or ai_title)
        hook_title = hook_title or _main
        hook_subtitle = hook_subtitle or _sub

    result = {
        "script_structure_version": 5,
        "part1_raw": part1_raw,
        "part2_raw": part2_raw,
        "part3_raw": part3_raw,
        "full_script": full_script,
        "ai_title": ai_title,
        "video_title": video_title,
        "yt_title": _generate_yt_title(mdata, editorial_brief, full_script, is_test),
        "yt_highlights": _generate_yt_highlights(mdata, editorial_brief, slide_titles, is_test),
        "yt_chapters": _generate_yt_chapters(full_script, slide_titles),
        "slide_news_details": slide_news_details,
        "slide_news": slide_news,
        "slide_24h_conditions": slide_24h_conditions,
        "dca_slide_caption": dca_slide_caption,
        "dca_slide_body": dca_slide_body,
        "angle_id": angle_id,
        "angle_title": angle_title,
        "editorial_lead": editorial_lead,
        "core_conflict": editorial_brief.get("core_conflict") or "",
        "slide_titles": slide_titles,
        "visual_slides": visual_plan,
        "storyboard": storyboard,
        "slide_count": len(visual_plan),
        "format_id": show_format.get("id") or "",
        "format_title": show_format.get("title") or "",
        "visual_style": visual_style,

        "opening_hook": opening_hook,
        "hook_title": hook_title,
        "hook_subtitle": hook_subtitle,
        "catchphrases": catchphrases,
        # 品牌與分檔／包裝 QA：上游（build_and_upload.py）依此決定是否發布。
        "brand_name": BRAND_NAME,
        "series_subtitle": DAILY_SERIES_SUBTITLE,
        "substantive_news_count": substantive_news_count,
        "length_targets": length_targets,
        "publish_decision": publish_decision,
        "publish_recommendation": publish_decision["publish_recommendation"],
        "packaging_title_candidates": packaging_selection.get("candidates") or [],
        "packaging_check": packaging_check,
        "audience_feedback": audience_feedback,
        # explicit facts（查證數字結構化供給）：隨 cache 保存，
        # renderer 附到 segment 供 fact 一致性 report 對照；
        # 空清單時下游退回 semantic_numbers，不擋出片。
        "facts": editorial_brief.get("facts") or [],
    }
    _attach_differentiation(
        result, ai_title, slide_titles,
        visual_queries=[slide.get("visual_query") or slide.get("broll_query") or ""
                        for slide in visual_plan],
    )

    source_news_rows = []
    for index, item in enumerate(entries, 1):
        entry = item[1] if isinstance(item, tuple) and len(item) == 2 else item
        if not isinstance(entry, dict):
            continue
        summary_text = clean_txt(entry.get("summary") or "")
        body_text = clean_txt(entry.get("full_text") or "")
        source_news_rows.append({
            "index": index,
            "title": clean_slide_title(clean_txt(entry.get("title") or "")),
            "summary_chars": len(summary_text),
            "full_text_chars": len(body_text),
            "prompt_chars": len(body_text or summary_text[:300]),
            "has_full_text": bool(body_text),
            "event_source_count": int(entry.get("event_source_count") or 1),
            "event_cluster_size": int(entry.get("event_cluster_size") or 1),
            "event_sources": list(entry.get("event_sources") or [entry.get("source_name") or ""]),
        })
    anchor_matches = list(re.finditer(r"\[SLIDE_(\d+)\]", full_script))
    slide_report_rows = []
    for anchor_index, match in enumerate(anchor_matches):
        slide_number = int(match.group(1))
        segment_end = (
            anchor_matches[anchor_index + 1].start()
            if anchor_index + 1 < len(anchor_matches) else len(full_script)
        )
        segment = full_script[match.end():segment_end].strip()
        if 1 <= slide_number <= len(visual_plan):
            slide_report_rows.append({
                "big": visual_plan[slide_number - 1].get("title") or "",
                "dialogue": [{"text": segment}],
                "source_sections": [],
            })
    integrity_report = build_integrity_report(
        "daily_main",
        {"news_count": len(source_news_rows), "news": source_news_rows,
         "research_prompt_chars": len(full_report)},
        {"prompt_input_chars": len(full_report), "candidate_slide_count": candidate_count,
         "selected_slide_count": len(visual_plan),
         "selected_candidate_ratio": round(len(visual_plan) / max(1, candidate_count), 4),
         "spoken_chars": spoken_char_count(full_script), "target_chars": target_length,
         "slide_anchor_count": len(anchor_matches),
         "minimum_slide_spoken_chars": min((item["spoken_chars"] for item in slide_narration_metrics), default=0),
         "thin_slide_count": sum(1 for item in slide_narration_metrics if item["spoken_chars"] < 80),
         "tts_chars_pending": True, "tts_duration_pending": True},
        slides=slide_report_rows,
        metadata={"format_id": show_format.get("id") or "",
                  "source_candidate_titles": [slide.get("title", "") for slide in visual_candidates],
                  "selected_titles": slide_titles},
    )
    result["content_integrity"] = integrity_report
    write_integrity_report(integrity_report)

    # 輸出完整逐字稿到 transcript.txt 供 Releases 與預覽
    try:
        with open("transcript.txt", "w", encoding="utf-8") as f:
            f.write(f"【節目標題】：{video_title}\n")
            f.write(f"【系列】：{DAILY_SERIES_SUBTITLE}\n")
            f.write(f"【發布建議】：{publish_decision['publish_recommendation']}（{publish_decision['reason']}）\n\n")
            f.write(f"【總編輯核心主軸】：{editorial_lead}\n")
            f.write(f"【盤面核心矛盾】：{editorial_brief.get('core_conflict', '')}\n")
            f.write(f"【聰明錢意圖】：{editorial_brief.get('smart_money_intent', '')}\n\n")
            f.write("【逐字稿全文】：\n")
            f.write(full_script)
            f.write("\n")
    except Exception as e:
        print(f"寫入 transcript.txt 略過：{e}")

    save_cached_script(result)
    if not is_test:
        import daily_learner
        daily_learner.remember_catchphrases(catchphrases, is_test=False)
    return result


def generate_tutorial_script(lesson, reference_note, config):
    """依題目複雜度動態規劃段落的常青教學稿。快取命中時不呼叫 Gemini。"""
    cached = _load_tutorial_cache()
    if cached is not None:
        if not bool(config.get("is_test")):
            import daily_learner
            daily_learner.remember_catchphrases(cached.get("catchphrases"), is_test=False)
        cached_cards = cached.get("cards") or []
        cached_report = build_integrity_report(
            "tutorial",
            {"lesson_title": lesson.get("title") or "",
             "core_concept_count": len(lesson.get("core_concepts") or []),
             "reference_note_chars": len(reference_note or "")},
            {"cache_hit": True, "normalized_spoken_chars": int(cached.get("char_count") or 0),
             "section_count": len(cached.get("sections") or []), "card_count": len(cached_cards),
             "tts_chars_pending": True, "tts_duration_pending": True},
            slides=[{"big": card.get("card_title") or "", "dialogue": card.get("lines") or []}
                    for card in cached_cards if isinstance(card, dict)],
            metadata={"cache_hit": True, "title": cached.get("title", "")},
        )
        cached["content_integrity"] = cached_report
        write_integrity_report(cached_report)
        return cached
    is_test = bool(config.get("is_test"))
    concepts = "；".join(lesson.get("core_concepts") or [])
    myths = "；".join(lesson.get("common_misconceptions") or [])
    length_rule = (
        "測試模式：段落數完全依題目需要決定，可為 1 到 8 段；每段簡短呈現，總長約 200 字。"
        if is_test else
        "正式版口播合計 5,800 到 6,500 字，段落數由題目複雜度決定。Shorts 口播 45 到 55 秒，約 180 到 230 字。"
    )
    catchphrase_line, catchphrases = sample_host_catchphrases()
    prompt = f"""你是【幣看深潛｜系統教學】主編。請為比特汪與以太喵寫一集常青教學，不要寫成每日新聞。
【雙主播口頭禪、角色聖經與頻道立場】{catchphrase_line}
每集自然呈現以太喵的冷靜拆解與比特汪的熱情追問，至少一處有意義的雙人交鋒；當課題涉及比特幣長期價值、長期持有、熊市或重大風險時，自然融入頻道支持比特幣長期發展的觀點，通常一次即可，不得保證獲利或必然創新高。不得透露主理人個人持倉與交易細節。
課號：{lesson.get("ep_id")}
系列：{lesson.get("series")}
題目：{lesson.get("title")}
核心知識：{concepts}
常見誤區：{myths}
資料邊界：{reference_note}
{length_rule}
請先依題目知識範圍與複雜度自行決定必要的段落數（1 到 8 段皆可，沒有必要就不要湊數），段落標題、順序、深度與篇幅皆由內容決定；不得套用固定段落順序，也不得要求每段相同句數。另外獨立輸出 18 到 30 張圖卡，每張 2 到 4 句口播，張數依知識點數量決定。
每一張圖卡必須自帶完整欄位，禁止拿口播半句當標題：card_title 是 8 到 16 字的完整知識標題；hero_stat 是本頁核心數據或 4 到 10 字金句，例如「170 萬顆遠古沉睡幣」「UTXO 帳本機制」；bullet_points 是 2 到 3 條、每條 4 到 15 字的極簡短詞（1 個視覺符號 ＋ 4～8 字短詞 ＋ 1 個核心數字或對比箭頭，如 15 分鐘 ➔ 6 秒），禁止超過 15 字。三個欄位都要是完整語意，不能停在「也就是說」這類半截句。
{SUBSCRIBE_CTA_RULE}{JOKE_FLAVOR_RULE}
每張卡片另須輸出 visual_type（broll/photo/chart/infographic/native）、composition（full_bleed/split_panel/chart_support/none）、visual_query（精確英文畫面搜尋詞）、visual_prompt（真實場景主體與構圖）、motion（auto/slow_zoom_in/slow_zoom_out/pan_left/pan_right/pan_up/pan_down/parallax/static）、overlay_text（不超過 48 字的補充重點）、emphasis_words（最多 5 個短詞）。禁止 vector、illustration、icon pack、卡通或抽象向量素材；優先真實事件影片，影片找不到時使用對應主題的真實照片並做慢速推鏡。真實影片與照片預設 full_bleed，讓實景成為主畫面；禁止每頁固定「文字卡＋右側小素材」或把影片只當裝飾。只有真正需要左右同時比較的兩組證據才用 split_panel。圖表卡以 chart 作為主視覺，步驟教學用時間軸／動作順序呈現，迷思比較以無卡片邊框的左右對照字體呈現。畫面最多保留一個主標與 1～3 個短證據，不得將口播全文貼在畫面。card_title 必須是 8～16 字的完整知識標題，直接說明本頁要回答的問題或結論，禁止截取口播開頭或用半句充當標題。不得只輸出 bitcoin、crypto、finance 等泛用搜尋詞。鏡頭動態必須依畫面主體選擇，連續卡片不可重複同一種動態；沒有明確理由時使用 auto，交由系統按頁序輪替。
開頭可依題目特性選擇問題、案例或反直覺事實，不強制使用鉤子。免責聲明「本集是公開資訊整理，不構成投資建議」自然放在適當位置。
【專業教學與研究標準】先釐清概念的定義、運作機制、歷史背景、經濟誘因及實際限制，再轉成一般觀眾聽得懂的解釋。區分協議規格、實際部署、真實使用與市場敘事，不得把白皮書承諾寫成已實現成果。涉及 Tokenomics 時，分清總供給、流通供給、解鎖、排放、銷毀、質押毛收益與扣除稀釋後的淨效果；涉及鏈上指標時，說明指標能證明及不能證明的事。重要歷史事件與數據只使用資料邊界內可支持的內容；不確定或存在不同說法時，明確說明爭議，不自行補造。
【反方與知識密度】禁止空泛重複。依各段主題選擇最適合的技術機制、歷史證據、數據比較或雙人交鋒；主動指出常見誤解、適用條件及至少一項重要限制。生活比喻只在能幫助理解時使用，不能取代真實機制。資料不足的面向不可以硬湊，也不要求每段都塞入相同種類的素材。
鐵律：繁體中文。角色只有比特汪與以太喵，男主播唯一名稱就是「比特汪」，嚴禁寫成「位元汪」「位元犬」或把 Bitcoin 譯成「位元」；台詞以「男：」或「女：」開頭。美元金額一律整數加千分位，例如 $1、$35,000、$95,000。禁止小數金額、台幣、NT$、TWD。禁止 HODL、媒體名、交易所名，以及把 AI 當主題或字眼。可在角色名後加 [excited]、[serious]、[analytical]、[debate]，標籤只供配音，不要出現在 card_title、hero_stat、bullet_points。不承諾獲利，不鼓勵槓桿或借貸。禁止編造今日即時價格；價格帶若出現，必須說是早期週期區間示意或結構示意，不是即時普查。禁止說抓不到資料、無法取得數據、資料缺失或連線失敗。
只輸出一個 JSON，不要 Markdown。格式：
{{"title":"32字內標題","sections":[{{"title":"段名","bullets":["重點1","重點2","重點3"],"narration":"男：[analytical]...\\n女：[serious]..."}}],"cards":[{{"card_title":"完整標題","hero_stat":"核心金句","bullet_points":["完整要點一","完整要點二"],"visual_type":"broll","composition":"full_bleed","visual_query":"ethereum validator staking facility server racks","visual_prompt":"realistic close-up of validator server racks in a modern data center","motion":"auto","overlay_text":"本頁核心重點","emphasis_words":["驗證者","質押"],"lines":[{{"role":"男","text":"不含半截句的口播"}}]}}],"short_script":"男：...\\n女：..."}}
sections 必須 1 到 8 段，cards 依知識點數量決定，至少 8 張、最多 30 張。short_script 要自然總結本集核心問題並引導觀眾觀看完整教學；只有課題本身涉及定期定額時，才可提及模擬帳本。"""
    raw = call_gemini(
        prompt, max_output_tokens=65536, timeout=300, json_mode=True, models=PRODUCTION_MODELS,
    )
    try:
        tutorial = _normalize_tutorial(_json_object(raw), lesson)
    except (ValueError, json.JSONDecodeError) as error:
        print(f"教學稿需要補一次合法 JSON：{error}")
        raw = call_gemini(
            prompt + "\n上次輸出不是合法 JSON。這次只回傳合法 JSON，sections 必須 1 到 8 段，cards 依知識點數量決定，至少 8 張、最多 30 張。",
            max_output_tokens=65536,
            timeout=300,
            json_mode=True,
            models=PRODUCTION_MODELS,
        )
        try:
            tutorial = _normalize_tutorial(_json_object(raw), lesson)
        except (ValueError, json.JSONDecodeError) as second_error:
            print(f"教學稿仍無法解析，改用課程大綱補齊並放行：{second_error}")
            tutorial = _normalize_tutorial(
                {"title": lesson.get("title") or "系統教學", "sections": [], "short_script": ""},
                lesson,
            )
    if not is_test and tutorial["char_count"] < 4800:
        print(f"教學稿 {tutorial['char_count']} 字，低於 4800，深度擴寫一次。")
        try:
            expanded = call_gemini(
                "以下教學 JSON 偏短。請依動態段落加深 narration 與 18 到 30 張 cards："
                "補上與本集課題直接相關的技術機制、可靠歷史證據、數據對比與雙人追問；不要加入與課題無關的固定素材。"
                "card_title、hero_stat、bullet_points 必須是完整短語，不能是口播半句，也不能含括號標籤。"
                "維持原有 1 到 8 段、依題目決定的動態結構、short_script，以及整數美元。不要承諾獲利。只回傳 JSON。\n\n"
                + raw[:12000],
                max_output_tokens=65536,
                timeout=300,
                json_mode=True,
                models=PRODUCTION_MODELS,
            )
            tutorial = _normalize_tutorial(_json_object(expanded), lesson)
        except (ValueError, json.JSONDecodeError) as error:
            print(f"教學擴寫無法解析，沿用上一版並放行：{error}")
    if not is_test:
        _log_length_gate(tutorial["char_count"], "教學逐字稿")
    tutorial["catchphrases"] = catchphrases
    tutorial_cards = tutorial.get("cards") or []
    tutorial_sections = tutorial.get("sections") or []
    tutorial_dialogue = [
        {"big": card.get("card_title") or "", "dialogue": card.get("lines") or []}
        for card in tutorial_cards if isinstance(card, dict)
    ]
    tutorial_report = build_integrity_report(
        "tutorial",
        {"lesson_title": lesson.get("title") or "",
         "core_concept_count": len(lesson.get("core_concepts") or []),
         "reference_note_chars": len(reference_note or "")},
        {"prompt_input_chars": len(prompt),
         "normalized_spoken_chars": int(tutorial.get("char_count") or 0),
         "section_count": len(tutorial_sections),
         "card_count": len(tutorial_cards),
         "short_script_chars": spoken_char_count(tutorial.get("short_script") or ""),
         "tts_chars_pending": True, "tts_duration_pending": True},
        slides=tutorial_dialogue,
        metadata={"section_titles": [item.get("title", "") for item in tutorial_sections if isinstance(item, dict)]},
    )
    tutorial["content_integrity"] = tutorial_report
    write_integrity_report(tutorial_report)
    if not is_test:
        import daily_learner
        daily_learner.remember_catchphrases(catchphrases, is_test=False)
    with open(TUTORIAL_CACHE_PATH, "w", encoding="utf-8") as handle:
        json.dump(tutorial, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return tutorial

