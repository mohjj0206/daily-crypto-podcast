"""優化第一階段第3步：靜幀預檢接組裝前（report 模式）。

事故形狀取 2026-12-23 日報逐幕證據：scene11/32 chart_emphasis_trio
單值藍色空框、scene8/13/29/34 storyboard 三框同題、scene17
checklist 大半空白；2026-12-24 scene13/27 素材近全白/全灰。
正常形狀：多值數據幕、溫度計 index_gauge 單值、price_change 單值、
storyboard rows 相異、checklist 多條目、正常照片亮度——不得誤擋
（report 本來就不擋，這裡驗的是不誤報）。
"""
from pathlib import Path

from media.fact_consistency import (
    scene_still_report_for_scenes, still_check_input_from_scene)


def _reasons(scene, luminance=None):
    report = scene_still_report_for_scenes(
        [scene], luminance_by_index={0: luminance} if luminance else None)
    return report


def test_blue_empty_box_single_value_bars_overlay_flagged():
    # 12/23 scene11/32：單值 series + chart_emphasis_trio bars
    scene = {"scene_type": "chart",
             "chart_spec": {"chart_type": "bignum", "title_zh": "量子",
                            "series": [{"label": "機構聯盟",
                                        "value": 9, "display": "9家"}]},
             "overlay_techniques": ["chart_emphasis_trio"]}
    report = _reasons(scene)
    assert report["blocking"] is False
    assert report["flagged_scenes"] == [0]
    assert any(r.startswith("single_value_bars_overlay")
               for r in report["reasons"])


def test_single_value_bar_compare_flagged():
    scene = {"scene_type": "chart",
             "chart_spec": {"chart_type": "bar_compare",
                            "series": [{"label": "流入", "value": 1}]}}
    assert any(r.startswith("single_value_chart")
               for r in _reasons(scene)["reasons"])


def test_storyboard_same_title_rows_flagged():
    # 12/23 scene8/13/29/34：rows 空/全同標題、旁白分句不足
    scene = {"scene_type": "bignum", "slide_title": "量子防護",
             "presentation_spec": {"chart_type": "bignum",
                                   "title_zh": "量子防護",
                                   "series": []},
             "overlay_techniques": ["storyboard_alignment"],
             "text": "量子防護。"}
    report = _reasons(scene)
    assert any(r.startswith("storyboard_duplicate_frames")
               for r in report["reasons"])


def test_checklist_sparse_flagged_via_presentation_chart_type():
    # 12/23 scene17：呈現層選 checklist_card、series 只有 1 條
    scene = {"scene_type": "bignum",
             "presentation_spec": {"chart_type": "bignum",
                                   "title_zh": "結尾清單",
                                   "series": [{"label": "重點",
                                               "display": "先查證"}]},
             "presentation": {"chart_type": "checklist_card",
                              "layout": "full",
                              "combo": "checklist_card/full"}}
    report = _reasons(scene)
    assert any(r.startswith("checklist_sparse")
               for r in report["reasons"])
    # adapter 不得改原 spec 的 chart_type
    assert scene["presentation_spec"]["chart_type"] == "bignum"


def test_near_white_and_flat_grey_photo_flagged():
    scene = {"scene_type": "photo", "asset": {"id": "lib_x"}}
    white = _reasons(scene, {"mean": 250.0, "std": 6.0, "count": 2304})
    assert any(r.startswith("near_white_scene")
               for r in white["reasons"])
    grey = _reasons(scene, {"mean": 128.0, "std": 2.0, "count": 2304})
    assert any(r.startswith("flat_blank_scene")
               for r in grey["reasons"])


def test_normal_data_scene_not_flagged():
    scene = {"scene_type": "chart",
             "chart_spec": {"chart_type": "bar_compare",
                            "series": [
                                {"label": "貝萊德流出", "value": -830},
                                {"label": "Bitwise流出", "value": -4500},
                                {"label": "富達流出", "value": -3050}]},
             "overlay_techniques": ["chart_emphasis_trio"]}
    assert _reasons(scene)["reasons"] == []


def test_thermometer_and_price_change_single_value_not_flagged():
    gauge = {"scene_type": "chart",
             "chart_spec": {"chart_type": "index_gauge",
                            "series": [{"label": "恐懼貪婪指數",
                                        "value": 10}]}}
    assert _reasons(gauge)["reasons"] == []
    price = {"scene_type": "chart",
             "chart_spec": {"chart_type": "price_change",
                            "series": [{"label": "比特幣24小時漲幅",
                                        "value": 3.6}]}}
    assert _reasons(price)["reasons"] == []


def test_normal_storyboard_and_checklist_not_flagged():
    storyboard = {
        "scene_type": "bignum", "slide_title": "量子防護",
        "presentation_spec": {"chart_type": "bignum",
                              "title_zh": "量子防護",
                              "series": [
                                  {"label": "九家機構聯手"},
                                  {"label": "以太幣先換鎖"},
                                  {"label": "比特幣還沒動"}]},
        "overlay_techniques": ["storyboard_alignment"],
        "text": "九家機構聯手防量子，以太幣先換鎖，比特幣還沒動。"}
    assert _reasons(storyboard)["reasons"] == []
    checklist = {"scene_type": "bignum",
                 "presentation_spec": {"chart_type": "bignum",
                                       "series": [{"label": "查來源"},
                                                  {"label": "看期間"},
                                                  {"label": "分官方"}]},
                 "presentation": {"chart_type": "checklist_card",
                                  "layout": "full",
                                  "combo": "checklist_card/full"}}
    assert _reasons(checklist)["reasons"] == []


def test_normal_photo_luminance_not_flagged():
    scene = {"scene_type": "photo", "asset": {"id": "lib_y"}}
    report = _reasons(scene, {"mean": 118.0, "std": 52.0, "count": 2304})
    assert report["reasons"] == []
    assert report["checked"] == 1 and report["blocking"] is False


def test_report_aggregates_flagged_indices():
    scenes = [
        {"scene_type": "chart",
         "chart_spec": {"chart_type": "index_gauge",
                        "series": [{"label": "恐懼貪婪指數", "value": 10}]}},
        {"scene_type": "chart",
         "chart_spec": {"chart_type": "amount_compare",
                        "series": [{"label": "選擇權到期", "value": 121}]}},
    ]
    report = scene_still_report_for_scenes(scenes)
    assert report["checked"] == 2
    assert report["flagged_scenes"] == [1]
    assert report["per_scene_reasons"]["1"]


def test_adapter_shape_and_no_mutation():
    scene = {"scene_type": "chart", "slide_title": "標題",
             "chart_spec": {"chart_type": "bignum", "series": []},
             "overlay_techniques": ["fund_flow_particles"],
             "text": "旁白。"}
    out = still_check_input_from_scene(
        scene, luminance={"mean": 100.0, "std": 40.0})
    assert out["chart_spec"]["chart_type"] == "bignum"
    assert out["overlay_techniques"] == ["fund_flow_particles"]
    assert out["luminance"]["mean"] == 100.0
    assert "storyboard_frames" not in out


def test_renderer_wiring_report_mode_before_assembly():
    src = Path("media/scene_engine/renderer.py").read_text(
        encoding="utf-8")
    assert "[StillReport]" in src
    assert "scene_still_report_for_scenes" in src
    assert '"still_report": still_report' in src
    # 接線點在逐幕組裝（_prepare_clip 定義）之前
    assert src.index("[StillReport]") < src.index("def _prepare_clip")
