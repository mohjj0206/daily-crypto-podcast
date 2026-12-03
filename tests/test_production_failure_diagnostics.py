"""Regression tests for production failure classification precedence."""
import unittest

from scripts.production_failure_diagnostics import _classify_failure, _terminal_exception_from_log


class ProductionFailureDiagnosticsTests(unittest.TestCase):
    def test_terminal_python_exception_beats_earlier_provider_rate_limit(self):
        code, message = _classify_failure(
            "failure",
            "failure",
            "Gemini returned HTTP 503\nTraceback (most recent call last):\n"
            "NameError: name 'display' is not defined",
            failed_steps=[{"id": "build_video", "outcome": "failure"}],
        )
        self.assertEqual(code, "render_code_error")
        self.assertIn("Python", message)

    def test_editorial_visual_gate_is_not_misclassified_as_external_api_failure(self):
        code, message = _classify_failure(
            "failure",
            "failure",
            "Minimal Render QA passed: main video valid.\n"
            "RuntimeError: Publishing blocked: the main video failed the editorial visual-quality gate "
            "(visual_dimension_visual_motion_diversity).",
            failed_steps=[{"id": "build_video", "outcome": "failure"}],
        )
        self.assertEqual(code, "editorial_visual_quality_gate_failed")
        self.assertIn("視覺品質", message)

    def test_slide_content_overflow_is_not_mislabeled_as_timeout(self):
        code, message = _classify_failure(
            "failure",
            "failure",
            "RuntimeError: [Minimal] 第 25 頁簡報內容超出下方 20% 安全區",
            failed_steps=[{"id": "build_video", "outcome": "failure"}],
        )
        self.assertEqual(code, "slide_layout_validation_failed")
        self.assertIn("安全區", message)

    def test_terminal_duration_failure_beats_earlier_broll_timeout_warning(self):
        code, message = _classify_failure(
            "failure", "failure",
            "[Minimal] B-Roll 無法載入：TimeoutError: video decode timeout\\n"
            "Traceback (most recent call last):\\n"
            "RuntimeError: Rendered media duration mismatch for story_main.mp4",
            failed_steps=[{"id": "build_video", "outcome": "failure"}],
        )
        self.assertEqual(code, "media_duration_mismatch")
        self.assertIn("時間軸", message)

    def test_duration_mismatch_is_not_mislabeled_as_timeout(self):
        code, _ = _classify_failure(
            "failure",
            "failure",
            "recoverable B-roll TimeoutError; RuntimeError: Rendered media duration mismatch for story_main.mp4",
            failed_steps=[{"id": "build_video", "outcome": "failure"}],
        )
        self.assertEqual(code, "media_duration_mismatch")

    def test_invalid_json_report_is_classified_before_recoverable_timeouts(self):
        code, _ = _classify_failure(
            "failure",
            "failure",
            "B-roll TimeoutError was recovered.\nJSONDecodeError: Extra data",
            failed_steps=[{"id": "build_video", "outcome": "failure"}],
        )
        self.assertEqual(code, "production_report_json_invalid")

    def test_terminal_exception_requires_final_traceback_context(self):
        self.assertEqual(
            _terminal_exception_from_log("RuntimeError: recoverable B-roll warning"),
            "",
        )
        self.assertEqual(
            _terminal_exception_from_log(
                "INFO caught warning\\n"
                "Traceback (most recent call last):\\n"
                "RuntimeError: final render failure"
            ),
            "RuntimeError: final render failure",
        )

    def test_post_build_upload_exception_remains_a_workflow_stage_failure(self):
        code, _ = _classify_failure(
            "success", "failure",
            "RuntimeError: render upload step failed",
            failed_steps=[{"id": "upload", "outcome": "failure"}],
        )
        self.assertEqual(code, "workflow_stage_failed")

    def test_provider_rate_limit_is_still_classified_when_no_code_exception_exists(self):
        code, _ = _classify_failure(
            "failure",
            "failure",
            "Gemini returned HTTP 503 Service Unavailable",
            failed_steps=[{"id": "build_video", "outcome": "failure"}],
        )
        self.assertEqual(code, "external_ai_or_api_unavailable")


if __name__ == "__main__":
    unittest.main()
