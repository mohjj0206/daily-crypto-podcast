from pathlib import Path
import unittest


class DailyPreviewWorkflowTests(unittest.TestCase):
    def test_preview_presence_check_does_not_hash_large_video(self):
        workflow = (
            Path(__file__).resolve().parents[1]
            / ".github"
            / "workflows"
            / "render.yml"
        ).read_text(encoding="utf-8")

        self.assertIn("id: preview_file", workflow)
        self.assertIn('echo "exists=true" >> "$GITHUB_OUTPUT"', workflow)
        self.assertIn("steps.preview_file.outputs.exists == 'true'", workflow)
        self.assertNotIn("hashFiles('daily_main.mp4')", workflow)


if __name__ == "__main__":
    unittest.main()
