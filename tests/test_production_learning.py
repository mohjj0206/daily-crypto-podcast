import json
import os
import tempfile
import unittest
from pathlib import Path

from scripts.production_learning import generate_learning_report


class ProductionLearningTests(unittest.TestCase):
    def test_report_collects_actionable_findings_and_embeds_in_qa(self):
        with tempfile.TemporaryDirectory() as directory:
            qa_path = Path(directory) / "production_qa_report.json"
            history_path = Path(directory) / "history.json"
            report_path = Path(directory) / "learning.json"
            qa_path.write_text(json.dumps({
                "run_id": "run-1",
                "pipeline": "daily",
                "technical_status": "passed",
                "publish_ready": True,
                "warnings": [{
                    "code": "narration_without_visual_coverage",
                    "message": "畫面缺口",
                    "segment": 3,
                    "coverage_ratio": 0.5,
                }],
                "visual_reports": {},
                "outputs": {},
            }, ensure_ascii=False), encoding="utf-8")

            report = generate_learning_report(
                str(qa_path), history_path=str(history_path), report_path=str(report_path)
            )
            embedded = json.loads(qa_path.read_text(encoding="utf-8"))
            self.assertEqual(report["finding_count"], 1)
            self.assertEqual(report["findings"][0]["details"]["segment"], 3)
            self.assertTrue(report["recommended_actions"])
            self.assertFalse(report["automatic_source_changes"])
            self.assertEqual(embedded["learning_report"]["run_id"], "run-1")
            self.assertTrue(report_path.is_file())

    def test_repeated_ingestion_is_idempotent_and_recurring_issues_are_learned(self):
        with tempfile.TemporaryDirectory() as directory:
            qa_path = Path(directory) / "qa.json"
            history_path = Path(directory) / "history.json"
            report_path = Path(directory) / "learning.json"

            def write_qa(run_id):
                qa_path.write_text(json.dumps({
                    "run_id": run_id,
                    "pipeline": "story",
                    "technical_status": "passed",
                    "publish_ready": True,
                    "warnings": [{
                        "code": "scene_relevance_rejected",
                        "message": "場景相關性不足",
                    }],
                    "visual_reports": {},
                    "outputs": {},
                }, ensure_ascii=False), encoding="utf-8")

            write_qa("run-1")
            generate_learning_report(
                str(qa_path), history_path=str(history_path), report_path=str(report_path)
            )
            # Same run is ingested twice; it must remain one history row.
            generate_learning_report(
                str(qa_path), history_path=str(history_path), report_path=str(report_path)
            )
            self.assertEqual(len(json.loads(history_path.read_text(encoding="utf-8"))["runs"]), 1)

            write_qa("run-2")
            report = generate_learning_report(
                str(qa_path), history_path=str(history_path), report_path=str(report_path)
            )
            recurring = report["history"]["recurring_issues"]
            self.assertEqual(recurring[0]["code"], "scene_relevance_rejected")
            self.assertEqual(recurring[0]["run_count"], 2)
            self.assertEqual(len(json.loads(history_path.read_text(encoding="utf-8"))["runs"]), 2)

    def test_frame_and_scene_diagnostics_are_preserved_with_timestamps(self):
        with tempfile.TemporaryDirectory() as directory:
            qa_path = Path(directory) / "qa.json"
            qa_path.write_text(json.dumps({
                "run_id": "run-3",
                "pipeline": "tutorial",
                "technical_status": "passed",
                "outputs": {
                    "main": {
                        "rendered_visual_qa": {"warnings": [{
                            "code": "long_still_run_suspected",
                            "message": "停格",
                            "timestamp_seconds": 12.5,
                        }]},
                        "rendered_scene_relevance_qa": {"scenes": [{
                            "status": "rejected",
                            "reason": "相似度不足",
                            "timestamp_seconds": 17.0,
                            "query": "bitcoin mining",
                            "relevance": {"score": 0.12, "threshold": 0.22, "reason": "visual_similarity_below_threshold"},
                        }]},
                    }
                },
                "visual_reports": {},
                "warnings": [],
            }), encoding="utf-8")
            report = generate_learning_report(
                str(qa_path),
                history_path=str(Path(directory) / "history.json"),
                report_path=str(Path(directory) / "learning.json"),
            )
            codes = {item["code"] for item in report["findings"]}
            self.assertIn("long_still_run_suspected", codes)
            self.assertIn("scene_relevance_rejected", codes)
            rejected = next(item for item in report["findings"] if item["code"] == "scene_relevance_rejected")
            self.assertEqual(rejected["details"]["timestamp_seconds"], 17.0)
            self.assertEqual(rejected["details"]["score"], 0.12)


    def test_unavailable_visual_qa_is_learned_as_missing_evidence_not_broll_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            qa_path = Path(directory) / "qa.json"
            qa_path.write_text(json.dumps({
                "run_id": "qa-unavailable-1",
                "pipeline": "daily",
                "technical_status": "passed",
                "outputs": {
                    "main": {
                        "rendered_visual_qa": {
                            "status": "skipped",
                            "reason": "frame_analysis_unavailable:RuntimeError",
                            "sample_count": 0,
                        },
                        "rendered_scene_relevance_qa": {
                            "status": "unavailable", "attempted": 2,
                            "accepted": 0, "rejected": 0, "unavailable": 2,
                            "scenes": [
                                {"status": "unavailable", "query": "bitcoin mining"},
                                {"status": "unavailable", "query": "ethereum validators"},
                            ],
                        },
                    }
                },
                "visual_reports": {},
                "warnings": [],
            }, ensure_ascii=False), encoding="utf-8")
            report = generate_learning_report(
                str(qa_path),
                history_path=str(Path(directory) / "history.json"),
                report_path=str(Path(directory) / "learning.json"),
            )
            codes = {item["code"] for item in report["findings"]}
            policy = json.loads((Path(directory) / "broll_learning_policy.json").read_text(encoding="utf-8"))
        self.assertIn("rendered_visual_qa_unavailable", codes)
        self.assertIn("rendered_scene_relevance_incomplete", codes)
        self.assertNotIn("scene_relevance_rejected", codes)
        self.assertEqual(policy["query_performance"], {})
        actions = {item["issue_code"] for item in report["recommended_actions"]}
        self.assertIn("rendered_scene_relevance_incomplete", actions)

    def test_visual_motion_repetition_produces_a_cross_run_recommendation(self):
        with tempfile.TemporaryDirectory() as directory:
            qa_path = Path(directory) / "qa.json"
            qa_path.write_text(json.dumps({
                "run_id": "motion-repeat-1",
                "pipeline": "daily",
                "technical_status": "passed",
                "outputs": {
                    "main": {
                        "production_quality_audit": {
                            "findings": [
                                {"code": "visual_motion_repetition", "message": "同一鏡頭動作重複"},
                                {"code": "visual_transition_repetition", "message": "轉場重複"},
                            ],
                            "dimensions": {},
                        }
                    }
                },
                "visual_reports": {},
                "warnings": [],
            }, ensure_ascii=False), encoding="utf-8")
            report = generate_learning_report(
                str(qa_path),
                history_path=str(Path(directory) / "history.json"),
                report_path=str(Path(directory) / "learning.json"),
            )
        actions = {item["issue_code"] for item in report["recommended_actions"]}
        self.assertIn("visual_motion_repetition", actions)
        self.assertIn("visual_transition_repetition", actions)

    def test_unavailable_final_audio_asr_is_learned_without_false_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            qa_path = Path(directory) / "qa.json"
            qa_path.write_text(json.dumps({
                "run_id": "asr-unavailable-1",
                "pipeline": "daily",
                "technical_status": "passed",
                "outputs": {
                    "main": {
                        "production_quality_audit": {
                            "dimensions": {
                                "final_audio_asr": {
                                    "status": "not_checked",
                                    "reason": "faster_whisper_not_installed",
                                    "requested_sample_count": 3,
                                    "requested_sample_window_seconds": 18.0,
                                }
                            },
                            "findings": [],
                        }
                    }
                },
                "visual_reports": {},
                "warnings": [],
            }, ensure_ascii=False), encoding="utf-8")
            report = generate_learning_report(
                str(qa_path),
                history_path=str(Path(directory) / "history.json"),
                report_path=str(Path(directory) / "learning.json"),
            )
        finding = next(item for item in report["findings"] if item["code"] == "final_audio_asr_unavailable")
        self.assertEqual(finding["details"]["reason"], "faster_whisper_not_installed")
        self.assertNotIn("final_audio_asr_mismatch", {item["code"] for item in report["findings"]})
        action = next(item for item in report["recommended_actions"] if item["issue_code"] == "final_audio_asr_unavailable")
        self.assertIn("faster-whisper", action["action"])

    def test_partial_scene_qa_is_recorded_without_demoting_the_query(self):
        with tempfile.TemporaryDirectory() as directory:
            qa_path = Path(directory) / "qa.json"
            qa_path.write_text(json.dumps({
                "run_id": "qa-partial-1",
                "pipeline": "story",
                "technical_status": "passed",
                "outputs": {
                    "main": {
                        "rendered_scene_relevance_qa": {
                            "status": "ok", "attempted": 4,
                            "accepted": 3, "rejected": 0, "unavailable": 1,
                            "scenes": [{"status": "unavailable", "query": "bitcoin mining"}],
                        },
                    }
                },
                "visual_reports": {},
                "warnings": [],
            }, ensure_ascii=False), encoding="utf-8")
            report = generate_learning_report(
                str(qa_path),
                history_path=str(Path(directory) / "history.json"),
                report_path=str(Path(directory) / "learning.json"),
            )
        finding = next(item for item in report["findings"] if item["code"] == "rendered_scene_relevance_incomplete")
        self.assertEqual(finding["details"]["accepted"], 3)
        self.assertEqual(finding["details"]["unavailable"], 1)
        self.assertEqual(report["broll_learning"]["query_count"], 0)

    def test_post_render_quality_findings_enter_cross_run_learning(self):
        with tempfile.TemporaryDirectory() as directory:
            qa_path = Path(directory) / "qa.json"
            qa_path.write_text(json.dumps({
                "run_id": "post-render-run",
                "pipeline": "story",
                "technical_status": "passed",
                "publish_ready": True,
                "outputs": {
                    "main": {
                        "status": "passed",
                        "production_quality_audit": {
                            "status": "warning",
                            "findings": [{
                                "code": "subtitle_text_mismatch",
                                "message": "字幕與口播文字不一致",
                                "details": {"ratio": 0.42, "segment": 3},
                            }],
                        },
                    },
                },
                "visual_reports": {},
                "warnings": [],
            }, ensure_ascii=False), encoding="utf-8")
            report = generate_learning_report(
                str(qa_path),
                history_path=str(Path(directory) / "history.json"),
                report_path=str(Path(directory) / "learning.json"),
            )
            finding = next(item for item in report["findings"] if item["code"] == "subtitle_text_mismatch")
            self.assertEqual(finding["details"]["output"], "main")
            self.assertEqual(finding["details"]["ratio"], 0.42)
            self.assertTrue(report["publish_ready"])


