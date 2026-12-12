"""B-roll／人工素材場景的文字疊層排版計畫（純函式）。

Revideo 場景（episode.tsx）與版面遙測（slide_layout_telemetry.py）共用這一份計畫，
避免「畫面實際畫的」與「品質閘門以為畫的」不一致。本模組負責：

1. 依字形寬度預先換行、挑選字級，保證文字不超出文字框，也不落入下方 20% 字幕區；
2. 依素材版型（全幅、左右分割、上下橫帶、人工素材側欄）配置媒體框與文字欄；
3. 依口播時間產生每個文字區塊的出現／變暗／換頁時間，讓畫面重點跟著講述內容走。

文字內容只來自投影片既有重點與已核准口播的原文摘錄，不改寫、不新增事實。
"""
from __future__ import annotations

import re
import unicodedata

from scripts.narration_beats import (
    _terms,
    align_points_to_narration,
    clean_spoken,
    extract_narration_beats,
    normalize_segments,
)

CANVAS_WIDTH = 1920
CANVAS_HEIGHT = 1080
# 成片只保留投影片上方 80%，下方留給字幕與主持人頭像（置中座標 y=324）。
SAFE_BOTTOM = 324.0
CONTENT_BOTTOM = 306.0
CANVAS_FILL = "#24466e"  # H4：與 broll_engine.NATIVE_FALLBACK_BASE_COLOR 同值（亮度 65），舊 #1a2c47 被暗化層壓到全片平均 28.8
PANEL_FILL = "rgba(5,12,23,0.92)"
PANEL_STROKE = "rgba(255,255,255,0.16)"
TITLE_COLOR = "#fff4d6"
BODY_COLOR = "#ffffff"
FONT_FAMILY = "Noto Sans CJK TC"
TITLE_FONTS = (58, 52, 46, 40, 36)
COLUMN_TITLE_FONTS = (50, 46, 42, 38, 36)
# 內文字體下限 42px（1920 寬）：與 media/slide_design.py 的每日投影片規則
# 相同——寧可刪字，不要把字縮到 42px 以下。fit 函式會在 42px 截斷過長
# 文案，而不是縮小字級。
BODY_FONTS = (42,)
BEAT_FONTS = (42,)
TITLE_LINE_HEIGHT = 1.3
BODY_LINE_HEIGHT = 1.38
FADE_SECONDS = 0.3
PENDING_OPACITY = 0.55
PAST_OPACITY = 0.72
MARKER_INDENT = 28
MAX_POINTS = 4
MAX_BEATS_PER_PAGE = 3
# 每個重點平均停留超過這個秒數時，改用「逐句口播重點」避免畫面長時間不變。
STATIC_POINT_SECONDS = 45.0

_NO_LINE_START = set("，。、；：！？）」』》〉】…—％%,.;:!?)]}·・")
_NO_LINE_END = set("「『（《〈【([{“‘")
_TOKEN = re.compile(
    r"[A-Za-z0-9$#@][A-Za-z0-9._\-+/%$#@&',:]*[A-Za-z0-9%]|[A-Za-z0-9]|\s+|.", re.S
)


def glyph_width(char, font_size):
    """估計單一字元寬度；全形字略為高估，寧可提早換行也不讓文字溢出。"""
    if char == " ":
        return font_size * 0.3
    width_class = unicodedata.east_asian_width(char)
    if width_class in ("W", "F"):
        return font_size * 1.04
    if char in "MW@#%mw":
        return font_size * 0.9
    if width_class == "A":
        return font_size * 1.0
    if char.isascii() and (char.isupper() or char.isdigit()):
        return font_size * 0.68
    return font_size * 0.58


def text_width(text, font_size):
    return sum(glyph_width(char, font_size) for char in str(text or ""))


def wrap_text(text, width, font_size, max_lines=None):
    """依字形寬度換行，回傳 (各行文字, 是否因行數上限而截斷)。

    - 英數字串（代號、數字、百分比）不從中間斷開；
    - 行首不放收尾標點，行尾不放開頭括號；
    - 超過 max_lines 時在最後一行結尾加上「…」；
    - 沒有截斷時會平衡各行長度，避免最後一行只剩一兩個字。
    """
    lines, truncated = _wrap_greedy(text, width, font_size, max_lines)
    if truncated or len(lines) < 2 or "\n" in str(text or "").strip():
        return lines, truncated
    font_size = float(font_size)
    widest = max(float(width), font_size * 3.0)
    if len(lines) == 2:
        split = _two_line_split(text, widest, font_size)
        return (split or lines), truncated
    if text_width(lines[-1], font_size) >= widest * 0.45:
        return lines, truncated
    # 在不增加行數的前提下，找出最窄的換行寬度，讓各行長度接近。
    low = max(font_size * 3.0, sum(text_width(line, font_size) for line in lines) / len(lines))
    high = widest
    best = lines
    for _ in range(12):
        if high - low < font_size * 0.25:
            break
        middle = (low + high) / 2.0
        candidate, _flag = _wrap_greedy(text, middle, font_size, None)
        if len(candidate) <= len(lines):
            best, high = candidate, middle
        else:
            low = middle
    return best, truncated


_PREFERRED_BREAK_AFTER = set("，、；：,;:。！？")


def _two_line_split(text, limit, font_size):
    """兩行文字：優先在標點後斷行，其次讓兩行長度接近；找不到合法斷點時回傳 None。"""
    soft_limit = limit - font_size * 1.04
    pieces = []
    for token in _TOKEN.findall(" ".join(str(text or "").split())):
        if token.isspace():
            if pieces and pieces[-1] != " ":
                pieces.append(" ")
            continue
        pieces.extend([token] if text_width(token, font_size) <= soft_limit else list(token))
    best = None
    for index in range(1, len(pieces)):
        first = "".join(pieces[:index]).rstrip()
        second = "".join(pieces[index:]).strip()
        if not first or not second:
            continue
        if second[0] in _NO_LINE_START or first[-1] in _NO_LINE_END:
            continue
        widths = (text_width(first, font_size), text_width(second, font_size))
        if widths[0] > (limit if first[-1] in _NO_LINE_START else soft_limit) or widths[1] > soft_limit:
            continue
        cost = abs(widths[0] - widths[1])
        if first[-1] in _PREFERRED_BREAK_AFTER:
            cost -= font_size * 3.2
        elif pieces[index - 1] == " " or pieces[index] == " ":
            # 中英文交界（空白）也是自然斷點，避免把「限制」這類詞拆到兩行。
            cost -= font_size * 2.4
        if min(widths) < font_size * 3.0:
            cost += font_size * 6.0
        if best is None or cost < best[0]:
            best = (cost, [first, second])
    return best[1] if best else None


def _wrap_greedy(text, width, font_size, max_lines=None):
    font_size = float(font_size)
    limit = max(font_size * 3.0, float(width))
    # 預留一個全形字寬，讓行尾標點可以懸掛而不必獨自掉到下一行。
    soft_limit = limit - font_size * 1.04
    lines = []
    for paragraph in str(text or "").replace("\r", "").split("\n"):
        paragraph = " ".join(paragraph.split())
        if not paragraph:
            continue
        line = []
        used = 0.0
        for token in _TOKEN.findall(paragraph):
            if token.isspace():
                if line and line[-1] != " ":
                    line.append(" ")
                    used += glyph_width(" ", font_size)
                continue
            pieces = [token] if text_width(token, font_size) <= soft_limit else list(token)
            for piece in pieces:
                piece_width = text_width(piece, font_size)
                if not line or used + piece_width <= soft_limit:
                    line.append(piece)
                    used += piece_width
                    continue
                if piece in _NO_LINE_START and used + piece_width <= limit:
                    line.append(piece)
                    used += piece_width
                    continue
                carried = []
                while line and (line[-1] == " " or line[-1] in _NO_LINE_END):
                    last = line.pop()
                    if last != " ":
                        carried.insert(0, last)
                if line:
                    lines.append("".join(line).rstrip())
                line = carried + [piece]
                used = text_width("".join(line), font_size)
        if line:
            lines.append("".join(line).rstrip())
    truncated = False
    if max_lines is not None and len(lines) > int(max_lines):
        truncated = True
        lines = lines[:max(1, int(max_lines))]
        last = lines[-1].rstrip("，、；：,;:。. ")
        while last and text_width(last + "…", font_size) > limit:
            last = last[:-1]
        lines[-1] = last.rstrip("，、；：,;: ") + "…"
    return lines, truncated


