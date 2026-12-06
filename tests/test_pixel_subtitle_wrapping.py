"""Tests for subtitle wrapping against actual rendered font width."""
import unittest

from media.subtitles import clean_caption_text, split_caption_by_pixel_width, split_caption_sentences


class _FakeDraw:
    def textbbox(self, _xy, text, font=None):
        return (0, 0, len(text) * 10, 20)


class PixelSubtitleWrappingTests(unittest.TestCase):
    def test_all_caption_lines_fit_pixel_width(self):
        source = "比特幣挖礦BitcoinMiningRig12345678901234567890"
        lines = split_caption_by_pixel_width(_FakeDraw(), source, object(), 60)
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(len(line) * 10 <= 60 for line in lines))

    def test_numeric_tokens_remain_whole_when_they_fit(self):
        lines = split_caption_by_pixel_width(_FakeDraw(), "BTC 123.45% 下跌", object(), 120)
        self.assertTrue(any("123.45%" in line for line in lines))

    def test_caption_punctuation_is_removed_but_decimal_values_are_preserved(self):
        lines = split_caption_by_pixel_width(
            _FakeDraw(), "BTC 價格 1.25 美元，跌幅 27.53%！", object(), 200
        )
        joined = "".join(lines)
        self.assertNotIn("，", joined)
        self.assertNotIn("！", joined)
        self.assertIn("1.25", joined)
        self.assertIn("27.53%", joined)

    def test_long_ascii_token_is_split_instead_of_overflowing(self):
        lines = split_caption_by_pixel_width(
            _FakeDraw(), "EXTREMELYLONGTECHNICALIDENTIFIER", object(), 50
        )
        self.assertTrue(all(len(line) * 10 <= 50 for line in lines))


    def test_numeric_grouping_comma_survives_cleanup_and_pixel_wrapping(self):
        self.assertEqual(clean_caption_text("123 ，456"), "123，456")
        self.assertEqual(
            split_caption_sentences("數值 123 ，456，後面是補充說明"),
            ["數值 123，456", "後面是補充說明"],
        )
        lines = split_caption_by_pixel_width(
            _FakeDraw(), "數值 570 ，332", object(), 60
        )
        self.assertIn("570，332", "".join(lines))

if __name__ == "__main__":
    unittest.main()
