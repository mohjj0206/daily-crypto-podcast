"""2026-12-22 日報 renderer 根因回歸測試。

根因清單：thermometer bulb 210px 溢出＋abs 負值、標題 fallback
內圖重複、renderer 分組跨主題、planner 優先 index_gauge 致字幕
資金費率畫面恐懼、choose_overlay 選非 v2 技巧畫不出卻記
applied、主持 214px 太小、無數值空白幕。
"""
import unittest

from PIL import Image

from media.avatar_compositor import host_layout
from media.scene_engine import charts as chart_mod
from media.scene_engine import presentation as pres
from media.scene_engine.numbers import extract_numbers
from media.scene_engine.planner import _chart_spec, plan_scenes
from media.scene_engine.renderer import _group_segments
from media.v2_overlay import V2_TECHNIQUES, apply_v2_overlay_png
from presentation_techniques import (
    choose_overlay_techniques, drawable_overlay_techniques)


class TestThermometer(unittest.TestCase):
    def test_bulb_inside_safe_rect_with_margin(self):
        spec = {"chart_type": "index_gauge", "title_zh": "恐懼貪婪指數",
                "series": [{"label": "恐懼貪婪指數", "value": 12,
                            "display": "12", "highlight": True}]}
        img = pres.render_presentation(
            spec, {"chart_type": "thermometer", "layout": "full"})
        # bulb 區（x 約 498..642）不得有像素溢出 SAFE_RECT 下緣
        y1 = pres.SAFE_RECT[3]
        overflow = sum(
            1 for y in range(y1 + 1, pres.SUBTITLE_TOP - 10)
            for x in range(450, 720)
            if img.getpixel((x, y)) != chart_mod.BG)
        self.assertEqual(overflow, 0)

    def test_negative_funding_never_thermometer_or_gauge(self):
        spec = {"title_zh": "資金費率",
                "series": [{"label": "資金費率", "value": -0.01,
                            "display": "-0.01%", "highlight": True}]}
        self.assertNotIn("thermometer", pres.KIND_PRESENTATIONS["single"])
        for hist in ([], [{"combos": ["number_impact/full",
                                      "full_bigtext/full",
                                      "bignum_cards/full"]}]):
            pick = pres.choose_presentation(spec, hist, [])
            self.assertNotIn(pick["chart_type"],
                             ("thermometer", "gauge_arc", "index_gauge",
                              "progress_ring"))

    def test_out_of_range_index_not_gauge(self):
        spec = {"chart_type": "index_gauge", "title_zh": "指數",
                "series": [{"label": "指數", "value": 18000,
                            "display": "18000", "highlight": True}]}
        pick = pres.choose_presentation(spec, [], [])
        self.assertNotIn(pick["chart_type"],
                         ("thermometer", "gauge_arc", "index_gauge",
                          "progress_ring"))


class TestTitleDedupAndNoValue(unittest.TestCase):
    def test_inner_chart_without_header(self):
        spec = {"chart_type": "bar_compare", "title_zh": "漲跌幅比較",
                "series": [{"label": "比特幣漲幅", "value": 1.0,
                            "display": "+1%"},
                           {"label": "以太幣漲幅", "value": 2.0,
                            "display": "+2%"}],
                "source_note": "幣圈報報整理"}
        inner = chart_mod._render_chart_image(spec, include_header=False)
        # header 區（標題列）全為底色：標題只由外層 canvas 畫一次
        header_pixels = sum(
            1 for y in range(50, 170) for x in range(60, 1200)
            if inner.getpixel((x, y)) != chart_mod.BG)
        self.assertEqual(header_pixels, 0)

    def test_no_value_not_blank(self):
        for series in ([], [{"label": "資金費率", "value": None,
                             "display": "費率貼地"}]):
            spec = {"title_zh": "資金費率", "series": series}
            img = pres.render_presentation(
                spec, {"chart_type": "bar_compare", "layout": "full"})
            non_bg = sum(1 for px in img.getdata()
                         if px != chart_mod.BG)
            self.assertGreater(non_bg, 5000)


