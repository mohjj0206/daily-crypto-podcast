"""Offline regression tests for the AI provider facade."""

import os
import unittest
from unittest.mock import patch

from scripts.ai_provider import (
    PRODUCTION_MODELS,
    TEST_MODELS,
    reuse_script_enabled,
)


class AIProviderTests(unittest.TestCase):
    def test_model_fallback_lists_are_nonempty_and_unique(self):
        self.assertTrue(PRODUCTION_MODELS)
        self.assertTrue(TEST_MODELS)
        self.assertEqual(len(PRODUCTION_MODELS), len(set(PRODUCTION_MODELS)))
        self.assertEqual(len(TEST_MODELS), len(set(TEST_MODELS)))

    def test_reuse_script_flag_is_explicit(self):
        with patch.dict(os.environ, {"REUSE_SCRIPT": "true"}):
            self.assertTrue(reuse_script_enabled())
        with patch.dict(os.environ, {"REUSE_SCRIPT": "false"}):
            self.assertFalse(reuse_script_enabled())
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(reuse_script_enabled())


if __name__ == "__main__":
    unittest.main()
