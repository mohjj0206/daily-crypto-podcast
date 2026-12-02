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

    def test_unseen_queries_remain_available_for_exploration(self):
        self.assertEqual(
            broll_learning.rank_queries(["first new query", "second new query"], policy_path="/missing/policy.json"),
            ["first new query", "second new query"],
        )


if __name__ == "__main__":
    unittest.main()