def fit_text(text, width, fonts, max_lines):
    """由大到小挑出能在 max_lines 內排完的字級；最小字級仍排不下才截斷。"""
    for font_size in fonts:
        lines, _ = wrap_text(text, width, font_size)
        if lines and len(lines) <= max_lines:
            return font_size, lines, False
    font_size = fonts[-1]
    lines, truncated = wrap_text(text, width, font_size, max_lines)
    return font_size, lines, truncated


# ── Q-R1：渲染器文字適配模型（與 revideo_engine/src/scenes/episode.tsx 同規則） ──
# P 輪兩處截斷（結尾引言停在「低於 1 是大家」、evidence 右卡「留意賣…」）
# 的共同根因：渲染器以「…」截斷，而 pipeline audit 自報 truncated_text_count: 0
#（OCR 未開、原生投影片 overlay=None，遙測根本看不到截斷）。這個模型用渲染器
# 自己的字寬／換行規則（像素級寬度，不是 OCR）在渲染前算出每一張投影片的
# 文字是否放得下；放不下就由 build_minimal_story.split_overflowing_slides
# 拆頁，絕不讓「…」進成片。模型與 episode.tsx 的 wrapForBox／addCard／
# addEvidenceCard 逐行對照，任一邊改規則時另一邊必須同步改（小測試
# verify_q_round 直接對照兩邊的幾何常數）。

class _WrapOverflow(Exception):
    """wrap_for_box 在 reject_overflow=True 時拋出：文字超出可用行數。"""


def ts_glyph_width(char, font_size):
    """episode.tsx wrapForBox 的字寬：與 Python glyph_width 不同（後者用
    east_asian_width 分類、空白 0.3×）；這裡逐字對照 TS 的正則分類。"""
    font_size = float(font_size)
    if re.match(r"[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]", char):
        return font_size * 1.04
    if char in "MW@#%":
        return font_size * 0.9
    if re.match(r"[A-Z0-9]", char):
        return font_size * 0.64
    return font_size * 0.56


def ts_text_width(text, font_size):
    return sum(ts_glyph_width(char, font_size) for char in str(text or ""))


_TS_TOKEN_RE = re.compile(
    r"[A-Za-z0-9$#@][A-Za-z0-9._\-+/%$#@&',:]*[A-Za-z0-9%]|[A-Za-z0-9]|\s+|.",
    re.S,
)


def wrap_for_box(text, width, font_size, max_lines, reject_overflow=False):
    """episode.tsx wrapForBox 的逐行移植（同 token 規則、同字寬、同留白）。

    回傳 (lines, truncated)：truncated=True 表示超過 max_lines 而被「…」
    截斷；reject_overflow=True 時超過行數改拋 _WrapOverflow（渲染器行為）。
    注意 TS 的 maxWidth = width − fontSize×1.5（不是 Python _wrap_greedy
    的 1.04×），行尾標點懸掛用不含留白的硬上限 limit。
    """
    font_size = float(font_size)
    source = re.sub(r"\r", "", str(text or "")).strip()
    if not source:
        return [], False
    max_width = max(font_size * 4, float(width) - font_size * 1.5)
    limit = max(font_size * 3, float(width))
    soft_limit = max_width
    lines = []
    for paragraph in source.split("\n"):
        # TS：paragraph.split(/\n+/) 後 cleaned = paragraph.split(/\s+/).join(' ')
        cleaned = " ".join(paragraph.split())
        if not cleaned:
            continue
        line = []
        used = 0.0
        for token in _TS_TOKEN_RE.findall(cleaned):
            if token.isspace():
                if line and line[-1] != " ":
                    line.append(" ")
                    used += ts_glyph_width(" ", font_size)
                continue
            pieces = [token] if ts_text_width(token, font_size) <= soft_limit else list(token)
            for piece in pieces:
                piece_width = ts_text_width(piece, font_size)
                if not line or used + piece_width <= soft_limit:
                    line.append(piece)
                    used += piece_width
                    continue
                if piece in _NO_LINE_START and used + piece_width <= limit:
                    line.append(piece)
                    used += piece_width
                    continue
                carried = []
                while line and (line[-1] == " " or line[-1] in _NO_LINE_END):
                    last = line.pop()
                    if last != " ":
                        carried.insert(0, last)
                if line:
                    lines.append("".join(line).rstrip())
                line = carried + [piece]
                used = ts_text_width("".join(line), font_size)
        if line:
            lines.append("".join(line).rstrip())
    if len(lines) > int(max_lines):
        if reject_overflow:
            raise _WrapOverflow(
                "文字超出可用行數：{} 行 > {} 行".format(len(lines), max_lines)
            )
        clipped = lines[:max(1, int(max_lines))]
        last = re.sub(r"[，、；：,;:。. ]+$", "", clipped[-1])
        while last and ts_text_width(last + "…", font_size) > limit:
            last = last[:-1]
        clipped[-1] = re.sub(r"[，、；：,;: ]+$", "", last) + "…"
        return clipped, True
    return lines, False


def _clean_ts(value, limit):
    """episode.tsx clean()：空白正規化後靜默切到 limit 字（無「…」）。"""
    return re.sub(r"\s+", " ", str(value or "")).strip()[: int(limit)]


