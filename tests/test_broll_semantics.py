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

    def test_collateral_loan_and_liquidation_topics_do_not_get_mining_footage(self):
        query = presentation.assign_broll_query({
            "title": "比特幣抵押借款與槓桿清算線",
            "body": "機構借款需要補繳抵押品，否則可能觸發清算。",
        })
        self.assertIn("bitcoin", query)
        self.assertIn("loan", query)
        self.assertIn("lending", query)
        self.assertNotIn("mining", query)

    def test_staking_topic_gets_validator_specific_footage(self):
        query = presentation.assign_broll_query({
            "title": "ETH 質押與驗證者收益",
            "body": "以太坊 staking 的參與率正在變化。",
        })
        self.assertIn("ethereum", query)
        self.assertIn("crypto staking", query)
        self.assertIn("validator node", query)

    def test_defi_tvl_topic_gets_liquidity_pool_footage(self):
        query = presentation.assign_broll_query({
            "title": "DeFi TVL 與流動性池變化",
            "body": "去中心化金融資金流向正在改變。",
        })
        self.assertIn("decentralized finance liquidity pool", query)
        self.assertIn("yield farming", query)

    def test_token_unlock_topic_gets_vesting_footage(self):
        query = presentation.assign_broll_query({
            "title": "Cardano 代幣解鎖時間表",
            "body": "ADA 供給釋放與 vesting 壓力。",
        })
        self.assertIn("cardano", query)
        self.assertIn("token vesting unlock", query)

    def test_layer_two_topic_gets_rollup_footage(self):
        query = presentation.assign_broll_query({
            "title": "Ethereum Layer 2 擴容",
            "body": "Rollup 網路與二層擴容競爭。",
        })
        self.assertIn("ethereum layer 2 scaling", query)
        self.assertIn("rollup network", query)

    def test_regulation_topic_gets_regulator_footage_without_sec_substring_false_positive(self):
        query = presentation.assign_broll_query({
            "title": "XRP 面臨 SEC 訴訟與監管變化",
            "body": "數位資產合規與金融監管。",
        })
        self.assertIn("xrp", query)
        self.assertIn("crypto regulation", query)
        unrelated = presentation.assign_broll_query({
            "title": "BTC 網路安全架構",
            "body": "資安系統與節點安全性。",
        })
        self.assertNotIn("financial regulator", unrelated)

    def test_rwa_topic_gets_asset_tokenization_footage(self):
        query = presentation.assign_broll_query({
            "title": "RWA 資產代幣化",
            "body": "代幣化債券與真實世界資產。",
        })
        self.assertIn("real world asset tokenization", query)
        self.assertIn("tokenized bonds", query)

    def test_asset_prefix_is_not_duplicated_in_scene_queries(self):
        query = presentation.assign_broll_query({
            "title": "比特幣挖礦算力與礦工收入",
            "body": "Bitcoin mining rigs and hashrate.",
        })
        phrases = [part.strip() for part in query.split(",") if part.strip()]
        self.assertTrue(any(phrase.startswith("bitcoin mining") for phrase in phrases))
        self.assertFalse(any("bitcoin bitcoin" in phrase for phrase in phrases))

    def test_asset_match_alone_is_not_enough_to_accept_a_clip(self):
        hit = {"tags": "bitcoin ocean sea blue sky clouds"}
        self.assertFalse(
            broll_engine._hit_matches_query(hit, "bitcoin cryptocurrency")
        )

    def test_every_alternative_search_keeps_the_crypto_entity(self):
        query = presentation.assign_broll_query({
            "title": "比特幣挖礦算力與礦工收入",
            "body": "Bitcoin mining rigs and hashrate.",
        })
        phrases = [part.strip() for part in query.split(",") if part.strip()]
        self.assertGreaterEqual(len(phrases), 2)
        self.assertTrue(all("bitcoin" in phrase for phrase in phrases))

    def test_plural_queries_match_singular_pixabay_tags(self):
        result = broll_engine._score_hit_relevance(
            {"title": "bitcoin mining rig", "tags": "bitcoin mining rig"},
            "bitcoin mining rigs",
        )
        self.assertTrue(result["accepted"])
        self.assertGreaterEqual(result["score"], 0.9)

    def test_generic_asset_library_metadata_is_not_a_scene_match(self):
        result = broll_engine._score_hit_relevance(
            {"title": "bitcoin ocean sea blue sky clouds", "tags": "bitcoin ocean sea blue sky clouds"},
            "bitcoin blockchain transaction",
        )
        self.assertFalse(result["accepted"])
        self.assertIn("no_matching_scene_concept", result["reason"])

    def test_bearish_direction_must_be_present_even_when_asset_matches(self):
        self.assertFalse(
            broll_engine._hit_matches_query(
                {"tags": "bitcoin bull market price rally"},
                "bitcoin bear market selloff",
            )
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
