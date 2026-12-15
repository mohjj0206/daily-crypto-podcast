"""Regression tests for production failure classification precedence."""
import unittest

from scripts.production_failure_diagnostics import _classify_failure, _dedupe_findings


class ProductionFailureDiagnosticsTests(unittest.TestCase):
    def test_revideo_pixel_audit_failure_is_classified_as_slide_layout(self):
        code, message = _classify_failure(
            "failure",
            "failure",
            "RuntimeError: Revideo production pixel audit failed for slide 1: "
            "text_overlaps_bottom_subtitle_safe_zone, small_text_detected",
            failed_steps=[{"id": "build_video", "outcome": "failure"}],
        )
        self.assertEqual(code, "slide_layout_validation_failed")
        self.assertIn("安全區", message)

    def test_duplicate_workflow_failure_findings_are_counted_once(self):
        finding = {
            "code": "slide_layout_validation_failed",
            "message": "Revideo pixel audit failed",
            "source": "github_actions_workflow",
            "details": {"run_url": "https://github.com/example/run/1"},
        }
        unique = _dedupe_findings([finding, dict(finding)])
        self.assertEqual(len(unique), 1)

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

    def test_audit_json_false_fields_do_not_fake_layout_failure(self):
        """runs 49471405741/49472709237：audit JSON 的 truncated:false 加上
        smoke 行的 checks passed，曾被整份 log 子字串拼湊誤判版面失敗；
        真正停點是 test mode 人工試聽閘門。"""
        code, message = _classify_failure(
            "failure",
            "failure",
            '[STORY_SLIDE_LAYOUT_AUDIT] {"slide": 3, "truncated": false}\n'
            "[REVIDEO_SMOKE_TEST] PASS: geometry and contrast checks passed.\n"
            "manual_audio_review_pending: 人工試聽待辦未完成",
            failed_steps=[{"id": "build_video", "outcome": "failure"}],
        )
        self.assertEqual(code, "manual_audio_review_pending")

    def test_audit_line_passed_false_is_layout_failure(self):
        code, message = _classify_failure(
            "failure",
            "failure",
            '[STORY_SLIDE_LAYOUT_AUDIT] {"slide": 3, "passed": false}',
            failed_steps=[{"id": "build_video", "outcome": "failure"}],
        )
        self.assertEqual(code, "slide_layout_validation_failed")
        self.assertIn("安全區", message)

    def test_card_text_budget_error_is_classified_not_generic_workflow_failure(self):
        """run 49124385830：CardTextBudgetError 應分類為 slide_text_budget_failed，
        而不是 workflow_stage_failed。"""
        code, message = _classify_failure(
            "failure",
            "failure",
            "media.card_text_budget.CardTextBudgetError: 第 14 張投影片文案超出 42px 預算"
            "（plan-time 攔截，未送 render）：low_contrast_count:3",
            failed_steps=[{"id": "smoke_test_revideo", "outcome": "failure"}],
        )
        self.assertEqual(code, "slide_text_budget_failed")
        self.assertIn("42px", message)

    def test_log_evidence_merges_smoke_log_when_render_log_missing(self):
        """run 49124385830：production_render.log 不存在時，smoke log 的證據
        仍要收錄（舊版只讀單一 log，available=False、error_lines 全空）。"""
        import tempfile
        from pathlib import Path
        from scripts.production_failure_diagnostics import _log_evidence

        with tempfile.TemporaryDirectory() as directory:
            smoke = Path(directory) / "revideo_smoke_test.log"
            smoke.write_text(
                "2026-12-13T14:56:50.8772755Z Traceback (most recent call last):\n"
                "2026-12-13T14:56:50.8772755Z media.card_text_budget.CardTextBudgetError: "
                "第 14 張投影片文案超出 42px 預算：low_contrast_count:3\n"
                "2026-12-13T14:56:50.8772755Z ##[error]Process completed with exit code 1.\n",
                encoding="utf-8",
            )
            evidence = _log_evidence([
                str(Path(directory) / "production_render.log"), str(smoke)])
            self.assertTrue(evidence["available"])
            self.assertTrue(any(
                item["available"] for item in evidence["logs"]))
            self.assertTrue(any(
                "CardTextBudgetError" in line
                for line in evidence["matched_error_lines"]))
            # 時間戳與 ##[error] 前綴已剝掉（終端例外比對才 match 得到）。
            self.assertFalse(any(
                line.startswith("2026-12-13T")
                for line in evidence["matched_error_lines"]))

    def test_terminal_exception_matches_timestamped_actions_log_line(self):
        """Actions log 的時間戳前綴剝掉後，終端例外才能被 _terminal_exception_from_log 抓到。"""
        from scripts.production_failure_diagnostics import _terminal_exception_from_log

        log_text = (
            "2026-12-13T14:56:50.8772755Z Traceback (most recent call last):\n"
            "2026-12-13T14:56:50.8772755Z media.card_text_budget.CardTextBudgetError: "
            "第 14 張投影片文案超出 42px 預算：low_contrast_count:3\n"
        )
        from scripts.production_failure_diagnostics import _strip_actions_log_prefix

        stripped = "\n".join(
            _strip_actions_log_prefix(line) for line in log_text.splitlines())
        self.assertIn("CardTextBudgetError", _terminal_exception_from_log(stripped))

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

    def test_post_build_upload_exception_remains_a_workflow_stage_failure(self):
        code, _ = _classify_failure(
            "success", "failure",
            "RuntimeError: render upload step failed",
            failed_steps=[{"id": "upload", "outcome": "failure"}],
        )
        self.assertEqual(code, "workflow_stage_failed")

    def test_capture_uses_qa_hard_failure_codes_over_ffmpeg_log_noise(self):
        """run 49475456239：render log 只有 ffmpeg 字樣、閘門 traceback 不在
        log 內，分類須讀同 run QA hard_failures，不得誤報 media_render_failed。"""
        import json as json_module
        import tempfile
        from pathlib import Path
        from scripts.production_failure_diagnostics import capture_failure_diagnostics

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "production_render.log").write_text(
                "ffmpeg version 6.1\n[STORY_SLIDE_LAYOUT_AUDIT] "
                '{"truncated": false}\nchecks passed\n', encoding="utf-8")
            (root / "production_qa_report.json").write_text(json_module.dumps({
                "run_id": "999", "pipeline": "daily",
                "hard_failures": [{"code": "manual_audio_review_pending"}],
            }), encoding="utf-8")
            snapshot = capture_failure_diagnostics(
                pipeline="daily",
                log_path=str(root / "production_render.log"),
                report_path=str(root / "production_failure_report.json"),
                qa_path=str(root / "production_qa_report.json"),
                learning_path=str(root / "production_learning_report.json"),
                history_path=str(root / "history.json"),
                env={"JOB_STATUS": "failure", "BUILD_OUTCOME": "failure",
                     "GITHUB_RUN_ID": "999", "TEST_MODE": "true"},
            )
            self.assertEqual(snapshot["failure_code"], "manual_audio_review_pending")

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
