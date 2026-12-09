import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scripts.export_media_library_index as exporter


class ExportMediaLibraryIndexTests(unittest.TestCase):
    def test_exports_only_reusable_license_approved_records(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library = root / "assets" / "media_library"
            (library / "files").mkdir(parents=True)
            video = library / "files" / ("a" * 32 + ".mp4")
            video.write_bytes(b"video")
            image = library / "files" / ("b" * 32 + ".jpg")
            image.write_bytes(b"image")
            records = [
                {"asset_key": "a" * 32, "relative_path": "files/" + video.name,
                 "media_type": "video", "provider": "Pixabay", "title": "Bitcoin exchange",
                 "license_status": "commercial_allowed_with_restrictions", "auto_reuse": True},
                {"asset_key": "b" * 32, "relative_path": "files/" + image.name,
                 "media_type": "image", "title": "Review only",
                 "license_status": "review_required", "auto_reuse": True},
            ]
            def create_preview(source, destination, media_type):
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(b"tiny-preview")
                return True
            with patch("media_asset_library._read_records", return_value=records), patch.object(
                exporter, "_preview_image", side_effect=create_preview
            ):
                index = exporter.export_index(root / "out", root=root)
            self.assertEqual(index["asset_count"], 1)
            self.assertEqual(index["assets"][0]["asset_key"], "a" * 32)
            payload = json.loads((root / "out" / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["asset_count"], 1)
            self.assertFalse((root / "out" / "files").exists())

    def test_rejects_path_traversal_and_missing_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library = root / "assets" / "media_library"
            library.mkdir(parents=True)
            records = [{
                "asset_key": "c" * 32, "relative_path": "../../secret.mp4",
                "media_type": "video", "license_status": "commercial_allowed_with_restrictions",
                "auto_reuse": True,
            }]
            with patch("media_asset_library._read_records", return_value=records):
                index = exporter.export_index(root / "out", root=root)
            self.assertEqual(index["asset_count"], 0)


if __name__ == "__main__":
    unittest.main()
