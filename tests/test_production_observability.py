"""Offline contracts for per-slide, voice and optional Shorts observability."""

import os
import tempfile
import unittest
from pathlib import Path

from media.production_core import ProductionCore
import presentation


class ProductionObservabilityTests(unittest.TestCase):
    def test_slide_capture_records_text_sizes_topic_alignment_and_occupancy(self):
        source = Path("media/slide_capture.py").read_text(encoding="utf-8")
        for token in (
            "text_elements", "font_size_px", "readability_status",
            "topic_alignment", "text_occupied_bbox_ratio",
            "slide_metadata", "whitespace_note",
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)

    def test_daily_cached_slides_require_and_reuse_visual_audit(self):
        source = Path("media/main_renderer.py").read_text(encoding="utf-8")
        self.assertIn('cached_record.get("layout_audit")', source)
        self.assertIn('"layout_audit": rendered_layout_audit', source)
        self.assertIn('"cache_reused"] = True', source)
        self.assertIn("daily_slide_layout_summary.json", source)

    def test_daily_voice_audit_records_emotion_and_actual_segment_duration(self):
        source = Path("media/main_renderer.py").read_text(encoding="utf-8")
        self.assertIn("daily_voice_delivery_audit.json", source)
        self.assertIn('"emotion_counts": dict(Counter', source)
        self.assertIn('"duration_seconds": next(', source)

    def test_tts_emotion_profiles_change_pitch_and_rate_per_clause(self):
        # Mo 2026-12-15 定版：逐句 pitch/rate 情緒標記全拿掉，
        # 統一語速、自然停頓；情緒只留停頓差異。
        excited = presentation.build_ssml_inner("[excited]這次突破令人驚訝！")
        debate = presentation.build_ssml_inner("[debate]難道這代表趨勢反轉了嗎？")
        question = presentation.build_ssml_inner("[analytical]這件事真的重要嗎？", uniform_audio_rate=True)
        for ssml in (excited, debate, question):
            self.assertNotIn("pitch=", ssml)
            self.assertNotIn("rate=", ssml)
            self.assertNotIn("<prosody", ssml)
            self.assertNotIn("<emphasis", ssml)
        self.assertIn('<break time="90ms"/>', excited)
        self.assertIn('<break time="100ms"/>', debate)
        self.assertIn('<break time="120ms"/>', question)
        serious = presentation.build_ssml_inner(
            "真正重要的是風險是否已經改變。", uniform_audio_rate=True
        )
        self.assertIn('<break time="180ms"/>', serious)
        self.assertNotIn("<emphasis", serious)

    def test_emotion_inference_prioritizes_question_and_breakout_over_numeric_data(self):
        self.assertEqual(presentation.infer_emotion("難道 BTC 這次真的突破 100000 美元嗎？"), "debate")
        self.assertEqual(presentation.infer_emotion("BTC 突破 100000 美元，創下新高！"), "excited")
        self.assertEqual(presentation.infer_emotion("BTC RSI 目前是 42 點。"), "data")

    def test_optional_output_reports_passed_status(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "short.mp4")
            Path(path).write_bytes(b"video")
            status = {}
            result = ProductionCore.render_optional_output(
                lambda: path, path, "Daily Shorts",
                on_status=lambda payload: status.update(payload),
            )
            self.assertEqual(result, path)
            self.assertEqual(status["status"], "passed")
            self.assertEqual(status["output_path"], path)

    def test_optional_output_reports_no_output_without_failing_main(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "short.mp4")
            status = {}
            result = ProductionCore.render_optional_output(
                lambda: None, path, "Daily Shorts",
                on_status=lambda payload: status.update(payload),
            )
            self.assertIsNone(result)
            self.assertEqual(status["status"], "no_output")

    def test_optional_output_reports_exception_reason_and_keeps_isolation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "short.mp4")
            status = {}

            def fail_render():
                raise RuntimeError("portrait encoder unavailable")

            result = ProductionCore.render_optional_output(
                fail_render, path, "Daily Shorts",
                on_status=lambda payload: status.update(payload),
            )
            self.assertIsNone(result)
            self.assertEqual(status["status"], "failed")
            self.assertEqual(status["error_type"], "RuntimeError")
            self.assertIn("portrait encoder unavailable", status["reason"])

    def test_daily_shorts_status_is_saved_and_attached_to_workflow_artifacts(self):
        build = Path("build_and_upload.py").read_text(encoding="utf-8")
        workflow = Path(".github/workflows/render.yml").read_text(encoding="utf-8")
        self.assertIn("daily_shorts_status.json", build)
        self.assertIn("daily_shorts_status.json", workflow)
        self.assertIn("on_status=lambda payload", build)
        self.assertIn('short_report["short_upload"] = short_upload_status', build)
        self.assertIn('"short_upload_error": short_upload_error', Path("youtube_uploader.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