def fit_add_card(heading, detail, width, height):
    """episode.tsx addCard 的適配模型。

    幾何：innerWidth=w−112、innerHeight=h−88；標題行數上限＝有內文時 2，
    無內文時 innerHeight≥260 用 4 否則 3；字級 42→36→30、內文行數 2→3；
    行高＝行數×字級×1.48＋14；間隙＝有內文時 max(20, 字級×0.72)。
    回傳 dict：fits（渲染器不會以「…」截斷、也不會 throw）、font_size、
    heading_lines、detail_lines、shortened_detail（內文在最後手段被子句
    截短）、reason。注意 Q-R1 之後渲染器的最後手段標題改為 throw，所以
    fits=False 表示這張卡在渲染時會炸掉整幕——preflight 必須先拆頁。
    """
    heading = _clean_ts(heading, 220)
    detail = "\n".join(
        _clean_ts(part, 120) for part in str(detail or "").split("\n")
    ).strip()
    detail = "\n".join(part for part in detail.split("\n") if part)
    inner_width = max(120, float(width) - 112)
    inner_height = max(100, float(height) - 88)
    heading_max_lines = 2 if detail else (4 if inner_height >= 260 else 3)
    for font_size in (42, 36, 30):
        for try_max_lines in (2, 3):
            try:
                heading_lines, _ = wrap_for_box(
                    heading, inner_width, font_size, heading_max_lines, True
                )
                detail_lines, _ = (
                    wrap_for_box(detail, inner_width, font_size, try_max_lines, True)
                    if detail
                    else ([], False)
                )
            except _WrapOverflow:
                continue
            h_lines = len(heading_lines)
            d_lines = len(detail_lines)
            h_height = max(0, h_lines * font_size * 1.48 + 14) if h_lines else 0
            d_height = max(0, d_lines * font_size * 1.48 + 14) if d_lines else 0
            gap = max(20, round(font_size * 0.72)) if detail_lines else 0
            if h_height + gap + d_height <= inner_height:
                return {
                    "fits": True,
                    "font_size": font_size,
                    "heading_lines": h_lines,
                    "detail_lines": d_lines,
                    "shortened_detail": False,
                    "reason": "",
                }
    # 最後手段：標題 30px 仍放不下 → 渲染器 throw（Q-R1）；內文只保留
    # 第一子句、逐字縮短直到 30px／2 行放得下（子句邊界截短，無「…」）。
    try:
        heading_lines, _ = wrap_for_box(
            heading, inner_width, 30, heading_max_lines, True
        )
    except _WrapOverflow:
        return {
            "fits": False,
            "font_size": 30,
            "heading_lines": 0,
            "detail_lines": 0,
            "shortened_detail": False,
            "reason": "heading_overflow_30px_{}lines".format(heading_max_lines),
        }
    shortened = False
    first_clause = re.split(r"[；;，,。]", detail)[0] if detail else ""
    clause = first_clause
    detail_lines = []
    while clause:
        try:
            detail_lines, _ = wrap_for_box(clause, inner_width, 30, 2, True)
            break
        except _WrapOverflow:
            clause = clause[:-1]
            shortened = True
    if detail and not detail_lines:
        shortened = True
    return {
        "fits": True,
        "font_size": 30,
        "heading_lines": len(heading_lines),
        "detail_lines": len(detail_lines),
        "shortened_detail": shortened,
        "reason": "last_resort_30px",
    }


def fit_evidence_card(detail, width, height, detail_font_size=42, detail_max_lines=5):
    """episode.tsx addEvidenceCard 的適配模型（Q-R1 後：rejectOverflow）。

    幾何：innerWidth=w−112、innerHeight=h−88；標題高 42×1.42＋12；
    內文與標題間隙 16；字級 detail_font_size→36→30、行數
    detail_max_lines→1；行高＝行數×字級×1.34＋12。
    回傳 dict：fits（某組字級／行數能在不截斷下放得下）、font_size、
    lines、fits_at_42（42px 下不截斷放得下——驗收第 6 項內文字體下限）、
    reason。fits 但 fits_at_42 為 False 時 preflight 應拆頁而非縮字。
    """
    inner_width = max(120, float(width) - 112)
    inner_height = max(100, float(height) - 88)
    heading_height = 42 * 1.42 + 12
    text_gap = 16 if detail else 0
    fits_at_42 = False
    for font_size in (detail_font_size, 36, 30):
        for try_max_lines in range(int(detail_max_lines), 0, -1):
            try:
                lines, _ = wrap_for_box(
                    detail, inner_width, font_size, try_max_lines, True
                )
            except _WrapOverflow:
                continue
            line_count = len(lines)
            height = line_count * font_size * 1.34 + 12 if line_count else 0
            if heading_height + text_gap + height <= inner_height:
                if font_size == 42:
                    fits_at_42 = True
                return {
                    "fits": True,
                    "font_size": font_size,
                    "lines": line_count,
                    "fits_at_42": fits_at_42,
                    "reason": "",
                }
    return {
        "fits": False,
        "font_size": 30,
        "lines": 0,
        "fits_at_42": False,
        "reason": "evidence_overflow",
    }


def fit_document_text(title, paragraphs, title_width=1400, para_width=1400):
    """episode.tsx document／news 版型的適配模型（Q-R1 後：rejectOverflow）。

    標題 52px／2 行、每段 40px／3 行（卡片高 860、最多 4 段）。回傳 dict：
    fits、title_lines、para_lines（每段行數）、reason。
    """
    try:
        title_lines, _ = wrap_for_box(title, title_width, 52, 2, True)
    except _WrapOverflow:
        return {"fits": False, "title_lines": 0, "para_lines": [], "reason": "doc_title_overflow"}
    para_lines = []
    for paragraph in paragraphs or []:
        if not str(paragraph or "").strip():
            continue
        try:
            lines, _ = wrap_for_box(paragraph, para_width, 40, 3, True)
        except _WrapOverflow:
            return {
                "fits": False,
                "title_lines": len(title_lines),
                "para_lines": para_lines,
                "reason": "doc_para_overflow",
            }
        para_lines.append(len(lines))
    return {
        "fits": True,
        "title_lines": len(title_lines),
        "para_lines": para_lines,
        "reason": "",
    }


def slide_text_fit(payload):
    """對一份 Revideo scene payload 做文字適配檢查（Q-R1）。

    覆蓋 quote／evidence／comparison／document 四種版型（其餘版型回傳
    空清單，沿用既有遙測檢查）。每項回傳 {element, fits, fits_at_42,
    font_size, lines, reason}；fits 為 False 或 fits_at_42 為 False 時
    preflight 必須拆頁（或改版型），不得放行。
    """
    payload = payload if isinstance(payload, dict) else {}
    layout = str(payload.get("layout") or "").lower()
    results = []
    if layout in ("quote",):
        quote = str(payload.get("quote") or payload.get("body") or payload.get("title") or "")
        source = str(payload.get("source") or "")
        fit = fit_add_card(quote, source, 1420, 360)
        results.append({"element": "quote", **fit})
    elif layout in ("evidence", "news"):
        quote = str(payload.get("quote") or payload.get("body") or "")
        source = str(payload.get("source") or "")
        quote_copy = "\n".join(
            part for part in [quote[:170], ("來源：" + source[:72]) if source else ""] if part
        )
        supporting = payload.get("supporting") or []
        if isinstance(supporting, str):
            supporting = [supporting]
        items = [
            _clean_ts(
                (item or {}).get("detail") or (item or {}).get("value")
                or (item or {}).get("label") or item,
                45,
            )
            for item in list(supporting)[:4]
            if isinstance(item, (dict, str)) and str(
                (item or {}).get("detail") or (item or {}).get("value")
                or (item or {}).get("label") or item or ""
            ).strip()
        ]
        if items:
            support_copy = "\n".join(
                "{}. {}".format(index + 1, item) for index, item in enumerate(items)
            )
        else:
            support_copy = _clean_ts(payload.get("body") or "", 180) or "依來源資料交叉核對"
        left = fit_evidence_card(quote_copy, 900, 500, 42, 5)
        results.append({"element": "evidence_quote", **left})
        right = fit_evidence_card(support_copy, 620, 500, 42, 5)
        results.append({"element": "evidence_support", **right})
    elif layout in ("comparison", "versus"):
        has_big = bool(payload.get("leftBigNumber") and payload.get("rightBigNumber"))
        card_h = 350 if has_big else 380
        for side in ("left", "right"):
            items = payload.get(side) or []
            if isinstance(items, str):
                items = [items]
            detail = "\n".join(str(item)[:90] for item in list(items)[:3])
            title = str(
                payload.get(side + "Title")
                or ("支持因素" if side == "left" else "限制與風險")
            )
            fallback = (
                "目前可確認的支持因素" if side == "left" else "仍需留意的限制與風險"
            )
            fit = fit_add_card(title, detail or fallback, 760, card_h)
            results.append({"element": "comparison_" + side, **fit})
    elif layout in ("document",):
        paragraphs = payload.get("paragraphs") or []
        texts = [
            str((para or {}).get("text") or "") for para in paragraphs
            if isinstance(para, dict)
        ]
        fit = fit_document_text(
            str(payload.get("title") or ""), texts
        )
        results.append({"element": "document", **fit})
    return results


