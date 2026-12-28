"""Regression tests for the Remotion Daily TypeScript entry point."""
from pathlib import Path
import re
import unittest


class RemotionDailySourceIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (Path(__file__).resolve().parents[1] / "remotion_daily" / "src" / "index.tsx").read_text(encoding="utf-8")

    def test_module_level_runtime_declarations_are_unique(self):
        declarations = {
            "FPS": r"^const FPS\s*=",
            "Subtitle component": r"^const Subtitle:React\.FC",
            "Item type": r"^type Item\s*=",
            "timeline data": r"^const data:any\s*=",
        }
        for label, pattern in declarations.items():
            with self.subTest(declaration=label):
                self.assertEqual(len(re.findall(pattern, self.source, re.MULTILINE)), 1)

    def test_legacy_duplicate_subtitle_implementation_is_absent(self):
        self.assertEqual(self.source.count("function subtitlePages("), 1)
        self.assertNotIn("function chunks(text:string)", self.source)

    def test_ci_bundle_check_supplies_and_cleans_temporary_timeline_fixture(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8")
        self.assertIn("printf '{\"meta\":{},\"items\":[],\"shorts\":[]}\\n' > src/timeline.json", workflow)
        self.assertIn("trap 'rm -f src/timeline.json' EXIT", workflow)
        self.assertIn("npx remotion compositions src/index.tsx", workflow)


if __name__ == "__main__":
    unittest.main()
