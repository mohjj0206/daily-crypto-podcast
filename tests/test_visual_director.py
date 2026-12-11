"""Tests for the non-destructive scene visual director."""
import unittest

from scripts.visual_director import apply_visual_direction, build_scene_visual_direction
from media.visual_composition import build_visual_panel_markup


class VisualDirectorTests(unittest.TestCase):
    def test_scene_roles_and_motion_follow_editorial_content(self):
        cases = [
            ({"big": "事件演進", "lines": ["2024年", "2025年"], "layout": "timeline_steps"}, "timeline", "timeline"),
            ({"big": "資金如何流動", "flow_steps": ["首先", "接著", "最後"], "layout": "process_flow"}, "process", "process"),
            ({"big": "BTC 與 ETH 比較", "lines": ["差異"], "layout": "comparison"}, "comparison", "comparison"),
            ({"big": "市場數據", "metrics": [{"value": "10%"}]}, "data", "data"),
        ]
        for scene, expected_type, expected_motion in cases:
            direction = build_scene_visual_direction(scene)
            self.assertEqual(direction["visual_type"], expected_type)
            self.assertEqual(direction["reveal_motion"], expected_motion)
            self.assertIn(direction["motion"], {"slow_zoom_in", "slow_zoom_out", "pan_left", "pan_right", "pan_up", "pan_down", "parallax"})

    def test_structured_content_overrides_generic_model_layout_labels(self):
        cases = [
            (
                {"big": "Ethereum 與 Tron 供給", "layout": "comparison",
                 "metrics": [{"label": "ETH", "value": "$120B"}]},
                "data",
            ),
            (
                {"big": "費用如何回到代幣", "layout": "evidence",
                 "flow_steps": ["支付 Gas", "費用分配", "代幣價值捕捉"]},
                "process",
            ),
            (
                {"big": "市場事件演進", "layout": "evidence",
                 "events": [{"date": "2024"}, {"date": "2025"}]},
                "timeline",
            ),
            (
                {"big": "優勢與風險", "layout": "evidence",
                 "left_points": ["低成本"], "right_points": ["流動性風險"]},
                "comparison",
            ),
        ]
        for scene, expected in cases:
            with self.subTest(scene=scene["big"]):
                self.assertEqual(build_scene_visual_direction(scene)["visual_type"], expected)

    def test_metrics_and_chart_data_are_not_hidden_by_generic_comparison_label(self):
        scene = {
            "big": "主要公鏈穩定幣供給",
            "layout": "comparison",
            "metrics": [{"label": "Ethereum", "value": "$127B"}],
            "chart": {"labels": ["Ethereum", "Tron"], "values": [127, 92]},
        }
        direction = build_scene_visual_direction(scene)
        self.assertEqual(direction["visual_type"], "data")
        self.assertEqual(direction["layout"], "metrics")

    def test_apply_only_adds_metadata_and_never_changes_narration(self):
        scenes = [{
            "big": "量子威脅",
            "dialogue": [{"role": "女", "text": "原始核准旁白，數字 570，332 必須完整保留。"}],
            "lines": ["簽章風險"],
        }]
        before = scenes[0]["dialogue"][0]["text"]
        report = apply_visual_direction(scenes, pipeline="mini_story")
        self.assertEqual(scenes[0]["dialogue"][0]["text"], before)
        self.assertEqual(report["narration_mutated"], False)
        self.assertEqual(scenes[0]["visual_direction"]["narrative_role"], "hook")

    def test_notebooklm_panel_uses_scene_specific_reveal_without_zooming_artwork(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".png") as image:
            image.write(b"image")
            image.flush()
            markup = build_visual_panel_markup(
                image.name, visual_type="infographic", motion="timeline"
            )
            self.assertIn('data-motion="timeline"', markup)
            self.assertIn("visual-panel__media", markup)
            self.assertNotIn("scale(", markup)

    def test_daily_passes_visual_director_metadata_into_slide_renderer(self):
        import inspect
        from media.main_renderer import render_main_video
        source = inspect.getsource(render_main_video)
        self.assertIn('"visual_direction": planned_item.get("visual_direction")', source)
        self.assertIn('"narrative_role": planned_item.get("narrative_role")', source)
        self.assertIn('"visual_beat": planned_item.get("visual_beat")', source)
        self.assertIn("studio_visual_eligible", source)
        self.assertIn('"composition": slide_composition', source)

    def test_repeated_narrative_roles_receive_different_camera_moves(self):
        motions = [
            build_scene_visual_direction({"big": "開場", "narrative_role": "hook"}, index, 3)["motion"]
            for index in range(3)
        ]
        self.assertEqual(len(set(motions)), 3)

    def test_visual_director_assigns_multiple_media_compositions(self):
        scenes = [
            {"big": "時間演進", "events": [{"date": "2024"}, {"date": "2025"}]},
            {"big": "流程機制", "flow_steps": ["發行", "流通"]},
            {"big": "兩方比較", "left_points": ["A"], "right_points": ["B"]},
            {"big": "市場數據", "metrics": [{"label": "BTC", "value": "1"}]},
            {"big": "來源證據", "lines": ["研究指出"]},
            {"big": "核心觀點", "body": "重要結論"},
        ]
        report = apply_visual_direction(scenes, pipeline="mini_story")
        compositions = [scene["visual_direction"]["media_composition"] for scene in scenes]
        self.assertGreaterEqual(len(set(compositions)), 4)
        self.assertTrue(all(a != b for a, b in zip(compositions, compositions[1:])))
        motions = [scene["visual_direction"]["motion"] for scene in scenes]
        self.assertTrue(all(a != b for a, b in zip(motions, motions[1:])))
        self.assertEqual(sum(report["diagnostics"]["media_composition_counts"].values()), 6)
        self.assertTrue(all(value in {
            "full_bleed", "split_left", "split_right", "top_band", "inset", "lower_band"
        } for value in compositions))

    def test_notebooklm_asset_is_marked_as_reference_not_replacement(self):
        scene = {"big": "ETF 資金流", "notebooklm_slide_path": "/tmp/slide.png"}
        direction = build_scene_visual_direction(scene)
        self.assertEqual(direction["visual_asset"], "notebooklm_studio_candidate")
        self.assertEqual(direction["narration_mutated"], False)


if __name__ == "__main__":
    unittest.main()
