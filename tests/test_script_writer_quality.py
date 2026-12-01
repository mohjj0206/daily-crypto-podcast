"""Regression tests for validated per-slide script expansion."""

import re
import unittest

from script_writer import _merge_slide_expansions


class ScriptWriterQualityTests(unittest.TestCase):
    def test_slide_expansion_is_inserted_without_changing_anchor_order(self):
        original = "開場\n[SLIDE_1]第一頁原稿\n[SLIDE_2]第二頁原稿"
        merged = _merge_slide_expansions(
            original,
            [
                {"slide": 1, "dialogue": "男：[analytical]第一頁補充"},
                {"slide": 2, "dialogue": "女：[serious]第二頁補充"},
            ],
            [1, 2],
        )
        self.assertIn("第一頁原稿\n男：[analytical]第一頁補充", merged)
        self.assertIn("第二頁原稿\n女：[serious]第二頁補充", merged)
        self.assertEqual(["1", "2"], re.findall(r"\[SLIDE_(\d+)\]", merged))

    def test_slide_expansion_rejects_missing_or_duplicate_slide_ids(self):
        with self.assertRaises(ValueError):
            _merge_slide_expansions(
                "[SLIDE_1]原稿\n[SLIDE_2]原稿",
                [{"slide": 1, "dialogue": "補充"}],
                [1, 2],
            )
        with self.assertRaises(ValueError):
            _merge_slide_expansions(
                "[SLIDE_1]原稿",
                [
                    {"slide": 1, "dialogue": "補充一"},
                    {"slide": 1, "dialogue": "補充二"},
                ],
                [1],
            )


if __name__ == "__main__":
    unittest.main()
