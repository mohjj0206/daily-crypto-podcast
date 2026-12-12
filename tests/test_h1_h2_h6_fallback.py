"""H1/H2/H6 tests: native fallback routing, thermometer gauge fallback,
comparison/document payloads, cat laugh reaction and emotion intervals.

Run 48919217824 root causes: R1 evidence 5-line guard throw, R2 gate
mismatch (covered in test_broll_engine.py), R3 brightness/stillness.
"""

import json
import os
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class FallbackPageTests(unittest.TestCase):
    def test_thermometer_scene_gets_gauge_chart_spec(self):
        from scripts.story_pages import prepare_native_fallback_page

        page = {
            "layout": "evidence",
            "big": "MVRV 是溫度計",
            "visual_query": "thermometer gauge temperature measurement analog dial",
            "lines": ["平均虧損：熊市末段常出現"],
        }
        fallback = prepare_native_fallback_page(page)
        self.assertEqual(
            (fallback.get("chart_spec") or {}).get("kind"), "thermometer_gauge"
        )
        self.assertEqual(fallback.get("_visual_asset_source"), "native")
        self.assertIsNone(fallback.get("_visual_asset_path"))

    def test_non_thermometer_scene_gets_no_chart_spec(self):
        from scripts.story_pages import prepare_native_fallback_page

        page = {
            "layout": "evidence",
            "big": "MVRV 只看全市場平均",
            "visual_query": "bitcoin chart on screen",
            "lines": ["MVRV 只看全市場平均"],
        }
        fallback = prepare_native_fallback_page(page)
        self.assertIsNone(fallback.get("chart_spec"))

    def test_long_evidence_body_reroutes_to_document(self):
        from scripts.story_pages import prepare_native_fallback_page

        long_body = "這是一段很長的證據內文，" * 20
        page = {"layout": "evidence", "body": long_body, "lines": []}
        fallback = prepare_native_fallback_page(page)
        self.assertEqual(fallback.get("layout"), "document")

    def test_short_evidence_body_stays_evidence(self):
        from scripts.story_pages import prepare_native_fallback_page

        page = {"layout": "evidence", "body": "短內文", "lines": ["短內文"]}
        fallback = prepare_native_fallback_page(page)
        self.assertEqual(fallback.get("layout"), "evidence")

    def test_thermometer_gauge_renders_from_fallback_spec(self):
        from media.native_charts import resolve_native_chart
        from scripts.story_pages import prepare_native_fallback_page

        page = prepare_native_fallback_page({
            "layout": "evidence",
            "big": "MVRV 是溫度計",
            "visual_query": "thermometer gauge temperature",
        })
        with tempfile.TemporaryDirectory() as directory:
            resolved = resolve_native_chart(page, directory)
            self.assertIsNotNone(resolved)
            self.assertTrue(os.path.isfile(resolved["chart_path"]))
            self.assertGreater(os.path.getsize(resolved["chart_path"]), 10000)


class ComparisonPayloadTests(unittest.TestCase):
    def test_range_chart_becomes_big_numbers_and_conclusion(self):
        from media.revideo_renderer import _scene_payload

        scene = {
            "layout": "comparison",
            "range_chart": {
                "edge_left": "＜1",
                "edge_right": "＞3.5",
                "zones": [{"label": "平均虧損"}, {"label": "溫和獲利"}],
            },
            "lines": ["平均虧損：熊市末段常出現", "極端獲利：頂部常出現"],
        }
        payload = _scene_payload(scene, 60.0, media_role="native")
        self.assertEqual(payload["leftBigNumber"], "＜1")
        self.assertEqual(payload["rightBigNumber"], "＞3.5")
        self.assertIn("平均虧損", payload["conclusionBar"])

    def test_document_layout_builds_paragraphs_with_reveal_times(self):
        from media.revideo_renderer import _scene_payload

        scene = {
            "layout": "document",
            "lines": ["第一段文字", "第二段文字"],
        }
        payload = _scene_payload(
            scene, 60.0, reveal_seconds=[2.0, 5.0], media_role="native"
        )
        self.assertEqual(len(payload["paragraphs"]), 2)
        self.assertEqual(payload["paragraphs"][0]["revealAt"], 2.0)
        self.assertEqual(payload["paragraphs"][1]["text"], "第二段文字")


