"""Regression tests for editorial planning helpers."""

import unittest

from scripts.editorial import (
    _clean_dynamic_title,
    _opening_hook,
    dca_performance_guidance,
    fallback_slide_titles,
    suggest_editorial_lead,
    sample_host_catchphrases,
)


class EditorialHelperTests(unittest.TestCase):
    def test_common_host_guidance_loads_channel_stance_and_persona_bible(self):
        guidance, _picked = sample_host_catchphrases()
        self.assertIn("頻道核心立場", guidance)
        self.assertIn("支持比特幣作為長期持有資產", guidance)
        self.assertIn("主持人角色設定聖經", guidance)
        self.assertIn("以太喵", guidance)
        self.assertIn("比特汪", guidance)

    def test_dynamic_lead_prefers_largest_market_conflict(self):
        lead = suggest_editorial_lead({
            "btc_pct": 1.0,
            "eth_pct": -3.5,
            "fng_num": 50,
            "cur_p": "65000",
            "ma200d": "60000",
        })
        self.assertIn("比特幣", lead)
        self.assertIn("以太坊", lead)

    def test_fallback_titles_use_current_market_context(self):
        titles = fallback_slide_titles(
            {"cur_p": "65000", "btc_pct": -2.5, "fng_num": 18},
            False,
            [],
            [],
        )
        self.assertTrue(any("65,000" in title for title in titles))
        self.assertGreater(len(titles), 5)

    def test_dca_guidance_separates_profit_and_loss(self):
        self.assertEqual(dca_performance_guidance(-10)[0], "浮虧")
        self.assertEqual(dca_performance_guidance(10)[0], "帳面獲利")
        self.assertEqual(dca_performance_guidance(0)[0], "接近損益兩平")

    def test_title_and_opening_cleanup(self):
        self.assertEqual(
            _clean_dynamic_title("開場｜盤勢觀察與投資風險提醒", "BTC 今日焦點"),
            "BTC 今日焦點",
        )
        self.assertEqual(
            _opening_hook("男：[excited]BTC 今天出現罕見背離"),
            "BTC 今天出現罕見背離",
        )


if __name__ == "__main__":
    unittest.main()
