"""Round-7 worker B: relevance ruler alignment, image CLIP parity, pinned photos.

Round 6 (run 49162120923): prescreen accepted 37/37 (min 0.2215) while
finished-film sampling rejected 3 scenes at 0.215 / 0.2178 / 0.2175;
13 images (73.31s) reached the film unscored via "Wikimedia entity
match"; hand-prepared material stayed 0.0s with zero real photos.
"""
import hashlib
import json
import os
from unittest.mock import patch

import pytest
from PIL import Image

import broll_engine
import media_asset_library
from media import broll_visual_relevance as visual


# ── 1. Prescreen / finished ruler alignment ─────────────────────────────

def test_finished_gate_stays_022_and_prescreen_has_margin():
    assert visual.MIN_MEAN_SIMILARITY == 0.22
    assert visual.MIN_FRAME_SIMILARITY == 0.20
    assert visual.PRESCREEN_MEAN_SIMILARITY > visual.MIN_MEAN_SIMILARITY
    assert visual.PRESCREEN_FRAME_SIMILARITY > visual.MIN_FRAME_SIMILARITY


@pytest.mark.parametrize("score", [0.215, 0.2178, 0.2175])
def test_round6_rejected_scores_fail_both_rulers(score):
    """The three round-6 finished-film rejections fail prescreen too."""
    evidence = {"available": True, "score": score,
                "frame_scores": [score, score, score]}
    assert visual.normalise_visual_evidence(evidence)["accepted"] is False
    assert visual.normalise_visual_evidence(
        evidence, prescreen=True)["accepted"] is False


@pytest.mark.parametrize("score", [0.2215, 0.225, 0.228, 0.2349])
def test_borderline_band_no_longer_passes_prescreen(score):
    """Assets that cleared 0.22 raw (round-6 min accepted 0.2215) are now
    stopped at selection instead of failing the composited frame."""
    evidence = {"available": True, "score": score,
                "frame_scores": [score, score, score]}
    finished = visual.normalise_visual_evidence(evidence)
    prescreen = visual.normalise_visual_evidence(evidence, prescreen=True)
    assert finished["accepted"] is True
    assert prescreen["accepted"] is False
    assert prescreen["reason"] == "visual_similarity_below_prescreen_margin"
    assert prescreen["finished_accepted"] is True


def test_clear_match_passes_both_rulers():
    evidence = {"available": True, "score": 0.26,
                "frame_scores": [0.25, 0.26, 0.27]}
    assert visual.normalise_visual_evidence(evidence)["accepted"] is True
    assert visual.normalise_visual_evidence(
        evidence, prescreen=True)["accepted"] is True


def test_editor_decision_rejects_borderline_clip():
    """Real selection path: keyword-accepted clip at CLIP 0.228 is rejected."""
    fields = {"title": "stock market trading screen",
              "tags": "stock market trading screen"}
    borderline = {"available": True, "score": 0.228,
                  "frame_scores": [0.228, 0.228, 0.228]}
    decision = broll_engine._editor_keyword_decision(
        fields, "stock market trading screen", borderline)
    assert decision["accepted"] is False
    clear = {"available": True, "score": 0.26,
             "frame_scores": [0.25, 0.26, 0.27]}
    assert broll_engine._editor_keyword_decision(
        fields, "stock market trading screen", clear)["accepted"] is True


def test_audit_summary_counts_editor_and_image_screens_at_prescreen():
    events = [
        {"event": "editor_visual_screen", "query": "trader emotion",
         "visual_relevance": {"available": True, "score": 0.228,
                              "frame_scores": [0.228, 0.228, 0.228]}},
        {"event": "image_visual_screen", "query": "federal reserve",
         "visual_relevance": {"available": True, "score": 0.29}},
        {"event": "library_visual_screen", "query": "trading desk",
         "visual_relevance": {"available": True, "score": 0.27,
                              "frame_scores": [0.27, 0.27, 0.27]}},
    ]
    summary = broll_engine.get_episode_audit_summary(events, [])
    assert summary["visual_screens"] == 3
    assert summary["visual_accepted"] == 2
    assert summary["visual_rejected"] == 1
    assert summary["prescreen_threshold"] == visual.PRESCREEN_MEAN_SIMILARITY
    assert summary["finished_threshold"] == 0.22


