"""圖卡意義閘門（Mo 2026-12-18）：所有 GitHub 產線共用。

規則：圖卡上的數字必須帶意義標籤（誰的、什麼期間、流入或流出、
總量或部分），觀眾只看圖卡就能解讀。裸數字（「1.379億」）、
泛用標籤加數字（「BTC 2.816億」「數量 45,931顆」「市值 1,827億」）
不得上卡；已上卡者擋公開（public），不公開驗收版放行並警告，
與日報 presentation gate 同一裁決方式。老莫電視卡依 Mo 指示排除，
不走本閘門。

各線接法：把該線圖卡正規化成 cards（dict，含 lines/series/
text_spec/presentation_spec/steps/bullets/body 等欄位）後呼叫
enforce_meaning_gate()，並把回傳 reasons 寫入 publish bundle／QA
報告；publish_preview_to_youtube 公開前再以 bundle_block_reasons()
複核，缺紀錄的舊 bundle 公開時 fail-closed。
"""
from __future__ import annotations

import os
import re

# 泛用詞：單獨當標籤無法解讀數字意義（日報 2026-12-18 截圖教訓）。
GENERIC_LABELS = frozenset({
    "金額", "數量", "市值", "流出", "流入", "淨流出", "淨流入",
    "關鍵數字", "價格", "漲跌", "總額", "合計", "數據", "數字",
    "BTC", "ETH", "USDT", "SOL", "比特幣", "以太幣", "泰達幣",
})

_UNIT_RE = re.compile(
    r"(億美元|萬美元|億|萬|美元|顆|枚|元|個|倍|天|年|%|％|USD|USDT|BTC|ETH)")
_NUMBER_RE = re.compile(r"[+\-]?\d[\d,]*(?:\.\d+)?")
_MEANING_CHAR_RE = re.compile(r"[一-鿿A-Za-z]")


def is_meaningless_line(line) -> bool:
    """一行圖卡文字是否為無法解讀的裸數字／泛用標籤加數字。"""
    text = str(line or "").strip()
    if not text or not re.search(r"\d", text):
        return False
    head = re.split(r"[\s：:]", text, maxsplit=1)[0].strip()
    # 泛用標籤開頭＋數字：「BTC 2.816億」「數量 45,931顆」
    if head in GENERIC_LABELS:
        return True
    # 拿掉數字與單位後剩不到 2 個意義字：「1.379億」「45,931 顆」
    residue = _UNIT_RE.sub("", _NUMBER_RE.sub("", text))
    residue = re.sub(r"[\s：:，,。約＋+\-~～/／()（）]", "", residue)
    return len(_MEANING_CHAR_RE.findall(residue)) < 2


def is_meaningless_label(label) -> bool:
    """series 標籤是否泛用／空白／純數字（有值卻講不出是什麼）。"""
    text = str(label or "").strip()
    if not text or text in GENERIC_LABELS:
        return True
    return bool(re.fullmatch(r"[+\-]?\d[\d,]*(?:\.\d+)?\s*%?", text))


def _line_reasons(lines, where: str) -> list[str]:
    return [f"meaningless_number_line:{where}:{str(line).strip()}"
            for line in lines or []
            if isinstance(line, str) and is_meaningless_line(line)]


def _series_reasons(rows, where: str) -> list[str]:
    reasons = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get("value") is None:
            continue
        if is_meaningless_label(row.get("label")):
            reasons.append(
                f"meaningless_series_label:{where}:"
                f"{str(row.get('label') or '').strip() or '(空白)'}")
    return reasons


def _repeated_phrase(text: str) -> bool:
    text = str(text or "")
    return any(text[i:i + size] == text[i + size:i + 2 * size]
               for size in range(2, 7)
               for i in range(max(0, len(text) - 2 * size + 1)))


def semantic_fact_reasons(card, where: str = "card") -> list[str]:
    """事實符號/語意標籤檢查（2026-12-22 整片審計）。

    - 雙重否定/方向矛盾：「跌幅 -4.39%」「漲幅 -4.39%」
    - 搬移誤標：旁白是錢包搬移/分到新地址，標籤寫淨流出/持有
    - 標題相鄰重複詞：「選擇權選擇權到期」
    card 帶 text（旁白）時才做搬移誤標判定，無旁白不臆測。
    """
    reasons = []
    if not isinstance(card, dict):
        return reasons
    narration = str(card.get("text") or "")
    move_context = any(w in narration for w in (
        "搬移", "搬了", "搬到", "分到", "新地址", "轉移", "移動"))
    flow_evidence = any(w in narration for w in (
        "ETF", "交易所淨", "淨流出", "淨流入"))
    texts = []
    spec = card.get("text_spec") or {}
    if isinstance(spec, dict):
        texts += list(spec.get("lines") or [])
        texts += [spec.get("title"), spec.get("kicker")]
    for key in ("presentation_spec", "chart_spec"):
        sp = card.get(key) or {}
        if isinstance(sp, dict):
            texts.append(sp.get("title_zh"))
            for row in sp.get("series") or []:
                if isinstance(row, dict):
                    texts.append(
                        f"{row.get('label') or ''} "
                        f"{row.get('display') or ''}")
    texts += [card.get("slide_title"),
              (card.get("bignum_spec") or {}).get("title_zh")
              if isinstance(card.get("bignum_spec"), dict) else None]
    for text in texts:
        t = str(text or "").strip()
        if not t:
            continue
        if re.search(r"跌幅\s*-\d|跌幅\s*\+\d|漲幅\s*-\d", t):
            reasons.append(f"sign_semantic_mismatch:{where}:{t}")
        if move_context and not flow_evidence and (
                "淨流出" in t or "淨流入" in t):
            reasons.append(f"move_mislabeled_as_flow:{where}:{t}")
        if move_context and re.search(r"持有\s*[約]?\s*[\d,]", t):
            reasons.append(f"move_mislabeled_as_holding:{where}:{t}")
        if _repeated_phrase(t):
            reasons.append(f"repeated_phrase_title:{where}:{t}")
    return reasons


