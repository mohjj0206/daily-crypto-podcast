"""Offline regression tests for the shared production-mode policy."""

import unittest

from scripts.production import (
    env_flag,
    is_test_mode,
    production_side_effects_allowed,
    youtube_upload_enabled,
)


class ProductionPolicyTests(unittest.TestCase):
    def test_boolean_environment_values_are_normalized(self):
        for value in ("1", "true", "TRUE", "yes", "on"):
            self.assertTrue(env_flag("FLAG", environ={"FLAG": value}), value)
        for value in ("0", "false", "no", "off", "", "unexpected"):
            self.assertFalse(env_flag("FLAG", environ={"FLAG": value}), value)

    def test_missing_flag_uses_explicit_default(self):
        self.assertTrue(env_flag("FLAG", default=True, environ={}))
        self.assertFalse(env_flag("FLAG", default=False, environ={}))

    def test_test_mode_always_blocks_youtube_upload(self):
        self.assertTrue(is_test_mode({"TEST_MODE": "true"}))
        self.assertFalse(
            youtube_upload_enabled(
                default=True,
                environ={"TEST_MODE": "true", "ENABLE_YOUTUBE_UPLOAD": "true"},
            )
        )

    def test_upload_default_is_configurable_and_explicit_false_wins(self):
        self.assertTrue(youtube_upload_enabled(default=True, environ={}))
        self.assertFalse(youtube_upload_enabled(default=False, environ={}))
        self.assertFalse(
            youtube_upload_enabled(
                default=True, environ={"ENABLE_YOUTUBE_UPLOAD": "false"}
            )
        )
        self.assertTrue(
            youtube_upload_enabled(
                default=False, environ={"ENABLE_YOUTUBE_UPLOAD": "true"}
            )
        )

    def test_all_production_entry_points_use_the_shared_policy(self):
        root = __import__("pathlib").Path(__file__).resolve().parents[1]
        expected = {
            "build_and_upload.py": "is_test = is_test_mode()",
            "build_minimal_story.py": "IS_TEST = is_test_mode()",
            "build_special_topic.py": "IS_TEST = is_test_mode()",
            "youtube_uploader.py": "if is_test_mode():",
            "scripts/ai_provider.py": "if is_test_mode()",
        }
        for path, marker in expected.items():
            source = (root / path).read_text(encoding="utf-8")
            self.assertIn("scripts.production", source, path)
            self.assertIn(marker, source, path)
            self.assertNotIn('os.environ.get("TEST_MODE"', source, path)
            self.assertNotIn('os.environ.get("ENABLE_YOUTUBE_UPLOAD"', source, path)
        special_topic = (root / "build_special_topic.py").read_text(encoding="utf-8")
        self.assertIn("enable_yt = youtube_upload_enabled(default=True, test_mode=is_test)", special_topic)

    def test_test_mode_blocks_persistent_production_side_effects(self):
        self.assertFalse(production_side_effects_allowed(environ={"TEST_MODE": "true"}))
        self.assertTrue(production_side_effects_allowed(environ={"TEST_MODE": "false"}))
        self.assertTrue(production_side_effects_allowed(environ={}))


if __name__ == "__main__":
    unittest.main()