_ROLE_PALETTES = {
    "hook": {
        "accent": "#f5c56b",
        "accentSoft": "rgba(245,197,107,0.16)",
        "glow": "rgba(245,197,107,0.18)",
        "badge": "核心破題",
    },
    "tension": {
        "accent": "#e77d67",
        "accentSoft": "rgba(231,125,103,0.18)",
        "glow": "rgba(231,125,103,0.20)",
        "badge": "風險警訊",
    },
    "counterpoint": {
        "accent": "#e77d67",
        "accentSoft": "rgba(231,125,103,0.18)",
        "glow": "rgba(231,125,103,0.20)",
        "badge": "反方檢驗",
    },
    "mechanism": {
        "accent": "#39c6b0",
        "accentSoft": "rgba(57,198,176,0.16)",
        "glow": "rgba(57,198,176,0.18)",
        "badge": "機制拆解",
    },
    "evidence": {
        "accent": "#39c6b0",
        "accentSoft": "rgba(57,198,176,0.16)",
        "glow": "rgba(57,198,176,0.18)",
        "badge": "關鍵證據",
    },
    "payoff": {
        "accent": "#f5c56b",
        "accentSoft": "rgba(245,197,107,0.16)",
        "glow": "rgba(57,198,176,0.16)",
        "badge": "核心結論",
    },
    "context": {
        "accent": "#e7b65c",
        "accentSoft": "rgba(231,182,92,0.15)",
        "glow": "rgba(56,189,248,0.14)",
        "badge": "關鍵脈絡",
    },
}


def _role_palette(role):
    key = str(role or "").strip().lower()
    palette = dict(_ROLE_PALETTES.get(key) or _ROLE_PALETTES["context"])
    palette["role"] = key if key in _ROLE_PALETTES else "context"
    return palette


def _role_accent(role):
    return _role_palette(role)["accent"]


def _covered_by(text, other, threshold=0.8):
    """text 的用詞是否幾乎都已出現在 other 中（用來判斷重複內容）。"""
    terms = _terms(text)
    other_terms = _terms(other)
    if not terms:
        return True
    if not other_terms:
        return False
    return len(terms & other_terms) / float(len(terms)) >= threshold


# 一張投影片一個主張：畫面同時出現的數字上限為 3 個（與 slide_design 相同
# 規則），其餘數字隨旁白依序浮現，不再一次擠在同一頁。
MAX_VISIBLE_NUMBERS_PER_SLIDE = 3
_NUMBER_PATTERN = re.compile(r"\$?\d[\d,]*(?:\.\d+)?%?")


def _visible_numbers(text):
    """Distinct numbers in one text (same pattern as slide_design)."""
    return {
        match.strip("$").replace(",", "")
        for match in _NUMBER_PATTERN.findall(str(text or ""))
    }


def _cap_slide_numbers(title, point_rows, beats, max_numbers=3):
    """One claim per slide: at most ``max_numbers`` distinct numbers visible.

    Title numbers count first; point rows and narration beats are kept in
    order, dropping whole rows that would push the total over the cap.
    Dropped numbers stay in the narration audio — they are not shown on
    screen. Returns the filtered (point_rows, beats).
    """
    seen = _visible_numbers(title)
    kept_points = []
    for row in point_rows or []:
        numbers = _visible_numbers(row.get("text") if isinstance(row, dict) else row)
        if len(seen | numbers) <= max_numbers:
            seen |= numbers
            kept_points.append(row)
    kept_beats = []
    for beat in beats or []:
        numbers = _visible_numbers(beat.get("text") if isinstance(beat, dict) else beat)
        if len(seen | numbers) <= max_numbers:
            seen |= numbers
            kept_beats.append(beat)
    return kept_points, kept_beats


def _step_text(step):
    """All text a process/timeline card would show for one step."""
    if isinstance(step, dict):
        return " ".join(
            str(step.get(key) or "")
            for key in ("label", "title", "detail", "value", "time", "date")
        )
    return str(step or "")


def cap_process_steps(title, steps, max_numbers=MAX_VISIBLE_NUMBERS_PER_SLIDE):
    """Apply the slide number cap to process-flow steps.

    ``_cap_slide_numbers`` only covers title/point rows/beats, but a process
    layout renders ``steps`` directly (episode.tsx reads scene.steps, not the
    overlay plan), so an overview slide could still show 6+ numbers
    (MVRV S1: date 2026/12/11 + EP02 + cold/hot zones). Same rule as the
    slide cap: title numbers count first, steps are kept in order, whole
    steps that would push the distinct-number total over the cap are dropped.
    Dropped numbers stay in the narration audio.
    """
    seen = _visible_numbers(title)
    kept = []
    for step in steps or []:
        numbers = _visible_numbers(_step_text(step))
        if len(seen | numbers) <= max_numbers:
            seen |= numbers
            kept.append(step)
    return kept


def dedupe_points(points, title="", limit=MAX_POINTS):
    """整理投影片重點：去除空白、與標題重複、彼此重複的項目，保留原始索引。"""
    rows = []
    if isinstance(points, str):
        points = [points]
    for index, value in enumerate(points or []):
        if isinstance(value, dict):
            value = value.get("text") or value.get("detail") or value.get("label") or ""
        text = clean_spoken(value)
        if not text:
            continue
        if title and _covered_by(text, title):
            continue
        if any(_covered_by(text, row["text"]) for row in rows):
            continue
        rows.append({"text": text, "source_index": index})
        if len(rows) >= int(limit):
            break
    return rows


def _rect(identifier, left, top, right, bottom, *, fill, radius=0, stroke=None, line_width=0, keys=None, extra=None):
    payload = {
        "id": identifier,
        "x": round((left + right) / 2.0, 2), "y": round((top + bottom) / 2.0, 2),
        "width": round(right - left, 2), "height": round(bottom - top, 2),
        "radius": radius, "fill": fill,
        "stroke": stroke or "rgba(0,0,0,0)", "lineWidth": line_width if stroke else 0,
        "keys": keys if keys is not None else [[0.0, 1.0]],
    }
    if extra:
        payload.update(extra)
    return payload


def _text_item(
    identifier, kind, raw, lines, left, top, width, font_size, *, line_height, fill, weight,
    keys, background, background_source, backdrop, truncated=False, duration=0.0, slide=0,
    visible_to=None,
):
    height = len(lines) * font_size * line_height
    # 可見起始時間是第一個不透明度 >0 的 key（真逐點出現的重點在開場是
    # [0.0, 0.0] 隱藏，visibleFrom 必須是點亮時間，不是 keys[0] 的 0.0）。
    visible_from = next(
        (float(at) for at, value in (keys or []) if float(value) > 0), 0.0
    ) if keys else 0.0
    return {
        "id": identifier, "kind": kind,
        "role": "title" if kind == "title" else "media_caption",
        "text": "\n".join(lines), "raw": raw, "lineCount": len(lines),
        "x": round(left + width / 2.0, 2), "y": round(top + height / 2.0, 2),
        "width": round(width, 2), "height": round(height, 2),
        "fontFamily": FONT_FAMILY, "fontSize": int(font_size), "fontWeight": int(weight),
        "lineHeight": line_height, "fill": fill, "align": "left", "slide": slide,
        "keys": keys, "truncated": bool(truncated),
        "background": background, "backgroundSource": background_source, "backdrop": backdrop,
        "minOpacity": round(min([value for _, value in keys if value > 0] or [1.0]), 3),
        "visibleFrom": round(visible_from, 3),
        "visibleTo": round(float(duration if visible_to is None else visible_to), 3),
    }


