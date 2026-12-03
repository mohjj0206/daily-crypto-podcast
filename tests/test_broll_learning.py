import json
import os
import tempfile
import unittest

from media import broll_learning


class BrollLearningPolicyTests(unittest.TestCase):
    def test_policy_learns_from_successful_and_failed_queries_idempotently(self):
        with tempfile.TemporaryDirectory() as directory:
            audit_path = os.path.join(directory, "daily_broll_audit.json")
            timings_path = os.path.join(directory, "production_stage_timings.jsonl")
            policy_path = os.path.join(directory, "policy.json")
            audit = {
                "search_audit": [
                    {"event": "search", "query": "specific bitcoin mining rig", "candidate_count": 4},
                    {"event": "selected", "query": "specific bitcoin mining rig", "asset_id": "v1"},
                    {"event": "library_search", "query": "generic technology", "candidate_count": 0},
                    {"event": "search", "query": "generic technology", "candidate_count": 0},
                    {"event": "candidate_rejected", "query": "generic technology", "reason": "visual_similarity_below_threshold"},
                ],
                "search_audit_summary": {"visual_accepted": 1, "visual_rejected": 1},
            }
            with open(audit_path, "w", encoding="utf-8") as handle:
                json.dump(audit, handle)
            with open(timings_path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({
                    "run_id": "run-1", "stage": "final_avatar_mux",
                    "duration_seconds": 80.0,
                }) + "\n")
                handle.write(json.dumps({
                    "run_id": "run-1", "stage": "slide_ffmpeg_encode",
                    "duration_seconds": 25.0,
                }) + "\n")

            kwargs = dict(
                run_id="run-1", pipeline="daily",
                broll_audit_path=audit_path,
                stage_timings_path=timings_path,
                policy_path=policy_path,
            )
            first = broll_learning.update_policy(**kwargs)
            second = broll_learning.update_policy(**kwargs)
            with open(policy_path, encoding="utf-8") as handle:
                policy = json.load(handle)

            self.assertEqual(first["run_count"], 1)
            self.assertEqual(second["run_count"], 1)
            self.assertEqual(policy["run_count"], 1)
            self.assertGreater(
                policy["query_performance"]["specific bitcoin mining rig"]["rank_score"],
                policy["query_performance"]["generic technology"]["rank_score"],
            )
            self.assertEqual(first["stage_timings"]["final_avatar_mux"]["total_seconds"], 80.0)
            ranked = broll_learning.rank_queries([
                "generic technology", "unseen query", "specific bitcoin mining rig",
            ], policy_path=policy_path)
            self.assertEqual(ranked[0], "specific bitcoin mining rig")


    def test_production_learning_report_consumes_broll_audit_and_stage_timings(self):
        from scripts.production_learning import generate_learning_report

        with tempfile.TemporaryDirectory() as directory:
            qa_path = os.path.join(directory, "qa.json")
            audit_path = os.path.join(directory, "broll.json")
            timings_path = os.path.join(directory, "timings.jsonl")
            history_path = os.path.join(directory, "history.json")
            report_path = os.path.join(directory, "learning.json")
            policy_path = os.path.join(directory, "policy.json")
            with open(qa_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "run_id": "qa-run-7", "pipeline": "daily",
                    "technical_status": "passed", "publish_ready": True,
                    "outputs": {}, "visual_reports": {}, "warnings": [],
                }, handle)
            with open(audit_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "search_audit": [
                        {"event": "library_search", "query": "bitcoin mining rigs", "candidate_count": 3},
                        {"event": "selected", "query": "bitcoin mining rigs", "asset_id": "asset-7"},
                    ],
                    "search_audit_summary": {"selected": 1},
                }, handle)
            with open(timings_path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({
                    "run_id": "qa-run-7", "stage": "slide_ffmpeg_encode",
                    "duration_seconds": 17.5,
                }) + "\n")

            report = generate_learning_report(
                qa_path, history_path=history_path, report_path=report_path,
                broll_audit_path=audit_path, stage_timings_path=timings_path,
                policy_path=policy_path,
            )
            self.assertTrue(report["broll_learning"]["broll_audit_available"])
            self.assertEqual(report["broll_learning"]["query_count"], 1)
            self.assertEqual(
                report["stage_performance"]["stage_timings"]["slide_ffmpeg_encode"]["total_seconds"],
                17.5,
            )
            self.assertTrue(os.path.isfile(policy_path))


    def test_rejection_rate_uses_search_candidate_count_without_double_counting(self):
        rows = {
            "specific mining footage": {
                "attempts": 1, "candidate_count": 10, "selected_assets": 1,
                "visual_rejections": 2, "post_render_rejections": 1, "selected": True,
            }
        }
        result = broll_learning._aggregate_queries([{"queries": rows}])
        self.assertEqual(result["specific mining footage"]["visual_rejection_rate"], 0.3)

    def test_schema_v1_learning_history_migrates_legacy_double_count(self):
        with tempfile.TemporaryDirectory() as directory:
            policy_path = os.path.join(directory, "policy.json")
            with open(policy_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "schema_version": 1,
                    "runs": [{
                        "run_id": "old-run", "pipeline": "daily",
                        "queries": {
                            "bitcoin mining rigs": {
                                "attempts": 1, "candidate_count": 10,
                                "visual_rejections": 3, "post_render_rejections": 1,
                                "selected_assets": 0, "selected": False,
                            }
                        },
                    }],
                }, handle)
            broll_learning.update_policy(
                run_id="new-run", pipeline="daily",
                broll_audit_path=os.path.join(directory, "missing-broll.json"),
                qa_report_path=os.path.join(directory, "missing-qa.json"),
                stage_timings_path=os.path.join(directory, "missing-timings.jsonl"),
                policy_path=policy_path,
            )
            with open(policy_path, encoding="utf-8") as handle:
                migrated = json.load(handle)
        old_run = next(row for row in migrated["runs"] if row["run_id"] == "old-run")
        metric = old_run["queries"]["bitcoin mining rigs"]
        self.assertEqual(migrated["schema_version"], 2)
        self.assertEqual(metric["visual_rejections"], 2)
        self.assertEqual(metric["post_render_rejections"], 1)
        self.assertEqual(migrated["query_performance"]["bitcoin mining rigs"]["visual_rejection_rate"], 0.3)

    def test_post_render_rejection_is_not_duplicated_as_screening_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            audit_path = os.path.join(directory, "broll.json")
            qa_path = os.path.join(directory, "qa.json")
            with open(audit_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "search_audit": [{
                        "event": "search", "query": "bitcoin mining rigs",
                        "candidate_count": 10,
                    }]
                }, handle)
            with open(qa_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "outputs": {"main": {"rendered_scene_relevance_qa": {
                        "scenes": [{
                            "status": "rejected", "query": "bitcoin mining rigs",
                        }]
                    }}}
                }, handle)
            metrics, _ = broll_learning._extract_run_query_metrics(audit_path, qa_path)
        row = metrics["bitcoin mining rigs"]
        self.assertEqual(row["visual_rejections"], 0)
        self.assertEqual(row["post_render_rejections"], 1)

    def test_final_scene_rejection_demotes_the_failed_search_phrase(self):
        with tempfile.TemporaryDirectory() as directory:
            qa_path = os.path.join(directory, "qa.json")
            audit_path = os.path.join(directory, "broll.json")
            policy_path = os.path.join(directory, "policy.json")
            with open(audit_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "search_audit": [
                        {"event": "search", "query": "unrelated generic office footage", "candidate_count": 2},
                        {"event": "candidate_rejected", "query": "unrelated generic office footage"},
                    ]
                }, handle)
            with open(qa_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "outputs": {
                        "main": {
                            "rendered_scene_relevance_qa": {
                                "scenes": [{
                                    "status": "rejected",
                                    "query": "unrelated generic office footage",
                                }]
                            }
                        }
                    }
                }, handle)
            broll_learning.update_policy(
                run_id="qa-reject-1", pipeline="daily",
                broll_audit_path=audit_path,
                qa_report_path=qa_path,
                stage_timings_path=os.path.join(directory, "missing.jsonl"),
                policy_path=policy_path,
            )
            with open(policy_path, encoding="utf-8") as handle:
                policy = json.load(handle)
            row = policy["query_performance"]["unrelated generic office footage"]
            self.assertEqual(row["post_render_rejections"], 1)
            ranked = broll_learning.rank_queries(
                ["unrelated generic office footage", "fresh specific topic query"],
                policy_path=policy_path,
            )
            self.assertEqual(ranked[0], "fresh specific topic query")


    def test_test_mode_learning_report_does_not_persist_production_history(self):
        from unittest.mock import patch
        from scripts.production_learning import generate_learning_report

        with tempfile.TemporaryDirectory() as directory:
            qa_path = os.path.join(directory, "qa.json")
            history_path = os.path.join(directory, "history.json")
            report_path = os.path.join(directory, "report.json")
            policy_path = os.path.join(directory, "policy.json")
            with open(qa_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "run_id": "test-run", "pipeline": "daily",
                    "technical_status": "passed", "outputs": {},
                }, handle)
            with patch.dict(os.environ, {"TEST_MODE": "true"}):
                report = generate_learning_report(
                    qa_path, history_path=history_path, report_path=report_path,
                    policy_path=policy_path,
                )
            self.assertTrue(report["test_mode"])
            self.assertFalse(os.path.exists(history_path))
            self.assertFalse(os.path.exists(policy_path))
            self.assertTrue(os.path.isfile(report_path))

    def test_unseen_queries_remain_available_for_exploration(self):
        self.assertEqual(
            broll_learning.rank_queries(["first new query", "second new query"], policy_path="/missing/policy.json"),
            ["first new query", "second new query"],
        )





