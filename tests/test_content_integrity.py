"""Offline tests for shared content integrity reporting."""
import json
import os
import tempfile
import unittest

from scripts.content_integrity import build_integrity_report, dialogue_char_count, spoken_char_count, write_integrity_report


class ContentIntegrityTests(unittest.TestCase):
    def test_spoken_count_ignores_structural_tags(self):
        self.assertEqual(spoken_char_count("[SLIDE_1][serious]男：比特幣正在改變市場。"), 10)

    def test_dialogue_count_supports_dict_and_tuple(self):
        self.assertEqual(dialogue_char_count([("男", "比特幣"), {"role": "女", "text": "正在改變"}]), 7)

    def test_report_preserves_source_stage_and_slide_trace(self):
        report = build_integrity_report("mini_story", {"source_chars": 1000}, {"spoken_chars": 500},
            [{"big": "章節一", "dialogue": [("男", "完整口播")], "source_sections": ["章節一"]}])
        self.assertEqual(report["source"]["source_chars"], 1000)
        self.assertEqual(report["stages"]["spoken_chars"], 500)
        self.assertEqual(report["slides"][0]["source_sections"], ["章節一"])

    def test_report_is_written_as_valid_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "report.json")
            write_integrity_report(build_integrity_report("test", {}, {}, []), path)
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["pipeline"], "test")
            self.assertFalse(os.path.exists(path + ".tmp"))

    def test_update_merges_post_render_measurements(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "report.json")
            write_integrity_report(build_integrity_report("test", {}, {"spoken_chars": 20}, []), path)
            from scripts.content_integrity import update_integrity_report
            update_integrity_report({"tts_duration_seconds": 12.5, "final_video_duration_seconds": 30}, path=path)
            with open(path, encoding="utf-8") as handle:
                report = json.load(handle)
            self.assertEqual(report["stages"]["spoken_chars"], 20)
            self.assertEqual(report["stages"]["tts_duration_seconds"], 12.5)


if __name__ == "__main__":
    unittest.main()
