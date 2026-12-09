import unittest
from unittest.mock import patch

from scripts.book_deep_dive_duration import (
    estimate_speech_seconds,
    prepare_duration_script,
)


BASE = """主題：測試
【開場】
主持人 A：開場內容。
【書本簡介】
主持人 A：書籍簡介內容。
主持人 B：書籍簡介補充內容。
第ㄧ幕：測試章節
主持人 A：""" + ("原始內容。" * 600) + """
主持人 B：""" + ("另一段原始內容。" * 600) + """
第二幕：測試章節二
主持人 A：""" + ("第二章內容。" * 600) + """
主持人 B：""" + ("第二章補充。" * 600) + """
第三幕：測試章節三
主持人 A：""" + ("第三章內容。" * 600) + """
主持人 B：""" + ("第三章補充。" * 600) + """
第四幕：測試章節四
主持人 A：""" + ("第四章內容。" * 600) + """
主持人 B：""" + ("第四章補充。" * 600) + """
第五幕：測試章節五
主持人 A：""" + ("第五章內容。" * 600) + """
主持人 B：""" + ("第五章補充。" * 600) + """
第六幕：測試章節六
主持人 A：""" + ("第六章內容。" * 600) + """
主持人 B：""" + ("第六章補充。" * 600) + """
【結尾】
主持人 A：結尾。
"""


class BookDeepDiveDurationTests(unittest.TestCase):
    def test_estimate_uses_actual_configured_rate(self):
        self.assertAlmostEqual(estimate_speech_seconds(5850, 5.85), 1000)

    def test_two_round_supplement_reaches_target_and_records_audit(self):
        def generator(_prompt):
            return {"additions": [{
                "section": "第ㄧ幕：測試章節",
                "dialogue": [
                    {"speaker": "A", "text": "補充一段具有具體分析價值的內容。" * 8},
                    {"speaker": "B", "text": "再從另一個角度解釋這項分析的限制。" * 8},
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

    def test_invalid_speaker_sequence_is_rejected(self):
        def generator(_prompt):
            return {"additions": [{
                "section": "第ㄧ幕：測試章節",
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
                "section": "第ㄧ幕：測試章節",
                "dialogue": [
                    {"speaker": "A", "text": "有意義的補充。" * 12},
                    {"speaker": "B", "text": "不同角度的補充。" * 12},
                ],
            }]}
        with self.assertRaisesRegex(RuntimeError, "18～22 分鐘"):
            prepare_duration_script(
                BASE, {}, generator=generator, max_attempts=2,
                min_final_seconds=1800, target_final_seconds=1900,
                max_final_seconds=2100,
            )


if __name__ == "__main__":
    unittest.main()