class TestBeatSelection(unittest.TestCase):
    def test_funding_beat_not_fear_gauge(self):
        text = "比特幣資金費率-0.01%，恐懼貪婪指數只有12"
        numbers = extract_numbers(text)
        spec = _chart_spec(numbers, {"text": text,
                                     "slide_title": "資金費率"})
        self.assertIsNotNone(spec)
        self.assertNotEqual(spec["chart_type"], "index_gauge")
        self.assertIn("資金費率", spec["title_zh"])
        self.assertEqual(spec["series"][0]["value"], -0.01)

    def test_fear_beat_still_gauge(self):
        text = "恐懼貪婪指數只有12，市場極度恐懼"
        spec = _chart_spec(extract_numbers(text),
                           {"text": text, "slide_title": "市場情緒"})
        self.assertEqual(spec["chart_type"], "index_gauge")
        self.assertEqual(spec["series"][0]["value"], 12.0)

    def test_grouping_splits_cross_slide_and_topic(self):
        dialogues = [("女", "資金費率貼地，槓桿很乾淨"),
                     ("男", "恐懼貪婪指數只有十二，情緒極度恐懼")]
        groups = _group_segments(dialogues, [3.0, 3.0], [1, 2])
        self.assertEqual(len(groups), 2)
        # 同 slide 跨主題也拆
        groups = _group_segments(dialogues, [3.0, 3.0], [1, 1])
        self.assertEqual(len(groups), 2)
        # 同 slide 同主題短句仍併幕
        same = [("女", "資金費率貼地"), ("男", "槓桿也很乾淨")]
        self.assertEqual(len(_group_segments(same, [3.0, 3.0], [1, 1])), 1)

    def test_plan_scene_funding_not_fear(self):
        scenes = plan_scenes(
            [{"speaker": "female", "duration_sec": 10.0,
              "slide_title": "資金費率",
              "text": "比特幣資金費率-0.01%，恐懼貪婪指數只有12"}],
            None)
        scene = scenes[0]
        spec = scene.get("chart_spec") or {}
        self.assertNotEqual(spec.get("chart_type"), "index_gauge")
        pres_pick = scene.get("presentation") or {}
        self.assertNotIn(pres_pick.get("chart_type"),
                         ("thermometer", "gauge_arc", "index_gauge"))


class TestOverlayDrawableOnly(unittest.TestCase):
    def test_choose_only_drawable_v2(self):
        hist = [{"combos": [f"{t}/overlay" for t in V2_TECHNIQUES]}]
        picks = choose_overlay_techniques(hist, count=3)
        self.assertTrue(all(p in V2_TECHNIQUES for p in picks), picks)
        self.assertEqual(set(drawable_overlay_techniques()),
                         set(V2_TECHNIQUES))

    def test_non_v2_not_applied_pixel_verified(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "card.png")
            Image.new("RGB", (1920, 1080), (20, 30, 50)).save(path)
            before = open(path, "rb").read()
            self.assertFalse(apply_v2_overlay_png(
                path, ["full_frame_material"], {"slide_title": "x"}))
            self.assertEqual(open(path, "rb").read(), before)
            self.assertTrue(apply_v2_overlay_png(
                path, ["v2_banter_listener_badge"], {"slide_title": "x"}))
            self.assertNotEqual(open(path, "rb").read(), before)


class TestHostLayout(unittest.TestCase):
    def test_host_310_not_covering_subtitle(self):
        size, cat_x, dog_x, y = host_layout(1920, 1080)
        self.assertEqual(size, 310)
        self.assertLessEqual(y + size, 1080)
        # 日報字幕縮放後約 x 384..1536，主持在兩側不重疊
        self.assertLess(cat_x + size, 384)
        self.assertGreater(dog_x, 1536)


if __name__ == "__main__":
    unittest.main()