# ── 2. Images on the same CLIP ruler (no entity-match exemption) ────────

@pytest.fixture()
def isolated_library(tmp_path, monkeypatch):
    root = tmp_path / "media_library"
    monkeypatch.setattr(media_asset_library, "ROOT", str(root))
    monkeypatch.setattr(media_asset_library, "FILES", str(root / "files"))
    monkeypatch.setattr(media_asset_library, "CATALOG", str(root / "catalog"))
    media_asset_library._catalog_cache.clear()
    monkeypatch.chdir(tmp_path)
    broll_engine.reset_episode_rotation()
    yield tmp_path
    broll_engine.reset_episode_rotation()


def _evidence(score):
    return {"available": True, "accepted": score >= 0.235, "score": score,
            "threshold": 0.22, "model": visual.MODEL_ID}


def test_wiki_entity_image_is_clip_scored_and_rejected_below_margin(
        isolated_library, monkeypatch):
    image_path = isolated_library / "entity.jpg"
    Image.new("RGB", (640, 360), (30, 60, 90)).save(image_path)
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    with patch(
        "scripts.wiki_entity_assets.fetch_wiki_entity_image_for_text",
        return_value=str(image_path),
    ), patch.object(
        visual, "score_image_relevance", return_value=_evidence(0.228),
    ):
        result = broll_engine.fetch_pixabay_image_reel(
            ["Michael Saylor portrait"], 4.0)
    assert result is None
    assert broll_engine.get_episode_manifest() == []
    rejected = [e for e in broll_engine.get_episode_audit()
                if e.get("event") == "image_rejected"]
    assert rejected and rejected[0]["visual_relevance"]["score"] == 0.228


def test_wiki_entity_image_manifest_carries_score(isolated_library, monkeypatch):
    image_path = isolated_library / "entity.jpg"
    Image.new("RGB", (640, 360), (30, 60, 90)).save(image_path)
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    with patch(
        "scripts.wiki_entity_assets.fetch_wiki_entity_image_for_text",
        return_value=str(image_path),
    ), patch.object(
        visual, "score_image_relevance", return_value=_evidence(0.29),
    ):
        result = broll_engine.fetch_pixabay_image_reel(
            ["United States Capitol building"], 3.0)
    assert result and os.path.isfile(result)
    manifest = broll_engine.get_episode_manifest()
    assert len(manifest) == 1
    relevance = manifest[0]["visual_relevance"]
    assert relevance["clip_screened"] is True
    assert relevance["score"] == 0.29
    assert relevance["method"] == "OpenCLIP image screening"
    summary = broll_engine.get_episode_audit_summary()
    assert summary["selected_image_visual_scores"][0]["score"] == 0.29


# ── 3. Pinned real photos (hand-prepared > 0) ───────────────────────────

def test_pinned_manifest_files_licenses_and_hashes():
    entries = media_asset_library.load_pinned_photos()
    by_id = {entry["pinned_id"]: entry for entry in entries}
    assert {"michael_saylor", "us_capitol", "federal_reserve_eccles",
            "goldman_sachs_hq"} <= set(by_id)
    for entry in entries:
        assert entry["source_url"].startswith(
            "https://commons.wikimedia.org/wiki/File:")
        assert entry["license"]
        assert entry["creator"]
        digest = hashlib.sha256(open(entry["path"], "rb").read()).hexdigest()
        assert digest == entry["sha256"]


