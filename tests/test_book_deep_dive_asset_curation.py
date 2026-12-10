import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import book_deep_dive_asset_curation as curation


class BookDeepDiveAssetCurationTests(unittest.TestCase):
    def test_generates_one_visual_plan_record_per_narration_paragraph(self):
        intro = [{"role": "男", "text": "書本簡介段落 " + str(i)} for i in range(4)]
        acts = [{"title": "第" + str(i) + "幕：測試", "dialogue": [
            {"role": "男", "text": "比特幣段落 " + str(i)},
            {"role": "女", "text": "區塊鏈段落 " + str(i)},
        ]} for i in range(1, 7)]
        with patch.object(curation, "_parse_script", return_value=([], intro, [], acts, "測試")):
            plan = curation._generate_plan("demo", "script", "a" * 64)
        self.assertEqual(len(plan["records"]), 16)
        self.assertEqual(plan["records"][0]["chapter"], 0)
        self.assertEqual(plan["records"][4]["chapter"], 2)
        self.assertTrue(all(item["anchor_text"] for item in plan["records"]))

    def test_existing_human_assets_are_not_marked_auto_or_replaced(self):
        entry = {"chapter": 1, "anchor_text": "human anchor", "asset_origin": "human"}
        plan = {"chapter": 1, "anchor_text": "human anchor"}
        self.assertTrue(curation._paragraph_is_assigned(entry, plan))
        self.assertFalse(entry.get("auto_generated", False))

    def test_missing_only_and_refresh_auto_are_explicit_modes(self):
        with self.assertRaises(ValueError):
            curation.curate_episode("demo", "overwrite_everything")


if __name__ == "__main__":
    unittest.main()
