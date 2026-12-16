"""旁白寫作共用規則（Mo 2026-12-16 定版，日報／喵懂幣圈／好書深潛／Shorts 共用）。

1. 禁 meta 宣告句：旁白與字幕不得出現「先講結論」「先講重點」
   「我先講結論」「重點來了」「結論是」這類宣告式語言，直接講
   結論內容本身（Mo：感覺很怪）。
2. Hook 公式：開頭 hook 與標題不能只有事實描述，必須是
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
