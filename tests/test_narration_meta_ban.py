"""Meta 宣告句禁用＋Hook 公式回歸測試（Mo 2026-12-16）。"""
import unittest
from pathlib import Path

from scripts.narration_rules import (
    check_hook_formula,
    check_no_meta_announcements,
    find_meta_announcements,
)


class MetaAnnouncementBanTests(unittest.TestCase):
    def test_detects_meta_phrases(self):
        script = "女：先講結論，比特幣跌了。男：重點來了，結論是還沒止跌。"
        found = find_meta_announcements(script)
        self.assertIn("先講結論", found)
        self.assertIn("重點來了", found)
        self.assertIn("結論是", found)
        self.assertFalse(check_no_meta_announcements(script)["ok"])

    def test_direct_conclusion_passes(self):
        script = "女：60.7%的比特幣在虧損，這是底部，還是還沒跌完？"
        self.assertTrue(check_no_meta_announcements(script)["ok"])

    def test_hook_formula_fact_plus_question(self):
        self.assertTrue(check_hook_formula("60.7%比特幣在虧損——這是底部，還是還沒跌完？")["ok"])
        self.assertFalse(check_hook_formula("60.7%比特幣在虧損")["ok"])
        self.assertFalse(check_hook_formula("這是底部嗎？")["ok"])

    def test_rules_wired_into_script_writer(self):
        source = Path("script_writer.py").read_text(encoding="utf-8")
        self.assertIn("META_BAN_RULE", source)
        self.assertIn("HOOK_FORMULA_RULE", source)
        self.assertIn("find_meta_announcements(cached_script)", source)

    def test_hook_card_two_line_split(self):
        from media.branding import split_hook_title

        main, sub = split_hook_title("60.7%比特幣在虧損——這是底部，還是還沒跌完？")
        self.assertEqual(main, "60.7%比特幣在虧損")
        self.assertEqual(sub, "這是底部，還是還沒跌完？")
        self.assertEqual(split_hook_title("只有事實"), ("只有事實", ""))


if __name__ == "__main__":
    unittest.main()
