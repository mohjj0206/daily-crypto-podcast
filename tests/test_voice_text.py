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
        # Mo 2026-12-15 定版：禁逐句 pitch/rate 情緒標記，統一語速、
        # 自然停頓；情緒只留停頓差異，不得再輸出 prosody。
        ssml = voice_text.build_ssml_inner("[serious]風險仍然存在。", uniform_audio_rate=True)
        self.assertNotIn("pitch=", ssml)
        self.assertNotIn('rate="', ssml)
        self.assertNotIn("<prosody", ssml)
        self.assertIn('<break time="180ms"/>', ssml)
        self.assertIn("風險仍然存在。", ssml)


if __name__ == "__main__":
    unittest.main()


class NarrationSubtitleConsistencyTests(unittest.TestCase):
    def test_platform_names_kept_in_narration_and_display(self):
        # 合理性（Mo 2026-12-24）：口播與字幕具名一致，不洗成
        # 「公開資訊」（2026-12-23 scene8 Coinbase/Kraken）。
        text = "包括Coinbase、Kraken在內的機構"
        self.assertIn("Coinbase", voice_text.sanitize_text(text))
        self.assertIn("Kraken", voice_text.sanitize_text(text))
        self.assertNotIn("公開資訊", voice_text.sanitize_text(text))
        self.assertIn("Coinbase", voice_text.display_text(text))
