"""Regression test for Mini Story schedule-only draft mode."""
from pathlib import Path
import unittest

class MinimalStoryQaGuardTests(unittest.TestCase):
    def test_final_qa_requires_a_successful_video_build(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "minimal_story.yml").read_text(encoding="utf-8")
        self.assertIn("id: build_video", workflow)
        self.assertIn("github.event_name != 'schedule'", workflow)
        qa_section = workflow.split("- name: Run Visual Quality 2.0 final-output validation", 1)[1].split("\n      - name:", 1)[0]
        self.assertIn("steps.build_video.outcome == 'success'", qa_section)

if __name__ == "__main__":
    unittest.main()
