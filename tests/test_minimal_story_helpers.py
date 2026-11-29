"""Regression tests for the Mini Story integration helpers."""

import unittest
from unittest.mock import patch

import build_minimal_story


class MiniStoryMarketDataTests(unittest.TestCase):
    @patch(
        "build_minimal_story.market_data.fetch_market_quote",
        side_effect=[(65000.0, 1.25), (3200.0, -0.75)],
    )
    @patch(
        "build_minimal_story.market_data.fetch_coingecko_quotes",
        return_value={"BTCUSDT": {"price": 65000.0}},
    )
    def test_opening_prices_use_shared_validated_quote_provider(
        self, fetch_quotes, fetch_market_quote
    ):
        prices = build_minimal_story.fetch_opening_prices()

        self.assertEqual(prices["BTC"], {"usd": 65000.0, "change": 1.25})
        self.assertEqual(prices["ETH"], {"usd": 3200.0, "change": -0.75})
        fetch_quotes.assert_called_once_with()
        self.assertEqual(fetch_market_quote.call_count, 2)
        self.assertEqual(
            [call.args[0] for call in fetch_market_quote.call_args_list],
            ["BTCUSDT", "ETHUSDT"],
        )


if __name__ == "__main__":
    unittest.main()
