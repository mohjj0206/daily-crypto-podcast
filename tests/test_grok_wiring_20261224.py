"""GROK版型生產接線（Mo 2026-12-24 14:07：下一次用在要產生的影片）。"""
from media.shorts_layout import pick_frame_layout
from media.scene_engine.presentation import LAYOUTS, choose_presentation

def test_next_shorts_uses_grok_panel_stage():
    hist = ["classic_studio"] * 6 + ["card_dominant", "host_big_top",
                                     "title_bottom"]
    assert pick_frame_layout(hist, seed="2026-12-24-evening") == \
        "grok_panel_stage"

def test_grok_shorts_rotates_not_fixed():
    hist = ["title_bottom", "grok_panel_stage"]
    assert pick_frame_layout(hist, seed="x") != "grok_panel_stage"
    picks, h = [], list(hist)
    for i in range(12):
        p = pick_frame_layout(h, seed=f"ep{i}")
        assert not picks or p != picks[-1]
        picks.append(p); h.append(p)
    assert "grok_panel_stage" in picks  # 輪替中會再出現，不是一次性

def test_grok_long_layout_registered_and_prioritized():
    assert "grok_long_panel" in LAYOUTS
    spec = {"title_zh": "選擇權到期", "series": [
        {"label": "BTC", "value": 47120, "display": "47,120"},
        {"label": "最大痛點", "value": 60000, "display": "60,000"}]}
    hist = [{"date": "2026-12-24",
             "combos": ["bar_compare/full", "news_card/full"]}]
    first = choose_presentation(spec, hist, [])
    assert first["layout"] == "grok_long_panel"
    # 同集用過後不再霸版
    second = choose_presentation(spec, hist, [first["combo"]])
    assert second["layout"] != "grok_long_panel"
