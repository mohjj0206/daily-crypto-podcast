import unittest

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


if __name__ == "__main__":
    unittest.main()
