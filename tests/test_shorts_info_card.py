"""獨立 Shorts 資訊卡接通技巧庫回歸測試（Mo 2026-12-16）。"""
from media.presentation_capability import line_techniques
from media.shorts_info_card import (
    CARD_SIZE, info_card_frame, info_card_frames, pick_technique)

SPEC = {
    "title_zh": "退出 vs 進場",
    "series": [
        {"label": "退出隊列", "value": 1446795, "display": "144.7 萬顆"},
        {"label": "進場隊列", "value": 336825, "display": "33.7 萬顆"},
    ],
    "source_note": "幣圈報報整理",
}


def test_pick_stays_in_shorts_subset():
    pick = pick_technique(SPEC)
    assert pick["chart_type"] in line_techniques("shorts")


def test_info_card_frames_reveal():
    frames = info_card_frames(SPEC, steps=4)
    assert len(frames) == 4
    for f in frames:
        assert f.size == CARD_SIZE and f.mode == "RGBA"
        assert len(set(f.convert("L").getdata())) > 8
    # 揭示中幀與完成幀不同（逐項 reveal/count-up 真的有動）
    assert frames[0].tobytes() != frames[-1].tobytes()


def test_info_card_requires_verified_series():
    try:
        info_card_frame({"title_zh": "無數據"}, 0.5)
    except ValueError:
        return
    raise AssertionError("無 series 應拒絕繪製")
