import unittest

from media.production_quality_audit import audit_production_quality


class ProductionQualityAuditTests(unittest.TestCase):
    def _manifest(self):
        return {
            "pipeline": "story",
            "visual_timeline": [{
                "segment": 1, "start_seconds": 0.0, "end_seconds": 5.0,
                "duration_seconds": 5.0, "title": "比特幣挖礦",
                "slide_text": "比特幣挖礦 算力 電力成本",
            }],
            "subtitle_timeline": [{
                "segment": 1, "start_seconds": 0.0, "end_seconds": 5.0,
                "text": "比特幣挖礦需要算力與電力成本",
            }],
            "extra": {
                "narration_segments": [{
                    "segment": 1, "start_seconds": 0.0, "end_seconds": 5.0,
                    "speaker": "男", "text": "比特幣挖礦需要算力與電力成本",
                }],
            },
        }

    def _output(self):
        return {
            "status": "passed", "duration_seconds": 5.0,
            "rendered_visual_qa": {"status": "ok", "warning_count": 0, "warnings": []},
            "rendered_scene_relevance_qa": {
                "status": "ok", "attempted": 1, "accepted": 1,
                "rejected": 0, "unavailable": 0,
            },
        }

    def test_daily_and_mini_story_have_explicit_qa_profiles_without_threshold_drift(self):
        from media.production_profiles import resolve_production_qa_profile
        daily = resolve_production_qa_profile("daily_main")
        story = resolve_production_qa_profile("minimal_story")
        self.assertEqual(daily["name"], "daily")
        self.assertEqual(story["name"], "minimal_story")
        expected = {
            "subtitle_text_threshold": 0.80,
            "slide_relevance_threshold": 0.05,
            "timing_tolerance": 0.50,
            "broll_min_coverage_ratio": 0.30,
        }
        self.assertEqual(daily["thresholds"], expected)
        self.assertEqual(story["thresholds"], expected)
        self.assertEqual(daily["warning_policy"], "advisory")
        self.assertEqual(story["missing_evidence_policy"], "report_as_partial")

    def test_quality_audit_records_selected_profile_and_honors_explicit_overrides(self):
        manifest = self._manifest()
        manifest["pipeline"] = "daily_main"
        result = audit_production_quality(
            manifest, self._output(), subtitle_text_threshold=0.72,
            slide_relevance_threshold=0.11, timing_tolerance=0.8,
            enable_asr=False,
        )
        self.assertEqual(result["qa_profile"], "daily")
        self.assertEqual(result["qa_thresholds"], {
            "subtitle_text_threshold": 0.72,
            "slide_relevance_threshold": 0.11,
            "timing_tolerance": 0.8,
            "broll_min_coverage_ratio": 0.30,
        })
        self.assertEqual(result["qa_policy"]["warning_policy"], "advisory")

    def test_successful_mp4_also_gets_all_dimension_quality_audit(self):
        result = audit_production_quality(self._manifest(), self._output())
        self.assertEqual(result["status"], "partial")
        dimensions = result["dimensions"]
        self.assertEqual(dimensions["final_audio_asr"]["status"], "not_checked")
        self.assertEqual(dimensions["video_timeline"]["status"], "passed")
        self.assertEqual(dimensions["narration_timing_alignment"]["status"], "passed")
        self.assertEqual(dimensions["narration_subtitle_content"]["status"], "passed")
        self.assertEqual(dimensions["narration_slide_content"]["status"], "passed")
        self.assertEqual(dimensions["rendered_visual_integrity"]["status"], "passed")
        self.assertEqual(dimensions["rendered_scene_relevance"]["status"], "passed")

    def test_subtitle_text_mismatch_is_detected_even_when_mp4_passes(self):
        manifest = self._manifest()
        manifest["subtitle_timeline"][0]["text"] = "以太坊智慧合約與去中心化金融"
        result = audit_production_quality(manifest, self._output())
        self.assertEqual(result["technical_mp4_status"], "passed")
        self.assertEqual(result["status"], "warning")
        self.assertIn("subtitle_text_mismatch", {item["code"] for item in result["findings"]})

    def test_visual_timeline_past_actual_video_end_is_reported(self):
        manifest = self._manifest()
        manifest["visual_timeline"][0]["end_seconds"] = 7.0
        result = audit_production_quality(manifest, self._output())
        self.assertIn("visual_timeline_outside_video", {item["code"] for item in result["findings"]})

    def test_missing_evidence_is_partial_not_a_false_pass(self):
        result = audit_production_quality(
            {"visual_timeline": []},
            {"status": "passed", "duration_seconds": 5.0},
        )
        self.assertEqual(result["status"], "partial")
        self.assertIn("narration_timing_alignment", result["not_checked_dimensions"])
        self.assertIn("narration_slide_content", result["not_checked_dimensions"])
        self.assertIn("final_audio_asr", result["not_checked_dimensions"])

    def test_slide_text_with_no_relation_to_speech_is_flagged(self):
        manifest = self._manifest()
        manifest["visual_timeline"][0]["slide_text"] = "日本料理 烹飪 食譜"
        manifest["visual_timeline"][0]["title"] = "日本料理"
        result = audit_production_quality(manifest, self._output())
        self.assertIn("slide_content_low_overlap", {item["code"] for item in result["findings"]})

    def test_internal_visual_and_subtitle_timeline_defects_are_surfaced(self):
        manifest = self._manifest()
        manifest["visual_timeline"] = [
            {"segment": 1, "start_seconds": 0.0, "end_seconds": 2.0, "duration_seconds": 2.0},
            {"segment": 2, "start_seconds": 2.8, "end_seconds": 5.0, "duration_seconds": 2.2},
        ]
        manifest["subtitle_timeline"] = [
            {"segment": 1, "start_seconds": 0.0, "end_seconds": 2.0, "text": "比特幣挖礦需要算力"},
            {"segment": 2, "start_seconds": 1.6, "end_seconds": 5.0, "text": "需要電力成本"},
        ]
        manifest["extra"]["narration_segments"] = [
            {"segment": 1, "start_seconds": 0.0, "end_seconds": 5.0, "text": "比特幣挖礦需要算力與電力成本"}
        ]
        result = audit_production_quality(manifest, self._output(), enable_asr=False)
        dimensions = result["dimensions"]
        self.assertEqual(dimensions["visual_timeline_integrity"]["status"], "warning")
        self.assertIn("timeline_gap", {item["code"] for item in dimensions["visual_timeline_integrity"]["warnings"]})
        self.assertEqual(dimensions["subtitle_timeline_integrity"]["status"], "warning")
        self.assertIn("subtitle_overlap", {item["code"] for item in dimensions["subtitle_timeline_integrity"]["warnings"]})
        self.assertEqual(result["status"], "warning")

    def test_repetitive_slide_layouts_are_reported_as_a_quality_dimension(self):
        manifest = self._manifest()
        manifest["visual_timeline"] = [
            {
                "segment": index, "start_seconds": float(index - 1),
                "end_seconds": float(index), "duration_seconds": 1.0,
                "layout": "impact_quote", "layout_type": "quote_impact",
                "title": "市場分析", "slide_text": "比特幣市場分析",
            }
            for index in range(1, 7)
        ]
        result = audit_production_quality(manifest, self._output(), enable_asr=False)
        dimension = result["dimensions"]["visual_layout_diversity"]
        self.assertEqual(dimension["status"], "warning")
        self.assertEqual(dimension["unique_layout_count"], 1)
        self.assertIn("visual_layout_repetition", {item["code"] for item in result["findings"]})

    def test_repetitive_layout_is_a_publish_blocker_for_daily_and_mini_story(self):
        from scripts.orchestrator import _main_visual_publish_blockers

        main = {
            "production_quality_audit": {
                "dimensions": {
                    "visual_layout_diversity": {
                        "status": "warning",
                        "unique_layout_count": 1,
                        "adjacent_repeat_ratio": 1.0,
                    }
                }
            }
        }
        for pipeline in ("daily", "story"):
            with self.subTest(pipeline=pipeline):
                blockers = _main_visual_publish_blockers(main, pipeline=pipeline)
                self.assertIn("visual_dimension_visual_layout_diversity", {
                    item["code"] for item in blockers
                })

    def test_three_distinct_slide_layouts_pass_layout_diversity_check(self):
        manifest = self._manifest()
        layouts = ["quote_impact", "metric_cards", "timeline_visual",
                   "quote_impact", "bar_comparison", "news_highlight"]
        manifest["visual_timeline"] = [
            {
                "segment": index, "start_seconds": float(index - 1),
                "end_seconds": float(index), "duration_seconds": 1.0,
                "layout": layout, "layout_type": layout,
                "title": "市場分析", "slide_text": "比特幣市場分析",
            }
            for index, layout in enumerate(layouts, 1)
        ]
        result = audit_production_quality(manifest, self._output(), enable_asr=False)
        self.assertEqual(result["dimensions"]["visual_layout_diversity"]["status"], "passed")

    def test_dominant_camera_motion_and_transition_are_reported(self):
        manifest = self._manifest()
        manifest["visual_timeline"] = [
            {
                "segment": index, "start_seconds": float(index - 1),
                "end_seconds": float(index), "duration_seconds": 1.0,
                "motion": "slow_zoom_in", "transition": "fade",
                "title": "市場分析", "slide_text": "比特幣市場分析",
            }
            for index in range(1, 7)
        ]
        manifest["extra"]["narration_segments"] = [
            {"segment": 1, "start_seconds": 0.0, "end_seconds": 5.0, "text": "比特幣市場分析"}
        ]
        result = audit_production_quality(manifest, self._output(), enable_asr=False)
        dimension = result["dimensions"]["visual_motion_diversity"]
        self.assertEqual(dimension["status"], "warning")
        self.assertIn("visual_motion_repetition", {item["code"] for item in dimension["warnings"]})
        self.assertIn("visual_transition_repetition", {item["code"] for item in dimension["warnings"]})
        self.assertIn("visual_motion_repetition", {item["code"] for item in result["findings"]})

    def test_incomplete_motion_and_transition_metadata_is_audited(self):
        manifest = self._manifest()
        manifest["visual_timeline"][0]["motion"] = "pan_left"
        manifest["visual_timeline"][0]["transition"] = "wipe"
        manifest["visual_timeline"].append({
            "segment": 2, "start_seconds": 5.0, "end_seconds": 10.0,
            "duration_seconds": 5.0, "motion": "parallax",
            "title": "延伸分析", "slide_text": "比特幣挖礦與能源",
        })
        result = audit_production_quality(manifest, self._output(), enable_asr=False)
        effects = result["dimensions"]["visual_effect_coverage"]
        self.assertEqual(effects["status"], "partial")
        self.assertEqual(effects["missing_transition_segments"], [2])
        self.assertIn("visual_effect_metadata_incomplete", {item["code"] for item in result["findings"]})

    def test_reused_visual_asset_is_reported_as_its_own_quality_dimension(self):
        manifest = self._manifest()
        manifest["visual_timeline"][0]["asset_ids"] = ["pixabay:123"]
        manifest["visual_timeline"].append({
            "segment": 2, "start_seconds": 5.0, "end_seconds": 10.0,
            "duration_seconds": 5.0, "asset_ids": ["pixabay:123"],
            "title": "延伸分析", "slide_text": "比特幣挖礦與能源",
        })
        manifest["extra"]["narration_segments"] = [
            {"segment": 1, "start_seconds": 0.0, "end_seconds": 5.0, "text": "比特幣挖礦需要算力與電力成本"},
            {"segment": 2, "start_seconds": 5.0, "end_seconds": 10.0, "text": "比特幣挖礦需要算力與電力成本"},
        ]
        result = audit_production_quality(manifest, self._output(), enable_asr=False)
        diversity = result["dimensions"]["visual_asset_diversity"]
        self.assertEqual(diversity["status"], "warning")
        self.assertEqual(diversity["reused_asset_count"], 1)
        self.assertIn("visual_asset_reused_across_scenes", {item["code"] for item in result["findings"]})

    def test_scene_relevance_all_unavailable_is_not_a_false_pass(self):
        output = self._output()
        output["rendered_scene_relevance_qa"] = {
            "status": "unavailable", "attempted": 3,
            "accepted": 0, "rejected": 0, "unavailable": 3,
        }
        result = audit_production_quality(self._manifest(), output, enable_asr=False)
        scene = result["dimensions"]["rendered_scene_relevance"]
        self.assertEqual(scene["status"], "not_checked")
        self.assertEqual(scene["unavailable"], 3)
        self.assertIn("rendered_scene_relevance", result["not_checked_dimensions"])
        self.assertEqual(result["status"], "partial")

    def test_scene_relevance_mixed_available_and_unavailable_is_partial(self):
        output = self._output()
        output["rendered_scene_relevance_qa"] = {
            "status": "ok", "attempted": 4,
            "accepted": 2, "rejected": 0, "unavailable": 2,
        }
        result = audit_production_quality(self._manifest(), output, enable_asr=False)
        scene = result["dimensions"]["rendered_scene_relevance"]
        self.assertEqual(scene["status"], "partial")
        self.assertEqual(scene["accepted"], 2)
        self.assertEqual(scene["unavailable"], 2)
        self.assertEqual(result["status"], "partial")

    def test_scene_relevance_rejection_remains_a_warning(self):
        output = self._output()
        output["rendered_scene_relevance_qa"] = {
            "status": "warning", "attempted": 2,
            "accepted": 1, "rejected": 1, "unavailable": 0,
        }
        result = audit_production_quality(self._manifest(), output, enable_asr=False)
        self.assertEqual(result["dimensions"]["rendered_scene_relevance"]["status"], "warning")
        self.assertIn("rendered_scene_relevance_warning", {item["code"] for item in result["findings"]})
        self.assertEqual(result["status"], "warning")

    def test_final_audio_asr_warning_is_reported_separately(self):
        from unittest.mock import patch
        result = None
        with patch("media.asr_audit.audit_final_audio", return_value={
            "status": "warning", "sample_count": 1, "samples": [],
            "findings": [{"code": "final_audio_asr_mismatch", "message": "ASR mismatch", "details": {"sample": 1}}],
        }):
            result = audit_production_quality(
                self._manifest(), self._output(), media_path="render.mp4", enable_asr=True
            )
        self.assertEqual(result["technical_mp4_status"], "passed")
        self.assertEqual(result["dimensions"]["final_audio_asr"]["status"], "warning")
        self.assertIn("final_audio_asr_mismatch", {item["code"] for item in result["findings"]})

    def test_final_audio_asr_coverage_metrics_are_preserved_in_quality_report(self):
        from unittest.mock import patch
        asr_result = {
            "status": "passed", "sample_count": 2, "requested_sample_count": 3,
            "requested_sample_window_seconds": 18.0, "sample_window_seconds": 30.0,
            "sampled_narration_seconds": 30.0, "narration_span_seconds": 120.0,
            "narration_duration_seconds": 90.0, "sampled_narration_coverage_ratio": 1/3,
            "similarity_threshold": 0.36, "samples": [], "findings": [],
        }
        with patch("media.asr_audit.audit_final_audio", return_value=asr_result):
            result = audit_production_quality(
                self._manifest(), self._output(), media_path="render.mp4", enable_asr=True
            )
        dimension = result["dimensions"]["final_audio_asr"]
        self.assertEqual(dimension["requested_sample_count"], 3)
        self.assertEqual(dimension["requested_sample_window_seconds"], 18.0)
        self.assertEqual(dimension["sampled_narration_seconds"], 30.0)
        self.assertEqual(dimension["narration_span_seconds"], 120.0)
        self.assertEqual(dimension["narration_duration_seconds"], 90.0)
        self.assertAlmostEqual(dimension["sampled_narration_coverage_ratio"], 1/3)

    def test_attach_output_validation_embeds_post_render_audit(self):
        import json
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from media.broll_policy import attach_output_validation

        with tempfile.TemporaryDirectory() as directory:
            manifest_path = Path(directory) / "manifest.json"
            output_path = Path(directory) / "render.mp4"
            output_path.write_bytes(b"placeholder")
            manifest = self._manifest()
            manifest["pipeline"] = "daily_main"
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
            with patch("media.ffmpeg_utils.verify_media_output", return_value=5.0), \
                 patch("media.visual_qa.analyze_rendered_video", return_value={
                     "status": "ok", "warning_count": 0, "warnings": []
                 }), \
                 patch("media.visual_qa.audit_rendered_scene_relevance", return_value={
                     "status": "ok", "attempted": 1, "accepted": 1,
                     "rejected": 0, "unavailable": 0, "scenes": []
                 }), \
                 patch("scripts.orchestrator.ProductionOrchestrator.ingest_manifest"):
                attach_output_validation(str(manifest_path), {
                    "main": {"path": str(output_path), "tolerance": 0.5}
                })
            saved = json.loads(manifest_path.read_text(encoding="utf-8"))
            audit = saved["output_validation"]["main"]["production_quality_audit"]
            self.assertEqual(audit["status"], "partial")
            self.assertEqual(audit["dimensions"]["final_audio_asr"]["status"], "not_checked")
            self.assertEqual(audit["technical_mp4_status"], "passed")
            self.assertIn("narration_subtitle_content", audit["dimensions"])


    def test_broll_source_mix_uses_real_seconds_and_separates_video_from_images(self):
        manifest = self._manifest()
        manifest["visual_timeline"] = [
            {
                "segment": 1, "start_seconds": 0.0, "end_seconds": 10.0,
                "duration_seconds": 10.0, "visual_type": "broll",
                "source": "Pixabay", "pixabay_seconds": 6.0,
                "pixabay_video_seconds": 4.0, "pixabay_image_seconds": 2.0,
                "native_fallback_seconds": 4.0,
            },
            {
                "segment": 2, "start_seconds": 10.0, "end_seconds": 20.0,
                "duration_seconds": 10.0, "visual_type": "broll",
                "source": "Pixabay", "pixabay_seconds": 6.0,
                "pixabay_video_seconds": 2.0, "pixabay_image_seconds": 4.0,
                "native_fallback_seconds": 4.0,
            },
            {
                "segment": 3, "start_seconds": 20.0, "end_seconds": 30.0,
                "duration_seconds": 10.0, "visual_type": "broll",
                "source": "native_fallback", "pixabay_seconds": 0.0,
                "native_fallback_seconds": 10.0,
            },
            {
                "segment": 4, "start_seconds": 30.0, "end_seconds": 40.0,
                "duration_seconds": 10.0, "visual_type": "chart",
                "source": "native_fallback", "pixabay_seconds": 0.0,
                "native_fallback_seconds": 10.0,
            },
        ]
        result = audit_production_quality(manifest, self._output(), enable_asr=False)
        mix = result["dimensions"]["visual_source_mix"]
        self.assertEqual(mix["status"], "passed")
        self.assertEqual(mix["eligible_scene_count"], 3)
        self.assertEqual(mix["covered_scene_count"], 2)
        self.assertEqual(mix["eligible_duration_seconds"], 30.0)
        self.assertEqual(mix["external_visual_seconds"], 12.0)
        self.assertEqual(mix["native_fallback_seconds"], 18.0)
        self.assertEqual(mix["video_seconds"], 6.0)
        self.assertEqual(mix["image_seconds"], 6.0)
        self.assertTrue(mix["media_type_breakdown_available"])
        self.assertAlmostEqual(mix["external_coverage_ratio"], 0.4)

    def test_low_broll_coverage_is_a_warning_but_native_charts_are_excluded(self):
        manifest = self._manifest()
        manifest["visual_timeline"] = [
            {
                "segment": index, "start_seconds": float((index - 1) * 10),
                "end_seconds": float(index * 10), "duration_seconds": 10.0,
                "visual_type": "broll", "source": "Pixabay",
                "pixabay_seconds": 2.0, "native_fallback_seconds": 8.0,
            }
            for index in range(1, 4)
        ]
        manifest["visual_timeline"].append({
            "segment": 4, "start_seconds": 30.0, "end_seconds": 40.0,
            "duration_seconds": 10.0, "visual_type": "chart",
            "source": "native_fallback", "pixabay_seconds": 0.0,
            "native_fallback_seconds": 10.0,
        })
        result = audit_production_quality(manifest, self._output(), enable_asr=False)
        mix = result["dimensions"]["visual_source_mix"]
        self.assertEqual(mix["status"], "warning")
        self.assertEqual(mix["eligible_scene_count"], 3)
        self.assertAlmostEqual(mix["external_coverage_ratio"], 0.2)
        self.assertIn("broll_external_coverage_low", {item["code"] for item in result["findings"]})

    def test_external_broll_without_video_image_split_is_reported_as_unknown(self):
        manifest = self._manifest()
        manifest["visual_timeline"] = [
            {
                "segment": index, "start_seconds": float((index - 1) * 10),
                "end_seconds": float(index * 10), "duration_seconds": 10.0,
                "visual_type": "broll", "source": "Pixabay",
                "pixabay_seconds": 5.0, "native_fallback_seconds": 5.0,
            }
            for index in range(1, 4)
        ]
        result = audit_production_quality(manifest, self._output(), enable_asr=False)
        mix = result["dimensions"]["visual_source_mix"]
        self.assertFalse(mix["media_type_breakdown_available"])
        self.assertIsNone(mix["video_seconds"])
        self.assertIsNone(mix["image_seconds"])

    def test_missing_broll_evidence_is_not_misreported_as_zero_coverage(self):
        result = audit_production_quality(self._manifest(), self._output(), enable_asr=False)
        self.assertEqual(result["dimensions"]["visual_source_mix"]["status"], "not_checked")
        self.assertEqual(result["dimensions"]["visual_source_mix"]["eligible_scene_count"], 0)

    def test_rendered_slide_design_audit_reports_typography_occupancy_and_actual_layouts(self):
        manifest = self._manifest()
        manifest["extra"]["slide_layout_audit"] = [
            {
                "slide": 0, "passed": True,
                "slide_metadata": {"title": "比特幣挖礦", "effective_layout": "evidence"},
                "typography": {"text_element_count": 4, "small_text_count": 0,
                               "minimum_body_font_size_px": 22, "minimum_title_font_size_px": 28},
                "occupancy": {"text_occupied_bbox_ratio": 0.24},
                "topic_alignment": {"status": "some_topic_overlap", "overlap_estimate": 0.6},
                "overflowDetails": [],
            },
            {
                "slide": 1, "passed": True,
                "slide_metadata": {"title": "算力與成本", "effective_layout": "data"},
                "typography": {"text_element_count": 5, "small_text_count": 1,
                               "minimum_body_font_size_px": 22, "minimum_title_font_size_px": 28},
                "occupancy": {"text_occupied_bbox_ratio": 0.04},
                "topic_alignment": {"status": "review_topic_relevance", "overlap_estimate": 0.05},
                "overflowDetails": [],
            },
        ]
        result = audit_production_quality(manifest, self._output(), enable_asr=False)
        dimensions = result["dimensions"]
        self.assertEqual(dimensions["visual_design_readability"]["status"], "warning")
        self.assertEqual(dimensions["visual_design_readability"]["small_text_element_count"], 1)
        self.assertEqual(dimensions["visual_occupancy"]["status"], "review")
        self.assertEqual(dimensions["rendered_layout_distribution"]["layout_counts"], {
            "evidence": 1, "data": 1,
        })
        self.assertIn("visual_design_readability_warning", {item["code"] for item in result["findings"]})

    def test_revideo_declared_geometry_is_partial_not_a_measured_visual_pass(self):
        manifest = self._manifest()
        manifest["extra"]["slide_layout_audit"] = [
            {
                "slide": 0,
                "passed": True,
                "renderer": "revideo",
                "audit_method": "revideo_fixed_geometry_contract",
                "slide_metadata": {"title": "穩定幣資金流", "effective_layout": "process_flow"},
                "typography": {
                    "title_font_size": 48,
                    "text_engine": "revideo",
                    "measurement": "declared_scene_style_not_pixel_sampling",
                },
                "occupancy": {
                    "content_bottom_ratio": 0.72,
                    "safe_bottom_ratio": 0.80,
                    "measurement": "fixed_scene_contract_not_pixel_sampling",
                },
                "topic_alignment": {"status": "review_topic_relevance"},
            }
        ]
        result = audit_production_quality(manifest, self._output(), enable_asr=False)
        readability = result["dimensions"]["visual_design_readability"]
        self.assertEqual(readability["status"], "partial")
        self.assertEqual(readability["contract_only_audit_count"], 1)
        self.assertEqual(readability["pixel_measured_audit_count"], 0)
        self.assertEqual(result["dimensions"]["visual_occupancy"]["status"], "not_checked")

    def test_revideo_ocr_diagnostics_do_not_change_geometry_readability_verdict(self):
        manifest = self._manifest()
        manifest["extra"]["slide_layout_audit"] = [{
            "slide": 0,
            "passed": True,
            "renderer": "revideo",
            "audit_method": "revideo_renderer_geometry_with_optional_ocr_diagnostics",
            "slide_metadata": {"title": "Evidence", "effective_layout": "evidence"},
            "typography": {
                "title_font_size": 48,
                "text_engine": "revideo",
                "measurement": "renderer_declared_geometry; OCR retained as diagnostic only",
                "small_text_count": 12,
            },
            "occupancy": {
                "measurement": "renderer_declared_geometry; OCR bbox is diagnostic only",
            },
            "topic_alignment": {"status": "review_topic_relevance"},
            "overflowDetails": [],
        }]
        result = audit_production_quality(manifest, self._output(), enable_asr=False)
        readability = result["dimensions"]["visual_design_readability"]
        self.assertEqual(readability["status"], "partial")
        self.assertEqual(readability["contract_only_audit_count"], 1)
        self.assertEqual(readability["pixel_measured_audit_count"], 0)
        self.assertEqual(readability["small_text_element_count"], 0)

    def test_missing_rendered_slide_audit_is_not_reported_as_a_pass(self):
        result = audit_production_quality(self._manifest(), self._output(), enable_asr=False)
        self.assertEqual(result["dimensions"]["visual_design_readability"]["status"], "not_checked")
        self.assertEqual(result["dimensions"]["visual_occupancy"]["status"], "not_checked")
        self.assertEqual(result["dimensions"]["rendered_layout_distribution"]["status"], "not_checked")


if __name__ == "__main__":
    unittest.main()
