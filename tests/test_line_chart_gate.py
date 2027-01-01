import copy, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.line_chart_gate import TECHNIQUES, line_chart_reasons
from media.scene_engine.charts import render_chart, render_chart_frames

GOOD = {"chart_count": 1, "charts": [{
    "scene": "s12", "points": 12, "series_count": 2,
    "source_note": "來源：交易所公開數據 2027-01-01", "y_unit": "美元",
    "baseline_zero": False, "baseline_truncated_labelled": True,
    "draw_on_sync": [
        {"narration_line": "先看起點", "at_sec": 1.0, "reveal_fraction": 0.1},
        {"narration_line": "跌到這裡", "at_sec": 4.0, "reveal_fraction": 0.6},
        {"narration_line": "最後收在這", "at_sec": 7.0, "reveal_fraction": 1.0}],
    "events": [{"label_zh": "公告回購歸零", "point_index": 7,
                "narration_line": "公告一出", "at_sec": 4.5}],
    "delta": {"from_value": 0.1988, "to_value": 0.05, "pct_shown": -74.8},
    "focus_zoom": True, "overview_minimap": True,
    "label_count": 6, "labels_clear_subtitle_zone": True}]}

SPEC = {"chart_type": "line_trend", "title_zh": "價格走勢示意",
        "source_note": "來源：公開數據（示意小樣）", "y_unit": "美元",
        "series": [
            {"label_zh": "主線", "highlight": True, "points": [
                {"label": f"1/{i+1}", "value": v} for i, v in enumerate(
                    [100, 108, 95, 120, 88, 70, 64, 40, 45, 38, 42, 35])]},
            {"label_zh": "對照", "points": [
                {"label": f"1/{i+1}", "value": v} for i, v in enumerate(
                    [100, 102, 101, 103, 100, 98, 99, 97, 98, 96, 97, 95])]}],
        "events": [{"point_index": 7, "label_zh": "公告日"}],
        "delta": {"from_index": 3, "to_index": 11}}

def test_techniques_registered():
    assert sorted(TECHNIQUES) == list(range(75, 82))

def test_good_evidence_passes():
    assert line_chart_reasons(GOOD) == []

def test_truncated_axis_unlabelled_blocked():
    bad = copy.deepcopy(GOOD)
    bad["charts"][0]["baseline_truncated_labelled"] = False
    assert any("截斷軸" in r for r in line_chart_reasons(bad))

def test_delta_arithmetic_blocked():
    bad = copy.deepcopy(GOOD)
    bad["charts"][0]["delta"]["pct_shown"] = -50.0
    assert any("驗算" in r for r in line_chart_reasons(bad))

def test_sync_nonmonotonic_blocked():
    bad = copy.deepcopy(GOOD)
    bad["charts"][0]["draw_on_sync"][1]["at_sec"] = 0.5
    assert any("單調" in r for r in line_chart_reasons(bad))

def test_focus_without_minimap_blocked():
    bad = copy.deepcopy(GOOD)
    bad["charts"][0]["overview_minimap"] = False
    assert any("小窗" in r for r in line_chart_reasons(bad))

def test_render_line_and_frames(tmp_path):
    out = render_chart(SPEC, tmp_path / "line.png")
    assert Path(out).stat().st_size > 10000
    zoom = dict(SPEC, focus={"start_index": 3, "end_index": 9})
    assert Path(render_chart(zoom, tmp_path / "zoom.png")).exists()
    m = render_chart_frames(SPEC, tmp_path / "frames", fps=10, ramp_sec=1.0)
    assert len(m["frames"]) >= 10