def _point_times(points, segments, reveal_seconds, duration):
    """決定每個重點被「點亮」的時間：優先對齊口播，其次沿用既有 reveal 時間。"""
    count = len(points)
    if not count:
        return [], "none", []
    if segments:
        aligned = align_points_to_narration([row["text"] for row in points], segments, duration)
        if any(aligned["matched"]):
            return (
                [max(0.0, value - 0.3) for value in aligned["times"]],
                "narration_aligned", list(aligned["matched"]),
            )
    supplied = []
    for row in points:
        index = row["source_index"]
        value = reveal_seconds[index] if isinstance(reveal_seconds, (list, tuple)) and index < len(reveal_seconds) else None
        supplied.append(float(value) if isinstance(value, (int, float)) and 0 <= float(value) <= duration else None)
    if all(value is not None for value in supplied):
        times = []
        for value in supplied:
            times.append(max(value, times[-1]) if times else value)
        return times, "reveal_timestamps", [False] * count
    return (
        [round(duration * 0.9 * (index + 0.35) / count, 3) for index in range(count)],
        "proportional", [False] * count,
    )


def _point_keys(index, count, times, duration):
    """重點在被講到之前完全隱藏，講到時出現、點亮，下一點出現後退為次要亮度。

    F5（2026-12-12，run 48910323641 動感評估）：舊版讓每個重點在開場
    0.5–1.1s 就以 0.55 不透明度「預告」出現，畫面上一開始就看得到全部
    重點，只剩金框在移動——觀眾看到的是靜態投影片，不是逐點出現。
    真逐點出現：第一個 key 是 [0.0, 0.0]（隱藏），第二個 key 在講到該點
    的時間點亮為 1.0；Revideo keyJob 只在值 >0 時才進場滑入。
    """
    bright_at = float(times[index])
    keys = [[0.0, 0.0], [round(bright_at, 3), 1.0]]
    if index + 1 < count:
        next_at = max(float(times[index + 1]), bright_at + FADE_SECONDS + 0.05)
        if next_at < duration - 0.2:
            keys.append([round(next_at, 3), PAST_OPACITY])
    return keys


def _marker_keys(text_keys):
    mapping = {PENDING_OPACITY: 0.35, 1.0: 1.0, PAST_OPACITY: 0.45, 0.0: 0.0}
    return [[time, mapping.get(value, value)] for time, value in text_keys]


def _highlight_keys(text_keys):
    """只在該重點被講到（不透明度 1.0）時亮起聚焦底卡，講完或未講前自動退場。"""
    return [[time, 1.0 if value >= 0.99 else 0.0] for time, value in text_keys]


def _beat_keys(page, position, duration, next_page_start):
    """逐句重點：講到時出現，下一句出現後變暗，換頁前整頁淡出。"""
    beat = page[position]
    keys = [[round(beat["at"], 3), 1.0]]
    if position + 1 < len(page):
        keys.append([round(max(page[position + 1]["at"], beat["at"] + FADE_SECONDS + 0.05), 3), PAST_OPACITY])
    visible_to = duration
    if next_page_start is not None:
        leave = max(keys[-1][0] + FADE_SECONDS + 0.05, next_page_start - 0.45)
        keys.append([round(leave, 3), 0.0])
        visible_to = leave + FADE_SECONDS
    return keys, visible_to


def _stack_blocks(texts, width, height, fonts, max_lines_each):
    """直向堆疊：找出所有項目都排得下的最大字級。"""
    for font_size in fonts:
        blocks = [wrap_text(text, width, font_size)[0] for text in texts]
        if any(len(block) > max_lines_each or not block for block in blocks):
            continue
        gap = round(font_size * 0.62)
        total = sum(len(block) for block in blocks) * font_size * BODY_LINE_HEIGHT + gap * (len(blocks) - 1)
        if total <= height:
            return font_size, blocks, [False] * len(blocks), gap, total
    font_size = fonts[-1]
    gap = round(font_size * 0.62)
    kept = list(texts)
    while kept:
        for lines_each in range(max_lines_each, 0, -1):
            wrapped = [wrap_text(text, width, font_size, lines_each) for text in kept]
            blocks = [lines for lines, _ in wrapped]
            total = sum(len(block) for block in blocks) * font_size * BODY_LINE_HEIGHT + gap * (len(blocks) - 1)
            if total <= height:
                return font_size, blocks, [flag for _, flag in wrapped], gap, total
        kept.pop()
    return font_size, [], [], gap, 0.0


