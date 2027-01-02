"""旁白寫作共用規則（Mo 2026-12-16 定版，日報／喵懂幣圈／好書深潛／Shorts 共用）。

1. 禁 meta 宣告句：旁白與字幕不得出現「先講結論」「先講重點」
   「我先講結論」「重點來了」「結論是」這類宣告式語言，直接講
   結論內容本身（Mo：感覺很怪）。
2. 新手友善（Mo 2026-12-16）：所有專有名詞首次出現一句白話解釋，
   指標值必帶判讀區間（見 media/indicator_ranges.py）。
3. Hook 公式：開頭 hook 與標題不能只有事實描述，必須是
   「衝突數字／事實 ＋ 疑問或評論」，製造張力讓觀眾想知道答案；
   提出的問題必須在片中真的回答，不可標題黨。
5. 訂閱 CTA（Mo 2026-12-22）：自然融入播報，見 SUBSCRIBE_CTA_RULE。
4. 自我學習（Mo 2026-12-17）：每日收集熱門加密影片手法落地，
   排除直播型；學結構不學誇大（見 docs/CHANNEL_GROWTH_RULES.md §7）。
"""
import re

META_ANNOUNCEMENT_PHRASES = (
    "先講結論", "先講重點", "我先講結論", "我先講重點",
    "重點來了", "結論是", "今日結論", "先說結論", "先說重點",
)

META_BAN_RULE = (
    "旁白與字幕禁止 meta 宣告句式：不得出現「先講結論」「先講重點」"
    "「我先講結論」「重點來了」「結論是」這類宣告式語言，"
    "直接講結論內容本身，不要先宣告你要講結論。"
)

KEY_POINT_RULE = (
    "開頭重點段說法（hook 卡後、品牌片頭前約 8–15 秒，Mo 2026-12-16）："
    "用四件套引人入勝——(1) 衝突事實：具體數字開場；(2) 利害關係："
    "把數字接到觀眾的錢包／持倉（例：「你手上的幣，在底部還是半山腰？」）；"
    "(3) 未解問題：答案不在開頭講完，留懸念讓人往下看；"
    "(4) 預告判準：明說片中用哪幾個數字／證據回答（例：「看三個數字："
    "套牢多深、ETF 錢還跑不跑、退出隊伍縮了沒」）。禁止平鋪直敘唸新聞、"
    "禁止「先講結論」式宣告；提出的問題必須在片中真的回答，不標題黨。"
)

OPENING_TRANSITION_RULE = (
    "重點段到品牌片頭的轉折（Mo 2026-12-16 12:23）：重點段講完"
    "不可硬切片頭，管線自動插入另一位主持的一句過場台詞（依當集"
    "主題輪替，例：「好，數字都攤開了，比特幣我們從頭拆」）加畫面"
    "推鏡淡出銜接；劇本作者不需自己寫這句，也不要在重點段結尾"
    "寫「接下來開始」式宣告，避免與過場台詞重複。"
)

HANDOFF_RULE = (
    "段落交接（Mo 2026-12-16；老莫分析 Mo 2026-12-27 移除）：所有交接點"
    "台詞＋節奏＋畫面都要平滑，不可硬切。片頭結束管線自動插入主持接話"
    "平滑進簡報（例：「好，回到今天的數字」）。全節目以太喵×比特汪"
    "正常播報，正片結束正常收束進固定片尾。告別句（下次見／今天就到"
    "這裡等）只准真正片尾，段落中間禁止。交接台詞管線依當集主題輪替"
    "自動插入，劇本作者不需自己寫。"
)

FINAL_ONLY_PHRASES = (
    "下次見", "下集見", "明天見", "我們下次", "今天就到這裡",
    "今天就看到這裡", "就先到這裡", "先到這裡",
)


def find_premature_farewells(text):
    body = str(text or "")
    return [p for p in FINAL_ONLY_PHRASES if p in body]


def check_no_premature_farewell(text, *, is_final_segment=False):
    found = [] if is_final_segment else find_premature_farewells(text)
    return {
        "ok": not found,
        "found": found,
        "reason": "" if not found else
        "非片尾段落出現告別句：" + "、".join(found),
    }


HOOK_FORMULA_RULE = (
    "開頭 hook 與標題公式：不能只有事實描述，必須是「衝突數字／事實"
    "＋一句疑問或評論」，製造張力讓觀眾想知道答案"
    "（例：「60.7%比特幣在虧損——這是底部，還是還沒跌完？」）；"
    "hook 卡主標放事實大字、副標放疑問／評論；提出的問題必須在片中"
    "真的回答，不可標題黨、不可問了不答。"
)

_QUESTION_MARKERS = ("？", "?", "還是", "嗎", "誰", "為什麼", "怎麼", "會不會", "能不能", "守得住", "撐得住")
_COMMENT_MARKERS = ("卻", "但", "反而", "竟然", "已經", "還沒", "最慘", "最強", "警告", "危險", "機會")
_NUMBER_RE = re.compile(r"[0-9０-９]|億|萬|%|％")


def find_meta_announcements(text):
    """回傳文字中出現的 meta 宣告句清單（依出現順序、去重）。"""
    body = str(text or "")
    found = []
    for phrase in META_ANNOUNCEMENT_PHRASES:
        if phrase in body and phrase not in found:
            found.append(phrase)
    return found


def check_no_meta_announcements(text):
    found = find_meta_announcements(text)
    return {
        "ok": not found,
        "found": found,
        "reason": "" if not found else "旁白含 meta 宣告句：" + "、".join(found),
    }


def check_hook_formula(hook_text):
    """Hook 是否為「事實（數字／衝突）＋疑問或評論」。警告級檢查。"""
    text = str(hook_text or "").strip()
    has_fact = bool(_NUMBER_RE.search(text))
    has_tension = any(m in text for m in _QUESTION_MARKERS + _COMMENT_MARKERS)
    ok = bool(text) and has_fact and has_tension
    if not text:
        reason = "hook 為空"
    elif not has_fact:
        reason = "hook 缺衝突數字／事實"
    elif not has_tension:
        reason = "hook 只有事實，缺疑問或評論製造張力"
    else:
        reason = ""
    return {"ok": ok, "has_fact": has_fact, "has_tension": has_tension, "reason": reason}


