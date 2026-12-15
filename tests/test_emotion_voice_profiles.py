"""Mo 2026-12-15 定版：不改變音調。情緒標籤只影響自然停頓，
SSML 不得含 pitch/rate 調整（取代舊 C 方案逐句變調）。"""

import unittest

import presentation


class EmotionVoiceProfileTests(unittest.TestCase):
    def test_emotion_profiles_natural_pitch_uniform_rate(self):
        samples = {
            "excited": "[excited]市場出現超出預期的突破！",
            "serious": "[serious]但這個風險不能忽略。",
            "data": "[data]目前供給量是 2100 萬枚。",
            "analytical": "[analytical]我們先拆解背後的機制。",
            "debate": "[debate]可是這個推論真的成立嗎？",
        }
        for emotion, sample in samples.items():
            with self.subTest(emotion=emotion):
                ssml = presentation.build_ssml_inner(sample)
                self.assertNotIn("pitch=", ssml)
                self.assertNotIn("rate=", ssml)
                self.assertNotIn("<emphasis", ssml)
                self.assertIn("<break time=", ssml)

    def test_numeric_and_analysis_same_rate(self):
        for text in ("BTC 的 30 日 MVRV 指標是 1.2。", "我們接著分析市場背後的資金流動。"):
            ssml = presentation.build_ssml_inner(text)
            self.assertNotIn("rate=", ssml)
            self.assertNotIn("pitch=", ssml)


if __name__ == "__main__":
    unittest.main()
