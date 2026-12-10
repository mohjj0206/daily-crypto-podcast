"""Regression tests for resumable Mini Story scene checkpoints."""
import json
import tarfile
import tempfile
import unittest
from pathlib import Path

from scripts.mini_story_checkpoint import StoryCheckpoint, _restore_checkpoint_archive


class MiniStoryCheckpointTests(unittest.TestCase):
    def test_daily_checkpoint_has_separate_identity_and_release_namespace(self):
        with tempfile.TemporaryDirectory() as root:
            checkpoint = StoryCheckpoint(
                {"topic_title": "每日晨報"},
                enabled=False,
                root=root,
                pipeline="daily",
                identity={"pipeline": "daily", "date": "2026年12月05日"},
            )
            self.assertEqual(checkpoint.pipeline, "daily")
            self.assertTrue(checkpoint.release_tag.startswith("daily-checkpoint-"))
            self.assertNotIn("mini-story", checkpoint.release_tag)
            self.assertEqual(checkpoint.story_id, StoryCheckpoint(
                {"topic_title": "每日晨報"},
                enabled=False,
                root=root,
                pipeline="daily",
                identity={"pipeline": "daily", "date": "2026年12月05日"},
            ).story_id)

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

    def test_scene_cache_rejects_warning_status_and_long_still_warning(self):
        with tempfile.TemporaryDirectory() as root:
            manager = StoryCheckpoint({"topic_title": "測試"}, enabled=False, root=root)
            source = Path(root) / "rendered.mp4"
            source.write_bytes(b"test-video-bytes")
            key = manager.scene_key({"big": "A"}, 1.0, [], 30)
            manager.save_scene(1, key, source, scene_record={"status": "warning", "warning_codes": ["long_still_run_suspected"]}, broll_record={})
            self.assertIsNone(manager.load_scene_entry(1, key))

    def test_scene_cache_rejects_passed_status_with_nested_frame_warning(self):
        with tempfile.TemporaryDirectory() as root:
            manager = StoryCheckpoint({"topic_title": "測試"}, enabled=False, root=root)
            source = Path(root) / "rendered.mp4"
            source.write_bytes(b"test-video-bytes")
            key = manager.scene_key({"big": "A"}, 1.0, [], 30)
            manager.save_scene(1, key, source, scene_record={"status": "passed", "final_check": {"frame_qa": {"warnings": [{"code": "long_still_run_suspected"}]}}}, broll_record={})
            self.assertIsNone(manager.load_scene_entry(1, key))

    def test_scene_cache_rejects_legacy_entries_without_qa_status(self):
        with tempfile.TemporaryDirectory() as root:
            manager = StoryCheckpoint({"topic_title": "測試"}, enabled=False, root=root)
            source = Path(root) / "rendered.mp4"
            source.write_bytes(b"test-video-bytes")
            key = manager.scene_key({"big": "A"}, 1.0, [], 30)
            manager.save_scene(1, key, source, scene_record={}, broll_record={})
            self.assertIsNone(manager.load_scene_entry(1, key))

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
                tts_name = ("b" * 64) + ".mp3"
                Path(manager.tts_cache_dir, tts_name).write_bytes(b"tts-audio")
                calls = []

                def fake_gh(args, check=True):
                    calls.append(list(args))
                    return subprocess.CompletedProcess(args, 0, "", "")

                with patch.object(manager, "_run_gh", side_effect=fake_gh):
                    self.assertTrue(manager.flush(force=True))

                self.assertTrue(any("upload" in call for call in calls))
                self.assertEqual(manager.pending_scenes, [])
                self.assertIn(tts_name, manager._uploaded_tts)

    def test_corrupt_scene_metadata_is_ignored_without_aborting_resume(self):
        with tempfile.TemporaryDirectory() as root:
            manager = StoryCheckpoint({"topic_title": "測試"}, enabled=False, root=root)
            manager.manifest["scenes"] = {"1": "corrupt-entry"}
            self.assertIsNone(manager.load_scene_entry(1, "any-key"))
            manager.manifest["scenes"] = ["invalid-container"]
            self.assertIsNone(manager.load_scene_entry(1, "any-key"))

    def test_restore_retries_transient_github_connection_reset(self):
        import os
        import subprocess
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as root:
            with patch.dict(os.environ, {"GH_TOKEN": "test-token", "GITHUB_REPOSITORY": "owner/repo"}):
                manager = StoryCheckpoint({"topic_title": "測試"}, enabled=True, root=root)
                transient = subprocess.CompletedProcess(
                    ["gh", "release", "download"], 1, "",
                    "read tcp 172.18.0.2:443: read: connection reset by peer",
                )
                success = subprocess.CompletedProcess(
                    ["gh", "release", "download"], 0, "", ""
                )
                with patch.object(manager, "_run_gh", side_effect=[transient, success]) as run_gh:
                    with patch("scripts.mini_story_checkpoint.time.sleep") as sleep:
                        self.assertEqual(manager.restore(), 0)
                self.assertEqual(run_gh.call_count, 2)
                sleep.assert_called_once_with(2.0)

    def test_restore_does_not_retry_confirmed_missing_release(self):
        import os
        import subprocess
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as root:
            with patch.dict(os.environ, {"GH_TOKEN": "test-token", "GITHUB_REPOSITORY": "owner/repo"}):
                manager = StoryCheckpoint({"topic_title": "測試"}, enabled=True, root=root)
                missing = subprocess.CompletedProcess(
                    ["gh", "release", "download"], 1, "", "release not found"
                )
                with patch.object(manager, "_run_gh", return_value=missing) as run_gh:
                    with patch("scripts.mini_story_checkpoint.time.sleep") as sleep:
                        self.assertEqual(manager.restore(), 0)
                run_gh.assert_called_once()
                sleep.assert_not_called()

    def test_restore_distinguishes_missing_release_from_access_failure(self):
        import os
        import subprocess
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as root:
            with patch.dict(os.environ, {"GH_TOKEN": "test-token", "GITHUB_REPOSITORY": "owner/repo"}):
                manager = StoryCheckpoint({"topic_title": "測試"}, enabled=True, root=root)
                missing = subprocess.CompletedProcess(
                    ["gh", "release", "download"], 1, "", "release not found"
                )
                with patch.object(manager, "_run_gh", return_value=missing):
                    self.assertEqual(manager.restore(), 0)

                denied = subprocess.CompletedProcess(
                    ["gh", "release", "download"], 1, "", "HTTP 403: Resource not accessible by integration"
                )
                with patch.object(manager, "_run_gh", return_value=denied):
                    with self.assertRaisesRegex(RuntimeError, "無法讀取既有檢查點 Release"):
                        manager.restore()

    def test_restore_round_trips_scene_tts_and_next_batch_from_release_archive(self):
        import os
        import shutil
        import subprocess
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as root:
            with patch.dict(os.environ, {"GH_TOKEN": "test-token", "GITHUB_REPOSITORY": "owner/repo"}):
                root_path = Path(root)
                story = {"topic_title": "測試續跑", "yt_title": "測試續跑"}
                producer = StoryCheckpoint(story, enabled=True, root=root_path / "producer")
                source = root_path / "scene.mp4"
                source.write_bytes(b"verified-scene-video")
                page = {"big": "已完成場景", "visual_query": "bitcoin mining facility"}
                key = producer.scene_key(page, 8.0, [2.0], 192)
                producer.save_scene(
                    1, key, source,
                    scene_record={"status": "passed"},
                    broll_record={"source": "Pixabay", "asset": "asset.mp4"},
                )
                tts_name = ("a" * 64) + ".mp3"
                tts_file = Path(producer.tts_cache_dir) / tts_name
                tts_file.write_bytes(b"verified-tts-audio")
                producer.manifest_path.write_text(
                    json.dumps(producer.manifest, ensure_ascii=False),
                    encoding="utf-8",
                )

                staging = root_path / "staging"
                (staging / "scenes").mkdir(parents=True)
                (staging / "tts").mkdir()
                shutil.copy2(producer.manifest_path, staging / "manifest.json")
                shutil.copy2(producer.scenes_dir / "scene_0001.mp4", staging / "scenes" / "scene_0001.mp4")
                shutil.copy2(tts_file, staging / "tts" / tts_name)
                archive = root_path / "checkpoint-batch-0001.tar.gz"
                with tarfile.open(archive, "w:gz") as bundle:
                    for item in staging.rglob("*"):
                        if item.is_file():
                            bundle.add(item, arcname=str(item.relative_to(staging)))

                consumer = StoryCheckpoint(story, enabled=True, root=root_path / "consumer")

                def fake_gh(args, check=True):
                    if args[:2] == ["release", "download"]:
                        download_dir = Path(args[args.index("--dir") + 1])
                        shutil.copy2(archive, download_dir / archive.name)
                    return subprocess.CompletedProcess(args, 0, "", "")

                with patch.object(consumer, "_run_gh", side_effect=fake_gh):
                    self.assertEqual(consumer.restore(), 1)

                restored = consumer.load_scene_entry(1, key)
                self.assertIsNotNone(restored)
                self.assertEqual(Path(restored["path"]).read_bytes(), b"verified-scene-video")
                self.assertEqual(
                    Path(consumer.tts_cache_dir, tts_name).read_bytes(),
                    b"verified-tts-audio",
                )
                self.assertEqual(consumer._next_batch, 2)

    def _write_checkpoint_archive(self, archive, root, *, scene_bytes=b"scene-video", unsafe_link=False, corrupt_manifest=False):
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        manager = StoryCheckpoint({"topic_title": "安全還原測試"}, enabled=False, root=root / "manager")
        scene_number = 1
        filename = "scene_0001.mp4"
        scene_key = "a" * 64
        manifest = {
            "schema_version": 1,
            "story_id": manager.story_id,
            "scenes": {
                "1": {
                    "scene": 1,
                    "filename": filename,
                    "scene_key": scene_key,
                    "sha256": "0" * 64 if corrupt_manifest else __import__("hashlib").sha256(scene_bytes).hexdigest(),
                    "size_bytes": len(scene_bytes),
                    "scene_record": {"status": "passed"},
                    "broll_record": {},
                }
            },
        }
        with tarfile.open(archive, "w:gz") as bundle:
            manifest_bytes = json.dumps(manifest).encode("utf-8")
            info = tarfile.TarInfo("manifest.json")
            info.size = len(manifest_bytes)
            import io
            bundle.addfile(info, io.BytesIO(manifest_bytes))
            if unsafe_link:
                link = tarfile.TarInfo("scenes/scene_0001.mp4")
                link.type = tarfile.SYMTYPE
                link.linkname = "../../outside.mp4"
                bundle.addfile(link)
            else:
                info = tarfile.TarInfo("scenes/scene_0001.mp4")
                info.size = len(scene_bytes)
                import io
                bundle.addfile(info, io.BytesIO(scene_bytes))
        return manager.story_id

    def test_checkpoint_archive_restores_only_after_manifest_and_scene_hash_validation(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            archive = root / "valid.tar.gz"
            story_id = self._write_checkpoint_archive(archive, root / "source")
            restored = _restore_checkpoint_archive(archive, root / "destination", story_id)
            self.assertEqual(restored["story_id"], story_id)
            self.assertEqual(
                (root / "destination" / "scenes" / "scene_0001.mp4").read_bytes(),
                b"scene-video",
            )

    def test_checkpoint_archive_rejects_scene_hash_mismatch_without_overwriting_existing_files(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            destination = root / "destination"
            (destination / "scenes").mkdir(parents=True)
            existing_scene = destination / "scenes" / "scene_0001.mp4"
            existing_scene.write_bytes(b"known-good")
            existing_manifest = destination / "manifest.json"
            existing_manifest.write_text('{"story_id":"previous"}', encoding="utf-8")
            archive = root / "corrupt.tar.gz"
            story_id = self._write_checkpoint_archive(
                archive, root / "source", scene_bytes=b"tampered", corrupt_manifest=True
            )
            with self.assertRaises(RuntimeError):
                _restore_checkpoint_archive(archive, destination, story_id)
            self.assertEqual(existing_scene.read_bytes(), b"known-good")
            self.assertEqual(json.loads(existing_manifest.read_text(encoding="utf-8"))["story_id"], "previous")

    def test_checkpoint_archive_rejects_symlink_members(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            archive = root / "symlink.tar.gz"
            story_id = self._write_checkpoint_archive(
                archive, root / "source", unsafe_link=True
            )
            with self.assertRaises(RuntimeError):
                _restore_checkpoint_archive(archive, root / "destination", story_id)
            self.assertFalse((root / "destination" / "manifest.json").exists())

    def test_episode_identity_is_stable_when_individual_scene_content_changes(self):
        with tempfile.TemporaryDirectory() as root:
            first = StoryCheckpoint({"topic_title": "同一主題", "yt_title": "同一標題", "slides": [{"big": "A"}]}, enabled=False, root=root)
            second = StoryCheckpoint({"topic_title": "同一主題", "yt_title": "同一標題", "slides": [{"big": "B"}]}, enabled=False, root=root)
            self.assertEqual(first.story_id, second.story_id)
