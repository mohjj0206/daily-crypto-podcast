undefined

    def test_query_selection_round_robins_across_editorial_groups(self):
        groups = [
            {"name": "Bitcoin", "queries": ["btc mining", "btc network"]},
            {"name": "Ethereum", "queries": ["eth staking", "eth smart contracts"]},
            {"name": "Macro", "queries": ["central bank", "gold investment"]},
            {"name": "Security", "queries": ["wallet security", "cybersecurity"]},
        ]
        selected, state = collector._select_queries_by_group(groups, 4, {})
        self.assertEqual([item["group"] for item in selected],
                         ["Bitcoin", "Ethereum", "Macro", "Security"])
        self.assertEqual(state["group_cursor"], 0)
        next_selected, _ = collector._select_queries_by_group(groups, 4, state)
        self.assertEqual([item["query"] for item in next_selected],
                         ["btc network", "eth smart contracts", "gold investment", "cybersecurity"])

    def test_query_selection_preserves_group_coverage_when_limit_exceeds_group_count(self):
        groups = [
            {"name": "Bitcoin", "queries": ["btc mining", "btc network"]},
            {"name": "Ethereum", "queries": ["eth staking", "eth contracts"]},
        ]
        selected, _ = collector._select_queries_by_group(groups, 4, {})
        self.assertEqual([item["group"] for item in selected],
                         ["Bitcoin", "Ethereum", "Bitcoin", "Ethereum"])

    def test_legacy_flat_cursor_migrates_to_next_editorial_group(self):
        groups = [
            {"name": "Bitcoin", "queries": ["btc mining", "btc network"]},
            {"name": "Ethereum", "queries": ["eth staking", "eth contracts"]},
            {"name": "Macro", "queries": ["central bank", "gold"]},
        ]
        selected, _ = collector._select_queries_by_group(groups, 1, {"cursor": 2})
        self.assertEqual(selected[0]["group"], "Ethereum")

    def test_near_duplicate_visual_theme_is_rejected(self):
        first = {"tags": "bitcoin trading monitor charts financial market"}
        near_duplicate = {"tags": "bitcoin trading monitor charts financial markets"}
        distinct = {"tags": "server racks cooling fans data center infrastructure"}
        self.assertTrue(collector._is_duplicate_visual_theme(near_duplicate, [first]))
        self.assertFalse(collector._is_duplicate_visual_theme(distinct, [first]))

    def test_catalog_contains_multiple_crypto_and_finance_editorial_groups(self):
        path = os.path.join(os.path.dirname(__file__), "..", "assets", "pixabay_video_keywords.json")
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertGreaterEqual(len(data["groups"]), 9)
        self.assertTrue(any(group["name"] == "Major altcoins" for group in data["groups"]))
