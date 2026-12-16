"""旁白寫作共用規則（Mo 2026-12-16 定版，日報／喵懂幣圈／好書深潛／Shorts 共用）。

1. 禁 meta 宣告句：旁白與字幕不得出現「先講結論」「先講重點」
   「我先講結論」「重點來了」「結論是」這類宣告式語言，直接講
   結論內容本身（Mo：感覺很怪）。
2. 新手友善（Mo 2026-12-16）：所有專有名詞首次出現一句白話解釋，
   指標值必帶判讀區間（見 media/indicator_ranges.py）。
3. Hook 公式：開頭 hook 與標題不能只有事實描述，必須是
   「衝突數字／事實 ＋ 疑問或評論」，製造張力讓觀眾想知道答案；
   提出的問題必須在片中真的回答，不可標題黨。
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
    "段落交接（Mo 2026-12-16 15:50/16:03）：所有交接點台詞＋節奏＋"
    "畫面都要平滑，不可硬切。片頭結束管線自動插入主持接話平滑進"
    "簡報（例：「好，回到今天的數字」）。老莫非常駐、不是每集都有："
    "只有幣價劇烈震盪（大漲大跌）或市場爭議分歧點（熊市底部到了沒、"
    "牛市頂部到了沒等）才加入老莫分析，觸發由程式判定（單日漲跌幅、"
    "恐懼貪婪極端值、ETF大額流向、大額爆倉）加編輯判斷為輔；位置放"
    "影片最後面：正片結束→老莫分析→固定片尾→結束，分析完直接接"
    "片尾，老莫下次見在此成立。正片結束台詞依後面有無老莫決定："
    "有老莫時貓狗用交棒句（「最後，請老莫來看一下」），無老莫時"
    "正常收束進片尾。告別句（下次見／今天就到這裡等）只准真正"
    "片尾，段落中間禁止。交接台詞管線依當集主題輪替自動插入，"
    "劇本作者不需自己寫。"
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
    "新手友善（Mo 2026-12-16 18:57、18:59 糾正，全頻道含老莫）："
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
