"""常青教學課程與進度模組的離線測試。"""

import json
import os
import tempfile
import unittest

from scripts.evergreen import (
    mark_evergreen_complete,
    select_evergreen_lesson,
)


class EvergreenCurriculumTests(unittest.TestCase):
    def _write_json(self, path, payload):
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False)

    def test_custom_topic_takes_priority(self):
        with tempfile.TemporaryDirectory() as directory:
            lesson = select_evergreen_lesson(
                os.path.join(directory, "missing.json"),
                os.path.join(directory, "progress.json"),
                environ={"CUSTOM_TOPIC": "比特幣成本基礎", "TARGET_EP_ID": "EP02"},
            )
        self.assertEqual(lesson["ep_id"], "CUSTOM")
        self.assertEqual(lesson["title"], "比特幣成本基礎")

    def test_target_episode_is_selected(self):
        with tempfile.TemporaryDirectory() as directory:
            curriculum = os.path.join(directory, "curriculum.json")
            self._write_json(
                curriculum,
                {"lessons": [{"ep_id": "EP01"}, {"ep_id": "EP02"}]},
            )
            lesson = select_evergreen_lesson(
                curriculum,
                os.path.join(directory, "progress.json"),
                environ={"TARGET_EP_ID": "ep02"},
            )
        self.assertEqual(lesson["ep_id"], "EP02")

    def test_next_incomplete_episode_uses_progress_and_status(self):
        with tempfile.TemporaryDirectory() as directory:
            curriculum = os.path.join(directory, "curriculum.json")
            progress = os.path.join(directory, "progress.json")
            self._write_json(
                curriculum,
                {"lessons": [
                    {"ep_id": "EP01"},
                    {"ep_id": "EP02", "status": "done"},
                    {"ep_id": "EP03"},
                ]},
            )
            self._write_json(progress, {"completed": [{"ep_id": "EP01"}]})
            lesson = select_evergreen_lesson(
                curriculum, progress, environ={}
            )
        self.assertEqual(lesson["ep_id"], "EP03")

    def test_mark_complete_updates_only_temporary_progress_files(self):
        with tempfile.TemporaryDirectory() as directory:
            curriculum = os.path.join(directory, "curriculum.json")
            progress = os.path.join(directory, "progress.json")
            self._write_json(
                curriculum,
                {"lessons": [{"ep_id": "EP01", "title": "第一課"}, {"ep_id": "EP02"}]},
            )
            self._write_json(progress, {"completed": [{"ep_id": "EP00"}]})
            mark_evergreen_complete(
                {"ep_id": "EP01", "title": "第一課"},
                progress,
                curriculum,
                today="2026-11-29",
            )
            with open(progress, encoding="utf-8") as handle:
                saved_progress = json.load(handle)
            with open(curriculum, encoding="utf-8") as handle:
                saved_curriculum = json.load(handle)
        self.assertEqual(saved_progress["completed"][-1]["ep_id"], "EP01")
        self.assertEqual(saved_progress["next_ep_id"], "EP02")
        self.assertEqual(saved_progress["updated_at"], "2026-11-29")
        self.assertEqual(saved_curriculum["lessons"][0]["status"], "done")

    def test_custom_lesson_does_not_write_progress(self):
        with tempfile.TemporaryDirectory() as directory:
            progress = os.path.join(directory, "progress.json")
            curriculum = os.path.join(directory, "curriculum.json")
            mark_evergreen_complete(
                {"ep_id": "CUSTOM"},
                progress,
                curriculum,
                today="2026-11-29",
            )
            self.assertFalse(os.path.exists(progress))
            self.assertFalse(os.path.exists(curriculum))


if __name__ == "__main__":
    unittest.main()
