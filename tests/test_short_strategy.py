import unittest
from media.short_strategy import (
    build_short_beats,
    ensure_short_channel_stance,
    short_highlight_budget,
)
from media.shorts_layout import wrap_short_display_lines


class ShortStrategyTests(unittest.TestCase):
    def test_bitcoin_short_script_gets_channel_stance_if_missing(self):
        script = "男：量子威脅值得研究。\n女：目前仍有工程準備時間。"
        result = ensure_short_channel_stance(script, True)
        self.assertIn("支持比特幣長期發展", result)
        self.assertIn("風險仍要看證據", result)
        self.assertIn("鼓勵理性長期持有", result)

    def test_existing_stance_is_not_duplicated_and_unrelated_topics_are_untouched(self):
        script = "男：我們支持比特幣長期發展，也會查證每一項風險。"
        self.assertEqual(ensure_short_channel_stance(script, True), script)
        unrelated = "男：以太坊費用結構正在改變。"
        self.assertEqual(ensure_short_channel_stance(unrelated, False), unrelated)

    def test_beats_have_non_overlapping_timing_covering_full_audio(self):
        beats = build_short_beats("開場鉤子", "核心矛盾", "證據背景", "觀看完整解析", total_duration=48)
        self.assertEqual(beats[0]["start_seconds"], 0)
        self.assertEqual(beats[-1]["end_seconds"], 48)
        for previous, current in zip(beats, beats[1:]):
            self.assertEqual(previous["end_seconds"], current["start_seconds"])
        self.assertGreater(beats[1]["start_seconds"], 0)

    def test_hook_conflict_context_cta_order(self):
        # P0：Shorts 最多 3 個重點，context 先捨棄，只留鉤子、矛盾與行動呼籲。
        beats = build_short_beats("市場出現反常訊號", "資金流向與價格背離", "鏈上數據顯示交易所流入增加", "完整解析請看長片")
        self.assertEqual([item["role"] for item in beats], ["hook", "conflict", "call_to_action"])

    def test_empty_and_duplicate_beats_are_removed(self):
        beats = build_short_beats("同一重點", "同一重點", "", "看完整影片")
        self.assertEqual([item["role"] for item in beats], ["hook", "call_to_action"])

    def test_timing_is_monotonic_and_bounded(self):
        beats = build_short_beats("A", "B", "C", "D", total_duration=8)
        delays = [item["delay_seconds"] for item in beats]
        self.assertEqual(delays, sorted(delays))
        self.assertLessEqual(delays[-1], 8)
        self.assertEqual(beats[-1]["end_seconds"], 8)

    def test_minute_long_short_reserves_the_final_ten_seconds_for_the_cta(self):
        beats = build_short_beats("鉤子", "矛盾", "證據", "請看正片", total_duration=60)
        self.assertEqual(beats[-1]["role"], "call_to_action")
        self.assertEqual(beats[-1]["start_seconds"], 50)
        self.assertEqual(beats[-1]["end_seconds"], 60)
        self.assertEqual(short_highlight_budget(), 47)

    def test_display_wrap_keeps_signature_terms_intact(self):
        title = wrap_short_display_lines("量子威脅瞄準橢圓曲線簽章", 8, max_lines=2)
        self.assertEqual(title, ["量子威脅瞄準", "橢圓曲線簽章"])
        claim = wrap_short_display_lines("需要足夠規模與容錯能力的量子電腦", 12, max_lines=2)
        self.assertEqual(claim[-1], "量子電腦")
        self.assertNotEqual(claim[-1], "腦")
        signature = wrap_short_display_lines("Shor 演算法可能威脅 ECDSA／Schnorr", 12, max_lines=2)
        self.assertIn("ECDSA／Schnorr", signature[-1])
        self.assertFalse(any(line.endswith("章") and len(line) == 1 for line in title))

    def test_display_wrap_hangs_trailing_punctuation_instead_of_splitting_a_word(self):
        # MVRV Shorts Hook：舊版在「溫度計」前斷行（「MVRV是溫度／計，不是水晶球」），
        # 因為下一行不能以「，」開頭，演算法寧可拆詞。修正後允許「，」懸掛在行尾。
        lines = wrap_short_display_lines("先分清楚：MVRV是溫度計，不是水晶球", 7, max_lines=3)
        self.assertEqual(lines, ["先分清楚：", "MVRV是溫度計，", "不是水晶球"])
        self.assertFalse(any(line.startswith("，") for line in lines))
        self.assertNotIn("溫度", lines)
        spaced = wrap_short_display_lines("先分清楚：MVRV 是溫度計，不是水晶球", 7, max_lines=3)
        self.assertEqual(spaced, ["先分清楚：", "MVRV 是溫度計，", "不是水晶球"])


if __name__ == "__main__":
    unittest.main()
