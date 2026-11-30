import unittest

from media.broll_query import build_search_queries, score_metadata_relevance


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

    def test_central_bank_scene_matches_without_crypto_entity(self):
        result = score_metadata_relevance(
            {"title": "Central bank meeting", "tags": "central bank meeting building"},
            "bitcoin central bank interest rate decision",
        )
        self.assertTrue(result["accepted"])
        self.assertIn("central_bank", result["matched_concepts"])


if __name__ == "__main__":
    unittest.main()
