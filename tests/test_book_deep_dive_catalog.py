import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import book_deep_dive_catalog as catalog


class BookDeepDiveCatalogTests(unittest.TestCase):
    def test_title_id_is_deterministic_and_title_derived(self):
        self.assertEqual(catalog.make_episode_id("Kings of Crypto"), "kings-of-crypto")
        self.assertEqual(catalog.make_episode_id("加密貨幣新書"), catalog.make_episode_id("加密貨幣新書"))
        self.assertTrue(catalog.make_episode_id("加密貨幣新書").startswith("book-"))

    def test_catalog_resolves_chinese_and_original_titles(self):
        data = {"schema_version": 1, "episodes": [
            {"episode_id": "book_a", "title_zh": "中文書名", "title_original": "Original Book"}
        ]}
        self.assertEqual(catalog.resolve_episode("中文書名", data)["episode_id"], "book_a")
        self.assertEqual(catalog.resolve_episode("Original Book", data)["episode_id"], "book_a")

    def test_episode_paths_are_uniform_and_episode_scoped(self):
        source = Path("scripts/book_deep_dive.py").read_text(encoding="utf-8")
        self.assertIn('ROOT / "episodes" / episode_id', source)
        self.assertIn('ROOT / "book_deep_dive_output" / episode_id', source)
        self.assertNotIn('if episode_id == "crypto_king":', source)

    def test_register_creates_isolated_episode_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog_path = root / "episodes" / "catalog.json"
            with patch.object(catalog, "ROOT", root), patch.object(catalog, "CATALOG_PATH", catalog_path):
                entry = catalog.register_episode("測試書籍：金融新秩序", "New Financial Order", "Test Author")
                self.assertTrue((root / entry["paths"]["episode"] / "BOOK_DEEP_DIVE_SCRIPT.TXT").is_file())
                self.assertTrue((root / entry["paths"]["episode"] / "BOOK_DEEP_DIVE_RESEARCH.json").is_file())
                self.assertTrue((root / entry["paths"]["assets"] / "assets.json").is_file())
                self.assertEqual(catalog.register_episode("測試書籍：金融新秩序")["episode_id"], entry["episode_id"])
                saved = json.loads(catalog_path.read_text(encoding="utf-8"))
                self.assertEqual(len(saved["episodes"]), 1)
                self.assertEqual(saved["episodes"][0]["status"], "draft")


if __name__ == "__main__":
    unittest.main()
