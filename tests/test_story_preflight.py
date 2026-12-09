"""Tests for deterministic Mini Story pre-TTS content preflight."""
import json
import os
import tempfile
import unittest

from scripts.story_preflight import audit_story_preflight, write_story_preflight_report


def _story():
    return {
        "topic_title": "穩定幣跨鏈使用",
        "opening": [("女", "今天先釐清穩定幣的主要用途。")],
        "slides": [
            {
                "big": "穩定幣支付",
                "layout": "evidence",
                "visual_query": "stablecoin digital payment terminal",
                "lines": ["支付場景", "鏈上轉帳"],
                "dialogue": [("女", "穩定幣可以用於支付與轉帳。")],
            },
            {
                "big": "公鏈清算",
                "layout": "process",
                "visual_query": "blockchain settlement network",
                "lines": ["交易確認", "資產結算"],
                "dialogue": [("男", "不同公鏈會影響交易成本與結算速度。")],
            },
        ],
        "closing": [("男", "後續要觀察實際使用量。")],
    }


class StoryPreflightTests(unittest.TestCase):
    def test_valid_story_passes_without_mutating_approved_content(self):
        story = _story()
        original = json.dumps(story, ensure_ascii=False, sort_keys=True)
        report = audit_story_preflight(story)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["summary"]["slide_count"], 2)
        self.assertGreater(report["summary"]["spoken_chars"], 0)
        self.assertEqual(
            json.dumps(story, ensure_ascii=False, sort_keys=True),
            original,
        )

    def test_missing_slides_and_empty_narration_are_blockers(self):
        report = audit_story_preflight({"topic_title": "沒有分幕", "slides": []})
        codes = {item["code"] for item in report["blockers"]}
        self.assertEqual(report["status"], "failed")
        self.assertIn("missing_slides", codes)
        self.assertIn("empty_narration", codes)

    def test_invalid_speaker_role_is_blocked_before_tts(self):
        story = _story()
        story["slides"][0]["dialogue"] = [("旁白", "這個角色無法辨識。")]
        report = audit_story_preflight(story)
        self.assertEqual(report["status"], "failed")
        self.assertIn(
            "invalid_speaker_role",
            {item["code"] for item in report["blockers"]},
        )

    def test_default_pre_tts_limit_accepts_narration_between_9500_and_10000(self):
        story = _story()
        story["opening"] = [("女", "量" * 9600)]
        report = audit_story_preflight(story)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["summary"]["max_spoken_chars"], 10000)
        self.assertGreater(report["summary"]["spoken_chars"], 9500)

    def test_pre_tts_character_ceiling_is_a_hard_blocker(self):
        story = _story()
        report = audit_story_preflight(story, max_spoken_chars=20)
        self.assertEqual(report["status"], "failed")
        self.assertIn(
            "pre_tts_character_limit",
            {item["code"] for item in report["blockers"]},
        )

    def test_repeated_layout_and_visual_queries_are_advisory(self):
        story = _story()
        story["slides"] = [
            {
                "big": f"主題第 {index} 幕",
                "layout": "evidence",
                "visual_query": "bitcoin trading screens",
                "dialogue": [("女", f"這是第 {index} 幕的完整口播內容。")],
            }
            for index in range(1, 7)
        ]
        report = audit_story_preflight(story)
        warning_codes = {item["code"] for item in report["warnings"]}
        self.assertEqual(report["status"], "passed")
        self.assertIn("repeated_adjacent_layouts", warning_codes)
        self.assertIn("repeated_visual_queries", warning_codes)

    def test_report_is_written_atomically_as_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "story_content_preflight.json")
            report = audit_story_preflight(_story())
            write_story_preflight_report(report, path)
            with open(path, encoding="utf-8") as handle:
                loaded = json.load(handle)
            self.assertEqual(loaded["status"], "passed")
            self.assertTrue(os.path.isfile(path))
