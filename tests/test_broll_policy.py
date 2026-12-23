import json
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from media.visual_qa import analyze_frame_samples, profile_for_output, _still_run_warning_threshold

from media.broll_policy import (
    build_broll_report,
    fetch_broll_reel,
    format_broll_attribution,
    normalize_visual_timeline,
    build_visual_timeline_summary,
    build_narration_visual_alignment,
    analyze_visual_timeline,
    analyze_subtitle_timeline,
    attach_output_validation,
    write_broll_report,
)


class FakeBrollEngine:
    def __init__(self):
        self.sources = []
        self.audit = []
        self.summary = {"accepted": 1}
        self.stats = {"horizontal": {"requested": 1, "success": 1}}

    def fetch_pixabay_broll_reel(self, *args, **kwargs):
        return "assets/reel.mp4"

    def get_episode_manifest(self):
        return list(self.sources)

    def get_episode_audit(self):
        return list(self.audit)

    def get_episode_audit_summary(self):
        return dict(self.summary)

    def get_episode_stats(self):
        return dict(self.stats)


class BrollPolicyTests(unittest.TestCase):
    def test_all_video_entry_points_use_shared_broll_request_policy(self):
        from pathlib import Path

        shared_core_paths = (
            "media/main_renderer.py",
            "media/short_renderer.py",
            "build_minimal_story.py",
        )
        for path in shared_core_paths:
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("production_core.resolve_scene_asset(", source, path)
            self.assertNotIn("broll_engine.fetch_pixabay_broll_reel(", source, path)
        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        special_run = special[special.index("def run_coin_special():"):special.index(chr(10) + "def _load_json(")]
        self.assertIn("production_core.resolve_scene_asset(", special_run)
        self.assertNotIn("fetch_broll_reel(", special_run)
        self.assertNotIn("broll_engine.fetch_pixabay_broll_reel(", special_run)
        for path in ("media/tutorial_episode.py", "media/tutorial_short.py"):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("production_core.resolve_scene_asset(", source, path)
            self.assertNotIn("fetch_broll_reel(", source, path)
        tutorial_short = Path("media/tutorial_short.py").read_text(encoding="utf-8")
        self.assertNotIn("card_clock", tutorial_short)
        self.assertIn("short_broll_query, duration, broll_engine.VERTICAL", tutorial_short)

    def test_daily_story_special_topic_and_tutorial_use_shared_reports(self):
        from pathlib import Path

        daily = Path("build_and_upload.py").read_text(encoding="utf-8")
        story = Path("build_minimal_story.py").read_text(encoding="utf-8")
        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        tutorial_main = Path("media/tutorial_episode.py").read_text(encoding="utf-8")
        tutorial_short = Path("media/tutorial_short.py").read_text(encoding="utf-8")
        self.assertIn("write_broll_episode_report(", daily)
        self.assertIn("write_broll_audit_report(", daily)
        self.assertIn("write_broll_output_report(", story)
        self.assertIn("write_broll_episode_report(", story)
        self.assertIn("write_broll_audit_report(", story)
        special_run = special[special.index("def run_coin_special():"):special.index(chr(10) + "def _load_json(")]
        self.assertIn("write_broll_output_report(", special_run)
        self.assertIn("write_broll_episode_report(", special_run)
        self.assertIn("write_broll_audit_report(", special_run)
        self.assertNotIn("write_broll_report(", special_run)
        self.assertNotIn("write_broll_report(", special)  # Tutorial publish manifest now comes from ProductionCore.
        self.assertIn("tutorial_broll_manifest.json", tutorial_main)
        self.assertIn("tutorial_short_broll_manifest.json", tutorial_short)
        self.assertIn("format_broll_attribution(", daily)
        self.assertIn("format_broll_attribution(", story)
        self.assertIn("format_broll_attribution(", special)

    def test_narration_alignment_maps_each_utterance_to_visuals_and_subtitles(self):
        result = build_narration_visual_alignment(
            [
                {"segment": 1, "speaker": "男", "start_seconds": 0, "end_seconds": 2, "text": "第一句"},
                {"segment": 2, "speaker": "女", "start_seconds": 2, "end_seconds": 4, "text": "第二句"},
            ],
            [
                {"segment": 1, "start_seconds": 0, "end_seconds": 2},
                {"segment": 2, "start_seconds": 2, "end_seconds": 4},
            ],
            [
                {"segment": 1, "start_seconds": 0, "end_seconds": 1},
                {"segment": 2, "start_seconds": 1, "end_seconds": 4},
            ],
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["narration_segment_count"], 2)
        self.assertEqual(result["mapped_segment_count"], 2)
        self.assertEqual(result["visual_coverage_ratio"], 1.0)
        self.assertEqual(result["subtitle_coverage_ratio"], 1.0)
        self.assertEqual(result["segments"][0]["visual_segment_ids"], [1])

    def test_narration_alignment_detects_visual_gaps_and_accepts_legacy_subtitle_tuples(self):
        result = build_narration_visual_alignment(
            [{"segment": 7, "start_seconds": 0, "end_seconds": 2, "text": "完整口播"}],
            [{"segment": 1, "start_seconds": 0, "end_seconds": 1}],
            [(0, 2, "完整字幕")],
        )
        self.assertEqual(result["status"], "warning")
        self.assertEqual(result["visual_coverage_ratio"], 0.5)
        self.assertEqual(result["subtitle_coverage_ratio"], 1.0)
        self.assertEqual(result["warnings"][0]["code"], "narration_without_visual_coverage")

    def test_broll_report_persists_narration_visual_alignment(self):
        report = build_broll_report(
            FakeBrollEngine(),
            "daily_main",
            timeline=[{"segment": 1, "start_seconds": 0, "end_seconds": 2, "duration_seconds": 2}],
            extra={
                "narration_segments": [{"segment": 1, "start_seconds": 0, "end_seconds": 2, "text": "口播"}],
                "subtitle_timeline": [{"segment": 1, "start_seconds": 0, "end_seconds": 2, "text": "字幕"}],
            },
        )
        self.assertEqual(report["narration_visual_alignment"]["status"], "ok")
        self.assertEqual(report["narration_visual_alignment"]["mapped_segment_count"], 1)

    def test_fetch_broll_reel_uses_shared_engine_and_validates_nonempty_file(self):
        engine = FakeBrollEngine()
        with patch("media.broll_policy.os.path.isfile", return_value=True), patch(
            "media.broll_policy.os.path.getsize", return_value=1024
        ):
            result = fetch_broll_reel(
                engine, "bitcoin mining", 12.0, "horizontal",
                clip_seconds=4.0, max_clips=5,
            )
        self.assertEqual(result, "assets/reel.mp4")

    def test_fetch_broll_reel_uses_image_motion_after_video_search_misses(self):
        class ImageFallbackEngine(FakeBrollEngine):
            def fetch_pixabay_broll_reel(self, *args, **kwargs):
                return None

            def fetch_pixabay_image_reel(self, *args, **kwargs):
                return "assets/pixabay_image_motion_test.mp4"

        with patch("media.broll_policy.os.path.isfile", return_value=True), patch(
            "media.broll_policy.os.path.getsize", return_value=1024
        ):
            result = fetch_broll_reel(
                ImageFallbackEngine(), "ethereum staking validators", 12, "horizontal"
            )
        self.assertEqual(result, "assets/pixabay_image_motion_test.mp4")

    def test_fetch_broll_reel_passes_storyboard_image_type_to_fallback(self):
        class TypedImageEngine(FakeBrollEngine):
            def __init__(self):
                super().__init__()
                self.requested_types = None

            def fetch_pixabay_broll_reel(self, *args, **kwargs):
                return None

            def fetch_pixabay_image_reel(self, *args, **kwargs):
                self.requested_types = kwargs.get("image_types")
                self.requested_motion = kwargs.get("motion")
                return "assets/photo_motion.mp4"

        engine = TypedImageEngine()
        with patch("media.broll_policy.os.path.isfile", return_value=True), patch(
            "media.broll_policy.os.path.getsize", return_value=1024
        ):
            result = fetch_broll_reel(
                engine, "bitcoin mining illustration", 8, "horizontal",
                image_types=("vector",), motion="pan_right",
            )
        self.assertEqual(result, "assets/photo_motion.mp4")
        self.assertEqual(engine.requested_types, ("photo",))
        self.assertEqual(engine.requested_motion, "pan_right")

    def test_native_engine_does_not_repeat_image_search_after_its_full_fallback_chain(self):
        class NativeFallbackEngine(FakeBrollEngine):
            IMAGE_FALLBACK_IN_REEL = True

            def __init__(self):
                super().__init__()
                self.image_calls = 0

            def fetch_pixabay_broll_reel(self, *args, **kwargs):
                return None

            def fetch_pixabay_image_reel(self, *args, **kwargs):
                self.image_calls += 1
                return "assets/duplicate-image-search.mp4"

        engine = NativeFallbackEngine()
        result = fetch_broll_reel(engine, "bitcoin mining", 12, "horizontal")
        self.assertIsNone(result)
        self.assertEqual(engine.image_calls, 0)

    def test_fetch_broll_reel_returns_none_for_missing_or_failed_assets(self):
        engine = FakeBrollEngine()
        with patch("media.broll_policy.os.path.isfile", return_value=False):
            self.assertIsNone(
                fetch_broll_reel(engine, "bitcoin", 8, "vertical")
            )
        engine.fetch_pixabay_broll_reel = Mock(side_effect=RuntimeError("API down"))
        self.assertIsNone(fetch_broll_reel(engine, "bitcoin", 8, "vertical"))

    def test_manifest_has_one_schema_and_deduplicates_source_assets(self):
        engine = FakeBrollEngine()
        engine.sources = [
            {"provider": "Pixabay", "asset_id": "1", "source_url": "https://p/1"},
            {"provider": "Pixabay", "asset_id": "1-copy", "source_url": "https://p/1"},
            {"provider": "Pixabay", "asset_id": "2", "source_url": ""},
        ]
        report = build_broll_report(
            engine, "daily", timeline=[{"slide": 1, "asset": "clip.mp4"}]
        )
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["pipeline"], "daily")
        self.assertEqual(report["unique_assets"], 2)
        self.assertEqual(len(report["source_assets"]), 2)
        self.assertEqual(report["timeline"][0]["slide"], 1)
        self.assertIn("search_audit_summary", report)
        self.assertIn("stats", report)

    def test_subtitle_timeline_analyzer_reports_overlap_and_out_of_bounds(self):
        result = analyze_subtitle_timeline(
            [
                {"segment": 1, "start_seconds": 0.0, "end_seconds": 1.5},
                {"segment": 2, "start_seconds": 1.2, "end_seconds": 2.2},
                {"segment": 3, "start_seconds": 4.0, "end_seconds": 5.0},
            ],
            narration_start=0.5,
            narration_end=4.5,
        )
        codes = [item["code"] for item in result["warnings"]]
        self.assertIn("subtitle_before_narration", codes)
        self.assertIn("subtitle_overlap", codes)
        self.assertIn("subtitle_after_narration", codes)
        self.assertEqual(result["status"], "warning")

    def test_subtitle_coverage_is_clipped_to_narration_window(self):
        result = analyze_subtitle_timeline(
            [(0.0, 1.0, "before"), (2.0, 3.0, "inside"), (4.0, 6.0, "after")],
            narration_start=1.0,
            narration_end=4.0,
        )
        self.assertEqual(result["covered_seconds"], 1.0)
        self.assertEqual(result["uncovered_seconds"], 2.0)
        self.assertEqual(result["coverage_ratio"], 0.3333)
        codes = {item["code"] for item in result["warnings"]}
        self.assertIn("subtitle_before_narration", codes)
        self.assertIn("subtitle_after_narration", codes)
        self.assertIn("subtitle_coverage_gap", codes)

    def test_subtitle_coverage_gap_is_reported_even_with_valid_events(self):
        result = analyze_subtitle_timeline(
            [(1.0, 1.4, "first"), (2.0, 3.0, "second")],
            narration_start=1.0,
            narration_end=3.0,
        )
        gap = next(item for item in result["warnings"] if item["code"] == "subtitle_coverage_gap")
        self.assertEqual(gap["uncovered_seconds"], 0.6)
        self.assertEqual(gap["gap_count"], 1)

    def test_subtitle_timeline_analyzer_reports_missing_events_and_coverage(self):
        missing = analyze_subtitle_timeline([], narration_start=1.0, narration_end=3.0)
        self.assertIn("missing_subtitle_events", [item["code"] for item in missing["warnings"]])
        complete = analyze_subtitle_timeline(
            [(1.0, 2.0, "first"), (2.0, 3.0, "second")],
            narration_start=1.0,
            narration_end=3.0,
        )
        self.assertEqual(complete["coverage_ratio"], 1.0)
        self.assertEqual(complete["status"], "ok")

    def test_visual_timeline_reports_partial_pixabay_and_native_seconds_accurately(self):
        timeline = normalize_visual_timeline([
            {
                "segment": 1, "start_seconds": 0, "end_seconds": 20,
                "duration_seconds": 20, "source": "Pixabay",
                "pixabay_seconds": 8, "native_fallback_seconds": 12,
                "asset_count": 2, "clip_count": 2,
            },
            {
                "segment": 2, "start_seconds": 20, "end_seconds": 30,
                "duration_seconds": 10, "source": "native_fallback",
                "pixabay_seconds": 0, "native_fallback_seconds": 10,
            },
        ])
        summary = build_visual_timeline_summary(timeline)
        self.assertEqual(summary["pixabay_segment_seconds"], 8.0)
        self.assertEqual(summary["native_fallback_seconds"], 22.0)
        self.assertEqual(summary["pixabay_segment_time_coverage"], 0.2667)
        self.assertEqual(summary["native_fallback_time_coverage"], 0.7333)
        self.assertEqual(timeline[0]["asset_count"], 2)
        self.assertEqual(timeline[0]["clip_count"], 2)

    def test_motion_diversity_reports_repeated_camera_and_animated_transition(self):
        from media.broll_policy import analyze_visual_motion_diversity
        timeline = [
            {"segment": index, "motion": "slow_zoom_in",
             "transition": "fade" if index < 6 else "cut"}
            for index in range(1, 7)
        ]
        result = analyze_visual_motion_diversity(timeline)
        self.assertEqual(result["status"], "warning")
        self.assertEqual(result["motion_counts"], {"slow_zoom_in": 6})
        self.assertEqual(result["transition_counts"], {"cut": 1, "fade": 5})
        self.assertEqual(
            {item["code"] for item in result["warnings"]},
            {"visual_motion_repetition", "visual_transition_repetition"},
        )

    def test_neutral_cut_only_transition_distribution_is_not_penalized(self):
        from media.broll_policy import analyze_visual_motion_diversity
        timeline = [
            {"segment": index, "motion": motion, "transition": "cut"}
            for index, motion in enumerate(
                ["slow_zoom_in", "pan_left", "slow_zoom_out", "pan_right", "parallax"], 1
            )
        ]
        result = analyze_visual_motion_diversity(timeline)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["warning_count"], 0)
        self.assertEqual(result["animated_transition_scene_count"], 0)

    def test_visual_timeline_preserves_video_and_image_duration_breakdown(self):
        timeline = normalize_visual_timeline([{
            "segment": 1, "start_seconds": 0, "end_seconds": 20,
            "duration_seconds": 20, "source": "Pixabay",
            "pixabay_seconds": 8, "pixabay_video_seconds": 5,
            "pixabay_image_seconds": 3, "native_fallback_seconds": 12,
        }])
        self.assertEqual(timeline[0]["pixabay_video_seconds"], 5.0)
        self.assertEqual(timeline[0]["pixabay_image_seconds"], 3.0)

    def test_visual_timeline_preserves_motion_and_transition_fields(self):
        timeline = normalize_visual_timeline([{
            "segment": 1, "start_seconds": 0, "end_seconds": 5,
            "duration_seconds": 5, "motion": "pan_left", "transition": "wipe",
        }])
        self.assertEqual(timeline[0]["motion"], "pan_left")
        self.assertEqual(timeline[0]["transition"], "wipe")

    def test_story_playback_seconds_limits_broll_and_tracks_native_motion_tail(self):
        timeline = normalize_visual_timeline([{
            "slide": 1, "start_seconds": 0, "end_seconds": 20.232,
            "duration_seconds": 20.232, "source": "Pixabay",
            "playback_seconds": 4.2,
        }])
        self.assertEqual(timeline[0]["pixabay_seconds"], 4.2)
        self.assertEqual(timeline[0]["native_fallback_seconds"], 16.032)
        relevance_window = timeline[0]["start_seconds"] + timeline[0]["pixabay_seconds"]
        self.assertEqual(round(relevance_window, 3), 4.2)

    def test_explicit_pixabay_seconds_take_precedence_over_story_playback_seconds(self):
        timeline = normalize_visual_timeline([{
            "slide": 1, "start_seconds": 0, "end_seconds": 20,
            "duration_seconds": 20, "source": "Pixabay",
            "pixabay_seconds": 12, "playback_seconds": 4.2,
        }])
        self.assertEqual(timeline[0]["pixabay_seconds"], 12.0)
        self.assertEqual(timeline[0]["native_fallback_seconds"], 8.0)

    def test_visual_timeline_preserves_asset_ids_and_detects_reuse_across_scenes(self):
        from media.broll_policy import analyze_visual_asset_diversity
        timeline = normalize_visual_timeline([
            {"segment": 1, "start_seconds": 0, "end_seconds": 4,
             "duration_seconds": 4, "asset_ids": ["video-1", "image-1"]},
            {"segment": 2, "start_seconds": 4, "end_seconds": 8,
             "duration_seconds": 4, "asset_ids": ["video-1"]},
            {"segment": 3, "start_seconds": 8, "end_seconds": 12,
             "duration_seconds": 4, "asset_ids": ["video-2"]},
        ])
        self.assertEqual(timeline[0]["asset_ids"], ["video-1", "image-1"])  # order/duplicates preserved for reuse audit
        result = analyze_visual_asset_diversity(timeline)
        self.assertEqual(result["status"], "warning")
        self.assertEqual(result["unique_asset_count"], 3)
        self.assertEqual(result["reused_asset_count"], 1)
        self.assertEqual(result["reused_assets"][0]["segments"], [1, 2])
        self.assertEqual(result["warnings"][0]["code"], "visual_asset_reused_across_scenes")

    def test_visual_effect_coverage_preserves_transition_and_reports_missing_effects(self):
        from media.broll_policy import analyze_visual_effect_coverage
        timeline = normalize_visual_timeline([
            {"segment": 1, "start_seconds": 0, "end_seconds": 4,
             "duration_seconds": 4, "motion": "slow_zoom_in", "transition": "fade"},
            {"segment": 2, "start_seconds": 4, "end_seconds": 8,
             "duration_seconds": 4, "motion": "pan_left"},
        ])
        self.assertEqual(timeline[0]["transition"], "fade")
        result = analyze_visual_effect_coverage(timeline)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["motion_covered_count"], 2)
        self.assertEqual(result["transition_covered_count"], 1)
        self.assertEqual(result["missing_transition_segments"], [2])
        self.assertEqual(result["unique_motion_count"], 2)
        complete = analyze_visual_effect_coverage([
            {"segment": 1, "motion": "slow_zoom_in", "transition": "fade"},
            {"segment": 2, "motion": "pan_left", "transition": "wipe"},
        ])
        self.assertEqual(complete["status"], "ok")
        self.assertEqual(complete["unique_transition_count"], 2)

    def test_visual_timeline_normalizes_all_pipeline_field_variants(self):
        timeline = normalize_visual_timeline([
            {"slide": 1, "start": 0, "end": 4, "duration_seconds": 4,
             "source": "Pixabay", "orientation": "horizontal"},
            {"slide": 2, "start_seconds": 4, "duration_seconds": 3,
             "source": "native_motion_fallback"},
            {"slide": 3, "playback_seconds": 5, "source": "Pixabay"},
        ])
        self.assertEqual(timeline[0]["start_seconds"], 0.0)
        self.assertEqual(timeline[0]["end_seconds"], 4.0)
        self.assertEqual(timeline[1]["start_seconds"], 4.0)
        self.assertEqual(timeline[1]["source"], "native_fallback")
        self.assertEqual(timeline[2]["start_seconds"], 7.0)
        self.assertEqual(timeline[2]["duration_seconds"], 5.0)
        summary = build_visual_timeline_summary(timeline)
        self.assertEqual(summary["segment_count"], 3)
        self.assertEqual(summary["total_visual_seconds"], 12.0)
        self.assertEqual(summary["pixabay_segment_seconds"], 9.0)
        self.assertEqual(summary["pixabay_segment_time_coverage"], 0.75)
        self.assertTrue(summary["timeline_complete"])

    def test_manifest_builds_shared_subtitle_timeline_quality_summary(self):
        report = build_broll_report(
            FakeBrollEngine(),
            "daily",
            extra={
                "subtitle_timeline": [
                    {"start_seconds": 0, "end_seconds": 1.5},
                    {"start_seconds": 1.5, "end_seconds": 3},
                ],
                "subtitle_window": {"start_seconds": 0, "end_seconds": 3},
            },
        )
        self.assertEqual(report["subtitle_timeline_schema_version"], 1)
        self.assertEqual(report["subtitle_timeline_summary"]["coverage_ratio"], 1.0)
        self.assertEqual(report["subtitle_timeline_summary"]["status"], "ok")

    def test_visual_timeline_quality_analyzer_reports_gaps_overlaps_and_long_segments(self):
        timeline = normalize_visual_timeline([
            {"segment": 1, "start_seconds": 0, "duration_seconds": 5},
            {"segment": 2, "start_seconds": 6, "duration_seconds": 8},
            {"segment": 3, "start_seconds": 13, "duration_seconds": 2},
        ])
        result = analyze_visual_timeline(
            timeline, max_segment_seconds=7, gap_tolerance_seconds=0.25
        )
        codes = [item["code"] for item in result["warnings"]]
        self.assertEqual(result["status"], "warning")
        self.assertIn("timeline_gap", codes)
        self.assertIn("timeline_overlap", codes)
        self.assertIn("long_visual_segment", codes)

    def test_visual_timeline_normalization_preserves_invalid_range_for_quality_audit(self):
        timeline = normalize_visual_timeline([
            {"segment": "broken", "start_seconds": 8, "end_seconds": 5,
             "duration_seconds": 3},
        ])
        self.assertEqual(timeline[0]["start_seconds"], 8.0)
        self.assertEqual(timeline[0]["end_seconds"], 5.0)
        result = analyze_visual_timeline(timeline)
        codes = [item["code"] for item in result["warnings"]]
        self.assertIn("end_before_start", codes)

    def test_visual_timeline_quality_analyzer_detects_negative_start_and_duration_mismatch(self):
        timeline = normalize_visual_timeline([
            {"segment": "misaligned", "start_seconds": -1, "end_seconds": 3,
             "duration_seconds": 5},
        ])
        self.assertEqual(timeline[0]["start_seconds"], -1.0)
        result = analyze_visual_timeline(timeline)
        codes = [item["code"] for item in result["warnings"]]
        self.assertIn("negative_start", codes)
        self.assertIn("duration_mismatch", codes)

    def test_visual_timeline_quality_analyzer_ignores_small_rounding_gaps(self):
        timeline = normalize_visual_timeline([
            {"segment": 1, "start_seconds": 0, "duration_seconds": 4},
            {"segment": 2, "start_seconds": 4.1, "duration_seconds": 3},
        ])
        result = analyze_visual_timeline(timeline, gap_tolerance_seconds=0.25)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["warning_count"], 0)

    def test_visual_timeline_quality_analyzer_warns_on_missing_duration(self):
        timeline = normalize_visual_timeline([
            {"segment": 1, "start_seconds": 0, "duration_seconds": 0},
        ])
        result = analyze_visual_timeline(timeline)
        self.assertEqual(result["warnings"][0]["code"], "non_positive_duration")

    def test_manifest_includes_shared_visual_timeline_without_changing_legacy_timeline(self):
        engine = FakeBrollEngine()
        legacy = [{"slide": 1, "duration_seconds": 6, "source": "Pixabay"}]
        report = build_broll_report(engine, "daily", timeline=legacy)
        self.assertEqual(report["timeline"], legacy)
        self.assertEqual(report["visual_timeline"][0]["duration_seconds"], 6.0)
        self.assertEqual(report["visual_timeline_summary"]["pixabay_segment_time_coverage"], 1.0)
        self.assertEqual(report["visual_timeline_schema_version"], 1)

    def test_output_validation_is_attached_to_manifest_with_timeline_alignment(self):
        engine = FakeBrollEngine()
        with tempfile.TemporaryDirectory() as directory:
            manifest_path = os.path.join(directory, "manifest.json")
            media_path = os.path.join(directory, "render.mp4")
            with open(media_path, "wb") as handle:
                handle.write(b"video")
            write_broll_report(
                manifest_path,
                engine,
                "daily",
                timeline=[{
                    "segment": 1,
                    "start_seconds": 2,
                    "end_seconds": 8,
                    "duration_seconds": 6,
                    "source": "Pixabay",
                }],
            )
            with patch("media.ffmpeg_utils.verify_media_output", return_value=10.0) as verify:
                report = attach_output_validation(
                    manifest_path,
                    {"main": {"path": media_path, "expected_duration": 10, "tolerance": 0.5}},
                )
            verify.assert_called_once_with(
                media_path, expected_duration=10, tolerance=0.5, require_audio=True
            )
            self.assertEqual(report["output_validation"]["main"]["duration_seconds"], 10.0)
            self.assertEqual(report["output_validation"]["main"]["status"], "passed")
            alignment = report["visual_timeline_output_alignment"]["main"]
            self.assertEqual(alignment["visual_start_seconds"], 2.0)
            self.assertEqual(alignment["visual_end_seconds"], 8.0)
            self.assertEqual(alignment["trailing_offset_seconds"], 2.0)
            with open(manifest_path, "r", encoding="utf-8") as handle:
                self.assertEqual(json.load(handle), report)

    def test_frame_qa_warnings_survive_scene_relevance_analysis_failure(self):
        engine = FakeBrollEngine()
        with tempfile.TemporaryDirectory() as directory:
            manifest_path = os.path.join(directory, "manifest.json")
            media_path = os.path.join(directory, "render.mp4")
            with open(media_path, "wb") as handle:
                handle.write(b"video")
            write_broll_report(
                manifest_path, engine, "daily_main",
                timeline=[{
                    "segment": 1, "start_seconds": 0, "end_seconds": 8,
                    "duration_seconds": 8, "source": "Pixabay", "query": "bitcoin mining",
                }],
            )
            frame_qa = {
                "status": "warning", "sample_count": 8, "warning_count": 1,
                "warnings": [{"code": "long_still_run_suspected"}],
            }
            with patch("media.ffmpeg_utils.verify_media_output", return_value=8.0), patch(
                "media.visual_qa.analyze_rendered_video", return_value=frame_qa
            ), patch(
                "media.visual_qa.audit_rendered_scene_relevance",
                side_effect=RuntimeError("OpenCLIP model unavailable"),
            ):
                report = attach_output_validation(manifest_path, {"main": media_path})

        output = report["output_validation"]["main"]
        self.assertEqual(output["rendered_visual_qa"], frame_qa)
        self.assertEqual(output["rendered_scene_relevance_qa"]["status"], "skipped")
        self.assertEqual(output["visual_quality_status"], "warning")
        self.assertEqual(report["visual_quality_summary"]["status"], "warning")
        self.assertEqual(report["visual_quality_summary"]["frame_warning_count"], 1)
        self.assertEqual(report["visual_quality_summary"]["warning_output_count"], 1)
        self.assertEqual(
            report["visual_quality_summary"]["enforcement"],
            "advisory_only; ffprobe output validation remains authoritative",
        )

    def test_visual_quality_summary_aggregates_frame_and_scene_findings(self):
        engine = FakeBrollEngine()
        with tempfile.TemporaryDirectory() as directory:
            manifest_path = os.path.join(directory, "manifest.json")
            media_path = os.path.join(directory, "render.mp4")
            with open(media_path, "wb") as handle:
                handle.write(b"video")
            write_broll_report(manifest_path, engine, "daily_shorts")
            with patch("media.ffmpeg_utils.verify_media_output", return_value=8.0), patch(
                "media.visual_qa.analyze_rendered_video",
                return_value={"status": "ok", "sample_count": 5, "warning_count": 0, "warnings": []},
            ), patch(
                "media.visual_qa.audit_rendered_scene_relevance",
                return_value={
                    "status": "warning", "attempted": 2, "accepted": 1,
                    "rejected": 1, "unavailable": 0,
                    "scenes": [{"status": "accepted"}, {"status": "rejected"}],
                },
            ):
                report = attach_output_validation(manifest_path, {"short": media_path})

        summary = report["visual_quality_summary"]
        self.assertEqual(summary["status"], "warning")
        self.assertEqual(summary["scene_rejected_count"], 1)
        self.assertEqual(summary["warning_output_count"], 1)
        self.assertEqual(summary["outputs"]["short"]["frame_status"], "ok")
        self.assertEqual(summary["outputs"]["short"]["scene_status"], "warning")
        self.assertEqual(report["output_validation"]["short"]["status"], "passed")

    def test_output_validation_fails_closed_when_render_file_is_missing(self):
        engine = FakeBrollEngine()
        with tempfile.TemporaryDirectory() as directory:
            manifest_path = os.path.join(directory, "manifest.json")
            write_broll_report(manifest_path, engine, "daily")
            with self.assertRaises(RuntimeError):
                attach_output_validation(
                    manifest_path, {"main": os.path.join(directory, "missing.mp4")}
                )

    def test_write_manifest_and_attribution_use_shared_schema(self):
        engine = FakeBrollEngine()
        engine.sources = [{
            "provider": "Pixabay",
            "asset_id": "abc",
            "title": "Bitcoin mining",
            "creator": "Creator",
            "source_url": "https://pixabay.com/videos/example/",
        }]
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "manifest.json")
            report = write_broll_report(path, engine, "tutorial")
            with open(path, "r", encoding="utf-8") as handle:
                saved = json.load(handle)
        self.assertEqual(saved, report)
        attribution = format_broll_attribution(engine.sources)
        self.assertIn("Bitcoin mining", attribution)
        self.assertIn("https://pixabay.com/videos/example/", attribution)
        self.assertIn("Creator", attribution)


