"""Regression tests for Pixabay B-roll helpers."""

import os
import re
import tempfile
import unittest

import broll_engine


class BrollQueryFallbackTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.addCleanup(patch.stopall)
        visual_patcher = patch.object(
            broll_engine, "score_video_relevance",
            return_value={
                "available": True, "accepted": True, "score": 0.28,
                "frame_scores": [0.27, 0.29, 0.28], "reason": "visual_match",
                "model": "test",
            },
        )
        visual_patcher.start()
        patcher = patch.object(broll_engine.media_asset_library, "find_assets", return_value=[])
        patcher.start()
        # 測試隔離：reel 先查本地庫（find_assets_many），真實庫存的
        # "bitcoin mining facility" 會搶先命中、讓測試根本不查 Pixabay。
        patcher = patch.object(
            broll_engine.media_asset_library, "find_assets_many", return_value={}
        )
        patcher.start()
        patcher = patch.object(broll_engine.media_asset_library, "register_asset_file", return_value=None)
        patcher.start()

    def test_persistent_history_is_loaded_and_saved(self):
        import json
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            history_path = os.path.join(directory, "broll_history.json")
            with open(history_path, "w", encoding="utf-8") as handle:
                json.dump({"version": 1, "used_asset_ids": ["101", "202"]}, handle)
            with patch.object(broll_engine, "_history_file", return_value=history_path):
                self.assertEqual(broll_engine._load_history(), {"101", "202"})
                broll_engine._record_history([{"asset_id": "303"}])
            with open(history_path, "r", encoding="utf-8") as handle:
                saved = json.load(handle)
        self.assertEqual(set(saved["used_asset_ids"]), {"101", "202", "303"})

    def test_long_slide_can_request_more_than_twelve_short_clips(self):
        from unittest.mock import patch

        broll_engine.reset_episode_rotation()
        with patch.object(broll_engine, "_api_key", return_value=""):
            result = broll_engine.fetch_pixabay_broll_reel(
                "bitcoin mining", 96, cache_dir=tempfile.gettempdir(),
                clip_seconds=4.0, max_clips=24,
            )
        self.assertIsNone(result)
        audit = broll_engine.get_episode_audit()
        plan = next(item for item in audit if item.get("event") == "search_plan")
        pool = next(item for item in audit if item.get("event") == "candidate_pool_plan")
        self.assertEqual(plan["required_clips"], 24)
        self.assertEqual(pool["candidate_target"], 8)

    def test_searches_later_specific_queries_when_early_queries_are_empty(self):
        from unittest.mock import patch

        calls = []

        def fake_query(query, orientation):
            calls.append(query)
            if query == "digital ledger":
                return [{
                    "id": 987654,
                    "tags": "digital ledger blockchain",
                    "duration": 12,
                    "videos": {"large": {"url": "https://example.test/clip.mp4"}},
                    "pageURL": "https://pixabay.com/videos/example/",
                    "user": "creator",
                }]
            return []

        def fake_download(url, path):
            with open(path, "wb") as handle:
                handle.write(b"video")
            return True

        def fake_ffmpeg(command, **kwargs):
            if command[0] == "ffprobe":
                from types import SimpleNamespace
                return SimpleNamespace(stdout="12.0")
            with open(command[-1], "wb") as handle:
                handle.write(b"rendered")
            return None

        broll_engine.reset_episode_rotation()
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(broll_engine, "_api_key", return_value="test-key"), \
                 patch.object(broll_engine, "_episode_pool_candidates", return_value=[]), \
                 patch.object(broll_engine, "_query_pixabay", side_effect=fake_query), \
                 patch.object(broll_engine, "_rank_queries_by_history", side_effect=lambda values: values), \
                 patch.object(broll_engine, "_download", side_effect=fake_download), \
                 patch.object(broll_engine.subprocess, "run", side_effect=fake_ffmpeg):
                result = broll_engine.fetch_pixabay_broll_reel(
                    "bitcoin blockchain, digital ledger, bitcoin mining, global finance",
                    4,
                    cache_dir=directory,
                    max_clips=1,
                )

            self.assertIsNotNone(result)
            self.assertTrue(os.path.isfile(result))
            self.assertEqual(calls[:2], ["bitcoin blockchain", "digital ledger"])
            self.assertGreater(len(calls), 2)
            self.assertEqual(len(calls), len(set(calls)))

    def test_crypto_fallback_queries_are_contextual_not_universal(self):
        market = broll_engine._contextual_fallback_queries(
            ["bitcoin price decline", "financial market chart"]
        )
        quantum = broll_engine._contextual_fallback_queries(
            ["bitcoin quantum computer", "quantum processor"]
        )
        unrelated = broll_engine._contextual_fallback_queries(
            ["bitcoin quantum computer", "cybersecurity"]
        )
        self.assertEqual(market, [
            "financial market chart analysis", "trader analyzing market screens",
        ])
        self.assertEqual(quantum, [
            "quantum computing laboratory", "quantum processor research lab",
        ])
        self.assertFalse(any("trading" in query for query in quantum))
        self.assertEqual(unrelated, [
            "quantum computing laboratory", "quantum processor research lab",
        ])


