"""Offline tests for shared production orchestration and TTS batching."""

import json
import os
import tempfile
import unittest

from media.tts import synthesize_segments
from media.subtitles import highlight_ass_keywords
from scripts.orchestrator import (
    ProductionOrchestrator,
    normalize_pipeline_name,
    require_publish_ready,
    update_production_qa_report,
    _content_integrity_summary,
    _upsert_stage,
)



# 嚴格審查鐵則（Mo 2026-12-22 12:28）：publish_ready 必須附逐幕
# 證據清單（整片看完聽完），乾淨 fixture 也要帶，缺了就擋。
STRICT_REVIEW_EVIDENCE = {
    "schema_version": 1, "reviewer": "test",
    "review_method": "full_watch_listen",
    "watched_entire_video": True, "listened_entire_video": True,
    "scenes": [{"scene": 1, "time": "00:00-00:10", "claim": "開場宣稱",
                "actual_visual": "畫面與宣稱一致",
                "screenshot_evidence": "evidence/scene01.png",
                "passed": True}],
}

class ProductionOrchestratorTests(unittest.TestCase):
    def test_pipeline_names_are_normalized_across_programme_outputs(self):
        self.assertEqual(normalize_pipeline_name("daily_main"), "daily")
        self.assertEqual(normalize_pipeline_name("minimal_story_main"), "story")
        self.assertEqual(normalize_pipeline_name("special_topic"), "coin_special")
        self.assertEqual(normalize_pipeline_name("tutorial_short"), "tutorial")

    def test_manifest_reports_merge_outputs_and_keeps_visual_warnings_advisory(self):
        with tempfile.TemporaryDirectory() as directory:
            report_path = os.path.join(directory, "production_qa_report.json")
            integrity_path = os.path.join(directory, "content_integrity_report.json")
            with open(integrity_path, "w", encoding="utf-8") as handle:
                json.dump({"pipeline": "daily", "source": {"source_chars": 800},
                           "stages": {"spoken_chars": 600}, "slides": [{}, {}]}, handle)
            first = {
                "pipeline": "daily_main",
                "strict_review_evidence": STRICT_REVIEW_EVIDENCE,
                "output_validation": {"main": {"status": "passed", "duration_seconds": 90.0, "visual_quality_summary": {"status": "warning"}}},
                "visual_timeline_summary": {"warning_count": 1, "quality": {"status": "warning"}},
                "subtitle_timeline_summary": {"warning_count": 2},
                "visual_quality_summary": {"status": "warning"},
            }
            first_path = os.path.join(directory, "main_manifest.json")
            with open(first_path, "w", encoding="utf-8") as handle:
                json.dump(first, handle)
            orchestrator = ProductionOrchestrator("daily", report_path=report_path)
            orchestrator.record_stage("render", "passed", {"main": True})
            result = orchestrator.ingest_manifest(first_path, integrity_path=integrity_path)
            self.assertEqual(result["technical_status"], "passed")
            self.assertTrue(result["publish_ready"])
            self.assertEqual(result["advisory_warning_count"], 4)
            self.assertEqual(result["main_visual_publish_blockers"], [])
            require_publish_ready(report_path, pipeline="daily")
            self.assertEqual(result["content_integrity"]["slide_count"], 2)
            self.assertEqual(result["content_integrity"]["source"]["source_chars"], 800)
            self.assertIn("render", [stage["name"] for stage in result["stages"]])

            second = {
                "pipeline": "daily_shorts",
                "output_validation": {"short": {"status": "passed", "duration_seconds": 42.0}},
                "visual_timeline_summary": {"warning_count": 0},
                "subtitle_timeline_summary": {"warning_count": 0},
                "visual_quality_summary": {"status": "ok"},
            }
            second_path = os.path.join(directory, "short_manifest.json")
            with open(second_path, "w", encoding="utf-8") as handle:
                json.dump(second, handle)
            merged = update_production_qa_report(
                second_path, output_path=report_path, integrity_path=integrity_path
            )
            self.assertIn("main", merged["outputs"])
            self.assertIn("short", merged["outputs"])

    def test_content_integrity_measures_slide_dialogue_coverage(self):
        result = _content_integrity_summary({
            "pipeline": "daily",
            "source": {"news_count": 5},
            "stages": {"spoken_chars": 1000},
            "slides": [{"spoken_chars": 450}, {"spoken_chars": 350}],
        })
        self.assertEqual(result["slide_spoken_chars"], 800)
        self.assertEqual(result["unassigned_spoken_chars"], 200)
        self.assertEqual(result["slide_dialogue_coverage_ratio"], 0.8)
        self.assertEqual(result["status"], "warning")

    def test_stage_ledger_upsert_is_idempotent_and_updates_status(self):
        stages = _upsert_stage([], "render", "passed", {"duration": 10})
        stages = _upsert_stage(stages, "render", "failed", {"reason": "bad mux"})
        self.assertEqual(len(stages), 1)
        self.assertEqual(stages[0]["status"], "failed")
        self.assertEqual(stages[0]["details"]["reason"], "bad mux")

    def test_content_coverage_warning_does_not_block_valid_main_mp4(self):
        with tempfile.TemporaryDirectory() as directory:
            report_path = os.path.join(directory, "qa.json")
            manifest_path = os.path.join(directory, "manifest.json")
            integrity_path = os.path.join(directory, "integrity.json")
            with open(manifest_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "pipeline": "daily_main",
                    "strict_review_evidence": STRICT_REVIEW_EVIDENCE,
                    "output_validation": {"main": {"status": "passed", "duration_seconds": 90}},
                    "visual_timeline_summary": {"segment_count": 3, "quality": {"status": "ok", "warning_count": 0}},
                    "subtitle_timeline_summary": {"event_count": 8, "coverage_ratio": 1.0, "status": "ok", "warning_count": 0},
                    "visual_quality_summary": {"status": "ok"},
                }, handle)
            with open(integrity_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "pipeline": "daily_main",
                    "source": {"news_count": 4},
                    "stages": {"spoken_chars": 1000},
                    "slides": [{"spoken_chars": 600}],
                }, handle)
            report = update_production_qa_report(
                manifest_path, output_path=report_path, integrity_path=integrity_path
            )
            self.assertTrue(report["publish_ready"])
            self.assertEqual(report["content_integrity"]["status"], "warning")
            self.assertIn("content_integrity", [stage["name"] for stage in report["stages"]])
            require_publish_ready(report_path, pipeline="daily")

    def test_av_alignment_warning_remains_visible_as_advisory_when_visual_frame_checks_are_clean(self):
        with tempfile.TemporaryDirectory() as directory:
            report_path = os.path.join(directory, "qa.json")
            manifest_path = os.path.join(directory, "manifest.json")
            with open(manifest_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "pipeline": "daily_main",
                    "strict_review_evidence": STRICT_REVIEW_EVIDENCE,
                    "output_validation": {"main": {"status": "passed", "visual_quality_summary": {"status": "ok"}}},
                    "narration_visual_alignment": {
                        "status": "warning",
                        "narration_segment_count": 2,
                        "mapped_segment_count": 1,
                        "visual_coverage_ratio": 0.5,
                        "subtitle_coverage_ratio": 1.0,
                        "warning_count": 1,
                        "warnings": [{
                            "code": "narration_without_visual_coverage",
                            "segment": 2,
                            "coverage_ratio": 0.0,
                            "message": "第二句沒有對應畫面",
                        }],
                    },
                }, handle)
            report = update_production_qa_report(
                manifest_path, output_path=report_path,
                integrity_path=os.path.join(directory, "missing-integrity.json"),
            )
            self.assertTrue(report["publish_ready"])
            self.assertEqual(report["technical_status"], "passed")
            self.assertIn("narration_visual_subtitle_alignment",
                          [stage["name"] for stage in report["stages"]])
            self.assertEqual(report["advisory_warning_count"], 1)
            self.assertEqual(report["warnings"][0]["code"],
                             "narration_without_visual_coverage")
            require_publish_ready(report_path, pipeline="daily")

    def test_daily_publish_gate_blocks_sustained_layout_repetition(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "qa.json")
            report = {
                "pipeline": "daily",
                "technical_status": "passed",
                "publish_ready": True,
                "strict_review_evidence": STRICT_REVIEW_EVIDENCE,
                "outputs": {"main": {
                    "status": "passed",
                    "production_quality_audit": {
                        "status": "warning",
                        "dimensions": {
                            "visual_layout_diversity": {"status": "warning"}
                        }
                    }
                }},
                "main_visual_publish_blockers": [],
            }
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(report, handle)
            with self.assertRaisesRegex(RuntimeError, "visual_dimension_visual_layout_diversity"):
                require_publish_ready(path, pipeline="daily")

    def test_publish_gate_blocks_layout_repetition_but_keeps_asset_and_clip_warnings_advisory(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "qa.json")
            report = {
                "pipeline": "story",
                "technical_status": "passed",
                "strict_review_evidence": STRICT_REVIEW_EVIDENCE,
                "outputs": {"main": {
                    "status": "passed",
                    "visual_quality_summary": {"status": "warning", "scene_rejected_count": 2},
                    "production_quality_audit": {
                        "dimensions": {
                            "visual_asset_diversity": {"status": "warning", "reuse_ratio": 0.9},
                            "visual_layout_diversity": {"status": "warning", "unique_layout_count": 1},
                            "rendered_scene_relevance": {"status": "warning", "rejected": 2},
                        }
                    },
                }},
            }
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(report, handle)
            with self.assertRaisesRegex(RuntimeError, "visual_dimension_visual_layout_diversity"):
                require_publish_ready(path, pipeline="story")

            # Asset reuse and CLIP rejection remain advisory; only measured
            # layout repetition is a publication blocker for Mini Story.
            report["outputs"]["main"]["production_quality_audit"]["dimensions"].pop(
                "visual_layout_diversity"
            )
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(report, handle)
            require_publish_ready(path, pipeline="story")

    def test_publish_gate_still_blocks_persistent_black_frames(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "qa.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({
                    "pipeline": "story",
                    "technical_status": "passed",
                    "strict_review_evidence": STRICT_REVIEW_EVIDENCE,
                    "outputs": {"main": {
                        "status": "passed",
                        "rendered_visual_qa": {
                            "status": "warning",
                            "warnings": [{
                                "code": "dark_frames_detected",
                                "count": 3,
                                "message": "persistent black frames",
                            }],
                        },
                    }},
                }, handle)
            with self.assertRaisesRegex(RuntimeError, "editorial visual-quality gate"):
                require_publish_ready(path, pipeline="story")

    def test_daily_publish_gate_still_blocks_persistent_black_frames(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "qa.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({
                    "pipeline": "daily",
                    "technical_status": "passed",
                    "strict_review_evidence": STRICT_REVIEW_EVIDENCE,
                    "outputs": {"main": {
                        "status": "passed",
                        "visual_quality_summary": {"status": "warning"},
                        "rendered_visual_qa": {
                            "status": "warning",
                            "warnings": [{
                                "code": "dark_frames_detected",
                                "count": 3,
                                "message": "persistent black frames",
                            }],
                        },
                        "production_quality_audit": {
                            "dimensions": {
                                "rendered_visual_integrity": {
                                    "status": "warning",
                                    "frame_warning_count": 1,
                                },
                            },
                        },
                    }},
                }, handle)
            with self.assertRaisesRegex(RuntimeError, "editorial visual-quality gate"):
                require_publish_ready(path, pipeline="daily")

    def test_publish_gate_rejects_missing_or_failed_main_video(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "qa.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"pipeline": "story", "technical_status": "incomplete",
                           "outputs": {"main": {"status": "failed"}}}, handle)
            with self.assertRaisesRegex(RuntimeError, "Publishing blocked"):
                require_publish_ready(path, pipeline="story")
            with self.assertRaisesRegex(RuntimeError, "another programme"):
                require_publish_ready(path, pipeline="daily")


