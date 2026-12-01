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

    def test_successful_mp4_also_gets_all_dimension_quality_audit(self):
        result = audit_production_quality(self._manifest(), self._output())
        self.assertEqual(result["status"], "passed")
        dimensions = result["dimensions"]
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

    def test_slide_text_with_no_relation_to_speech_is_flagged(self):
        manifest = self._manifest()
        manifest["visual_timeline"][0]["slide_text"] = "日本料理 烹飪 食譜"
        manifest["visual_timeline"][0]["title"] = "日本料理"
        result = audit_production_quality(manifest, self._output())
        self.assertIn("slide_content_low_overlap", {item["code"] for item in result["findings"]})


if __name__ == "__main__":
    unittest.main()
