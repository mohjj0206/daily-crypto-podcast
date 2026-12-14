"""Regression tests for emotion-aware SSML voice delivery."""

import unittest

import presentation


class EmotionVoiceProfileTests(unittest.TestCase):
    def test_emotion_profiles_use_distinct_rate_pitch_and_pause(self):
        # C scheme (2026-12-12)，2026-12-13 第四輪收緊：per-clause SSML 同時控制
        # rate 與 pitch；語速跨度 8pt、音高跨度 3.5st（第三輪 5.5st、舊表 8.5st）。
        # ≥2.8st 量測門檻已由自然度準則取代（實測相鄰句跳變 ≤3.0st、聽感自然；
        # SSML 側預算 2.0st，留 1.0st 給 Wavenet 自身起伏）。
        expected = {
            "excited": ('rate="106%"', 'pitch="+2.5st"'),
            "serious": ('rate="94%"', 'pitch="-2.0st"'),
            "data": ('rate="96%"', 'pitch="-1.0st"'),
            "analytical": ('rate="101%"', 'pitch="+0.5st"'),
            "debate": ('rate="104%"', 'pitch="+1.8st"'),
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
        self.assertIn('rate="96%"', data)
        self.assertIn('rate="101%"', analysis)


if __name__ == "__main__":
    unittest.main()
