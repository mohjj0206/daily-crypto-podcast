"""2026-12-22 早上寫死審計迴歸：假輪替/選了畫不出/不可選修復。"""
import pathlib
import unittest

from media.presentation_capability import resolve_story_line
from media.scene_engine.presentation import classify_data
from media.shorts_layout import (
    SHORTS_LAYOUT_VARIANTS, choose_shorts_layout)

ROOT = pathlib.Path(__file__).resolve().parents[1]


class TestHardcodedAuditMorning(unittest.TestCase):
    def test_shorts_layout_history_actually_rotates(self):
        hist = [{"date": "d1", "combos": ["layout:data_card_bottom/shorts"]}]
        pick = choose_shorts_layout("data", history=hist)
        self.assertNotEqual(pick, "data_card_bottom")
        # 連跑多集：版型覆蓋全部 data 變體、相鄰不重複
        hist, picks = [], []
        for ep in range(10):
            p = choose_shorts_layout("data", history=hist)
            picks.append(p)
            hist.append({"date": f"sim-{ep}",
                         "combos": [f"layout:{p}/shorts"]})
        self.assertEqual(set(picks), set(SHORTS_LAYOUT_VARIANTS["data"]))
        self.assertTrue(all(a != b for a, b in zip(picks, picks[1:])))

    def test_every_shorts_variant_has_css(self):
        src = (ROOT / "media/short_renderer.py").read_text(
            encoding="utf-8")
        for variants in SHORTS_LAYOUT_VARIANTS.values():
            for name in variants:
                self.assertIn(f".layout-{name} .panel", src, name)

    def test_events_and_trend_reachable(self):
        self.assertEqual(classify_data({
            "kind_hint": "text",
            "events": [{"label": "a"}, {"label": "b"}],
            "series": [{"value": None}, {"value": None}]}), "events")
        self.assertEqual(classify_data({"series": [
            {"value": v, "time_label": f"d{i}"}
            for i, v in enumerate([1, 2, 3])]}), "trend")
        self.assertEqual(classify_data({
            "is_share": True,
            "series": [{"value": 30}, {"value": 20}]}), "share")

    def test_beginner_line_resolves(self):
        self.assertEqual(resolve_story_line("beginner"), "beginner")

    def test_overlay_passed_to_spec_at_call_sites(self):
        for rel in ("media/story_slides.py", "media/tutorial_cards.py",
                    "media/short_renderer.py",
                    "scripts/build_laomo_segment.py"):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("overlay_techniques", src, rel)
            self.assertTrue(
                '["overlay_techniques"]' in src
                or '["overlay_techniques"] =' in src, rel)

    def test_no_stale_default_hook_numbers(self):
        src = (ROOT / "video_engine_v2/shorts_builder.py").read_text(
            encoding="utf-8")
        self.assertNotIn("$47K", src)
        self.assertNotIn("3.13", src)


if __name__ == "__main__":
    unittest.main()
