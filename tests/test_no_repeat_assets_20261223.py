"""Mo 2026-12-23: same material must not be used twice in one video."""
from media.visual_timeline import analyze_visual_asset_diversity, normalize_visual_timeline


def test_diversity_counts_same_scene_duplicates():
    timeline = [{"segment": 1, "asset_ids": ["a", "a", "b"]}]
    result = analyze_visual_asset_diversity(timeline)
    assert result["asset_reference_count"] == 3
    assert result["unique_asset_count"] == 2
    assert result["reused_asset_count"] == 1


def test_normalize_keeps_duplicate_asset_ids():
    rows = normalize_visual_timeline([{
        "segment": 1, "start_seconds": 0, "duration_seconds": 10,
        "asset_ids": ["x", "x"], "manual_visual_asset_ids": ["k", "k"],
    }])
    assert rows[0]["asset_ids"].count("x") == 2
    assert rows[0]["manual_visual_asset_ids"].count("k") == 2
