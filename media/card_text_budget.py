"""Plan 層文案預算表（Daily 驗收第 9 項：Plan 層文案預算教學）。

背景：31be68f 已把 revideo_engine/src/scenes/episode.tsx 改為 fail-loud——
原生卡片固定 42px（MIN_BODY_FONT_PX），取消長度縮小迴圈，超長文案在
render 時直接 throw。fail-loud 本身已在 TSX 裡；本模組是 Plan 層的同一份
預算，讓超長文案在生成／切分／驗證時就被攔下，絕對不要走到 render 才 throw。

預算來源：episode.tsx 的卡片幾何（卡片寬、42px、行距 1.48）與
media/slide_layout_telemetry.py 的同一套字寬模型（_estimate_wrapped_lines）。
字數上限是「全形字最壞情況」：一行能排幾個全形字 × 行數；中英混排實際能排
更多字，因此驗證一律以「行數」為準、字數只做生成時的快速指導。

行數預算（42px，見 episode.tsx 註解）：
  addCard：標題 ≤2 行、內文 ≤4 行、合計 ≤5 行；卡片高 470px。
  evidence：內文 ≤5 行；卡片高 500px。
  timeline：時間＋標籤＋說明共 ≤3 行。
  bar：軸標籤＋數值共 ≤2 行。
  metric KPI 說明：≤4 行。
  標題（原生標題列）：≤2 行、≤48 字（TSX clean 上限）。

字數預算（全形字最壞情況，實測幾何核對於 tests/test_plan_text_budget.py）：
  quote（1420 卡）：標題 ≤56 字、內文 ≤112 字、合計 ≤140 字。
  comparison（760 卡）：標題 ≤26 字、內文 ≤52 字、合計 ≤65 字。
  process／metric（590 卡）：標題 ≤18 字、內文 ≤36 字、合計 ≤45 字。
  process／metric（470 卡）：標題 ≤12 字、內文 ≤24 字、合計 ≤30 字。
  process／metric（370 卡）：標題 ≤8 字、內文 ≤16 字、合計 ≤20 字。
  evidence quote（900 卡）：引文＋來源共 ≤80 字。
  evidence support（620 卡）：四項佐證共 ≤50 字。
  timeline（每項）：時間＋標籤＋說明共 ≤18 字。
  bar（每欄）：軸標籤＋數值共 ≤2 行（約 ≤8 個全形字；Ethereum＋120B 這類
    拉丁標籤＋短數值剛好 2 行，標籤須短）。
  metric KPI 說明（標籤＋補充）：590 卡 ≤40 字、470 卡 ≤28 字、370 卡 ≤20 字。

三個攔截點：
  生成：presentation.synthesize_visual_elements／fill_slide_bodies_from_narration
    不產生超長文案（本模組的預算表＋孤數字守衛供其呼叫）。
  切分：presentation.split_long_slide_pages 產出的續頁必須通過
    validate_split_page；切分絕不把數字與單位切開（見
    scripts/narration_beats.truncate_at_token_boundary）。
  驗證：validate_scene_payload(scene) 在 render_revideo_slide 呼叫 node 之前
    先跑一次 build_revideo_text_layout，溢出／小字／缺內容／重疊／截斷一律
     raising CardTextBudgetError（附卡片類型與字數），絕不放行到 render。
"""
from __future__ import annotations

import re

from media.slide_layout_telemetry import (
    BODY_FONT_FLOOR_PX,
    _estimate_wrapped_lines,
    build_revideo_text_layout,
)

BODY_FONT_PX = BODY_FONT_FLOOR_PX
TITLE_MAX_CHARS = 48
TITLE_WRAP_WIDTH_PX = 1580

