"""Regression tests for shared providers used by special-topic production."""

import unittest
from unittest.mock import patch

import build_special_topic


class SpecialTopicProviderTests(unittest.TestCase):
    @patch("build_special_topic._call_gemini", return_value="generated text")
    def test_gemini_wrapper_uses_shared_provider_configuration(self, provider):
        result = build_special_topic.call_gemini("topic prompt")
        self.assertEqual(result, "generated text")
        provider.assert_called_once_with(
            "topic prompt",
            max_output_tokens=8192,
            timeout=240,
            models=build_special_topic.GEMINI_MODELS,
        )

    @patch("build_special_topic._fetch_bytes", return_value=b'{"ok": true}')
    def test_http_json_wrapper_reuses_shared_fetcher_without_cache_busting(self, fetcher):
        result = build_special_topic.fetch_json("https://example.test/data")
        self.assertEqual(result, {"ok": True})
        fetcher.assert_called_once()
        args = fetcher.call_args.kwargs
        self.assertEqual(args["timeout"], 20)
        self.assertIsNone(args["cache_bust_param"])
        self.assertIn("DeepDivePodcast", args["headers"]["User-Agent"])

    def test_special_topic_text_cleanup_uses_shared_normalizer(self):
        self.assertEqual(
            build_special_topic.clean_txt("<p>BlockTempo   BTC 報導</p>"),
            "市場消息 BTC 報導",
        )


if __name__ == "__main__":
    unittest.main()
