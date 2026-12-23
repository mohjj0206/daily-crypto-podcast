"""2026-12-23 技巧/版型盤點修復回歸測試。"""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_shorts_layout_import_not_swallowed():
    src = (ROOT / "media/short_renderer.py").read_text(encoding="utf-8")
    assert "from media.material_system import load_line_history" in src
    assert "from media.presentation_capability import load_line_history" not in src


def test_group_map_covers_planner_categories():
    from media.material_system import GROUP_MAP
    from media.scene_engine.planner import CATEGORY_TRIGGERS
    covered = set()
    for cats, _zh in GROUP_MAP.values():
        covered.update(cats)
    missing = set(CATEGORY_TRIGGERS) - covered - {"closing"}
    assert not missing, missing


def test_planner_ranking_and_trend_reachable():
    src = (ROOT / "media/scene_engine/planner.py").read_text(encoding="utf-8")
    assert 'groups["percent"][:5]' in src  # ranking needs >=4
    assert 'spec["is_trend"] = True' in src
    assert '"time_label"' in src


def test_revideo_payload_carries_technique():
    from media.revideo_renderer import _technique_payload
    out = _technique_payload(
        {"title": "測試", "events": []},
        [{"label": "甲", "value": 3}, {"label": "乙", "value": 5}])
    assert out.get("combo")
    assert "overlayTechniques" in out


def test_tutorial_cards_preserve_chart():
    src = (ROOT / "scripts/tutorial.py").read_text(encoding="utf-8")
    assert '"chart": item.get("chart")' in src
    assert '"metrics": item.get("metrics")' in src