def card_reasons(card, where: str = "card") -> list[str]:
    """單張圖卡（正規化 dict）的意義閘門理由，空 list＝通過。"""
    if not isinstance(card, dict):
        return []
    reasons = []
    reasons += semantic_fact_reasons(card, where)
    reasons += _line_reasons(card.get("lines"), where)
    reasons += _line_reasons(card.get("steps"), where)
    reasons += _line_reasons(card.get("bullets"), where)
    reasons += _line_reasons(card.get("flow_steps"), where)
    for key in ("big", "title", "headline", "myth", "truth"):
        reasons += _line_reasons([card.get(key)], where)
    body = card.get("body")
    if isinstance(body, str):
        reasons += _line_reasons(body.splitlines(), where)
    reasons += _series_reasons(card.get("series"), where)
    text_spec = card.get("text_spec") or {}
    if isinstance(text_spec, dict):
        reasons += _line_reasons(text_spec.get("lines"), where)
    for key in ("presentation_spec", "chart_spec"):
        spec = card.get(key) or {}
        if isinstance(spec, dict):
            reasons += _series_reasons(spec.get("series"), where)
    return reasons


def cards_reasons(cards, pipeline: str = "") -> list[str]:
    reasons = []
    for index, card in enumerate(cards or []):
        where = f"{pipeline}[{index}]" if pipeline else f"card[{index}]"
        reasons += card_reasons(card, where)
    return reasons


def slides_to_cards(slides) -> list[dict]:
    """story／好書 slides（dict）與專題 slides（title, body, chart）正規化。"""
    cards = []
    for slide in slides or []:
        if isinstance(slide, dict):
            cards.append(slide)
        elif isinstance(slide, (tuple, list)) and slide:
            cards.append({
                "title": slide[0],
                "body": slide[1] if len(slide) > 1 else "",
            })
    return cards


def tutorial_cards_to_cards(cards) -> list[dict]:
    """教學卡：只看上卡文字（title/headline/myth/truth/steps），
    lines 是口播 dialogue 不是圖卡文字，不納入。"""
    return [{
        "title": card.get("title"),
        "headline": card.get("headline"),
        "myth": card.get("myth"),
        "truth": card.get("truth"),
        "steps": card.get("steps"),
        "bullets": card.get("bullets"),
    } for card in cards or [] if isinstance(card, dict)]


def env_privacy(*names: str) -> str:
    for name in names or ("YT_PRIVACY_STATUS",):
        value = str(os.environ.get(name) or "").strip().lower()
        if value in ("public", "unlisted", "private"):
            return value
    return "unlisted"


def enforce_meaning_gate(cards, *, pipeline: str, privacy: str) -> list[str]:
    """回傳 reasons；privacy=public 且有 reasons 時擋下（raise），
    其餘情況警告放行（不公開驗收版要讓 Mo 看得到問題）。"""
    reasons = cards_reasons(cards, pipeline)
    if reasons:
        message = (f"[Meaning Gate] {pipeline} 圖卡意義閘門未過："
                   + "；".join(reasons))
        if str(privacy or "").strip().lower() == "public":
            raise RuntimeError(message + "（擋公開）")
        print(message + "（不公開驗收放行，公開前必須修正）")
    return reasons


def bundle_block_reasons(bundle, privacy: str) -> list[str]:
    """publish bundle 公開複核：缺閘門紀錄或紀錄有 reasons 都擋公開。"""
    if str(privacy or "").strip().lower() != "public":
        return []
    if not isinstance(bundle, dict) or "meaning_gate_reasons" not in bundle:
        return ["meaning_gate_missing:bundle 無圖卡意義閘門紀錄，"
                "公開前必須以新管線重做重檢"]
    return [str(r) for r in bundle.get("meaning_gate_reasons") or []]


def series_reasons_for_spec(spec) -> list[str]:
    """資訊卡 spec（title_zh＋series）的意義閘門理由。"""
    if not isinstance(spec, dict):
        return ["meaningless_spec:spec 不是 dict"]
    return _series_reasons(spec.get("series"), "info_card")
