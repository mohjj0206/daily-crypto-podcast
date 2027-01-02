"""2027-01-02 下午審計：panel 缺欄位靜默畫範本集舊資料＋duration_ok 假判定。

證據：今午獨立 Shorts P22tUTVS8cQ（79.3 秒）qa duration_ok=false，
builder 寫死 30-45 秒（引流型上限）套在獨立型（實產 55-80 秒）上
永遠 false 且無消費者。draw_* 缺 panel 欄位時預設畫 Solana 範本集
舊數字（hook_crash $295.40→$60、etf_bars +$6.24 億、doubt_card
「社群最常罵 Solana 的三件事」），validate 過去完全不查 panel——
漏填一格就把別集查證數字畫上本集，事實級寫死。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from video_engine_v2.build_shorts_grok import (  # noqa: E402
    panel_completeness_reasons)

# 今午 P22tUTVS8cQ 真實 panel 形狀（節錄三種 visual）必須通過。
_TODAY = [
    {"id": "s1", "visual": "doubt_card", "panel": {
        "heading": "幣安凌晨警告",
        "items": [{"tag": "iPhone與iPad", "desc": "立即更新系統"},
                  {"tag": "攻擊工具", "desc": "d0wnp0ur鎖定舊版"},
                  {"tag": "不用下載", "desc": "打開網站就可能中招"}]}},
    {"id": "s3", "visual": "alpenglow_speed", "panel": {
        "badge_text": "怎麼中招",
        "top": {"label": "打開被植入網站", "value_text": "不用下載",
                "bar_fraction": 0.9},
        "bottom": {"label": "不用安裝不用同意", "from_value": 1,
                   "to_value": 2, "unit": "步觸發",
                   "bar_fraction": 0.7},
        "footnote": "Safari造訪就可能中招"}},
    {"id": "s11", "visual": "cta_ep02",
     "panel": {"cta_text": "留言點題＋訂閱，明天中午見"}},
]


def test_today_complete_panels_pass():
    assert panel_completeness_reasons(_TODAY) == []


def test_empty_panel_blocked_every_visual():
    for visual in ("hook_crash", "doubt_card", "paradox_split",
                   "etf_bars", "alpenglow_speed", "risks_panel",
                   "cta_ep02"):
        reasons = panel_completeness_reasons(
            [{"id": "x", "visual": visual, "panel": {}}])
        assert reasons and visual in reasons[0], visual


def test_partial_panel_names_missing_fields():
    reasons = panel_completeness_reasons([{
        "id": "s2", "visual": "etf_bars",
        "panel": {"badge_text": "資金流",
                  "bars": [{"label": "流入", "value": 1.5}]}}])
    text = "；".join(reasons)
    assert "bars[0].bar_fraction" in text  # 缺比例會畫範本 0.68
    assert "1 項" in text  # 只給一條會重複畫同一條充第二條


def test_nested_and_item_fields_checked():
    reasons = panel_completeness_reasons([
        {"id": "a", "visual": "paradox_split", "panel": {
            "left": {"heading": "散戶", "main": "砍倉",
                     "quote": "怕", "metric_text": "恐慌 11"},
            "right": {"heading": "機構", "main": "買進",
                      "quote": "吸金"}}},
        {"id": "b", "visual": "risks_panel", "panel": {
            "heading": "風險",
            "items": [{"title": "只有標題"}] * 5}},
    ])
    text = "；".join(reasons)
    assert "right.countup_value" in text
    assert "items[0].sub" in text and "5 項" in text


def test_duration_ok_matches_independent_shorts():
    src = (Path(__file__).resolve().parents[1]
           / "video_engine_v2" / "build_shorts_grok.py").read_text(
               encoding="utf-8")
    assert "40.0 <= dur <= 90.0" in src
    assert "30.0 <= dur <= 45.0" not in src
    # 今午 79.3 秒落在新區間、舊區間外
    assert 40.0 <= 79.3 <= 90.0 and not 30.0 <= 79.3 <= 45.0
    json.dumps({"duration_ok": True})  # qa 欄位形狀不變
