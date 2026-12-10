import unittest
from pathlib import Path


class BookDeepDiveBrandingContractTests(unittest.TestCase):
    def test_branding_assets_are_fixed_length_and_series_specific(self):
        source = Path("media/book_deep_dive_branding.py").read_text(encoding="utf-8")
        self.assertIn("INTRO_SECONDS = 19.5", source)
        self.assertIn("OUTRO_SECONDS = 12.0", source)
        self.assertIn("好書拆解室", source)
        self.assertIn("book_deep_dive_intro.mp4", source)
        self.assertIn("book_deep_dive_outro.mp4", source)

    def test_original_minimal_story_audio_is_preserved_without_duplicate_music(self):
        source = Path("media/book_deep_dive_branding.py").read_text(encoding="utf-8")
        self.assertIn('" -c:a copy"', source.replace("-c:a copy", '" -c:a copy"') if False else source)
        self.assertIn('"-c:a", "copy"', source)
        self.assertIn('"0:a?"', source)
        self.assertIn("exact Mini Story audio stream", source)

    def test_book_pipeline_applies_branding_before_final_duration_qa(self):
        source = Path("scripts/book_deep_dive.py").read_text(encoding="utf-8")
        apply_at = source.index("apply_brand_assets(workspace")
        duration_qa_at = source.index('probe = subprocess.run(', source.index("def _copy_outputs"))
        self.assertLess(apply_at, duration_qa_at)
        self.assertIn('"branding_assets": branding_audit', source)


if __name__ == "__main__":
    unittest.main()
