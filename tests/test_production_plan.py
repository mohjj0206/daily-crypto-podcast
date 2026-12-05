import unittest

from media.production_plan import ProductionPlan, ProductionNarration


class ProductionPlanTests(unittest.TestCase):
    def test_daily_plan_normalizes_slide_and_narration(self):
        plan = ProductionPlan.from_daily(
            {"visual_slides": [{"title": "BTC", "visual_query": "bitcoin"}]},
            [("男", "先提出問題。"), ("女", "再補充證據。")],
            title="Daily 測試",
        )
        plan.validate_for("daily")
        self.assertEqual(plan.scene_count, 1)
        self.assertEqual(plan.narration_segment_count, 2)
        self.assertEqual(plan.scenes[0].visual_query, "bitcoin")

    def test_story_plan_preserves_scene_ownership(self):
        plan = ProductionPlan.from_story(
            {"topic_title": "量子威脅"},
            [
                {"big": "第一幕", "dialogue": [("男", "提出問題。")]},
                {"page": {"big": "第二幕", "dialogue": [("女", "補充證據。")]}},
            ],
        )
        plan.validate_for("minimal_story")
        self.assertEqual(plan.scene_count, 2)
        self.assertEqual(plan.narration[0].scene_id, "story-001")
        self.assertEqual(plan.narration[1].scene_id, "story-002")

    def test_pipeline_and_scene_validation(self):
        plan = ProductionPlan.from_daily({}, [("男", "有效旁白")])
        with self.assertRaises(ValueError):
            plan.validate_for("minimal_story")
        invalid = ProductionPlan(
            pipeline="daily", title="invalid", aspect_ratio="16:9",
            scenes=[], narration=[ProductionNarration("unknown", "無效旁白")],
        )
        with self.assertRaises(ValueError):
            invalid.validate_for("daily")


if __name__ == "__main__":
    unittest.main()