class ProductionFailureDiagnosticsTests(unittest.TestCase):
    def test_failure_snapshot_redacts_secrets_and_updates_learning_history(self):
        from scripts.production_failure_diagnostics import capture_failure_diagnostics

        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "render.log"
            qa_path = Path(directory) / "qa.json"
            history_path = Path(directory) / "history.json"
            failure_path = Path(directory) / "failure.json"
            learning_path = Path(directory) / "learning.json"
            log_path.write_text(
                "INFO starting render\n"
                "Traceback (most recent call last):\n"
                "RuntimeError: Gemini HTTP 503 API_KEY=super-secret-value\n"
                "Authorization: Bearer ghp_abcdefghijklmnopqrstuvwxyz012345\n"
                "GET /api?access_token=query-secret-value HTTP/1.1\n",
                encoding="utf-8",
            )
            env = {
                "GITHUB_RUN_ID": "failure-run-1",
                "GITHUB_RUN_ATTEMPT": "2",
                "GITHUB_REPOSITORY": "owner/repo",
                "GITHUB_WORKFLOW": "Daily",
                "GITHUB_EVENT_NAME": "workflow_dispatch",
                "GITHUB_REF": "refs/heads/test",
                "GITHUB_SHA": "abc123",
                "JOB_STATUS": "failure",
                "BUILD_OUTCOME": "failure",
                "TEST_MODE": "true",
                "STEP_OUTCOMES_JSON": json.dumps({
                    "install_dependencies": {"outcome": "success"},
                    "build_video": {"outcome": "failure"},
                }),
            }
            result = capture_failure_diagnostics(
                pipeline="daily",
                log_path=str(log_path),
                report_path=str(failure_path),
                qa_path=str(qa_path),
                learning_path=str(learning_path),
                history_path=str(history_path),
                env=env,
            )
            self.assertEqual(result["failure_code"], "external_ai_or_api_unavailable")
            serialized = failure_path.read_text(encoding="utf-8")
            self.assertNotIn("super-secret-value", serialized)
            self.assertNotIn("ghp_abcdefghijklmnopqrstuvwxyz", serialized)
            self.assertNotIn("query-secret-value", serialized)
            self.assertIn("[REDACTED]", serialized)
            learning = json.loads(learning_path.read_text(encoding="utf-8"))
            self.assertEqual(learning["workflow_status"], "failed")
            self.assertIn("external_ai_or_api_unavailable", {
                item["code"] for item in learning["findings"]
            })
            qa = json.loads(qa_path.read_text(encoding="utf-8"))
            self.assertFalse(qa["publish_ready"])
            self.assertEqual(qa["workflow_failure_diagnostics"]["failure_code"],
                             "external_ai_or_api_unavailable")

    def test_terminal_slide_layout_failure_takes_priority_over_earlier_api_rate_limit(self):
        from scripts.production_failure_diagnostics import capture_failure_diagnostics

        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "render.log"
            log_path.write_text(
                "Gemini API Error (429): quota exceeded\n"
                "Traceback (most recent call last):\n"
                "RuntimeError: Slide 1 failed final layout verification; refusing to render cropped slide text.\n",
                encoding="utf-8",
            )
            report = capture_failure_diagnostics(
                pipeline="daily",
                log_path=str(log_path),
                report_path=str(Path(directory) / "failure.json"),
                qa_path=str(Path(directory) / "qa.json"),
                learning_path=str(Path(directory) / "learning.json"),
                history_path=str(Path(directory) / "history.json"),
                env={
                    "JOB_STATUS": "failure",
                    "BUILD_OUTCOME": "failure",
                    "STEP_OUTCOMES_JSON": "{}",
                    "TEST_MODE": "true",
                },
            )
            self.assertEqual(report["failure_code"], "slide_layout_validation_failed")

    def test_preview_release_failure_takes_priority_over_earlier_gemini_quota_warning(self):
        from scripts.production_failure_diagnostics import capture_failure_diagnostics

        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "render.log"
            qa_path = Path(directory) / "qa.json"
            failure_path = Path(directory) / "failure.json"
            learning_path = Path(directory) / "learning.json"
            history_path = Path(directory) / "history.json"
            log_path.write_text(
                "Gemini API Error (429): daily free-tier quota exceeded\n"
                "HTTP 500 (https://api.github.com/repos/owner/repo/releases/assets/817326854)\n",
                encoding="utf-8",
            )
            qa_path.write_text(json.dumps({
                "technical_status": "passed",
                "publish_ready": True,
                "outputs": {"main": {"status": "passed"}},
                "visual_reports": {},
                "warnings": [],
            }), encoding="utf-8")
            report = capture_failure_diagnostics(
                pipeline="daily",
                log_path=str(log_path),
                report_path=str(failure_path),
                qa_path=str(qa_path),
                learning_path=str(learning_path),
                history_path=str(history_path),
                env={
                    "GITHUB_RUN_ID": "release-failure-run",
                    "JOB_STATUS": "failure",
                    "BUILD_OUTCOME": "success",
                    "TEST_MODE": "true",
                    "STEP_OUTCOMES_JSON": json.dumps({
                        "build_video": {"outcome": "success"},
                        "publish_preview": {"outcome": "failure"},
                    }),
                },
            )

            self.assertEqual(report["failure_code"], "github_release_publish_failed")
            self.assertEqual(report["failed_steps"], [
                {"id": "publish_preview", "outcome": "failure"}
            ])
            learning = json.loads(learning_path.read_text(encoding="utf-8"))
            recommendation = next(
                item for item in learning["recommended_actions"]
                if item["issue_code"] == "github_release_publish_failed"
            )
            self.assertIn("不要重跑", recommendation["action"])
            qa = json.loads(qa_path.read_text(encoding="utf-8"))
            self.assertTrue(qa["publish_ready"])
            self.assertEqual(
                qa["workflow_failure_diagnostics"]["failure_code"],
                "github_release_publish_failed",
            )

    def test_failure_ingestion_is_idempotent_and_preserves_existing_qa_status(self):
        from scripts.production_failure_diagnostics import capture_failure_diagnostics

        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "render.log"
            qa_path = Path(directory) / "qa.json"
            history_path = Path(directory) / "history.json"
            failure_path = Path(directory) / "failure.json"
            learning_path = Path(directory) / "learning.json"
            log_path.write_text("RuntimeError: render upload step failed\n", encoding="utf-8")
            qa_path.write_text(json.dumps({
                "run_id": "run-after-render",
                "pipeline": "daily",
                "technical_status": "passed",
                "publish_ready": True,
                "outputs": {"main": {"status": "passed"}},
                "visual_reports": {},
                "warnings": [],
            }), encoding="utf-8")
            env = {
                "GITHUB_RUN_ID": "run-after-render",
                "JOB_STATUS": "failure",
                "BUILD_OUTCOME": "success",
                "STEP_OUTCOMES_JSON": "{}",
                "BROLL_LEARNING_POLICY": str(Path(directory) / "broll_policy.json"),
                "PRODUCTION_STAGE_TIMINGS": str(Path(directory) / "stage_timings.jsonl"),
            }
            kwargs = dict(
                pipeline="daily",
                log_path=str(log_path),
                report_path=str(failure_path),
                qa_path=str(qa_path),
                learning_path=str(learning_path),
                history_path=str(history_path),
                env=env,
            )
            capture_failure_diagnostics(**kwargs)
            capture_failure_diagnostics(**kwargs)
            history = json.loads(history_path.read_text(encoding="utf-8"))
            self.assertEqual(len(history["runs"]), 1)
            policy = json.loads((Path(directory) / "broll_policy.json").read_text(encoding="utf-8"))
            self.assertEqual(policy["run_count"], 1)
            qa = json.loads(qa_path.read_text(encoding="utf-8"))
            self.assertEqual(qa["technical_status"], "passed")
            self.assertTrue(qa["publish_ready"])
            self.assertEqual(qa["workflow_failure_diagnostics"]["failure_code"],
                             "workflow_stage_failed")

    def test_successful_workflow_does_not_create_failure_report(self):
        from scripts.production_failure_diagnostics import capture_failure_diagnostics

        with tempfile.TemporaryDirectory() as directory:
            result = capture_failure_diagnostics(
                pipeline="story",
                log_path=str(Path(directory) / "missing.log"),
                report_path=str(Path(directory) / "failure.json"),
                qa_path=str(Path(directory) / "qa.json"),
                learning_path=str(Path(directory) / "learning.json"),
                history_path=str(Path(directory) / "history.json"),
                env={"JOB_STATUS": "success", "BUILD_OUTCOME": "success"},
            )
            self.assertIsNone(result)
            self.assertFalse((Path(directory) / "failure.json").exists())


