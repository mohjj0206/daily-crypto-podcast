"""合理性 (j) 轉場×段落邏輯回歸（2026-12-26 下午審計）。

舊行為：resolve_slide_transition 依幕號 %4 輪替 fade/dissolve/wipe/cut，
每幕都轉場、與章節邊界無關。新行為：非邊界硬切、對比段 wipe、
時間推進 fade、一般章節 fade/dissolve 依章序輪替、顯式指定保留。
"""
import unittest

from media.slide_motion import (
    infer_transition_relation, resolve_slide_transition, transition_plan_reasons)
from media.storyboard import normalize_storyboard


class TransitionRationalityTests(unittest.TestCase):
    def test_non_boundary_always_cut(self):
        for index in range(1, 13):
            self.assertEqual(resolve_slide_transition(index), "cut")
            self.assertEqual(
                resolve_slide_transition(index, "auto", relation="contrast"), "cut")

    def test_boundary_relation_mapping(self):
        self.assertEqual(resolve_slide_transition(
            5, chapter_boundary=True, relation="contrast"), "wipe")
        self.assertEqual(resolve_slide_transition(
            5, chapter_boundary=True, relation="counterpoint"), "wipe")
        self.assertEqual(resolve_slide_transition(
            5, chapter_boundary=True, relation="time"), "fade")
        self.assertEqual(resolve_slide_transition(
            5, chapter_boundary=True, chapter_index=1), "fade")
        self.assertEqual(resolve_slide_transition(
            9, chapter_boundary=True, chapter_index=2), "dissolve")
        self.assertEqual(resolve_slide_transition(
            9, chapter_boundary=True, chapter_index=3), "fade")

    def test_explicit_transition_preserved(self):
        self.assertEqual(resolve_slide_transition(3, "wipe"), "wipe")
        self.assertEqual(resolve_slide_transition(3, "fade"), "fade")

    def test_relation_inference(self):
        self.assertEqual(infer_transition_relation({"layout": "comparison"}), "contrast")
        self.assertEqual(infer_transition_relation({"role": "counterpoint"}), "contrast")
        self.assertEqual(infer_transition_relation({"layout": "timeline_steps"}), "time")
        self.assertIsNone(infer_transition_relation({"layout": "data"}))

    def test_storyboard_chapter_boundaries(self):
        slides = [
            {"title": "開場", "chapter": "盤面"},
            {"title": "盤面續", "chapter": "盤面"},
            {"title": "對照", "chapter": "資金", "layout": "comparison"},
            {"title": "資金續", "chapter": "資金"},
            {"title": "結論", "chapter": "結論"},
        ]
        scenes = normalize_storyboard(slides)["scenes"]
        self.assertEqual([s["chapter_boundary"] for s in scenes],
                         [True, False, True, False, True])
        self.assertEqual(scenes[1]["transition"], "cut")
        self.assertEqual(scenes[2]["transition"], "wipe")
        self.assertEqual(scenes[3]["transition"], "cut")
        self.assertIn(scenes[4]["transition"], {"fade", "dissolve"})
        self.assertEqual(transition_plan_reasons(scenes), [])

    def test_plan_reasons_flags_non_boundary(self):
        reasons = transition_plan_reasons([
            {"transition": "fade", "chapter_boundary": True},
            {"transition": "wipe", "chapter_boundary": False},
            {"transition": "cut", "chapter_boundary": False},
        ])
        self.assertEqual(reasons, ["scene2:non_boundary_transition:wipe"])


if __name__ == "__main__":
    unittest.main()
