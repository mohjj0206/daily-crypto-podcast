"""縮圖×標題×內容兌現檢查（合理性 (g)，Mo 2026-12-24 排查計劃）。

純函式、無副作用：縮圖文字必須兌現標題領題——數字要是片內查證值
（出現在標題／開頭口播／structured facts 任一處）、數字帶單位或標籤、
縮圖不得與標題同文重複、不得用通用兜底句冒充本集主題。
匹配在前、降級在後：呼叫端把理由進 growth_warnings 或換備選縮圖文字，
不因本檢查無法出片；未查證數字屬事實風險，由呼叫端決定是否硬擋。
"""
from __future__ import annotations

import re

GENERIC_THUMB_HOOKS = {
    "今天市場在怕什麼",
    "成本帶怎麼看",
    "加密市場焦點調查",
    "本集重點",
}

_UNIT_RE = r"(?:萬顆|億顆|萬美元|億美元|萬|億|%|美元|美金|顆|倍|點|人|家|檔|天|小時|分鐘|年|月|日)"
_NUMBER_RE = re.compile(
    r"(?P<label>FNG|恐慌指數|恐懼指數|BTC|ETH|比特幣|以太幣)?\s*"
    r"(?P<sign>[+-])?\s*(?P<value>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>" + _UNIT_RE + r")?"
)


def _norm_text(text) -> str:
    return re.sub(r"[\s，。！？、；：,.!?;:'\"「」『』【】()（）\-—/]", "",
                  str(text or "")).lower()


def extract_numbers(text):
    """回傳 [(正規化數值字串, 單位或標籤或 '')]；年份不算包裝數字。"""
    out = []
    for m in _NUMBER_RE.finditer(str(text or "")):
        raw = m.group("value").replace(",", "")
        try:
            value = float(raw)
        except ValueError:
            continue
        unit = m.group("unit") or ""
        label = m.group("label") or ""
        if 1900 <= value <= 2100 and unit in ("", "年") and "." not in raw:
            continue
        norm = ("%f" % value).rstrip("0").rstrip(".")
        out.append((norm, unit or label))
    return out


def _known_values(*texts, facts=None):
    known = set()
    for text in texts:
        known.update(v for v, _ in extract_numbers(text))
    for fact in facts or []:
        if isinstance(fact, dict) and fact.get("value") is not None:
            try:
                known.add(("%f" % float(fact["value"])).rstrip("0").rstrip("."))
            except (TypeError, ValueError):
                pass
    return known


def thumb_title_reasons(title, thumb_text, opening_text="", facts=None):
    """縮圖文字兌現檢查；回傳理由清單（空＝通過）。"""
    reasons = []
    thumb = str(thumb_text or "").strip()
    if not thumb:
        return ["thumb_text_missing:縮圖主標為空"]
    if _norm_text(thumb) in {_norm_text(g) for g in GENERIC_THUMB_HOOKS}:
        reasons.append(
            f"thumb_generic_fallback:縮圖主標「{thumb}」是通用兜底句，"
            "未兌現本集領題")
    known = _known_values(title, opening_text, facts=facts)
    for value, unit in extract_numbers(thumb):
        if not unit:
            reasons.append(
                f"thumb_bare_number:縮圖數字 {value} 無單位/標籤，"
                "觀眾無法判讀是誰的什麼")
        if known and value not in known:
            reasons.append(
                f"thumb_number_unverified:縮圖數字 {value} 未出現在"
                "標題/開頭口播/查證 facts，疑似未查證或與內容不對位")
    thumb_norm, title_norm = _norm_text(thumb), _norm_text(title)
    if thumb_norm and title_norm and (
            thumb_norm == title_norm
            or (len(thumb_norm) >= 8 and thumb_norm in title_norm
                and len(thumb_norm) >= 0.8 * len(title_norm))):
        reasons.append(
            "thumb_title_duplicate:縮圖主標與標題同文重複，"
            "縮圖應給衝突數字/問題而非重唸標題")
    return reasons


def title_number_unit_reasons(title):
    """標題數字帶單位/標籤檢查（裸數字警告級）。"""
    return [
        f"title_bare_number:標題數字 {value} 無單位/對象"
        for value, unit in extract_numbers(title) if not unit
    ]