BEGINNER_FRIENDLY_RULE = (
    "新手友善（Mo 2026-12-16 18:57、18:59 糾正，全頻道）："
    "頻道不是只做給懂專有名詞的人，但要解釋的只有有數值範圍的"
    "專有指標（MVRV、MVRV Z-Score、恐懼貪婪指數、NUPL 等）："
    "首次出現必須講判讀區間＋現在落在哪（例：「恐懼貪婪指數 6，"
    "低於10是極度悲觀、70以上才算熱絡，現在在最怕的那一端」；"
    "「MVRV 0.875，低於1代表市場整體帳面虧損，歷史上是底部區」），"
    "光講數字沒意義，圖卡同步顯示判讀範圍條。一般名詞（ETF、"
    "質押、清算等）不要求解釋，劇本自然帶過即可，不要塞名詞解釋。"
    "專業深度不減、表達讓新手跟得上。"
)


def check_beginner_friendly(text):
    """範圍型指標首次出現未講判讀區間就警告；一般名詞不查。"""
    from media.indicator_ranges import check_glossary_first_use
    return check_glossary_first_use(text)


# ── 自我學習落地（2026-12-17 熱門影片拆解，排除直播型）─────────
# 學到的結構：衝突數字＋歷史錨點＋真問題、先反駁自己的標題、
# 三方原話不做單一因果、概念拆層、結尾給驗證／失效條件、
# 留言只問一題二選一。不學：末日恐慌標題、喊單、直播導流。

SELF_LEARNING_RULE = (
    "自我學習結構（2026-12-17）：開頭用已驗證衝突數字＋歷史錨點＋"
    "真問題；先講清楚已知／未知／推測，不把恐慌寫成確定結論；"
    "同一事件至少呈現反方或分歧（三方原話：警告方／技術方／市場方，"
    "各標出處日期），不做單一因果；概念先拆層再談影響"
    "（例：錢包被偷≠比特幣網路被攻破）；一個生活比喻貫穿全片"
    "（鎖／房子樓層／水／帳本），雙主持一人講比喻一人追問；"
    "結尾給驗證清單與失效條件（什麼情況會改變看法），不給買賣點；"
    "標題禁用末日恐慌與喊單詞（歸零、血洗、一切都結束、入市機會、"
    "抄底、核彈級、最後警告等）；留言只問一題具體二選一，"
    "不問買賣、不放導流連結。"
)

HYPE_PHRASES = (
    "歸零", "血洗", "一切都結束", "入市機會", "抄底", "核彈級",
    "最後警告", "末日", "崩盤了", "完蛋了", "going to 0",
    "final warning", "just crashed",
)


def check_title_no_hype(title):
    """標題末日恐慌／喊單詞檢查（阻擋級）。"""
    text = str(title or "").lower()
    flagged = [p for p in HYPE_PHRASES if p.lower() in text]
    return {
        "ok": not flagged,
        "flagged_phrases": flagged,
        "reason": ("標題含恐慌／喊單詞：" + "、".join(flagged)) if flagged else "",
    }


_CRITERION_MARKERS = ("看三個", "看兩個", "證據", "訊號", "條件", "判準",
                      "為什麼", "怎麼判斷", "觀察", "數據")
_HISTORICAL_MARKERS = ("上次", "以來", "歷史", "去年", "2022", "2020",
                       "2018", "最慘", "最高", "最低", "紀錄")


def check_opening_evidence_structure(opening_text):
    """開頭：衝突數字＋（歷史錨點）＋問題＋判準預告。警告級。"""
    text = str(opening_text or "")[:800]
    has_number = bool(_NUMBER_RE.search(text))
    has_question = any(m in text for m in _QUESTION_MARKERS)
    has_criterion = any(m in text for m in _CRITERION_MARKERS)
    has_anchor = any(m in text for m in _HISTORICAL_MARKERS)
    missing = []
    if not has_number:
        missing.append("衝突數字")
    if not has_question:
        missing.append("真問題")
    if not has_criterion:
        missing.append("判準預告")
    return {
        "ok": not missing,
        "has_number": has_number, "has_question": has_question,
        "has_criterion": has_criterion, "has_historical_anchor": has_anchor,
        "reason": ("開頭缺" + "、".join(missing)) if missing else "",
    }


_INVALIDATION_MARKERS = ("改變看法", "失效", "觀察條件", "驗證條件",
                         "如果出現", "什麼情況", "接下來看", "下一個驗證")


def check_invalidation_condition(full_text):
    """結論須附失效／驗證條件，不給買賣點。警告級。"""
    text = str(full_text or "")
    ok = any(m in text for m in _INVALIDATION_MARKERS)
    return {"ok": ok,
            "reason": "" if ok else "缺失效／驗證條件（什麼情況會改變看法）"}


_COUNTERPOINT_MARKERS = ("反方", "另一派", "分歧", "冷靜派", "懷疑派",
                         "緊急派", "不過", "但是", "另一種解釋", "不一定")


def check_counterpoint(full_text):
    """至少呈現反方／分歧，不做單一因果。警告級。"""
    text = str(full_text or "")
    ok = any(m in text for m in _COUNTERPOINT_MARKERS)
    return {"ok": ok, "reason": "" if ok else "缺反方／分歧觀點"}


def check_comment_question(text):
    """置頂留言：一題具體問題、無買賣字眼、無連結。"""
    body = str(text or "")
    problems = []
    if "？" not in body and "?" not in body:
        problems.append("缺具體問題")
    if body.count("？") + body.count("?") > 1:
        problems.append("問題超過一題")
    if any(w in body for w in ("買入", "賣出", "進場", "抄底", "清倉")):
        problems.append("含買賣字眼")
    if "http://" in body or "https://" in body:
        problems.append("含導流連結")
    return {"ok": not problems,
            "reason": "留言問題不合格：" + "、".join(problems) if problems else ""}


