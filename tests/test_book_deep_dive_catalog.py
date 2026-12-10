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


if __name__ == "__main__":
    unittest.main()
