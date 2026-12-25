"""圖卡類型全刪（Mo 2026-12-25 09:33）"""
from media.rationality_gate import DISABLED_CARD_TYPES, strip_disabled_cards
from media.scene_engine.verify import presentation_gate_reasons

def test_disabled_types_cover_mo_screenshots():
    for t in ("column_compare","chip","callout","price_bar","count_up","price_change","bignum"):
        assert t in DISABLED_CARD_TYPES

def test_strip_removes_overlay_and_presentation():
    scenes=[{"scene_type":"photo","overlay_techniques":["v2_editorial_callout"],
             "presentation":{"combo":"price_change/full"},"presentation_spec":{}},
            {"scene_type":"chart","overlay_techniques":["x"],"presentation":{"combo":"column_compare/full"}}]
    strip_disabled_cards(scenes)
    assert all(not s["overlay_techniques"] and s["presentation"] is None for s in scenes)
    assert scenes[1]["needs_material"] is True

def test_gate_flags_card_scene_not_technique_coverage():
    scenes=[{"scene_type":"photo","duration_sec":10,"numbers":[{"value":1}],
             "overlay_techniques":[],"presentation":None,"asset_id":"a1"}]
    reasons=presentation_gate_reasons(scenes,[])
    assert not any("visible_technique" in r or "data_scene_without" in r for r in reasons)
    scenes[0]["scene_type"]="chart"
    assert any("disabled_card_scene" in r for r in presentation_gate_reasons(scenes,[]))