# 數字後面緊接這些單位時，數字＋單位是一組意思，不可拆開，也不是獨立指標。
# 「7月」「6週」是日期／期間，不是「7」「6」這兩個數字本身。
DATE_DURATION_UNITS = (
    "季度", "小時", "分鐘",
    "年", "月", "週", "周", "日", "天", "秒", "季",
)
_METRIC_UNITS = (
    "%", "％", "億美元", "萬美元", "億元", "萬元", "萬枚", "億枚",
    "美元", "美金", "萬", "億", "兆", "元", "枚", "顆", "倍", "點",
)
_NUMBER_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])[-+]?\d[\d,]*(?:\.\d+)?\s*(?:"
    + "|".join(_METRIC_UNITS + DATE_DURATION_UNITS)
    + r")?"
)
_LONE_NUMBER_RE = re.compile(
    r"^[-+]?\d[\d,，]*(?:\.\d+)?\s*(?:" + "|".join(DATE_DURATION_UNITS) + r")?$"
)
_UNIT_CHARS = set("".join(_METRIC_UNITS + DATE_DURATION_UNITS))


def is_date_duration_token(token):
    """「7月」「6週」「3日」這類日期／期間 token：不是可上屏的獨立指標。"""
    token = str(token or "").strip()
    return bool(token) and any(token.endswith(unit) for unit in DATE_DURATION_UNITS)


def number_tokens(text):
    """依單位感知的數字 token 清單（「7月」是一組 token，不是「7」）。"""
    return [token.strip() for token in _NUMBER_TOKEN_RE.findall(str(text or "")) if token.strip()]


def metric_numbers(text):
    """可當作指標值的數字 token：排除日期／期間（「7月」「6週」不是指標）。"""
    return [token for token in number_tokens(text) if not is_date_duration_token(token)]


def is_lone_number_text(text):
    """整段文字只有一個光禿數字（或數字＋日期／期間單位），語意空洞，不得上屏。

    例如 slide 11 續中央大數字「7」（源自「7月」）、slide 4 續「6」（源自「6週」）。
    帶有計量單位的完整數量（「5.71億美元」「2.82%」「47,795美元」）不是孤數字；
    KPI 數值欄位本身不在此限（它有標籤說明，例如恐懼貪婪指數 7），本檢查只用在
    標題／內文／重點／時間軸說明這類需要自帶語意的文字欄位；時間軸 time 欄位
    的「7月」是合法的時間標記，同樣不在此限。
    """
    text = str(text or "").strip()
    if not text:
        return False
    return bool(_LONE_NUMBER_RE.match(text))


# -- 字數預算表：(卡片內寬 px, 標題行數上限, 內文行數上限, 合計行數上限) ------
# 內寬 = 卡片寬 − 112（addCard 左右各留 56px）；evidence 內寬同理。
# 字數上限以全形字最壞情況推導：chars_per_line(內寬) × 行數。
ADD_CARD_WIDTHS = {
    # layout → (卡片寬, 內寬)
    "quote": (1420, 1308),
    "comparison": (760, 648),
    "process_2": (590, 478),
    "process_3": (470, 358),
    "process_4": (370, 258),
}
CARD_HEADING_MAX_LINES = 2
CARD_DETAIL_MAX_LINES = 4
CARD_TOTAL_MAX_LINES = 5
EVIDENCE_QUOTE_WIDTH = 788   # 900 − 112
EVIDENCE_SUPPORT_WIDTH = 508  # 620 − 112
EVIDENCE_DETAIL_MAX_LINES = 5
TIMELINE_WIDTH = 360
TIMELINE_MAX_LINES = 3
BAR_MAX_LINES = 2
METRIC_KPI_SUB_MAX_LINES = 4


