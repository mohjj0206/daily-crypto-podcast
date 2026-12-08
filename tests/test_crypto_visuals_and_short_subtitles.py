import os
import tempfile
import unittest
from unittest.mock import patch

from media import crypto_visuals, story_subtitles
from media.shorts_layout import SHORTS_SUBTITLE_BASELINE_RATIO, shorts_subtitle_baseline_y


class _FakeFont:
    def getlength(self, text):
        return max(1, len(text)) * 30


class CryptoVisualTests(unittest.TestCase):
    def test_detects_common_coin_tickers_and_names(self):
        detected = crypto_visuals._coin_codes(
            "BTC 比特幣與 ETH 以太幣，另外還有 ZEC 大零幣和 SOL。"
        )
        self.assertEqual(detected, ["BTC", "ETH", "SOL", "ZEC"])

    def test_coin_badges_render_without_network_when_cached(self):
        with patch.object(
            crypto_visuals, "_load_icon",
            side_effect=lambda code: (b"fake-png", "test"),
        ):
            markup = crypto_visuals.build_coin_badges_html("BTC 與 ETH")
        self.assertIn('alt="BTC"', markup)
        self.assertIn('alt="ETH"', markup)
        self.assertEqual(markup.count("data:image/png;base64,"), 2)


class ShortSubtitleTests(unittest.TestCase):
    def test_ass_supports_vertical_resolution_and_large_safe_area_subtitles(self):
        events = [(0.0, 2.5, "比特幣正在測試重要支撐位置")]
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "short.ass")
            with patch.object(story_subtitles.ImageFont, "truetype", return_value=_FakeFont()), patch("media_engine.get_system_font_path", return_value="fake-font"):
                story_subtitles.build_ass(
                    events, output,
                    main_width=1080,
                    main_height=1920,
                    media_engine=__import__("media_engine"),
                    presentation=__import__("presentation"),
                    font_size=64,
                    max_width=640,
                    margin_v=18,
                    baseline_y=shorts_subtitle_baseline_y(1920),
                )
            with open(output, "r", encoding="utf-8") as handle:
                ass = handle.read()
        self.assertIn("PlayResX: 1080", ass)
        self.assertIn("PlayResY: 1920", ass)
        self.assertIn("Main,Noto Sans CJK TC,64", ass)
        self.assertIn("Main,,0,0,0,,{\\an2\\q2\\pos(540,1498)}", ass)
        self.assertIn("比特幣正在測試", ass)

    def test_ass_default_baseline_keeps_legacy_margin_behavior(self):
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "legacy.ass")
            with patch.object(story_subtitles.ImageFont, "truetype", return_value=_FakeFont()), patch("media_engine.get_system_font_path", return_value="fake-font"):
                story_subtitles.build_ass(
                    [(0.0, 2.5, "維持原本字幕位置")], output,
                    main_width=1080, main_height=1920,
                    media_engine=__import__("media_engine"),
                    presentation=__import__("presentation"),
                    font_size=64, max_width=640, margin_v=18,
                )
            with open(output, "r", encoding="utf-8") as handle:
                ass = handle.read()
        self.assertIn(r"Main,,0,0,0,,{\an2\q2\pos(540,1902)}", ass)

    def test_ass_explicit_baseline_overrides_legacy_margin(self):
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "main-safe.ass")
            with patch.object(story_subtitles.ImageFont, "truetype", return_value=_FakeFont()), patch("media_engine.get_system_font_path", return_value="fake-font"):
                story_subtitles.build_ass(
                    [(0.0, 2.5, "主片安全字幕位置")], output,
                    main_width=1920, main_height=1080,
                    media_engine=__import__("media_engine"),
                    presentation=__import__("presentation"),
                    font_size=54, max_width=1200, margin_v=18,
                    baseline_y=round(1080 * 0.95),
                )
            with open(output, "r", encoding="utf-8") as handle:
                ass = handle.read()
        self.assertIn(r"Main,,0,0,0,,{\\an2\\q2\\pos(960,1026)}", ass)

    def test_shorts_caption_baseline_stays_above_platform_overlay_zone(self):
        self.assertEqual(SHORTS_SUBTITLE_BASELINE_RATIO, 0.78)
        self.assertEqual(shorts_subtitle_baseline_y(1920), 1498)
        self.assertEqual(shorts_subtitle_baseline_y(1080), 842)
        with self.assertRaises(ValueError):
            shorts_subtitle_baseline_y(0)

    def test_long_latin_token_is_split_to_fit_safe_width(self):
        with patch.object(story_subtitles.ImageFont, "truetype", return_value=_FakeFont()), patch("media_engine.get_system_font_path", return_value="fake-font"):
            chunks = story_subtitles.split_ass_subtitle(
                "ANEXTREMELYLONGTECHNICALIDENTIFIER", 90,
                __import__("media_engine"), font_size=54,
            )
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) * 30 <= 90 for chunk in chunks))

    def test_shorts_end_at_complete_caption_boundary(self):
        events = [(0.0, 8.0, "第一句"), (8.0, 21.0, "第二句"), (21.0, 63.0, "第三句")]
        self.assertEqual(story_subtitles.latest_complete_subtitle_end(events, 60.0), 21.0)
        self.assertIsNone(story_subtitles.latest_complete_subtitle_end(events[:1], 5.0))

    def test_empty_subtitle_events_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "empty.ass")
            with patch.object(story_subtitles.ImageFont, "truetype", return_value=_FakeFont()), patch("media_engine.get_system_font_path", return_value="fake-font"):
                with self.assertRaises(ValueError):
                    story_subtitles.build_ass(
                        [], output,
                        main_width=1080,
                        main_height=1920,
                        media_engine=__import__("media_engine"),
                        presentation=__import__("presentation"),
                        font_size=64,
                    )


if __name__ == "__main__":
    unittest.main()