SUBSCRIBE_CTA_RULE = (
    "訂閱 CTA（Mo 2026-12-22）：請觀眾訂閱要自然加在播報裡，"
    "像主持人順口帶過，不生硬、不重複轟炸、不打斷證據節奏。"
    "長片（日報／喵懂幣圈／好書深潛／新手課程）全集 2–3 次："
    "(1) 開頭價值承諾兌現後或第一個小回報（第一個衝突數字講清）之後一次，"
    "綁本集價值（例：「這種數字我們每天拆給你看，訂閱就不會漏掉」）；"
    "(2) 中段轉折或關鍵證據兌現後輕帶一次，綁下一個懸念或系列價值"
    "（例：「下一段更關鍵，先訂閱，免得等等找不到我們」），"
    "短集或節奏緊時可省這次；(3) 結尾複習／結論收束後一次，"
    "綁下一集或系列承諾（例：「想跟著我們一集一集拆，記得訂閱」）。"
    "禁止開頭 hook 還沒兌現就先要訂閱、禁止每段都喊、禁止同一句"
    "原封不動重複、禁止用訂閱換投資建議或保證收益。"
    "Shorts 只在結尾一次：獨立時事型綁訂閱理由（例：「每天兩則"
    "時事拆解，訂閱跟上」）；引流型結尾先導主片，訂閱只輕帶半句"
    "（例：「完整拆解在主片，訂閱我們不漏下一集」），不搶主片 CTA。"
    "說法每集依主題換句、扣當集內容，由主持人口吻自然帶出。"
)


def check_subscribe_cta(text, *, is_shorts=False):
    """訂閱 CTA 次數檢查（警告級）：長片 2–3 次、Shorts 1 次。"""
    count = str(text or "").count("訂閱")
    lo, hi = (1, 1) if is_shorts else (2, 3)
    ok = lo <= count <= hi
    reason = "" if ok else (
        f"訂閱 CTA 出現 {count} 次，{'Shorts 應結尾 1 次' if is_shorts else '長片應 2–3 次'}"
    )
    return {"ok": ok, "count": count, "reason": reason}


# --- 貓狗笑話梗風味（Mo 2026-12-26）---
# 劇本以內部標記計數：鬥嘴段落句尾加 [[鬥嘴]]、冷笑話句尾 [[冷笑話]]、
# 單人線笑話梗句尾 [[笑話梗]]。標記只供閘門計數，進字幕/TTS 前必須剝除，
# 且標記詞本身列入黑名單不得出現在畫面/字幕/旁白。
JOKE_MARKERS = {"banter": "[[鬥嘴]]", "cold_joke": "[[冷笑話]]",
                "gag": "[[笑話梗]]"}
JOKE_MARKER_TERMS = ("鬥嘴", "冷笑話", "笑話梗", "逗哏", "捧哏")
JOKE_REQUIREMENTS = {
    "daily": {"banter": 3, "cold_joke": 1},
    "book_chapter": {"banter": 2},
    "solo": {"gag": 2},
}

JOKE_FLAVOR_RULE = (
    "貓狗笑話梗風味（Mo 2026-12-26，強制）：頻道 AI 感重，只播正經內容"
    "少了風味，冷笑話與笑話梗是台灣觀眾喜歡的元素，必須加回來。"
    "日報貓狗同場每集至少 3 處明確鬥嘴（比特汪丟梗、以太喵接梗吐槽，"
    "扣當集新聞數據）加至少 1 個冷笑話；好書深潛每章 2–3 處鬥嘴；"
    "單人線（喵懂以太喵、比特汪開講）每集至少 2 處笑話梗，"
    "開頭或轉折一處、結尾收梗一處。笑話品質：台灣在地梗、諧音、"
    "幣圈自嘲優先；不講政治敏感、不嘲笑觀眾、不拿虧損開過分玩笑；"
    "冷笑話要冷得好笑，講完停頓不解釋笑點（deadpan）；梗必須扣主題，"
    "不硬塞、不連續堆疊，嚴肅風險段落不講笑話。同一梗不重複用，"
    "優先從笑話梗庫（scripts/joke_bank.json）挑未用過的梗改寫扣主題。"
    "計數標記（內部用，觀眾看不到）：每處鬥嘴必須是雙主持一來一往，"
    "標記加在第二位主持接梗短句的句尾 [[鬥嘴]]（閘門檢查丟梗與"
    "接梗兩句主持不同且各不超過 50 字，單人比喻句加標記不計數）；冷笑話句尾加 "
    "[[冷笑話]]，單人線笑話梗句尾加 [[笑話梗]]；"
    "標記會在進字幕與配音前自動剝除，缺標記視同沒寫，劇本會被閘門"
    "擋下重寫。標記詞本身（鬥嘴、冷笑話、笑話梗、逗哏、捧哏）"
    "不得寫進台詞內容。"
)




def _banter_exchange_count(body):
    """鬥嘴只計雙主持短句接話：標記句與前一句不同主持、兩句皆短。

    2026-12-27 早上審計證據：今日日報 4 處 [[鬥嘴]] 全是比特汪單人
    比喻句、前一句是以太喵長段播報、下一句直接換話題，標記計數
    閘門照樣通過——標記充數不是鬥嘴。交替播報下「三句內男女都
    出現」永遠成立，故要求丟梗與接梗都是短句（各 <=50 字）且
    主持不同；語意品質仍靠逐幕審查。
    """
    turns = []  # (gender, spoken_len, marker_count)
    for line in body.splitlines():
        m = re.match(r"\s*(男|女|比特汪|以太喵)\s*[：:]", line)
        if not m:
            continue
        spoken = line[m.end():].replace(JOKE_MARKERS["banter"], "")
        turns.append((
            "male" if m.group(1) in ("男", "比特汪") else "female",
            len(spoken.strip()),
            line.count(JOKE_MARKERS["banter"])))
    valid = 0
    for idx, (gender, length, markers) in enumerate(turns):
        if not markers or idx == 0:
            continue
        prev_gender, prev_len, _ = turns[idx - 1]
        if prev_gender != gender and length <= 50 and prev_len <= 50:
            valid += markers
    return valid


