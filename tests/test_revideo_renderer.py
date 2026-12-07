"""Offline contract tests for the Revideo production adapter."""
import unittest

from media.revideo_renderer import _layout, _media_type, _scene_payload


class RevideoRendererTests(unittest.TestCase):
    def test_layout_uses_visual_director_output(self):
        scene = {
            "layout": "impact_quote",
            "visual_direction": {"layout": "process_flow", "narrative_role": "mechanism"},
        }
        self.assertEqual(_layout(scene), "process_flow")

    def test_scene_payload_preserves_scene_specific_visual_data(self):
        payload = _scene_payload({
            "big": "穩定幣資金流",
            "layout": "process_flow",
            "visual_elements": {"steps": [
                {"label": "發行", "detail": "鑄造穩定幣"},
                {"label": "流通", "detail": "進入公鏈"},
            ]},
        }, 8, "/production-assets/demo.mp4")
        self.assertEqual(payload["title"], "穩定幣資金流")
        self.assertEqual(len(payload["steps"]), 2)
        self.assertEqual(payload["mediaType"], "video")
        self.assertEqual(payload["layout"], "process_flow")

    def test_media_type_is_explicit_and_rejects_unknown_assets(self):
        self.assertEqual(_media_type("clip.mp4"), "video")
        self.assertEqual(_media_type("chart.png"), "image")
        self.assertIsNone(_media_type("document.pdf"))


if __name__ == "__main__":
    unittest.main()
