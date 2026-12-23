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

import copy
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


class SlideBudgetSkipped(RuntimeError):
    """單張投影片文案預算修復失敗：跳過該張、繼續渲染其餘投影片。

    repair_scene_payload 全數失敗時由呼叫端 raising（本模組只回傳 None，
    不直接 raising），讓 render 迴圈能以佔位影片＋skip audit 繼續，而不是
    讓整輪人間蒸發（run 49124385830：單張 slide 14 低對比就終止整個 workflow）。
    """


def _payload_issues(scene, slide_index=0):
    """不拋錯的問題清單：validate_scene_payload 與 repair_scene_payload 共用。

    與舊版 validate 相同的檢查（標題字數／行數、telemetry overflow／小字／
    缺內容／重疊／低對比／未知對比／疊層截斷、孤數字守衛），只差在孤數字
    不直接 raising、改收進清單——訊息保留「孤數字」字樣，舊測試仍通過。
    回傳 (issues, layout)。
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
    lone_checks = []
    if media_role == "native":
        for field in ("quote", "body", "source"):
            if str(scene.get(field) or "").strip():
                lone_checks.append((scene.get(field), layout.get("layout") or "quote", field))
        for key, card_type in (("cards", "metric"), ("steps", "process"), ("events", "timeline")):
            for index, item in enumerate(scene.get(key) or []):
                if not isinstance(item, dict):
                    lone_checks.append((item, card_type, key + "[{}]".format(index)))
                    continue
                for field in ("label", "title", "detail"):
                    if str(item.get(field) or "").strip():
                        lone_checks.append((item.get(field), card_type,
                                            "{}{}[{}]".format(key, field, index)))
        for key in ("left", "right"):
            for index, item in enumerate(scene.get(key) or []):
                if str(item or "").strip():
                    lone_checks.append((item, "comparison", "{}[{}]".format(key, index)))
        for index, item in enumerate(scene.get("supporting") or []):
            if isinstance(item, dict):
                for field in ("label", "detail", "value"):
                    if str(item.get(field) or "").strip():
                        lone_checks.append((item.get(field), "evidence_support",
                                            "supporting.{}[{}]".format(field, index)))
            elif str(item or "").strip():
                lone_checks.append((item, "evidence_support", "supporting[{}]".format(index)))
    else:
        # 疊層場景：重點／逐句文字不得只有光禿數字（標題除外）。
        for item in (scene.get("overlay") or {}).get("texts") or []:
            if not isinstance(item, dict):
                continue
            if str(item.get("kind") or "") in ("point", "beat"):
                for field in ("raw", "text"):
                    if str(item.get(field) or "").strip():
                        lone_checks.append((item.get(field), "overlay",
                                            "{}:{}".format(item.get("kind"), item.get("id") or "?")))
    for text, card_type, field in lone_checks:
        if is_lone_number_text(text):
            issues.append(
                "lone_number:{card}／{field} 只有 {text!r}（孤數字，語意空洞）".format(
                    card=card_type, field=field, text=str(text or "").strip())
            )
    return issues, layout


def validate_scene_payload(scene, slide_index=0):
    """驗證一份 TSX scene payload 是否符合 42px 行數預算（plan-time 檢查）。

    以 media.slide_layout_telemetry.build_revideo_text_layout 為準：
    它與 episode.tsx 共用同一套字寬／幾何模型，溢出／小字／缺內容／重疊／
    低對比／截斷任一項成立即 raising CardTextBudgetError（附卡片類型與字數），
    絕不放行到 render。另加兩項 telemetry 不檢查的項目：
    標題超過 48 字（TSX clean 上限，超過會被靜靜切掉），以及孤數字文字。
    通過回傳 telemetry layout dict。

    注意：直接呼叫仍會 raising——render 路徑請用 repair_scene_payload
    先修復（修不好才跳過單張），不要直接用本函式終止整輪。
    """
    issues, layout = _payload_issues(scene, slide_index)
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


_CLAUSE_SEPARATORS = ("。", "，", "、", "；", "：", "｜", " ")
_REPAIR_MAX_TARGETED_STEPS = 12
# quote 卡（1420×470、內寬 1308）：標題 ≤2 行、內文 ≤4 行、合計 ≤5 行。
_QUOTE_INNER_WIDTH = 1308
_QUOTE_HEADING_MAX_LINES = 2
_QUOTE_SUPPORT_MAX_CHARS = 28
_QUOTE_SUPPORT_MAX_ITEMS = 2


def _retreat_from_token(text, cut):
    """切點若落在數字 token（「5.71億美元」「10月21日」）中間，退回該 token 開頭。"""
    for match in _NUMBER_TOKEN_RE.finditer(str(text or "")):
        if match.start() < cut < match.end():
            return match.start()
    return cut


def _cut_at_token_boundary(text, limit):
    """把 text 截到最多 limit 字，絕不在數字／數字＋單位／ASCII 連續串中間切斷。

    切點若落在連續 ASCII 字母／數字串（ETF、47,795）內或數字 token
    （「5.71億美元」「10月21日」）中間，一律退回該串／該數字的開頭；
    寧可少留字，也不能留下被切一半的數字（run 49124385830 修復教訓：
    「+4.181億美元」被切成「+4.18」）。與 scripts/narration_beats
    .truncate_at_token_boundary 同一邏輯。
    """
    text = str(text or "")
    if len(text) <= limit or limit <= 0:
        return text[:max(0, limit)]
    cut = limit
    # ASCII 連續串內：退回該串開頭。
    if (cut < len(text)
            and text[cut - 1].isascii() and text[cut - 1].isalnum()
            and text[cut].isascii() and text[cut].isalnum()):
        while cut > 0 and text[cut - 1].isascii() and text[cut - 1].isalnum():
            cut -= 1
    cut = _retreat_from_token(text, cut)
    return text[:cut].rstrip(" ，、；：, ")


def _shorten_at_clause(text, max_chars):
    """把文字截到 max_chars 字以內，盡量在分句邊界切開；切完不得只剩孤數字，
    且絕不在數字／數字＋單位中間切斷。"""
    text = str(text or "").strip()
    if len(text) <= max_chars:
        return text
    cut = _cut_at_token_boundary(text, max_chars)
    for sep in _CLAUSE_SEPARATORS:
        pos = cut.rfind(sep)
        if pos >= 4:
            # 分隔符切點也要 token 安全（例如數字與單位間的空格）。
            pos = _retreat_from_token(cut, pos)
            cut = cut[:pos]
            break
    cut = cut.strip()
    while cut and is_lone_number_text(cut):
        cut = cut[:-1].strip()
    return cut


def _shorten_to_lines(text, inner_width, max_lines, font_px=BODY_FONT_PX):
    """把文字（換行先併成空格）截到 inner_width × max_lines 行以內。"""
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if estimate_lines(text, inner_width, font_px) <= max_lines:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if estimate_lines(text[:mid], inner_width, font_px) <= max_lines:
            lo = mid
        else:
            hi = mid - 1
    # 二分切點絕不能落在數字 token 中間。
    lo = _retreat_from_token(text, lo)
    cut = text[:lo]
    for sep in _CLAUSE_SEPARATORS:
        pos = cut.rfind(sep)
        if pos >= 4:
            # 分隔符切點也要 token 安全（數字與單位間的空格）。
            pos = _retreat_from_token(text, pos)
            cut = text[:pos + 1]
            break
    cut = cut.strip()
    while cut and is_lone_number_text(cut):
        cut = cut[:-1].strip()
    return cut


def _effective_card_text(item):
    """卡片 dict 實際上屏的文字欄位（telemetry 取 detail／value／label 的順序）。"""
    if not isinstance(item, dict):
        return None, str(item or "")
    for field in ("detail", "value", "label"):
        value = str(item.get(field) or "").strip()
        if value:
            return field, value
    return None, ""


def _shorten_card_item(item, min_chars=8):
    """縮短一張卡片 dict 的實際文字：先砍半，再退到分句邊界；已最短回傳 False。"""
    field, value = _effective_card_text(item)
    if not field or len(value) <= min_chars:
        return False
    item[field] = _shorten_at_clause(value, max(min_chars, len(value) // 2))
    return item[field] != value


def _clear_first_lone_number(payload):
    """清掉 payload 裡第一個孤數字欄位（設為空字串）；無孤數字回傳 False。"""
    for field in ("quote", "body", "source"):
        if str(payload.get(field) or "").strip() and is_lone_number_text(payload.get(field)):
            payload[field] = ""
            return True
    for key in ("cards", "steps", "events"):
        for item in payload.get(key) or []:
            if not isinstance(item, dict):
                continue
            for field in ("label", "title", "detail"):
                if str(item.get(field) or "").strip() and is_lone_number_text(item.get(field)):
                    item[field] = ""
                    return True
    for key in ("left", "right"):
        items = payload.get(key) or []
        for index, item in enumerate(items):
            if str(item or "").strip() and is_lone_number_text(item):
                items[index] = ""
                return True
    for item in payload.get("supporting") or []:
        if isinstance(item, dict):
            for field in ("label", "detail", "value"):
                if str(item.get(field) or "").strip() and is_lone_number_text(item.get(field)):
                    item[field] = ""
                    return True
    return False


def _rebuild_overlay(payload):
    """疊層場景（broll／book_manual）：依縮短後的標題／內文重建 overlay 計畫，
    讓 telemetry 與 episode.tsx 用同一份計畫（舊計畫的 truncated 旗標已失效）。"""
    from media.slide_overlay_plan import build_overlay_plan

    payload["overlay"] = build_overlay_plan(
        title=str(payload.get("title") or ""),
        points=payload.get("points") or [],
        body=str(payload.get("body") or payload.get("quote") or ""),
        duration=float(payload.get("duration") or 12.0),
        media_role=str(payload.get("mediaRole") or "broll"),
        composition=str(payload.get("mediaComposition") or "full_bleed"),
        manual_position=str(payload.get("manualMediaPosition") or "right"),
        reveal_seconds=payload.get("revealTimestamps"),
        role=str(payload.get("role") or ""),
    )


def _targeted_shorten(payload, issue):
    """針對單一問題縮短對應欄位；有改動回傳 True。

    覆蓋：標題過長／行數、evidence 引文／佐證、metric KPI 說明、
    timeline 項目、bar 標籤、疊層截斷、孤數字。其餘問題（卡片行數、
    小字、缺內容、重疊、低對比）無法靠縮短單一欄位解決，回傳 False、
    交給換版型梯子。
    """
    if issue.startswith("title_over_chars") or issue.startswith("title_lines_overflow"):
        title = str(payload.get("title") or "")
        if len(title) > TITLE_MAX_CHARS:
            shortened = _shorten_at_clause(title, TITLE_MAX_CHARS)
            if shortened and shortened != title:
                payload["title"] = shortened
                return True
            return False
        shortened = title
        while len(shortened) > 8 and estimate_lines(
                shortened, TITLE_WRAP_WIDTH_PX, _title_font_size(shortened)) > 2:
            shortened = shortened[:-1]
        if shortened != title:
            payload["title"] = shortened
            return True
        return False
    if issue.startswith("evidence_text_overflow:evidence_quote"):
        quote_text = str(payload.get("quote") or payload.get("title") or "")
        shortened = _shorten_to_lines(quote_text, 788, 5)
        if shortened and shortened != quote_text:
            payload["quote"] = shortened
            return True
        return False
    if issue.startswith("evidence_text_overflow:evidence_support"):
        supporting = payload.get("supporting") or []
        if len(supporting) > 1:
            payload["supporting"] = supporting[:-1]
            return True
        if supporting:
            return _shorten_card_item(supporting[0])
        return False
    match = re.match(r"metric_sub_overflow:(\d+):", issue)
    if match:
        index = int(match.group(1)) - 1
        cards = payload.get("cards") or []
        if 0 <= index < len(cards) and isinstance(cards[index], dict):
            card = cards[index]
            detail = str(card.get("detail") or "")
            label = str(card.get("label") or card.get("title") or "")
            if detail:
                # detail 若只是 label 已有的內容（例如 _scene_payload 把 label＋
                # value 又拼回 detail），直接丟掉——label＋value 已帶足資訊。
                if detail.strip() in label or label.strip() in detail.strip():
                    card["detail"] = ""
                    return True
                shortened = _shorten_at_clause(detail, max(8, len(detail) // 2))
                if shortened != detail:
                    card["detail"] = shortened
                    if card["detail"].strip() and card["detail"].strip() in label:
                        card["detail"] = ""
                    return True
                card["detail"] = ""
                return True
            label = str(card.get("label") or card.get("title") or "")
            if len(label) > 8:
                card["label" if card.get("label") else "title"] = _shorten_at_clause(
                    label, max(8, len(label) // 2))
                return True
        return False
    match = re.match(r"timeline_item_overflow:(\d+):", issue)
    if match:
        index = int(match.group(1)) - 1
        items = payload.get("events") or payload.get("steps") or []
        key = "events" if payload.get("events") else "steps"
        if 0 <= index < len(items) and isinstance(items[index], dict):
            item = items[index]
            detail = str(item.get("detail") or item.get("value") or "")
            if detail:
                shortened = _shorten_at_clause(detail, max(8, len(detail) // 2))
                if shortened != detail:
                    item["detail" if item.get("detail") else "value"] = shortened
                    return True
                item["detail" if item.get("detail") else "value"] = ""
                return True
            label = str(item.get("label") or item.get("title") or "")
            if len(label) > 8:
                item["label" if item.get("label") else "title"] = _shorten_at_clause(
                    label, max(8, len(label) // 2))
                return True
        return False
    match = re.match(r"bar_label_overflow:(\d+):", issue)
    if match:
        index = int(match.group(1)) - 1
        points = (payload.get("chart") or {}).get("points") or []
        if 0 <= index < len(points) and isinstance(points[index], dict):
            point = points[index]
            label = str(point.get("label") or "")
            if len(label) > 4:
                point["label"] = _shorten_at_clause(label, max(4, len(label) // 2))
                return True
        return False
    if issue.startswith("overlay_text_truncated"):
        body = str(payload.get("body") or payload.get("quote") or "")
        if body:
            shortened = _shorten_at_clause(body, max(8, len(body) * 3 // 4))
            if shortened and shortened != body:
                payload["body"] = shortened
                _rebuild_overlay(payload)
                return True
        return False
    if issue.startswith("lone_number:"):
        return _clear_first_lone_number(payload)
    return False


def _to_quote_layout(payload):
    """換版型：改走 quote（標題＋引言內文），丟掉 cards／steps／events／chart。

    引言標題取內文前 ≤2 行、內文要點取後續 ≤2 點（各 ≤28 字），其餘丟棄；
    疊層場景同時依新內文重建 overlay。
    """
    body_text = re.sub(r"\s+", " ", str(
        payload.get("body") or payload.get("quote") or "")).strip()
    quote_payload = copy.deepcopy(payload)
    quote_payload["layout"] = "quote"
    for key in ("cards", "steps", "events", "chart", "left", "right"):
        quote_payload.pop(key, None)
    quote_payload["source"] = ""
    quote_payload["supporting"] = []
    heading = _shorten_to_lines(body_text, _QUOTE_INNER_WIDTH, _QUOTE_HEADING_MAX_LINES)
    quote_payload["quote"] = heading
    rest = body_text[len(heading):].strip(" ，、。；：｜")
    supporting = []
    while rest and len(supporting) < _QUOTE_SUPPORT_MAX_ITEMS:
        chunk = _shorten_at_clause(rest, _QUOTE_SUPPORT_MAX_CHARS)
        if not chunk:
            break
        supporting.append({"label": chunk})
        rest = rest[len(chunk):].strip(" ，、。；：｜")
    quote_payload["supporting"] = supporting
    quote_payload["body"] = body_text
    if str(quote_payload.get("mediaRole") or "native") != "native":
        _rebuild_overlay(quote_payload)
    return quote_payload


def _to_title_only(payload):
    """最後防線：只留 ≤48 字標題（孤數字標題改用安全預設），其餘全丟。"""
    title_only = copy.deepcopy(payload)
    title_only["layout"] = "quote"
    for key in ("cards", "steps", "events", "chart", "supporting", "left", "right",
                "body", "quote", "source", "focal", "heroMetric", "points"):
        title_only.pop(key, None)
    title = _shorten_at_clause(str(payload.get("title") or ""), TITLE_MAX_CHARS)
    if not title.strip() or is_lone_number_text(title):
        title = "本集重點回顧"
    title_only["title"] = title
    title_only["body"] = ""
    title_only["quote"] = ""
    if str(title_only.get("mediaRole") or "native") != "native":
        _rebuild_overlay(title_only)
    return title_only


def repair_scene_payload(payload, slide_index=0):
    """自動修復一張超預算的 scene payload。

    修復梯子（每步都以 _payload_issues 重驗）：
      A. 針對性縮短：標題／evidence／metric 說明／timeline／bar／疊層／孤數字，
         保留原版型；
      B. 換版型：改走 quote（標題＋引言內文）；
      C. 標題-only：只留標題，理論上一定通過。
    回傳 (repaired_payload, actions)；全數失敗回傳 (None, actions)。
    actions 是人類可讀的修復動作清單（寫進 audit 的 budget_actions）。
    原 payload 不被修改（deepcopy 後修復）。
    """
    original_issues, _ = _payload_issues(payload, slide_index)
    if not original_issues:
        return copy.deepcopy(payload), []
    working = copy.deepcopy(payload)
    actions = ["plan-time 預算問題：{}".format("; ".join(original_issues))]
    for _ in range(_REPAIR_MAX_TARGETED_STEPS):
        issues, _ = _payload_issues(working, slide_index)
        if not issues:
            actions.append("針對性縮短後通過（保留原版型）")
            return working, actions
        if not _targeted_shorten(working, issues[0]):
            break
        actions.append("縮短：{}".format(issues[0]))
    issues, _ = _payload_issues(working, slide_index)
    if not issues:
        actions.append("針對性縮短後通過（保留原版型）")
        return working, actions
    quote_payload = _to_quote_layout(working)
    issues, _ = _payload_issues(quote_payload, slide_index)
    if not issues:
        actions.append("換版型為 quote 後通過")
        return quote_payload, actions
    actions.append("換版型為 quote 仍有問題：{}".format("; ".join(issues)))
    title_only = _to_title_only(working)
    issues, _ = _payload_issues(title_only, slide_index)
    if not issues:
        actions.append("退回標題-only 後通過")
        return title_only, actions
    actions.append("標題-only 仍有問題：{}".format("; ".join(issues)))
    # 最後防線：疊層（overlay）本身造成 overlap 時，連 overlay 一起丟掉，
    # 退回原生標題卡。單張投影片不該讓整支影片失敗（EP04 重做 slide 7）。
    bare = copy.deepcopy(title_only)
    for key in ("overlay", "technique", "techniquePayload", "manualMedia"):
        bare.pop(key, None)
    bare["mediaRole"] = "native"
    issues, _ = _payload_issues(bare, slide_index)
    if not issues:
        actions.append("丟棄 overlay 退回原生標題卡後通過")
        return bare, actions
    actions.append("原生標題卡仍有問題：{}".format("; ".join(issues)))
    return None, actions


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
