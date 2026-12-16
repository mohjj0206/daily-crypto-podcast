"""能力接通＋三斷言回歸測試（Mo 2026-12-16 18:39/18:40）。

重點不是排除縮放，而是每個能生成影片的程式都有能力使用
34 種簡報技巧（依型態子集），且正式產出斷言擋得住退化。
"""
from pathlib import Path

from media.presentation_capability import (
    LINE_TECHNIQUES, capability_report, choose_for_line, count_up_text,
    line_techniques, render_technique, technique_frames_html)
from media.scene_engine.presentation import ALL_TECHNIQUES
from media.scene_engine.verify import (
    PHOTO_MAX_RATIO, check_scene_plan, presentation_gate_reasons)

ROOT = Path(__file__).resolve().parent.parent

SPEC = {
    "title_zh": "測試數據",
    "series": [
        {"label": "BTC", "value": 60.0, "display": "60%"},
        {"label": "ETH", "value": 40.0, "display": "40%"},
    ],
    "source_note": "幣圈報報整理",
}


def test_all_lines_have_technique_capability():
    report = capability_report()
    assert set(report) == {"daily", "book", "shorts", "tutorial",
                           "laomo", "story"}
    assert report["daily"]["count"] == 34 == len(ALL_TECHNIQUES)
    for line, info in report.items():
        assert info["count"] >= 20, line
        assert set(info["techniques"]) <= set(ALL_TECHNIQUES), line


def test_each_line_renders_several_techniques():
    for line in LINE_TECHNIQUES:
        rendered = 0
        for technique in line_techniques(line)[:6]:
            img = render_technique(SPEC, technique, (640, 360), 0.8)
            assert img.size == (640, 360)
            assert len(set(img.convert("L").getdata())) > 4
            rendered += 1
        assert rendered >= 5, line


def test_choose_for_line_stays_in_subset():
    for line in LINE_TECHNIQUES:
        pick = choose_for_line(line, SPEC)
        assert pick["chart_type"] in line_techniques(line), (line, pick)


def test_technique_frames_html_marks_technique():
    markup = technique_frames_html(SPEC, "bar_compare", (640, 360))
    assert 'data-technique="bar_compare"' in markup
    assert markup.count("<img") == 4


def _scene(scene_type, duration, combo=None):
    scene = {"scene_type": scene_type, "duration_sec": duration,
             "asset_id": "a" if scene_type in ("video", "photo") else None,
             "numbers": [], "shown_numbers": []}
    if combo:
        scene["presentation"] = {"combo": combo}
    return scene


def test_gate_blocks_missing_presentation():
    scenes = [_scene("video", 10), _scene("chart", 10)]
    reasons = presentation_gate_reasons(scenes, [])
    assert any("presentation_coverage_below_100pct" in r for r in reasons)


def test_gate_blocks_photo_ratio_above_max():
    scenes = [_scene("photo", 60), _scene("video", 20),
              _scene("chart", 20, "bar_compare/full")]
    reasons = presentation_gate_reasons(scenes, [])
    assert any("photo_ratio_above_max" in r for r in reasons)
    check = check_scene_plan(scenes)
    assert check["photo_ratio"] == 0.6
    assert check["checks"]["photo_ratio_le_max"] is False
    assert PHOTO_MAX_RATIO == 0.45


def test_gate_blocks_planner_violations():
    scenes = [_scene("video", 10), _scene("chart", 10, "bar_compare/full")]
    reasons = presentation_gate_reasons(
        scenes, ["consecutive_chart_scenes:1,2"])
    assert reasons == [
        "planner_violation:consecutive_chart_scenes:1,2"]


def test_gate_passes_clean_plan():
    scenes = [_scene("video", 30), _scene("photo", 20),
              _scene("chart", 20, "bar_compare/full"),
              _scene("bignum", 10, "number_impact/full")]
    assert presentation_gate_reasons(scenes, []) == []


def test_count_up_text_formats_and_final_exact():
    assert count_up_text("BTC 87,432 美元", 1.0) == "BTC 87,432 美元"
    mid = count_up_text("BTC 87,432 美元 跌 5.2%", 0.5)
    assert "43,716" in mid and "2.6%" in mid


def test_laomo_card_count_up_and_technique():
    from scripts.build_laomo_segment import normalize_spec, screen_card_image
    plan = normalize_spec({
        "lines": [{"text": "看數據。下次見", "card": 0}],
        "screen_cards": [{
            "title": "資金流向", "technique": "bar_compare",
            "spec": SPEC,
            "lines": [{"text": "交易所流出 12,345 顆", "color": "green"}],
            "highlight": 0}]})
    card = plan["screen_cards"][0]
    early = screen_card_image(card, reveal=0.25)
    late = screen_card_image(card, reveal=1.0)
    assert early.size == late.size == (1200, 700)
    assert list(early.getdata()) != list(late.getdata())
    try:
        normalize_spec({
            "lines": [{"text": "x。下次見", "card": 0}],
            "screen_cards": [{"title": "t", "technique": "scatter",
                              "lines": []}]})
        raise AssertionError("子集外技巧應被擋")
    except ValueError:
        pass


def test_sample_scripts_marked_sample_only():
    for rel in ("assets/laomo/build_sample_v6.py",
                "assets/laomo/build_sample_v7.py",
                "scripts/tts_voice_audition.py",
                "scripts/revideo_smoke_test.py"):
        assert "SAMPLE_ONLY = True" in (ROOT / rel).read_text(
            encoding="utf-8"), rel
    assert "SAMPLE-ONLY" in (
        ROOT / ".github/workflows/laomo_sample.yml").read_text(
            encoding="utf-8")
