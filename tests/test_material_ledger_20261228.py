"""Mo 2026-12-28 素材線可持續性：帳本/冷卻/閘門/分類/GROK。"""
import json
import os
import sys

import pytest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from media import material_ledger as ml


def _repo(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    monkeypatch.setenv("MATERIAL_LEDGER_PATH",
                       str(tmp_path / "assets" / "material_usage_ledger.json"))
    return str(tmp_path)


def test_ledger_writeback_and_gate(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    ml.record_usage(["A1", "A2"], line="daily_weekly", repo=repo,
                    today="2026-12-28")
    assert ml.assert_recorded(["A1", "A2"], repo=repo,
                              today="2026-12-28", line="daily_weekly")
    try:
        ml.assert_recorded(["A3"], repo=repo, today="2026-12-28",
                           line="daily_weekly")
        raise AssertionError("閘門應擋下未寫回素材")
    except RuntimeError as e:
        assert "擋交付" in str(e)


def test_cooldown_14d_cross_episode(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    ml.record_usage(["A1"], line="shorts", repo=repo, today="2026-12-20")
    assert "A1" in ml.recent_asset_ids(repo, today="2026-12-28")
    assert "A1" not in ml.recent_asset_ids(repo, today="2027-01-05")


def test_multi_episode_simulation_no_repeat_within_cooldown(
        tmp_path, monkeypatch):
    """連跑 10 集模擬：每集從 60 支池挑 5 支，冷卻內零重複。"""
    repo = _repo(tmp_path, monkeypatch)
    pool = [f"AST-{i:03d}" for i in range(60)]
    base = date(2026, 12, 28)
    used_window = []
    for ep in range(10):
        day = base + timedelta(days=ep)
        recent = ml.recent_asset_ids(repo, today=day)
        picks = [a for a in pool if a not in recent][:5]
        assert len(picks) == 5
        assert not (set(picks) & set(used_window[-14 * 5:]))
        ml.record_usage(picks, line="daily_weekly", repo=repo, today=day)
        assert ml.assert_recorded(picks, repo=repo, today=day,
                                  line="daily_weekly")
        used_window.extend(picks)
    stats = ml.library_stats(repo)
    assert stats["ledger_entries"] == 50
    assert stats["ledger_unique_assets"] == 50


def test_category_alignment_single_source():
    from media.material_system import GROUP_MAP
    from media.scene_engine.planner import CATEGORY_TRIGGERS
    group_cats = {c for cats, _ in GROUP_MAP.values() for c in cats}
    assert group_cats <= ml.CANONICAL_CATEGORIES, group_cats - ml.CANONICAL_CATEGORIES
    assert set(CATEGORY_TRIGGERS) <= ml.CANONICAL_CATEGORIES


def test_grok_pick_records_and_cools_down(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    catalog = {"total_files": 2, "files": [
        {"path": "assets/grok/a_squeeze.mp4"},
        {"path": "assets/grok/b_squeeze.mp4"}]}
    (tmp_path / "assets" / "ASSET_CATALOG.json").write_text(
        json.dumps(catalog), encoding="utf-8")
    monkeypatch.setenv("MATERIAL_LEDGER_TODAY", "2026-12-28")
    from media.grok_asset_catalog import pick_asset
    first = pick_asset(["squeeze"], repo=repo, seed="ep1")
    second = pick_asset(["squeeze"], repo=repo, seed="ep2")
    assert first and second and first["path"] != second["path"]
    entries = ml.load_ledger(repo)["entries"]
    assert {e["asset_id"] for e in entries} == {first["path"],
                                                second["path"]}
