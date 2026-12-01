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


if __name__ == "__main__":
    unittest.main()
