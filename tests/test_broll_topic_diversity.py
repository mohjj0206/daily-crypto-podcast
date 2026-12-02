import os
import tempfile
import unittest
from unittest.mock import patch

import media_asset_library
from scripts import pixabay_asset_collector as collector


class BrollTopicDiversityTests(unittest.TestCase):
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
            import json
            data = json.load(handle)
        self.assertGreaterEqual(len(data["groups"]), 9)
        self.assertTrue(any(group["name"] == "Major altcoins" for group in data["groups"]))

    def test_editorial_group_is_persisted_in_asset_metadata(self):
        with tempfile.TemporaryDirectory() as root:
            files = os.path.join(root, "files")
            catalog = os.path.join(root, "catalog")
            source = os.path.join(root, "grouped.mp4")
            with open(source, "wb") as handle:
                handle.write(b"grouped-video-bytes")
            with patch.object(media_asset_library, "ROOT", root), \
                 patch.object(media_asset_library, "FILES", files), \
                 patch.object(media_asset_library, "CATALOG", catalog):
                record = media_asset_library.register_asset_file(
                    source, media_type="video", provider="Pixabay",
                    source_id="pixabay:grouped:horizontal",
                    title="Ethereum staking validator",
                    search_query="ethereum staking", tags="ethereum staking validator",
                    orientation="horizontal", duration_seconds=4,
                    license_name="Pixabay Content License",
                    license_url="https://pixabay.com/service/license/",
                    license_status="commercial_allowed_with_restrictions",
                    auto_reuse=True, editorial_group="Ethereum and DeFi",
                )
                self.assertEqual(record.get("editorial_group"), "Ethereum and DeFi")


if __name__ == "__main__":
    unittest.main()
