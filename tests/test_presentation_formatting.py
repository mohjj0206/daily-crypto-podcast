"""Offline regression tests for shared financial display formatting."""

import unittest

from scripts import formatting
import presentation


class FinancialFormattingTests(unittest.TestCase):
    def test_round_usd_uses_half_up_not_bankers_rounding(self):
        self.assertEqual(formatting.round_usd("2.5"), 3)
        self.assertEqual(formatting.round_usd("-2.5"), -3)

    def test_tiered_usd_price_precision(self):
        self.assertEqual(formatting.format_usd_price(125.6), "$126")
        self.assertEqual(formatting.format_usd_price(12.345), "$12.35")
        self.assertEqual(formatting.format_usd_price(0.123456), "$0.1235")

    def test_coin_specific_precision(self):
        self.assertEqual(formatting.format_coin_price("BTC", 67890.5), "$67,891")
        self.assertEqual(formatting.format_coin_price("XRP", 0.523456), "$0.5235")
        self.assertEqual(formatting.format_coin_price("ADA", 0.456789), "$0.4568")
        self.assertEqual(formatting.format_coin_price("UNKNOWN", 12.345), "$12.35")

    def test_negative_values_keep_sign_before_currency(self):
        self.assertEqual(formatting.format_coin_price("XRP", -0.5), "-$0.5000")
        self.assertEqual(formatting.format_usd(-1234.5), "-$1,235")

    def test_metric_formats_and_compact_units(self):
        self.assertEqual(formatting.format_metric(1.256, "percent"), "+1.26%")
        self.assertEqual(formatting.format_metric(1.256, "ratio"), "1.26")
        self.assertEqual(formatting.format_metric(1.256, "mvrv"), "1.26")
        self.assertEqual(formatting.format_metric(0.123456789, "btc"), "0.12345679")
        self.assertEqual(formatting.format_metric(1_250_000, "compact"), "$1.25M")
        self.assertEqual(formatting.format_metric(2_500_000_000, "compact"), "$2.50B")
        self.assertEqual(formatting.format_metric(3_000_000_000_000, "compact"), "$3.00T")

    def test_unknown_metric_kind_fails_loudly(self):
        with self.assertRaises(ValueError):
            formatting.format_metric(1, "unknown")

    def test_slide_titles_remove_embedded_quote_glyphs(self):
        from scripts.text import clean_slide_title
        self.assertEqual(clean_slide_title("「BTC」價格：『市場轉向？』"), "BTC價格：市場轉向？")
        self.assertEqual(clean_slide_title('"量子威脅"正在逼近'), "量子威脅正在逼近")

    def test_presentation_keeps_legacy_formatting_api(self):
        self.assertEqual(presentation.format_coin_price("BTC", 123.5), "$124")
        self.assertEqual(presentation.format_coin_price("XRP", 0.5), "$0.5000")
        self.assertEqual(presentation.round_usd("1.5"), 2)


if __name__ == "__main__":
    unittest.main()
