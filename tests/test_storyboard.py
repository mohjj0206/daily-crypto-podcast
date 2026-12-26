import unittest

from media.storyboard import (
    STORYBOARD_VERSION,
    apply_storyboard,
    normalize_scene,
    normalize_storyboard,
)


class StoryboardSchemaTests(unittest.TestCase):
    def test_broll_defaults_to_full_bleed_documentary_scene(self):
        scene = normalize_scene({"visual_type": "broll"}, 1)
        self.assertEqual(scene["composition"], "full_bleed")

    def test_normalize_scene_accepts_supported_visual_fields(self):
        scene = normalize_scene({
            "scene_id": 7,
            "visual_type": "photo",
            "visual_query": "bitcoin mining facility photo",
            "visual_prompt": "isometric cutaway of a mining facility",
            "motion": "pan_left",
            "overlay_text": "礦工成本正在改變",
            "emphasis_words": ["成本", "算力"],
        }, 1)
        self.assertEqual(scene["scene_id"], 7)
        self.assertEqual(scene["visual_type"], "photo")
        self.assertEqual(scene["motion"], "pan_left")
        self.assertEqual(scene["emphasis_words"], ["成本", "算力"])

    def test_composition_defaults_follow_visual_type_and_allow_editorial_override(self):
        photo = normalize_scene({"visual_type": "photo"}, 1)
        chart = normalize_scene({"visual_type": "chart"}, 2)
        explicit = normalize_scene({
            "visual_type": "photo",
            "composition": "full_bleed",
        }, 3)
        self.assertEqual(photo["composition"], "full_bleed")
        self.assertEqual(chart["composition"], "none")
        self.assertEqual(explicit["composition"], "full_bleed")

    def test_explicit_split_panel_is_preserved_only_when_requested(self):
        scene = normalize_scene({
            "visual_type": "photo",
            "composition": "split_panel",
        }, 1)
        self.assertEqual(scene["composition"], "split_panel")

    def test_legacy_side_panel_hint_is_upgraded_to_full_bleed(self):
        scene = normalize_scene({
            "visual_type": "photo",
            "composition": "side_panel",
        }, 1)
        self.assertEqual(scene["composition"], "full_bleed")

    def test_invalid_composition_uses_safe_visual_default(self):
        scene = normalize_scene({
            "visual_type": "vector",
            "composition": "teleport",
        }, 1)
        self.assertEqual(scene["visual_type"], "broll")
        self.assertEqual(scene["composition"], "full_bleed")

    def test_invalid_model_values_fall_back_safely(self):
        scene = normalize_scene({
            "visual_type": "unknown",
            "motion": "teleport",
            "visual_query": "   ",
            "overlay_text": "x" * 100,
        }, 3, fallback_query="ethereum validator nodes")
        self.assertEqual(scene["visual_type"], "broll")
        self.assertEqual(scene["motion"], "slow_zoom_out")
        self.assertEqual(scene["visual_query"], "ethereum validator nodes")
        self.assertEqual(len(scene["overlay_text"]), 48)

    def test_process_flow_fields_are_normalized_and_bounded(self):
        scene = normalize_scene({
            "layout": "process_flow",
            "flow_steps": ["  先發起交易  ", "驗證簽章", "寫入區塊", "多餘步驟", "第六步", "不應保留"],
        }, 1)
        self.assertEqual(scene["layout"], "process_flow")
        self.assertEqual(scene["flow_steps"], ["先發起交易", "驗證簽章", "寫入區塊", "多餘步驟"])

    def test_invalid_layout_and_non_list_flow_steps_fall_back_safely(self):
        scene = normalize_scene({"layout": "teleport", "flow_steps": "step one"}, 1)
        self.assertEqual(scene["layout"], "")
        self.assertEqual(scene["flow_steps"], [])

    def test_default_motion_varies_across_scenes(self):
        motions = [normalize_scene({}, index)["motion"] for index in range(1, 6)]
        self.assertEqual(motions, ["slow_zoom_in", "pan_left", "slow_zoom_out", "pan_right", "parallax"])

    def test_default_scene_transitions_rotate_and_explicit_values_are_preserved(self):
        # 合理性 (j)：無章節欄位時只有第一幕是邊界（fade），其餘硬切；
        # 章節換值才再轉場，對比版型 wipe。顯式指定保留。
        scenes = normalize_storyboard([{}, {}, {}, {}, {"transition": "cut"}])["scenes"]
        self.assertEqual(
            [item["transition"] for item in scenes],
            ["fade", "cut", "cut", "cut", "cut"],
        )
        chaptered = normalize_storyboard([
            {"chapter": "盤面"}, {"chapter": "盤面"},
            {"chapter": "資金", "layout": "comparison"}, {"chapter": "資金"},
        ])["scenes"]
        self.assertEqual(
            [item["transition"] for item in chaptered],
            ["fade", "cut", "wipe", "cut"],
        )

    def test_storyboard_has_version_and_scene_count(self):
        storyboard = normalize_storyboard([
            {"title": "鏈上資金流向", "visual_type": "vector"},
            {"title": "交易所流入", "visual_type": "chart"},
        ])
        self.assertEqual(storyboard["schema_version"], STORYBOARD_VERSION)
        self.assertEqual(storyboard["scene_count"], 2)
        self.assertEqual([item["scene_id"] for item in storyboard["scenes"]], [1, 2])
        self.assertEqual(storyboard["scenes"][0]["visual_type"], "broll")

    def test_apply_storyboard_preserves_existing_slide_fields_and_adds_fallback(self):
        slides = [{"title": "比特幣礦工成本", "body": "礦工收入與成本變化"}]
        storyboard = apply_storyboard(
            slides,
            fallback_query_builder=lambda slide: "bitcoin mining economics",
        )
        self.assertEqual(slides[0]["body"], "礦工收入與成本變化")
        self.assertEqual(slides[0]["visual_query"], "bitcoin mining economics")
        self.assertEqual(slides[0]["broll_query"], "bitcoin mining economics")
        self.assertEqual(storyboard["scene_count"], 1)

    def test_storyboard_carries_validated_editorial_design_fields(self):
        storyboard = normalize_storyboard([{
            "title": "BTC 關鍵數據",
            "layout_type": "metric_cards",
            "highlight_keywords": ["BTC", "MVRV"],
            "visual_elements": {"cards": [{"label": "BTC", "value": "$90,000", "trend": "+2%"}]},
        }])
        scene = storyboard["scenes"][0]
        self.assertEqual(storyboard["schema_version"], 6)
        self.assertEqual(scene["layout_type"], "metric_cards")
        self.assertTrue(scene["_layout_type_explicit"])
        self.assertEqual(scene["highlight_keywords"], ["BTC", "MVRV"])
        self.assertEqual(scene["visual_elements"]["cards"][0]["label"], "BTC")

    def test_fallback_builder_failure_does_not_break_normalization(self):
        def broken(_slide):
            raise RuntimeError("not available")
        storyboard = normalize_storyboard([{"title": "測試"}], fallback_query_builder=broken)
        self.assertEqual(storyboard["scenes"][0]["visual_query"], "")


if __name__ == "__main__":
    unittest.main()
