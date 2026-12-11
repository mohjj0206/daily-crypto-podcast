import unittest
from unittest.mock import patch

from scripts import book_deep_dive
from scripts.story_research import _extract_transcript_act_sections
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
    def test_forty_minute_acceptance_uses_real_ep02_script_and_configured_bounds(self):
        original_id = book_deep_dive.EPISODE_ID
        try:
            book_deep_dive.configure_episode("crypto_politics")
            script = book_deep_dive.SCRIPT_PATH.read_text(encoding="utf-8")
            research = book_deep_dive._read_json(book_deep_dive.RESEARCH_PATH)
            prepared, report = prepare_duration_script(
                script, research,
                min_final_seconds=2160,
                target_final_seconds=2400,
                max_final_seconds=2640,
                max_attempts=0,
            )
            self.assertEqual(prepared, script)
            self.assertEqual(report["target_final_minutes"], 40)
            self.assertEqual(report["accepted_final_minutes"], [36, 44])
            self.assertEqual(report["duration_policy"], "episode_target_with_configured_acceptance")
            self.assertGreaterEqual(report["estimated_final_minutes"], 36)
            self.assertLessEqual(report["estimated_final_minutes"], 44)
        finally:
            book_deep_dive.configure_episode(original_id)

    def test_forty_minute_target_keeps_ten_minute_minimum_and_no_upper_limit(self):
        # 即使 40 分鐘只是目標，超過 10 分鐘就必須通過最低片長驗收。
        long_enough_script = BASE + "\n主持人 A：" + ("補充分析。" * 600) + "\n"
        _, report = prepare_duration_script(
            long_enough_script, {},
            min_final_seconds=600,
            target_final_seconds=2400,
            max_final_seconds=None,
            max_attempts=0,
            chars_per_second=5.85,
        )
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["accepted_final_minutes"], [10, None])
        self.assertIsNone(report["hard_max_final_minutes"])
        self.assertTrue(report["soft_target_warning"])
        self.assertGreaterEqual(report["estimated_final_minutes"], 10)
        self.assertLess(report["estimated_final_minutes"], 40)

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

    def test_supplement_prompt_states_non_negotiable_cap(self):
        prompt = _supplement_prompt(BASE, {}, 500, 520)
        self.assertIn("硬性上限 520 個字元", prompt)
        self.assertIn("絕不可超過", prompt)

    def test_invalid_speaker_sequence_is_rejected_by_addition_validator(self):
        payload = {"additions": [{
            "section": "第一幕：測試章節",
            "dialogue": [
                {"speaker": "A", "text": "有效補充內容。" * 20},
                {"speaker": "A", "text": "重複主持人內容。" * 20},
            ],
        }]}
        with self.assertRaisesRegex(ValueError, "交替發言"):
            _apply_additions(BASE, payload, max_added_chars=300)

    def test_invalid_ai_supplement_is_retried_before_preflight_fails(self):
        calls = []

        def generator(_prompt):
            calls.append(len(calls) + 1)
            if len(calls) == 1:
                return {"additions": [{
                    "section": "第一幕：測試章節",
                    "dialogue": [
                        {"speaker": "A", "text": "有效補充內容。" * 20},
                        {"speaker": "A", "text": "錯誤的重複主持人內容。" * 20},
                    ],
                }]}
            dialogue = []
            for index in range(4):
                dialogue.extend([
                    {"speaker": "A", "text": ("這段補充會先交代研究證據，再解釋它對市場結構造成的具體影響，並區分可以確認的事實與仍待驗證的推論。" * 4)},
                    {"speaker": "B", "text": ("接著從另一個角度檢查推論限制，說明不同參與者的誘因，以及觀眾可以如何使用資料驗證這項觀察。" * 4)},
                ])
            return {"additions": [{
                "section": "第一幕：測試章節",
                "dialogue": dialogue,
            }]}

        # This regression test isolates retry behavior, not the separate
        # 10–30 minute production acceptance policy. Keep the test's target
        # close enough that one valid retry can satisfy its deliberately small
        # synthetic fixture; production defaults remain unchanged.
        script, report = prepare_duration_script(
            BASE, {}, generator=generator, max_attempts=2,
            min_final_seconds=780, target_final_seconds=840,
            max_final_seconds=960,
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(report["supplement_attempts"][0]["status"], "rejected")
        self.assertEqual(report["supplement_attempts"][1]["status"], "accepted")
        self.assertIn("這段補充會先交代研究證據", script)

    def test_unbounded_duration_accepts_longer_than_thirty_minutes(self):
        _, report = prepare_duration_script(
            BASE, {}, min_final_seconds=600, target_final_seconds=1200,
            max_final_seconds=None, max_attempts=0, chars_per_second=0.5,
        )
        self.assertGreater(report["estimated_final_minutes"], 30)
        self.assertIsNone(report["hard_max_final_minutes"])
        self.assertEqual(report["accepted_final_minutes"], [10, None])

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


    def test_transcript_section_extractor_accepts_bracketed_chapter_headings(self):
        script = "\\n".join(
            f"【第{number}章｜章節標題 {number}】\\n主持人 A（比特汪）：本章口播內容。"
            for number in ("一", "二", "三", "四", "五", "六")
        )
        self.assertEqual(
            _extract_transcript_act_sections(script),
            [f"第{number}章｜章節標題 {number}" for number in ("一", "二", "三", "四", "五", "六")],
        )

    def test_ep03_flagship_script_matches_forty_minute_target_without_hard_ceiling(self):
        original_id = book_deep_dive.EPISODE_ID
        try:
            book_deep_dive.configure_episode("book-4c76b6c24fee")
            script = book_deep_dive.SCRIPT_PATH.read_text(encoding="utf-8")
            research = book_deep_dive._read_json(book_deep_dive.RESEARCH_PATH)
            prepared, report = prepare_duration_script(
                script, research,
                min_final_seconds=600,
                target_final_seconds=2400,
                max_final_seconds=None,
                max_attempts=0,
            )
            self.assertEqual(prepared, script)
            self.assertEqual(report["target_final_minutes"], 40)
            self.assertEqual(report["accepted_final_minutes"], [10, None])
            self.assertIsNone(report["hard_max_final_minutes"])
            self.assertGreaterEqual(report["estimated_final_minutes"], 35)
            self.assertLessEqual(report["estimated_final_minutes"], 42)
        finally:
            book_deep_dive.configure_episode(original_id)


if __name__ == "__main__":
    unittest.main()
