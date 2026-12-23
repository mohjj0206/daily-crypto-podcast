"""Regression tests for Pixabay B-roll helpers."""

import os
import re
import tempfile
import unittest

import broll_engine


class BrollQueryFallbackTests(unittest.TestCase):
    def setUp(self):
        import os
        import tempfile
        from unittest.mock import patch
        self.addCleanup(patch.stopall)
        # 歷史檔隔離：reel 會把選用素材 id 寫回 assets/broll_history.json，
        # 本測試的假素材 id（987654）一旦寫入，下次跑就會被
        # already_used_or_duplicate 擋掉、測試自毒（2026-12-13 第四輪）。
        # 全部歷史讀寫改走每測獨立的暫存檔，不碰 repo 檔案。
        self._history_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._history_dir.cleanup)
        history_path = os.path.join(self._history_dir.name, "broll_history.json")
        patcher = patch.object(broll_engine, "_history_file", return_value=history_path)
        patcher.start()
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
        # reel 路徑查本地庫用的是 find_assets_many（非 find_assets）：不補這道
        # 假值，提交版素材庫裡的 bitcoin mining 素材會先命中、外部搜尋迴圈
        # 根本不跑，本測試的 fallback 順序就測不到（2026-12-13 第四輪）。
        patcher = patch.object(broll_engine.media_asset_library, "find_assets_many", return_value={})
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

