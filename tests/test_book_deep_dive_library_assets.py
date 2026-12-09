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


if __name__ == "__main__":
    unittest.main()
