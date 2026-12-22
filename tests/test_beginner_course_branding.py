import unittest
from pathlib import Path


class BeginnerCourseBrandingContractTests(unittest.TestCase):
    def test_beginner_branding_is_series_specific_not_book(self):
        source = Path("media/beginner_course_branding.py").read_text(encoding="utf-8")
        self.assertIn("比特幣新手10堂課", source)
        self.assertIn("beginner_course_intro.mp4", source)
        self.assertIn("beginner_course_outro.mp4", source)
        self.assertIn("今天這一堂，先學到這裡", source)
        self.assertIn("有問題就留言問喵", source)
        self.assertNotIn("好書拆解室", source)
        self.assertNotIn("下一堂", source.replace("不預告下一堂", ""))

    def test_pipeline_selects_branding_by_series(self):
        source = Path("scripts/book_deep_dive.py").read_text(encoding="utf-8")
        self.assertIn('startswith("beginner_")', source)
        self.assertIn("apply_beginner_brand_assets as apply_brand_assets", source)
        self.assertIn("from media.book_deep_dive_branding import apply_brand_assets", source)

    def test_catalog_marks_beginner_series(self):
        import json
        catalog = json.loads(Path("episodes/catalog.json").read_text(encoding="utf-8"))
        entry = next(e for e in catalog["episodes"]
                     if e["episode_id"] == "beginner_btc_01")
        self.assertEqual(entry.get("series"), "beginner_course")


if __name__ == "__main__":
    unittest.main()