class BrollDurationProbeTests(unittest.TestCase):
    def setUp(self):
        import os
        import tempfile
        from unittest.mock import patch
        self.addCleanup(patch.stopall)
        # 歷史檔隔離：reel 會把選用素材 id 寫回 assets/broll_history.json，
        # 本測試的假素材 id 一旦寫入，下次跑就會被 already_used_or_duplicate
        # 擋掉、測試自毒（2026-12-13 第四輪）。全部歷史讀寫改走每測獨立的
        # 暫存檔，不碰 repo 檔案。
        self._history_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._history_dir.cleanup)
        history_path = os.path.join(self._history_dir.name, "broll_history.json")
        patcher = patch.object(broll_engine, "_history_file", return_value=history_path)
        patcher.start()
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
        # reel 路徑查本地庫用的是 find_assets_many（非 find_assets）：不補這道
        # 假值，提交版素材庫裡的 bitcoin mining 素材會先命中、外部搜尋迴圈
        # 根本不跑，本測試的探測邏輯就測不到（2026-12-13 第四輪）。
        patcher = patch.object(broll_engine.media_asset_library, "find_assets_many", return_value={})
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
        # 2026-12-13：格子動態底片已移除，不再有「motion fallback」。
        # 新契約：有 ≥3 秒真實素材時回傳部分成品（剩餘由投影片承擔），
        # 少於 3 秒真實素材才回傳 None。以下 lavfi 一律失敗，模擬圖片與
        # 舊格子補尾都不可用：4 秒真實影片段仍應回傳，不該整段丟棄。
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
                 patch.object(broll_engine.subprocess, "run", side_effect=fake_run):
                result = broll_engine.fetch_pixabay_broll_reel(
                    "bitcoin mining", 8, cache_dir=directory, max_clips=1
                )

        self.assertIsNotNone(result)
        stats = broll_engine.get_episode_stats()[broll_engine.HORIZONTAL]
        manifest = broll_engine.get_episode_manifest()
        # 單一來源優先續取：同一來源（mock 的 ffprobe 一律回 12 秒）連取
        # 兩段 4 秒，湊滿 8 秒目標；成功數以實際段數計。
        self.assertGreaterEqual(len(manifest), 1)
        self.assertEqual(stats["success"], len(manifest))
        self.assertTrue(all(
            item["segment_seconds"] == 4.0 for item in manifest
        ))
        self.assertAlmostEqual(
            sum(item["segment_seconds"] for item in manifest), 8.0
        )

    def test_partial_reel_below_three_seconds_returns_none(self):
        # 真實素材少於 3 秒時回傳 None（不回傳幾乎沒有畫面的短成品）。
        from types import SimpleNamespace
        from unittest.mock import patch

        def fake_query(query, orientation):
            return [{
                "id": 222003,
                "tags": "bitcoin mining rig",
                "duration": 2,
                "videos": {"large": {"url": "https://example.test/clip.mp4"}},
            }]

        def fake_download(url, path):
            with open(path, "wb") as handle:
                handle.write(b"video")
            return True

        def fake_run(command, **kwargs):
            if command[0] == "ffprobe":
                return SimpleNamespace(stdout="2.0")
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
        # 歷史檔隔離：選用假素材（reelcache1 等）會寫回
        # assets/broll_history.json，跨集去重下次跑就把自己擋掉、自毒；
        # mark_asset_used 也會把假 catalog 寫進素材庫，一併擋下。
        self._history_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._history_dir.cleanup)
        history_path = os.path.join(self._history_dir.name, "broll_history.json")
        patch.object(broll_engine, "_history_file", return_value=history_path).start()
        patch.object(broll_engine.media_asset_library, "mark_asset_used").start()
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
                    # Below the editor-rule CLIP veto floor (0.10): keyword match
                    # alone cannot rescue a clip whose frames are unrelated.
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
            # First candidate fails the unified 0.22 gate (0.05); the reel
            # must refill from the next candidate instead of keeping it.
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
            # 自有庫優先：不隔離 find_assets_many，庫裡的 bitcoin mining
            # 素材先命中，外部候選補位路徑根本測不到；歷史檔也隔離，
            # 假 id 的寫入不得污染 repo 歷史檔自毒後續測試。
            patch.object(
                broll_engine, "_history_file",
                return_value=os.path.join(directory, "broll_history.json"),
            ),
            patch.object(broll_engine.media_asset_library, "find_assets_many", return_value={}),
            patch.object(broll_engine.media_asset_library, "register_asset_file", return_value=None),
            patch.object(broll_engine, "_api_key", return_value="test-key"),
            patch.object(broll_engine, "_query_pixabay", return_value=hits),
            patch.object(broll_engine, "_download", side_effect=fake_download),
            patch.object(broll_engine, "score_video_relevance", side_effect=visual_results) as score,
            # Probe by path, not call order: the subject-scale gate probes
            # each segment too, so a fixed call list is exhausted
            # (StopIteration). Source/segment = 12s, finished reel = 4s.
            patch.object(
                broll_engine, "_probe_media_duration",
                side_effect=lambda path: 4.0 if os.path.basename(path).startswith("reel_") else 12.0,
            ),
            patch.object(broll_engine, "_record_history"),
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
                patch.object(
                    broll_engine, "_history_file",
                    return_value=os.path.join(directory, "broll_history.json"),
                ),
                patch.object(broll_engine, "_api_key", return_value="test-key"),
                patch.object(broll_engine.media_asset_library, "find_assets", return_value=[]),
                # Reel 路徑查的是 find_assets_many（自有庫優先），
                # 不隔離會先命中庫存素材、圖片補尾路徑測不到。
                patch.object(broll_engine.media_asset_library, "find_assets_many", return_value={}),
                patch.object(broll_engine.media_asset_library, "register_asset_file", return_value=None),
                patch.object(broll_engine, "_query_pixabay", return_value=[hit]),
                patch.object(broll_engine, "_download", side_effect=fake_download),
                patch.object(broll_engine, "_score_video_relevance", return_value={
                    "available": True, "accepted": True, "score": 0.28,
                    "frame_scores": [0.27, 0.29, 0.28], "reason": "visual_match",
                }),
                # Actual file is only 4s (metadata says 12s): one 4s video
                # segment, then the verified image fills the remaining 4s.
                # A 12s source would now fill the reel with a continuous
                # second segment from the same source instead. Probe by
                # path: the subject-scale gate probes segments too, so a
                # fixed call list is exhausted (StopIteration).
                patch.object(
                    broll_engine, "_probe_media_duration",
                    side_effect=lambda path: 8.0 if os.path.basename(path).startswith("reel_") else 4.0,
                ),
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
        # 動態圖片有磁碟快取（assets/broll_cache/pixabay_image_motion_v2_topic_…）：
        # 前次跑留下的快取會讓本次直接回傳、不跑 ffmpeg，測不到渲染。
        # 先清掉該快取、測完再清掉，不留測試污染。
        cache_path = os.path.join(
            "assets", "broll_cache",
            "pixabay_image_motion_v2_topic_horizontal_slow_zoom_in_8000ms.mp4",
        )
        if os.path.isfile(cache_path):
            os.remove(cache_path)
        try:
            with tempfile.TemporaryDirectory() as directory:
                image = os.path.join(directory, "topic.png")
                with open(image, "wb") as handle:
                    handle.write(b"image")
                with patch.object(broll_engine.media_asset_library, "fetch_pixabay_image", return_value=image):
                    with patch.object(broll_engine.media_asset_library, "_read_records", return_value=[]), patch(
                        "media.broll_visual_relevance.score_image_relevance",
                        return_value={"available": True, "accepted": True, "score": 0.29},
                    ):
                        def fake_ffmpeg(command, **kwargs):
                            with open(command[-1], "wb") as handle:
                                handle.write(b"rendered-video")
                        with patch.object(broll_engine.subprocess, "run", side_effect=fake_ffmpeg) as run:
                            result = broll_engine.fetch_pixabay_image_reel("bitcoin mining", 8, "horizontal")
        finally:
            if os.path.isfile(cache_path):
                os.remove(cache_path)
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
        ), patch(
            "media.broll_visual_relevance.score_image_relevance",
            return_value={"available": True, "accepted": True, "score": 0.29},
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
            self.assertEqual(broll_budget._limit("downloads"), 180)
            self.assertEqual(broll_budget._limit("video_scores"), 220)
            self.assertEqual(broll_budget._limit("image_scores"), 56)
            self.assertEqual(broll_budget._limit("elapsed_seconds"), 720)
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
        # Only safety/opt-in switches are exposed (test mode, upload and
        # privacy gates, script reuse, Azure opt-in, manual review) — no
        # tuning knobs for thresholds/timeouts/counts.
        self.assertEqual(
            re.findall(r"^      ([a-z0-9_]+):", daily_dispatch, flags=re.MULTILINE),
            [
                "test_mode",
                "enable_youtube_upload",
                "reuse_script",
                "privacy_status",
                "use_azure",
                "manual_audio_review_completed",
                "strict_review_evidence_path",
            ],
        )
        self.assertNotRegex(
            daily_dispatch,
            r"^      [a-z0-9_]*(?:chars|minutes|ratio|threshold|timeout|score|seconds|count)[a-z0-9_]*:",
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
            # 自有庫優先：不隔離 find_assets_many，庫存影片先填滿 reel，
            # 圖片 fallback 永遠不會被呼叫（call_args 為 None）。
            with patch.object(
                     broll_engine, "_history_file",
                     return_value=os.path.join(directory, "broll_history.json"),
                 ), \
                 patch.object(broll_engine.media_asset_library, "find_assets_many", return_value={}), \
                 patch.object(broll_engine, "_api_key", return_value=""), \
                 patch.object(broll_engine, "fetch_pixabay_image_reel", return_value=image_path) as image, \
                 patch.object(broll_engine, "_probe_media_duration", return_value=7.0), \
                 patch.object(broll_engine, "_write_concat_list"), \
                 patch.object(broll_engine.subprocess, "run"):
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


class EditorKeywordDecisionTests(unittest.TestCase):
    """Keyword acceptance + CLIP veto, as wired into broll_engine."""

    def _decision(self, fields, query, clip_score):
        visual = (
            {"available": True, "accepted": clip_score >= 0.22, "score": clip_score,
             "reason": "visual_match"}
            if clip_score is not None else {"available": False, "accepted": False, "score": 0.0}
        )
        return broll_engine._editor_keyword_decision(fields, query, visual)

    def test_mediocre_clip_with_strong_keywords_is_rejected_by_unified_gate(self):
        # 第五輪（run 49108840641）：關鍵字再強也不能救 0.22 以下的 CLIP——
        # 0.18 分的素材過去會被選上片（7 支低於門檻素材、28 秒），現在拒絕。
        fields = {"title": "financial market chart", "tags": "stock market trading", "creator": ""}
        decision = self._decision(fields, "financial market chart", 0.18)
        self.assertFalse(decision["accepted"])
        self.assertEqual(decision["reason"], "visual_similarity_below_threshold")
        self.assertEqual(decision["score"], 7)

    def test_unrelated_clip_below_unified_gate_is_rejected(self):
        fields = {"title": "bitcoin mining rig", "tags": "bitcoin mining rig", "creator": ""}
        decision = self._decision(fields, "bitcoin mining rigs", 0.05)
        self.assertFalse(decision["accepted"])
        self.assertEqual(decision["reason"], "visual_similarity_below_threshold")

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

    def test_unavailable_clip_evidence_fails_closed(self):
        # 第五輪：沒有可用的 CLIP 證據（模型缺失／額度用完／分析失敗）
        # 不能靠關鍵字放行——未驗證的素材不得上片（fail closed）。
        # visual=None（尚未篩查，metadata 預篩階段）才不受此限。
        fields = {"title": "bitcoin mining rig", "tags": "bitcoin mining", "creator": ""}
        decision = self._decision(fields, "bitcoin mining", None)
        self.assertFalse(decision["accepted"])
        decision_unscreened = broll_engine._editor_keyword_decision(
            fields, "bitcoin mining", None
        )
        self.assertTrue(decision_unscreened["accepted"])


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

    def test_low_clip_score_with_keyword_match_is_rejected_by_unified_gate(self):
        # 第五輪（run 49108840641）：0.18 分、關鍵字滿分的素材過去會被選上
        # 片（manifest 仍記 visual_relevance.accepted=false）；現在 gate
        # 拒絕＝真正排除，不進 manifest、不上片。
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
            self.assertEqual(broll_engine.get_episode_manifest(), [])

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
