"""Regression tests for emotion-aware SSML voice delivery."""

import unittest

import presentation


class EmotionVoiceProfileTests(unittest.TestCase):
    def test_emotion_profiles_use_distinct_rate_pitch_and_pause(self):
        expected = {
            "excited": 'rate="120%"',
            "serious": 'rate="104%"',
            "data": 'rate="102%"',
            "analytical": 'rate="120%"',
            "debate": 'rate="112%"',
        }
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
                self.assertIn(expected[emotion], ssml)
                self.assertIn("pitch=", ssml)
                self.assertIn("<break time=", ssml)

    def test_important_numeric_and_metric_clauses_are_slower_than_general_analysis(self):
        data = presentation.build_ssml_inner("BTC 的 30 日 MVRV 指標是 1.2。")
        analysis = presentation.build_ssml_inner("我們接著分析市場背後的資金流動。")
        self.assertIn('rate="102%"', data)
        self.assertIn('rate="120%"', analysis)


if __name__ == "__main__":
    unittest.main()
