"""F1-F6 one-time fix round (2026-12-12, after run 48910323641 11/13).

Covers the shared-module fixes, not the full render:
- F1 per-voice prosody calibration + consecutive-emotion contrast rotation
- F2 program-drawn native charts (chart_spec) + relevance-rejection remake rule
- F3 Shorts horizontal fallback orientation
- F4 library-reuse editor veto (find_assets_many)
- F5 true staggered reveal (points hidden until spoken)
- F6 prune pins assets used within 60 minutes (covered by small_scale_verify;
  see test_small_scale_verify.py for the prune scenario)
"""
import json
import os
import re
import statistics
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest
from PIL import Image


# ---------------------------------------------------------------- F1 韻律
def test_pitch_scale_widens_female_range():
    from scripts.voice_text import build_ssml_inner
    text = "[serious]市場正在下跌，風險正在累積，投資人必須謹慎看待每一個訊號。"
    base = [float(x) for x in re.findall(r'pitch="([+-]?[\d.]+)st"', build_ssml_inner(text))]
    scaled = [float(x) for x in re.findall(r'pitch="([+-]?[\d.]+)st"', build_ssml_inner(text, pitch_scale=1.25))]
    assert base and scaled
    assert max(scaled) - min(scaled) >= max(base) - min(base)
    assert all(-10.0 <= value <= 10.0 for value in scaled)


def test_contrast_rotation_breaks_long_serious_run():
    from scripts.voice_text import build_ssml_inner
    clauses = "。".join(["市場正在下跌，風險很高"] * 6) + "。"
    pitches = [float(x) for x in re.findall(
        r'pitch="([+-]?[\d.]+)st"', build_ssml_inner(clauses))]
    assert len(pitches) >= 6
    # Without contrast rotation a run of identical serious clauses would sit
    # on (nearly) one pitch; the rotation must spread the tail of the run.
    assert statistics.pstdev(pitches) >= 1.5


def test_pitch_scale_by_voice_constants():
    from scripts.voice_text import PITCH_SCALE_BY_VOICE
    assert PITCH_SCALE_BY_VOICE["female"] > PITCH_SCALE_BY_VOICE["male"] == 1.0


# ---------------------------------------------------------------- F2 圖表
def test_native_charts_render_1920x1080():
    from media.native_charts import (
        render_mvrv_formula_chart, render_zscore_bell_curve, render_holder_steps,
    )
    with tempfile.TemporaryDirectory() as temp:
        for renderer, kwargs in (
            (render_mvrv_formula_chart, {}),
            (render_zscore_bell_curve, {"markers": [{"z": 9.4, "label": "2017-12 約 9.4"}]}),
            (render_holder_steps, {"steps": [{"label": "區間", "detail": "先確認落在哪一段"}],
                                   "cohorts": [{"label": "短期持有者", "detail": "變化快"}]}),
        ):
            path = os.path.join(temp, renderer.__name__ + ".png")
            renderer(path, **kwargs)
            with Image.open(path) as image:
                assert image.size == (1920, 1080)
            assert os.path.getsize(path) > 20000


def test_normalize_chart_spec_rejects_unknown_kind():
    from media.native_charts import normalize_chart_spec
    assert normalize_chart_spec({"kind": "pie_chart"}) is None
    assert normalize_chart_spec({"kind": "mvrv_formula"}) == {"kind": "mvrv_formula"}
    assert normalize_chart_spec("mvrv_formula") is None


def test_resolve_native_chart_attaches_native_visual():
    from media.native_charts import resolve_native_chart
    with tempfile.TemporaryDirectory() as temp:
        page = {"chart_spec": {"kind": "zscore_bell_curve", "low_z": 0.0, "high_z": 7.0}}
        result = resolve_native_chart(page, temp)
        assert result is not None
        assert page["visual_type"] == "native"
        assert os.path.isfile(page["chart_path"])
        assert page["chart"]["kind"] == "zscore_bell_curve"
        # Idempotent: same spec reuses the same file.
        assert resolve_native_chart(page, temp)["chart_path"] == page["chart_path"]


def test_relevance_rejection_triggers_native_remake():
    import build_minimal_story as bms
    rejected = bms._story_scene_native_fallback_reasons(
        {"scene_relevance": {"status": "rejected", "rejected": 2}}, has_broll=True)
    assert "broll_relevance_rejected" in rejected
    unavailable = bms._story_scene_native_fallback_reasons(
        {"scene_relevance": {"status": "unavailable", "rejected": 0}}, has_broll=True)
    assert unavailable == []


