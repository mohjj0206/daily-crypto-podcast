"""Ensure every production workflow restores and saves the shared learning state."""
import unittest
from pathlib import Path


class CrossRunLearningCacheContractTests(unittest.TestCase):
    WORKFLOWS = (
        ".github/workflows/render.yml",
        ".github/workflows/minimal_story.yml",
        ".github/workflows/special_topic.yml",
    )
    PATHS = (
        "history_db",
        "assets/production_learning_history.json",
        "assets/broll_learning_policy.json",
    )

    def test_all_production_workflows_restore_before_render_and_save_afterward(self):
        root = Path(__file__).resolve().parents[1]
        for relative in self.WORKFLOWS:
            with self.subTest(workflow=relative):
                source = (root / relative).read_text(encoding="utf-8")
                restore = source.index("Restore cross-run production learning history")
                render = source.index("Run render and upload script") if "render.yml" in relative else source.index("Run minimal story") if "minimal_story.yml" in relative else source.index("Run special topic")
                save = source.index("Save cross-run production learning history")
                self.assertLess(restore, render)
                self.assertLess(render, save)
                self.assertIn("actions/cache/restore@v4", source[restore:render])
                self.assertIn("actions/cache/save@v4", source[save:])
                self.assertIn("production-learning-v1-${{ runner.os }}-", source[restore:render])
                for item in self.PATHS:
                    self.assertIn(item, source[restore:render])
                    self.assertIn(item, source[save:])


if __name__ == "__main__":
    unittest.main()
