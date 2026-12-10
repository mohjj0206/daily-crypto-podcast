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
            min_final_seconds=600, target_final_seconds=1200,
            max_final_seconds=1800,
        )
        self.assertLessEqual(len(report["supplement_attempts"]), 2)
        self.assertGreater(len(script), len(BASE))
        self.assertIn("estimated_final_minutes", report)
        self.assertEqual(report["accepted_final_minutes"], [10, 30])

    def test_oversized_ai_additions_are_trimmed_to_budget_as_complete_pairs(self):
        payload = {"additions": [{
            "section": "第一幕：測試章節",
            "dialogue": [
                {"speaker": "A", "text": "第一段補充先說明背景與證據。這裡提供具體資料分析。" * 12},
                {"speaker": "B", "text": "第二段補充從不同角度檢視限制。並說明可能的反方觀點。" * 12},
                {"speaker": "A", "text": "第三段補充進一步拆解產業影響。再提出可以驗證的觀察。" * 12},
                {"speaker": "B", "text": "第四段補充整理成可操作的判斷框架。並提醒資料的邊界。" * 12},
            ],
        }]}
        script, added = _apply_additions(BASE, payload, max_added_chars=766)
        self.assertLessEqual(added, 766)
        self.assertGreaterEqual(added, 120)
        self.assertEqual(script.count("主持人 A：第一段補充"), 1)
        self.assertIn("主持人 B：第二段補充", script)
        self.assertIn("主持人 A：第三段補充", script)
        self.assertIn("主持人 B：第四段補充", script)

    def test_dialogue_budget_never_keeps_an_unpaired_host_turn(self):
        payload = {"additions": [{
            "section": "第一幕：測試章節",
            "dialogue": [
                {"speaker": "A", "text": "有效補充內容。" * 20},
                {"speaker": "B", "text": "另一個角度補充。" * 20},
                {"speaker": "A", "text": "不應單獨保留的第三段。" * 10},
            ],
        }]}
        script, added = _apply_additions(BASE, payload, max_added_chars=220)
        added_lines = [
            line for line in script.splitlines()
            if line.startswith("主持人 ") and (
                "有效補充內容" in line or "另一個角度補充" in line
                or "不應單獨保留" in line
            )
        ]
        self.assertEqual(len(added_lines), 2)
        self.assertTrue(any(line.startswith("主持人 A：") for line in added_lines))
        self.assertTrue(any(line.startswith("主持人 B：") for line in added_lines))
        self.assertFalse(any("不應單獨保留" in line for line in added_lines))
        self.assertLessEqual(added, 220)

    def test_invalid_ai_supplement_is_rejected_and_retried(self):
        responses = iter([
            {"additions": [{
                "section": "第一幕：測試章節",
                "dialogue": [
                    {"speaker": "A", "text": "太短"},
                    {"speaker": "B", "text": "這段也太短"},
                ],
            }]},
            {"additions": [{
                "section": "第一幕：測試章節",
                "dialogue": [
                    {"speaker": "A", "text": "補充具體背景、研究證據與分析限制，並說明這些資訊如何影響本集討論的核心問題。" * 2},
                    {"speaker": "B", "text": "從另一個角度檢視這項主張，區分已知事實、合理推論，以及目前仍缺乏證據的部分。" * 2},
                ],
            }]},
        ])
        script, report = prepare_duration_script(
            BASE, {"book": {}, "claims": [], "sources": []},
            generator=lambda _prompt: next(responses), max_attempts=2,
            min_final_seconds=600, target_final_seconds=1200,
            max_final_seconds=1800,
        )
        self.assertGreater(len(script), len(BASE))
        self.assertEqual(report["supplement_attempts"][0]["status"], "rejected")
        self.assertIn("至少 60 字", report["supplement_attempts"][0]["reason"])
        self.assertEqual(report["supplement_attempts"][1]["status"], "accepted")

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
        script, report = prepare_duration_script(
            BASE, {}, generator=generator, max_attempts=1,
            min_final_seconds=600, target_final_seconds=1200,
            max_final_seconds=1800,
        )
        self.assertEqual(script, BASE)
        self.assertEqual(report["supplement_attempts"][0]["status"], "rejected")
        self.assertIn("交替發言", report["supplement_attempts"][0]["reason"])

    def test_fails_closed_after_two_insufficient_attempts(self):
        def generator(_prompt):
            return {"additions": [{
                "section": "第一幕：測試章節",
                "dialogue": [
                    {"speaker": "A", "text": "有意義的補充。" * 12},
                    {"speaker": "B", "text": "不同角度的補充。" * 12},
                ],
            }]}
        with self.assertRaisesRegex(RuntimeError, "低於 30 分鐘最低驗收線"):
            prepare_duration_script(
                BASE, {}, generator=generator, max_attempts=2,
                min_final_seconds=1800, target_final_seconds=1900,
                max_final_seconds=2100,
            )


if __name__ == "__main__":
    unittest.main()
