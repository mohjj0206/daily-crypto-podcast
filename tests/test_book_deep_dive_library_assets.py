import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.book_deep_dive_assets import apply_manual_image_assets


class BookDeepDiveLibraryAssetTests(unittest.TestCase):
    def test_manifest_can_reference_an_approved_cached_asset(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library = root / "assets" / "media_library"
            files = library / "files"
            catalog = library / "catalog"
            files.mkdir(parents=True)
            catalog.mkdir(parents=True)
            key = "a" * 32
            media = files / (key + ".mp4")
            media.write_bytes(b"cached-video-content")
            import hashlib
            digest = hashlib.sha256(media.read_bytes()).hexdigest()
            (catalog / (key + ".json")).write_text(json.dumps({
                "asset_key": key,
                "sha256": digest,
                "relative_path": "files/" + media.name,
                "media_type": "video",
                "provider": "Pixabay",
                "source_id": "pixabay:123",
                "title": "Bitcoin exchange",
                "creator": "creator",
                "license": "Pixabay Content License",
                "license_url": "https://pixabay.com/service/license/",
                "license_status": "commercial_allowed_with_restrictions",
                "auto_reuse": True,
            }), encoding="utf-8")
            manifest = root / "assets" / "book_deep_dive" / "ep01" / "assets.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "schema_version": 1,
                "episode_id": "ep01",
                "assets": [{
                    "id": "cached_bitcoin",
                    "library_asset_key": key,
                    "chapter": 0,
                    "anchor_text": "Bitcoin exchange",
                    "duration_seconds": 6,
                }],
            }), encoding="utf-8")
            package = {"episode_id": "ep01", "story": {"slides": [{
                "dialogue": [{"text": "Bitcoin exchange brings the market together."}]
            }]}}
            audit = apply_manual_image_assets(package, root=root, episode_id="ep01")
            self.assertEqual(audit["status"], "passed")
            manual = package["story"]["slides"][0]["manual_visual_assets"][0]
            self.assertEqual(manual["library_asset_key"], key)
            # 釘選（run 48898128167）：apply 通過後立刻複製到 staging，渲染讀副本；
            # 原始路徑保留在 source_path。
            self.assertEqual(
                manual["path"], "assets/manual_staging/ep01/cached_bitcoin.mp4")
            self.assertEqual(
                manual["source_path"], "assets/media_library/files/" + media.name)
            self.assertEqual(manual["content_sha256"], digest)
            self.assertTrue((root / manual["path"]).is_file())
            self.assertEqual((root / manual["path"]).read_bytes(), b"cached-video-content")

    def _write_library_video(self, root, key):
        library = root / "assets" / "media_library"
        files = library / "files"
        catalog = library / "catalog"
        files.mkdir(parents=True, exist_ok=True)
        catalog.mkdir(parents=True, exist_ok=True)
        media = files / (key + ".mp4")
        media.write_bytes(b"cached-video-content")
        import hashlib
        digest = hashlib.sha256(media.read_bytes()).hexdigest()
        (catalog / (key + ".json")).write_text(json.dumps({
            "asset_key": key,
            "sha256": digest,
            "relative_path": "files/" + media.name,
            "media_type": "video",
            "provider": "Pixabay",
            "source_id": "pixabay:123",
            "title": "Bitcoin exchange",
            "creator": "creator",
            "license": "Pixabay Content License",
            "license_url": "https://pixabay.com/service/license/",
            "license_status": "commercial_allowed_with_restrictions",
            "auto_reuse": True,
        }), encoding="utf-8")
        return digest

    def test_auto_mini_story_asset_with_missing_library_key_is_skipped(self):
        # run 48892059024：Mini Story 核准稿 mini_auto_c4_p2 參照的素材庫
        # key 064bec37… 已不在 Actions 快取還原的素材庫裡，整支製片在開頭
        # 即硬失敗。自動策展素材應跳過並記錄、改用自動視覺，不擋整支片。
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            good_key = "a" * 32
            self._write_library_video(root, good_key)
            source_hash = "0" * 64
            manifest = root / "assets" / "mini_story" / "mini_story_0123456789abcdef" / "assets.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "schema_version": 1,
                "episode_id": "mini_story_0123456789abcdef",
                "source_sha256": source_hash,
                "assets": [
                    {"id": "mini_auto_c1_p1", "library_asset_key": good_key,
                     "chapter": 0, "anchor_text": "Bitcoin exchange",
                     "duration_seconds": 6},
                    {"id": "mini_auto_c4_p2", "library_asset_key": "0" * 31 + "1",
                     "chapter": 0, "anchor_text": "Bitcoin exchange",
                     "duration_seconds": 8},
                ],
            }), encoding="utf-8")
            package = {"episode_id": "mini_story_0123456789abcdef", "story": {"slides": [{
                "dialogue": [{"text": "Bitcoin exchange brings the market together."}]
            }]}}
            audit = apply_manual_image_assets(
                package, root=root, episode_id="mini_story_0123456789abcdef",
                pipeline="mini_story", source_sha256=source_hash)
            self.assertEqual(audit["status"], "passed")
            self.assertEqual(audit["asset_count"], 1)
            skipped = audit["skipped_stale_auto_assets"]
            self.assertEqual(len(skipped), 1)
            self.assertEqual(skipped[0]["id"], "mini_auto_c4_p2")
            self.assertEqual(skipped[0]["reason"], "library_asset_not_found")

    def test_manual_asset_with_missing_library_key_still_fails(self):
        # 人工指定的素材參照不到素材庫仍是設定錯誤，維持硬失敗。
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = root / "assets" / "book_deep_dive" / "ep01" / "assets.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "schema_version": 1, "episode_id": "ep01",
                "assets": [{"id": "handpicked", "library_asset_key": "c" * 32,
                            "chapter": 0, "anchor_text": "Bitcoin exchange"}],
            }), encoding="utf-8")
            package = {"episode_id": "ep01", "story": {"slides": [{
                "dialogue": [{"text": "Bitcoin exchange"}]
            }]}}
            with self.assertRaisesRegex(ValueError, "素材庫找不到素材"):
                apply_manual_image_assets(package, root=root, episode_id="ep01")

    def test_auto_asset_with_stale_anchor_is_skipped(self):
        # 移植 main 的過期錨點跳過邏輯：自動素材錨點對不上任何一幕時跳過；
        # 人工素材錨點對不上仍硬失敗。
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            good_key = "e" * 32
            self._write_library_video(root, good_key)
            manifest = root / "assets" / "mini_story" / "mini_story_0123456789abcdef" / "assets.json"
            manifest.parent.mkdir(parents=True)
            source_hash = "0" * 64
            manifest.write_text(json.dumps({
                "schema_version": 1,
                "episode_id": "mini_story_0123456789abcdef",
                "source_sha256": source_hash,
                "assets": [{"id": "mini_auto_c1_p9", "library_asset_key": good_key,
                            "chapter": 0, "anchor_text": "這句話不在口播裡",
                            "duration_seconds": 8}],
            }), encoding="utf-8")
            package = {"episode_id": "mini_story_0123456789abcdef", "story": {"slides": [{
                "dialogue": [{"text": "Bitcoin exchange brings the market together."}]
            }]}}
            audit = apply_manual_image_assets(
                package, root=root, episode_id="mini_story_0123456789abcdef",
                pipeline="mini_story", source_sha256=source_hash)
            self.assertEqual(audit["status"], "passed")
            self.assertEqual(audit["asset_count"], 0)
            self.assertEqual(
                audit["skipped_stale_auto_assets"][0]["reason"], "anchor_matches_0")

    def test_apply_marks_auto_curated_flag_for_render_stage(self):
        # run 48898128167：自動素材通過 apply 後檔案在製片中途被清掉，
        # 渲染階段要能認出它是自動策展素材才能跳過；人工素材旗標為 False。
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            auto_key = "a" * 32
            manual_key = "b" * 32
            self._write_library_video(root, auto_key)
            self._write_library_video(root, manual_key)
            source_hash = "0" * 64
            manifest = root / "assets" / "mini_story" / "mini_story_0123456789abcdef" / "assets.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "schema_version": 1,
                "episode_id": "mini_story_0123456789abcdef",
                "source_sha256": source_hash,
                "assets": [
                    {"id": "mini_auto_c1_p1", "library_asset_key": auto_key,
                     "chapter": 0, "anchor_text": "Bitcoin exchange",
                     "duration_seconds": 6},
                    {"id": "handpicked", "library_asset_key": manual_key,
                     "chapter": 1, "anchor_text": "Quantum computing",
                     "duration_seconds": 6},
                ],
            }), encoding="utf-8")
            package = {"episode_id": "mini_story_0123456789abcdef", "story": {"slides": [
                {"dialogue": [{"text": "Bitcoin exchange brings the market together."}]},
                {"dialogue": [{"text": "Quantum computing may change everything."}]},
            ]}}
            audit = apply_manual_image_assets(
                package, root=root, episode_id="mini_story_0123456789abcdef",
                pipeline="mini_story", source_sha256=source_hash)
            self.assertEqual(audit["status"], "passed")
            auto_asset = package["story"]["slides"][0]["manual_visual_assets"][0]
            manual_asset = package["story"]["slides"][1]["manual_visual_assets"][0]
            self.assertIs(auto_asset["auto_curated"], True)
            self.assertIs(manual_asset["auto_curated"], False)

    def test_staged_asset_survives_library_file_deletion_after_apply(self):
        # run 48898128167 的根治：apply 通過後、渲染前，library 原檔被
        # prune／快取輪替刪掉也不該影響製片——渲染讀的是 staging 副本。
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            key = "a" * 32
            digest = self._write_library_video(root, key)
            manifest = root / "assets" / "mini_story" / "mini_story_0123456789abcdef" / "assets.json"
            manifest.parent.mkdir(parents=True)
            source_hash = "0" * 64
            manifest.write_text(json.dumps({
                "schema_version": 1,
                "episode_id": "mini_story_0123456789abcdef",
                "source_sha256": source_hash,
                "assets": [{"id": "mini_auto_c6_p4", "library_asset_key": key,
                            "chapter": 0, "anchor_text": "Bitcoin exchange",
                            "duration_seconds": 6}],
            }), encoding="utf-8")
            package = {"episode_id": "mini_story_0123456789abcdef", "story": {"slides": [{
                "dialogue": [{"text": "Bitcoin exchange brings the market together."}]
            }]}}
            audit = apply_manual_image_assets(
                package, root=root, episode_id="mini_story_0123456789abcdef",
                pipeline="mini_story", source_sha256=source_hash)
            self.assertEqual(audit["status"], "passed")
            staged = root / package["story"]["slides"][0]["manual_visual_assets"][0]["path"]
            # 模擬 prune 在製片中途刪掉 library 原檔。
            (root / "assets" / "media_library" / "files" / (key + ".mp4")).unlink()
            self.assertTrue(staged.is_file())
            self.assertEqual(staged.read_bytes(), b"cached-video-content")

    def test_auto_asset_with_missing_library_file_is_skipped(self):
        # run 48892059024 只攔了 key 找不到；catalog 紀錄還在、檔案已被刪掉
        # 時，自動素材也要跳過（人工素材仍硬失敗）。
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            key = "a" * 32
            self._write_library_video(root, key)
            (root / "assets" / "media_library" / "files" / (key + ".mp4")).unlink()
            source_hash = "0" * 64
            manifest = root / "assets" / "mini_story" / "mini_story_0123456789abcdef" / "assets.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "schema_version": 1,
                "episode_id": "mini_story_0123456789abcdef",
                "source_sha256": source_hash,
                "assets": [{"id": "mini_auto_c1_p1", "library_asset_key": key,
                            "chapter": 0, "anchor_text": "Bitcoin exchange",
                            "duration_seconds": 6}],
            }), encoding="utf-8")
            package = {"episode_id": "mini_story_0123456789abcdef", "story": {"slides": [{
                "dialogue": [{"text": "Bitcoin exchange brings the market together."}]
            }]}}
            audit = apply_manual_image_assets(
                package, root=root, episode_id="mini_story_0123456789abcdef",
                pipeline="mini_story", source_sha256=source_hash)
            self.assertEqual(audit["status"], "passed")
            self.assertEqual(audit["asset_count"], 0)
            self.assertEqual(
                audit["skipped_stale_auto_assets"][0]["reason"], "library_file_missing")

    def test_auto_asset_with_sha_mismatch_is_skipped(self):
        # catalog 紀錄還在、檔案內容已被快取輪替換掉（SHA 不符）：自動素材跳過。
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            key = "a" * 32
            self._write_library_video(root, key)
            (root / "assets" / "media_library" / "files" / (key + ".mp4")).write_bytes(
                b"different-content")
            source_hash = "0" * 64
            manifest = root / "assets" / "mini_story" / "mini_story_0123456789abcdef" / "assets.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "schema_version": 1,
                "episode_id": "mini_story_0123456789abcdef",
                "source_sha256": source_hash,
                "assets": [{"id": "mini_auto_c1_p1", "library_asset_key": key,
                            "chapter": 0, "anchor_text": "Bitcoin exchange",
                            "duration_seconds": 6}],
            }), encoding="utf-8")
            package = {"episode_id": "mini_story_0123456789abcdef", "story": {"slides": [{
                "dialogue": [{"text": "Bitcoin exchange brings the market together."}]
            }]}}
            audit = apply_manual_image_assets(
                package, root=root, episode_id="mini_story_0123456789abcdef",
                pipeline="mini_story", source_sha256=source_hash)
            self.assertEqual(audit["status"], "passed")
            self.assertEqual(audit["asset_count"], 0)
            self.assertEqual(
                audit["skipped_stale_auto_assets"][0]["reason"], "library_sha_mismatch")

    def test_manual_asset_with_missing_library_file_still_fails(self):
        # 人工指定的素材檔案缺失仍是設定錯誤，維持硬失敗（只放寬自動素材）。
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            key = "a" * 32
            self._write_library_video(root, key)
            (root / "assets" / "media_library" / "files" / (key + ".mp4")).unlink()
            manifest = root / "assets" / "book_deep_dive" / "ep01" / "assets.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "schema_version": 1, "episode_id": "ep01",
                "assets": [{"id": "handpicked", "library_asset_key": key,
                            "chapter": 0, "anchor_text": "Bitcoin exchange"}],
            }), encoding="utf-8")
            package = {"episode_id": "ep01", "story": {"slides": [{
                "dialogue": [{"text": "Bitcoin exchange"}]
            }]}}
            with self.assertRaisesRegex(ValueError, "快取檔案不存在"):
                apply_manual_image_assets(package, root=root, episode_id="ep01")

    def test_rejects_review_required_cached_asset(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library = root / "assets" / "media_library"
            files, catalog = library / "files", library / "catalog"
            files.mkdir(parents=True)
            catalog.mkdir(parents=True)
            key = "b" * 32
            media = files / (key + ".mp4")
            media.write_bytes(b"cached-video")
            (catalog / (key + ".json")).write_text(json.dumps({
                "asset_key": key, "relative_path": "files/" + media.name,
                "media_type": "video", "license_status": "review_required",
                "auto_reuse": False,
            }), encoding="utf-8")
            manifest = root / "assets" / "book_deep_dive" / "ep01" / "assets.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "schema_version": 1, "episode_id": "ep01",
                "assets": [{"id": "restricted", "library_asset_key": key,
                            "chapter": 0, "anchor_text": "Bitcoin exchange"}],
            }), encoding="utf-8")
            package = {"episode_id": "ep01", "story": {"slides": [{
                "dialogue": [{"text": "Bitcoin exchange"}]
            }]}}
            with self.assertRaisesRegex(ValueError, "授權狀態"):
                apply_manual_image_assets(package, root=root, episode_id="ep01")
    def test_stale_auto_generated_asset_is_skipped_not_failed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library = root / "assets" / "media_library"
            files, catalog = library / "files", library / "catalog"
            files.mkdir(parents=True)
            catalog.mkdir(parents=True)
            records = {}
            for key in ("a" * 32, "b" * 32):
                media = files / (key + ".mp4")
                media.write_bytes(b"cached-video-" + key.encode())
                digest = hashlib.sha256(media.read_bytes()).hexdigest()
                records[key] = digest
                (catalog / (key + ".json")).write_text(json.dumps({
                    "asset_key": key, "sha256": digest,
                    "relative_path": "files/" + media.name,
                    "media_type": "video", "provider": "Pixabay",
                    "source_id": "pixabay:123", "title": "Bitcoin exchange",
                    "creator": "creator", "license": "Pixabay Content License",
                    "license_url": "https://pixabay.com/service/license/",
                    "license_status": "commercial_allowed_with_restrictions",
                    "auto_reuse": True,
                }), encoding="utf-8")
            manifest = root / "assets" / "book_deep_dive" / "ep01" / "assets.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "schema_version": 1, "episode_id": "ep01",
                "assets": [
                    {"id": "good_auto", "library_asset_key": "a" * 32,
                     "chapter": 0, "anchor_text": "Bitcoin exchange",
                     "duration_seconds": 6, "auto_generated": True,
                     "asset_origin": "ai_auto"},
                    {"id": "stale_auto", "library_asset_key": "b" * 32,
                     "chapter": 0, "anchor_text": "This line was removed from the script",
                     "duration_seconds": 6, "auto_generated": True,
                     "asset_origin": "ai_auto"},
                ],
            }), encoding="utf-8")
            package = {"episode_id": "ep01", "story": {"slides": [{
                "dialogue": [{"text": "Bitcoin exchange brings the market together."}]
            }]}}
            audit = apply_manual_image_assets(package, root=root, episode_id="ep01")
            self.assertEqual(audit["status"], "passed")
            self.assertEqual(audit["asset_count"], 1)
            self.assertEqual(
                [item["id"] for item in audit["skipped_stale_auto_assets"]],
                ["stale_auto"],
            )
            self.assertEqual(
                package["story"]["slides"][0]["manual_visual_assets"][0]["id"],
                "good_auto",
            )

    def test_duplicate_auto_asset_id_keeps_latest_record(self):
        # Run 48839999332 回歸：策展重跑後同一自動素材 id 出現兩次（段落
        # 位移、舊錨點已過期），製片在 apply_manual_image_assets 直接以
        # ValueError 失敗。自動素材以後出現者為準，舊筆跳過、不擋整支片。
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library = root / "assets" / "media_library"
            files, catalog = library / "files", library / "catalog"
            files.mkdir(parents=True)
            catalog.mkdir(parents=True)
            for key in ("a" * 32, "b" * 32):
                media = files / (key + ".mp4")
                media.write_bytes(b"cached-video-" + key.encode())
                digest = hashlib.sha256(media.read_bytes()).hexdigest()
                (catalog / (key + ".json")).write_text(json.dumps({
                    "asset_key": key, "sha256": digest,
                    "relative_path": "files/" + media.name,
                    "media_type": "video", "provider": "Pixabay",
                    "source_id": "pixabay:123", "title": "Bitcoin exchange",
                    "creator": "creator", "license": "Pixabay Content License",
                    "license_url": "https://pixabay.com/service/license/",
                    "license_status": "commercial_allowed_with_restrictions",
                    "auto_reuse": True,
                }), encoding="utf-8")
            manifest = root / "assets" / "book_deep_dive" / "ep01" / "assets.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "schema_version": 1, "episode_id": "ep01",
                "assets": [
                    {"id": "dup_auto", "library_asset_key": "b" * 32,
                     "chapter": 0, "anchor_text": "This line was removed from the script",
                     "duration_seconds": 6, "auto_generated": True,
                     "asset_origin": "ai_auto"},
                    {"id": "dup_auto", "library_asset_key": "a" * 32,
                     "chapter": 0, "anchor_text": "Bitcoin exchange",
                     "duration_seconds": 6, "auto_generated": True,
                     "asset_origin": "ai_auto"},
                ],
            }), encoding="utf-8")
            package = {"episode_id": "ep01", "story": {"slides": [{
                "dialogue": [{"text": "Bitcoin exchange brings the market together."}]
            }]}}
            audit = apply_manual_image_assets(package, root=root, episode_id="ep01")
            self.assertEqual(audit["status"], "passed")
            self.assertEqual(audit["asset_count"], 1)
            manual = package["story"]["slides"][0]["manual_visual_assets"][0]
            self.assertEqual(manual["id"], "dup_auto")
            self.assertEqual(manual["library_asset_key"], "a" * 32)
            self.assertEqual(
                [item["reason"] for item in audit["skipped_stale_auto_assets"]],
                ["duplicate_auto_id_superseded"],
            )

    def test_duplicate_manual_asset_id_still_raises(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library = root / "assets" / "media_library"
            files, catalog = library / "files", library / "catalog"
            files.mkdir(parents=True)
            catalog.mkdir(parents=True)
            for key in ("a" * 32, "b" * 32):
                media = files / (key + ".mp4")
                media.write_bytes(b"cached-video-" + key.encode())
                digest = hashlib.sha256(media.read_bytes()).hexdigest()
                (catalog / (key + ".json")).write_text(json.dumps({
                    "asset_key": key, "sha256": digest,
                    "relative_path": "files/" + media.name,
                    "media_type": "video", "provider": "Pixabay",
                    "source_id": "pixabay:123", "title": "Bitcoin exchange",
                    "creator": "creator", "license": "Pixabay Content License",
                    "license_url": "https://pixabay.com/service/license/",
                    "license_status": "commercial_allowed_with_restrictions",
                    "auto_reuse": True,
                }), encoding="utf-8")
            manifest = root / "assets" / "book_deep_dive" / "ep01" / "assets.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "schema_version": 1, "episode_id": "ep01",
                "assets": [
                    {"id": "dup_manual", "library_asset_key": "a" * 32,
                     "chapter": 0, "anchor_text": "Bitcoin exchange",
                     "duration_seconds": 6},
                    {"id": "dup_manual", "library_asset_key": "b" * 32,
                     "chapter": 0, "anchor_text": "Bitcoin exchange",
                     "duration_seconds": 6},
                ],
            }), encoding="utf-8")
            package = {"episode_id": "ep01", "story": {"slides": [{
                "dialogue": [{"text": "Bitcoin exchange brings the market together."}]
            }]}}
            with self.assertRaisesRegex(ValueError, "不可空白或重複"):
                apply_manual_image_assets(package, root=root, episode_id="ep01")

    def test_stale_manual_asset_still_raises(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library = root / "assets" / "media_library"
            files, catalog = library / "files", library / "catalog"
            files.mkdir(parents=True)
            catalog.mkdir(parents=True)
            key = "c" * 32
            media = files / (key + ".mp4")
            media.write_bytes(b"cached-video")
            digest = hashlib.sha256(media.read_bytes()).hexdigest()
            (catalog / (key + ".json")).write_text(json.dumps({
                "asset_key": key, "sha256": digest,
                "relative_path": "files/" + media.name,
                "media_type": "video", "provider": "Pixabay",
                "source_id": "pixabay:123", "title": "Bitcoin exchange",
                "creator": "creator", "license": "Pixabay Content License",
                "license_url": "https://pixabay.com/service/license/",
                "license_status": "commercial_allowed_with_restrictions",
                "auto_reuse": True,
            }), encoding="utf-8")
            manifest = root / "assets" / "book_deep_dive" / "ep01" / "assets.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "schema_version": 1, "episode_id": "ep01",
                "assets": [{"id": "manual_stale", "library_asset_key": key,
                            "chapter": 0,
                            "anchor_text": "This line was removed from the script",
                            "duration_seconds": 6}],
            }), encoding="utf-8")
            package = {"episode_id": "ep01", "story": {"slides": [{
                "dialogue": [{"text": "Bitcoin exchange brings the market together."}]
            }]}}
            with self.assertRaisesRegex(ValueError, "必須唯一對應一幕"):
                apply_manual_image_assets(package, root=root, episode_id="ep01")


if __name__ == "__main__":
    unittest.main()
