import unittest
from unittest.mock import patch

import broll_engine
import presentation
from media.broll_query import build_search_queries, score_metadata_relevance
from media.production_core import ProductionCore


class BrollQueryPlanningTests(unittest.TestCase):
    def test_long_fear_greed_story_becomes_short_visual_searches(self):
        queries = build_search_queries(
            "crypto fear and greed index history chart extreme fear 19"
        )
        self.assertIn("trader emotion", queries)
        self.assertIn("financial market chart", queries)
        self.assertTrue(all(len(query.split()) <= 5 for query in queries))

    def test_central_bank_macro_story_gets_concrete_scene_queries(self):
        queries = build_search_queries(
            "bank of japan central bank interest rate hike shadow over bitcoin"
        )
        self.assertIn("central bank building", queries)
        self.assertIn("central bank meeting", queries)
        self.assertIn("interest rate decision", queries)

    def test_sha256_story_gets_hash_and_mining_scenes(self):
        query = presentation.assign_broll_query({
            "title": "先理解 SHA-256",
            "body": "SHA-256 將任意長度資料轉成固定長度雜湊值，nonce 會影響輸入結果",
        })
        self.assertIn("bitcoin mining hardware", query)
        self.assertIn("hash calculation", query)

    def test_quantum_story_uses_quantum_scenes_not_ecdsa_stock_footage(self):
        query = presentation.assign_broll_query({
            "title": "量子電腦威脅",
            "body": "後量子密碼學研究與量子運算",
        })
        self.assertIn("post quantum cryptography research", query)
        self.assertNotIn("elliptic curve cryptography", query)

    def test_ecdsa_story_gets_digital_signature_scenes(self):
        query = presentation.assign_broll_query({
            "title": "ECDSA 與 Schnorr",
            "body": "橢圓曲線數位簽章與私鑰",
        })
        self.assertIn("digital signature verification", query)
        self.assertIn("cryptographic key signing", query)
        self.assertNotIn("elliptic curve cryptography", query)
        self.assertNotIn("curve", query.lower())

    def test_asset_allocation_story_gets_portfolio_scenes(self):
        queries = build_search_queries(
            "disciplined asset allocation strategic trading rule checklist"
        )
        self.assertIn("investment portfolio", queries)
        self.assertIn("financial planning", queries)

    def test_short_explicit_query_is_preserved_first(self):
        self.assertEqual(
            build_search_queries("bitcoin mining")[0],
            "bitcoin mining",
        )

    def test_authored_comma_separated_scene_queries_are_not_broadened(self):
        queries = build_search_queries(
            "bitcoin mining rigs, bitcoin ASIC chip closeup, bitcoin mining facility",
            explicit_scenes=True,
        )
        self.assertEqual(queries, [
            "bitcoin mining rigs",
            "bitcoin asic chip closeup",
            "bitcoin mining facility",
        ])
        self.assertFalse(any("trading floor" in query for query in queries))
        self.assertFalse(any("server facility" in query for query in queries))

    def test_explicit_scene_list_does_not_add_generic_clips(self):
        queries = build_search_queries([
            "quantum computer laboratory",
            "superconducting quantum processor",
        ], explicit_scenes=True)
        self.assertEqual(queries, [
            "quantum computer laboratory",
            "superconducting quantum processor",
        ])


    def test_list_seed_keywords_keep_legacy_taxonomy_expansion_for_reels(self):
        queries = build_search_queries([
            "fear greed sentiment panic",
            "bitcoin trading chart",
        ], max_queries=8)
        self.assertIn("trader emotion", queries)
        self.assertIn("financial market chart", queries)
        self.assertGreaterEqual(len(queries), 8)

    def test_comma_delimited_reel_seed_keywords_keep_eight_query_budget(self):
        queries = build_search_queries(
            "bitcoin mining, server room, trading desk, blockchain network, digital payment",
            max_queries=8,
        )
        self.assertEqual(len(queries), 8)
        self.assertIn("bitcoin mining", queries)
        self.assertTrue(any("trading" in query for query in queries))

    def test_relevant_financial_scene_does_not_require_ticker_in_stock_tags(self):
        result = score_metadata_relevance(
            {"title": "Trader at work", "tags": "stock market trader computer screen"},
            "bitcoin trading chart",
        )
        self.assertTrue(result["accepted"])
        self.assertFalse(result["entity_match"])
        self.assertTrue(result["matched_concepts"])

    def test_unrelated_stock_footage_is_rejected(self):
        result = score_metadata_relevance(
            {"title": "Hand washing", "tags": "soap water hygiene bathroom"},
            "financial market chart",
        )
        self.assertFalse(result["accepted"])
        self.assertEqual(result["reason"], "no_matching_scene_concept")


    def test_episode_summary_exposes_pipeline_stage_counts(self):
        audit = [
            {"event": "search_plan", "query_count": 6},
            {"event": "search", "candidate_count": 3, "error": None},
            {"event": "candidate", "relevance": {"accepted": True}},
            {"event": "candidate", "relevance": {"accepted": False}},
            {"event": "metadata_rejected", "reason": "no_matching_scene_concept"},
            {"event": "pixabay_visual_screen", "visual_relevance": {"available": True, "accepted": True, "score": 0.28}},
            {"event": "selected", "asset_id": "123"},
        ]
        with patch.object(broll_engine, "_episode_audit", audit), patch.object(
            broll_engine, "_episode_manifest", [{"asset_id": "123"}]
        ):
            summary = broll_engine.get_episode_audit_summary()
        stages = summary["pipeline_stages"]
        self.assertEqual(stages["planned_queries"], 6)
        self.assertEqual(stages["search_requests"], 1)
        self.assertEqual(stages["candidates_seen"], 2)
        self.assertEqual(stages["metadata_accepted"], 1)
        self.assertEqual(stages["metadata_rejected"], 1)
        self.assertEqual(stages["visual_accepted"], 1)
        self.assertEqual(stages["selected_assets"], 1)

    def test_corporate_collateral_story_expands_to_stock_footage_scenes(self):
        queries = build_search_queries(
            "corporate financial documents and bitcoin collateral vault"
        )
        self.assertTrue(any("corporate finance" in query or "business loan" in query for query in queries))
        self.assertTrue(any("bank" in query or "financial" in query for query in queries))

    def test_metadata_accepts_topic_overlap_without_exact_scene_alias(self):
        result = score_metadata_relevance(
            {"title": "Corporate financial documents", "tags": "business paperwork office accounting"},
            "corporate financial documents bitcoin collateral vault",
        )
        self.assertTrue(result["accepted"])
        self.assertIn(result["reason"], ("multi_keyword_match", "scene_concept_match"))

    def test_metadata_does_not_accept_entity_only_false_positive(self):
        result = score_metadata_relevance(
            {"title": "Bitcoin mining", "tags": "bitcoin mining hardware"},
            "bitcoin collateral vault",
        )
        self.assertFalse(result["accepted"])

    def test_traditional_chinese_finance_topics_expand_to_concrete_stock_scenes(self):
        queries = build_search_queries("企業債務再融資、抵押品與資金流動性", max_queries=6)
        self.assertTrue(any("loan" in query or "finance" in query for query in queries))
        self.assertTrue(any("cash flow" in query or "bank" in query for query in queries))
        self.assertLessEqual(len(queries), 6)

    def test_production_core_preserves_authored_scenes_through_broll_policy(self):
        class Engine:
            IMAGE_FALLBACK_IN_REEL = True

            def fetch_pixabay_broll_reel(self, keywords, duration, **kwargs):
                self.received = (keywords, kwargs)
                return None

        engine = Engine()
        core = ProductionCore("minimal_story", broll_engine=engine)
        core.resolve_scene_asset(
            "quantum computer laboratory, superconducting quantum processor",
            10.0,
            "horizontal",
            explicit_scenes=True,
        )

        self.assertEqual(engine.received[0], [
            "quantum computer laboratory",
            "superconducting quantum processor",
        ])
        self.assertTrue(engine.received[1]["explicit_scenes"])

    def test_engine_keyword_cleaner_keeps_exact_editorial_scenes(self):
        self.assertEqual(
            broll_engine._clean_keywords(
                ["quantum computer laboratory", "superconducting quantum processor"],
                explicit_scenes=True,
            ),
            ["quantum computer laboratory", "superconducting quantum processor"],
        )

    def test_image_fallback_searches_only_the_explicit_editorial_queries(self):
        with patch.object(
            broll_engine, "_clean_keywords",
            return_value=["quantum computer laboratory", "quantum processor closeup"],
        ) as clean, patch.object(
            broll_engine.media_asset_library, "fetch_pixabay_image", return_value=None,
        ) as search:
            broll_engine.fetch_pixabay_image_reel(
                ["quantum computer laboratory", "quantum processor closeup"],
                5.0,
                explicit_scenes=True,
            )

        clean.assert_called_once_with(
            ["quantum computer laboratory", "quantum processor closeup"],
            explicit_scenes=True,
        )
        self.assertEqual(search.call_args.args[0], [
            "quantum computer laboratory", "quantum processor closeup",
        ])

    def test_engine_search_plan_does_not_add_contextual_fallbacks_for_editorial_scenes(self):
        # 編輯場景（explicit_scenes）不得加入情境式 taxonomy 退回查詢
        # （例如 quantum 場景補「quantum computing laboratory」）。
        # G3 單詞退回是另一種機制：只取作者查詢本身的前兩個單詞
        # （quantum、computer），不引入其他場景詞；複合查詢 0 接受時才會
        # 被用到（run 48917004431 的 MVRV S1 溫度計查詢正是 explicit 場景）。
        with patch.object(broll_engine, "_rank_queries_by_history", side_effect=lambda values: list(values)), \
             patch.object(broll_engine.media_asset_library, "find_assets_many", return_value={}), \
             patch.object(broll_engine.broll_budget, "exhausted", return_value=True), \
             patch.object(broll_engine, "_audit_broll") as audit:
            broll_engine.fetch_pixabay_broll_reel(
                "quantum computer laboratory, superconducting quantum processor",
                10.0,
                explicit_scenes=True,
            )

        plan = next(call for call in audit.call_args_list if call.args[0] == "search_plan")
        self.assertEqual(plan.kwargs["queries"], [
            "quantum computer laboratory",
            "superconducting quantum processor",
            "quantum",
            "computer",
        ])
        self.assertNotIn("quantum computing laboratory", plan.kwargs["queries"])
        self.assertNotIn("quantum processor research lab", plan.kwargs["queries"])

    def test_central_bank_scene_matches_without_crypto_entity(self):
        result = score_metadata_relevance(
            {"title": "Central bank meeting", "tags": "central bank meeting building"},
            "bitcoin central bank interest rate decision",
        )
        self.assertTrue(result["accepted"])
        self.assertIn("central_bank", result["matched_concepts"])


    def test_long_authored_scene_query_is_split_into_precise_search_windows(self):
        queries = build_search_queries(
            "Bitcoin market selloff trading floor red screens investors trading cryptocurrency",
            explicit_scenes=True,
        )
        self.assertEqual(queries[0], "bitcoin market selloff trading floor")
        self.assertIn("red screens investors trading cryptocurrency", queries)
        self.assertIn("selloff trading floor red", queries)
        self.assertTrue(all(len(query.split()) <= 5 for query in queries))
        self.assertFalse(any("server room" in query for query in queries))
        self.assertFalse(any("financial district" in query for query in queries))

    def test_statistics_scene_gets_bell_curve_alternatives_not_medical_monitors(self):
        # MVRV S6 Z-Score：「curve + monitor」會被 Pixabay 解讀成心電圖監測儀；
        # 必須補上 bell curve／normal distribution 這種具辨識度的查詢。
        queries = build_search_queries(
            "statistics bell curve standard deviation chart monitor",
            explicit_scenes=True,
        )
        self.assertIn("normal distribution bell curve chart", queries)
        self.assertIn("statistics data graph", queries)

    def test_candidate_pool_oversamples_for_clip_rejections_and_spreads_queries(self):
        one_query = broll_engine._candidate_search_plan(1, 1)
        several_queries = broll_engine._candidate_search_plan(2, 4)
        long_scene = broll_engine._candidate_search_plan(20, 8)
        self.assertEqual(one_query, {
            "candidate_target": 4, "query_diversity_target": 1, "per_query_target": 4,
        })
        self.assertEqual(several_queries, {
            "candidate_target": 4, "query_diversity_target": 3, "per_query_target": 2,
        })
        self.assertEqual(long_scene, {
            "candidate_target": 8, "query_diversity_target": 3, "per_query_target": 3,
        })

    def test_episode_summary_reports_query_conversion_rates_and_failure_stages(self):
        audit = [
            {"event": "search", "query": "stablecoin digital payment", "candidate_count": 5},
            {"event": "candidate", "query": "stablecoin digital payment", "relevance": {"accepted": True}},
            {"event": "candidate", "query": "stablecoin digital payment", "relevance": {"accepted": False}},
            {"event": "metadata_rejected", "query": "stablecoin digital payment", "reason": "insufficient_topic_overlap"},
            {"event": "pixabay_visual_screen", "query": "stablecoin digital payment", "visual_relevance": {"available": True, "accepted": True, "score": 0.29}},
            {"event": "pixabay_visual_screen", "query": "stablecoin digital payment", "visual_relevance": {"available": True, "accepted": False, "score": 0.16}},
            {"event": "selected", "query": "stablecoin digital payment", "asset_id": "asset-1"},
            {"event": "download_failed", "query": "blockchain settlement network"},
            {"event": "search", "query": "blockchain settlement network", "candidate_count": 0, "error": "timeout"},
        ]
        with patch.object(broll_engine, "_episode_audit", audit), patch.object(
            broll_engine, "_episode_manifest", [{"asset_id": "asset-1"}]
        ):
            summary = broll_engine.get_episode_audit_summary()

        rows = {item["query"]: item for item in summary["query_performance"]}
        payment = rows["stablecoin digital payment"]
        self.assertEqual(payment["search_requests"], 1)
        self.assertEqual(payment["search_results"], 5)
        self.assertEqual(payment["candidates_seen"], 2)
        self.assertEqual(payment["metadata_accepted"], 1)
        self.assertEqual(payment["metadata_rejected"], 1)
        self.assertEqual(payment["visual_screened"], 2)
        self.assertEqual(payment["visual_accepted"], 1)
        self.assertEqual(payment["selected_assets"], 1)
        self.assertEqual(payment["metadata_acceptance_ratio"], 0.5)
        self.assertEqual(payment["visual_acceptance_ratio"], 0.5)
        self.assertEqual(payment["selection_ratio"], 0.5)
        settlement = rows["blockchain settlement network"]
        self.assertEqual(settlement["provider_errors"], 1)
        self.assertEqual(settlement["download_failures"], 1)


    def test_stablecoin_payment_does_not_accept_generic_cash_tags_alone(self):
        result = score_metadata_relevance(
            {
                "title": "Money income salary dollars counting cash payment finance",
                "tags": "money income salary dollars counting cash payment finance currency",
            },
            "stablecoin payment",
        )
        self.assertFalse(result["accepted"])
        self.assertEqual(result["reason"], "stablecoin_context_missing")

    def test_stablecoin_scene_accepts_specific_wallet_or_blockchain_context(self):
        wallet = score_metadata_relevance(
            {"title": "Smartphone digital wallet payment", "tags": "smartphone mobile wallet payment app"},
            "stablecoin payment smartphone wallet",
        )
        blockchain = score_metadata_relevance(
            {"title": "Blockchain payment settlement", "tags": "blockchain network payment settlement"},
            "stablecoin payment blockchain settlement",
        )
        self.assertTrue(wallet["accepted"])
        self.assertTrue(blockchain["accepted"])

    def test_stablecoin_asset_metadata_is_a_direct_match(self):
        result = score_metadata_relevance(
            {"title": "USDT stablecoin payment transfer", "tags": "USDT stablecoin payment transfer"},
            "stablecoin payment",
        )
        self.assertTrue(result["accepted"])
        self.assertTrue(result["entity_match"])

    def test_explicit_scene_queries_append_curated_alternatives_after_authored_query(self):
        queries = build_search_queries(
            "stablecoin payment settlement blockchain finance documentary",
            explicit_scenes=True,
        )
        self.assertEqual(
            queries[:2],
            [
                "stablecoin payment settlement blockchain finance",
                "payment settlement blockchain finance documentary",
            ],
        )
        self.assertIn("digital payment terminal", queries)
        self.assertIn("mobile wallet payment", queries)
        self.assertIn("blockchain settlement", queries)
        self.assertTrue(all("server room" not in query for query in queries))
        self.assertTrue(all("trading floor" not in query for query in queries))

    def test_explicit_scene_alternatives_recognize_chinese_story_terms(self):
        queries = build_search_queries("穩定幣跨境支付匯款", explicit_scenes=True)
        self.assertIn("digital payment terminal", queries)
        self.assertIn("cross border remittance", queries)

    def test_explicit_scene_alternatives_remain_bounded_and_specific(self):
        queries = build_search_queries(
            "cross border remittance small business stablecoin payment smartphone documentary",
            max_queries=4,
            explicit_scenes=True,
        )
        self.assertLessEqual(len(queries), 4)
        self.assertIn("cross border remittance small business", queries[0])
        self.assertTrue(any("remittance" in query for query in queries))
        self.assertFalse(any("financial district" in query for query in queries))

if __name__ == "__main__":
    unittest.main()