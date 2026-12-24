"""技巧合理性匹配回歸測試（Mo 2026-12-24 五幕截圖形狀）。

單柱圖一個數字、ETF幕音波條、空主持名牌、WiFi弧、三框碎片
不得再被選中；無適配自動降級安全預設不卡出片。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from presentation_techniques import (  # noqa: E402
    SAFE_DEFAULT_OVERLAY, TECHNIQUE_SHAPES, choose_overlay_techniques,
    data_shape, drawable_overlay_techniques, eligible_overlay_techniques,
    rationality_check)
from media.scene_engine.presentation import (  # noqa: E402
    KIND_PRESENTATIONS, choose_presentation)


def test_registry_covers_all_drawable_fail_closed():
    # 每項可繪技巧都宣告適用形狀，未宣告預設不合格
    assert set(drawable_overlay_techniques()) <= set(TECHNIQUE_SHAPES)
    ok, _ = rationality_check("no_such_technique",
                              scene={"text": "測試", "slide_title": "題"})
    assert not ok


def test_single_number_no_bar_chart():
    assert "bar_compare" not in KIND_PRESENTATIONS["single"]
    spec = {"chart_type": "bar_compare", "title_zh": "到期合約有多大",
            "series": [{"label": "選擇權到期名目價值", "value": 121,
                        "display": "約121億美元"}]}
    pres = choose_presentation(spec, [])
    assert pres["chart_type"] != "bar_compare"


def test_etf_scene_no_sound_wave():
    etf = {"text": "現貨比特幣ETF淨流出7,730萬美元，連續第2個交易日流出",
           "slide_title": "ETF連二日流出", "speaker": "female",
           "scene_type": "photo",
           "numbers": [{"label": "ETF淨流出", "value": -7730,
                        "display": "7,730萬"}]}
    elig = eligible_overlay_techniques(scene=etf)
    assert "sound_design_hits" not in elig
    assert "v2_procedural_sfx_wave" not in elig
    assert "camera_push_grade" not in elig  # WiFi弧非網路主題
    picks = choose_overlay_techniques([], count=3, scene=etf)
    assert not ({"sound_design_hits", "v2_procedural_sfx_wave",
                 "camera_push_grade"} & set(picks))


def test_no_empty_host_nameplate():
    # 無台詞只有標題：空名牌技巧不合格
    scene = {"text": "", "slide_title": "ETF流出",
             "speaker": "female", "scene_type": "photo",
             "numbers": [{"label": "今年淨流出", "value": 76,
                          "display": "約76億"}]}
    elig = eligible_overlay_techniques(scene=scene)
    for t in ("v2_crosstalk_rhythm", "v2_banter_listener_badge",
              "speaking_ring_anchor", "host_window_punchin"):
        assert t not in elig
    # 有實際台詞才合格（氣泡帶說話者+台詞繪製，非空名牌）
    scene2 = dict(scene, text="今年ETF可能首度淨流出")
    elig2 = eligible_overlay_techniques(scene=scene2)
    assert "v2_crosstalk_rhythm" in elig2


def test_multi_box_needs_labelled_rows():
    frag = {"text": "Strategy公司12月21日向市場買入比特幣，價格量級有限",
            "slide_title": "一家買，量級有限", "speaker": "male",
            "scene_type": "photo",
            "numbers": [{"label": "買入數量", "value": 1500,
                         "display": "1,500"}]}
    elig = eligible_overlay_techniques(scene=frag)
    assert "new_element_per_line" not in elig
    assert "storyboard_alignment" not in elig
    rich = dict(frag, numbers=[
        {"label": "Strategy買入數量", "value": 1500, "display": "1,500顆"},
        {"label": "比特幣價格", "value": 47120, "display": "47,120"}])
    elig2 = eligible_overlay_techniques(scene=rich)
    assert "new_element_per_line" in elig2


def test_sound_topic_allows_wave():
    scene = {"text": "這集訪談談到聲音與廣播的影響",
             "slide_title": "訪談重點", "speaker": "female",
             "scene_type": "chart", "numbers": []}
    assert data_shape(scene=scene) == "sound"
    assert "sound_design_hits" in eligible_overlay_techniques(scene=scene)


def test_no_fit_degrades_safe_default_not_block():
    # 無文字無數字無標題的未知幕：降級安全預設，流程不中斷
    picks = choose_overlay_techniques(
        [], count=1, scene={"text": "", "slide_title": "",
                            "scene_type": "chart", "numbers": []},
        context={"force_unknown": True})
    assert picks  # 永遠有呈現，不卡出片
    assert picks[0] == SAFE_DEFAULT_OVERLAY or picks[0] in \
        drawable_overlay_techniques()
