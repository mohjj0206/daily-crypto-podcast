import unittest
import json
import os
import tempfile
from unittest.mock import patch

from media import broll_constants, broll_policy, broll_reporting, visual_timeline


class BrollReportingModuleTests(unittest.TestCase):
    def test_compatibility_facade_reexports_reporting_api(self):
        self.assertIs(broll_policy.build_broll_report, broll_reporting.build_broll_report)
        self.assertIs(broll_policy.write_broll_report, broll_reporting.write_broll_report)
        self.assertIs(broll_policy.format_broll_attribution, broll_reporting.format_broll_attribution)
        self.assertEqual(
            broll_policy.VISUAL_ACCEPTANCE_THRESHOLD,
            broll_constants.VISUAL_ACCEPTANCE_THRESHOLD,
        )

    def test_report_builder_uses_extracted_timeline_and_provenance_contract(self):
        class Engine:
            def get_episode_manifest(self):
                return [{"provider": "pixabay", "asset_id": "a1", "source_url": "https://example.test/a1"}]

            def get_episode_audit(self):
                return []

            def get_episode_audit_summary(self):
                return {"queries": 1}

            def get_episode_stats(self):
                return {"downloads": 1}

        report = broll_reporting.build_broll_report(
            Engine(),
            "mini_story",
            timeline=[{
                "slide": 1, "start": 0, "duration": 5,
                "source": "pixabay", "playback_seconds": 3,
                "asset_ids": ["a1"],
            }],
        )
        self.assertEqual(report["pipeline"], "mini_story")
        self.assertEqual(report["unique_assets"], 1)
        self.assertEqual(report["visual_timeline"][0]["pixabay_seconds"], 3.0)
        self.assertEqual(report["visual_timeline_summary"]["segment_count"], 1)

    def test_attribution_still_uses_shared_license_policy(self):
        text = broll_reporting.format_broll_attribution([{
            "asset_id": "a1", "title": "Bitcoin mining", "creator": "Creator",
        }])
        self.assertIn(broll_constants.PIXABAY_LICENSE_URL, text)
        self.assertIn("Bitcoin mining", text)


    def test_asset_lifecycle_links_acceptance_download_timeline_and_final_render(self):
        with tempfile.TemporaryDirectory() as directory:
            timings = os.path.join(directory, "production_stage_timings.jsonl")
            event = {
                "stage": "broll_scene_asset_lifecycle",
                "details": {
                    "asset_ids": ["a1"],
                    "final_rendered": True,
                    "accepted_downloaded_assets": [{
                        "asset_id": "a1", "provider": "Pixabay",
                        "local_file": "clip-a1.mp4", "segment_seconds": 3.25,
                    }],
                },
            }
            with open(timings, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(event) + "\n")
            class Engine:
                def get_episode_manifest(self):
                    return [{
                        "provider": "Pixabay", "asset_id": "a1",
                        "local_file": "clip-a1.mp4", "segment_seconds": 3.25,
                    }]
                def get_episode_audit(self):
                    return [
                    {"event": "selected", "asset_id": "a1"},
                    {"event": "pixabay_visual_screen", "asset_id": "a1", "visual_relevance": {"accepted": True, "score": 0.31}},
                    {"event": "pixabay_visual_screen", "asset_id": "a2", "visual_relevance": {"accepted": False, "score": 0.12, "reason": "topic_mismatch"}},
                ]
                def get_episode_audit_summary(self):
                    return {}
                def get_episode_stats(self):
                    return {}
            with patch.dict(os.environ, {"PRODUCTION_STAGE_TIMINGS": timings}):
                report = broll_reporting.build_broll_report(
                    Engine(), "mini_story",
                    timeline=[{"slide": 1, "source_asset_seconds": [
                        {"asset_id": "a1", "segment_seconds": 3.25}
                    ]}],
                )
            lifecycle = report["asset_lifecycle"]
            self.assertEqual(lifecycle["accepted_count"], 1)
            self.assertEqual(lifecycle["visual_screen_event_count"], 2)
            self.assertEqual(lifecycle["visual_accepted_event_count"], 1)
            self.assertEqual(lifecycle["visual_rejected_event_count"], 1)
            self.assertEqual(lifecycle["downloaded_count"], 1)
            self.assertEqual(lifecycle["final_rendered_count"], 1)
            self.assertEqual(lifecycle["final_rendered_seconds"], 3.25)
            self.assertEqual(lifecycle["assets"][0]["status"], "rendered")


if __name__ == "__main__":
    unittest.main()
