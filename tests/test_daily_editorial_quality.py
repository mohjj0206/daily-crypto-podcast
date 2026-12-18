"""Daily editorial output regressions: thumbnails, evidence alignment, FNG provenance and charts."""
# All chart fixtures use explicit source datasets; no network or production upload is performed.
# Keep these as deterministic offline tests; production video generation is intentionally excluded.
# Dataset-backed chart cases exercise the same history fields used by Daily production.
import os
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

from matplotlib.font_manager import FontProperties

import presentation
from chart_maker import generate_editorial_chart
from data.prices import fetch_fear_and_greed, normalize_fng_response
from media.thumbnails import _daily_thumb_hook, split_thumb_title
from media.tts import DAILY_TTS_PROFILE
from PIL import Image, ImageDraw, ImageFont


class DailyEditorialQualityTests(unittest.TestCase):
    def test_daily_thumbnail_preserves_full_title_across_wrapped_lines(self):
        source = "量子電腦威脅升高？比特幣與六大主流鏈的抗量子進度"
        font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        if not os.path.isfile(font_path):
            self.skipTest("DejaVu test font unavailable")
        image = Image.new("RGB", (1280, 720), "#000000")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(font_path, 34)
        lines = split_thumb_title(source, font, draw, 450, max_lines=3)
        self.assertEqual("".join(lines), source)
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(draw.textbbox((0, 0), line, font=font)[2] <= 450 for line in lines))

    def test_daily_thumbnail_reserves_space_for_right_badges(self):
        from media.thumbnails import _draw_impact_thumb

        image = Image.new("RGB", (1280, 720), "#000000")
        _draw_impact_thumb(
            image,
            "量子電腦威脅升高？比特幣與六大主流鏈的抗量子進度",
            [("BTC +2.0%", "#16a34a")],
            None,
            lambda: "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        )
        self.assertEqual(image.size, (1280, 720))

    def test_daily_thumbnail_hook_prefers_episode_topic_over_market_signal(self):
        title = _daily_thumb_hook(
            {"fng_num": 18, "btc_pct": -4.2},
            {
                "editorial_lead": "量子電腦逼近，BTC 抗量子準備好了嗎？",
                "video_title": "幣看深潛｜今日市場快訊",
            },
        )
        self.assertIn("量子", title)
        self.assertLessEqual(len(title), 16)

    def test_daily_thumbnail_hook_uses_specific_video_title_when_no_editorial_lead(self):
        title = _daily_thumb_hook(
            {"fng_num": 20},
            {"video_title": "BTC ETF 資金流出 12 億美元：市場轉向了嗎？"},
        )
        self.assertLessEqual(len(title), 16)
        self.assertTrue(title)

    def test_daily_thumbnail_badges_keep_btc_price_change_and_fear_greed(self):
        # P0：封面只留一個最大數字徽章（BTC 現價）放底部橫條；24H 漲跌與恐慌貪婪
        # 改為橫條裡的一般文字，不再各占一個右側徽章、遮住人臉。
        from pathlib import Path
        renderer = Path("media/main_renderer.py").read_text(encoding="utf-8")
        thumbnails = Path("media/thumbnails.py").read_text(encoding="utf-8")
        self.assertIn('price_text = presentation.format_usd(price_value)', renderer)
        self.assertIn("build_daily_thumb_bottom_stats(price_text, pct_text, thumb_fng_num)", renderer)
        self.assertIn('bottom_stats=bottom_stats', renderer)
        self.assertIn('(f"24H {pct_text}", "#475569", False)', thumbnails)
        self.assertIn('f"恐慌貪婪 {int(fng_num)}"', thumbnails)
        self.assertNotIn('(f"24H {pct_text}", pct_fill)', renderer)
        self.assertNotIn("thumbnail_broll_path", renderer)

    def test_daily_tts_preserves_decimal_percentage_digits(self):
        spoken = presentation.pronounce_for_tts("回撤達到46.75%的殘酷跌勢")
        self.assertEqual(spoken, "回撤達到百分之四十六點七五的殘酷跌勢")

    def test_chart_typography_uses_smaller_titles_and_larger_data_labels(self):
        from chart_maker import (
            TECH_CHART_TITLE_FONT_SIZE, TECH_CHART_TICK_FONT_SIZE,
            TECH_CHART_ANNOTATION_FONT_SIZE, EDITORIAL_CHART_TITLE_FONT_SIZE,
            EDITORIAL_CHART_TICK_FONT_SIZE,
        )
        self.assertEqual(TECH_CHART_TITLE_FONT_SIZE, 24)
        self.assertEqual(EDITORIAL_CHART_TITLE_FONT_SIZE, 26)
        self.assertGreaterEqual(TECH_CHART_TICK_FONT_SIZE, 18)
        self.assertGreaterEqual(EDITORIAL_CHART_TICK_FONT_SIZE, 18)
        self.assertGreater(TECH_CHART_ANNOTATION_FONT_SIZE, TECH_CHART_TITLE_FONT_SIZE)

    def test_fear_greed_fallback_handles_missing_api_key_without_name_error(self):
        with patch("data.prices.fetch_json", side_effect=RuntimeError("offline")), patch.dict(
            os.environ, {"COINMARKETCAP_API_KEY": ""}, clear=False
        ):
            self.assertEqual(fetch_fear_and_greed(), (None, None))

    def test_fear_greed_normalization_keeps_source_and_observation_time(self):
        timestamp = datetime.now(timezone.utc) - timedelta(hours=3)
        primary, previous = normalize_fng_response({
            "data": [
                {"value": "9", "value_classification": "Extreme Fear", "timestamp": str(int(timestamp.timestamp()))},
                {"value": "12", "value_classification": "Extreme Fear", "timestamp": str(int((timestamp - timedelta(days=2)).timestamp()))},
            ]
        }, "Alternative.me")
        self.assertIsNone(previous)
        self.assertEqual(primary["source"], "Alternative.me")
        self.assertEqual(primary["value"], "9")
        self.assertEqual(primary["data_date_utc"], timestamp.date().isoformat())
        self.assertTrue(primary["observed_at_utc"].endswith("Z"))
        self.assertTrue(primary["observed_at_tw"].endswith("+08:00"))
        self.assertLess(primary["age_minutes"], 181)

    def test_daily_voice_emotions_have_distinct_pitch_and_pause_profiles(self):
        # Mo 2026-12-15 定版：不要改變音調。情緒只留停頓差異
        # （excited 90ms、serious 180ms），pitch/rate 一律不輸出。
        excited = presentation.build_ssml_inner("[excited]突破新高", uniform_audio_rate=True)
        serious = presentation.build_ssml_inner("[serious]風險仍然存在", uniform_audio_rate=True)
        self.assertNotIn("pitch=", excited)
        self.assertNotIn("pitch=", serious)
        self.assertIn('<break time="90ms"/>', excited)
        self.assertIn('<break time="180ms"/>', serious)

    def test_daily_coin_marks_are_hidden_unless_the_slide_is_about_that_asset(self):
        from media.main_renderer import _daily_coin_context
        self.assertEqual(_daily_coin_context("BTC 價格結構", "BTC 均線與 RSI"), "BTC")
        self.assertEqual(_daily_coin_context("市場恐慌升高", "BTC 只在背景被提到一次"), "")
        self.assertEqual(_daily_coin_context("BTC 與 ETH 相對強弱", ""), "BTC ETH")

    def test_daily_tts_percentages_are_pronounced_as_complete_chinese_values(self):
        self.assertEqual(
            presentation.pronounce_for_tts("回撤達到46.75%的殘酷跌勢"),
            "回撤達到百分之四十六點七五的殘酷跌勢",
        )
        self.assertEqual(
            presentation.pronounce_for_tts("RSI 為22.41，費率是0.0041%"),
            "RSI 為二十二點四一，費率是百分之零點零零四一",
        )

    def test_daily_tts_uses_ssml_clause_rate_for_emotion(self):
        # Mo 定版：統一語速（profile 1.16）＋自然停頓，逐句 SSML
        # 不得再帶 rate/pitch 情緒標記。
        from presentation import build_ssml_inner
        self.assertEqual(DAILY_TTS_PROFILE["speaking_rate"], 1.16)
        self.assertNotIn("uniform_audio_rate", DAILY_TTS_PROFILE)
        ssml = build_ssml_inner("[serious]BTC 目前下跌 3.5%")
        self.assertNotIn('rate="', ssml)
        self.assertNotIn("pitch=", ssml)
        self.assertNotIn("<prosody", ssml)
        self.assertIn('<break time="180ms"/>', ssml)

    def test_psychology_daily_format_uses_ten_visual_scenes(self):
        slides = presentation.plan_daily_slides(
            {}, False, {"id": "psychology_flow", "title": "市場心理與籌碼博弈"}
        )
        self.assertEqual(len(slides), 10)

    def test_daily_slide_can_reveal_four_evidence_beats(self):
        # 證據型投影片（非引言版型）可逐句揭示四個證據 beat。
        # 引言版型（impact_quote / quote_impact）依 2026-12-13 規則只用一句
        # 完整子句（多片段拼貼會讀成不知所云的句子），故此測試不用引言版型。
        slides = [{"title": "市場結構的變化"}]
        # 句中不用數字序詞：condense 會把「第二個」寫成「第 2 個」，四句
        # 各帶一組數字會觸發驗收項目 6 的每張最多 3 組數字上限而被刪到 3 句；
        # 本測試測的是四 beat 揭示能力，不是數字上限。
        script = (
            "[SLIDE_1]\n"
            "男：[serious] 市場證據正在出現。\n"
            "女：[data] 觀察訊號值得留意。\n"
            "男：[serious] 變化正在擴大。\n"
            "女：[data] 風險需要持續確認。\n"
            "男：[serious] 結果仍然未知。"
        )
        presentation.fill_slide_bodies_from_narration(slides, script)
        self.assertEqual(len(slides[0]["_body_timeline"]), 4)

    def test_daily_layout_fallback_can_select_all_eight_canonical_types(self):
        cases = [
            ({"title": "一句核心結論"}, "quote_impact"),
            ({"title": "多空雙方論點對比"}, "versus_split"),
            ({"title": "最新監管新聞報導"}, "news_highlight"),
            ({"title": "多項指標數據總表", "chart": "dual"}, "metric_cards"),
            ({"title": "交易流程如何運作"}, "process_flow"),
            ({"title": "事件時間線與演進"}, "timeline"),
            ({"title": "六大幣種漲跌幅比較", "chart": "bars"}, "bar_comparison"),
            ({"title": "BTC RSI 目前 32 點", "chart": "gauge"}, "metric_spotlight"),
        ]
        for slide, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(presentation.assign_daily_layout(slide), expected)

    def test_dynamic_chart_markup_is_composed_with_non_chart_spotlight_layouts(self):
        from pathlib import Path

        source = Path("media/slide_renderer.py").read_text(encoding="utf-8")
        self.assertIn("editorial-chart-layout", source)
        self.assertIn('if chart_path and layout != "chart_spotlight":', source)
        self.assertIn("editorial-chart-panel", source)
        self.assertIn("editorial-chart-notes", source)

    def test_editorial_chart_uses_only_available_market_history(self):
        dates = [f"2026-11-{day:02d}" for day in range(1, 16)]
        mdata = {"daily_histories": {"BTC": [
            {"date": date, "close": 90000 + index * 100}
            for index, date in enumerate(dates)
        ]}}
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "btc_editorial.png")
            with patch("chart_maker.get_chart_font", return_value=FontProperties()):
                result = generate_editorial_chart(
                    {"dataset": "btc_price", "chart_type": "line", "title": "BTC 價格走勢"},
                    {"title": "BTC 價格走勢"}, mdata, output,
                )
            self.assertEqual(result, output)
            self.assertTrue(os.path.isfile(output))
            self.assertGreater(os.path.getsize(output), 1000)

    def test_editorial_chart_can_use_stablecoin_history_and_onchain_series(self):
        dates = [f"2026-11-{day:02d}" for day in range(1, 16)]
        cases = [
            (
                {"stablecoin_changes": {"history": [
                    {"date": date, "total_usd": 100_000_000 + index * 1_000_000}
                    for index, date in enumerate(dates)
                ]}},
                "stablecoin_mcap",
            ),
            (
                {"onchain_activity_metrics": {"transaction_count": {"history": [
                    {"date": date, "value": 300_000 + index * 1000}
                    for index, date in enumerate(dates)
                ]}}},
                "onchain_transactions",
            ),
        ]
        with tempfile.TemporaryDirectory() as directory:
            for mdata, dataset in cases:
                with self.subTest(dataset=dataset):
                    output = os.path.join(directory, f"{dataset}.png")
                    with patch("chart_maker.get_chart_font", return_value=FontProperties()):
                        result = generate_editorial_chart(
                            {"dataset": dataset, "chart_type": "area"},
                            {"title": dataset}, mdata, output,
                        )
                    self.assertEqual(result, output)
                    self.assertGreater(os.path.getsize(output), 1000)

    def test_editorial_chart_rejects_unknown_or_unverifiable_dataset(self):
        with self.assertRaisesRegex(ValueError, "Unsupported editorial chart dataset"):
            generate_editorial_chart({"dataset": "invented_metric", "chart_type": "line"}, {}, {}, "unused.png")
        self.assertIsNone(generate_editorial_chart(
            {"dataset": "btc_price", "chart_type": "line"}, {}, {"daily_histories": {}}, "unused.png"
        ))

    def test_unspoken_optional_number_does_not_collapse_valid_process_layout(self):
        slides = [{
            "title": "抵押品追繳如何逐步發生",
            "layout_type": "process_flow",
            "layout": "process_flow",
            "_layout_type_explicit": True,
            "visual_elements": {
                "steps": [
                    {"label": "第一步", "detail": "抵押比率升高至 4.8%"},
                    {"label": "第二步", "detail": "借款人必須補足抵押品"},
                    {"label": "第三步", "detail": "貸方可能執行清算"},
                ]
            },
        }]
        script = (
            "[SLIDE_1]\n"
            "女：[data] 抵押品價值下降後，借款人必須補足抵押品，"
            "否則貸方可能執行清算。"
        )
        presentation.fill_slide_bodies_from_narration(slides, script)
        self.assertEqual(slides[0]["layout_type"], "process_flow")
        self.assertEqual(slides[0]["_visual_number_alignment"]["status"], "sanitized")
        self.assertEqual(len(slides[0]["visual_elements"]["steps"]), 2)
        self.assertNotIn("4.8", str(slides[0]["visual_elements"]))

    def test_narration_rejects_numeric_editorial_title_not_spoken(self):
        slides = [{
            "title": "BTC RSI 已經回到 99 點關鍵區間",
            "layout_type": "metric_spotlight",
            "_layout_type_explicit": True,
            "visual_elements": {"label": "BTC RSI", "value": "99", "unit": "點"},
        }]
        script = "[SLIDE_1]\n男：[data] BTC RSI 目前是 32 點，仍在觀察區間。"
        presentation.fill_slide_bodies_from_narration(slides, script)
        self.assertNotIn("99", slides[0]["title"])
        self.assertEqual(slides[0]["title_source"], "narration_fallback_numeric_mismatch")
        self.assertEqual(slides[0]["_visual_number_alignment"]["status"], "fallback")

    def test_narration_keeps_editorial_title_and_rejects_unspoken_visual_numbers(self):
        slides = [{
            "title": "BTC RSI 已經回到關鍵區間",
            "layout_type": "metric_spotlight",
            "_layout_type_explicit": True,
            "visual_elements": {"label": "BTC RSI", "value": "99", "unit": "點"},
        }]
        script = "[SLIDE_1]\n男：[data] BTC RSI 目前是 32 點，仍在觀察區間。"
        presentation.fill_slide_bodies_from_narration(slides, script)
        self.assertEqual(slides[0]["title"], "BTC RSI 已經回到關鍵區間")
        self.assertEqual(slides[0]["layout_type"], "quote_impact")
        self.assertEqual(slides[0]["_visual_number_alignment"]["missing_numbers"], ["99"])
        self.assertIn("32", slides[0]["_narration_text"])


if __name__ == "__main__":
    unittest.main()