def count_joke_flavor(text):
    body = str(text or "")
    counts = {k: body.count(m) for k, m in JOKE_MARKERS.items()}
    counts["banter"] = _banter_exchange_count(body)
    return counts


def check_joke_flavor(text, *, line="daily"):
    """笑話梗計數閘門：缺了擋下重寫（ok=False 附缺口）。"""
    req = JOKE_REQUIREMENTS.get(line, JOKE_REQUIREMENTS["solo"])
    counts = count_joke_flavor(text)
    missing = {k: v - counts.get(k, 0) for k, v in req.items()
               if counts.get(k, 0) < v}
    labels = {"banter": "鬥嘴", "cold_joke": "冷笑話", "gag": "笑話梗"}
    reason = "" if not missing else (
        "笑話梗不足（" + line + "）："
        + "、".join(f"{labels[k]}缺 {n} 處" for k, n in missing.items())
        + "，擋下重寫劇本")
    raw_banter = str(text or "").count(JOKE_MARKERS["banter"])
    return {"ok": not missing, "line": line, "counts": counts,
            "required": req, "missing": missing, "reason": reason,
            "invalid_banter_markers": raw_banter - counts["banter"]}


def strip_joke_markers(text):
    """進字幕/TTS 前剝除計數標記。"""
    body = str(text or "")
    for m in JOKE_MARKERS.values():
        body = body.replace(m, "")
    return body



def joke_flavor_reasons(text, *, line="solo"):
    """回傳笑話梗閘門 reasons 清單（空＝通過），供 QA/公開複核接線。"""
    result = check_joke_flavor(text, line=line)
    return [] if result["ok"] else [result["reason"]]


def check_book_chapter_jokes(chapters):
    """好書深潛每章鬥嘴檢查（Mo 2026-12-26：每章 2–3 處）。

    chapters: [(章節標題, entries)]，entries 為 {"role","text"} dict
    （role 男/女 或 A/B）或 (role, text) tuple。鬥嘴計數沿用
    check_joke_flavor 的結構規則：丟梗與接梗不同主持、兩句各
    <=50 字、標記加在接梗句尾；單人比喻加標記不計數。
    回傳 {"ok", "chapters": [逐章計數], "reasons": [...]}。
    """
    per_chapter = []
    reasons = []
    for title, entries in chapters or []:
        lines = []
        for entry in entries or []:
            if isinstance(entry, dict):
                role = str(entry.get("role") or "")
                text = str(entry.get("text") or "")
            else:
                role, text = str(entry[0]), str(entry[1])
            role = {"A": "男", "B": "女"}.get(role, role)
            if role not in ("男", "女"):
                role = "男" if len(lines) % 2 == 0 else "女"
            lines.append(f"{role}：{text}")
        result = check_joke_flavor("\n".join(lines), line="book_chapter")
        banter = result["counts"]["banter"]
        per_chapter.append({
            "title": str(title), "banter": banter,
            "required": JOKE_REQUIREMENTS["book_chapter"]["banter"],
            "ok": result["ok"],
            "invalid_banter_markers": result["invalid_banter_markers"],
        })
        if not result["ok"]:
            reasons.append(
                f"{title}：鬥嘴 {banter} 處，每章須 2–3 處"
                f"（缺 {result['missing'].get('banter', 0)} 處，擋下重寫劇本）")
    return {"ok": not reasons, "chapters": per_chapter, "reasons": reasons}

# 內部製作術語零外露（Mo 2026-12-24/25 定版；2026-12-30 台電防詐集
# 標題「冷笑話：…」「鬥嘴：…」與旁白「說個冷笑話」外露教訓）：
# 畫面標題、旁白、字幕、標題/說明/縮圖字等觀眾可見文字一律不得
# 出現製作術語；管線渲染前逐欄掃描，命中擋渲染（fail-closed）。
INTERNAL_TERMS = (
    "冷笑話", "鬥嘴", "笑話梗", "逗哏", "捧哏",
    "鉤子", "衝突開場", "衝突點", "對焦點", "對照性",
    "內部標記", "[[", "]]",
)
INTERNAL_TERMS_EN = ("hook", "cta")


def find_internal_terms(text):
    """回傳 text 中出現的內部製作術語清單（英文不分大小寫）。"""
    body = str(text or "")
    found = [t for t in INTERNAL_TERMS if t in body]
    low = body.lower()
    found += [t for t in INTERNAL_TERMS_EN if t in low]
    return found


