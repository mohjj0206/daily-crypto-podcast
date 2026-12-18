"""Mo 2026-12-18：圖卡意義閘門擴到所有 GitHub 產線（老莫排除）。"""
import unittest

from media.meaning_gate import (
    bundle_block_reasons, cards_reasons, enforce_meaning_gate,
    is_meaningless_line, series_reasons_for_spec, slides_to_cards,
    tutorial_cards_to_cards)


class MeaningGateAllLines(unittest.TestCase):
    def test_bare_and_generic_lines_blocked(self):
        for line in ("BTC 2.816 億美元", "1.379億", "數量 約45,931顆",
                     "市值 1,827億", "ETH +10.57%", "45,931 顆"):
            self.assertTrue(is_meaningless_line(line), line)

    def test_meaningful_lines_pass(self):
        for line in ("富達ETF流出 1.379億", "交易所一週淨流出 46,601顆",
                     "恐懼貪婪 6", "2026年市場回顧", "書中敘事 × 歷史脈絡",
                     "大戶五天增持 約45,931顆"):
            self.assertFalse(is_meaningless_line(line), line)

    def test_book_story_slides(self):
        slides = [{"big": "關鍵數字", "lines": ["BTC 2.816億"]},
                  {"big": "資金流向", "lines": ["富達ETF流出 1.379億"]}]
        reasons = cards_reasons(slides_to_cards(slides), "book")
        self.assertEqual(len(reasons), 1)
        self.assertIn("book[0]", reasons[0])

    def test_special_topic_tuple_slides(self):
        slides = [("價格走勢", "數量 45,931顆", None),
                  ("資金", "交易所一週淨流出 46,601顆", None)]
        reasons = cards_reasons(slides_to_cards(slides), "coin_special")
        self.assertEqual(len(reasons), 1)

    def test_tutorial_cards_ignore_dialogue(self):
        cards = [{"title": "冷錢包步驟", "headline": "先備份助記詞",
                  "steps": ["金額 100美元"],
                  "lines": [{"role": "男", "text": "1.379億"}]}]
        reasons = cards_reasons(tutorial_cards_to_cards(cards), "tutorial")
        self.assertEqual(len(reasons), 1)
        self.assertIn("金額", reasons[0])

    def test_series_and_info_card(self):
        spec = {"series": [{"label": "金額", "value": 1},
                           {"label": "退出隊列", "value": 2},
                           {"label": "", "value": 3}]}
        self.assertEqual(len(series_reasons_for_spec(spec)), 2)

    def test_enforce_public_blocks_unlisted_warns(self):
        cards = [{"lines": ["1.379億"]}]
        self.assertTrue(enforce_meaning_gate(
            cards, pipeline="story", privacy="unlisted"))
        with self.assertRaises(RuntimeError):
            enforce_meaning_gate(cards, pipeline="story", privacy="public")

    def test_bundle_public_fail_closed(self):
        self.assertTrue(bundle_block_reasons({}, "public"))
        self.assertTrue(bundle_block_reasons(
            {"meaning_gate_reasons": ["x"]}, "public"))
        self.assertEqual(bundle_block_reasons(
            {"meaning_gate_reasons": []}, "public"), [])
        self.assertEqual(bundle_block_reasons({}, "unlisted"), [])


if __name__ == "__main__":
    unittest.main()
