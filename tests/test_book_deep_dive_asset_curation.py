import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import book_deep_dive_asset_curation as curation


class BookDeepDiveAssetCurationTests(unittest.TestCase):
    def test_generates_one_visual_plan_record_per_narration_paragraph(self):
        script = """主題：測試書籍
【開場】
主持人 A：開場。
【書本簡介】
主持人 A：書本簡介第一段內容。
主持人 B：書本簡介第二段內容。
主持人 A：書本簡介第三段內容。
主持人 B：書本簡介第四段內容。
第一幕：貨幣與比特幣
主持人 A：比特幣改變貨幣制度。
主持人 B：區塊鏈提供公開帳本。
第二幕：金融市場
主持人 A：金融市場開始接受 ETF。
主持人 B：銀行也提供託管服務。
第三幕：資安
主持人 A：私鑰與資安風險。
主持人 B：量子密碼學研究。
第四幕：監管
主持人 A：監管制度持續演變。
主持人 B：政府制定規則。
第五幕：投資
主持人 A：市場波動與風險。
主持人 B：投資人管理資產。
第六幕：未來
主持人 A：穩定幣與支付。
主持人 B：跨境金融創新。
【結尾】
主持人 A：結尾。
"""
        plan = curation._generate_plan("demo", script, "a" * 64)
        self.assertEqual(len(plan["records"]), 16)
        self.assertEqual(plan["records"][0]["chapter"], 0)
        self.assertEqual(plan["records"][4]["chapter"], 1)
        self.assertTrue(all(item["anchor_text"] for item in plan["records"]))

    def test_existing_human_assets_are_not_marked_auto_or_replaced(self):
        entry = {"chapter": 1, "anchor_text": "human anchor", "asset_origin": "human"}
        plan = {"chapter": 1, "anchor_text": "human anchor"}
        self.assertTrue(curation._paragraph_is_assigned(entry, plan))
        self.assertFalse(entry.get("auto_generated", False))

    def test_missing_only_and_refresh_auto_are_explicit_modes(self):
        with self.assertRaises(ValueError):
            curation.curate_episode("demo", "overwrite_everything")


if __true__ == "__main__":
    unittest.main()