def find_internal_terms_in_episode(ep):
    """掃 episode 全部觀眾可見欄位，回傳 [(欄位, 術語, 原文節錄)]。

    涵蓋主片/Shorts 標題、說明、縮圖字、判別句、置頂留言、每幕
    headline 與旁白 text、Shorts 旁白。內部欄位（topic_key、shots
    座標、sources 等）不掃。
    """
    hits = []

    def scan(field, value):
        for term in find_internal_terms(value):
            hits.append((field, term, str(value)[:80]))

    for field in ("title", "description", "core_message",
                  "one_line_verdict", "shorts_headline", "shorts_title",
                  "shorts_desc", "thumbnail_pill", "pinned_comment"):
        scan(field, ep.get(field, ""))
    for i, line in enumerate(ep.get("thumbnail_lines", []) or []):
        scan(f"thumbnail_lines[{i}]", line)
    for i, line in enumerate(ep.get("lines", []) or []):
        scan(f"lines[{i}].headline", line.get("headline", ""))
        scan(f"lines[{i}].text", line.get("text", ""))
    for i, line in enumerate(ep.get("shorts_lines", []) or []):
        scan(f"shorts_lines[{i}].text", line.get("text", ""))
    # 2027-01-02 蝦皮 Shorts KN77kHsVOvo 教訓：[[笑話梗]] 寫在
    # beats[].tts、narration 乾淨，舊掃描只查 lines/shorts_lines，
    # Azure 把標記唸出來。beats/scenes 全部會被唸/被看見的欄位
    # （narration/tts/text/subtitle/keyword/headline/label/credit）
    # 一律掃，命中即硬擋；asset/audio 路徑不掃。
    for key in ("beats", "scenes"):
        for i, beat in enumerate(ep.get(key, []) or []):
            if isinstance(beat, dict):
                for field in ("narration", "tts", "text", "subtitle",
                              "subtitle_text", "keyword", "headline",
                              "label", "credit", "title"):
                    if beat.get(field):
                        scan(f"{key}[{i}].{field}", beat.get(field, ""))
            elif beat:
                scan(f"{key}[{i}]", beat)
    return hits


def assert_no_internal_terms(ep):
    """episode 內部標記硬擋：命中 raise，渲染/TTS 前呼叫。"""
    hits = find_internal_terms_in_episode(ep or {})
    if hits:
        detail = "; ".join(f"{f} 含「{t}」" for f, t, _ in hits[:8])
        raise ValueError(f"內部標記/製作術語外露硬擋：{detail}")
    return True


# ── 開頭不鋪陳閘門（Mo 2026-12-31，全部影片適用）──────────────────
# 觀眾因標題/縮圖的承諾點進來，每多鋪一句就多等一句。開頭禁止
# 「今天要聊什麼、為什麼要聊、先講定義/背景」式鋪陳；第一句直接
# 丟觀眾自己會遇到的情境或衝突數字，標題承諾在開頭窗內立刻兌現
# （長片前約 30 秒口播、Shorts 前 2 beat）。各線 builder 渲染前
# fail-closed 擋下重寫，不得只警告。
OPENING_NO_PREAMBLE_RULE = (
    "開頭不鋪陳（Mo 2026-12-31，全部影片）：第一句直接丟觀眾自己"
    "會遇到的情境或衝突數字/判別句，標題與縮圖答應的事在開頭"
    "（長片前30秒、Shorts前2句）立刻兌現。禁止「今天要聊什麼」"
    "「為什麼要聊」「先了解一下/先介紹背景/先講定義」「歡迎收看」"
    "式鋪陳與寒暄；要解釋觀念不用先講定義，先給情境，定義在情境"
    "裡帶出來。品牌片頭不得擋在情境/衝突之前。"
)

PREAMBLE_PHRASES = (
    "今天要聊", "今天來聊", "今天我們要", "今天想跟大家",
    "今天跟大家分享", "這集要講", "這一集我們", "這一集要",
    "本集要講", "今天的主題", "這次的主題", "本集主題",
    "為什麼要聊", "先來了解一下", "先了解一下", "先介紹一下",
    "先講一下背景", "先認識一下", "先搞懂什麼是",
    "在開始之前", "開始之前先", "歡迎來到", "歡迎收看",
    "大家好我是", "大家好，我是", "歡迎回到", "哈囉，各位", "讓我們先來", "首先我們來",
    "接下來我們要", "跟大家聊聊",
)
# 定義先行只查第一句（情境句後帶定義合法）
DEFINITION_FIRST_PHRASES = ("是一種", "所謂的", "指的是", "定義是")

_SITUATION_MARKERS = (
    "你", "收到", "如果", "假設", "想像", "手機", "簡訊", "錢包",
    "帳戶", "被騙", "被盜", "爆倉", "歸零", "虧", "跌", "漲",
    "假的", "詐騙", "停", "別點", "不要", "？", "?",
)
_TITLE_STOP_BIGRAMS = {"是詐", "騙嗎", "嗎先", "先別", "什麼", "怎麼",
                       "為什", "麼會", "會怎", "怎樣", "你的", "自己"}


def _title_bigrams(title):
    text = re.sub(r"[^一-鿿]", "", str(title or ""))
    return {text[i:i + 2] for i in range(len(text) - 1)} - _TITLE_STOP_BIGRAMS


def check_opening_no_preamble(opening_text, title="", *, is_shorts=False):
    """開頭不鋪陳檢查（Mo 2026-12-31）。

    opening_text＝開頭窗口播（長片前約150字、Shorts前2 beat）。
    三項全過才 ok：(1) 開頭窗無鋪陳句；(2) 第一句含情境/衝突
    （數字、疑問或情境詞）；(3) 標題承諾在開頭窗兌現（標題數字
    出現，或標題關鍵詞組至少一組出現；無標題時跳過此項）。
    """
    body = re.sub(r"\[\[[^\]]*\]\]", "", str(opening_text or "")).strip()
    reasons = []
    if not body:
        return {"ok": False, "reasons": ["開頭口播為空"],
                "reason": "開頭口播為空"}
    window = body if is_shorts else body[:150]
    preamble_zone = body if is_shorts else body[:70]
    _m = re.match(r"[^。！？!?\n]*[。！？!?]?", body)
    first_sentence = _m.group(0) if _m else body
    found = [p for p in PREAMBLE_PHRASES if p in preamble_zone]
    found += [p for p in DEFINITION_FIRST_PHRASES if p in first_sentence]
    if found:
        reasons.append("開頭鋪陳句：" + "、".join(found)
                       + "（第一句直接給情境/衝突，不先講今天要聊什麼）")
    has_situation = bool(_NUMBER_RE.search(first_sentence)) or any(
        m in first_sentence for m in _SITUATION_MARKERS)
    if not has_situation:
        reasons.append("開頭第一句無情境/衝突/數字："
                       + first_sentence[:40])
    title_text = str(title or "")
    title_numbers = re.findall(r"[0-9][0-9,]*", title_text)
    if title_numbers:
        if not any(n.replace(",", "") in window.replace(",", "")
                   for n in title_numbers):
            reasons.append("標題數字未在開頭兌現：" + "、".join(title_numbers))
    elif title_text:
        bigrams = _title_bigrams(title_text)
        if bigrams and not any(b in window for b in bigrams):
            reasons.append("標題承諾未在開頭兌現（關鍵詞組皆未出現）")
    return {"ok": not reasons, "reasons": reasons,
            "reason": "；".join(reasons),
            "has_situation": has_situation, "preamble_found": found}

