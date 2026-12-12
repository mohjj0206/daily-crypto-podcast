"""Regression tests for the daily reuse_script workflow wiring (render.yml).

Covers the Option B contract: a manual dispatch may force script reuse via
the reuse_script input (default false); a scheduled run auto-detects a
fresh (committed-today) cache_last_script.json; the build step receives the
decision through REUSE_SCRIPT. The Gemini/OpenRouter/Copilot fallback path
must stay wired as before.
"""
import unittest
from pathlib import Path


class DailyReuseScriptWorkflowTests(unittest.TestCase):
    def _read(self):
        return Path(".github/workflows/render.yml").read_text(encoding="utf-8")

    def test_reuse_script_dispatch_input(self):
        source = self._read()
        start = source.index("reuse_script:")
        block = source[start:start + 400]
        self.assertIn("type: boolean", block)
        self.assertIn("required: false", block)
        self.assertIn("default: false", block)

    def test_reuse_decision_step_auto_detects_fresh_cache(self):
        source = self._read()
        self.assertIn("id: reuse_script_decision", source)
        # Scheduled runs decide from the cache file's own date field.
        self.assertIn("cache_date", source)
        self.assertIn("workflow_dispatch", source)
        # Taipei date via a fixed UTC+8 offset: no tz database needed on runner.
        self.assertIn("timedelta(hours=8)", source)
        # The decision step must run before the render step.
        self.assertLess(
            source.index("id: reuse_script_decision"),
            source.index("id: build_video"),
        )

    def test_build_step_receives_reuse_decision(self):
        source = self._read()
        self.assertIn(
            "REUSE_SCRIPT: ${{ steps.reuse_script_decision.outputs.reuse }}",
            source,
        )

    def test_gemini_fallback_path_stays_wired(self):
        source = self._read()
        self.assertIn("GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}", source)
        self.assertIn("OPENROUTER_API_KEY: ${{ secrets.OPENROUTER_API_KEY }}", source)
        self.assertIn("COPILOT_GITHUB_TOKEN: ${{ secrets.COPILOT_GITHUB_TOKEN }}", source)


if __name__ == "__main__":
    unittest.main()
