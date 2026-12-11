"""Regression tests for free-first cinematic scene direction and rendering."""
import unittest

from media.slide_motion import build_motion_script, build_scene_motion_attributes
from scripts.visual_director import apply_visual_direction, build_scene_visual_direction


class FreeFirstVisualStorytellingTests(unittest.TestCase):
    def test_scene_sequence_gets_a_story_arc_without_touching_approved_copy(self):
        scenes = [
            {"big": "真正的問題是什麼？", "dialogue": [{"text": "原稿開場"}]},
            {"big": "量子威脅逐漸逼近", "lines": ["風險正在增加"]},
            {"big": "公鑰如何運作", "flow_steps": ["公開金鑰", "簽章驗證"]},
            {"big": "研究數據顯示", "metrics": [{"label": "樣本", "value": "570"}]},
            {"big": "但仍有另一面", "lines": ["限制與反證"]},
            {"big": "真正需要記住的事", "lines": ["結論"]},
        ]
        original = [scene["dialogue"][0]["text"] if scene.get("dialogue") else None for scene in scenes]
        report = apply_visual_direction(scenes, pipeline="mini_story")
        roles = [scene["narrative_role"] for scene in scenes]
        self.assertEqual(roles[0], "hook")
        self.assertEqual(roles[-1], "payoff")
        self.assertIn("mechanism", roles)
        self.assertIn("evidence", roles)
        self.assertIn("counterpoint", roles)
        self.assertEqual(
            [scene["dialogue"][0]["text"] if scene.get("dialogue") else None for scene in scenes],
            original,
        )
        self.assertEqual(report["narration_mutated"], False)
        self.assertEqual(report["policy"].find("no_paid_image_generation") >= 0, True)

    def test_visual_direction_sets_renderer_usable_layout_and_camera_motion(self):
        scenes = [{"big": "事件演進", "lines": ["2024年", "2025年"]}]
        apply_visual_direction(scenes, pipeline="daily")
        self.assertEqual(scenes[0]["layout"], "timeline_steps")
        self.assertEqual(scenes[0]["motion"], "slow_zoom_in")
        self.assertEqual(scenes[0]["visual_beat"], "cinematic_hook")

    def test_scene_attributes_are_safe_and_reach_shared_motion_engine(self):
        attrs = build_scene_motion_attributes({
            "visual_direction": {
                "narrative_role": 'hook" onmouseover="alert(1)',
                "visual_beat": "cinematic_hook",
            }
        })
        self.assertIn('data-narrative-role="context"', attrs)
        self.assertIn('data-visual-beat="cinematic_hook"', attrs)
        script = build_motion_script(12, "story", "slow_zoom_in", "fade", 1)
        self.assertIn("titleChoreography", script)
        self.assertIn("choreographySelectors", script)
        self.assertIn('root.dataset.narrativeRole', script)

    def test_visual_direction_is_free_first_and_does_not_require_generated_images(self):
        direction = build_scene_visual_direction(
            {"big": "Bitcoin 資金流動", "flow_steps": ["交易", "驗證"]},
            index=1, total=3, pipeline="mini_story",
        )
        self.assertEqual(
            direction["visual_asset_policy"],
            "validated_broll_then_notebooklm_studio_then_native",
        )
        self.assertEqual(direction["visual_type"], "process")
        self.assertIn(direction["motion"], {"slow_zoom_in", "pan_right", "parallax", "pan_left", "slow_zoom_out", "pan_down", "pan_up"})
        self.assertNotIn("image_generation_api", direction)


if __name__ == "__main__":
    unittest.main()
