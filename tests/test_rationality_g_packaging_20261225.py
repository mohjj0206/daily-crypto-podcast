"""合理性 (g) 縮圖標題×內容兌現（2026-12-25 下午審計）。

證據：_daily_thumb_hook 通用兜底「今天市場在怕什麼？」寫死、
build_packaging_check 不含縮圖文字，縮圖數字未對照標題/開頭/facts。
"""
from media.packaging_gate import (
    thumb_title_reasons, title_number_unit_reasons)
from media.thumbnails import _daily_thumb_hook


def _codes(reasons):
    return [r.split(":")[0] for r in reasons]


def test_thumb_number_from_title_passes():
    assert thumb_title_reasons(
        "比特幣衝49,756美元，空單爆1.98億？", "空單爆1.98億",
        "比特幣衝到49,756，空單清算約1.98億") == []


def test_generic_fallback_flagged():
    assert _codes(thumb_title_reasons(
        "比特幣衝49,756，空單爆1.98億？", "今天市場在怕什麼？")) == [
        "thumb_generic_fallback"]


def test_unverified_thumb_number_flagged():
    assert _codes(thumb_title_reasons(
        "ETF淨流出77.3億美元", "淨流出999億美元",
        "ETF累計淨流出77.3億")) == ["thumb_number_unverified"]


def test_bare_thumb_number_flagged():
    assert _codes(thumb_title_reasons(
        "轉帳成本變貴", "Gas變204600", "Gas用量204,600")) == [
        "thumb_bare_number"]


def test_thumb_title_duplicate_flagged():
    assert _codes(thumb_title_reasons(
        "121億美元選擇權聖誕到期", "121億美元選擇權聖誕到期",
        "121億選擇權到期")) == ["thumb_title_duplicate"]


def test_facts_supply_verifies_thumb_number():
    assert thumb_title_reasons(
        "標題", "衝突數字561萬顆", "", facts=[{"value": 561}]) == []


def test_title_bare_number_warning():
    assert title_number_unit_reasons("ETF一次關門只剩1290萬") == []
    assert _codes(title_number_unit_reasons("六檔ETF只剩1290")) == [
        "title_bare_number"]


def test_daily_thumb_hook_prefers_data_over_generic():
    hook = _daily_thumb_hook(
        {"fng_num": 10, "btc_pct": -3.6}, {"visual_slides": []})
    assert hook != "今天市場在怕什麼？"
    assert "10" in hook


def test_daily_thumb_hook_uses_slide_clause_before_generic():
    hook = _daily_thumb_hook({}, {"visual_slides": [
        {"title": "空單清算先爆，機構錢沒跟上"}]})
    assert hook != "今天市場在怕什麼？"
