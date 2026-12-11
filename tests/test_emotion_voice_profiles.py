"""Regression tests for emotion-aware SSML voice delivery."""

import unittest

import presentation


class EmotionVoiceProfileTests(unittest.TestCase):
    def test_emotion_profiles_use_distinct_rate_pitch_and_pause(self):
        # C scheme (2026-12-12): per-clause SSML controls BOTH rate and pitch.
        # Effective speech rate 1.01-1.26x, pitch span 8.5st.
        expected = {
            "excited": ('rate="105%"', 'pitch="+5.0st"'),
            "serious": ('rate="84%"', 'pitch="-3.5st"'),
            "data": ('rate="84%"', 'pitch="-1.0st"'),
            "analytical": ('rate="98%"', 'pitch="+1.5st"'),
            "debate": ('rate="96%"', 'pitch="+4.0st"'),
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
                for fragment in expected[emotion]:
                    self.assertIn(fragment, ssml)
                self.assertIn("<break time=", ssml)

    def test_important_numeric_and_metric_clauses_are_slower_than_general_analysis(self):
        data = presentation.build_ssml_inner("BTC 的 30 日 MVRV 指標是 1.2。")
        analysis = presentation.build_ssml_inner("我們接著分析市場背後的資金流動。")
        self.assertIn('rate="84%"', data)
        self.assertIn('rate="98%"', analysis)


if __name__ == "__main__":
    unittest.main()
