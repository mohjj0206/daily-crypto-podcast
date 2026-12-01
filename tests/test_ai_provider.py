"""Offline regression tests for the AI provider facade."""

import io
import json
import os
import unittest
import urllib.error
from unittest.mock import patch

from scripts.ai_provider import (
    PRODUCTION_MODELS,
    TEST_MODELS,
    reuse_script_enabled,
    call_gemini,
)


class AIProviderTests(unittest.TestCase):
    def test_model_fallback_lists_are_nonempty_and_unique(self):
        self.assertTrue(PRODUCTION_MODELS)
        self.assertTrue(TEST_MODELS)
        self.assertEqual(len(PRODUCTION_MODELS), len(set(PRODUCTION_MODELS)))
        self.assertEqual(len(TEST_MODELS), len(set(TEST_MODELS)))

    def test_gemini_retries_transient_503_before_switching_models(self):
        success = {
            "candidates": [{
                "content": {"parts": [{"text": "完整回應"}]}
            }]
        }
        failure = urllib.error.HTTPError(
            "https://example.invalid", 503, "busy", {}, io.BytesIO(b"temporary")
        )
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "test-key", "OPENROUTER_API_KEY": ""},
            clear=False,
        ):
            with patch(
                "scripts.ai_provider.urllib.request.urlopen",
                side_effect=[failure, io.BytesIO(json.dumps(success).encode("utf-8"))],
            ) as mocked_urlopen, patch("scripts.ai_provider.time.sleep") as mocked_sleep:
                result = call_gemini("prompt", models=["gemini-test"])
        self.assertEqual(result, "完整回應")
        self.assertEqual(mocked_urlopen.call_count, 2)
        mocked_sleep.assert_called_once_with(2)

    def test_reuse_script_flag_is_explicit(self):
        with patch.dict(os.environ, {"REUSE_SCRIPT": "true"}):
            self.assertTrue(reuse_script_enabled())
        with patch.dict(os.environ, {"REUSE_SCRIPT": "false"}):
            self.assertFalse(reuse_script_enabled())
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(reuse_script_enabled())


if __name__ == "__main__":
    unittest.main()
