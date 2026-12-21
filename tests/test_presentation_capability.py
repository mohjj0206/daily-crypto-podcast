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
             "numbers": [], "shown_numbers": [],
             # 2026-12-22 覆蓋率閘門：素材幕也要有可見技巧（overlay）
             "overlay_techniques": ["full_frame_material"]}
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


# --- 元素分類一紅兩黃回歸（Mo 2026-12-16 18:50）---

def test_book_line_never_picks_text_cards():
    """🔴 好書走 book 28 子集，選不到文字卡（與右條列重複）。"""
    from media.presentation_capability import TEXT_CARD_TECHNIQUES
    assert not set(line_techniques("book")) & set(TEXT_CARD_TECHNIQUES)
    specs = [
        SPEC,
        {"title_zh": "佔比", "is_share": True, "series": [
            {"label": "A", "value": 70, "display": "70%"},
            {"label": "B", "value": 30, "display": "30%"}]},
        {"title_zh": "走勢", "is_trend": True, "series": [
            {"label": str(i), "value": float(i), "display": str(i)}
            for i in range(1, 8)]},
        {"title_zh": "單值", "series": [
            {"label": "指數", "value": 25, "display": "25"}]},
    ]
    for spec in specs:
        used = []
        for _ in range(12):
            pick = choose_for_line("book", spec, used_this_episode=used)
            assert pick["chart_type"] in line_techniques("book"), pick
            assert pick["chart_type"] not in TEXT_CARD_TECHNIQUES, pick
            used.append(pick["combo"])


def test_story_slides_line_parameter_wiring():
    """🔴 _slide_html 依產線傳參，不再寫死 story 全集。"""
    source = (ROOT / "media/story_slides.py").read_text(encoding="utf-8")
    assert 'choose_for_line("story"' not in source
    assert "choose_for_line(line, _spec)" in source
    capture = (ROOT / "media/story_capture.py").read_text(encoding="utf-8")
    assert "resolve_story_line" in capture
    book = (ROOT / "scripts/book_deep_dive.py").read_text(encoding="utf-8")
    assert '"PRESENTATION_LINE": "book"' in book


def test_resolve_presentation_line(monkeypatch):
    from media.presentation_capability import resolve_story_line as resolve_presentation_line
    monkeypatch.delenv("PRESENTATION_LINE", raising=False)
    monkeypatch.delenv("MINI_STORY_PREBUILT_FILE", raising=False)
    assert resolve_presentation_line() == "story"
    assert resolve_presentation_line("book") == "book"
    monkeypatch.setenv("MINI_STORY_PREBUILT_FILE", "BOOK_DEEP_DIVE.json")
    assert resolve_presentation_line() == "book"
    monkeypatch.setenv("PRESENTATION_LINE", "story")
    assert resolve_presentation_line() == "story"


def test_tutorial_chart_limited_to_data_techniques():
    """⚠️ 喵懂 chart 幕限定數據類，文字卡選不到。"""
    from media.presentation_capability import (
        TEXT_CARD_TECHNIQUES, TUTORIAL_CHART_TECHNIQUES)
    from media.tutorial_cards import tutorial_technique_markup
    assert not set(TUTORIAL_CHART_TECHNIQUES) & set(TEXT_CARD_TECHNIQUES)
    assert set(TUTORIAL_CHART_TECHNIQUES) <= set(line_techniques("tutorial"))
    markup = tutorial_technique_markup({
        "title": "供應分布",
        "chart": {"unit": "%", "points": [
            {"label": "交易所", "value": 12},
            {"label": "冷錢包", "value": 88}]}})
    assert 'data-technique="' in markup
    technique = markup.split('data-technique="')[1].split('"')[0]
    assert technique in TUTORIAL_CHART_TECHNIQUES, technique


def test_short_panel_only_when_topic_relevant():
    """⚠️ 引流 Shorts 面板與題材相關才出現，不無條件塞數據。"""
    from media.short_renderer import short_technique_series
    mdata = {"btc_pct": 2.34, "eth_pct": -1.20}
    # 題材無關（穩定幣新聞）：不收 BTC/ETH/恐懼貪婪
    assert short_technique_series(
        "穩定幣法案通過，發行商儲備新規上路", mdata, 25) == []
    # 題材提到比特幣與以太幣：兩者都收，恐懼貪婪未提不收
    series = short_technique_series(
        "比特幣與以太幣同步反彈", mdata, 25)
    assert [s["label"] for s in series] == ["BTC 24H", "ETH 24H"]
    # 提到情緒：恐懼貪婪才收
    series = short_technique_series(
        "比特幣反彈，市場情緒轉貪婪", mdata, 25)
    assert [s["label"] for s in series] == ["BTC 24H", "恐懼貪婪"]


def test_short_panel_dedupes_existing_numbers():
    """⚠️ 面板不與既有 stat/beats 重複數字。"""
    from media.short_renderer import short_technique_series
    mdata = {"btc_pct": 2.34, "eth_pct": -1.20}
    # beats 已講 BTC +2.34%、stat 已顯示恐懼貪婪 25：兩者剔除
    series = short_technique_series(
        "比特幣以太幣反彈，情緒轉貪婪", mdata, 25,
        existing_text="比特幣今天漲 +2.34% 恐懼貪婪 25")
    assert [s["label"] for s in series] == ["ETH 24H"]
