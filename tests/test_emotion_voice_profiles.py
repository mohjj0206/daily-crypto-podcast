"""Regression tests for emotion-aware SSML voice delivery."""

import unittest

import presentation


class EmotionVoiceProfileTests(unittest.TestCase):
    def test_emotion_profiles_use_distinct_rate_pitch_and_pause(self):
        # D scheme (2026-12-12): per-clause SSML controls BOTH rate and pitch.
        # Effective speech rate 1.01-1.26x, pitch span 11.0st (serious -5.0
        # to excited +6.0). Samples avoid narrative-role markers so they
        # assert the plain table values; role lifts are covered separately.
        expected = {
            "excited": ('rate="105%"', 'pitch="+6.0st"'),
            "serious": ('rate="84%"', 'pitch="-5.0st"'),
            "data": ('rate="84%"', 'pitch="-0.5st"'),
            "analytical": ('rate="98%"', 'pitch="+2.0st"'),
            "debate": ('rate="96%"', 'pitch="+5.0st"'),
        }
        samples = {
            "excited": "[excited]市場出現超出預期的突破！",
            "serious": "[serious]這個風險不能忽略。",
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

    def test_narrative_role_lifts_flat_emotion_clauses(self):
        # D scheme: a reveal / reversal / punchline clause inside a serious
        # paragraph must sit audibly higher than a plain serious clause.
        import re

        def pitches(text):
            ssml = presentation.build_ssml_inner(text)
            return [float(value) for value in re.findall(r'pitch="([+-][\d.]+)st"', ssml)]

        plain, reveal, reversal = pitches(
            "[serious]風險仍然存在。其實關鍵在資金結構。但是不能只看表面。"
        )
        self.assertEqual(plain, -5.0)
        self.assertGreater(reveal, plain)
        self.assertGreater(reversal, plain)
        self.assertEqual(len({plain, reveal, reversal}), 3)

    def test_clause_jitter_moves_consecutive_serious_clauses(self):
        # Three plain serious clauses in one paragraph must not share one pitch.
        import re

        ssml = presentation.build_ssml_inner(
            "[serious]風險仍然存在。市場結構正在改變。不要只看單一數字。"
        )
        pitches = [float(v) for v in re.findall(r'pitch="([+-][\d.]+)st"', ssml)]
        self.assertEqual(len(pitches), 3)
        self.assertEqual(len(set(pitches)), 3)
        self.assertTrue(all(-10.0 <= value <= 10.0 for value in pitches))


if __name__ == "__main__":
    unittest.main()