class SharedTTSBatchTests(unittest.TestCase):
    def test_synthesis_results_are_sorted_and_durations_are_validated(self):
        items = [2, 0, 1]
        result = synthesize_segments(
            items, lambda index: (index, "seg_" + str(index) + ".mp3", "spoken", index + 1.0),
            max_workers=3, context="test",
        )
        self.assertEqual([item[0] for item in result], [0, 1, 2])

    def test_synthesis_rejects_duplicate_indexes_and_non_positive_duration(self):
        with self.assertRaisesRegex(RuntimeError, "duplicate segment indexes"):
            synthesize_segments([0, 1], lambda _index: (0, "same.mp3", "spoken", 1.0))
        with self.assertRaisesRegex(RuntimeError, "invalid duration"):
            synthesize_segments([0], lambda index: (index, "empty.mp3", "spoken", 0.0))

    def test_empty_synthesis_batch_is_a_valid_noop(self):
        self.assertEqual(synthesize_segments([], lambda item: item), [])

    def test_ass_highlighting_preserves_numeric_matches_without_backreferences(self):
        import re
        rendered = highlight_ass_keywords("1 BTC 2.5%", re.compile(r"\b1\b|\b2\.5%"))
        self.assertIn("}1{", rendered)
        self.assertIn("}2.5%{", rendered)
        self.assertNotIn("\\1", rendered)

    def test_all_ass_subtitle_paths_use_the_shared_highlighter(self):
        from pathlib import Path
        # 每日主片與每日 Shorts（Render and Upload Podcast）已移除局部關鍵字變色，維持統一字幕顏色；
        # 廣播教學與專題仍保留共用安全高亮器而不手寫裸反斜線替換。
        for path in ("media/main_renderer.py", "media/short_renderer.py"):
            source = Path(path).read_text(encoding="utf-8")
            self.assertNotIn("highlight_ass_keywords(", source, path)
        for path in ("media/broadcast_subtitles.py", "build_special_topic.py"):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("highlight_ass_keywords(", source, path)


if __name__ == "__main__":
    unittest.main()