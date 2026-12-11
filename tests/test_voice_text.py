import unittest

import presentation
from scripts import voice_text


class VoiceTextTests(unittest.TestCase):
    def test_presentation_compatibility_exports_match_new_module(self):
        for name in (
            "sanitize_text",
            "display_text",
            "infer_emotion",
            "pronounce_for_tts",
            "build_ssml_inner",
            "normalize_chinese_numerals",
            "split_keeping_numbers",
            "EXCLUDED_PLATFORMS",
            "EXCLUDED_TERMS",
            "_CN_DIGIT_MAP",
            "_CN_NUMBER_CHARS",
            "_chinese_number_to_int",
            "_EMOTION",
            "_EMOTION_TAG",
            "_NUMBER",
            "_WRONG_DOG_NAME",
        ):
            self.assertIs(getattr(presentation, name), getattr(voice_text, name))

    def test_host_names_and_chinese_numerals_are_normalized(self):
        self.assertEqual(
            voice_text.sanitize_text("位元汪與以太貓持有百分之三點五"),
            "比特汪與以太喵持有3.5%",
        )

    def test_tts_keeps_percentage_and_number_groups_readable(self):
        spoken = voice_text.pronounce_for_tts("BTC 上漲 12.5%，成交量 1,234")
        self.assertIn("百分之十二點五", spoken)
        self.assertIn("1,234", spoken)

    def test_ssml_retains_emotion_and_uniform_rate_contract(self):
        ssml = voice_text.build_ssml_inner("[serious]風險仍然存在。", uniform_audio_rate=True)
        self.assertIn('pitch="-5.0st"', ssml)
        self.assertNotIn('rate="', ssml)

    def test_role_based_ssml_spreads_pitch_on_serious_heavy_dialogue(self):
        # D scheme guarantee: even a serious-heavy script (the MVRV failure
        # mode: 31 serious / 18 data of 60 turns) must produce a wide
        # intended between-clause pitch spread, so the realised F0 has room
        # to reach the >=2.8st acceptance target.
        import math
        import re

        dialogue = (
            "[serious]頂部方面，2013 年兩次高點的 MVRV 大約在 5.4 到 5.7，2017 年 12 月大約 3.9。"
            "[debate]可是這個推論真的成立嗎？"
            "[serious]其實市場長大了。越來越多資金用比較高的價格買進並長期持有，實現市值跟著墊高。"
            "[data]2015 年 1 月跌破 1，2018 年 12 月大約 0.85，2020 年 3 月大約 0.85。"
            "[excited]價格創新高，但 MVRV 只到 2.8！"
            "[serious]所以如果還在等 MVRV 衝到 3.7 才要動作，可能會等到一個市場再也不去的數字。"
        )
        ssml = voice_text.build_ssml_inner(dialogue)
        pitches = [float(v) for v in re.findall(r'pitch="([+-][\d.]+)st"', ssml)]
        self.assertGreaterEqual(len(pitches), 6)
        mean = sum(pitches) / len(pitches)
        std = math.sqrt(sum((value - mean) ** 2 for value in pitches) / len(pitches))
        self.assertGreaterEqual(std, 3.0)
        self.assertGreaterEqual(max(pitches) - min(pitches), 6.0)


if __name__ == "__main__":
    unittest.main()
