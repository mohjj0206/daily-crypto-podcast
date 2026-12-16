"""Text cleanup and normalization helpers shared by script generation and rendering."""

import re


INCOMPLETE_METRIC = re.compile(
    r"抓不到|無法取得|資料缺失|數據缺失|連線失敗|API\s*異常|"
    r"未取得|資料不足|數據不足|略過此項|略過，不推測|略過超賣|"
    r"請略過|不得推測|無法做情緒|無法區分|所以不預測"
)
LEAK_SENTENCE = re.compile(
    r"抓不到|無法取得|資料缺失|數據缺失|連線失敗|API\s*異常|"
    r"未取得|資料不足|數據不足|所以不預測|接口異常|系統缺漏"
)


def present_metric(text):
    """資料摘要只留下完整數值。缺項整句拿掉，不把缺漏原因送進模型。"""
    kept = []
    for piece in re.split(r"(?<=[；。])", str(text or "")):
        if not piece.strip() or INCOMPLETE_METRIC.search(piece):
            continue
        kept.append(piece)
    return "".join(kept).strip()


def silence_gap_leaks(text):
    """口播、標題與兩欄摘要若說出系統缺漏，刪掉該句。"""
    lines = []
    for raw in str(text or "").splitlines():
        pieces = re.split(r"(?<=[。！？；])", raw)
        kept = [piece for piece in pieces if piece.strip() and not LEAK_SENTENCE.search(piece)]
        line = "".join(kept).strip()
        if re.fullmatch(r"(?:男|女)[：:]\s*(?:\[[^\]]+\])?\s*", line):
            continue
        if line:
            lines.append(line)
    return "\n".join(lines)


def _metric_bullet(label, value):
    text = present_metric(value)
    if not text:
        return None
    return f"- {label}：{text}"


def _custom_reference_block(references):
    lines = []
    for item in references or []:
        if not isinstance(item, dict):
            continue
        title = present_metric(item.get("title") or "")
        excerpt = present_metric(item.get("excerpt") or "")
        if not title and not excerpt:
            continue
        lines.append(f"{len(lines) + 1}. {title}\n{excerpt[:2200]}")
    if not lines:
        return ""
    return (
        "【外部背景參考】以下內容只供消化成自己的分析。"
        "禁止唸出網站、媒體、作者或網址。\n"
        + "\n\n".join(lines)
    )


def clean_txt(s):
    s = re.sub(r'(?:〈.*?〉)?這篇文章最早(?:發佈|出現)於.*', '', s or '')
    s = re.sub(r'(?:延伸閱讀|版權所有|copyright|©).*', '', s, flags=re.I)
    return re.sub(
        r'動區動趨|動區|BlockTempo|區塊客|blockcast\.it|Blockcast',
        '市場消息',
        s,
        flags=re.I,
    ).strip()


def remove_publish_time(text):
    if not text:
        return ""
    s = str(text)
    s = re.sub(r"[\[\(【（]\s*(?:發布時間|來源時間)[:：].*?[\]\)】）]", "", s, flags=re.I)
    s = re.sub(r"(?:發布時間|來源時間)[:：]\s*\d{4}[-/年]\d{1,2}[-/月]\d{1,2}(?:\s*\d{1,2}:\d{2})?(?:\s*(?:CST|UTC))?", "", s, flags=re.I)
    s = re.sub(r"[\[\(【（]\s*\d{4}[-/年]\d{1,2}[-/月]\d{1,2}(?:\s*\d{1,2}:\d{2})?(?:\s*(?:CST|UTC))?\s*[\]\)】）]", "", s, flags=re.I)
    return s.strip()


_SLIDE_ARTIFACT_LINE = re.compile(
    r"(?im)^\s*(?:\[\s*SLIDE[_\s-]*\d+\s*\]|"
    r"(?:第\s*\d+\s*(?:頁|張))|(?:page|slide)\s*#?\s*\d+)\s*$"
)


def clean_slide_text(text):
    """移除簡報控制標記／頁碼殘留，不碰正文中的價格、日期或指標數字。"""
    cleaned = remove_publish_time(text)
    cleaned = _SLIDE_ARTIFACT_LINE.sub("", cleaned)
    cleaned = re.sub(r"(?im)^\s*\[/?SLIDE[_\s-]*\d+\]\s*", "", cleaned)
    cleaned = re.sub(r"(?m)^\s*(?:\d{1,2}[.)、．]|[（(]\d{1,2}[）)])\s+", "", cleaned)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def clean_slide_title(title):
    cleaned = remove_publish_time(title)
    # Titles are editorial labels, not quotations: remove both full-width and ASCII
    # quote glyphs anywhere, not only when the model wraps the whole title.
    cleaned = re.sub(r"[‘’“”「」『』\"'「」]", "", cleaned)
    for _ in range(3):
        # 只剝編號（「1. 」「1、」），不可吃掉開頭小數（60.7% → 7% 實測）
        cleaned = re.sub(r"^\d+(?:\.\s+|[、\s]+)", "", cleaned)
        cleaned = re.sub(r"^[(（]\d+[)）]\s*", "", cleaned)
        cleaned = re.sub(r"^市場焦點\s*[一二三四五六七八九十\d]*\s*[｜|:：\-]\s*", "", cleaned)
        cleaned = re.sub(r"^焦點\s*[一二三四五六七八九十\d]*\s*[｜|:：\-]\s*", "", cleaned)
        cleaned = re.sub(r"^【(.*)】$", r"\1", cleaned).strip()
        cleaned = re.sub(r"^「(.*)」$", r"\1", cleaned).strip()
        cleaned = re.sub(r'^"(.*)"$', r"\1", cleaned).strip()
        cleaned = re.sub(r"^'(.*)'$", r"\1", cleaned).strip()
        cleaned = re.sub(r"^(?:動區動趨|動區|BlockTempo|區塊客|blockcast\.it|Blockcast|快訊)[｜|:：\-]\s*", "", cleaned, flags=re.I)
        cleaned = remove_publish_time(cleaned)
    return cleaned.strip()


def normalize_long_term_terms(text):
    text = re.sub(r"\bHODLers?\b", "長期持有者", str(text), flags=re.I)
    text = re.sub(r"\bHODL\b", "長期持有", text, flags=re.I)
    # 男主播唯一名稱為「比特汪」，強制封殺「位元汪／位元犬」錯誤譯名。
    text = re.sub(r"位元[汪犬]", "比特汪", text)
    return text


def split_news_summary(summary):
    cleaned = re.sub(r"^\s*多空打折摘要\s*", "", str(summary)).strip()
    cleaned = remove_publish_time(cleaned)
    match = re.search(
        r"利多[：:]\s*(.*?)\s*[；;]\s*(?:風險|理性折價)[：:]\s*(.*)",
        cleaned,
        flags=re.DOTALL,
    )
    if match:
        return remove_publish_time(match.group(1).strip()), remove_publish_time(match.group(2).strip())

    return (
        remove_publish_time(cleaned),
        "利多敘事仍需由後續價格、量能與實際進展驗證，並留意預期落空風險。",
    )
