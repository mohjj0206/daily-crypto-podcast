"""合理性 (f) 動畫×目的 + 第一階段 facts sign 實跑修復（2026-12-25 早上審計）。"""
import inspect
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_fact_sign_string_plus_minus():
    from media.fact_consistency import facts_from_cache_script
    out = facts_from_cache_script({"facts": [
        {"value": 49975, "entity": "BTC", "sign": "+", "kind": "price"},
        {"value": 25, "entity": "gap", "sign": "-", "kind": "derived"},
        {"value": 13, "entity": "fear", "sign": "0", "kind": "index"},
    ]})
    assert out["origin"] == "explicit_facts"
    assert [f["sign"] for f in out["facts"]] == [1, -1, 0]


def test_brief_normalize_sign_string():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "brief_mod", ROOT / "scripts" / "brief.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    facts = mod._normalize_facts([
        {"value": 1, "entity": "a", "sign": "+"},
        {"value": 2, "entity": "b", "sign": "-"}])
    assert [f["sign"] for f in facts] == [1, -1]


def test_count_up_final_and_sign_prefix():
    from media.scene_engine.presentation import _count_up
    assert _count_up("+3.6%", 3.6, 1.0) == "+3.6%"
    assert _count_up("+3.6%", 3.6, 0.0).startswith("+")
    assert _count_up("-9.02億", -9.02, 0.5).startswith("-")
    assert _count_up("59.93 美元", 59.93, 1.0) == "59.93 美元"
    assert _count_up("561萬顆", 5610000, 0.0) != "0萬顆"


def test_fps_locked_30():
    from media.scene_engine import charts
    assert inspect.signature(
        charts.render_chart_frames).parameters["fps"].default == 30
    for rel in ("media/book_deep_dive_branding.py",
                "media/beginner_course_branding.py"):
        assert "FPS = 30" in (ROOT / rel).read_text(encoding="utf-8")
    for rel in ("media/branding.py", "build_special_topic.py",
                "media/ffmpeg_utils.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "fps=24" not in text and "video_fps=24" not in text, rel


def test_decorative_animation_topic_gated():
    from presentation_techniques import eligible_overlay_techniques
    plain = eligible_overlay_techniques(
        scene={"text": "比特幣價格上漲，ETF淨流入", "speaker": "female",
               "scene_type": "chart"},
        spec={"title_zh": "盤面", "series": [
            {"label": "比特幣價格", "value": 48346, "display": "48,346"}]})
    assert "v2_procedural_sfx_wave" not in plain
    assert "sound_design_hits" not in plain
    assert "camera_push_grade" not in plain  # 同心弧只准網路主題
    sound = eligible_overlay_techniques(
        scene={"text": "這集聊播客訪談的聲音設計", "speaker": "female",
               "scene_type": "chart"},
        spec={"title_zh": "訪談", "series": [
            {"label": "集數", "value": 3, "display": "3集"}]})
    assert "v2_procedural_sfx_wave" in sound