def test_mvrv_draft_carries_chart_specs():
    draft = json.loads((ROOT / "mini_story_drafts" /
                        "mini_story_draft_onchain-mvrv-temperature.json").read_text(encoding="utf-8"))
    slides = draft["story"]["slides"]
    kinds = {(s.get("chart_spec") or {}).get("kind") for s in slides}
    assert {"mvrv_formula", "zscore_bell_curve", "holder_steps"} <= kinds


# ---------------------------------------------------------------- F4 否決
def test_find_assets_many_applies_editor_veto(tmp_path, monkeypatch):
    import media_asset_library
    library = tmp_path / "assets" / "media_library"
    files, catalog = library / "files", library / "catalog"
    files.mkdir(parents=True)
    catalog.mkdir(parents=True)
    for key, title, tags in (
        ("c" * 32, "Coronavirus temperature screening gauge measurement",
         "covid-19 temperature gauge measurement health check"),
        ("d" * 32, "Thermometer gauge measurement", "thermometer temperature gauge"),
    ):
        media = files / (key + ".mp4")
        media.write_bytes(b"tiny-video-bytes")
        (catalog / (key + ".json")).write_text(json.dumps({
            "asset_key": key, "relative_path": "files/" + media.name,
            "media_type": "video", "title": title, "tags": tags,
            "creator": "creator", "auto_reuse": True,
        }), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    found = media_asset_library.find_assets_many(
        ["thermometer gauge temperature measurement"], media_type="video")
    titles = [item.get("title") for item in found["thermometer gauge temperature measurement"]]
    assert titles == ["Thermometer gauge measurement"]


# ---------------------------------------------------------------- F5 逐點
def test_point_keys_hidden_until_reveal():
    from media.slide_overlay_plan import build_overlay_plan
    plan = build_overlay_plan(
        title="測試場景", duration=60.0, media_role="broll",
        points=[{"text": "第一點", "source_index": 0},
                {"text": "第二點", "source_index": 1},
                {"text": "第三點", "source_index": 2}],
        reveal_seconds=[10.0, 30.0, 50.0])
    points = [item for item in (plan.get("texts") or [])
              if str(item.get("id") or "").startswith("point")]
    assert len(points) == 3
    for item, reveal_at in zip(points, (10.0, 30.0, 50.0)):
        keys = item.get("keys") or []
        assert keys[0] == [0.0, 0.0]
        assert keys[1] == [reveal_at, 1.0]
        assert item.get("visibleFrom") == reveal_at


def test_point_keys_first_quarter_shows_at_most_one():
    from media.slide_overlay_plan import build_overlay_plan
    plan = build_overlay_plan(
        title="測試場景", duration=60.0, media_role="broll",
        points=[{"text": "第一點", "source_index": 0},
                {"text": "第二點", "source_index": 1},
                {"text": "第三點", "source_index": 2}],
        reveal_seconds=[10.0, 30.0, 50.0])
    points = [item for item in (plan.get("texts") or [])
              if str(item.get("id") or "").startswith("point")]

    def opacity_at(item, moment):
        value = 0.0
        for at, opacity in (item.get("keys") or []):
            if float(at) <= moment:
                value = float(opacity)
            else:
                break
        return value

    assert sum(1 for item in points if opacity_at(item, 15.0) > 0) <= 1


# ---------------------------------------------------------------- F3 備援
def test_resolve_scene_asset_falls_back_to_horizontal(monkeypatch):
    from media.production_core import ProductionCore
    import media.production_core as module
    calls = []

    def fake_fetch(engine, query, duration, *, orientation, **kwargs):
        calls.append(orientation)
        return None if orientation == "vertical" else "/tmp/fake_horizontal_reel.mp4"

    monkeypatch.setattr(module, "fetch_broll_reel", fake_fetch)
    monkeypatch.setattr(ProductionCore, "_validate_video_asset", lambda self, path: True)
    core = ProductionCore("minimal_story", broll_engine=object())
    path = core.resolve_scene_asset(
        "thermometer gauge", 10.0, "vertical", cache_success=True,
        fallback_orientation="horizontal")
    assert path == "/tmp/fake_horizontal_reel.mp4"
    assert core.last_asset_fallback_orientation == "horizontal"
    assert calls == ["vertical", "horizontal"]
    assert not core._scene_cache
