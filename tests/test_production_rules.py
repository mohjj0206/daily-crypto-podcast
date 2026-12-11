"""Regression tests for the operator-facing production rule controls."""
import os
import unittest
from unittest.mock import patch

from scripts import production_rules
from scripts.story_research import _custom_target_range


class ProductionRulesTests(unittest.TestCase):
    def test_unlimited_narration_limit_is_supported_for_book_deep_dive_adapter(self):
        with patch.dict(os.environ, {"MINI_STORY_MAX_NARRATION_MINUTES": "unlimited"}):
            self.assertIsNone(production_rules.mini_story_rules()["max_narration_minutes"])

    def test_mini_story_defaults_match_current_production_thresholds(self):
        rules = production_rules.mini_story_rules()
        self.assertEqual(rules["source_min_chars"], 100)
        self.assertEqual(rules["long_min"], 3000)
        self.assertEqual(rules["long_max"], 10000)
        self.assertEqual(rules["minimum_ratio"], 0.85)
        self.assertEqual(rules["maximum_overrun_percent"], 0.0)
        self.assertEqual(rules["pre_tts_max_chars"], 10000)
        self.assertEqual(rules["max_narration_minutes"], 36.5)
        self.assertEqual(rules["job_timeout_minutes"], 120)

    def test_mini_story_dispatch_overrides_are_used_by_target_selector(self):
        env = {
            "MINI_STORY_TARGET_LONG_MIN_CHARS": "9000",
            "MINI_STORY_TARGET_LONG_MAX_CHARS": "12000",
            "MINI_STORY_TRANSCRIPT_MAX_OVERRUN_PERCENT": "30",
            "MINI_STORY_MAX_PRE_TTS_CHARS": "12500",
            "MINI_STORY_MAX_NARRATION_MINUTES": "42",
        }
        with patch.dict(os.environ, env):
            self.assertEqual(_custom_target_range("x" * 20000), (9000, 12000))
            rules = production_rules.mini_story_rules()
            self.assertEqual(rules["maximum_overrun_percent"], 30.0)
            self.assertEqual(rules["pre_tts_max_chars"], 12500)
            self.assertEqual(rules["max_narration_minutes"], 42.0)

    def test_mini_story_long_narration_mode_accepts_twenty_thousand_chars(self):
        env = {
            "MINI_STORY_TARGET_VERY_LONG_MIN_CHARS": "20000",
            "MINI_STORY_TARGET_VERY_LONG_MAX_CHARS": "22000",
            "MINI_STORY_MAX_PRE_TTS_CHARS": "25000",
            "MINI_STORY_MAX_NARRATION_MINUTES": "90",
            "MINI_STORY_JOB_TIMEOUT_MINUTES": "240",
        }
        with patch.dict(os.environ, env):
            self.assertEqual(_custom_target_range("x" * 35691), (20000, 22000))
            rules = production_rules.mini_story_rules()
            self.assertEqual(rules["pre_tts_max_chars"], 25000)
            self.assertEqual(rules["max_narration_minutes"], 90.0)
            self.assertEqual(rules["job_timeout_minutes"], 240)

    def test_mini_story_long_form_is_disabled_by_default(self):
        # 長篇模式預設關閉：明確要求長篇時入口拒絕；一般模式不受影響。
        # 長篇程式碼與 env 覆寫能力保留（見上一個測試），只是不再能從入口開啟。
        self.assertFalse(production_rules.LONG_FORM_ENABLED)
        with patch.dict(os.environ, {"MINI_STORY_LONG_FORM_ENABLED": "true"}):
            with self.assertRaisesRegex(ValueError, "長篇模式已關閉"):
                production_rules.require_long_form_disabled()
        with patch.dict(os.environ, {"MINI_STORY_LONG_FORM_ENABLED": "false"}):
            rules = production_rules.mini_story_rules()
            self.assertEqual(rules["max_narration_minutes"], 36.5)

    def test_mini_story_rejects_inconsistent_ranges(self):
        with patch.dict(os.environ, {
            "MINI_STORY_TARGET_SMALL_SOURCE_MAX": "20000",
            "MINI_STORY_TARGET_MEDIUM_SOURCE_MAX": "10000",
        }):
            with self.assertRaisesRegex(ValueError, "分段門檻必須依序遞增"):
                production_rules.mini_story_rules()
        with patch.dict(os.environ, {
            "MINI_STORY_TARGET_LONG_MIN_CHARS": "10000",
            "MINI_STORY_TARGET_LONG_MAX_CHARS": "9000",
        }):
            with self.assertRaisesRegex(ValueError, "下限不可大於上限"):
                production_rules.mini_story_rules()

    def test_daily_rules_default_and_override(self):
        self.assertEqual(production_rules.daily_rules()["rss_freshness_hours"], 36)
        with patch.dict(os.environ, {
            "DAILY_RSS_MIN_ARTICLES": "4",
            "DAILY_RSS_MIN_PUBLISHERS": "2",
            "DAILY_RSS_MIN_BODY_CHARS": "90",
            "DAILY_RSS_FRESHNESS_HOURS": "48",
            "DAILY_RSS_CANDIDATE_LIMIT": "8",
            "DAILY_RSS_LEADING_SELECTION_COUNT": "3",
            "DAILY_RSS_MIN_SUBSTANTIVE_ARTICLES": "2",
        }):
            rules = production_rules.daily_rules()
            self.assertEqual(rules["rss_min_articles"], 4)
            self.assertEqual(rules["rss_min_publishers"], 2)
            self.assertEqual(rules["rss_min_body_chars"], 90)
            self.assertEqual(rules["rss_freshness_hours"], 48)
            self.assertEqual(rules["rss_min_substantive_articles"], 2)

    def test_invalid_daily_rule_relationship_fails_before_render(self):
        with patch.dict(os.environ, {
            "DAILY_RSS_CANDIDATE_LIMIT": "5",
            "DAILY_RSS_MIN_ARTICLES": "6",
        }):
            with self.assertRaisesRegex(ValueError, "最低新聞數不可大於候選新聞上限"):
                production_rules.daily_rules()

    def test_rendered_frame_blocking_thresholds_are_configurable(self):
        with patch.dict(os.environ, {
            "PRODUCTION_VISUAL_BLACK_MEAN_THRESHOLD": "3",
            "PRODUCTION_VISUAL_BLACK_STD_THRESHOLD": "3",
            "PRODUCTION_VISUAL_DUPLICATE_DIFFERENCE_THRESHOLD": "0.2",
            "PRODUCTION_VISUAL_STALL_RATIO_THRESHOLD": "0.95",
            "PRODUCTION_VISUAL_MAIN_STILL_WARNING_SECONDS": "35",
        }):
            rules = production_rules.visual_qa_rules()
            self.assertEqual(rules["black_mean_threshold"], 3.0)
            self.assertEqual(rules["stall_ratio_threshold"], 0.95)
            self.assertEqual(rules["main_still_run_warning_seconds"], 35.0)

    def test_frame_analyzer_uses_the_configured_black_frame_thresholds(self):
        from media.visual_qa import analyze_frame_samples
        dim_frame = bytes([4, 4, 4] * 4)
        with patch.dict(os.environ, {
            "PRODUCTION_VISUAL_BLACK_MEAN_THRESHOLD": "3",
            "PRODUCTION_VISUAL_BLACK_STD_THRESHOLD": "3",
        }):
            result = analyze_frame_samples(dim_frame, width=2, height=2)
        self.assertEqual(result["black_frame_count"], 0)

    def test_run_summary_shows_adjustable_and_locked_rules(self):
        daily = production_rules.render_summary("daily")
        mini = production_rules.render_summary("mini_story")
        self.assertIn("新聞新鮮度窗口", daily)
        self.assertIn("逐幕濃縮最高超出比例", mini)
        self.assertIn("FFprobe", mini)
        self.assertIn("不開放調低或關閉", mini)
        self.assertIn("主影片連續停格警告秒數", mini)


if __name__ == "__main__":
    unittest.main()
