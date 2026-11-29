"""Regression tests for the extracted market-data submodules."""

import time
from datetime import date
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



from data.indicators import (
    calc_rsi,
    calc_sma,
    calculate_rsi_series,
    calculate_sma_series,
    find_rsi_oversold_events,
)


class IndicatorModuleTests(unittest.TestCase):
    def test_simple_moving_average_and_rsi(self):
        self.assertEqual(calc_sma([10, 20, 30], 2), "25")
        self.assertEqual(calc_rsi([1, 2, 3, 4], 3), "50.00")

    def test_series_calculations_preserve_warmup(self):
        closes = [1, 2, 3, 2, 4, 5]
        sma = calculate_sma_series(closes, 3)
        rsi = calculate_rsi_series(closes, 3)
        self.assertEqual(sma[:2], [None, None])
        self.assertAlmostEqual(sma[2], 2.0)
        self.assertIsNone(rsi[2])
        self.assertIsNotNone(rsi[3])

    def test_oversold_events_are_grouped(self):
        history = [{"date": date(2026, 1, day)} for day in (1, 2, 3, 4, 5)]
        values = [None, 25.0, 20.0, 35.0, 28.0]
        events = find_rsi_oversold_events(
            history, values, date(2026, 1, 5), threshold=30
        )
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["low_rsi"], 20.0)


if __name__ == "__main__":
    unittest.main()
