from media.grok_template import GROK_LONG, GROK_SHORTS
from media.shorts_layout import FRAME_LAYOUTS, frame_layout_geometry

def test_grok_shorts_params_match_source():
    assert GROK_SHORTS["canvas"] == (1080, 1920) and GROK_SHORTS["fps"] == 30
    assert GROK_SHORTS["panel"]["box"] == (48, 248, 1032, 825)
    assert GROK_SHORTS["stage_dual"] == (28, 846, 1024, 558)
    assert GROK_SHORTS["safe_bottom"] == 1540

def test_grok_layout_registered():
    g = frame_layout_geometry("grok_panel_stage")
    assert g["card"] == (48, 248, 984, 577) and g["host"][1] == 846
    assert len(FRAME_LAYOUTS) == 9

def test_grok_long_params():
    assert GROK_LONG["canvas"] == (1920, 1080)
    assert GROK_LONG["cover"]["right_x"] == 740
    assert "chart_anim" in GROK_LONG["shot_types"]
