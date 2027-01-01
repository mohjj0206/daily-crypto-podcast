"""2027-01-01 早上審計：獨立 Shorts 首幀數字跨層重複無程式閘門。

2026-12-30 晚 f9_cgdwNomY 首幀 660x3、六成x3（標題行/面板/字幕），
12-31 午 Qq72CP4a5Bo 同病，規則只寫在紀錄、自評照樣通過。
修：first_frame_number_reasons 跨層計數（阿拉伯/中文/萬億縮放/
百分比與幾成正規化，日期與小整數不計）+ 部分/整體誤用 VS 檢查，
接進 validate_episode production，擋在燒 TTS/渲染之前。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from video_engine_v2.build_shorts_grok import (  # noqa: E402
    first_frame_number_reasons)


def _ep(title, visual, display, panel):
    return {"title": title, "beats": [
        {"id": "s1", "visual": visual, "display": display, "panel": panel}]}


def test_f9_shape_blocked():
    reasons = first_frame_number_reasons(_ep(
        "交易所被駭後你還入金？660萬美元六成是後來被偷", "paradox_split",
        "六百六十萬美元，六成是後來才進來被偷的。",
        {"left": "660萬美元", "right": "390萬美元佔六成"}))
    assert len(reasons) == 3  # 660 三層 + 60% 三層 + 部分/整體誤用 VS
    assert any("6,600,000" in r and "3 次" in r for r in reasons)
    assert any("60%" in r for r in reasons)


def test_noon_shape_blocked():
    reasons = first_frame_number_reasons(_ep(
        "開空單被抬走？BTC衝51,629，空單爆3.5億", "paradox_split",
        "比特幣衝到五萬一千六百二十九，空單爆了三點五億。",
        {"left": "51,629美元", "right": "空單3.5億美元"}))
    assert len(reasons) == 2
    assert any("51,629" in r and "3 次" in r for r in reasons)


def test_clean_first_frame_passes():
    # 2026-12-31 晚 AETS9Maj0tg 首幀：標題行無數字、面板無查證數字。
    assert first_frame_number_reasons(_ep(
        "你的交易紀錄被看光？資金沒事，釣魚才要命", "doubt_card",
        "你的交易紀錄，可能被陌生人看光了？資金沒事，真正的麻煩在後面。",
        {"heading": "先講結論",
         "items": [{"num": "01", "title": "可能外洩",
                    "sub": "交易所交易紀錄"}]})) == []


def test_single_number_and_dates_pass():
    assert first_frame_number_reasons(_ep(
        "你的錢包還安全嗎？", "doubt_card", "先別急著入金，聽完這一則。",
        {"heading": "660萬美元", "sub": "12月31日公開，每天兩則"})) == []
    assert first_frame_number_reasons(_ep(
        "1月7日先停自動罰沒，你的ETH會被誤罰嗎？", "doubt_card",
        "一月七日先停自動罰沒。",
        {"heading": "2027年1月7日生效"})) == []


def test_validate_wiring_present():
    src = (Path(__file__).resolve().parents[1] / "video_engine_v2"
           / "build_shorts_grok.py").read_text(encoding="utf-8")
    assert "first_frame_number_reasons(ep)" in src
    assert src.index("first_frame_number_reasons(ep)") < src.index(
        "load_shorts_history()")
