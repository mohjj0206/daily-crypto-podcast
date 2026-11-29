"""Regression tests for contextual B-roll query and tag matching."""

import unittest

import broll_engine
import presentation


class BrollSemanticQueryTests(unittest.TestCase):
    def test_bearish_synonyms_produce_asset_specific_selloff_queries(self):
        query = presentation.assign_broll_query({
            "title": "BTC 跌破重要支撐",
            "body": "比特幣急跌，賣壓擴大。",
        })
        self.assertIn("bitcoin bear market selloff", query)
        self.assertIn("bitcoin price decline trading chart", query)

    def test_event_context_takes_priority_over_asset_only_search(self):
        query = presentation.assign_broll_query({
            "title": "比特幣交易所遭駭客攻擊",
            "body": "BTC 錢包漏洞造成資產遭竊。",
        })
        self.assertIn("cybersecurity breach", query)
        self.assertIn("bitcoin", query)
        self.assertNotIn("bitcoin cryptocurrency coin", query)

    def test_unrelated_topic_does_not_get_generic_crypto_footage(self):
        query = presentation.assign_broll_query({
            "title": "市場參與者正在等待政策決策",
            "body": "本段沒有可辨識的具體金融或加密貨幣場景。",
        })
        self.assertEqual(query, "")

    def test_asset_match_alone_is_not_enough_to_accept_a_clip(self):
        hit = {"tags": "bitcoin ocean sea blue sky clouds"}
        self.assertFalse(
            broll_engine._hit_matches_query(hit, "bitcoin cryptocurrency")
        )

    def test_asset_and_scene_tags_must_both_match(self):
        relevant = {"tags": "bitcoin blockchain cryptocurrency digital network"}
        unrelated = {"tags": "bitcoin ocean sea blue sky clouds"}
        self.assertTrue(
            broll_engine._hit_matches_query(relevant, "bitcoin blockchain")
        )
        self.assertFalse(
            broll_engine._hit_matches_query(unrelated, "bitcoin blockchain")
        )

    def test_market_direction_requires_matching_direction_tags(self):
        self.assertTrue(
            broll_engine._hit_matches_query(
                {"tags": "bitcoin bear market price decline chart"},
                "bitcoin bear market selloff",
            )
        )
        self.assertFalse(
            broll_engine._hit_matches_query(
                {"tags": "bitcoin bull market price rally"},
                "bitcoin bear market selloff",
            )
        )


if __name__ == "__main__":
    unittest.main()
