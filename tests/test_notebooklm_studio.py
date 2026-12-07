"""Regression tests for optional NotebookLM Studio scene assets."""
import hashlib
import os
import tempfile
import unittest

from scripts.notebooklm_studio import (
    attach_notebooklm_studio_pages,
    generate_notebooklm_studio_deck,
    match_studio_pages_to_scenes,
    write_visual_usage_report,
)


class NotebookLMStudioTests(unittest.TestCase):
    def test_only_relevant_page_is_attached_and_narration_is_untouched(self):
        with tempfile.NamedTemporaryFile(suffix=".png") as image:
            image.write(b"image")
            image.flush()
            slides = [
                {
                    "big": "量子電腦威脅比特幣簽章",
                    "lines": ["橢圓曲線密碼學", "量子演算法"],
                    "dialogue": [{"role": "男", "text": "量子電腦可能影響橢圓曲線簽章。"}],
                    "composition": "full_bleed",
                },
                {
                    "big": "市場情緒與價格",
                    "lines": ["恐慌指數"],
                    "dialogue": [{"role": "女", "text": "市場價格出現波動。"}],
                },
            ]
            original_dialogue = slides[0]["dialogue"][0]["text"]
            pages = [
                {
                    "page": 3,
                    "title": "量子電腦與橢圓曲線簽章",
                    "text": "量子電腦 橢圓曲線簽章 量子演算法 比特幣密碼學",
                    "image_path": image.name,
                }
            ]
            matches = match_studio_pages_to_scenes(slides, pages)
            self.assertEqual(len(matches), 1)
            self.assertEqual(slides[0]["notebooklm_slide_path"], image.name)
            with open(image.name, "rb") as image_file:
                expected_sha256 = hashlib.sha256(image_file.read()).hexdigest()
            self.assertEqual(slides[0]["notebooklm_slide_sha256"], expected_sha256)
            self.assertEqual(slides[0]["composition"], "split_panel")
            self.assertEqual(slides[0]["dialogue"][0]["text"], original_dialogue)
            self.assertNotIn("notebooklm_slide_path", slides[1])

    def test_page_is_not_reused_for_multiple_scenes(self):
        with tempfile.NamedTemporaryFile(suffix=".png") as image:
            image.write(b"image")
            image.flush()
            slides = [
                {"big": "比特幣橢圓曲線簽章", "lines": ["量子電腦威脅"]},
                {"big": "量子電腦影響橢圓曲線", "lines": ["比特幣簽章"]},
            ]
            pages = [{
                "page": 1, "title": "量子電腦", "text": "比特幣橢圓曲線簽章量子電腦威脅",
                "image_path": image.name,
            }]
            matches = match_studio_pages_to_scenes(slides, pages)
            self.assertEqual(len(matches), 1)

    def test_studio_is_skipped_when_disabled(self):
        old = os.environ.get("NOTEBOOKLM_STUDIO_SLIDES_ENABLED")
        os.environ["NOTEBOOKLM_STUDIO_SLIDES_ENABLED"] = "false"
        try:
            result = generate_notebooklm_studio_deck("nb", ["source"], "daily", "test")
            self.assertEqual(result["status"], "disabled")
        finally:
            if old is None:
                os.environ.pop("NOTEBOOKLM_STUDIO_SLIDES_ENABLED", None)
            else:
                os.environ["NOTEBOOKLM_STUDIO_SLIDES_ENABLED"] = old

    def test_visual_usage_report_distinguishes_attached_from_selected_pages(self):
        original_cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as directory:
            try:
                os.chdir(directory)
                report = write_visual_usage_report("mini_story", [
                    {
                        "slide": 2, "notebooklm_slide_attached": True,
                        "notebooklm_visual_selected": True,
                        "notebooklm_slide_page": 4, "notebooklm_slide_score": 0.84,
                        "visual_asset_source": "notebooklm_studio",
                    },
                    {
                        "slide": 3, "notebooklm_slide_attached": True,
                        "notebooklm_visual_selected": False,
                        "notebooklm_slide_page": 5,
                        "visual_asset_source": "pixabay",
                        "source": "Pixabay",
                    },
                ], status="in_progress")
                self.assertEqual(report["status"], "in_progress")
                self.assertEqual(report["attached_scene_count"], 2)
                self.assertEqual(report["selected_scene_count"], 1)
                self.assertEqual(report["not_selected_scenes"][0]["reason"], "Pixabay B-roll priority")
                with open("notebooklm_visual_usage_mini_story.json", "r", encoding="utf-8") as handle:
                    saved = __import__("json").load(handle)
                self.assertEqual(saved["selected_scene_count"], 1)
            finally:
                os.chdir(original_cwd)

    def test_connection_check_validates_both_official_api_and_web_qna(self):
        from pathlib import Path
        workflow = (
            Path(__file__).resolve().parents[1]
            / ".github" / "workflows" / "notebooklm_connection_check.yml"
        ).read_text(encoding="utf-8")
        for secret in (
            "NOTEBOOKLM_CLIENT_ID", "NOTEBOOKLM_CLIENT_SECRET",
            "NOTEBOOKLM_REFRESH_TOKEN", "NOTEBOOKLM_PROJECT_ID",
            "NOTEBOOKLM_AUTH_JSON", "NOTEBOOKLM_NOTEBOOK_ID",
        ):
            self.assertIn(secret, workflow)
        self.assertIn("NotebookClient(", workflow)
        self.assertIn("official_client.list_sources()", workflow)
        self.assertIn("ask_notebooklm_research(", workflow)
        self.assertIn('"official_api_status": "success"', workflow)

    def test_failed_studio_report_does_not_change_slides(self):
        slides = [{"big": "既有投影片", "lines": ["原有內容"]}]
        result = attach_notebooklm_studio_pages(slides, {"status": "unavailable", "pages": []})
        self.assertEqual(result, [])
        self.assertNotIn("notebooklm_slide_path", slides[0])


if __name__ == "__main__":
    unittest.main()