@pytest.mark.parametrize("text,pinned_id", [
    ("塞勒帳面虧損約240億美元", "michael_saylor"),
    ("參議院82比14，關門危機解除", "us_capitol"),
    ("紐約聯準會買224億美元國庫券", "federal_reserve_eccles"),
    ("高盛撤回自家比特幣ETF", "goldman_sachs_hq"),
    (["federal reserve", "central bank building"], "federal_reserve_eccles"),
    (["digital asset legislation", "government financial building"], "us_capitol"),
])
def test_pinned_alias_matching(text, pinned_id):
    entry = media_asset_library.match_pinned_photo(text)
    assert entry and entry["pinned_id"] == pinned_id


def test_pinned_entity_query_for_renderer_wiring():
    assert broll_engine.pinned_entity_query_for_text(
        "塞勒帳面虧損約240億美元") == "Michael Saylor portrait"
    assert broll_engine.pinned_entity_query_for_text("比特幣價格上漲") == ""


def test_pinned_photo_registers_as_hand_prepared(isolated_library):
    record = media_asset_library.find_pinned_photo("塞勒帳面虧損")
    assert record is not None
    assert record["hand_prepared"] is True
    assert record["pinned_id"] == "michael_saylor"
    assert os.path.isfile(record["path"])


def test_pinned_photo_priority_reel_counts_manual_seconds(
        isolated_library, monkeypatch):
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    with patch.object(
        visual, "score_image_relevance", return_value=_evidence(0.29),
    ):
        result = broll_engine.fetch_pixabay_broll_reel(
            ["federal reserve", "central bank building"], 20.0)
    assert result and os.path.isfile(result)
    manifest = broll_engine.get_episode_manifest()
    assert len(manifest) == 1
    assert manifest[0]["hand_prepared"] is True
    assert manifest[0]["pinned_id"] == "federal_reserve_eccles"
    assert manifest[0]["segment_seconds"] == 8.0
    assert manifest[0]["visual_relevance"]["score"] == 0.29
    summary = broll_engine.get_episode_audit_summary()
    assert summary["hand_prepared_seconds"] == 8.0
    assert summary["hand_prepared_assets"] == 1
    assert broll_engine.manual_seconds_from_manifest(manifest, 20.0) == 8.0


def test_pinned_photo_below_margin_falls_through(isolated_library, monkeypatch):
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    with patch.object(
        visual, "score_image_relevance", return_value=_evidence(0.21),
    ):
        result = broll_engine.fetch_pixabay_broll_reel(
            ["federal reserve", "central bank building"], 20.0)
    assert result is None
    assert broll_engine.get_episode_manifest() == []


def test_timeline_summary_reports_manual_seconds_above_zero():
    """The audit field that stayed 0.0s for rounds now sums pinned seconds."""
    from media.visual_timeline import (
        build_visual_timeline_summary, normalize_visual_timeline,
    )

    timeline = normalize_visual_timeline([{
        "segment": 12, "start": 200.0, "end": 220.0,
        "duration_seconds": 20.0, "source": "Pixabay",
        "pixabay_seconds": 0.0, "manual_visual_asset_seconds": 8.0,
        "manual_visual_asset_ids": ["michael_saylor"],
        "manual_visual_asset_count": 1,
        "native_fallback_seconds": 12.0,
        "query": "Michael Saylor portrait, institutional investors",
    }])
    summary = build_visual_timeline_summary(timeline)
    assert summary["manual_visual_asset_seconds"] == 8.0
    assert summary["manual_visual_asset_time_coverage"] == 0.4


def test_commons_collector_registers_pinned_and_keywords_cover_entities(
        isolated_library):
    from scripts import commons_asset_collector

    summary = commons_asset_collector.register_pinned_photos()
    assert len(summary["registered"]) == 4
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    keywords = json.load(open(
        os.path.join(repo_root, "assets", "commons_photo_keywords.json"),
        encoding="utf-8"))
    groups = {group["name"]: group["queries"] for group in keywords["groups"]}
    assert "daily_entities_real_photos" in groups
    joined = " ".join(groups["daily_entities_real_photos"]).lower()
    for term in ("saylor", "capitol", "federal reserve", "goldman sachs"):
        assert term in joined