class BrollLearningQueryNormalizationTests(unittest.TestCase):
    def test_legacy_stringified_query_list_is_attributed_to_lead_query_only(self):
        with tempfile.TemporaryDirectory() as directory:
            audit_path = os.path.join(directory, "audit.json")
            with open(audit_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "search_audit": [],
                    "source_assets": [{
                        "asset_id": "image-1",
                        "search_query": "['bitcoin quantum computer', 'quantum processor research lab']",
                    }],
                }, handle)
            metrics, _ = broll_learning._extract_run_query_metrics(audit_path)
        self.assertIn("bitcoin quantum computer", metrics)
        self.assertNotIn("['bitcoin quantum computer', 'quantum processor research lab']", metrics)
        self.assertEqual(metrics["bitcoin quantum computer"]["selected_assets"], 1)

    def test_query_arrays_are_expanded_and_selected_assets_are_not_double_counted(self):
        with tempfile.TemporaryDirectory() as directory:
            audit_path = os.path.join(directory, "audit.json")
            with open(audit_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "search_audit": [
                        {"event": "search", "queries": ["bitcoin mining facility", "industrial mining hardware"], "candidate_count": 3},
                        {"event": "selected", "query": "bitcoin mining facility", "asset_id": "video-1"},
                    ],
                    "source_assets": [{
                        "asset_id": "video-1",
                        "search_query": "bitcoin mining facility",
                    }],
                }, handle)
            metrics, _ = broll_learning._extract_run_query_metrics(audit_path)
        self.assertEqual(metrics["bitcoin mining facility"]["attempts"], 1)
        self.assertEqual(metrics["industrial mining hardware"]["attempts"], 1)
        self.assertEqual(metrics["bitcoin mining facility"]["selected_assets"], 1)


if __name__ == "__main__":
    unittest.main()