class LayoutAssignTests(unittest.TestCase):
    def test_range_chart_evidence_becomes_comparison(self):
        from media.story_slides import assign_story_layouts

        slides = [
            {"layout": "evidence", "big": "MVRV 是溫度計",
             "range_chart": {"edge_left": "＜1", "edge_right": "＞3.5"}},
        ]
        assign_story_layouts(slides)
        self.assertEqual(slides[0]["layout"], "comparison")

    def test_plain_evidence_stays_evidence(self):
        from media.story_slides import assign_story_layouts

        slides = [{"layout": "evidence", "big": "MVRV 只看平均"}]
        assign_story_layouts(slides)
        self.assertEqual(slides[0]["layout"], "evidence")


class CatLaughReactionTests(unittest.TestCase):
    def test_joke_trigger_schedules_cat_laugh_only(self):
        from media.emotional_reactions import build_reaction_intervals

        events = [{"start": 10.0, "end": 14.0, "text": "哈哈，這個冷笑話不錯吧。"}]
        speakers = {"F": [(10.0, 14.0)], "M": []}
        result = build_reaction_intervals(events, speakers)
        self.assertEqual(len(result["cat_laugh"]), 1)
        self.assertEqual(result["cat_laugh"][0]["scenario"], "joke")
        self.assertEqual(result["cat"], [])
        self.assertEqual(result["dog"], [])

    def test_plain_text_schedules_no_laugh(self):
        from media.emotional_reactions import build_reaction_intervals

        events = [{"start": 10.0, "end": 14.0, "text": "MVRV 低於 1 不保證見底。"}]
        speakers = {"F": [(10.0, 14.0)], "M": []}
        result = build_reaction_intervals(events, speakers)
        self.assertEqual(result["cat_laugh"], [])

    def test_joke_cat_reaction_asset_exists_in_library(self):
        from media.host_expressions import expression_for, MISSING_EXPRESSIONS

        entry = expression_for("joke", "cat")
        self.assertTrue(entry["reaction_exists"])
        self.assertTrue(entry["reaction_asset"].endswith("cat_laugh_react.mp4"))
        self.assertTrue(os.path.isfile(
            os.path.join(REPO_ROOT, entry["reaction_asset"])
        ))
        # Dog still has no laugh clip; it must stay listed as missing.
        self.assertTrue(any(
            item["scenario"] == "joke" and item["host"] == "dog"
            for item in MISSING_EXPRESSIONS
        ))
        self.assertFalse(any(
            item["scenario"] == "joke" and item["host"] == "cat"
            for item in MISSING_EXPRESSIONS
        ))

    def test_generated_library_manifest_lists_laugh_clip(self):
        manifest_path = os.path.join(
            REPO_ROOT, "assets", "generated", "MANIFEST.json"
        )
        with open(manifest_path, encoding="utf-8") as handle:
            manifest = json.load(handle)
        asset_ids = [asset["asset_id"] for asset in manifest["assets"]]
        self.assertIn("cat_laugh_react", asset_ids)


class EmotionIntervalTests(unittest.TestCase):
    def test_excited_segment_becomes_emotion_interval(self):
        from media.emotional_reactions import build_emotion_intervals

        events = [{"start": 20.0, "end": 24.0, "text": "比特幣突破歷史新高了！"}]
        speakers = {"F": [(20.0, 24.0)], "M": []}
        result = build_emotion_intervals(events, speakers)
        self.assertEqual(len(result["cat"]), 1)
        self.assertEqual(result["cat"][0]["emotion"], "excited")
        self.assertEqual(result["dog"], [])

    def test_serious_segment_gets_no_transform(self):
        from media.emotional_reactions import build_emotion_intervals

        events = [{"start": 30.0, "end": 34.0, "text": "風險仍然存在，要謹慎看待。"}]
        speakers = {"F": [(30.0, 34.0)], "M": []}
        result = build_emotion_intervals(events, speakers)
        self.assertEqual(result, {"cat": [], "dog": []})


if __name__ == "__main__":
    unittest.main()
