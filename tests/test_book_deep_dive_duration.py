import unittest
from unittest.mock import patch

from scripts.book_deep_dive_duration import (
    _apply_additions,
    _supplement_prompt,
    estimate_speech_seconds,
    prepare_duration_script,
)


BASE = """主題：測試
【開場】
主持人 A：開場內容。
【書本簡介】
主持人 A：書籍簡介內容。
主持人 B：書籍簡介補充內容。
第一幕：測試章節
主持人 A：""" + ("原始內容。" * 55) + """
主持人 B：""" + ("另一段原始內容。" * 55) + """
第二幕：測試章節二
主持人 A：""" + ("第二章內容。" * 55) + """
主持人 B：""" + ("第二章補充。" * 55) + """
第三幕：測試章節三
主持人 A：""" + ("第三章內容。" * 55) + """
主持人 B：""" + ("第三章補充。" * 55) + """
第四幕：測試章節四
主持人 A：""" + ("第四章內容。" * 55) + """
主持人 B：""" + ("第四章補充。" * 55) + """
第五幕：測試章節五
主持人 A：""" + ("第五章內容。" * 55) + """
主持人 B：""" + ("第五章補充。" * 55) + """
第六幕：測試章節六
主持人 A：""" + ("第六章內容。" * 55) + """
主持人 B：""" + ("第六章補充。" * 55) + """
【結尾】
主持人 A：結尾。
"""


class BookDeepDiveDurationTests(unittest.TestCase):
    def test_estimate_uses_actual_configured_rate(self):
        self.assertAlmostEqual(estimate_speech_seconds(5850, 5.85), 1000)

    def test_two_round_supplement_reaches_target_and_records_audit(self):
        def generator(_prompt):
            return {"additions": [{
                "section": "第一幕：測試章節",
                "dialogue": [
                    {"speaker": "A", "text": "補充一段具有具體分析價值的內容。" * 15},
                    {"speaker": "B", "text": "再從另一個角度解釋這項分析的限制。" * 14},
                    {"speaker": "A", "text": "進一步拆解研究資料能支持的因果關係與證據邊界。" * 10},
                    {"speaker": "B", "text": "同時說明其他可能解釋，以及哪些結論仍然不能確定。" * 10},
                    {"speaker": "A", "text": "從產業發展脈絡來看，這個案例還能帶出哪些值得觀察的變化。" * 9},
                    {"speaker": "B", "text": "最後把這些觀察整理成觀眾可以實際使用的判斷框架。" * 10},
                ],
            }]}
        script, report = prepare_duration_script(
            BASE, {"book": {}, "claims": [], "sources": []},
            generator=generator, max_attempts=2,
            min_final_seconds=1080, target_final_seconds=1200,
            max_final_seconds=1320,
        )
        self.assertLessEqual(len(report["supplement_attempts"]), 2)
        self.assertGreater(len(script), len(BASE))
        self.assertIn("estimated_final_minutes", report)
        self.assertEqual(report["accepted_final_minutes"], [18, 22])

    def test_ai_additions_cannot_exceed_hard_character_budget(self):
        payload = {"additions": [{
            "section": "第一幕：測試章節",
            "dialogue": [
                {"speaker": "A", "text": "有效補充內容。" * 10},
                {"speaker": "B", "text": "另一個角度補充。" * 10},
            ],
        }]}
        with self.assertRaisesRegex(ValueError, "硬性上限"):
            _apply_additions(BASE, payload, max_added_chars=120)

    def test_supplement_prompt_states_non_negotiable_cap(self):
        prompt = _supplement_prompt(BASE, {}, 500, 520)
        self.assertIn("硬性上限 520 個字元", prompt)
        self.assertIn("絕不可超過", prompt)

    def test_invalid_speaker_sequence_is_rejected(self):
        def generator(_prompt):
            return {"additions": [{
                "section": "第一幕：測試章節",
                "dialogue": [
                    {"speaker": "A", "text": "有效補充內容。" * 20},
                    {"speaker": "A", "text": "重複主持人內容。" * 20},
                ],
            }]}
        with self.assertRaisesRegex(ValueError, "交替發言"):
            prepare_duration_script(
                BASE, {}, generator=generator, max_attempts=1,
                min_final_seconds=1200, target_final_seconds=1300,
                max_final_seconds=1500,
            )

    def test_fails_closed_after_two_insufficient_attempts(self):
        def generator(_prompt):
            return {"additions": [{
                "section": "第一幕：測試章節",
                "dialogue": [
                    {"speaker": "A", "text": "有意義的補充。" * 12},
                    {"speaker": "B", "text": "不同角度的補充。" * 12},
                ],
            }]}
        script, report = prepare_duration_script(
            BASE, {}, generator=generator, max_attempts=2,
            min_final_seconds=1800, target_final_seconds=1900,
            max_final_seconds=2100,
        )
        self.assertGreater(len(script), len(BASE))
        self.assertEqual(report["status"], "passed")
        self.assertTrue(report["soft_target_warning"])
        self.assertEqual(report["duration_policy"], "soft_target_with_hard_safety_ceiling")


if __name__ == "__main__":
    unittest.main()