def _column_blocks(texts, column_width, height, fonts):
    """橫向分欄：每一欄的行數不得超過橫帶可容納的高度。"""
    for font_size in fonts:
        allowed = max(1, int(height // (font_size * BODY_LINE_HEIGHT)))
        blocks = [wrap_text(text, column_width, font_size)[0] for text in texts]
        if all(block and len(block) <= allowed for block in blocks):
            return font_size, blocks, [False] * len(blocks)
    font_size = fonts[-1]
    allowed = max(1, int(height // (font_size * BODY_LINE_HEIGHT)))
    wrapped = [wrap_text(text, column_width, font_size, allowed) for text in texts]
    return font_size, [lines for lines, _ in wrapped], [flag for _, flag in wrapped]


_BROLL_SPECS = {
    # media：(中心 x, 中心 y, 寬, 高)；area：文字區 (左, 右, 上, 下)。
    "full_bleed": {"media": (0, 0, 1920, 1080), "area": (-880, 160, -200, CONTENT_BOTTOM),
                   "orient": "stack", "anchor": "bottom", "panel": True, "backdrop": "media"},
    "inset": {"media": (0, 0, 1920, 1080), "area": (250, 880, -200, CONTENT_BOTTOM),
              "orient": "stack", "anchor": "center", "panel": True, "backdrop": "media"},
    "split_left": {"media": (-400, 43, 960, 540), "area": (130, 880, -200, CONTENT_BOTTOM),
                   "orient": "stack", "anchor": "center", "panel": True, "backdrop": "canvas"},
    "split_right": {"media": (400, 43, 960, 540), "area": (-880, -130, -200, CONTENT_BOTTOM),
                    "orient": "stack", "anchor": "center", "panel": True, "backdrop": "canvas"},
    "top_band": {"media": (0, -90, 1920, 1080), "mask": (-960, 960, 60, 540),
                 "area": (-880, 880, 84, CONTENT_BOTTOM),
                 "orient": "columns", "panel": False, "backdrop": "canvas"},
    "lower_band": {"media": (0, 167, 1920, 1080), "mask": (-960, 960, -540, 10),
                   "area": (-880, 880, -205, -14),
                   "orient": "columns", "panel": False, "backdrop": "canvas"},
}


_HERO_METRIC_RE = re.compile(
    r"(?:US\$|NT\$|\$)\s*\d[\d,，]*(?:\.\d+)?(?:\s*(?:億|萬|兆|B|M|K))?"
    r"|[+-]?\d[\d,，]*(?:\.\d+)?\s*(?:%|％|億美元|萬美元|億元|萬元|萬枚|億枚|兆美元|兆元|倍)"
)


def _extract_hero_metric(title, points, body):
    """從投影片文案抽取最具視覺衝擊力的關鍵數字，供全幅或空檔焦點卡放大呈現。"""
    candidates = [title] + [
        (item.get("text") if isinstance(item, dict) else item)
        for item in (points or [])
    ] + [body]
    for raw in candidates:
        cleaned = clean_spoken(raw)[:120]
        if not cleaned:
            continue
        match = _HERO_METRIC_RE.search(cleaned)
        if not match:
            continue
        value = re.sub(r"\s+", "", match.group(0))
        if len(value) > 14:
            continue
        prefix = cleaned[:match.start()].strip(" ：:，,。-—")
        suffix = cleaned[match.end():].strip(" ：:，,。-—")
        context = prefix[-12:] if len(prefix) >= 2 else suffix[:12]
        label = clean_spoken(context or title)[:14]
        return {"value": value, "label": label}
    return None


def _manual_geometry(position):
    position = str(position or "right").strip().lower()
    if position in ("full_background", "full_overlay"):
        return {
            "position": position, "full": True,
            "panel": {"x": 0, "y": 0, "width": 1920, "height": 1080,
                      "mediaWidth": 1920, "mediaHeight": 1080, "radius": 0,
                      "opacity": 0.34 if position == "full_overlay" else 1.0, "framed": False},
        }
    side = -1 if position.startswith("left") else 1
    wide = position.endswith("_wide")
    width, height, center_y = (980 if wide else 740), 640, -10
    center_x = side * (900 - width / 2.0)
    inner_edge = center_x - side * width / 2.0
    column = (-900.0, inner_edge - 50.0) if side > 0 else (inner_edge + 50.0, 900.0)
    return {
        "position": position, "full": False, "column": column,
        "top": center_y - height / 2.0, "bottom": center_y + height / 2.0,
        "panel": {"x": center_x, "y": center_y, "width": width, "height": height,
                  "mediaWidth": width - 40, "mediaHeight": height - 40, "radius": 18,
                  "opacity": 1.0, "framed": True},
    }


def manual_media_size(position):
    """人工素材在畫面上的實際像素尺寸；合成素材時間軸時必須使用同一尺寸。"""
    panel = _manual_geometry(position)["panel"]
    return int(panel["mediaWidth"]), int(panel["mediaHeight"])


def _clamp_keys_not_before(keys, earliest):
    """Push every key time to >= ``earliest`` (P 輪全幅釘選影片用）。

    keys 是 [[秒數, 不透明度], ...]；把早於 earliest 的 key 時間改為
    earliest，並保證時間嚴格遞增（同時間只留最後一個值）。用在全幅
    釘選影片窗口：窗口內只留標題列，投影片底板／逐句重點／卡片全部
    延到影片播完才出現——先放約 8 秒全幅影片，再切投影片（Mo 11:29
    「素材是主體就全幅、投影片是主體就不要放無關影片在後面」）。
    earliest <= 0 時原樣回傳。
    """
    try:
        floor = float(earliest or 0.0)
    except (TypeError, ValueError):
        return list(keys or [])
    if floor <= 0:
        return list(keys or [])
    clamped = []
    for at, value in (keys or []):
        try:
            when = max(float(at), floor)
        except (TypeError, ValueError):
            continue
        if clamped and when <= clamped[-1][0]:
            when = round(clamped[-1][0] + 0.05, 3)
        clamped.append([round(when, 3), value])
    return clamped


def build_overlay_plan(
    *, title="", points=None, body="", duration=12.0, media_role="broll",
    composition="full_bleed", manual_position="right", narration_segments=None,
    reveal_seconds=None, role="", overlay_mode="", full_background_video_until=None,
):
    """產生 B-roll／人工素材場景的文字疊層計畫；其他場景回傳 None。

    ``full_background_video_until``：全幅釘選影片窗口的結束秒數（P 輪）。
    有給時，窗口內只留頂部標題列＋字幕（標題 panel 不動），投影片底板
    （caption_panel）、逐句重點、重點卡片全部延到窗口結束才出現；不給
    時維持舊行為（底板從開場就在——O 輪就是這樣蓋住釘選影片的）。
    """
    media_role = str(media_role or "native")
    if media_role not in ("broll", "book_manual"):
        return None
    try:
        duration = max(1.0 / 30.0, float(duration))
    except (TypeError, ValueError):
        duration = 12.0
    title = clean_spoken(title)
    palette = _role_palette(role)
    accent = palette["accent"]
    accent_soft = palette["accentSoft"]
    overlay_mode = str(overlay_mode or "").strip().lower()
    rects, texts, findings = [], [], []
    manual = _manual_geometry(manual_position) if media_role == "book_manual" else None
    # P 輪：全幅釘選影片窗口的結束秒數——只在 full_background 時有意義。
    # 窗口內只留頂部標題列，投影片底板與逐句重點全部延到窗口結束才出現。
    video_until = 0.0
    if manual and str(manual.get("position") or "") == "full_background":
        try:
            video_until = max(0.0, float(full_background_video_until or 0.0))
        except (TypeError, ValueError):
            video_until = 0.0
    composition = str(composition or "full_bleed").strip().lower()
    if composition not in _BROLL_SPECS:
        composition = "full_bleed"
    spec = _BROLL_SPECS["full_bleed" if manual else composition]
    masks = []
    side_column = bool(manual and not manual["full"])

    if side_column:
        # 人工素材側欄版型：標題與重點放在素材另一側的同高文字欄，兩欄等高對齊。
        column_left, column_right = manual["column"]
        pad = 34.0
        rects.append(_rect(
            "text_panel", column_left, manual["top"], column_right, manual["bottom"],
            fill=PANEL_FILL, radius=18, stroke=PANEL_STROKE, line_width=2,
        ))
        rects.append(_rect(
            "text_panel_top_bar", column_left + 18, manual["top"], column_right - 18, manual["top"] + 5,
            fill=accent, radius=3, keys=[[0.1, 1.0]], extra={"sweep": True},
        ))
        inner_left = column_left + pad
        inner_width = column_right - column_left - 2 * pad
        cursor = manual["top"] + pad
        backdrop, background_source = "canvas", "declared_text_column_panel"
        title_font = COLUMN_TITLE_FONTS[-1]
        if title:
            title_font, title_lines, title_truncated = fit_text(
                title, inner_width, COLUMN_TITLE_FONTS, 2 if inner_width >= 900 else 3,
            )
            texts.append(_text_item(
                "title", "title", title, title_lines, inner_left, cursor, inner_width, title_font,
                line_height=TITLE_LINE_HEIGHT, fill=TITLE_COLOR, weight=900, keys=[[0.05, 1.0]],
                background=PANEL_FILL, background_source=background_source, backdrop=backdrop,
                truncated=title_truncated, duration=duration, slide=-20,
            ))
            cursor += len(title_lines) * title_font * TITLE_LINE_HEIGHT + 18
        rects.append(_rect("accent", inner_left, cursor, inner_left + 140, cursor + 6,
                           fill=accent, radius=3, keys=[[0.2, 1.0]], extra={"sweep": True}))
        cursor += 6 + 26
        area = (column_left, column_right, cursor - 0.0, manual["bottom"])
        area_pad_x, area_pad_y = pad, 0.0
        area_bottom_pad = pad
        orient, anchor, draw_panel = "stack", "top", False
    else:
        # 全幅／分割／橫帶版型：標題固定在上方標題列，左側搭配角色強調光柱。
        rects.append(_rect("title_panel", -860, -420, 860, -240, fill=PANEL_FILL, radius=18,
                           stroke="rgba(255,255,255,0.18)", line_width=2))
        rects.append(_rect("title_accent_strip", -856, -402, -846, -258, fill=accent, radius=5,
                           keys=[[0.08, 1.0]]))
        title_font = TITLE_FONTS[0]
        if title:
            title_font, title_lines, title_truncated = fit_text(title, 1640, TITLE_FONTS, 2)
            title_height = len(title_lines) * title_font * TITLE_LINE_HEIGHT
            texts.append(_text_item(
                "title", "title", title, title_lines, -820, -330 - title_height / 2.0, 1640, title_font,
                line_height=TITLE_LINE_HEIGHT, fill=TITLE_COLOR, weight=900, keys=[[0.05, 1.0]],
                background=PANEL_FILL, background_source="declared_title_panel", backdrop="media",
                truncated=title_truncated, duration=duration, slide=-24,
            ))
        rects.append(_rect("accent", -820, -235, -560, -229, fill=accent, radius=3,
                           keys=[[0.2, 1.0]], extra={"sweep": True}))
        if spec.get("mask"):
            left, right, top, bottom = spec["mask"]
            masks.append(_rect("band_mask", left, top, right, bottom, fill=CANVAS_FILL, keys=[]))
            edge = top if composition == "top_band" else bottom - 4
            masks.append(_rect("band_edge", left, edge, right, edge + 4, fill=accent, keys=[]))
        area = spec["area"]
        area_pad_x, area_pad_y = (30.0, 26.0) if spec["panel"] else (0.0, 0.0)
        area_bottom_pad = area_pad_y
        orient, anchor, draw_panel = spec["orient"], spec.get("anchor", "top"), spec["panel"]
        backdrop = spec["backdrop"] if not manual else "media"
        background_source = "declared_caption_panel" if draw_panel else "declared_band_mask"

    area_left, area_right, area_top, area_bottom = area
    content_left = area_left + area_pad_x
    content_width = area_right - area_left - 2 * area_pad_x
    content_height = area_bottom - area_top - area_pad_y - area_bottom_pad
    text_background = PANEL_FILL if (draw_panel or side_column) else CANVAS_FILL

    point_rows = dedupe_points(points, title)
    segments = normalize_segments(narration_segments)
    if segments:
        # 逐句秒數不含句間停頓；把時間軸等比例對齊到本幕實際長度，避免越後面越提早。
        spoken_total = segments[-1]["start"] + segments[-1]["duration"]
        if spoken_total > 0 and 0.8 <= spoken_total / duration < 0.999:
            stretch = duration / spoken_total
            segments = [
                {"text": row["text"], "start": round(row["start"] * stretch, 3),
                 "duration": round(row["duration"] * stretch, 3)}
                for row in segments
            ]
    beats = []
    if segments and overlay_mode != "points":
        if orient == "columns":
            beat_width = (content_width - 2 * 44.0) / 3.0 - MARKER_INDENT
            beat_lines = max(1, int(content_height // (BEAT_FONTS[0] * BODY_LINE_HEIGHT)))
        else:
            beat_width = content_width - MARKER_INDENT
            beat_lines = 2
        per_line = max(4, int(beat_width // (BEAT_FONTS[0] * 1.04)))
        max_chars = max(12, min(34, min(beat_lines, 3) * per_line - 1))
        for beat in extract_narration_beats(segments, title=title, max_chars=max_chars):
            at = max(0.8, float(beat["start"]) - 0.2)
            if at <= duration - 1.0:
                beats.append({"text": beat["text"], "at": at, "score": beat["score"]})
    # 一張投影片最多 3 個數字：標題先計，重點列與口播節拍依序保留，超過的
    # 整列捨去（不從句中挖數字，避免語句殘破）；捨去的數字仍在口播音訊裡。
    point_rows, beats = _cap_slide_numbers(
        title, point_rows, beats, MAX_VISIBLE_NUMBERS_PER_SLIDE
    )
    use_beats = bool(beats) and (
        overlay_mode == "beats"
        or not point_rows
        or (len(beats) >= 3 and duration / float(len(point_rows)) > STATIC_POINT_SECONDS)
    )
    if not use_beats and not point_rows:
        point_rows = dedupe_points([body], title, 1)

    mode = "title_only"
    timing_source = "none"
    matched = []
    page_count = 0
    if use_beats:
        mode = "beats"
        timing_source = "narration_beats"
        if orient == "columns":
            column_gap = 44.0
            column_width = (content_width - 2 * column_gap) / 3.0
            font_size, blocks, flags = _column_blocks(
                [beat["text"] for beat in beats], column_width - MARKER_INDENT, content_height, BEAT_FONTS,
            )
            pages = [list(range(start, min(start + 3, len(beats)))) for start in range(0, len(beats), 3)]
            tallest = max(len(block) for block in blocks) * font_size * BODY_LINE_HEIGHT
            top = area_top + area_pad_y + max(0.0, (content_height - tallest) / 2.0)
            placements = {}
            for page in pages:
                for slot, index in enumerate(page):
                    placements[index] = (content_left + slot * (column_width + column_gap), top)
        else:
            font_size, blocks, flags = None, [], []
            for candidate in BEAT_FONTS:
                wrapped = [wrap_text(beat["text"], content_width - MARKER_INDENT, candidate) for beat in beats]
                if all(len(lines) <= 2 for lines, _ in wrapped) or candidate == BEAT_FONTS[-1]:
                    wrapped = [wrap_text(beat["text"], content_width - MARKER_INDENT, candidate, 3) for beat in beats]
                    font_size = candidate
                    blocks = [lines for lines, _ in wrapped]
                    flags = [flag for _, flag in wrapped]
                    break
            gap = round(font_size * 0.66)
            line_px = font_size * BODY_LINE_HEIGHT
            pages, current, used = [], [], 0.0
            for index, block in enumerate(blocks):
                needed = len(block) * line_px + (gap if current else 0)
                if current and (len(current) >= MAX_BEATS_PER_PAGE or used + needed > content_height):
                    pages.append(current)
                    current, used, needed = [], 0.0, len(block) * line_px
                current.append(index)
                used += needed
            if current:
                pages.append(current)
            page_heights = [
                sum(len(blocks[index]) for index in page) * line_px + gap * (len(page) - 1)
                for page in pages
            ]
            tallest = max(page_heights)
            if anchor == "bottom":
                top = area_bottom - area_bottom_pad - tallest
            elif anchor == "center":
                top = area_top + area_pad_y + max(0.0, (content_height - tallest) / 2.0)
            else:
                top = area_top + area_pad_y
            if draw_panel:
                panel_enter = round(max(0.3, beats[0]["at"] - 0.25), 3)
                if video_until > 0:
                    # P 輪：全幅影片窗口內不畫投影片底板，播完才出現。
                    panel_enter = round(max(panel_enter, video_until), 3)
                rects.append(_rect(
                    "caption_panel", area_left, top - area_pad_y, area_right, top + tallest + area_bottom_pad,
                    fill=PANEL_FILL, radius=22, stroke=PANEL_STROKE, line_width=2,
                    keys=[[panel_enter, 1.0]],
                ))
                rects.append(_rect(
                    "caption_top_bar", area_left + 24, top - area_pad_y, area_right - 24, top - area_pad_y + 5,
                    fill=accent, radius=3, keys=[[panel_enter, 1.0]], extra={"sweep": True},
                ))
            placements = {}
            for page in pages:
                cursor_y = top
                for index in page:
                    placements[index] = (content_left, cursor_y)
                    cursor_y += len(blocks[index]) * line_px + gap
            column_width = content_width
        page_count = len(pages)
        for page_number, page in enumerate(pages):
            page_beats = [beats[index] for index in page]
            next_start = beats[pages[page_number + 1][0]]["at"] if page_number + 1 < len(pages) else None
            for position, index in enumerate(page):
                keys, visible_to = _beat_keys(page_beats, position, duration, next_start)
                if video_until > 0:
                    # P 輪：窗口內的逐句重點延到影片播完才出現（先看影片，再看投影片）。
                    keys = _clamp_keys_not_before(keys, video_until)
                left, top_y = placements[index]
                block = blocks[index]
                block_height = len(block) * font_size * BODY_LINE_HEIGHT
                rects.append(_rect(
                    "beat%d_highlight" % index,
                    left - 10, top_y - 6, left + column_width + 6, top_y + block_height + 6,
                    fill=accent_soft, radius=12, stroke=accent, line_width=1,
                    keys=_highlight_keys(keys),
                ))
                texts.append(_text_item(
                    "beat%d" % index, "beat", beats[index]["text"], block, left + MARKER_INDENT, top_y,
                    column_width - MARKER_INDENT, font_size, line_height=BODY_LINE_HEIGHT, fill=BODY_COLOR,
                    weight=750, keys=keys, background=text_background, background_source=background_source,
                    backdrop=backdrop, truncated=flags[index], duration=duration, slide=14, visible_to=visible_to,
                ))
                marker_height = (len(block) if orient == "columns" else 1) * font_size * BODY_LINE_HEIGHT - 12
                rects.append(_rect(
                    "beat%d_marker" % index, left, top_y + 6, left + 6, top_y + 6 + marker_height,
                    fill=accent, radius=3, keys=_marker_keys(keys),
                ))
    elif point_rows:
        mode = "points"
        if orient == "columns":
            point_rows = point_rows[:MAX_POINTS]
            count = len(point_rows)
            column_gap = 44.0
            column_width = (content_width - column_gap * (count - 1)) / float(count)
            font_size, blocks, flags = _column_blocks(
                [row["text"] for row in point_rows], column_width - MARKER_INDENT, content_height, BODY_FONTS,
            )
            tallest = max(len(block) for block in blocks) * font_size * BODY_LINE_HEIGHT
            top = area_top + area_pad_y + max(0.0, (content_height - tallest) / 2.0)
            placements = [(content_left + slot * (column_width + column_gap), top) for slot in range(count)]
            item_width = column_width - MARKER_INDENT
        else:
            font_size, blocks, flags, gap, total = _stack_blocks(
                [row["text"] for row in point_rows], content_width - MARKER_INDENT, content_height,
                BODY_FONTS, 3 if len(point_rows) > 1 else 6,
            )
            point_rows = point_rows[:len(blocks)]
            if anchor == "bottom":
                top = area_bottom - area_bottom_pad - total
            elif anchor == "center":
                top = area_top + area_pad_y + max(0.0, (content_height - total) / 2.0)
            else:
                top = area_top + area_pad_y
            if draw_panel and blocks:
                # P 輪：全幅影片窗口內不畫投影片底板，播完才出現。
                _panel_at = round(max(0.25, video_until), 3) if video_until > 0 else 0.25
                rects.append(_rect(
                    "caption_panel", area_left, top - area_pad_y, area_right, top + total + area_bottom_pad,
                    fill=PANEL_FILL, radius=22, stroke=PANEL_STROKE, line_width=2, keys=[[_panel_at, 1.0]],
                ))
                rects.append(_rect(
                    "caption_top_bar", area_left + 24, top - area_pad_y, area_right - 24, top - area_pad_y + 5,
                    fill=accent, radius=3, keys=[[_panel_at, 1.0]], extra={"sweep": True},
                ))
            placements = []
            cursor_y = top
            for block in blocks:
                placements.append((content_left, cursor_y))
                cursor_y += len(block) * font_size * BODY_LINE_HEIGHT + gap
            item_width = content_width - MARKER_INDENT
        times, timing_source, matched = _point_times(point_rows, segments, reveal_seconds, duration)
        for index, (row, block) in enumerate(zip(point_rows, blocks)):
            keys = _point_keys(index, len(blocks), times, duration)
            if video_until > 0:
                # P 輪：窗口內的重點卡片延到影片播完才出現。
                keys = _clamp_keys_not_before(keys, video_until)
            left, top_y = placements[index]
            block_height = len(block) * font_size * BODY_LINE_HEIGHT
            highlight_width = (column_width if orient == "columns" else content_width)
            rects.append(_rect(
                "point%d_highlight" % index,
                left - 10, top_y - 6, left + highlight_width + 6, top_y + block_height + 6,
                fill=accent_soft, radius=12, stroke=accent, line_width=1,
                keys=_highlight_keys(keys),
            ))
            texts.append(_text_item(
                "point%d" % index, "point", row["text"], block, left + MARKER_INDENT, top_y, item_width,
                font_size, line_height=BODY_LINE_HEIGHT, fill=BODY_COLOR, weight=750, keys=keys,
                background=text_background, background_source=background_source, backdrop=backdrop,
                truncated=flags[index], duration=duration, slide=14,
            ))
            marker_height = (len(block) if orient == "columns" else 1) * font_size * BODY_LINE_HEIGHT - 12
            rects.append(_rect(
                "point%d_marker" % index, left, top_y + 6, left + 6, top_y + 6 + marker_height,
                fill=accent, radius=3, keys=_marker_keys(keys),
            ))

    # 安全區底緣進度光軌：讓整幕持續推進，消滅靜止投影片的呆板感。
    rects.append(_rect(
        "scene_progress_track", -900, SAFE_BOTTOM - 5, 900, SAFE_BOTTOM - 1,
        fill="rgba(255,255,255,0.12)", radius=2, keys=[],
    ))
    rects.append(_rect(
        "scene_progress_fill", -900, SAFE_BOTTOM - 5, 900, SAFE_BOTTOM - 1,
        fill=accent, radius=2, keys=[], extra={"progressSweep": True},
    ))

    for item in texts:
        bottom = item["y"] + item["height"] / 2.0
        if bottom > SAFE_BOTTOM + 0.5:
            findings.append("overlay_text_below_safe_area:" + item["id"])
        if abs(item["x"]) + item["width"] / 2.0 > CANVAS_WIDTH / 2.0 + 0.5:
            findings.append("overlay_text_outside_canvas:" + item["id"])

    # 極短場景的保護：任何出現／變暗時間都不得晚於本幕結束。
    latest_key = max(0.0, duration - 0.05)
    for item in rects + texts:
        item["keys"] = [
            [round(min(max(0.0, float(at)), latest_key), 3), value] for at, value in item["keys"]
        ]

    media_frame = None
    if not manual:
        center_x, center_y, width, height = spec["media"]
        media_frame = {"x": center_x, "y": center_y, "width": width, "height": height,
                       "framed": width < CANVAS_WIDTH}
    hero_metric = _extract_hero_metric(title, point_rows, body)
    ambient_focal = None
    if manual and not manual["full"]:
        ambient_focal = {
            "badge": palette["badge"],
            "headline": clean_spoken(title)[:26],
            "metricValue": hero_metric["value"] if hero_metric else "",
            "metricLabel": hero_metric["label"] if hero_metric else "",
            "accent": accent,
            "accentSoft": accent_soft,
        }
    return {
        "version": 2,
        "mode": mode,
        "composition": manual["position"] if manual else composition,
        "accent": accent,
        "theme": palette,
        "heroMetric": hero_metric,
        "ambientFocal": ambient_focal,
        "cinematicScrim": bool(
            (manual and manual["full"]) or (not manual and composition in ("full_bleed", "inset"))
        ),
        "cornerBrackets": bool(
            (manual and not manual["full"]) or (media_frame and media_frame["framed"])
        ),
        "fadeSeconds": FADE_SECONDS,
        "titleFontSize": int(title_font),
        "timingSource": timing_source,
        "matchedPoints": matched,
        "pageCount": page_count,
        "truncatedCount": sum(1 for item in texts if item["truncated"]),
        "mediaFrame": media_frame,
        "manualPanel": manual["panel"] if manual else None,
        "masks": masks,
        "rects": rects,
        "texts": texts,
        "findings": findings,
    }
