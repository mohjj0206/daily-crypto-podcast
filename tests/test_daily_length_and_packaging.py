"""第 1、2 項測試：每日晨報淡日閘門＋浮動長度、包裝先行＋包裝 QA、品牌統一。

頻道精神（2026-12-11 更正版）：內容、數據、判斷、來源必須專業、準確、
有根據；表達可以有趣生動，但專業度不能打折，標題不得用誇大承諾誤導。
"""

import io
import json
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from PIL import Image

import script_writer
from script_writer import (
    BRAND_NAME,
    DAILY_SERIES_SUBTITLE,
    build_packaging_check,
    check_title_content_consistency,
    check_title_overpromise,
    compute_daily_length_targets,
    count_substantive_news,
    daily_episode_should_publish,
    generate_title_candidates,
    select_packaging_title,
)
from media.thumbnails import (
    BRAND_NAME as THUMB_BRAND_NAME,
    _draw_impact_thumb,
    mobile_thumb_preview,
    truncate_thumb_main_title,
    validate_thumb_mobile_readability,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def _entry(text_chars):
    return {"title": "測試新聞", "summary": "新" * text_chars, "full_text": ""}


class DailyLengthTargetTests(unittest.TestCase):
    def test_rich_day_keeps_5500_to_6500_chars_and_10_slides(self):
        targets = compute_daily_length_targets(6)
        self.assertEqual(targets["tier"], "rich")
        self.assertEqual((targets["min_chars"], targets["max_chars"]), (5500, 6500))
        self.assertEqual((targets["min_slides"], targets["max_slides"]), (10, 10))
        self.assertFalse(targets["short_version"])

    def test_rich_day_boundary_above_six(self):
        self.assertEqual(compute_daily_length_targets(9)["tier"], "rich")

    def test_standard_day_3500_to_4500_chars_and_6_to_8_slides(self):
        for count in (3, 4, 5):
            targets = compute_daily_length_targets(count)
            self.assertEqual(targets["tier"], "standard")
            self.assertEqual((targets["min_chars"], targets["max_chars"]), (3500, 4500))
            self.assertEqual((targets["min_slides"], targets["max_slides"]), (6, 8))
            self.assertFalse(targets["short_version"])

    def test_light_day_2000_to_3000_chars_4_to_5_slides_short_version(self):
        for count in (0, 1, 2):
            targets = compute_daily_length_targets(count)
            self.assertEqual(targets["tier"], "light")
            self.assertEqual((targets["min_chars"], targets["max_chars"]), (2000, 3000))
            self.assertEqual((targets["min_slides"], targets["max_slides"]), (4, 5))
            self.assertTrue(targets["short_version"])
            self.assertIn("8–12", targets["duration_label"])

    def test_substantive_news_counts_only_entries_with_enough_text(self):
        entries = [
            (None, _entry(200)),
            (None, {"title": "短訊", "summary": "太短", "full_text": ""}),
            {"title": "正文稿", "summary": "", "full_text": "內" * 150},
        ]
        self.assertEqual(count_substantive_news(entries), 2)


class DailyPublishGateTests(unittest.TestCase):
    def test_light_day_below_two_substantive_news_is_preview_only(self):
        for count in (0, 1):
            decision = daily_episode_should_publish(count)
            self.assertFalse(decision["should_publish"])
            self.assertEqual(decision["publish_recommendation"], "preview_only")
            self.assertIn("只存預覽不發布", decision["reason"])

    def test_two_or_more_substantive_news_publish(self):
        for count in (2, 5, 8):
            decision = daily_episode_should_publish(count)
            self.assertTrue(decision["should_publish"])
            self.assertEqual(decision["publish_recommendation"], "publish")


class PackagingTitleTests(unittest.TestCase):
    def test_title_over_50_chars_is_excluded(self):
        long_title = "比特幣" * 20  # 60 字
        self.assertGreater(len(long_title), 50)
        selected = select_packaging_title([
            {"title": long_title, "hook": long_title[:10]},
            {"title": "恐慌中誰在買", "hook": "恐慌中誰在買"},
        ])
        self.assertEqual(selected["title"], "恐慌中誰在買")
        self.assertTrue(selected["qualified"])

    def test_hook_leading_candidate_is_preferred_over_shorter_plain_one(self):
        selected = select_packaging_title([
            {"title": "市場觀察：本週重點一次看", "hook": "本週重點"},
            {"title": "恐慌中誰在買？", "hook": "恐慌中誰在買？"},
        ])
        self.assertEqual(selected["title"], "恐慌中誰在買？")
        self.assertEqual(selected["selection_reason"], "hook_leading_qualified")

    def test_no_qualified_candidate_falls_back_to_shortest_with_warning(self):
        long_title = "比特幣" * 20
        with io.StringIO() as buffer, redirect_stdout(buffer):
            selected = select_packaging_title([
                {"title": long_title, "hook": ""},
                {"title": "比特幣必定創新高，現在不買就來不及了", "hook": "比特幣必定創新高"},
            ])
            output = buffer.getvalue()
        self.assertEqual(selected["title"], "比特幣必定創新高，現在不買就來不及了")
        self.assertFalse(selected["qualified"])
        self.assertTrue(selected["warnings"])
        self.assertIn("警告", output)

    def test_overpromising_candidate_is_excluded(self):
        selected = select_packaging_title([
            {"title": "比特幣必定創新高", "hook": "比特幣必定創新高"},
            {"title": "恐慌中誰在買", "hook": "恐慌中誰在買"},
        ])
        self.assertEqual(selected["title"], "恐慌中誰在買")

    def test_generate_title_candidates_parses_three_gemini_candidates(self):
        payload = {"candidates": [
            {"title": "恐慌中誰在買？", "hook": "恐慌中誰在買？"},
            {"title": "ETF資金轉向了嗎？", "hook": "ETF資金轉向了嗎？"},
            {"title": "鏈上數據說了什麼？", "hook": "鏈上數據說了什麼？"},
        ]}
        with mock.patch.object(
            script_writer, "call_gemini", return_value=json.dumps(payload, ensure_ascii=False)
        ):
            candidates = generate_title_candidates(
                {"title": "原標題", "editorial_lead": "主軸", "core_conflict": "矛盾"}
            )
        self.assertEqual(len(candidates), 3)
        self.assertEqual(candidates[0]["title"], "恐慌中誰在買？")

    def test_generate_title_candidates_falls_back_without_api(self):
        candidates = generate_title_candidates(
            {"title": "原標題", "opening_hook": "開場鉤子"}, use_api=False
        )
        self.assertEqual(candidates, [{"title": "原標題", "hook": "開場鉤子"}])

    def test_brand_prefix_is_unified(self):
        self.assertEqual(BRAND_NAME, "幣看深潛")
        self.assertEqual(THUMB_BRAND_NAME, "幣看深潛")
        self.assertEqual(DAILY_SERIES_SUBTITLE, "幣看深潛｜每日晨報")
        source = (REPO_ROOT / "script_writer.py").read_text(encoding="utf-8")
        self.assertIn("【{BRAND_NAME}】{ai_title}", source)
        self.assertNotIn("【幣看趨勢】", source)


class TitleConsistencyTests(unittest.TestCase):
    def test_keyword_in_opening_30s_passes(self):
        script = "男：[analytical][SLIDE_1]比特幣暴跌，ETF資金流出擴大，市場情緒轉弱。女：數據顯示..."
        check = check_title_content_consistency("比特幣暴跌，ETF資金流出", script)
        self.assertTrue(check["ok"])
        self.assertFalse(check["publish_blocked"])

    def test_keyword_missing_from_opening_30s_blocks_publish(self):
        script = "男：[analytical][SLIDE_1]比特幣暴跌，ETF資金流出擴大，市場情緒轉弱。"
        check = check_title_content_consistency("量子電腦威脅比特幣安全", script)
        self.assertFalse(check["ok"])
        self.assertTrue(check["publish_blocked"])
        self.assertIn("量子電腦威脅", check["missing_keywords"])

    def test_overpromise_title_is_flagged(self):
        check = check_title_overpromise("比特幣必定創新高")
        self.assertFalse(check["ok"])
        self.assertIn("必定創新高", check["flagged_phrases"])
        self.assertTrue(check_title_overpromise("恐慌中誰在買")["ok"])

    def test_packaging_check_blocks_on_missing_keyword_or_overpromise(self):
        script = "男：[analytical][SLIDE_1]比特幣暴跌，ETF資金流出擴大。"
        blocked = build_packaging_check("量子電腦威脅比特幣安全", script)
        self.assertTrue(blocked["publish_blocked"])
        self.assertTrue(blocked["block_reasons"])
        overpromised = build_packaging_check(
            "比特幣必定創新高，ETF資金流出擴大", script
        )
        self.assertTrue(overpromised["publish_blocked"])
        self.assertTrue(any("必定創新高" in reason for reason in overpromised["block_reasons"]))
        banter = ("\n男：汪，熟客先退卡？\n女：喵，退卡還說下次一定。[[鬥嘴]]"
                  "\n男：汪，下次一定最貴？\n女：喵，貴在真的有下次。[[鬥嘴]]"
                  "\n女：喵，市場在放假？\n男：汪，清算可沒放假。[[鬥嘴]]"
                  "\n男：獎金未發帳單先到。[[冷笑話]]")
        clean = build_packaging_check("比特幣暴跌，ETF資金流出",
            script + banter)
        self.assertFalse(clean["publish_blocked"])


class ThumbnailPackagingTests(unittest.TestCase):
    def test_thumb_main_title_over_5_chars_is_truncated_and_logged(self):
        with io.StringIO() as buffer, redirect_stdout(buffer):
            truncated, was_truncated = truncate_thumb_main_title("比特幣暴跌了")
            output = buffer.getvalue()
        self.assertEqual(truncated, "比特幣暴跌")
        self.assertTrue(was_truncated)
        self.assertIn("超過 5 字上限", output)

    def test_thumb_main_title_within_5_chars_is_unchanged(self):
        truncated, was_truncated = truncate_thumb_main_title("比特幣暴跌")
        self.assertEqual(truncated, "比特幣暴跌")
        self.assertFalse(was_truncated)

    def test_mobile_readability_check_passes_for_short_hook(self):
        image = Image.new("RGB", (1280, 720), "#070b14")
        result = validate_thumb_mobile_readability(image, "比特幣暴跌")
        self.assertTrue(result["ok"])
        self.assertEqual(result["preview_width"], 360)
        self.assertEqual(result["hook_chars"], 5)
        self.assertEqual(result["reasons"], [])

    def test_mobile_readability_check_fails_for_long_hook_with_reason(self):
        # 2026-12-13：舊的「主標 ≤5 字」規則已廢除，改為像素級檢查。
        # 6 字標題塞得進兩行就通過；只有真正塞不進兩行的超長標題才失敗。
        image = Image.new("RGB", (1280, 720), "#070b14")
        short = validate_thumb_mobile_readability(image, "比特幣暴跌了")
        self.assertTrue(short["ok"])
        self.assertEqual(short["hook_chars"], 6)
        long_hook = "比特幣ETF終結六週流出上週淨流入五點七零九億美元創下今年以來最大單週淨流入紀錄"
        result = validate_thumb_mobile_readability(image, long_hook)
        self.assertFalse(result["ok"])
        self.assertEqual(result["hook_chars"], len(long_hook))
        self.assertTrue(any("兩行" in reason for reason in result["reasons"]))

    def test_draw_impact_thumb_keeps_full_hook_instead_of_truncating(self):
        # 2026-12-13：縮圖主標不再截斷成 5 字，改用字數自適應字體＋最多兩行
        # 畫出完整標題。9 字標題應完整畫出、360px 預覽可讀，不再印「超過 5 字上限」。
        if not os.path.isfile(DEJAVU):
            self.skipTest("DejaVu test font unavailable")
        image = Image.new("RGB", (1920, 1080), "#070b14")
        hook = "比特幣暴跌了怎麼辦"
        _draw_impact_thumb(
            image, hook, [], None, lambda: DEJAVU,
        )
        self.assertEqual(image.size, (1920, 1080))
        result = validate_thumb_mobile_readability(image, hook)
        self.assertTrue(result["ok"], f"完整標題應可讀：{result}")
        preview = mobile_thumb_preview(image)
        self.assertEqual(preview.size, (360, 202))


class RenderWorkflowTests(unittest.TestCase):
    def test_daily_render_has_no_github_schedule_claude_dispatches(self):
        text = (REPO_ROOT / ".github" / "workflows" / "render.yml").read_text(
            encoding="utf-8"
        )
        # Mo 2026-12-16 取消 GitHub 自動排程：日報渲染改由 Muse 排程
        # 決定時間並以 workflow_dispatch 觸發，workflow 本身不得再掛
        # schedule/cron（舊的 UTC 週日～週四 21:00 cron 已移除）。
        self.assertNotIn("- cron:", text)
        self.assertNotIn("schedule:", text)
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("無 GitHub schedule", text)

    def test_saturday_special_topic_schedule_is_untouched(self):
        text = (REPO_ROOT / ".github" / "workflows" / "special_topic.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("- cron: '0 1 * * 6'", text)


if __name__ == "__main__":
    unittest.main()