class RenderedVisualQATests(unittest.TestCase):
    @staticmethod
    def _solid_frame(red, green, blue, width=2, height=2):
        return bytes([red, green, blue] * width * height)

    def test_frame_analyzer_detects_black_and_stalled_frames(self):
        black = self._solid_frame(0, 0, 0)
        bright = self._solid_frame(180, 180, 180)
        result = analyze_frame_samples(black + bright, width=2, height=2)
        stalled = analyze_frame_samples(bright + bright + bright + bright, width=2, height=2)
        self.assertEqual(result["black_frame_count"], 1)
        self.assertIn("dark_frames_detected", [item["code"] for item in result["warnings"]])
        self.assertEqual(stalled["near_duplicate_pair_count"], 3)
        self.assertIn("high_near_duplicate_ratio", [item["code"] for item in stalled["observations"]])
        self.assertNotIn("visual_stall_suspected", [item["code"] for item in stalled["warnings"]])

    def test_frame_analyzer_accepts_varied_non_black_scenes(self):
        frames = b"".join(
            self._solid_frame(value, value // 2, 255 - value)
            for value in (30, 80, 130, 180, 220)
        )
        result = analyze_frame_samples(frames, width=2, height=2)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["sample_count"], 5)
        self.assertEqual(result["warning_count"], 0)

    def test_frame_analyzer_reports_longest_consecutive_still_run(self):
        bright = self._solid_frame(180, 180, 180)
        result = analyze_frame_samples(
            bright + bright + bright + bright + bright, width=2, height=2
        )
        self.assertEqual(result["longest_still_run_samples"], 4)

    def test_visual_qa_profiles_keep_short_and_main_sampling_distinct(self):
        self.assertLess(
            profile_for_output("daily_shorts", "short")["sample_interval_seconds"],
            profile_for_output("daily_main", "main")["sample_interval_seconds"],
        )

    def test_main_visual_qa_profile_has_enough_samples_for_long_episodes(self):
        self.assertEqual(profile_for_output("daily_main", "main")["max_samples"], 600)

    def test_still_warning_threshold_respects_actual_sampling_resolution(self):
        profile = profile_for_output("daily_main", "main")
        self.assertEqual(_still_run_warning_threshold(profile, 6.0), 18.0)
        self.assertEqual(_still_run_warning_threshold(profile, 30.0), 90.0)

    def test_sparse_long_video_sampling_is_reported_as_warning_without_freeze(self):
        from types import SimpleNamespace
        from media.visual_qa import analyze_rendered_video
        from media.visual_qa import FRAME_BYTES

        frames = b"".join(bytes([value]) * FRAME_BYTES for value in (20, 70, 120, 170))
        with tempfile.TemporaryDirectory() as directory:
            video_path = os.path.join(directory, "long-moving.mp4")
            with open(video_path, "wb") as handle:
                handle.write(b"placeholder")
            with patch("media.visual_qa.subprocess.run", return_value=SimpleNamespace(stdout=frames)):
                result = analyze_rendered_video(
                    video_path, 3600.0, pipeline="daily_main", label="main"
                )
        self.assertTrue(result["sampling_resolution_limited"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["warning_count"], 0)
        self.assertIn(
            "sampling_resolution_limited",
            [item["code"] for item in result["observations"]],
        )

    def test_long_video_qa_reports_sampling_resolution_and_scaled_still_threshold(self):
        from types import SimpleNamespace
        from media.visual_qa import analyze_rendered_video

        from media.visual_qa import FRAME_BYTES
        bright = bytes([180, 180, 180]) * (FRAME_BYTES // 3)
        with tempfile.TemporaryDirectory() as directory:
            video_path = os.path.join(directory, "long.mp4")
            with open(video_path, "wb") as handle:
                handle.write(b"placeholder")
            with patch("media.visual_qa.subprocess.run", return_value=SimpleNamespace(
                stdout=bright * 5
            )):
                result = analyze_rendered_video(
                    video_path, 3600.0, pipeline="daily_main", label="main"
                )
        self.assertEqual(result["sample_interval_seconds"], 6.0)
        self.assertTrue(result["sampling_resolution_limited"])
        self.assertEqual(result["still_run_detection_limit_seconds"], 18.0)
        self.assertIn(
            "long_still_run_suspected",
            [item["code"] for item in result["warnings"]],
        )

    def test_ffmpeg_sampler_reads_a_real_rendered_video_when_available(self):
        import shutil
        import subprocess
        from media.visual_qa import analyze_rendered_video

        if not shutil.which("ffmpeg"):
            self.skipTest("FFmpeg is not installed")
        with tempfile.TemporaryDirectory() as directory:
            video_path = os.path.join(directory, "sample.mp4")
            subprocess.run(
                [
                    "ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=160x90:rate=10:duration=4",
                    "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", video_path,
                ],
                check=True, capture_output=True, timeout=30,
            )
            result = analyze_rendered_video(
                video_path, 4.0, pipeline="daily_shorts", label="short"
            )
            self.assertNotEqual(result["status"], "skipped")
            self.assertGreater(result["sample_count"], 0)

            still_path = os.path.join(directory, "still.mp4")
            subprocess.run(
                [
                    "ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "color=c=0x303030:size=160x90:rate=10:duration=8",
                    "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", still_path,
                ],
                check=True, capture_output=True, timeout=30,
            )
            still_result = analyze_rendered_video(
                still_path, 8.0, pipeline="daily_shorts", label="short"
            )
            self.assertIn(
                "long_still_run_suspected",
                [item["code"] for item in still_result["warnings"]],
            )

    def test_rendered_scene_relevance_audits_final_frames_against_scene_queries(self):
        from media.visual_qa import audit_rendered_scene_relevance

        timeline = [
            {"segment": 1, "start_seconds": 0, "end_seconds": 4,
             "source": "Pixabay", "query": "bitcoin mining facility"},
            {"segment": 2, "start_seconds": 4, "end_seconds": 8,
             "source": "native_fallback", "query": "native chart"},
            {"segment": 3, "start_seconds": 8, "end_seconds": 12,
             "source": "Pixabay", "query": "ethereum validator nodes"},
        ]
        with patch("media.visual_qa.subprocess.run"), patch(
            "media.broll_visual_relevance.score_image_relevance",
            side_effect=[
                {"available": True, "accepted": True, "score": 0.31},
                {"available": True, "accepted": True, "score": 0.30},
                {"available": True, "accepted": True, "score": 0.29},
                {"available": True, "accepted": False, "score": 0.12},
                {"available": True, "accepted": False, "score": 0.13},
                {"available": True, "accepted": False, "score": 0.11},
            ],
        ) as score:
            result = audit_rendered_scene_relevance("final.mp4", timeline)
        self.assertEqual(score.call_count, 6)
        self.assertEqual(result["attempted"], 2)
        self.assertEqual(result["accepted"], 1)
        self.assertEqual(result["rejected"], 1)
        self.assertEqual(result["status"], "warning")
        self.assertEqual(result["scenes"][1]["query"], "ethereum validator nodes")

    def test_rendered_scene_relevance_samples_inside_broll_before_native_tail(self):
        from media.visual_qa import audit_rendered_scene_relevance

        timeline = [{
            "segment": 7, "start_seconds": 20, "end_seconds": 30,
            "duration_seconds": 10, "pixabay_seconds": 2,
            "native_fallback_seconds": 8, "source": "Pixabay",
            "query": "bitcoin mining facility",
        }]
        with patch("media.visual_qa.subprocess.run") as extract, patch(
            "media.broll_visual_relevance.score_image_relevance",
            return_value={"available": True, "accepted": True, "score": 0.3},
        ):
            result = audit_rendered_scene_relevance("final.mp4", timeline)
        sampled_times = [
            call.args[0][call.args[0].index("-ss") + 1]
            for call in extract.call_args_list
        ]
        self.assertEqual(sampled_times, ["20.400", "21.000", "21.600"])
        self.assertEqual(len(extract.call_args_list), 3)
        self.assertEqual(result["scenes"][0]["broll_start_seconds"], 20.0)
        self.assertEqual(result["scenes"][0]["broll_end_seconds"], 22.0)
        self.assertEqual(result["scenes"][0]["timestamp_seconds"], 21.0)

    def test_story_playback_seconds_keeps_rendered_relevance_sample_inside_pixabay_lead(self):
        from media.visual_qa import audit_rendered_scene_relevance

        timeline = normalize_visual_timeline([{
            "segment": 8, "start_seconds": 100, "end_seconds": 120,
            "duration_seconds": 20, "source": "Pixabay",
            "playback_seconds": 4.2, "query": "quantum computer cryptography lab",
        }])
        with patch("media.visual_qa.subprocess.run") as extract, patch(
            "media.broll_visual_relevance.score_image_relevance",
            return_value={"available": True, "accepted": True, "score": 0.3},
        ):
            result = audit_rendered_scene_relevance("final.mp4", timeline)
        sampled_times = [
            call.args[0][call.args[0].index("-ss") + 1]
            for call in extract.call_args_list
        ]
        self.assertEqual(sampled_times, ["100.840", "102.100", "103.360"])
        self.assertEqual(result["scenes"][0]["broll_end_seconds"], 104.2)


    def test_rendered_scene_relevance_model_exception_is_recorded_as_unavailable(self):
        from media.visual_qa import audit_rendered_scene_relevance

        timeline = [{
            "segment": 9, "start_seconds": 0, "end_seconds": 4,
            "source": "Pixabay", "query": "bitcoin mining facility",
        }]
        with patch("media.visual_qa.subprocess.run"), patch(
            "media.broll_visual_relevance.score_image_relevance",
            side_effect=RuntimeError("model weights unavailable"),
        ):
            result = audit_rendered_scene_relevance("final.mp4", timeline)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["unavailable"], 1)
        self.assertEqual(result["scenes"][0]["status"], "unavailable")
        self.assertIn("RuntimeError", result["scenes"][0]["reason"])
        self.assertIn("model weights unavailable", result["scenes"][0]["error"])

    def test_rendered_scene_relevance_skips_pixabay_label_without_actual_broll_seconds(self):
        from media.visual_qa import audit_rendered_scene_relevance

        result = audit_rendered_scene_relevance("final.mp4", [{
            "segment": 8, "start_seconds": 0, "end_seconds": 10,
            "pixabay_seconds": 0, "source": "Pixabay",
            "query": "ethereum validator nodes",
        }])
        self.assertEqual(result["status"], "not_applicable")
        self.assertEqual(result["attempted"], 0)

    def test_output_validation_attaches_non_blocking_frame_diagnostics(self):
        from media.visual_qa import analyze_rendered_video

        with tempfile.TemporaryDirectory() as directory:
            manifest_path = os.path.join(directory, "manifest.json")
            media_path = os.path.join(directory, "render.mp4")
            with open(media_path, "wb") as handle:
                handle.write(b"video")
            write_broll_report(manifest_path, FakeBrollEngine(), "daily_shorts")
            with patch("media.ffmpeg_utils.verify_media_output", return_value=12.0), patch(
                "media.visual_qa.analyze_rendered_video",
                return_value={"status": "warning", "sample_count": 8, "warning_count": 1,
                              "warnings": [{"code": "visual_stall_suspected"}]},
            ) as analyze:
                report = attach_output_validation(
                    manifest_path, {"short": {"path": media_path, "expected_duration": 12}}
                )
            analyze.assert_called_once()
            qa = report["output_validation"]["short"]["rendered_visual_qa"]
            self.assertEqual(qa["status"], "warning")
            self.assertEqual(report["output_validation"]["short"]["status"], "passed")




class BrollQueryPolicyIntegrationTests(unittest.TestCase):
    def test_shared_policy_passes_expanded_scene_queries_to_video_engine(self):
        class CaptureEngine(FakeBrollEngine):
            def __init__(self):
                super().__init__()
                self.queries = None

            def fetch_pixabay_broll_reel(self, keywords, *args, **kwargs):
                self.queries = keywords
                return "assets/reel.mp4"

        engine = CaptureEngine()
        with patch("media.broll_policy.os.path.isfile", return_value=True), patch(
            "media.broll_policy.os.path.getsize", return_value=1024
        ):
            result = fetch_broll_reel(
                engine,
                "crypto fear and greed index history chart extreme fear 19",
                12,
                "horizontal",
            )
        self.assertEqual(result, "assets/reel.mp4")
        self.assertIn("trader emotion", engine.queries)
        self.assertIn("financial market chart", engine.queries)
        self.assertLessEqual(len(engine.queries), 6)

    def test_shared_policy_passes_same_query_plan_to_image_fallback(self):
        class CaptureImageEngine(FakeBrollEngine):
            def __init__(self):
                super().__init__()
                self.image_queries = None

            def fetch_pixabay_broll_reel(self, *args, **kwargs):
                return None

            def fetch_pixabay_image_reel(self, keywords, *args, **kwargs):
                self.image_queries = keywords
                return "assets/fallback.mp4"

        engine = CaptureImageEngine()
        with patch("media.broll_policy.os.path.isfile", return_value=True), patch(
            "media.broll_policy.os.path.getsize", return_value=1024
        ):
            result = fetch_broll_reel(
                engine,
                "disciplined asset allocation strategic trading rule checklist",
                8,
                "horizontal",
            )
        self.assertEqual(result, "assets/fallback.mp4")
        self.assertIn("investment portfolio", engine.image_queries)
        self.assertIn("financial planning", engine.image_queries)


if __name__ == "__main__":
    unittest.main()
