"""2026-12-24 日報嚴格審查數字缺陷回歸測試。"""
import unittest

from media.main_renderer import _SCRIPT_FNG_RE
from media.scene_engine.numbers import extract_numbers
from media.thumbnails import _daily_thumb_hook
from media.v2_overlay import BADGE_SYMBOLS


class TestDaily20261224NumberFixes(unittest.TestCase):
    def test_fear_index_date_not_value(self):
        nums = extract_numbers(
            "Alternative.me恐懼與貪婪指數12月23日是10，滿分100，前一天12。")
        index = [n for n in nums if n.kind == "index_value"]
        self.assertEqual([n.value for n in index], [10])

    def test_script_fng_regex_date_not_value(self):
        m = _SCRIPT_FNG_RE.search("恐懼與貪婪指數12月23日是10")
        self.assertEqual(m.group(1), "10")
        m = _SCRIPT_FNG_RE.search("恐懼與貪婪指數只剩10")
        self.assertEqual(m.group(1), "10")

    def test_bitwise_not_blackrock(self):
        nums = extract_numbers(
            "貝萊德那檔12月22日反而流入830萬美元，但Bitwise那檔流出4,500萬美元。")
        labels = [n.context_zh for n in nums if n.kind == "amount_usd"]
        self.assertIn("BitwiseETF流出", labels)
        self.assertNotIn("貝萊德ETF流出", labels)

    def test_pce_labels_meaningful(self):
        nums = extract_numbers(
            "11月個人消費支出物價指數年增3.8%，核心通膨年增3.4%，月增0.2%。")
        labels = [n.context_zh for n in nums if n.kind == "percent_change"]
        self.assertIn("11月PCE年增", labels)
        self.assertIn("11月核心PCE年增", labels)

    def test_pce_data_month_not_publish_month(self):
        nums = extract_numbers(
            "美國經濟分析局12月23日公布，11月個人消費支出物價指數"
            "年增3.8%，核心通膨年增3.4%，月增0.2%。")
        labels = [n.context_zh for n in nums if n.kind == "percent_change"]
        self.assertIn("11月PCE年增", labels)
        self.assertNotIn("12月PCE年增", labels)

    def test_thumb_hook_no_near_duplicate(self):
        sdata = {
            "video_title": "121億選擇權聖誕到期！BTC 47,120、恐懼指數只剩10，誰先眨眼？",
            "slide_news_details": [{"slide_title": "121億美元選擇權聖誕到期"}],
            "visual_slides": [{"title": "121億選擇權聖誕到期"}],
        }
        hook = _daily_thumb_hook({}, sdata)
        self.assertNotIn("121億美元選擇權聖誕到期", hook)


    def test_badge_symbols_never_numeric(self):
        # 徽章符號不得是數字，避免被讀成數據值（scene7 綠色「12」）。
        for sym in BADGE_SYMBOLS.values():
            self.assertFalse(any(ch.isdigit() for ch in sym), sym)


if __name__ == "__main__":
    unittest.main()
