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

    def test_narration_reveal_timestamps_and_daily_comparison_data_are_forwarded(self):
        payload = _scene_payload({
            "title": "兩種受惠定義",
            "layout": "versus_clash",
            "compare_positive": "鏈上使用量增加",
            "compare_risk": "代幣價值捕捉有限",
        }, 8, None, [0.4, 3.2])
        self.assertEqual(payload["revealTimestamps"], [0.4, 3.2])
        self.assertEqual(payload["left"], ["鏈上使用量增加"])
        self.assertEqual(payload["right"], ["代幣價值捕捉有限"])

    def test_evidence_layout_keeps_claim_and_supporting_material_separate(self):
        payload = _scene_payload({
            "title": "數據顯示資金集中",
            "layout": "evidence",
            "visual_elements": {
                "headline": "Ethereum 穩定幣存量領先",
                "excerpt": "多種穩定幣與金融應用共同構成需求",
                "takeaway": "存量不等於單鏈交易量",
            },
        }, 8)
        self.assertEqual(payload["quote"], "Ethereum 穩定幣存量領先")
        self.assertEqual(len(payload["supporting"]), 2)
        self.assertIn("多種穩定幣", payload["supporting"][0]["detail"])

    def test_metric_spotlight_is_converted_to_renderable_card(self):
        payload = _scene_payload({
            "title": "資金流入",
            "layout": "metric_spotlight",
            "visual_elements": {
                "label": "單日淨流入", "value": "US$420M",
                "period": "單日", "context": "資金需求增加",
            },
        }, 6)
        self.assertEqual(payload["cards"][0]["label"], "單日淨流入")
        self.assertEqual(payload["cards"][0]["value"], "US$420M")

    def test_media_type_is_explicit_and_rejects_unknown_assets(self):
        self.assertEqual(_media_type("clip.mp4"), "video")
        self.assertEqual(_media_type("chart.png"), "image")
        self.assertIsNone(_media_type("document.pdf"))


if __name__ == "__main__":
    unittest.main()
