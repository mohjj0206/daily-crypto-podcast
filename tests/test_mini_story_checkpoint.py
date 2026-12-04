"""Regression tests for resumable Mini Story scene checkpoints."""
import tempfile
import unittest
from pathlib import Path

from scripts.mini_story_checkpoint import StoryCheckpoint


class MiniStoryCheckpointTests(unittest.TestCase):
    def test_scene_fingerprint_changes_with_content_or_timing_not_asset_filename(self):
        with tempfile.TemporaryDirectory() as root:
            manager = StoryCheckpoint({"topic_title": "測試", "yt_title": "測試標題"}, enabled=False, root=root)
            page = {"big": "標題", "dialogue": [{"role": "女", "text": "原稿"}]}
            key = manager.scene_key(page, 12.0, [2.0], 360, "broll-a.mp4")
            self.assertEqual(key, manager.scene_key(page, 12.0, [2.0], 360, "broll-a.mp4"))
            self.assertEqual(key, manager.scene_key(page, 12.0, [2.0], 360, "broll-b.mp4"))
            self.assertNotEqual(key, manager.scene_key(page, 13.0, [2.0], 360, "broll-a.mp4"))
            self.assertNotEqual(key, manager.scene_key({"big": "標題2"}, 12.0, [2.0], 360, "broll-a.mp4"))

    def test_scene_cache_requires_matching_key_and_file_hash(self):
        with tempfile.TemporaryDirectory() as root:
            manager = StoryCheckpoint({"topic_title": "測試"}, enabled=False, root=root)
            source = Path(root) / "rendered.mp4"
            source.write_bytes(b"test-video-bytes")
            key = manager.scene_key({"big": "A"}, 1.0, [], 30)
            manager.save_scene(1, key, source, scene_record={"status": "passed"}, broll_record={})
            self.assertIsNone(manager.load_scene(1, "different-key"))
            cached = manager.load_scene(1, key)
            self.assertIsNotNone(cached)
            Path(cached).write_bytes(b"tampered")
            self.assertIsNone(manager.load_scene(1, key))

    def test_scene_cache_key_does_not_depend_on_resolved_broll_filename(self):
        with tempfile.TemporaryDirectory() as root:
            manager = StoryCheckpoint({"topic_title": "測試"}, enabled=False, root=root)
            page = {"big": "標題", "visual_query": "bitcoin mining facility"}
            first = manager.scene_key(page, 12.0, [2.0], 360, "asset-a.mp4")
            second = manager.scene_key(page, 12.0, [2.0], 360, "asset-b.mp4")
            self.assertEqual(first, second)

    def test_load_scene_entry_restores_scene_and_broll_metadata(self):
        with tempfile.TemporaryDirectory() as root:
            manager = StoryCheckpoint({"topic_title": "測試"}, enabled=False, root=root)
            source = Path(root) / "rendered.mp4"
            source.write_bytes(b"test-video-bytes")
            key = manager.scene_key({"big": "A"}, 1.0, [], 30)
            scene_record = {"status": "passed", "decision": "keep_selected_visual"}
            broll_record = {"source": "Pixabay", "asset": "asset-a.mp4", "composition": "side_panel"}
            manager.save_scene(1, key, source, scene_record=scene_record, broll_record=broll_record)
            restored = manager.load_scene_entry(1, key)
            self.assertIsNotNone(restored)
            self.assertEqual(Path(restored["path"]).read_bytes(), b"test-video-bytes")
            self.assertEqual(restored["scene_record"], scene_record)
            self.assertEqual(restored["broll_record"], broll_record)

    def test_force_flush_persists_tts_even_before_first_scene(self):
        import os
        import subprocess
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as root:
            with patch.dict(os.environ, {"GH_TOKEN": "test-token", "GITHUB_REPOSITORY": "owner/repo"}):
                manager = StoryCheckpoint({"topic_title": "測試"}, enabled=True, root=root)
                Path(manager.tts_cache_dir, "sample.mp3").write_bytes(b"tts-audio")
                calls = []

                def fake_gh(args, check=True):
                    calls.append(list(args))
                    return subprocess.CompletedProcess(args, 0, "", "")

                with patch.object(manager, "_run_gh", side_effect=fake_gh):
                    self.assertTrue(manager.flush(force=True))

                self.assertTrue(any("upload" in call for call in calls))
                self.assertEqual(manager.pending_scenes, [])
                self.assertIn("sample.mp3", manager._uploaded_tts)

    def test_corrupt_scene_metadata_is_ignored_without_aborting_resume(self):
        with tempfile.TemporaryDirectory() as root:
            manager = StoryCheckpoint({"topic_title": "測試"}, enabled=False, root=root)
            manager.manifest["scenes"] = {"1": "corrupt-entry"}
            self.assertIsNone(manager.load_scene_entry(1, "any-key"))
            manager.manifest["scenes"] = ["invalid-container"]
            self.assertIsNone(manager.load_scene_entry(1, "any-key"))

    def test_episode_identity_is_stable_when_individual_scene_content_changes(self):
        with tempfile.TemporaryDirectory() as root:
            first = StoryCheckpoint({"topic_title": "同一主題", "yt_title": "同一標題", "slides": [{"big": "A"}]}, enabled=False, root=root)
            second = StoryCheckpoint({"topic_title": "同一主題", "yt_title": "同一標題", "slides": [{"big": "B"}]}, enabled=False, root=root)
            self.assertEqual(first.story_id, second.story_id)
