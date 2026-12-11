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


    def test_timeline_allocation_reconciles_rendered_seconds_by_slide_not_reel_filename(self):
        """Reel filenames never match a source local_file; the per-slide
        broll_timeline_allocation event is the rendered-seconds truth."""
        with tempfile.TemporaryDirectory() as directory:
            timings = os.path.join(directory, "production_stage_timings.jsonl")
            events = [
                {"stage": "broll_scene_asset_lifecycle", "details": {
                    "slide": 1, "asset_ids": ["a1", "a2"], "final_rendered": True,
                    "accepted_downloaded_assets": [
                        {"asset_id": "a1", "provider": "Pixabay", "local_file": "clip-a1.mp4", "segment_seconds": 5.0},
                        {"asset_id": "a2", "provider": "Pixabay", "local_file": "clip-a2.mp4", "segment_seconds": 5.0},
                    ],
                }},
                {"stage": "broll_timeline_allocation", "details": {
                    "slide": 1, "requested_asset": "reel_horizontal_1765000000000_0.mp4",
                    "selected_source": "broll", "allocated_seconds": 12.0,
                }},
                {"stage": "broll_scene_render_result", "details": {
                    "slide": 1, "rendered_source": "broll",
                    "rendered_asset": "reel_horizontal_1765000000000_0.mp4",
                    "rendered_seconds": 12.0,
                }},
            ]
            with open(timings, "w", encoding="utf-8") as handle:
                for event in events:
                    handle.write(json.dumps(event) + "\n")
            with patch.dict(os.environ, {"PRODUCTION_STAGE_TIMINGS": timings}):
                lifecycle = broll_reporting._build_asset_lifecycle(
                    [
                        {"provider": "Pixabay", "asset_id": "a1", "local_file": "clip-a1.mp4"},
                        {"provider": "Pixabay", "asset_id": "a2", "local_file": "clip-a2.mp4"},
                    ],
                    [
                        {"event": "selected", "asset_id": "a1"},
                        {"event": "selected", "asset_id": "a2"},
                    ],
                    [{"slide": 1, "source_asset_seconds": [
                        {"asset_id": "a1", "segment_seconds": 5.0},
                        {"asset_id": "a2", "segment_seconds": 5.0},
                    ]}],
                )
            self.assertEqual(lifecycle["final_rendered_count"], 2)
            self.assertEqual(lifecycle["final_rendered_seconds"], 12.0)
            self.assertEqual(lifecycle["broll_timeline_allocation_event_count"], 1)
            rows = {item["asset_id"]: item for item in lifecycle["assets"]}
            self.assertEqual(rows["a1"]["rendered_seconds"], 6.0)
            self.assertEqual(rows["a2"]["rendered_seconds"], 6.0)
            self.assertEqual(rows["a1"]["status"], "rendered")

    def test_image_selected_and_library_rows_are_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            timings = os.path.join(directory, "production_stage_timings.jsonl")
            with open(timings, "w", encoding="utf-8"):
                pass
            with patch.dict(os.environ, {"PRODUCTION_STAGE_TIMINGS": timings}):
                lifecycle = broll_reporting._build_asset_lifecycle(
                    [
                        {"provider": "Pixabay", "asset_id": "img-7", "asset_type": "image",
                         "local_file": "img-7.jpg",
                         "visual_relevance": {"accepted": True, "method": "OpenCLIP image screening"}},
                        {"provider": "asset_library", "asset_id": "library:lib-1",
                         "local_file": "lib-1.mp4",
                         "visual_relevance": {"accepted": True, "score": 0.31}},
                        {"provider": "Pixabay", "asset_id": "1001", "local_file": "clip-1001.mp4"},
                    ],
                    [
                        {"event": "image_selected", "asset_id": "img-7"},
                        {"event": "library_visual_screen", "asset_key": "lib-1",
                         "visual_relevance": {"accepted": True, "score": 0.31}},
                        {"event": "library_candidate", "asset_key": "lib-1",
                         "relevance": {"accepted": True, "score": 3}},
                        {"event": "pixabay_visual_screen", "asset_id": "1001",
                         "visual_relevance": {"accepted": False, "score": 0.18,
                                              "reason": "visual_similarity_below_threshold"}},
                        {"event": "selected", "asset_id": "1001",
                         "relevance": {"accepted": True, "score": 4, "reason": "editor_keyword_match"}},
                    ],
                    [],
                )
        rows = {item["asset_id"]: item for item in lifecycle["assets"]}
        self.assertTrue(rows["img-7"]["selected"])
        self.assertTrue(rows["img-7"]["accepted"])
        self.assertEqual(rows["img-7"]["visual_relevance"]["accepted"], True)
        self.assertTrue(rows["library:lib-1"]["visual_accepted"])
        self.assertEqual(rows["library:lib-1"]["visual_score"], 0.31)
        self.assertTrue(rows["library:lib-1"]["editor_keyword_accepted"])
        # Editor-accepted beats a strict-CLIP screen rejection: the clip
        # stays accepted and the stale rejection reason is cleared.
        self.assertTrue(rows["1001"]["visual_accepted"])
        self.assertTrue(rows["1001"]["accepted"])
        self.assertIsNone(rows["1001"].get("rejection_reason"))

    def test_preflight_rejected_assets_stay_in_the_ledger(self):
        with tempfile.TemporaryDirectory() as directory:
            timings = os.path.join(directory, "production_stage_timings.jsonl")
            event = {
                "stage": "broll_scene_asset_lifecycle",
                "details": {
                    "slide": 3, "asset_ids": [], "final_rendered": False,
                    "accepted_downloaded_assets": [{
                        "asset_id": "r1", "provider": "Pixabay",
                        "local_file": "clip-r1.mp4", "segment_seconds": 5.0,
                    }],
                    "preflight_rejected_asset_ids": ["r1"],
                    "preflight_rejected_reasons": ["broll_relevance_rejected"],
                },
            }
            with open(timings, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(event) + "\n")
            with patch.dict(os.environ, {"PRODUCTION_STAGE_TIMINGS": timings}):
                lifecycle = broll_reporting._build_asset_lifecycle(
                    [{"provider": "Pixabay", "asset_id": "r1", "local_file": "clip-r1.mp4"}],
                    [],
                    [{"slide": 3, "pixabay_seconds": 0,
                      "preflight_rejected_asset_ids": ["r1"],
                      "preflight_rejected_reasons": ["broll_relevance_rejected"]}],
                )
            rows = {item["asset_id"]: item for item in lifecycle["assets"]}
            self.assertTrue(rows["r1"]["preflight_rejected"])
            self.assertTrue(rows["r1"]["downloaded"])
            self.assertFalse(rows["r1"]["final_rendered"])
            self.assertEqual(rows["r1"]["timeline_allocated_seconds"], 0)
            self.assertEqual(rows["r1"]["rejection_reason"], "broll_relevance_rejected")
            self.assertEqual(lifecycle["preflight_rejected_asset_count"], 1)
            self.assertEqual(lifecycle["final_rendered_count"], 0)


if __name__ == "__main__":
    unittest.main()
