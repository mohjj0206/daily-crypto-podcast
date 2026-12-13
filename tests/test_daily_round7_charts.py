"""Daily 第七輪：數據圖表上屏＋空框密度＋像素 occupancy 量測。

根因（第六輪 run 49162120923）：Muse 快取劇本 visual_slides 只有
title／body，沒有 chart／chart_spec／visual_type，chart_bars.png／
chart_dual.png 生成了卻 0 張進時間軸；空框模板佔正文 54.1%；
visual_occupancy not_checked、empty_box 自報 69s 對實測 283.4s。
舊程式對照：本檔在 ba86d42 應失敗（無 assign_daily_data_charts、
fill 不指派圖表、synthesize 標題重播、visual_qa 無像素 occupancy）。
"""
import unittest

import presentation
from media.production_quality_audit import audit_production_quality
from media.revideo_renderer import _scene_payload, _select_source_media
from media.visual_qa import analyze_frame_samples


def _claude_cache_slides():
    """Muse 快取劇本形狀：只有 title／body，沒有任何圖表欄位。"""
    return [
        {"title": "比特幣47,995美元，槓桿洗掉一百億"},
        {"title": "恐懼貪婪指數7：極度恐懼"},
        {"title": "塞勒帳面虧損約240億美元"},
        {"title": "穩定幣規則定案，明年1月生效"},
        {"title": "BTC RSI跌到11，歷史超賣區"},
        {"title": "六大主流幣24H漲跌幅分化"},
        {"title": "今日結論：洗乾淨，還沒轉強"},
    ]


_SCRIPT = "\n".join([
    "女：[SLIDE_1]比特幣站回47,995美元，槓桿多單爆倉逾一百億美元，價格先止血。",
    "男：[SLIDE_2]恐懼貪婪指數只剩7，市場情緒還在極度恐懼，比特幣價格沒有跟上。",
    "女：[SLIDE_3]塞勒帳面虧損約240億美元，比特幣跌破成本價，壓力還在。",
    "男：[SLIDE_4]穩定幣規則定案，明年1月生效，穩定幣總市值是觀察重點。",
    "女：[SLIDE_5]BTC的RSI跌到11，進入歷史超賣區，超賣不等於見底。",
    "男：[SLIDE_6]六大主流幣24H漲跌幅分化，資金輪動還沒有方向。",
    "女：[SLIDE_7]今日結論，比特幣價格洗乾淨了，但還沒轉強，支撐要守住。",
])


class DataChartAssignmentTest(unittest.TestCase):
    def test_fill_assigns_charts_to_claude_cache_slides(self):
        slides = presentation.fill_slide_bodies_from_narration(
            _claude_cache_slides(), _SCRIPT)
        chart_slides = [s for s in slides if s.get("chart")]
        self.assertGreaterEqual(len(chart_slides), 3, slides)
        for slide in chart_slides:
            self.assertTrue(slide.get("chart_spec"), slide)
            self.assertEqual(slide.get("layout"), "chart_spotlight", slide)
            if slide["chart"] in presentation._DATA_CHART_TYPES:
                self.assertEqual(slide.get("visual_type"), "chart", slide)
        by_title = {s["title"]: s for s in slides}
        self.assertEqual(
            by_title["穩定幣規則定案，明年1月生效"]["chart_spec"]["dataset"],
            "stablecoin_mcap")
        self.assertEqual(
            by_title["BTC RSI跌到11，歷史超賣區"]["chart"], "btc_rsi")
        self.assertEqual(
            by_title["六大主流幣24H漲跌幅分化"]["chart"], "bars")

    def test_chart_slide_selects_chart_media_not_broll(self):
        slides = presentation.fill_slide_bodies_from_narration(
            _claude_cache_slides(), _SCRIPT)
        chart_slide = next(s for s in slides if s.get("visual_type") == "chart")
        # main_renderer 組裝的 slide_data 形狀：chart_path 來自 chart_paths
        # 對應 ctype，_visual_asset_path 指向同一張圖。
        scene = {
            "title": chart_slide["title"], "body": chart_slide.get("body") or "",
            "layout": chart_slide["layout"], "visual_type": "chart",
            "chart_path": "chart_bars.png",
            "_visual_asset_path": "chart_bars.png",
            "_visual_asset_source": "native",
        }
        source_media, media_role = _select_source_media(scene, None)
        self.assertEqual(media_role, "chart")
        self.assertEqual(source_media, "chart_bars.png")
        payload = _scene_payload(scene, 15.0, media_path="/production-assets/x.png",
                                 media_role=media_role)
        self.assertEqual(payload["mediaRole"], "chart")

    def test_floor_guarantees_two_charts_without_keywords(self):
        slides = [{"title": "參議院表決通過", "body": "法案通過，危機解除"},
                  {"title": "高盛撤回申請", "body": "機構態度轉趨保守"},
                  {"title": "本週觀察清單", "body": "等待數據公布"},
                  {"title": "機構動向整理", "body": "公開文件陸續公布"},
                  {"title": "今日結論整理", "body": "證據仍待確認"}]
        assigned = presentation.assign_daily_data_charts(slides)
        self.assertGreaterEqual(len(assigned), 2, assigned)

    def test_split_continuation_does_not_repeat_chart(self):
        slides = presentation.fill_slide_bodies_from_narration(
            _claude_cache_slides()[:2],
            "\n".join(_SCRIPT.splitlines()[:2]))
        # 每頁口播 40 秒 → 必須拆頁；續頁應輪替不同圖表而非空框。
        durations = [40.0, 40.0]
        new_slides, _anchors, report = presentation.split_long_slide_pages(
            slides, dialogue_durations=durations,
            slide_anchors=[0.0, 1.0], total_speech_duration=80.0)
        self.assertTrue(all(hold <= 30.0 for hold in report["holds_after"]),
                        report)
        continuations = [s for s in new_slides if s.get("_split_page")]
        self.assertTrue(continuations, new_slides)
        for page in continuations:
            # 續頁不得繼承原頁圖表連放同一張圖，也不得是空版型。
            self.assertNotEqual(page.get("visual_type"), "chart", page)
            self.assertNotIn("chart_path", page)
            self.assertTrue(page.get("_split_visual_variant"), page)
        chart_pages = [s for s in new_slides if s.get("visual_type") == "chart"]
        self.assertGreaterEqual(len(chart_pages), 1, new_slides)