# ── 劇本通順自檢閘門（Mo 2026-12-31，全部影片）──────────────────
# Mo 聽底部訊號片指出播報稿重複贅詞、不通順（如「我們不喊單」
# 反覆出現）。製片前劇本必須自己檢查 2-3 遍：第一遍查重複
# （口號/片語/整句重複）、第二遍查贅詞（填充詞密度、同句重字）、
# 第三遍查通順（過長句、連接詞堆疊、標點缺失）。任一遍不過
# fail-closed 擋下重寫，不得渲染、不得只警告。判別句/記憶點
# 允許開頭+結尾共 3 次，超過即贅詞重複。
SCRIPT_FLUENCY_RULE = (
    "劇本通順自檢（Mo 2026-12-31，全部影片）：製片前劇本自己檢查"
    "2-3遍——查重複（口號/片語/整句，判別句全片至多3次）、"
    "查贅詞（填充詞、同句重字）、查通順（過長句、連接詞堆疊）。"
    "不過擋下重寫，不得帶贅詞渲染。"
)
_FILLER_WORDS = ("其實", "就是說", "然後然後", "那個那個", "這個這個",
                 "基本上", "某種程度上", "可以說是", "的話的話")
_CONNECTOR_WORDS = ("所以", "就是", "然後", "但是", "不過", "因為")
# 全片片語重複上限：6字以上片語出現 >3 次視為口號贅詞
_PHRASE_REPEAT_MAX = 3
# 免計片語：專有名詞/系列固定稱呼不算贅詞
_PHRASE_EXEMPT = ("以太喵", "比特汪", "幣圈報報", "MVRV", "NUPL",
                  "比特幣", "以太幣", "成本線", "恐懼指數", "極度恐懼")

def _script_sentences(text):
    body = re.sub(r"\[\[[^\]]*\]\]", "", str(text or ""))
    body = re.sub(r"^(以太喵|比特汪|cat|dog)[:：]", "", body, flags=re.M)
    return [s.strip() for s in re.split(r"[。！？!?\n]+", body) if s.strip()]

def check_script_fluency(text, *, verdict=""):
    """劇本三遍自檢：重複/贅詞/通順。回傳 ok/reasons/passes 明細。

    text 可為整稿字串或 lines 清單（dict 含 text 或字串）。
    verdict＝判別句/記憶點，允許至多 3 次（開頭/中段/結尾）。
    """
    if isinstance(text, (list, tuple)):
        text = "\n".join(str(l.get("text", "") if isinstance(l, dict) else l)
                         for l in text)
    body = re.sub(r"\[\[[^\]]*\]\]", "", str(text or ""))
    reasons = []
    if len(body.strip()) < 20:
        return {"ok": False, "reasons": ["劇本為空或過短"],
                "reason": "劇本為空或過短", "passes": {}}
    sentences = _script_sentences(body)
    # 第一遍：重複
    p1 = []
    if verdict and body.count(verdict) > _PHRASE_REPEAT_MAX:
        p1.append(f"判別句「{verdict}」出現{body.count(verdict)}次"
                  f"（上限{_PHRASE_REPEAT_MAX}次，贅詞重複）")
    seen = {}
    for s in sentences:
        key = re.sub(r"[^一-鿿A-Za-z0-9]", "", s)
        if len(key) >= 8:
            if key in seen:
                p1.append(f"整句重複：「{s[:24]}…」")
            seen[key] = 1
    # 6字片語全片重複（排除專有名詞與判別句本身）
    clean = re.sub(r"[^一-鿿]", "", body)
    from collections import Counter
    grams = Counter(clean[i:i+6] for i in range(len(clean)-5))
    reported = []
    for gram, n in grams.most_common():
        if n <= _PHRASE_REPEAT_MAX:
            break
        if any(e in gram for e in _PHRASE_EXEMPT):
            continue
        if verdict and gram in re.sub(r"[^一-鿿]", "", verdict):
            # 判別句片語由上方 verdict 計數把關，避免重複報
            if body.count(verdict) > _PHRASE_REPEAT_MAX:
                continue
        if any(len(set(gram) & set(r)) >= 4 for r in reported):
            continue
        reported.append(gram)
        p1.append(f"片語「{gram}」重複{n}次（上限{_PHRASE_REPEAT_MAX}次）")
        if len(reported) >= 5:
            break
    # 第二遍：贅詞
    p2 = []
    for w in _FILLER_WORDS:
        if body.count(w) >= 2:
            p2.append(f"贅詞「{w}」出現{body.count(w)}次")
    for s in sentences:
        for dup in ("的的", "了了", "是是", "在在", "有有", "不不",
                    "我們我們", "這個這個", "那個那個"):
            if dup in s:
                p2.append(f"同句重字「{dup}」：「{s[:24]}…」")
    # 第三遍：通順（過長句/連接詞堆疊）
    p3 = []
    for s in sentences:
        if len(s) > 70:
            p3.append(f"句子過長{len(s)}字不通順：「{s[:24]}…」")
        conn = sum(s.count(c) for c in _CONNECTOR_WORDS)
        if conn >= 4:
            p3.append(f"連接詞堆疊{conn}個：「{s[:24]}…」")
    passes = {"repeat": p1, "filler": p2, "fluency": p3}
    reasons = p1 + p2 + p3
    return {"ok": not reasons, "reasons": reasons,
            "reason": "；".join(reasons), "passes": passes}

