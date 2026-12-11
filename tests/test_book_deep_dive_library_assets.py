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
            self.assertEqual(manual["path"], "assets/media_library/files/" + media.name)
            self.assertEqual(manual["content_sha256"], digest)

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