class EmptyBoxContentTest(unittest.TestCase):
    def test_news_highlight_is_not_title_replay(self):
        elements = presentation.synthesize_visual_elements(
            "news_highlight", "參議院82比14，關門危機解除",
            "參議院以82比14通過法案\n政府關門危機解除\n市場先鬆一口氣\n後續看眾議院表決",
            {})
        self.assertNotEqual(elements.get("headline"),
                            "參議院82比14，關門危機解除", elements)
        self.assertNotIn(elements.get("source"), ("幣看深潛", "幣圈報報"))
        self.assertTrue(elements.get("excerpt"), elements)
        self.assertTrue(elements.get("supporting_points"), elements)

    def test_metric_spotlight_gets_context_and_comparison(self):
        elements = presentation.synthesize_visual_elements(
            "metric_spotlight", "塞勒帳面虧損約240億美元",
            "帳面虧損約240億美元\n平均成本高於現價\n持倉成本約13.1%溢價",
            {})
        self.assertIn("240億", str(elements.get("value")), elements)
        self.assertTrue(elements.get("context"), elements)
        self.assertIn("13.1%", str(elements.get("comparison_value")), elements)


def _frame(width, height, painter):
    pixels = bytearray(width * height * 3)
    for y in range(height):
        for x in range(width):
            red, green, blue = painter(x, y)
            offset = (y * width + x) * 3
            pixels[offset:offset + 3] = bytes((red, green, blue))
    return bytes(pixels)


class PixelOccupancyTest(unittest.TestCase):
    WIDTH, HEIGHT = 160, 90

    def _empty_box_frame(self):
        # 藍灰空框：canvas #1a2c47＋card #3a4f6e＋一小段文字（luma 約 42，
        # 舊法 luma<30 會漏掉，正是第六輪自報 69s 的來源）。
        def painter(x, y):
            if 55 <= x <= 105 and 40 <= y <= 44:
                return (240, 240, 240)
            if 20 <= x <= 140 and 18 <= y <= 72:
                return (58, 79, 110)
            return (26, 44, 71)
        return _frame(self.WIDTH, self.HEIGHT, painter)

    def _chart_frame(self):
        def painter(x, y):
            if y == 70 - (x * 50 // self.WIDTH) or x % 16 == 0 or y % 15 == 0:
                return (14, 116, 144)
            if 8 <= y <= 14 and 8 <= x <= 90 and (x // 4) % 2:
                return (15, 30, 51)
            return (242, 245, 249)
        return _frame(self.WIDTH, self.HEIGHT, painter)

    def test_blue_grey_empty_box_is_measured(self):
        frames = self._empty_box_frame() * 6 + self._chart_frame() * 6
        result = analyze_frame_samples(
            frames, width=self.WIDTH, height=self.HEIGHT,
            sample_interval_seconds=3.0)
        self.assertGreater(result["empty_box_like_seconds_total"], 0, result)
        occupancy = result["visual_occupancy"]
        self.assertEqual(occupancy["status"], "measured", occupancy)
        self.assertEqual(occupancy["empty_box_frame_count"], 6, occupancy)
        self.assertGreater(occupancy["mean_grid_occupancy_ratio"], 0, occupancy)

    def test_light_chart_is_not_empty_box(self):
        result = analyze_frame_samples(
            self._chart_frame() * 6, width=self.WIDTH, height=self.HEIGHT,
            sample_interval_seconds=3.0)
        self.assertEqual(result["empty_box_like_seconds_total"], 0.0, result)
        self.assertGreater(result["average_luma"], 150, result)

    def test_audit_uses_pixel_occupancy_and_honest_not_checked(self):
        frames = self._empty_box_frame() * 10
        qa = analyze_frame_samples(
            frames, width=self.WIDTH, height=self.HEIGHT,
            sample_interval_seconds=3.0)
        result = audit_production_quality(
            {"pipeline": "daily", "extra": {}},
            {"rendered_visual_qa": qa}, enable_asr=False)
        occupancy = result["dimensions"]["visual_occupancy"]
        self.assertEqual(occupancy["measurement"], "pixel_grid_occupancy",
                         occupancy)
        self.assertEqual(occupancy["status"], "review", occupancy)
        self.assertGreater(occupancy["empty_box_like_seconds_total"], 0,
                           occupancy)

        result = audit_production_quality(
            {"pipeline": "daily", "extra": {}}, {}, enable_asr=False)
        occupancy = result["dimensions"]["visual_occupancy"]
        self.assertEqual(occupancy["status"], "not_checked", occupancy)
        self.assertIn("reason", occupancy)


if __name__ == "__main__":
    unittest.main()