class BrollImageOnlyFallbackTests(unittest.TestCase):
    def test_image_fallback_is_tried_when_no_video_candidate_exists(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            image_reel = os.path.join(directory, "image-motion.mp4")
            with open(image_reel, "wb") as handle:
                handle.write(b"image-video")
            broll_engine.reset_episode_rotation()
            with patch.object(broll_engine, "_api_key", return_value=""), \
                 patch.object(broll_engine, "fetch_pixabay_image_reel", return_value=image_reel) as image_fallback, \
                 patch.object(broll_engine, "_probe_media_duration", return_value=12.0):
                result = broll_engine.fetch_pixabay_broll_reel(
                    ["ethereum staking", "validator nodes"], 12,
                    cache_dir=directory, max_clips=3,
                )
        image_fallback.assert_called_once()
        self.assertEqual(result, image_reel)
        self.assertEqual(
            broll_engine.get_episode_stats()[broll_engine.HORIZONTAL]["requested"], 3
        )
        audit = broll_engine.get_episode_audit()
        self.assertTrue(any(item.get("event") == "image_only_fallback_selected" for item in audit))


class BrollConcatNormalizationTests(unittest.TestCase):
    def test_mixed_concat_is_reencoded_to_normalized_h264(self):
        from unittest.mock import patch

        with patch.object(broll_engine.subprocess, "run") as run:
            broll_engine._concat_reencode(
                "concat.txt", "output.mp4", 1920, 1080, timeout=90,
            )

        command = run.call_args.args[0]
        self.assertIn("-c:v", command)
        self.assertEqual(command[command.index("-c:v") + 1], "libx264")
        self.assertIn("fps=24", command[command.index("-vf") + 1])
        self.assertIn("yuv420p", command)
        self.assertTrue(run.call_args.kwargs["check"])


class BrollLoopFillTests(unittest.TestCase):
    """Loop existing media to fill a scene; never pad the tail with a grid.

    The lavfi #1a2c47 grid was the main source of empty frames (run
    48814147393 scenes 5/7: 7s photo + 110s grid) and its concat timed out
    twice in Actions for Book run 48821725751.
    """

    def test_concat_reencode_duration_trims_output(self):
        from unittest.mock import patch

        with patch.object(broll_engine.subprocess, "run") as run:
            broll_engine._concat_reencode(
                "concat.txt", "output.mp4", 1920, 1080,
                timeout=90, duration=12.5,
            )
        command = run.call_args.args[0]
        self.assertIn("-t", command)
        self.assertEqual(command[command.index("-t") + 1], "12.500")

        with patch.object(broll_engine.subprocess, "run") as run:
            broll_engine._concat_reencode(
                "concat.txt", "output.mp4", 1920, 1080, timeout=90,
            )
        self.assertNotIn("-t", run.call_args.args[0])

    def test_image_only_loop_fills_long_scene_without_grid(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            image_reel = os.path.join(directory, "image-motion.mp4")
            with open(image_reel, "wb") as handle:
                handle.write(b"image-video")

            commands = []

            def fake_ffmpeg(command, **kwargs):
                commands.append(list(command))
                with open(command[-1], "wb") as handle:
                    handle.write(b"rendered")
                return SimpleNamespace(stdout="")

            broll_engine.reset_episode_rotation()
            with patch.object(broll_engine, "_api_key", return_value=""), \
                 patch.object(broll_engine, "fetch_pixabay_image_reel", return_value=image_reel), \
                 patch.object(broll_engine, "_probe_media_duration", side_effect=[7.0, 20.0]), \
                 patch.object(broll_engine.subprocess, "run", side_effect=fake_ffmpeg):
                result = broll_engine.fetch_pixabay_broll_reel(
                    ["ethereum staking", "validator nodes"], 20,
                    cache_dir=directory, max_clips=3,
                )
            # 7s photo looped to 20s (7 -> 14 -> 21, trimmed to 20), not
            # returned as-is and not padded with a grid video.
            self.assertIsNotNone(result)
            self.assertNotEqual(result, image_reel)
            self.assertTrue(result.endswith(".mp4"))
            self.assertNotIn("lavfi", " ".join(" ".join(cmd) for cmd in commands))
            self.assertTrue(any(
                "-t" in cmd and "20.000" in cmd for cmd in commands
            ))
            audit = broll_engine.get_episode_audit()
            looped = [item for item in audit if item.get("event") == "image_only_fallback_selected"]
            self.assertTrue(looped)
            self.assertEqual(looped[0].get("looped_media_seconds"), 14.0)

    def test_video_tail_loops_existing_media(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            image_reel = os.path.join(directory, "verified-image-reel.mp4")
            with open(image_reel, "wb") as handle:
                handle.write(b"image-reel")

            hit = {
                "id": 991001,
                "tags": "bitcoin mining rig",
                "duration": 12,
                "videos": {"large": {"url": "https://example.test/clip.mp4"}},
                "pageURL": "https://pixabay.com/videos/example/",
                "user": "creator",
            }

            def fake_download(url, path):
                with open(path, "wb") as handle:
                    handle.write(b"source-video")
                return True

            def fake_ffmpeg(command, **kwargs):
                output = command[-1]
                with open(output, "wb") as handle:
                    handle.write(b"rendered")
                return SimpleNamespace(stdout="")

            def fake_image_reel(keywords, duration, orientation, motion):
                broll_engine._episode_manifest.append({
                    "asset_id": "image-991", "asset_type": "image",
                    "segment_seconds": duration,
                })
                return image_reel

            concat_inputs = []
            original_write_concat = broll_engine._write_concat_list

            def capture_concat(list_path, media_paths):
                concat_inputs.append(list(media_paths))
                return original_write_concat(list_path, media_paths)

            broll_engine.reset_episode_rotation()
            with (
                patch.object(broll_engine, "_api_key", return_value="test-key"),
                patch.object(broll_engine.media_asset_library, "find_assets", return_value=[]),
                patch.object(broll_engine.media_asset_library, "find_assets_many", return_value={}),
                patch.object(broll_engine.media_asset_library, "register_asset_file", return_value=None),
                patch.object(broll_engine, "_query_pixabay", return_value=[hit]),
                patch.object(broll_engine, "_download", side_effect=fake_download),
                patch.object(broll_engine, "_score_video_relevance", return_value={
                    "available": True, "accepted": True, "score": 0.28,
                    "frame_scores": [0.27, 0.29, 0.28], "reason": "visual_match",
                }),
                # 4 source probes (offsets 0/5/10/15), then tail-loop probes
                # (video concat 10s + image reel 8s), then final reel 20s.
                patch.object(broll_engine, "_probe_media_duration",
                             side_effect=[12.0, 12.0, 12.0, 12.0, 10.0, 8.0, 20.0]),
                patch.object(broll_engine, "_record_history"),
                patch.object(broll_engine, "_save_short_library_clip", return_value=None),
                patch.object(broll_engine.random, "shuffle", side_effect=lambda items: None),
                patch.object(broll_engine, "fetch_pixabay_image_reel", side_effect=fake_image_reel),
                patch.object(broll_engine, "_write_concat_list", side_effect=capture_concat),
                patch.object(broll_engine.subprocess, "run", side_effect=fake_ffmpeg),
            ):
                result = broll_engine.fetch_pixabay_broll_reel(
                    "bitcoin mining", 20, cache_dir=directory, max_clips=2,
                )

            self.assertIsNotNone(result)
            # 12s video (10s kept) + 8s photo = 18s < 20s: the video concat
            # is looped once instead of padding the 2s tail with a grid.
            self.assertTrue(any(
                len(paths) >= 3 and paths.count(paths[0]) >= 2
                for paths in concat_inputs
            ))
            audit = broll_engine.get_episode_audit()
            looped = [item for item in audit if item.get("event") == "media_looped_to_fill_scene"]
            self.assertTrue(looped)
            self.assertEqual(looped[0].get("looped_seconds"), 10.0)
            self.assertNotIn("lavfi", " ".join(
                item.get("detail", "") for item in audit
            ))


class BrollDurationProbeTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.addCleanup(patch.stopall)
        visual_patcher = patch.object(
            broll_engine, "score_video_relevance",
            return_value={
                "available": True, "accepted": True, "score": 0.28,
                "frame_scores": [0.27, 0.29, 0.28], "reason": "visual_match",
                "model": "test",
            },
        )
        visual_patcher.start()
        patcher = patch.object(broll_engine.media_asset_library, "find_assets", return_value=[])
        patcher.start()
        # 測試隔離：reel 先查本地庫（find_assets_many），真實庫存的
        # "bitcoin mining facility" 會搶先命中、讓測試根本不查 Pixabay。
        patcher = patch.object(
            broll_engine.media_asset_library, "find_assets_many", return_value={}
        )
        patcher.start()
        patcher = patch.object(broll_engine.media_asset_library, "register_asset_file", return_value=None)
        patcher.start()

    def test_uses_actual_file_duration_instead_of_pixabay_metadata(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        calls = []

        def fake_query(query, orientation):
            calls.append(query)
            if query == "bitcoin mining":
                return [{
                    "id": 123456,
                    "tags": "bitcoin mining rig",
                    "duration": 30,
                    "videos": {"large": {"url": "https://example.test/short-clip.mp4"}},
                }]
            return []

        def fake_download(url, path):
            with open(path, "wb") as handle:
                handle.write(b"video")
            return True

        broll_engine.reset_episode_rotation()
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(broll_engine, "_api_key", return_value="test-key"), \
                 patch.object(broll_engine, "_query_pixabay", side_effect=fake_query), \
                 patch.object(broll_engine, "_download", side_effect=fake_download), \
                 patch.object(
                     broll_engine.subprocess, "run",
                     return_value=SimpleNamespace(stdout="2.25"),
                 ):
                result = broll_engine.fetch_pixabay_broll_reel(
                    "bitcoin mining", 4, cache_dir=directory, max_clips=1
                )

        self.assertIsNone(result)
        self.assertEqual(calls[0], "bitcoin mining")
        stats = broll_engine.get_episode_stats()[broll_engine.HORIZONTAL]
        self.assertEqual(stats["success"], 0)
        self.assertEqual(stats["failed"], 1)

    def test_probe_returns_none_when_ffprobe_cannot_read_file(self):
        from unittest.mock import patch

        with patch.object(
            broll_engine.subprocess, "run",
            side_effect=broll_engine.subprocess.CalledProcessError(1, "ffprobe"),
        ):
            self.assertIsNone(broll_engine._probe_media_duration("broken.mp4"))


    def test_returns_none_when_final_reel_is_shorter_than_target(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        ffprobe_calls = []

        def fake_query(query, orientation):
            return [{
                "id": 222001,
                "tags": "bitcoin mining rig",
                "duration": 12,
                "videos": {"large": {"url": "https://example.test/clip.mp4"}},
            }]

        def fake_download(url, path):
            with open(path, "wb") as handle:
                handle.write(b"video")
            return True

        def fake_run(command, **kwargs):
            if command[0] == "ffprobe":
                ffprobe_calls.append(command[-1])
                return SimpleNamespace(stdout="12.0" if len(ffprobe_calls) == 1 else "2.0")
            with open(command[-1], "wb") as handle:
                handle.write(b"rendered")
            return None

        broll_engine.reset_episode_rotation()
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(broll_engine, "_api_key", return_value="test-key"), \
                 patch.object(broll_engine, "_query_pixabay", side_effect=fake_query), \
                 patch.object(broll_engine, "_download", side_effect=fake_download), \
                 patch.object(broll_engine.subprocess, "run", side_effect=fake_run):
                result = broll_engine.fetch_pixabay_broll_reel(
                    "bitcoin mining", 4, cache_dir=directory, max_clips=1
                )

        self.assertIsNone(result)
        stats = broll_engine.get_episode_stats()[broll_engine.HORIZONTAL]
        self.assertEqual(stats["success"], 0)
        self.assertEqual(stats["failed"], 1)
        self.assertEqual(broll_engine.get_episode_manifest(), [])

    def test_motion_fallback_failure_never_returns_short_broll(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        def fake_query(query, orientation):
            return [{
                "id": 222002,
                "tags": "bitcoin mining rig",
                "duration": 12,
                "videos": {"large": {"url": "https://example.test/clip.mp4"}},
            }]

        def fake_download(url, path):
            with open(path, "wb") as handle:
                handle.write(b"video")
            return True

        def fake_run(command, **kwargs):
            if command[0] == "ffprobe":
                return SimpleNamespace(stdout="12.0")
            if "lavfi" in command:
                raise broll_engine.subprocess.CalledProcessError(1, command)
            with open(command[-1], "wb") as handle:
                handle.write(b"rendered")
            return None

        broll_engine.reset_episode_rotation()
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(broll_engine, "_api_key", return_value="test-key"), \
                 patch.object(broll_engine, "_query_pixabay", side_effect=fake_query), \
                 patch.object(broll_engine, "_download", side_effect=fake_download), \
                 patch.object(broll_engine, "_episode_pool_candidates", return_value=[]), \
                 patch.object(broll_engine.media_asset_library, "find_assets_many", return_value={}), \
                 patch.object(broll_engine.subprocess, "run", side_effect=fake_run):
                result = broll_engine.fetch_pixabay_broll_reel(
                    "bitcoin mining", 8, cache_dir=directory, max_clips=1
                )

        self.assertIsNone(result)
        stats = broll_engine.get_episode_stats()[broll_engine.HORIZONTAL]
        self.assertEqual(stats["success"], 0)
        self.assertEqual(stats["failed"], 1)
        self.assertEqual(broll_engine.get_episode_manifest(), [])


class BrollConcatListTests(unittest.TestCase):
    def test_concat_list_uses_real_newlines_between_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            list_path = os.path.join(directory, "concat.txt")
            paths = [
                os.path.join(directory, "clip_a.mp4"),
                os.path.join(directory, "motion_fallback.mp4"),
            ]

            broll_engine._write_concat_list(list_path, paths)

            with open(list_path, "r", encoding="utf-8") as handle:
                lines = handle.read().splitlines()

        self.assertEqual(lines, [f"file '{path}'" for path in paths])
        self.assertEqual(len(lines), 2)
        self.assertNotIn(r"\n", lines[0])

    def test_concat_list_resolves_relative_media_paths_before_temp_workdir_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            list_path = os.path.join(directory, "concat.txt")
            relative_path = os.path.relpath(os.path.join(directory, "assets", "image-motion.mp4"))

            broll_engine._write_concat_list(list_path, [relative_path])

            with open(list_path, "r", encoding="utf-8") as handle:
                line = handle.read().strip()

        self.assertEqual(line, f"file '{os.path.abspath(relative_path)}'")


class BrollLocalLibraryTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.addCleanup(patch.stopall)
        patcher = patch.object(
            broll_engine, "score_video_relevance",
            return_value={
                "available": True, "accepted": True, "score": 0.28,
                "frame_scores": [0.27, 0.29, 0.28], "reason": "visual_match",
                "model": "test",
            },
        )
        patcher.start()

    def test_reel_uses_local_library_without_pixabay_key(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            cached_path = os.path.join(directory, "cached.mp4")
            with open(cached_path, "wb") as handle:
                handle.write(b"cached-video")
            record = {
                "asset_key": "reelcache1", "source_id": "pixabay:777:horizontal",
                "path": cached_path, "provider": "Pixabay", "creator": "creator",
                "source_url": "https://pixabay.com/videos/example/",
                "title": "Bitcoin mining", "tags": "bitcoin mining rig",
                "license": "Pixabay Content License",
                "license_url": "https://pixabay.com/service/license/",
                "duration_seconds": 4,
            }
            broll_engine.reset_episode_rotation()
            def fake_ffmpeg(command, **kwargs):
                with open(command[-1], "wb") as handle:
                    handle.write(b"rendered-video")
                return SimpleNamespace(stdout="4.0")
            with (
                patch.object(
                    broll_engine.media_asset_library, "find_assets_many",
                    side_effect=lambda queries, **kwargs: {query: [record] for query in queries},
                ),
                patch.object(broll_engine, "_api_key", return_value=""),
                patch.object(broll_engine, "_probe_media_duration", return_value=4.0),
                patch.object(broll_engine.subprocess, "run", side_effect=fake_ffmpeg),
                patch.object(broll_engine, "_query_pixabay") as online,
            ):
                result = broll_engine.fetch_pixabay_broll_reel(
                    "bitcoin mining", 4, cache_dir=directory, max_clips=1
                )
            self.assertIsNotNone(result)
            self.assertTrue(os.path.isfile(result))
            online.assert_not_called()
            self.assertTrue(broll_engine.get_episode_manifest()[0]["reused_from_library"])
    def test_local_library_clip_is_rejected_when_visual_similarity_is_low(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            cached_path = os.path.join(directory, "irrelevant.mp4")
            with open(cached_path, "wb") as handle:
                handle.write(b"cached-video")
            record = {
                "asset_key": "irrelevant1", "source_id": "pixabay:999:horizontal",
                "path": cached_path, "provider": "Pixabay", "creator": "creator",
                "source_url": "https://pixabay.com/videos/example/",
                "title": "Bitcoin mining rig", "tags": "bitcoin mining rig",
                "license": "Pixabay Content License", "duration_seconds": 4,
            }
            broll_engine.reset_episode_rotation()
            with (
                patch.object(
                    broll_engine.media_asset_library, "find_assets_many",
                    side_effect=lambda queries, **kwargs: {query: [record] for query in queries},
                ),
                patch.object(broll_engine, "_api_key", return_value=""),
                patch.object(broll_engine, "score_video_relevance", return_value={
                    # Below the editor-rule CLIP veto floor (0.22, H3 aligned
                    # with preflight): keyword match alone cannot rescue a
                    # clip whose frames are unrelated.
                    "available": True, "accepted": False, "score": 0.05,
                    "frame_scores": [0.04, 0.06, 0.05],
                    "reason": "visual_similarity_below_threshold", "model": "test",
                }),
            ):
                result = broll_engine.fetch_pixabay_broll(
                    "bitcoin mining rigs", cache_dir=directory
                )
            self.assertIsNone(result)
            self.assertEqual(broll_engine.get_episode_manifest(), [])
            self.assertTrue(any(
                item.get("event") == "library_rejected"
                for item in broll_engine.get_episode_audit()
            ))

    def test_local_library_is_used_before_pixabay_even_without_api_key(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            cached_path = os.path.join(directory, "cached.mp4")
            with open(cached_path, "wb") as handle:
                handle.write(b"cached-video")
            record = {
                "asset_key": "abc123",
                "source_id": "pixabay:123:horizontal",
                "path": cached_path,
                "provider": "Pixabay",
                "creator": "creator",
                "source_url": "https://pixabay.com/videos/example/",
                "title": "Bitcoin exchange",
                "tags": "bitcoin exchange trading",
                "license": "Pixabay Content License",
                "license_url": "https://pixabay.com/service/license/",
                "duration_seconds": 4,
            }
            broll_engine.reset_episode_rotation()
            with patch.object(
                broll_engine.media_asset_library, "find_assets_many",
                side_effect=lambda queries, **kwargs: {query: [record] for query in queries},
            ) as find, \
                 patch.object(broll_engine, "_api_key", return_value=""), \
                 patch.object(broll_engine, "_query_pixabay") as online:
                result = broll_engine.fetch_pixabay_broll(
                    "bitcoin exchange", orientation=broll_engine.HORIZONTAL,
                    cache_dir=directory,
                )
            self.assertEqual(result, cached_path)
            find.assert_called_once()
            online.assert_not_called()
            manifest = broll_engine.get_episode_manifest()
            self.assertTrue(manifest[0]["reused_from_library"])
            self.assertEqual(manifest[0]["library_asset_key"], "abc123")


class BrollVisualCandidateRefillTests(unittest.TestCase):
    def test_visual_rejection_does_not_prevent_later_candidate_from_filling_reel(self):
        from unittest.mock import patch

        hits = [
            {"id": 880001, "tags": "bitcoin mining rig", "duration": 12,
             "videos": {"large": {"url": "https://example.test/first.mp4"}}},
            {"id": 880002, "tags": "bitcoin mining facility", "duration": 12,
             "videos": {"large": {"url": "https://example.test/second.mp4"}}},
            {"id": 880003, "tags": "bitcoin mining hardware", "duration": 12,
             "videos": {"large": {"url": "https://example.test/third.mp4"}}},
        ]
        visual_results = [
            # First candidate is vetoed when CLIP falls below the 0.22
            # aligned floor (H3); a mediocre 0.18 is now rejected at selection
            # instead of being rendered and rejected again by preflight.
            {"available": True, "accepted": False, "score": 0.05,
             "frame_scores": [0.04, 0.05, 0.06], "reason": "visual_similarity_below_threshold"},
            {"available": True, "accepted": True, "score": 0.28,
             "frame_scores": [0.27, 0.29, 0.28], "reason": "visual_match"},
        ]

        def fake_download(url, path):
            with open(path, "wb") as handle:
                handle.write(b"video")
            return True

        def fake_ffmpeg(command, **kwargs):
            with open(command[-1], "wb") as handle:
                handle.write(b"rendered")
            return None

        broll_engine.reset_episode_rotation()
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(broll_engine, "_api_key", return_value="test-key"),
            patch.object(broll_engine, "_query_pixabay", return_value=hits),
            patch.object(broll_engine, "_download", side_effect=fake_download),
            patch.object(broll_engine, "score_video_relevance", side_effect=visual_results) as score,
            patch.object(broll_engine, "_probe_media_duration", side_effect=[12.0, 4.0]),
            patch.object(broll_engine, "_record_history"),
            # 測試隔離：reel 先查本地庫，真實庫存會搶先命中、耗掉 visual_results。
            patch.object(broll_engine.media_asset_library, "find_assets_many", return_value={}),
            patch.object(broll_engine, "_save_short_library_clip", return_value=None),
            patch.object(broll_engine.random, "shuffle", side_effect=lambda items: None),
            patch.object(broll_engine.subprocess, "run", side_effect=fake_ffmpeg),
        ):
            result = broll_engine.fetch_pixabay_broll_reel(
                "bitcoin mining", 4, cache_dir=directory, max_clips=1
            )
            self.assertIsNotNone(result)
            self.assertTrue(os.path.isfile(result))
            manifest = broll_engine.get_episode_manifest()

        self.assertEqual(score.call_count, 2)
        self.assertEqual(len(manifest), 1)
        self.assertEqual(manifest[0]["asset_id"], "880002")


class BrollImageGapFillTests(unittest.TestCase):
    def test_verified_image_fills_partial_video_reel_before_native_background(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            image_reel = os.path.join(directory, "verified-image-reel.mp4")
            with open(image_reel, "wb") as handle:
                handle.write(b"image-reel")

            hit = {
                "id": 991001,
                "tags": "bitcoin mining rig",
                "duration": 12,
                "videos": {"large": {"url": "https://example.test/clip.mp4"}},
                "pageURL": "https://pixabay.com/videos/example/",
                "user": "creator",
            }

            def fake_download(url, path):
                with open(path, "wb") as handle:
                    handle.write(b"source-video")
                return True

            def fake_ffmpeg(command, **kwargs):
                output = command[-1]
                with open(output, "wb") as handle:
                    handle.write(b"rendered")
                return SimpleNamespace(stdout="")

            def fake_image_reel(keywords, duration, orientation, motion):
                broll_engine._episode_manifest.append({
                    "asset_id": "image-991", "asset_type": "image",
                    "segment_seconds": duration,
                })
                return image_reel

            concat_inputs = []
            original_write_concat = broll_engine._write_concat_list

            def capture_concat(list_path, media_paths):
                concat_inputs.append(list(media_paths))
                return original_write_concat(list_path, media_paths)

            broll_engine.reset_episode_rotation()
            with (
                patch.object(broll_engine, "_api_key", return_value="test-key"),
                patch.object(broll_engine.media_asset_library, "find_assets", return_value=[]),
                # 測試隔離：reel 先查本地庫（find_assets_many），真實庫存會搶先命中。
                patch.object(broll_engine.media_asset_library, "find_assets_many", return_value={}),
                patch.object(broll_engine.media_asset_library, "register_asset_file", return_value=None),
                patch.object(broll_engine, "_query_pixabay", return_value=[hit]),
                patch.object(broll_engine, "_download", side_effect=fake_download),
                patch.object(broll_engine, "_score_video_relevance", return_value={
                    "available": True, "accepted": True, "score": 0.28,
                    "frame_scores": [0.27, 0.29, 0.28], "reason": "visual_match",
                }),
                patch.object(broll_engine, "_probe_media_duration", side_effect=[12.0, 8.0]),
                patch.object(broll_engine, "_record_history"),
                patch.object(broll_engine, "_save_short_library_clip", return_value=None),
                patch.object(broll_engine.random, "shuffle", side_effect=lambda items: None),
                patch.object(broll_engine, "fetch_pixabay_image_reel", side_effect=fake_image_reel) as image_fallback,
                patch.object(broll_engine, "_write_concat_list", side_effect=capture_concat),
                patch.object(broll_engine.subprocess, "run", side_effect=fake_ffmpeg),
            ):
                result = broll_engine.fetch_pixabay_broll_reel(
                    "bitcoin mining", 8, cache_dir=directory, max_clips=2,
                )

            self.assertIsNotNone(result)
            image_fallback.assert_called_once()
            self.assertEqual(image_fallback.call_args.args[1], 4.0)
            self.assertTrue(any(image_reel in paths for paths in concat_inputs))
            self.assertTrue(any(
                item.get("asset_type") == "image" and item.get("segment_seconds") == 4.0
                for item in broll_engine.get_episode_manifest()
            ))


class PixabayImageMotionTests(unittest.TestCase):
    def test_image_reel_excludes_previously_used_image_from_next_scene(self):
        import broll_engine
        from unittest.mock import patch
        broll_engine.reset_episode_rotation()
        broll_engine._episode_manifest.append({
            "asset_id": "pixabay-image:photo:old-1", "asset_key": "old-key",
            "asset_type": "image",
        })
        broll_engine._episode_used_ids.add("library:old-key")
        with patch.object(broll_engine.media_asset_library, "fetch_pixabay_image", return_value=None) as fetch:
            result = broll_engine.fetch_pixabay_image_reel("bitcoin mining", 8, "horizontal")
        self.assertIsNone(result)
        self.assertEqual(fetch.call_args.kwargs["exclude_keys"], {"old-key"})
        self.assertEqual(fetch.call_args.kwargs["exclude_source_ids"], {"pixabay-image:photo:old-1"})

    def test_image_reel_is_rendered_as_animated_video_with_ffmpeg(self):
        import broll_engine
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            image = os.path.join(directory, "topic.png")
            with open(image, "wb") as handle:
                handle.write(b"image")
            with patch.object(broll_engine.media_asset_library, "fetch_pixabay_image", return_value=image):
                with patch.object(broll_engine.media_asset_library, "_read_records", return_value=[]):
                    # 測試隔離：image reel 先查維基實體圖（真連網、時好時壞），
                    # 本測試只驗 Pixabay 圖片動畫合成，維基路徑一律關掉。
                    with patch("scripts.wiki_entity_assets.fetch_wiki_entity_image_for_text", return_value=None):
                        def fake_ffmpeg(command, **kwargs):
                            with open(command[-1], "wb") as handle:
                                handle.write(b"rendered-video")
                        with patch.object(broll_engine.subprocess, "run", side_effect=fake_ffmpeg) as run:
                            result = broll_engine.fetch_pixabay_image_reel("bitcoin mining", 8, "horizontal")
        self.assertTrue(result.endswith(".mp4"))
        command = run.call_args.args[0]
        self.assertIn("zoompan", " ".join(command))
        self.assertIn("libx264", command)


class StoryboardCameraMotionTests(unittest.TestCase):
    def test_all_supported_camera_moves_produce_zoompan_filters(self):
        from broll_engine import _build_image_motion_filter

        for motion in (
            "slow_zoom_in", "slow_zoom_out", "pan_left", "pan_right",
            "pan_up", "pan_down", "parallax", "static",
        ):
            with self.subTest(motion=motion):
                video_filter = _build_image_motion_filter(1920, 1080, motion, 8)
                self.assertIn("zoompan", video_filter)
                self.assertIn("1920x1080", video_filter)
                self.assertIn("fps=30", video_filter)

    def test_unknown_camera_move_uses_safe_zoom_in_fallback(self):
        from broll_engine import _build_image_motion_filter

        expected = _build_image_motion_filter(1920, 1080, "slow_zoom_in", 8)
        actual = _build_image_motion_filter(1920, 1080, "not-a-motion", 8)
        self.assertEqual(actual, expected)
    def test_image_motion_cache_key_includes_orientation_motion_and_duration(self):
        import broll_engine
        from unittest.mock import patch

        engine = broll_engine
        with patch.object(engine.media_asset_library, "fetch_pixabay_image", return_value="assets/topic.png"), patch.object(
            engine.media_asset_library, "_read_records", return_value=[]
        ), patch.object(engine.os.path, "isfile", side_effect=[True, False, True, True, False, True]), patch.object(
            engine.os.path, "getsize", return_value=1
        ), patch.object(
            engine.subprocess, "run"
        ):
            horizontal = engine.fetch_pixabay_image_reel(
                "bitcoin mining", 8, "horizontal", motion="slow_zoom_in"
            )
            vertical = engine.fetch_pixabay_image_reel(
                "bitcoin mining", 8, "vertical", motion="pan_left"
            )
        self.assertNotEqual(horizontal, vertical)
        self.assertIn("horizontal_slow_zoom_in", horizontal)
        self.assertIn("vertical_pan_left", vertical)




class BrollEpisodeReuseTests(unittest.TestCase):
    def setUp(self):
        broll_engine.reset_episode_rotation()

    def test_successful_pixabay_query_is_cached_for_the_episode(self):
        import json
        from unittest.mock import MagicMock, patch

        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "hits": [{"id": 501, "tags": "bitcoin mining", "videos": {}}]
        }).encode("utf-8")
        with patch.object(broll_engine.urllib.request, "urlopen", return_value=response) as urlopen:
            first = broll_engine._query_pixabay("bitcoin mining", broll_engine.HORIZONTAL)
            second = broll_engine._query_pixabay("bitcoin mining", broll_engine.HORIZONTAL)
        self.assertEqual(first, second)
        self.assertEqual(urlopen.call_count, 1)
        self.assertEqual(broll_engine._LAST_QUERY_SOURCE, "cache")

    def test_failed_query_is_cooled_down_for_the_rest_of_the_episode(self):
        from unittest.mock import patch

        with patch.object(broll_engine.urllib.request, "urlopen", side_effect=TimeoutError("timeout")) as urlopen:
            self.assertEqual(broll_engine._query_pixabay("failed phrase", broll_engine.HORIZONTAL), [])
            self.assertEqual(broll_engine._query_pixabay("failed phrase", broll_engine.HORIZONTAL), [])
        self.assertEqual(urlopen.call_count, broll_engine._MAX_RETRIES + 1)
        self.assertEqual(broll_engine._LAST_QUERY_SOURCE, "cooldown")

    def test_candidates_from_an_earlier_scene_can_be_reused_without_new_api_call(self):
        from unittest.mock import patch

        broll_engine._episode_candidate_pool.append({
            "orientation": broll_engine.HORIZONTAL,
            "hit": {"id": 777, "tags": "bitcoin mining server"},
            "origin_query": "bitcoin mining",
        })
        with patch.object(broll_engine, "_score_hit_relevance",
                          return_value={"accepted": True, "score": 1.0}):
            candidates = broll_engine._episode_pool_candidates(
                "bitcoin mining rig", broll_engine.HORIZONTAL, limit=3
            )
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0][0]["id"], 777)
        self.assertEqual(candidates[0][2], "bitcoin mining")

    def test_cached_visual_score_does_not_consume_another_episode_budget(self):
        from unittest.mock import patch
        from media import broll_budget

        broll_budget.reset_episode_budget()
        with patch.object(broll_engine, "is_video_score_cached", return_value=True), \
             patch.object(broll_engine, "score_video_relevance", return_value={"available": True, "accepted": True}):
            broll_engine._score_video_relevance("cached.mp4", "bitcoin mining")
        self.assertEqual(broll_budget.snapshot()["used"]["video_scores"], 0)

    def test_openclip_score_cache_reuses_same_file_and_query(self):
        from unittest.mock import patch
        from media import broll_visual_relevance as relevance

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "sample.mp4")
            with open(path, "wb") as handle:
                handle.write(b"test-video")
            relevance.clear_visual_relevance_cache()
            evidence = {"available": True, "accepted": True, "score": 0.31, "model": "test"}
            with patch.object(relevance, "_score_video_relevance_uncached", return_value=evidence) as scorer:
                first = relevance.score_video_relevance(path, "bitcoin mining")
                second = relevance.score_video_relevance(path, "bitcoin mining")
            self.assertEqual(first, second)
            self.assertTrue(relevance.is_video_score_cached(path, "bitcoin mining"))
            self.assertEqual(scorer.call_count, 1)
            relevance.clear_visual_relevance_cache()


class BrollEpisodeBudgetTests(unittest.TestCase):
    def test_default_asset_budget_covers_long_mini_story_episode(self):
        from unittest.mock import patch
        from media import broll_budget

        with patch.dict(os.environ, {
            "BROLL_MAX_DOWNLOADS": "",
            "BROLL_MAX_VIDEO_SCORES": "",
            "BROLL_MAX_IMAGE_SCORES": "",
            "BROLL_MAX_SECONDS": "",
            "BROLL_MAX_IMAGE_API_REQUESTS": "",
        }):
            self.assertEqual(broll_budget._limit("downloads"), 240)
            self.assertEqual(broll_budget._limit("video_scores"), 320)
            self.assertEqual(broll_budget._limit("image_scores"), 56)
            self.assertEqual(broll_budget._limit("elapsed_seconds"), 1080)
            self.assertEqual(broll_budget._limit("image_api_requests"), 12)

    def test_budget_limits_are_atomic_and_reset_per_episode(self):
        from unittest.mock import patch
        from media import broll_budget

        with patch.dict(os.environ, {"BROLL_MAX_API_REQUESTS": "2", "BROLL_MAX_SECONDS": "900"}):
            broll_budget.reset_episode_budget()
            self.assertTrue(broll_budget.reserve("api_requests")[0])
            self.assertTrue(broll_budget.reserve("api_requests")[0])
            allowed, reason, snapshot = broll_budget.reserve("api_requests")
            self.assertFalse(allowed)
            self.assertEqual(reason, "api_requests_budget_exhausted")
            self.assertEqual(snapshot["used"]["api_requests"], 2)
            broll_budget.reset_episode_budget()
            self.assertEqual(broll_budget.snapshot()["used"]["api_requests"], 0)


    def test_elapsed_budget_counts_only_active_broll_operations(self):
        import time
        from unittest.mock import patch
        from media import broll_budget

        with patch.dict(os.environ, {"BROLL_MAX_SECONDS": "0.05"}):
            broll_budget.reset_episode_budget()
            time.sleep(0.08)
            allowed, reason, snapshot = broll_budget.reserve("api_requests")
            self.assertTrue(allowed, reason)
            self.assertEqual(snapshot["elapsed_scope"], "active_broll_operations_only")

            broll_budget.reset_episode_budget()
            with patch("media.production_telemetry.record_stage") as record_stage:
                with broll_budget.operation("test_broll"):
                    time.sleep(0.08)
                    allowed, reason, snapshot = broll_budget.reserve("api_requests")
                    self.assertFalse(allowed)
                    self.assertEqual(reason, "broll_active_time_budget_exhausted")
                record_stage.assert_called_once()

    def test_reel_queries_multiple_relevance_phrases_per_scene(self):
        from unittest.mock import patch

        calls = []
        broll_engine.reset_episode_rotation()
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(broll_engine, "_api_key", return_value="test-key"), \
             patch.object(broll_engine.media_asset_library, "find_assets", return_value=[]), \
             patch.object(broll_engine, "_episode_pool_candidates", return_value=[]), \
             patch.object(broll_engine, "_query_pixabay", side_effect=lambda query, orientation: calls.append(query) or []):
            result = broll_engine.fetch_pixabay_broll_reel(
                "bitcoin mining, server room, trading desk, blockchain network, digital payment",
                8, cache_dir=directory, max_clips=2,
            )
        self.assertIsNone(result)
        self.assertEqual(len(calls), broll_engine._MAX_QUERIES_PER_REEL)

    def test_workflow_timeout_is_safe_and_long_mode_is_opt_in(self):
        from pathlib import Path

        source = Path(".github/workflows/minimal_story.yml").read_text(encoding="utf-8")
        # 長篇模式已關閉（2026-12-11 起只留一般模式 10–20 分鐘）：timeout 固定 120 分鐘，
        # long_narration=true 時入口直接拒絕，不再以 240 分鐘 opt-in 長篇。
        self.assertRegex(
            source,
            r"minimal-story:\n\s+runs-on: ubuntu-24\.04\n\s+timeout-minutes: 120(?:\n|$)",
        )
        self.assertIn("Reject long-form narration mode", source)
        self.assertNotIn("inputs.long_narration == true && 240", source)
        self.assertIn("MINI_STORY_JOB_TIMEOUT_MINUTES:", source)
        self.assertIn("MINI_STORY_MAX_NARRATION_MINUTES:", source)
        self.assertNotIn("job_timeout_minutes:", source)
        # Only safety switches and the opt-in long-form mode are exposed.
        dispatch_inputs = source.split("  workflow_dispatch:", 1)[1].split("\n\nconcurrency:", 1)[0]
        self.assertIn("      test_mode:", dispatch_inputs)
        self.assertIn("      enable_youtube_upload:", dispatch_inputs)
        self.assertIn("      long_narration:", dispatch_inputs)
        self.assertNotRegex(
            dispatch_inputs,
            r"^      [a-z0-9_]*(?:chars|minutes|ratio|threshold|timeout|score|seconds|count)[a-z0-9_]*:",
        )

        daily_source = Path(".github/workflows/render.yml").read_text(encoding="utf-8")
        self.assertRegex(
            daily_source,
            r"build:\n\s+runs-on: ubuntu-24.04\n\s+timeout-minutes: 180(?:\n|$)",
        )
        self.assertIsNone(
            re.search(
                r"^      (?:rss_[a-z0-9_]+|job_timeout_minutes|visual_[a-z0-9_]+):",
                daily_source,
                flags=re.MULTILINE,
            )
        )
        daily_dispatch = daily_source.split("  workflow_dispatch:", 1)[1].split("\n\nconcurrency:", 1)[0]
        self.assertIn("      test_mode:", daily_dispatch)
        self.assertIn("      enable_youtube_upload:", daily_dispatch)
        # PR #413（2026-12-12）：第三個 dispatch input 是 reuse_script
        #（重用 Muse 寫好的當日劇本快取），與 test_mode／enable_youtube_upload
        # 同為安全開關，不得再增加其他輸入。
        self.assertIn("      reuse_script:", daily_dispatch)
        self.assertEqual(
            len(re.findall(r"^      [a-z0-9_]+:", daily_dispatch, flags=re.MULTILINE)),
            3,
        )



class BrollQueryLearningTests(unittest.TestCase):
    def test_query_feedback_persists_and_successful_queries_rank_first(self):
        import json
        from unittest.mock import patch

        previous = dict(broll_engine._query_feedback)
        try:
            with tempfile.TemporaryDirectory() as directory:
                history_path = os.path.join(directory, "broll_history.json")
                with patch.object(broll_engine, "_history_file", return_value=history_path):
                    broll_engine._query_feedback = {}
                    broll_engine._record_query_feedback("slow generic query", "no_hits")
                    broll_engine._record_query_feedback("slow generic query", "no_hits")
                    broll_engine._record_query_feedback("specific scene query", "hits")
                    broll_engine._record_query_feedback("specific scene query", "selected")
                    ranked = broll_engine._rank_queries_by_history([
                        "explicit story topic", "slow generic query",
                        "unseen query", "specific scene query",
                    ])
                    with open(history_path, encoding="utf-8") as handle:
                        saved = json.load(handle)
            # The script/storyboard's explicit lead topic must remain first;
            # learned feedback ranks only the fallback queries.
            self.assertEqual(ranked[0], "explicit story topic")
            self.assertEqual(ranked[1], "specific scene query")
            self.assertEqual(saved["version"], 2)
            self.assertEqual(saved["query_feedback"]["specific scene query"]["selected"], 1)
            self.assertEqual(saved["query_feedback"]["slow generic query"]["no_hits"], 2)
        finally:
            broll_engine._query_feedback = previous

    def test_broll_history_is_saved_even_when_render_fails(self):
        from pathlib import Path

        action = Path(".github/actions/persist-production-media/action.yml").read_text(encoding="utf-8")
        self.assertIn("- name: Save cross-episode B-roll history", action)
        self.assertIn("if: ${{ always() && inputs.test-mode != 'true' }}", action)
        for path in (
            ".github/workflows/render.yml",
            ".github/workflows/minimal_story.yml",
            ".github/workflows/special_topic.yml",
        ):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("uses: ./.github/actions/persist-production-media", source, path)


if __name__ == "__main__":
    unittest.main()

class BrollOutputScopeTests(unittest.TestCase):
    def test_episode_stats_delta_contains_only_new_short_counters(self):
        from unittest.mock import patch

        previous = {
            broll_engine.HORIZONTAL: {"requested": 10, "success": 7, "failed": 3, "missing_key": 0},
            broll_engine.VERTICAL: {"requested": 2, "success": 1, "failed": 1, "missing_key": 0},
        }
        current = {
            broll_engine.HORIZONTAL: {"requested": 10, "success": 7, "failed": 3, "missing_key": 0},
            broll_engine.VERTICAL: {"requested": 5, "success": 3, "failed": 2, "missing_key": 0},
        }
        with patch.object(broll_engine, "get_episode_stats", return_value=current):
            delta = broll_engine.get_episode_stats_delta(previous)

        self.assertEqual(
            delta,
            {
                broll_engine.HORIZONTAL: {"requested": 0, "success": 0, "failed": 0, "missing_key": 0},
                broll_engine.VERTICAL: {"requested": 3, "success": 2, "failed": 1, "missing_key": 0},
            },
        )

    def test_audit_summary_can_be_scoped_to_shorts_only(self):
        from unittest.mock import patch

        main_audit = {
            "event": "pixabay_visual_screen",
            "visual_relevance": {"available": True, "accepted": False, "score": 0.1},
        }
        short_audit = {
            "event": "pixabay_visual_screen",
            "visual_relevance": {"available": True, "accepted": True, "score": 0.8},
        }
        main_selected = {
            "event": "selected",
            "visual_relevance": {"available": True, "score": 0.2},
        }
        short_selected = {
            "event": "selected",
            "visual_relevance": {"available": True, "score": 0.9},
        }
        with patch.object(broll_engine.broll_budget, "snapshot", return_value={}):
            summary = broll_engine.get_episode_audit_summary(
                audit=[short_audit, short_selected],
                manifest=[{"asset_id": "short-1"}],
            )

        self.assertEqual(summary["visual_screens"], 1)
        self.assertEqual(summary["visual_accepted"], 1)
        self.assertEqual(summary["mean_visual_similarity"], 0.8)
        self.assertEqual(summary["mean_selected_visual_similarity"], 0.9)
        self.assertEqual(summary["pipeline_stages"]["selected_assets"], 1)

    def test_daily_shorts_report_is_registered_only_after_validated_render(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        orchestrator = (root / "build_and_upload.py").read_text(encoding="utf-8")
        shorts = (root / "media" / "short_renderer.py").read_text(encoding="utf-8")
        self.assertIn('production_core.begin_broll_output("short")', shorts)
        self.assertLess(
            shorts.index("finalize_short_output("),
            shorts.index("production_core.write_broll_output_report("),
        )
        short_output = (root / "media" / "short_output.py").read_text(encoding="utf-8")
        self.assertIn("production_core.validate_output(", short_output)
        self.assertIn("production_core.write_broll_episode_report(", orchestrator)
        self.assertIn("production_core.write_broll_audit_report(", orchestrator)
        self.assertNotIn("broll_engine.get_episode_manifest()", orchestrator)
        self.assertNotIn("broll_engine.get_episode_audit()", orchestrator)
        self.assertNotIn("broll_engine.get_episode_stats()", orchestrator)




class BrollCheckpointRestoreTests(unittest.TestCase):
    def test_cached_scene_restores_manifest_audit_and_stats(self):
        broll_engine.reset_episode_rotation()
        records = {
            "source_assets": [{
                "asset_id": "cached-asset-42",
                "orientation": broll_engine.HORIZONTAL,
                "provider": "Pixabay",
            }],
            "search_audit": [{"event": "selected", "asset_id": "cached-asset-42"}],
            "stats": {
                broll_engine.HORIZONTAL: {
                    "requested": 1, "success": 1, "failed": 0, "missing_key": 0,
                },
                broll_engine.VERTICAL: {
                    "requested": 0, "success": 0, "failed": 0, "missing_key": 0,
                },
            },
        }
        restored = broll_engine.restore_episode_records(records)
        self.assertEqual(restored, 1)
        self.assertEqual(broll_engine.get_episode_manifest()[0]["asset_id"], "cached-asset-42")
        self.assertEqual(broll_engine.get_episode_audit()[0]["event"], "selected")
        self.assertEqual(broll_engine.get_episode_stats()[broll_engine.HORIZONTAL]["success"], 1)
        self.assertIn("cached-asset-42", broll_engine._episode_used_ids)
        broll_engine.reset_episode_rotation()


class BrollContextualFallbackTests(unittest.TestCase):
    def test_quantum_story_does_not_fall_back_to_generic_trading_footage(self):
        queries = broll_engine._contextual_fallback_queries(
            ["bitcoin quantum computer", "quantum processor research lab"]
        )
        self.assertEqual(
            queries,
            ["quantum computing laboratory", "quantum processor research lab"],
        )
        self.assertFalse(any("trading" in query or "market" in query for query in queries))

    def test_market_story_gets_market_specific_fallbacks(self):
        queries = broll_engine._contextual_fallback_queries(
            ["bitcoin price decline", "financial market chart"]
        )
        self.assertEqual(
            queries,
            ["financial market chart analysis", "trader analyzing market screens"],
        )

    def test_image_fallback_is_limited_to_seven_seconds_and_motion_varies(self):
        from unittest.mock import patch
        broll_engine.reset_episode_rotation()
        with tempfile.TemporaryDirectory() as directory:
            image_path = os.path.join(directory, "image.mp4")
            with open(image_path, "wb") as handle:
                handle.write(b"image")
            with patch.object(broll_engine, "_api_key", return_value=""), \
                 patch.object(broll_engine, "fetch_pixabay_image_reel", return_value=image_path) as image, \
                 patch.object(broll_engine, "_probe_media_duration", return_value=7.0), \
                 patch.object(broll_engine, "_write_concat_list"), \
                 patch.object(broll_engine.subprocess, "run"), \
                 patch.object(broll_engine.media_asset_library, "find_assets_many", return_value={}):
                broll_engine.fetch_pixabay_broll_reel(
                    ["bitcoin mining", "bitcoin mining facility"], 32,
                    cache_dir=directory, max_clips=1,
                )
        self.assertEqual(image.call_args.args[1], 7.0)
        self.assertEqual(image.call_args.kwargs["motion"], "slow_zoom_in")


class EditorKeywordMatchTests(unittest.TestCase):
    """The program must match B-roll exactly like the asset editor does.

    Editor rule (docs/book-deep-dive-editor/index.html, dispatchAutoCuration):
    haystack = title + tags + search_query + keywords + creator; a whole
    suggested term hit scores +4, each >=4-char word hit +1; score >= 2
    accepts; generic fallback terms never score; license is enforced by the
    caller, not the scorer.

    One deliberate deviation: the program's haystack EXCLUDES search_query.
    In the editor that field is a human's search (a curation signal); in the
    program it is the retrieval query that found the asset, so including it
    lets an asset self-certify (MVRV's ECG video scored 9 from its own
    stored query while its title/tags matched nothing).
    """

    def setUp(self):
        from media.broll_query import score_editor_keyword_match
        self.score = score_editor_keyword_match

    def test_whole_term_match_scores_four_points(self):
        asset = {
            "title": "financial market chart",
            "tags": "stock market",
            "search_query": "financial market chart",
            "keywords": ["chart"],
            "creator": "photographer",
        }
        result = self.score(asset, ["financial market chart"])
        self.assertEqual(result["score"], 4 + 3)  # term +4, financial/market/chart +1 each
        self.assertTrue(result["accepted"])
        self.assertEqual(result["matched_terms"], ["financial market chart"])

    def test_word_match_scores_one_point_per_word(self):
        asset = {"title": "thermometer gauge", "tags": "", "search_query": "", "creator": ""}
        result = self.score(asset, ["thermometer gauge temperature"])
        # Whole phrase is absent; thermometer + gauge each +1, temperature misses.
        self.assertEqual(result["score"], 2)
        self.assertTrue(result["accepted"])
        self.assertEqual(result["matched_words"], ["gauge", "thermometer"])

    def test_below_threshold_is_rejected(self):
        asset = {"title": "tropical beach sunset", "tags": "ocean", "search_query": "", "creator": ""}
        result = self.score(asset, ["bitcoin mining"])
        self.assertEqual(result["score"], 0)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["reason"], "editor_keyword_below_threshold")

    def test_generic_fallback_terms_never_score(self):
        asset = {
            "title": "cryptocurrency industry startup",
            "tags": "digital finance",
            "search_query": "technology startup",
            "creator": "",
        }
        result = self.score(
            asset,
            ["cryptocurrency industry", "digital finance", "technology startup"],
        )
        self.assertEqual(result["score"], 0)
        self.assertFalse(result["accepted"])

    def test_short_words_do_not_score(self):
        asset = {"title": "btc eth wallet", "tags": "", "search_query": "", "creator": ""}
        # "btc" and "eth" are under 4 chars so they never earn word points;
        # only "wallet" scores, which stays below the threshold.
        result = self.score(asset, ["btc wallet"])
        self.assertEqual(result["score"], 1)
        self.assertFalse(result["accepted"])

    def test_keywords_list_is_part_of_haystack(self):
        asset = {"title": "", "tags": "", "search_query": "", "keywords": ["blockchain", "ledger"], "creator": ""}
        result = self.score(asset, ["blockchain network"])
        self.assertEqual(result["score"], 1)  # blockchain +1; network misses
        self.assertFalse(result["accepted"])

    def test_search_query_alone_cannot_self_certify_a_match(self):
        # MVRV 心電圖影片：標題／標籤完全沒有查詢詞，舊版因 search_query
        # 與查詢字串相同而拿到完整詞組 +4 與三個單詞分（共 9 分）；
        # 排除 search_query 後只剩標題／標籤的真實命中（此例為 0 分）。
        asset = {
            "title": "electrocardiogram, ECG, cardiology, heart, heartbeat, diagnostics, medical",
            "tags": "electrocardiogram, ECG, cardiology, heart, heartbeat, diagnostics, medical",
            "search_query": "curve standard deviation chart monitor",
            "creator": "",
        }
        result = self.score(asset, ["curve standard deviation chart monitor"])
        self.assertEqual(result["matched_terms"], [])
        self.assertEqual(result["score"], 0)


class EditorKeywordDecisionTests(unittest.TestCase):
    """Keyword acceptance + CLIP veto, as wired into broll_engine."""

    def _decision(self, fields, query, clip_score):
        visual = (
            {"available": True, "accepted": clip_score >= 0.22, "score": clip_score,
             "reason": "visual_match"}
            if clip_score is not None else {"available": False, "accepted": False, "score": 0.0}
        )
        return broll_engine._editor_keyword_decision(fields, query, visual)

    def test_mediocre_clip_with_strong_keywords_is_rejected(self):
        # H3：選片否決線與預檢門檻對齊為 0.22。關鍵字再強，CLIP 0.18 的
        # 片在選片時就否決，不再先渲染、再被預檢否決（run 48919217824 R2）。
        fields = {"title": "financial market chart", "tags": "stock market trading", "creator": ""}
        decision = self._decision(fields, "financial market chart", 0.18)
        self.assertFalse(decision["accepted"])
        self.assertEqual(decision["reason"], "clip_unrelated_below_floor")
        self.assertEqual(decision["score"], 7)

    def test_unrelated_clip_below_veto_floor_is_rejected(self):
        fields = {"title": "bitcoin mining rig", "tags": "bitcoin mining rig", "creator": ""}
        decision = self._decision(fields, "bitcoin mining rigs", 0.05)
        self.assertFalse(decision["accepted"])
        self.assertEqual(decision["reason"], "clip_unrelated_below_floor")

    def test_no_keywords_and_low_clip_is_rejected(self):
        fields = {"title": "tropical beach sunset", "tags": "ocean waves", "creator": ""}
        decision = self._decision(fields, "bitcoin mining", 0.05)
        self.assertFalse(decision["accepted"])
        self.assertEqual(decision["reason"], "editor_keyword_below_threshold")

    def test_direction_mismatch_is_rejected_even_with_keywords(self):
        fields = {"title": "bitcoin bull rally surge", "tags": "bull market rally", "creator": ""}
        decision = self._decision(fields, "bitcoin crash selloff", 0.28)
        self.assertFalse(decision["accepted"])
        self.assertEqual(decision["reason"], "direction_mismatch")

    def test_medical_footage_is_rejected_in_a_non_medical_scene(self):
        # MVRV S6 Z-Score：心電圖影片靠 query 的 curve/monitor 兩詞命中
        #（關鍵字 2 分、CLIP 0.23 都通過），畫面卻是醫療監測儀。
        # 醫療領域錯配直接否決；交易螢幕圖（同樣 2 分）不受影響。
        ecg = {
            "title": "electrocardiogram, ECG, cardiology, heart, heart-rhythm, heartbeat, diagnostics, medical, hospital, healthcare, medical-device, recording, electrocardiograph, chart, paper, waveform, monitor, examination, clinical, cardiac-diagnostics",
            "tags": "electrocardiogram, ECG, cardiology, heart, heartbeat, diagnostics, medical, hospital, monitor, chart",
            "creator": "",
        }
        decision = self._decision(ecg, "curve standard deviation chart monitor", 0.23)
        self.assertFalse(decision["accepted"])
        self.assertEqual(decision["reason"], "medical_domain_mismatch")
        self.assertTrue(decision["medical_mismatch"])
        trading = {
            "title": "stock, trading, monitor, business, finance, exchange, investment, market, trade, data, graph, economy, financial, currency, chart, information, technology",
            "tags": "stock trading monitor chart",
            "creator": "",
        }
        self.assertTrue(self._decision(trading, "curve standard deviation chart monitor", 0.28)["accepted"])

    def test_medical_scene_is_not_vetoed_by_the_medical_guard(self):
        fields = {"title": "electrocardiogram heart monitor hospital", "tags": "ECG cardiology", "creator": ""}
        decision = self._decision(fields, "electrocardiogram heart monitor", 0.25)
        self.assertTrue(decision["accepted"])
        self.assertEqual(decision["reason"], "editor_keyword_match")

    def test_covid_temperature_footage_is_rejected_in_a_thermometer_scene(self):
        # MVRV Shorts：COVID 量體溫影片靠 temperature／thermometer 兩詞命中
        #（關鍵字 2 分、CLIP 0.17 低於 0.22 對齊否決線），畫面卻是疫情篩檢。
        # 疫情詞彙補進醫療集合後，coronavirus／covid-19／pandemic 直接否決；
        # 溫度計場景的查詢本身不含醫療詞，否決不受影響。
        covid = {
            "title": "coronavirus, COVID-19, temperature screening, infrared thermometer, health check, face mask, handwashing, hand sanitizer, hygiene, prevention, school, student, health worker, glove, entrance, queue, Vietnam, outdoor, pandemic, protective measure",
            "tags": "coronavirus, COVID-19, temperature screening, infrared thermometer, health check, face mask, handwashing, hand sanitizer, hygiene, prevention, school, student, health worker, glove, entrance, queue, Vietnam, outdoor, pandemic, protective measure",
            "creator": "",
        }
        decision = self._decision(covid, "thermometer gauge temperature measurement", 0.17)
        self.assertFalse(decision["accepted"])
        self.assertEqual(decision["reason"], "medical_domain_mismatch")
        self.assertTrue(decision["medical_mismatch"])
        thermometer = {
            "title": "thermometer, temperature gauge, measurement, celsius, close-up, analog dial, instrument",
            "tags": "thermometer, temperature gauge, measurement, celsius, close-up, analog dial, instrument",
            "creator": "",
        }
        self.assertTrue(self._decision(thermometer, "thermometer gauge temperature measurement", 0.25)["accepted"])

    def test_supermarket_cart_is_rejected_for_a_financial_market_scene(self):
        # MVRV S2：超市購物車影片靠 market 一詞誤配（market 是 supermarket
        # 的子字串）。整詞比對修掉子字串命中後，supermarket／grocery 領域
        # 否決再擋一層；真正講市場的素材（financial market chart）不受影響。
        cart = {
            "title": "supermarket, shopping cart, store aisle, grocery aisle, retail, grocery shopping, store shelf, packaged goods, price tag, customer, household product, food, beverage, shopping, camera movement, supermarket aisle",
            "tags": "supermarket, shopping cart, store aisle, grocery aisle, retail, grocery shopping, store shelf, packaged goods, price tag, customer, household product, food, beverage, shopping, camera movement, supermarket aisle",
            "creator": "",
        }
        decision = self._decision(cart, "market data", 0.28)
        self.assertFalse(decision["accepted"])
        self.assertEqual(decision["reason"], "grocery_domain_mismatch")
        self.assertTrue(decision["grocery_mismatch"])
        market = {
            "title": "financial market chart", "tags": "stock market trading data", "creator": "",
        }
        self.assertTrue(self._decision(market, "market data", 0.28)["accepted"])

    def test_abstract_background_is_rejected_for_a_statistics_scene(self):
        # MVRV S6：藍色抽象背景靠 data 一詞命中（CLIP 0.24 通過），畫面卻
        # 不是鐘形曲線／統計圖表。統計需求場景必須有 chart／graph／statistics
        # 等證據詞；圖表筆電素材（chart＋graph＋statistics）不受影響。
        abstract = {
            "title": "digital background, technology, data, network, communication, cyberspace, futuristic, abstract, blue, geometric, animation, motion graphics, interface, line, rectangle, information technology, virtual, science, global, business",
            "tags": "digital background, technology, data, network, communication, cyberspace, futuristic, abstract, blue, geometric, animation, motion graphics, interface, line, rectangle, information technology, virtual, science, global, business",
            "creator": "",
        }
        decision = self._decision(abstract, "statistics bell curve standard deviation chart monitor", 0.24)
        self.assertFalse(decision["accepted"])
        self.assertEqual(decision["reason"], "statistics_evidence_missing")
        self.assertTrue(decision["statistics_mismatch"])
        chart = {
            "title": "business, finance, analysis, data, chart, graph, report, laptop, computer, keyboard, hand, typing, desk, office, document, statistics, accounting, planning, profit",
            "tags": "business, finance, analysis, data, chart, graph, report, laptop, computer, keyboard, hand, typing, desk, office, document, statistics, accounting, planning, profit",
            "creator": "",
        }
        self.assertTrue(self._decision(chart, "statistics bell curve standard deviation chart monitor", 0.26)["accepted"])

    def test_statistics_rule_does_not_fire_without_a_statistics_query(self):
        # 非統計場景不受統計證據規則影響：同一抽象背景在一般科技場景仍可入選。
        abstract = {
            "title": "digital background, technology, data, network, futuristic, abstract, blue",
            "tags": "digital background, technology, data, network, futuristic, abstract, blue",
            "creator": "",
        }
        decision = self._decision(abstract, "technology data network", 0.25)
        self.assertTrue(decision["accepted"])
        self.assertEqual(decision["reason"], "editor_keyword_match")

    def test_missing_clip_evidence_cannot_veto(self):
        fields = {"title": "bitcoin mining rig", "tags": "bitcoin mining", "creator": ""}
        decision = self._decision(fields, "bitcoin mining", None)
        self.assertTrue(decision["accepted"])


class EditorKeywordSelectionTests(unittest.TestCase):
    """End-to-end selection through fetch_pixabay_broll (library path)."""

    def _record(self, directory, filename, title, tags):
        path = os.path.join(directory, filename)
        with open(path, "wb") as handle:
            handle.write(b"cached-video")
        return {
            "asset_key": filename.replace(".mp4", ""),
            "source_id": f"pixabay:{filename}:horizontal",
            "path": path, "provider": "Pixabay", "creator": "creator",
            "source_url": "https://pixabay.com/videos/example/",
            "title": title, "tags": tags,
            "license": "Pixabay Content License",
            "license_status": "commercial_allowed_with_restrictions",
            "duration_seconds": 4,
        }

    def test_clip_below_aligned_floor_is_rejected_even_with_keyword_match(self):
        # H3：CLIP 0.18 低於對齊後的 0.22 否決線，關鍵字命中也不選；
        # 舊行為（0.10 線）會選進來、再被預檢否決。
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            record = self._record(
                directory, "chart1.mp4",
                "financial market chart", "financial market chart stock trading",
            )
            broll_engine.reset_episode_rotation()
            with (
                patch.object(
                    broll_engine.media_asset_library, "find_assets_many",
                    side_effect=lambda queries, **kwargs: {query: [record] for query in queries},
                ),
                patch.object(broll_engine, "_api_key", return_value=""),
                patch.object(broll_engine, "score_video_relevance", return_value={
                    "available": True, "accepted": False, "score": 0.18,
                    "frame_scores": [0.17, 0.18, 0.19],
                    "reason": "visual_similarity_below_threshold", "model": "test",
                }),
            ):
                result = broll_engine.fetch_pixabay_broll(
                    "financial market chart", cache_dir=directory
                )
            self.assertIsNone(result)
            self.assertEqual(len(broll_engine.get_episode_manifest()), 0)

    def test_keyword_match_but_clip_below_veto_is_rejected(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            record = self._record(
                directory, "rig1.mp4",
                "bitcoin mining rig", "bitcoin mining rig",
            )
            broll_engine.reset_episode_rotation()
            with (
                patch.object(
                    broll_engine.media_asset_library, "find_assets_many",
                    side_effect=lambda queries, **kwargs: {query: [record] for query in queries},
                ),
                patch.object(broll_engine, "_api_key", return_value=""),
                patch.object(broll_engine, "score_video_relevance", return_value={
                    "available": True, "accepted": False, "score": 0.05,
                    "frame_scores": [0.04, 0.05, 0.06],
                    "reason": "visual_similarity_below_threshold", "model": "test",
                }),
            ):
                result = broll_engine.fetch_pixabay_broll(
                    "bitcoin mining rigs", cache_dir=directory
                )
            self.assertIsNone(result)
            self.assertEqual(broll_engine.get_episode_manifest(), [])
            self.assertTrue(any(
                item.get("event") == "library_rejected"
                for item in broll_engine.get_episode_audit()
            ))


class EditorSuggestedKeywordTests(unittest.TestCase):
    """suggested_editor_keywords mirrors the asset editor's table exactly."""

    def test_mvrv_narration_maps_to_bitcoin_terms(self):
        from media.broll_query import suggested_editor_keywords

        terms = suggested_editor_keywords(
            "MVRV 是溫度計，不是水晶球。市值除以實現市值，比特幣的價格"
            "在高點時平均獲利很高，投資人要留意風險。"
        )
        self.assertIn("Bitcoin", terms)
        self.assertIn("BTC", terms)
        self.assertIn("cryptocurrency", terms)
        self.assertIn("financial risk", terms)
        self.assertLessEqual(len(terms), 7)
        # 「價格」規則本身存在，但本段前 7 個詞已滿時會被截掉（與編輯器相同）。
        self.assertIn(
            "cryptocurrency price chart",
            suggested_editor_keywords("比特幣的價格在高點時回落。"),
        )

    def test_no_rule_match_falls_back_to_generic_terms(self):
        from media.broll_query import suggested_editor_keywords

        terms = suggested_editor_keywords("今天天氣很好，適合出門散步。")
        self.assertEqual(
            terms,
            ["cryptocurrency industry", "digital finance", "technology startup"],
        )

    def test_plural_query_word_matches_singular_tag(self):
        from media.broll_query import score_editor_keyword_match

        asset = {"title": "fund flow money", "tags": "fund flow", "creator": ""}
        result = score_editor_keyword_match(asset, ["fund flows"])
        self.assertEqual(result["score"], 2)
        self.assertTrue(result["accepted"])

    def test_editor_terms_accept_bitcoin_tagged_clip_for_descriptive_query(self):
        hit = {
            "title": "bitcoin price chart",
            "tags": "bitcoin, cryptocurrency, price chart, market",
            "creator": "creator",
        }
        decision = broll_engine._editor_keyword_decision(
            broll_engine._candidate_fields(hit),
            "curve standard deviation chart monitor",
            terms=["Bitcoin", "BTC", "cryptocurrency", "cryptocurrency price chart", "market data"],
        )
        self.assertTrue(decision["accepted"])
        self.assertGreaterEqual(decision["score"], 4)
        # 評分器會把詞轉小寫比對，matched_terms 以小寫回傳。
        self.assertIn("bitcoin", decision["keyword"]["matched_terms"])


class MultiOffsetReelTests(unittest.TestCase):
    """One long source yields several distinct windows instead of one 5s take."""

    def _fake_ffmpeg(self, calls):
        def fake(command, **kwargs):
            if command[0] == "ffprobe":
                from types import SimpleNamespace
                return SimpleNamespace(stdout="20.0")
            calls.append(list(command))
            with open(command[-1], "wb") as handle:
                handle.write(b"rendered")
            return None
        return fake

    def test_one_twenty_second_source_fills_twenty_second_scene(self):
        import random
        from unittest.mock import patch

        calls = []
        # A fresh Pixabay id per run: the episode history remembers used ids,
        # so a fixed id would be skipped as a duplicate on a repeat run.
        asset_id = random.randint(100_000_000, 999_999_999)

        def fake_query(query, orientation):
            return [{
                "id": asset_id,
                "tags": "bitcoin blockchain market",
                "duration": 20,
                "videos": {"large": {"url": "https://example.test/clip.mp4"}},
                "pageURL": "https://pixabay.com/videos/example/",
                "user": "creator",
            }]

        def fake_download(url, path):
            with open(path, "wb") as handle:
                handle.write(b"video")
            return True

        broll_engine.reset_episode_rotation()
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(broll_engine, "_api_key", return_value="test-key"), \
                 patch.object(broll_engine, "_episode_pool_candidates", return_value=[]), \
                 patch.object(broll_engine.media_asset_library, "find_assets_many", return_value={}), \
                 patch.object(broll_engine, "_query_pixabay", side_effect=fake_query), \
                 patch.object(broll_engine, "_rank_queries_by_history", side_effect=lambda values: values), \
                 patch.object(broll_engine, "_download", side_effect=fake_download), \
                 patch.object(broll_engine, "score_video_relevance", return_value={
                     "available": True, "accepted": True, "score": 0.25,
                     "reason": "visual_match", "model": "test",
                 }), \
                 patch.object(broll_engine.subprocess, "run", side_effect=self._fake_ffmpeg(calls)):
                result = broll_engine.fetch_pixabay_broll_reel(
                    "bitcoin blockchain", 20,
                    cache_dir=directory, clip_seconds=5.0, max_clips=1,
                )
            self.assertIsNotNone(result)
            self.assertTrue(os.path.isfile(result))
            trims = [c for c in calls if c[0] == "ffmpeg" and "-ss" in c and "-t" in c]
            offsets = sorted(float(c[c.index("-ss") + 1]) for c in trims)
            self.assertEqual(offsets, [0.0, 5.0, 10.0, 15.0])


class BrollSingleWordFallbackTests(unittest.TestCase):
    """G3：複合查詢 0 接受時退回單詞查詢（run 48917004431 的 S1）。

    當時 S1 查詢 "thermometer gauge temperature measurement" 的 8 個 Pixabay
    候選全因編輯器關鍵字分數 0-1 被拒，退回靜態金幣照，預檢再否決後走進
    原生重製。單詞 "thermometer" 本身就是計分詞彙時，溫度計素材得 5 分通過；
    只含 "temperature" 的冰柱素材仍是 0 分；醫療否決不受影響。
    """

    EDITOR_TERMS = [
        "cryptocurrency price chart", "market data", "cryptocurrency industry",
        "digital finance", "technology startup",
    ]
    THERMOMETER_HIT = {
        "id": 999001,
        "title": "Thermometer gauge temperature measurement",
        "tags": "thermometer temperature gauge",
        "duration": 12,
        "videos": {"large": {"url": "https://example.test/thermometer.mp4"}},
        "pageURL": "https://pixabay.com/videos/thermometer/",
        "user": "creator",
    }
    ICICLE_HIT = {
        "id": 999002,
        "title": "Icicle melting in spring",
        "tags": "icicle temperature winter",
        "duration": 10,
        "videos": {"large": {"url": "https://example.test/icicle.mp4"}},
        "pageURL": "https://pixabay.com/videos/icicle/",
        "user": "creator",
    }

    def setUp(self):
        import random
        from unittest.mock import patch
        self.addCleanup(patch.stopall)
        # 隨機 Pixabay id：episode history 會持久記住已用 id，固定 id 在
        # 重跑時會被當成重複而跳過（見 MultiOffsetReelTests 的註解）。
        self.thermometer_id = random.randint(100_000_000, 999_999_999)
        self.thermometer_hit = dict(self.THERMOMETER_HIT, id=self.thermometer_id)
        patcher = patch.object(
            broll_engine, "score_video_relevance",
            return_value={
                "available": True, "accepted": True, "score": 0.28,
                "frame_scores": [0.27, 0.29, 0.28], "reason": "visual_match",
                "model": "test",
            },
        )
        patcher.start()
        patcher = patch.object(broll_engine.media_asset_library, "find_assets", return_value=[])
        patcher.start()
        # 測試隔離：reel 先查本地庫（find_assets_many），真實庫存的
        # "bitcoin mining facility" 會搶先命中、讓測試根本不查 Pixabay。
        patcher = patch.object(
            broll_engine.media_asset_library, "find_assets_many", return_value={}
        )
        patcher.start()
        patcher = patch.object(broll_engine.media_asset_library, "find_assets_many", return_value={})
        patcher.start()
        patcher = patch.object(broll_engine.media_asset_library, "register_asset_file", return_value=None)
        patcher.start()

    def _fake_query(self, calls):
        def fake_query(query, orientation="horizontal"):
            calls.append(query)
            if query == "thermometer gauge temperature measurement":
                return [dict(self.ICICLE_HIT)]
            if query == "thermometer":
                return [dict(self.thermometer_hit)]
            return []
        return fake_query

    @staticmethod
    def _fake_download(url, path):
        with open(path, "wb") as handle:
            handle.write(b"video")
        return True

    @staticmethod
    def _fake_ffmpeg(command, **kwargs):
        if command[0] == "ffprobe":
            from types import SimpleNamespace
            return SimpleNamespace(stdout="12.0")
        with open(command[-1], "wb") as handle:
            handle.write(b"rendered")
        return None

    def test_single_word_fallback_queries_take_first_two_topic_words(self):
        from media.broll_query import single_word_fallback_queries
        # J-R1：裸詞 gauge 不再是備援詞（它會拉回車諾比／咖啡機等錯配素材），
        # 故「thermometer gauge temperature measurement」的備援詞是
        # ["thermometer", "temperature"]，不是舊的 ["thermometer", "gauge"]。
        self.assertEqual(
            single_word_fallback_queries(["thermometer gauge temperature measurement"]),
            ["thermometer", "temperature"],
        )
        # 通用詞不當退回查詢；太短的詞不當退回查詢。
        self.assertEqual(
            single_word_fallback_queries(["cryptocurrency industry market data"]),
            ["market", "data"],
        )
        self.assertEqual(single_word_fallback_queries([]), [])
        # P 輪：裸詞 price 不再是備援詞（O 輪加油站油槍照，Pixabay asset 175，
        # tags「price display, price per gallon」）——與 J-R1 的 gauge 同等處理，
        # 故「bitcoin price chart」的備援詞是 ["bitcoin", "chart"]，不是舊的
        # ["bitcoin", "price"]。
        self.assertEqual(single_word_fallback_queries(["bitcoin price chart"]), ["bitcoin", "chart"])

    def test_terms_for_query_scores_fallback_word_on_itself(self):
        # terms=None 交給 _editor_keyword_decision 時代表「用查詢本身計分」
        # （terms or [query]）；score_editor_keyword_match 本身不吃 None，
        # 所以這裡走真正的呼叫點 _editor_keyword_decision 驗證。
        from broll_engine import _candidate_fields, _editor_keyword_decision, _terms_for_query
        words = ["thermometer", "gauge"]
        self.assertIsNone(_terms_for_query("thermometer", self.EDITOR_TERMS, words))
        self.assertEqual(
            _terms_for_query("thermometer gauge temperature measurement", self.EDITOR_TERMS, words),
            self.EDITOR_TERMS,
        )
        self.assertIsNone(_terms_for_query("thermometer", None, words))
        therm = _editor_keyword_decision(
            _candidate_fields(self.THERMOMETER_HIT),
            "thermometer gauge temperature measurement", terms=self.EDITOR_TERMS)
        self.assertFalse(therm.get("accepted"))
        therm_fallback = _editor_keyword_decision(
            _candidate_fields(self.THERMOMETER_HIT), "thermometer",
            terms=_terms_for_query("thermometer", self.EDITOR_TERMS, words))
        self.assertTrue(therm_fallback.get("accepted"))
        self.assertGreaterEqual(therm_fallback.get("score", 0), 2)
        icicle_fallback = _editor_keyword_decision(
            _candidate_fields(self.ICICLE_HIT), "thermometer",
            terms=_terms_for_query("thermometer", self.EDITOR_TERMS, words))
        self.assertFalse(icicle_fallback.get("accepted"))

    def test_fetch_broll_accepts_thermometer_via_single_word_fallback(self):
        from unittest.mock import patch
        calls = []
        broll_engine.reset_episode_rotation()
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(broll_engine, "_api_key", return_value="test-key"), \
                 patch.object(broll_engine, "_episode_pool_candidates", return_value=[]), \
                 patch.object(broll_engine, "_query_pixabay", side_effect=self._fake_query(calls)), \
                 patch.object(broll_engine, "_rank_queries_by_history", side_effect=lambda values: values), \
                 patch.object(broll_engine, "suggested_editor_keywords", return_value=list(self.EDITOR_TERMS)), \
                 patch.object(broll_engine, "_download", side_effect=self._fake_download), \
                 patch.object(broll_engine.subprocess, "run", side_effect=self._fake_ffmpeg):
                result = broll_engine.fetch_pixabay_broll(
                    "thermometer gauge temperature measurement",
                    cache_dir=directory,
                    source_text="MVRV 溫度計：市場平均獲利狀態",
                )
            self.assertIsNotNone(result)
            self.assertIn(str(self.thermometer_id), result)
            self.assertIn("thermometer", calls)
            # 複合查詢先跑、冰柱被拒後才走到單詞退回。
            self.assertLess(
                calls.index("thermometer gauge temperature measurement"),
                calls.index("thermometer"),
            )

    def test_fetch_reel_queries_single_word_fallback(self):
        from unittest.mock import patch
        calls = []
        broll_engine.reset_episode_rotation()
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(broll_engine, "_api_key", return_value="test-key"), \
                 patch.object(broll_engine, "_episode_pool_candidates", return_value=[]), \
                 patch.object(broll_engine, "_query_pixabay", side_effect=self._fake_query(calls)), \
                 patch.object(broll_engine, "_rank_queries_by_history", side_effect=lambda values: values), \
                 patch.object(broll_engine, "suggested_editor_keywords", return_value=list(self.EDITOR_TERMS)), \
                 patch.object(broll_engine, "_download", side_effect=self._fake_download), \
                 patch.object(broll_engine.subprocess, "run", side_effect=self._fake_ffmpeg):
                result = broll_engine.fetch_pixabay_broll_reel(
                    "thermometer gauge temperature measurement", 4,
                    cache_dir=directory, max_clips=1,
                    source_text="MVRV 溫度計：市場平均獲利狀態",
                )
            self.assertIsNotNone(result)
            self.assertTrue(os.path.isfile(result))
            self.assertIn("thermometer", calls)

    def test_fetch_image_accepts_thermometer_via_single_word_fallback(self):
        import media_asset_library
        from unittest.mock import patch
        record = {
            "media_type": "image", "provider": "Pixabay",
            "source_id": "pixabay-image:photo:123456",
            "title": "Thermometer gauge temperature measurement",
            "tags": "thermometer temperature gauge", "creator": "creator",
            "path": "/tmp/thermometer-test.jpg",
        }
        with patch.object(media_asset_library, "pick_assets", return_value=[record]), \
             patch.object(media_asset_library, "get_visual_screening", return_value={
                 "available": True, "score": 0.5, "model": "test",
             }), \
             patch("media.broll_query.suggested_editor_keywords",
                   return_value=list(self.EDITOR_TERMS)):
            result = media_asset_library.fetch_pixabay_image(
                ["thermometer gauge temperature measurement"],
                source_text="MVRV 溫度計：市場平均獲利狀態",
            )
        self.assertEqual(result, "/tmp/thermometer-test.jpg")