def chars_per_line(inner_width, font_px=BODY_FONT_PX):
    """全形字最壞情況下一行能排幾個字（與 TSX wrapForBox 同一字寬模型）。"""
    max_width = max(font_px * 4, inner_width - font_px * 1.5)
    return max(1, int(max_width // (font_px * 1.04)))


def char_budget(inner_width, max_lines, font_px=BODY_FONT_PX):
    """字數預算：chars_per_line × 行數（全形字最壞情況）。"""
    return chars_per_line(inner_width, font_px) * int(max_lines)


# 生成時查的靜態字數預算表（驗證時仍以行數為準）。
CHAR_BUDGETS = {
    "quote": {"heading": 56, "detail": 112, "total": 140},
    "comparison": {"heading": 26, "detail": 52, "total": 65},
    "process_2": {"heading": 18, "detail": 36, "total": 45},
    "process_3": {"heading": 12, "detail": 24, "total": 30},
    "process_4": {"heading": 8, "detail": 16, "total": 20},
    "metric_kpi_sub_2": {"total": 40},
    "metric_kpi_sub_3": {"total": 28},
    "metric_kpi_sub_4": {"total": 20},
    "evidence_quote": {"total": 80},
    "evidence_support": {"total": 50},
    "timeline_item": {"total": 18},
    "bar_label_value": {"total": 8},
    "title": {"total": TITLE_MAX_CHARS},
}


def card_width_for_count(count):
    """process／metric 卡片寬：1–2 張 590px、3 張 470px、4 張 370px（與 TSX 一致）。"""
    count = max(1, int(count or 1))
    if count >= 4:
        return 370
    if count == 3:
        return 470
    return 590


def estimate_lines(text, inner_width, font_px=BODY_FONT_PX):
    """與 TSX wrapForBox 同一字寬模型估算行數（telemetry 的共用實作）。"""
    return _estimate_wrapped_lines(text, inner_width, font_px)


class CardTextBudgetError(ValueError):
    """Plan 層文案預算錯誤：超長文案在 render 之前被攔下。

    屬性：card_type（卡片類型）、field（欄位）、text（原文）、chars（字數）、
    lines（行數）、max_lines（行數上限）、max_chars（字數預算）。
    """

    def __init__(self, card_type, field, text, lines, max_lines, max_chars=None,
                 message=None):
        self.card_type = card_type
        self.field = field
        self.text = str(text or "")
        self.chars = len(self.text)
        self.lines = int(lines)
        self.max_lines = int(max_lines)
        self.max_chars = max_chars
        if message is not None:
            super().__init__(message)
            return
        super().__init__(
            "卡片文字超出 42px 行數預算：{card}／{field}（{chars} 字／{lines} 行；"
            "上限 {max_lines} 行、約 {max_chars} 字）：{text!r}".format(
                card=card_type, field=field, chars=self.chars, lines=self.lines,
                max_lines=self.max_lines,
                max_chars=max_chars if max_chars is not None else "?",
                text=self.text[:60],
            )
        )


def check_lines_fit(text, inner_width, max_lines, *, card_type, field,
                    font_px=BODY_FONT_PX, max_chars=None):
    """行數檢查：超出就 raising CardTextBudgetError；通過回傳行數。"""
    lines = estimate_lines(text, inner_width, font_px) if str(text or "").strip() else 0
    if lines > int(max_lines):
        raise CardTextBudgetError(card_type, field, text, lines, max_lines,
                                  max_chars if max_chars is not None
                                  else char_budget(inner_width, max_lines, font_px))
    return lines


def check_not_lone_number(text, *, card_type, field):
    """孤數字守衛：整段只有光禿數字／數字＋單位時 raising。"""
    if is_lone_number_text(text):
        raise CardTextBudgetError(
            card_type, field, text, 1, 1, max_chars=0,
            message=(
                "卡片文字是孤數字指標：{card}／{field} 只有 {text!r}，"
                "語意空洞（數字與單位被切開，例如「7月」只剩「7」）"
            ).format(card=card_type, field=field, text=str(text or "").strip()),
        )
    return False


def _title_font_size(title):
    length = len(str(title or ""))
    if length > 36:
        return 36
    if length > 28:
        return 42
    if length > 18:
        return 48
    return 58


def validate_scene_payload(scene, slide_index=0):
    """驗證一份 TSX scene payload 是否符合 42px 行數預算（plan-time 檢查）。

    以 media.slide_layout_telemetry.build_revideo_text_layout 為準：
    它與 episode.tsx 共用同一套字寬／幾何模型，溢出／小字／缺內容／重疊／
    低對比／截斷任一項成立即 raising CardTextBudgetError（附卡片類型與字數），
    絕不放行到 render。另加兩項 telemetry 不檢查的項目：
    標題超過 48 字（TSX clean 上限，超過會被靜靜切掉），以及孤數字文字。
    通過回傳 telemetry layout dict。
    """
    scene = scene if isinstance(scene, dict) else {}
    layout = build_revideo_text_layout(scene, int(slide_index) + 1)
    issues = []
    title = str(scene.get("title") or "")
    if len(title) > TITLE_MAX_CHARS:
        issues.append(
            "title_over_chars:title:{n} 字／{limit} 字上限".format(
                n=len(title), limit=TITLE_MAX_CHARS)
        )
    else:
        title_lines = estimate_lines(title, TITLE_WRAP_WIDTH_PX, _title_font_size(title))
        if title_lines > 2:
            issues.append(
                "title_lines_overflow:title:{n} 行／2 行上限".format(n=title_lines)
            )
    for finding in layout.get("overflow_findings") or []:
        issues.append(str(finding))
    if layout.get("small_text_count"):
        issues.append("small_text_count:{}".format(layout["small_text_count"]))
    for item in layout.get("empty_required_content") or []:
        issues.append("empty_required_content:" + str(item))
    if layout.get("overlap_count"):
        issues.append("overlap_count:{}".format(layout["overlap_count"]))
    if layout.get("low_contrast_count"):
        issues.append("low_contrast_count:{}".format(layout["low_contrast_count"]))
    if layout.get("unknown_contrast_count"):
        issues.append("unknown_contrast_count:{}".format(layout["unknown_contrast_count"]))
    overlay = layout.get("overlay") or {}
    truncated = overlay.get("truncated_text_count") or 0
    if truncated:
        issues.append("overlay_text_truncated:{}".format(truncated))
    # 孤數字守衛：標題／內文／重點欄位不得只有光禿數字。
    # KPI value 欄位有標籤說明，不檢查；timeline time／date 欄位是合法時間標記，不檢查。
    media_role = str(scene.get("mediaRole") or "native")
    if media_role == "native":
        for field in ("quote", "body", "source"):
            if str(scene.get(field) or "").strip():
                check_not_lone_number(scene.get(field), card_type=layout.get("layout") or "quote",
                                      field=field)
        for key, card_type in (("cards", "metric"), ("steps", "process"), ("events", "timeline")):
            for index, item in enumerate(scene.get(key) or []):
                if not isinstance(item, dict):
                    check_not_lone_number(item, card_type=card_type, field=key + "[{}]".format(index))
                    continue
                for field in ("label", "title", "detail"):
                    if str(item.get(field) or "").strip():
                        check_not_lone_number(item.get(field), card_type=card_type,
                                              field="{}{}[{}]".format(key, field, index))
        for key in ("left", "right"):
            for index, item in enumerate(scene.get(key) or []):
                if str(item or "").strip():
                    check_not_lone_number(item, card_type="comparison", field="{}[{}]".format(key, index))
        for index, item in enumerate(scene.get("supporting") or []):
            if isinstance(item, dict):
                for field in ("label", "detail", "value"):
                    if str(item.get(field) or "").strip():
                        check_not_lone_number(item.get(field), card_type="evidence_support",
                                              field="supporting.{}[{}]".format(field, index))
            elif str(item or "").strip():
                check_not_lone_number(item, card_type="evidence_support",
                                      field="supporting[{}]".format(index))
    else:
        # 疊層場景：重點／逐句文字不得只有光禿數字（標題除外）。
        for item in (scene.get("overlay") or {}).get("texts") or []:
            if not isinstance(item, dict):
                continue
            if str(item.get("kind") or "") in ("point", "beat"):
                for field in ("raw", "text"):
                    if str(item.get(field) or "").strip():
                        check_not_lone_number(item.get(field), card_type="overlay",
                                              field="{}:{}".format(item.get("kind"), item.get("id") or "?"))
    if issues:
        detail = "; ".join(issues)
        raise CardTextBudgetError(
            layout.get("layout") or "scene", "payload",
            "slide {}: {}".format(int(slide_index) + 1, detail),
            0, 0, max_chars=0,
            message=(
                "第 {slide} 張投影片文案超出 42px 預算（plan-time 攔截，未送 render）：{detail}"
            ).format(slide=int(slide_index) + 1, detail=detail),
        )
    return layout


def validate_split_page(title, body, *, layout_hint="evidence"):
    """檢查 split_long_slide_pages 產出的續頁（標題＋內文）是否符合預算。

    續頁 layout 常為空字串，_layout 會退回 evidence 分支，因此以 evidence
    引言預算（引文＋來源共 ≤80 字／≤5 行）為準；標題 ≤48 字；每行內文不得
    是孤數字。回傳問題字串清單（空＝通過）。
    """
    issues = []
    title = str(title or "")
    body = str(body or "")
    if len(title) > TITLE_MAX_CHARS:
        issues.append("title_over_chars:{n} 字／{limit} 字上限".format(
            n=len(title), limit=TITLE_MAX_CHARS))
    if is_lone_number_text(title):
        issues.append("lone_number_title:{!r}".format(title))
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        if is_lone_number_text(line):
            issues.append("lone_number_body_line:{!r}".format(line))
    if layout_hint in ("evidence", ""):
        lines = estimate_lines(body, EVIDENCE_QUOTE_WIDTH) if body.strip() else 0
        if lines > EVIDENCE_DETAIL_MAX_LINES:
            issues.append(
                "split_body_lines_overflow:{n} 行／{limit} 行上限（約 {chars} 字）".format(
                    n=lines, limit=EVIDENCE_DETAIL_MAX_LINES,
                    chars=char_budget(EVIDENCE_QUOTE_WIDTH, EVIDENCE_DETAIL_MAX_LINES))
            )
    return issues


def check_title_term_consistency(slide_title, section_text):
    """標題—章節用詞對照檢查（advisory 工具函式，不接渲染流程、不擋流程）。

    slide_title 的每個雙字組若在 section_text（章節文字）中完全找不到，
    且覆蓋率 < 0.5，回傳缺失的關鍵詞清單。例如 slide 標題寫「自動化貨幣」，
    章節寫「AI貨幣」：雙字組「自動」「動化」「化貨」皆不在章節文字裡，
    覆蓋率只有 0.25，就會被標出。

    注意：本檢查只適合人工拿「章節標題」來對照，不適合拿口播逐字比對——
    實測在 2026-12-13 真實劇本上，以口播為比對對象時誤報 9/14：標題是
    編輯性改寫（「今日結論」「監管動作」「失血」等本來就不逐字出現在口播
    裡），與真正用詞不一致無法以 n-gram 區分。可靠的自動檢查需要劇本
    以結構化欄位提供章節標題（目前 plan 層沒有），見回報給 coordinator。
    """
    title = "".join(str(slide_title or "").split())
    section = "".join(str(section_text or "").split())
    if not title or not section:
        return []
    bigrams = {title[index:index + 2] for index in range(max(0, len(title) - 1))}
    cjk_bigrams = {gram for gram in bigrams if any("\u2e80" <= char <= "\u9fff" for char in gram)}
    if not cjk_bigrams:
        return []
    missing = sorted(gram for gram in cjk_bigrams if gram not in section)
    if len(missing) / float(len(cjk_bigrams)) < 0.5:
        return []
    return missing
