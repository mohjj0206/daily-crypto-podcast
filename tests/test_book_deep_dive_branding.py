import unittest
from pathlib import Path


class BookDeepDiveBrandingContractTests(unittest.TestCase):
    def test_branding_assets_are_fixed_length_and_series_specific(self):
        source = Path("media/book_deep_dive_branding.py").read_text(encoding="utf-8")
        self.assertIn("INTRO_SECONDS = LONGFORM_INTRO_SECONDS", source)
        self.assertIn("OUTRO_SECONDS = 12.0", source)
        self.assertIn("好書拆解室", source)
        self.assertIn("book_deep_dive_intro.mp4", source)
        self.assertIn("book_deep_dive_outro.mp4", source)
        self.assertIn("prepare_intro_audio(", source)
        self.assertIn("_prepare_matching_outro_music(", source)
        self.assertIn("_mux_music(silent_intro, intro_music, intro)", source)
        self.assertIn("_mux_music(silent_outro, outro_audio, outro)", source)

    def test_original_minimal_story_audio_is_required_and_stream_copied(self):
        source = Path("media/book_deep_dive_branding.py").read_text(encoding="utf-8")
        self.assertIn('"-map", "0:a:0"', source)
        self.assertIn('"-c:a", "copy"', source)
        self.assertIn("if not audio_streams:", source)
        self.assertIn("output_audio_duration - source_audio_duration", source)
        self.assertIn("audio_codec", source)
        self.assertIn("never mixes the MP4 music a second time", source)
        self.assertIn('any(item.get("codec_type") == "audio"', source)

    def test_book_pipeline_applies_branding_before_final_duration_qa(self):
        source = Path("scripts/book_deep_dive.py").read_text(encoding="utf-8")
        apply_at = source.index("apply_brand_assets(workspace")
        duration_qa_at = source.index('probe = subprocess.run(', source.index("def _copy_outputs"))
        self.assertLess(apply_at, duration_qa_at)
        self.assertIn('"branding_assets": branding_audit', source)

    def test_episode_selection_uses_isolated_paths_and_preserves_ep01(self):
        from scripts import book_deep_dive as pipeline
        pipeline.configure_episode("crypto_politics")
        self.assertEqual(pipeline.EPISODE_ID, "crypto_politics")
        self.assertTrue(str(pipeline.SCRIPT_PATH).endswith("episodes/crypto_politics/BOOK_DEEP_DIVE_SCRIPT.TXT"))
        self.assertTrue(str(pipeline.OUTPUT_DIR).endswith("book_deep_dive_output/crypto_politics"))
        pipeline.configure_episode("crypto_king")
        self.assertTrue(str(pipeline.SCRIPT_PATH).endswith("episodes/crypto_king/BOOK_DEEP_DIVE_SCRIPT.TXT"))
        self.assertTrue(str(pipeline.OUTPUT_DIR).endswith("book_deep_dive_output/crypto_king"))

    def test_standalone_workflow_builds_and_uploads_both_mp4_files(self):
        workflow = Path(".github/workflows/build_book_deep_dive_branding.yml").read_text(encoding="utf-8")
        self.assertIn("python scripts/build_book_deep_dive_branding.py", workflow)
        self.assertIn("book_deep_dive_intro.mp4", workflow)
        self.assertIn("book_deep_dive_outro.mp4", workflow)
        self.assertIn("actions/upload-artifact@v4", workflow)


if __name__ == "__main__":
    unittest.main()
