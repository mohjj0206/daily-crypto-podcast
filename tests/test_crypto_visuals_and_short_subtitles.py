import os
import tempfile
import unittest
from unittest.mock import patch

from media import crypto_visuals, story_subtitles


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
                    max_width=900,
                    margin_v=250,
                )
            with open(output, "r", encoding="utf-8") as handle:
                ass = handle.read()
        self.assertIn("PlayResX: 1080", ass)
        self.assertIn("PlayResY: 1920", ass)
        self.assertIn("Main,Noto Sans CJK TC,64", ass)
        self.assertIn("Main,,0,0,0,,{\\an2\\pos(540,1670)}", ass)
        self.assertIn("比特幣正在測試", ass)
        self.assertEqual(ass.count("Dialogue: 0,"), 1)

    def test_wrapped_caption_keeps_all_lines_in_same_time_interval(self):
        events = [(1.0, 4.0, "2026年重大安控考驗：Orchid 升級之後，Ironwood 新池強化供給安全。")]
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "wrapped.ass")
            with patch.object(story_subtitles.ImageFont, "truetype", return_value=_FakeFont()), patch("media_engine.get_system_font_path", return_value="fake-font"):
                story_subtitles.build_ass(
                    events, output, main_width=1080, main_height=1920,
                    media_engine=__import__("media_engine"),
                    presentation=__import__("presentation"),
                    font_size=64, max_width=300, margin_v=250,
                )
            with open(output, "r", encoding="utf-8") as handle:
                ass = handle.read()
        dialogue = [line for line in ass.splitlines() if line.startswith("Dialogue:")]
        self.assertEqual(len(dialogue), 1)
        self.assertIn(r"\N", dialogue[0])
        caption_text = dialogue[0].split("}}", 1)[1].replace(r"\N", "")
        self.assertIn("2026年重大安控考驗", caption_text)
        self.assertIn("Orchid", caption_text)
        self.assertIn("Ironwood", caption_text)
        self.assertIn("供給安全。", caption_text)

    def test_subtitle_text_preserves_sentence_punctuation(self):
        cleaned = story_subtitles.clean_subtitle_text("他喵的，這段不能硬切。", __import__("presentation"))
        self.assertEqual(cleaned, "他喵的，這段不能硬切。")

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
