"""Regression tests for the extracted market-data submodules."""

import time
import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from data.news import filter_recent_entries, is_core_crypto_news, is_pure_ai_news


class NewsModuleTests(unittest.TestCase):
    def test_crypto_news_is_recognized(self):
        entry = {
            "title": "Bitcoin ETF sees renewed institutional inflows",
            "summary": "Bitcoin demand rises as funds report fresh inflows.",
        }
        self.assertTrue(is_core_crypto_news(entry))
        self.assertFalse(is_pure_ai_news(entry))

    def test_pure_ai_news_is_excluded(self):
        entry = {
            "title": "OpenAI announces a new language model",
            "summary": "The company introduced new model capabilities.",
        }
        self.assertTrue(is_pure_ai_news(entry))
        self.assertFalse(is_core_crypto_news(entry))

    def test_freshness_filter_rejects_stale_and_future_entries(self):
        now = datetime.now(timezone.utc)
        recent = {
            "title": "Bitcoin market update",
            "summary": "Bitcoin trades as crypto markets react.",
            "published_parsed": time.gmtime((now - timedelta(hours=2)).timestamp()),
        }
        stale = {
            "title": "Ethereum market update",
            "summary": "Ethereum and crypto markets.",
            "published_parsed": time.gmtime((now - timedelta(hours=48)).timestamp()),
        }
        future = {
            "title": "Solana market update",
            "summary": "Solana and crypto markets.",
            "published_parsed": time.gmtime((now + timedelta(hours=1)).timestamp()),
        }

        accepted, discarded = filter_recent_entries(
            [[recent, stale, future]], now, ZoneInfo("Asia/Taipei")
        )

        self.assertEqual(len(accepted), 1)
        self.assertEqual(accepted[0][1]["title"], recent["title"])
        self.assertEqual(discarded["stale"], 1)
        self.assertEqual(discarded["future"], 1)


if __name__ == "__main__":
    unittest.main()
