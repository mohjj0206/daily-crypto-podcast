"""Offline regression tests for the AI provider fallback chain."""

import io
import json
import os
import subprocess
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

import scripts.ai_provider as provider
from scripts.ai_provider import (
    PRODUCTION_MODELS,
    TEST_MODELS,
    reuse_script_enabled,
    call_gemini,
)


class AIProviderTests(unittest.TestCase):
    def setUp(self):
        provider._copilot_attempted = False

    def tearDown(self):
        provider._copilot_attempted = False

    def test_openrouter_extracts_string_and_multimodal_text_content(self):
        self.assertEqual(provider._extract_openrouter_content({
            "choices": [{"message": {"content": "純文字回應"}}]
        }), "純文字回應")
        self.assertEqual(provider._extract_openrouter_content({
            "choices": [{"message": {"content": [
                {"type": "text", "text": "第一段"},
                {"type": "image", "image_url": "ignored"},
                {"type": "text", "text": "第二段"},
            ]}}]
        }), "第一段第二段")
        self.assertEqual(provider._extract_openrouter_content({
            "choices": [{"text": "legacy completion"}]
        }), "legacy completion")

    def test_openrouter_empty_response_reports_shape_without_content(self):
        with self.assertRaisesRegex(ValueError, "finish_reason=length"):
            provider._extract_openrouter_content({
                "choices": [{"message": {"content": None}, "finish_reason": "length"}]
            })

    def test_openrouter_provider_error_is_actionable(self):
        with self.assertRaisesRegex(ValueError, "rate limit"):
            provider._extract_openrouter_content({
                "error": {"code": 429, "message": "rate limit exceeded"}
            })

    def test_openrouter_retries_truncated_reasoning_response_with_larger_budget(self):
        truncated = {"choices": [{
            "message": {"content": None, "reasoning": "internal reasoning"},
            "finish_reason": "length",
        }]}
        complete = {"choices": [{
            "message": {"content": "{\"summary\":\"完成摘要\",\"keywords\":[\"比特幣\",\"量子威脅\",\"密碼學\"]}"},
            "finish_reason": "stop",
        }]}
        responses = [
            io.BytesIO(json.dumps(truncated).encode("utf-8")),
            io.BytesIO(json.dumps(complete).encode("utf-8")),
        ]
        with patch.dict(os.environ, {
            "OPENROUTER_API_KEY": "test-openrouter",
            "GEMINI_API_KEY": "",
            "COPILOT_GITHUB_TOKEN": "",
        }, clear=False), patch(
            "scripts.ai_provider.urllib.request.urlopen", side_effect=responses
        ) as mocked_urlopen:
            result = provider._call_openrouter_fallback(
                "prompt", max_output_tokens=900, timeout=5, json_mode=True
            )
        self.assertEqual(json.loads(result)["summary"], "完成摘要")
        first_body = json.loads(mocked_urlopen.call_args_list[0].args[0].data)
        second_body = json.loads(mocked_urlopen.call_args_list[1].args[0].data)
        self.assertEqual(first_body["max_tokens"], 900)
        self.assertEqual(second_body["max_tokens"], 3600)
        self.assertEqual(second_body["reasoning"]["effort"], "low")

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
            {"GEMINI_API_KEY": "test-key", "OPENROUTER_API_KEY": "", "COPILOT_GITHUB_TOKEN": ""},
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

    def test_copilot_is_last_resort_when_gemini_and_openrouter_keys_are_missing(self):
        completed = subprocess.CompletedProcess(
            args=["copilot"], returncode=0, stdout="Copilot 完整回應", stderr=""
        )
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "", "OPENROUTER_API_KEY": "", "COPILOT_GITHUB_TOKEN": "github_pat_test"},
            clear=False,
        ), patch("scripts.ai_provider.is_test_mode", return_value=False), patch(
            "scripts.ai_provider.shutil.which", return_value="/usr/bin/copilot"
        ), patch("scripts.ai_provider.subprocess.run", return_value=completed) as mocked_run:
            result = call_gemini("完整提示詞", models=["gemini-test"])
        self.assertEqual(result, "Copilot 完整回應")
        self.assertEqual(mocked_run.call_count, 1)
        command = mocked_run.call_args.args[0]
        self.assertIn("--deny-tool=shell", command)
        self.assertIn("--deny-tool=write", command)
        self.assertIn("--deny-tool=read", command)
        self.assertIn("--deny-tool=url", command)
        self.assertIn("--deny-tool=memory", command)
        self.assertEqual(mocked_run.call_args.kwargs["env"]["COPILOT_GITHUB_TOKEN"], "github_pat_test")
        self.assertEqual(mocked_run.call_args.kwargs["input"].splitlines()[0], "完整提示詞")
        self.assertNotIn("完整提示詞", command)
        self.assertIn("--no-ask-user", command)

    def test_copilot_is_attempted_at_most_once_per_process(self):
        completed = subprocess.CompletedProcess(
            args=["copilot"], returncode=0, stdout="first response", stderr=""
        )
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "", "OPENROUTER_API_KEY": "", "COPILOT_GITHUB_TOKEN": "github_pat_test"},
            clear=False,
        ), patch("scripts.ai_provider.is_test_mode", return_value=False), patch(
            "scripts.ai_provider.shutil.which", return_value="/usr/bin/copilot"
        ), patch("scripts.ai_provider.subprocess.run", return_value=completed) as mocked_run:
            self.assertEqual(call_gemini("first", models=[]), "first response")
            with self.assertRaises(RuntimeError):
                call_gemini("second", models=[])
        self.assertEqual(mocked_run.call_count, 1)

    def test_copilot_is_skipped_in_test_mode(self):
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "", "OPENROUTER_API_KEY": "", "COPILOT_GITHUB_TOKEN": "github_pat_test"},
            clear=False,
        ), patch("scripts.ai_provider.is_test_mode", return_value=True), patch(
            "scripts.ai_provider.subprocess.run"
        ) as mocked_run:
            with self.assertRaises(RuntimeError):
                call_gemini("test prompt", models=[])
        mocked_run.assert_not_called()

    def test_copilot_rejects_invalid_json(self):
        completed = subprocess.CompletedProcess(
            args=["copilot"], returncode=0, stdout="not json", stderr=""
        )
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "", "OPENROUTER_API_KEY": "", "COPILOT_GITHUB_TOKEN": "github_pat_test"},
            clear=False,
        ), patch("scripts.ai_provider.is_test_mode", return_value=False), patch(
            "scripts.ai_provider.shutil.which", return_value="/usr/bin/copilot"
        ), patch("scripts.ai_provider.subprocess.run", return_value=completed):
            with self.assertRaises(RuntimeError):
                call_gemini("json prompt", json_mode=True, models=[])


    def test_provider_metrics_are_valid_jsonl_records(self):
        with tempfile.TemporaryDirectory() as directory:
            metrics_path = os.path.join(directory, "providers.jsonl")
            with patch.dict(os.environ, {"AI_PROVIDER_METRICS_PATH": metrics_path}):
                provider._record_provider_metric("gemini", "success", provider.time.monotonic())
                provider._record_provider_metric("copilot", "error", provider.time.monotonic())
            with open(metrics_path, "r", encoding="utf-8") as handle:
                lines = handle.read().splitlines()
            self.assertEqual(len(lines), 2)
            rows = [json.loads(line) for line in lines]
            self.assertEqual([row["provider"] for row in rows], ["gemini", "copilot"])

    def test_reuse_script_flag_is_explicit(self):
        with patch.dict(os.environ, {"REUSE_SCRIPT": "true"}):
            self.assertTrue(reuse_script_enabled())
        with patch.dict(os.environ, {"REUSE_SCRIPT": "false"}):
            self.assertFalse(reuse_script_enabled())
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(reuse_script_enabled())

    def test_gemini_daily_quota_exhaustion_skips_remaining_models_and_uses_fallback(self):
        quota_body = json.dumps({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Generate content requests per day limit exceeded"}}).encode("utf-8")
        quota_error = urllib.error.HTTPError("https://example.invalid", 429, "quota", {}, io.BytesIO(quota_body))
        fallback = "備援完整回應"
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key", "OPENROUTER_API_KEY": "test-openrouter", "COPILOT_GITHUB_TOKEN": ""}, clear=False):
            with patch("scripts.ai_provider.urllib.request.urlopen", side_effect=[quota_error, io.BytesIO(json.dumps({"choices": [{"message": {"content": fallback}}]}).encode("utf-8"))]) as mocked_urlopen, patch("scripts.ai_provider.time.sleep") as mocked_sleep:
                result = call_gemini("prompt", models=["gemini-first", "gemini-second"])
        self.assertEqual(result, fallback)
        self.assertEqual(mocked_urlopen.call_count, 2)
        mocked_sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