# ── 底部訊號系列定調（Mo 2026-12-31 17:30 CST）──────────────────
# 語句通順不重複、內部順2-3遍（check_script_fluency 把關）；
# 不要一直講「不喊單」——風險提醒結尾簡短一次即可；
# 不預測價格（不給目標價、不猜漲到哪），只從客觀數據分析
# 目前漲勢/跌勢，給客觀判斷。違反 fail-closed 擋渲染重寫。
BOTTOM_SERIES_RULE = (
    "底部訊號系列定調（Mo 2026-12-31）：語句通順、邏輯連貫、"
    "不重複不贅詞，製片前內部順2-3遍；不一直講不喊單，"
    "風險提醒結尾簡短一次；不預測價格、不給目標價，只用"
    "客觀數據分析目前漲跌趨勢與訊號兌現，給客觀判斷。"
)
# 免責/口號詞上限：全片各至多1次（結尾一次），超過即重複贅詞
_BOTTOM_DISCLAIMER_MAX = {"不喊單": 1, "非投資建議": 1, "不是投資建議": 1,
                          "量力而為": 1, "自己學習自己觀察": 1}
# 預測價格語句：命中即擋（描述已發生漲跌不在此列）
_PRICE_PREDICTION_PATTERNS = (
    r"目標價", r"會漲到", r"會跌到", r"漲到\s*\d", r"跌到\s*\d",
    r"上看\s*\d", r"下看\s*\d", r"預測.{0,6}價格", r"保證.{0,4}漲",
    r"必漲", r"一定會漲", r"一定會跌", r"下一站\s*\d",
)

def check_bottom_series_tone(text):
    """底部系列定調檢查：免責不重複＋不預測價格。回傳 ok/reasons。"""
    if isinstance(text, (list, tuple)):
        text = "\n".join(str(l.get("text", "") if isinstance(l, dict) else l)
                         for l in text)
    body = re.sub(r"\[\[[^\]]*\]\]", "", str(text or ""))
    reasons = []
    for word, limit in _BOTTOM_DISCLAIMER_MAX.items():
        n = body.count(word)
        if n > limit:
            reasons.append(f"「{word}」出現{n}次（上限{limit}次，"
                           "不要一直講，結尾簡短一次即可）")
    for pat in _PRICE_PREDICTION_PATTERNS:
        m = re.search(pat, body)
        if m:
            reasons.append(f"預測價格語句「{m.group(0)}」：本系列不預測"
                           "價格，只客觀分析目前漲跌趨勢")
    return {"ok": not reasons, "reasons": reasons,
            "reason": "；".join(reasons)}


# ── 底部六燈定版＋B-roll對位（Mo 2026-12-31 20:14 CST）────────
BOTTOM_PLAYLIST_TITLE = "比特幣技術分析"
BOTTOM_LAYOUT_REFERENCE = ("X3KWi-UJkCU", "1Wh4d43bCW0")  # GROK原集＋修正版
BOTTOM_SIX_SIGNALS = ("BTC回撤", "BTC成本線", "BTC MVRV Z",
                      "BTC NUPL", "恐懼指數", "ETH MVRV")
_SIGNAL_ALIASES = {
    "BTC回撤": ("回撤", "跌幅", "離高點"),
    "BTC成本線": ("成本線", "已實現價格", "Realized Price"),
    "BTC MVRV Z": ("MVRV Z", "MVRV-Z"),
    "BTC NUPL": ("NUPL",),
    "恐懼指數": ("恐懼指數", "恐懼貪婪", "Fear"),
    "ETH MVRV": ("ETH MVRV", "以太幣 MVRV", "以太 MVRV"),
}
_BANNED_SIGNAL_SUBSTITUTES = ("週期分數", "Cycle投降", "投降區")
_GENERIC_BROLL = {"phone", "office", "city", "crypto", "bitcoin",
                  "money", "chart", "generic", "stock"}

def check_bottom_six_signals(text):
    """六燈齊全/禁替代燈/禁稱舊片/須講明亮幾顆。"""
    if isinstance(text, (list, tuple)):
        text = "\n".join(str(l.get("text", "") if isinstance(l, dict) else l)
                         for l in text)
    body = re.sub(r"\[\[[^\]]*\]\]", "", str(text or ""))
    reasons = []
    for sig, aliases in _SIGNAL_ALIASES.items():
        if not any(a in body for a in aliases):
            reasons.append(f"六燈缺「{sig}」：組成固定不得更換")
    for bad in _BANNED_SIGNAL_SUBSTITUTES:
        if bad in body:
            reasons.append(f"禁用替代燈「{bad}」：六燈組成固定")
    if "舊片" in body:
        reasons.append("不稱「舊片」，改「上一集/上次觀察」")
    if not re.search(r"(六顆|六燈|6顆|6/6|3/6|亮\s*[0-9一二三四五六]\s*顆)", body):
        reasons.append("須講明六燈現在亮幾顆（還亮/已熄）")
    return {"ok": not reasons, "reasons": reasons,
            "reason": "；".join(reasons)}

def check_bottom_broll_match(lines):
    """B-roll配合播報逐幕更換：broll幕須宣告具體broll_query。"""
    reasons, seen = [], {}
    for i, l in enumerate(lines or []):
        if not isinstance(l, dict) or l.get("visual") != "broll":
            continue
        q = str(l.get("broll_query") or l.get("broll_keywords") or "").strip()
        if not q:
            reasons.append(f"第{i+1}幕broll未宣告broll_query：素材須配合該幕播報逐幕挑選")
            continue
        words = {w.strip().lower() for w in re.split(r"[,/\s]+", q) if w.strip()}
        if words and words <= _GENERIC_BROLL:
            reasons.append(f"第{i+1}幕broll_query「{q}」太泛用：須對應該幕旁白主題")
        if q in seen:
            reasons.append(f"第{i+1}幕broll_query與第{seen[q]+1}幕重複「{q}」：播報換主題素材就換")
        seen[q] = i
    return {"ok": not reasons, "reasons": reasons,
            "reason": "；".join(reasons)}