class ProductionFailureWorkflowContractTests(unittest.TestCase):
    def test_all_primary_video_workflows_capture_and_publish_failure_reports(self):
        from pathlib import Path

        workflows = {
            ".github/workflows/render.yml": ("daily", "build_and_upload.py"),
            ".github/workflows/minimal_story.yml": ("story", "build_minimal_story.py"),
            ".github/workflows/special_topic.yml": ("tutorial", "build_special_topic.py"),
        }
        concurrency_groups = set()
        for path, (pipeline, entrypoint) in workflows.items():
            source = Path(path).read_text(encoding="utf-8")
            concurrency_groups.add(source.split("concurrency:", 1)[1].split("jobs:", 1)[0].strip())
            self.assertIn("tee production_render.log", source, path)
            self.assertIn("if: ${{ always() }}", source, path)
            self.assertIn("scripts.production_failure_diagnostics --pipeline " + pipeline, source, path)
            self.assertIn("production_failure_report.json", source, path)
            self.assertIn("production_learning_history.json", source, path)
            self.assertIn(entrypoint + " 2>&1", source, path)
            self.assertLess(source.index("Upload preview artifacts") if "Upload preview artifacts" in source else source.index("Upload test preview artifacts"), source.index("Capture final workflow failure diagnostics"), path)
            self.assertLess(source.index("Capture final workflow failure diagnostics"), source.index("Save cross-run production learning history"), path)
            self.assertLess(source.index("Save cross-run production learning history"), source.index("Upload final production diagnostics"), path)
        self.assertEqual(len(concurrency_groups), 1, "shared history cache writes must be serialized across pipelines")


if __name__ == "__main__":
    unittest.main()
