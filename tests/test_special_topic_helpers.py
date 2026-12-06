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




class SpecialTopicSelectionTests(unittest.TestCase):
    def article(self, title, summary="", published=1):
        return {
            "title": title,
            "summary": summary,
            "link": "",
            "published": published,
            "source": "test",
        }

    def test_explicit_coin_selection(self):
        from data.special_topic import select_coin
        self.assertEqual(select_coin("btc", []), "BTC")

    def test_auto_selection_prefers_title_match_and_freshness(self):
        from data.special_topic import select_coin
        articles = [
            self.article("BTC Bitcoin 比特幣 市場觀察", published=10),
            self.article("Ethereum 市場觀察", published=20),
        ]
        self.assertEqual(select_coin("AUTO", articles), "BTC")

    def test_auto_selection_requires_relevant_news(self):
        from data.special_topic import select_coin
        with self.assertRaises(RuntimeError):
            select_coin("AUTO", [self.article("今日市場", "沒有幣種名稱")])

    def test_search_feed_url_encodes_query(self):
        from data.special_topic import search_feed_url
        self.assertEqual(
            search_feed_url("https://example.test", "Bitcoin upgrade"),
            "https://example.test/?s=Bitcoin+upgrade&feed=rss2",
        )

    def test_trigger_article_falls_back_without_inventing_news(self):
        from data.special_topic import select_trigger_article
        result = select_trigger_article("BTC", [], [])
        self.assertEqual(result["link"], "")
        self.assertIn("比特幣", result["title"])

    def test_special_topic_visuals_are_full_bleed_not_card_and_side_panel_composites(self):
        import inspect
        slide_source = inspect.getsource(build_special_topic.create_slides)
        pipeline_source = inspect.getsource(build_special_topic.run_coin_special)
        self.assertIn("Transparent editorial typography over full-frame footage", slide_source)
        self.assertNotIn("draw.rectangle((60, 115, 1220, 610)", slide_source)
        self.assertNotIn("draw.rounded_rectangle(", slide_source)
        self.assertIn('composition = "none" if _chart_path else "full_bleed"', pipeline_source)
        self.assertIn('scene["composition"] == "split_panel"', pipeline_source)

    def test_special_topic_background_footage_is_full_bleed_and_never_freezes(self):
        import inspect
        source = inspect.getsource(build_special_topic.run_coin_special)
        self.assertIn('"scale=1280:720:force_original_aspect_ratio=increase,"', source)
        self.assertIn('"crop=1280:720,setsar=1,"', source)
        self.assertIn('["-stream_loop", "-1", "-i", broll_path]', source)

    def test_article_context_discloses_missing_sources(self):
        from data.special_topic import article_context
        self.assertIn("不要虛構新聞", article_context([]))



if __name__ == "__main__":
    unittest.main()