# ── 雙主持一問一答分工（Mo 2026-12-31 18:10 CST）────────────────
# Mo 聽底部訊號重做版指出：以太喵/比特汪目前只是把一份稿兩個人
# 分開念，沒有角色分工。定版：比特汪站觀眾視角提問/質疑/追問
# （「等一下，這樣是不是…？」），以太喵用數據回答/判讀，再由
# 提問者追問或吐槽收束；以太喵也可反問比特汪，但兩人都要問、
# 都要答。禁止分稿念：無提問、答非所問、同一人連念多幕都擋。
DUAL_HOST_QA_RULE = (
    "雙主持一問一答分工（Mo 2026-12-31）：比特汪站觀眾視角"
    "提問/質疑/追問，以太喵用數據回答/判讀，提問者再追問或"
    "吐槽收束；兩人都要問、都要答。禁止把一份稿兩個人分開念："
    "每段至少一組問答、回答須接住問題、同一人不得連念超過3幕。"
)
_QUESTION_MARKERS = ("？", "?", "嗎", "呢", "為什麼", "怎麼", "是不是",
                     "會不會", "等一下", "可是", "那如果", "難道",
                     "真的假的", "所以呢", "然後呢", "怎麼辦")
_RESPONSE_MARKERS = ("對", "沒錯", "先看", "因為", "所以", "不過", "但",
                     "換句話", "也就是", "數字", "答案", "其實", "看這",
                     "這就是", "意思是", "簡單說", "證據", "判讀")

def _qa_lines(lines):
    """正規化為 [(speaker, text)]；接受 dict lines 或「以太喵：…」文字。"""
    out = []
    if isinstance(lines, str):
        for raw in lines.splitlines():
            m = re.match(r"\s*(以太喵|比特汪|cat|dog)\s*[：:]\s*(.*)", raw)
            if m:
                sp = "cat" if m.group(1) in ("以太喵", "cat") else "dog"
                out.append((sp, m.group(2)))
        return out
    for l in lines or []:
        if isinstance(l, dict):
            sp = str(l.get("speaker") or "")
            sp = {"以太喵": "cat", "比特汪": "dog"}.get(sp, sp)
            out.append((sp, str(l.get("text") or "")))
    return [(s, re.sub(r"\[\[[^\]]*\]\]", "", t)) for s, t in out if s in ("cat", "dog")]

def _is_question(text):
    return any(m in text for m in _QUESTION_MARKERS)

def _responds(question, answer):
    if any(m in answer for m in _RESPONSE_MARKERS):
        return True
    if re.search(r"\d", answer):  # 用數據回答
        return True
    q_tokens = set(re.findall(r"[\u4e00-\u9fff]{2,}", question))
    return any(tok in answer for tok in q_tokens)

def check_dual_host_qa(lines, *, is_shorts=False):
    """雙主持一問一答檢查（分稿念擋下）。回傳 ok/reasons/stats。"""
    pairs = _qa_lines(lines)
    reasons = []
    n = len(pairs)
    if n < 2:
        return {"ok": False, "reasons": ["雙主持台詞不足，無法一問一答"],
                "reason": "雙主持台詞不足", "stats": {"lines": n}}
    speakers = [s for s, _ in pairs]
    if len(set(speakers)) < 2:
        reasons.append("只有一位主持出聲，雙主持必須兩人都在")
    # 連續獨白上限（分稿念的典型形狀）
    max_run = run = 1
    for a, b in zip(speakers, speakers[1:]):
        run = run + 1 if a == b else 1
        max_run = max(max_run, run)
    run_limit = 2 if is_shorts else 3
    if max_run > run_limit:
        reasons.append(f"同一主持連念{max_run}幕（上限{run_limit}幕），"
                       "這是分稿念不是一問一答")
    # 出聲平衡
    for sp, name in (("cat", "以太喵"), ("dog", "比特汪")):
        share = speakers.count(sp) / n
        if share < 0.25:
            reasons.append(f"{name}出聲僅{share:.0%}（至少25%），角色分工失衡")
    # 問答組：提問後下一幕換人回答
    qa = []  # (asker, responsive)
    followups = 0
    for i in range(n - 1):
        sp, text = pairs[i]
        nsp, ntext = pairs[i + 1]
        if _is_question(text) and nsp != sp:
            qa.append((sp, _responds(text, ntext)))
            if i + 2 < n and pairs[i + 2][0] == sp and _is_question(pairs[i + 2][1]):
                followups += 1
    min_pairs = 1 if is_shorts else max(4, n // 8)
    if len(qa) < min_pairs:
        reasons.append(f"一問一答僅{len(qa)}組（至少{min_pairs}組）："
                       "比特汪要站觀眾視角提問、以太喵用數據回答，"
                       "不是把一份稿兩個人分開念")
    if qa:
        responsive = sum(1 for _, r in qa if r) / len(qa)
        if responsive < 0.7:
            reasons.append(f"回答接住問題僅{responsive:.0%}（至少70%），"
                           "答非所問等於分稿念")
        for sp, name in (("cat", "以太喵"), ("dog", "比特汪")):
            if not is_shorts and sum(1 for a, _ in qa if a == sp) < 2:
                reasons.append(f"{name}提問不足2次：兩人都要問、都要答")
    if not is_shorts and followups < 2:
        reasons.append(f"追問鏈僅{followups}處（至少2處）：回答後提問者"
                       "要追問或吐槽收束，不是問完就換話題")
    stats = {"lines": n, "qa_pairs": len(qa), "followups": followups,
             "max_run": max_run,
             "cat_share": round(speakers.count("cat") / n, 2)}
    return {"ok": not reasons, "reasons": reasons,
            "reason": "；".join(reasons), "stats": stats}
