"""P0 回歸測試：Shorts 安全區、開頭 Hook 卡、封面可讀性。"""
import contextlib
import inspect
import io
import os
import tempfile
import unittest
from unittest import mock

from PIL import Image, ImageDraw, ImageFont

from media import short_renderer
from media.branding import (
    HOOK_CARD_SECONDS,
    build_intro_animation_filter,
    create_hook_card_frame,
    hook_card_title,
    render_intro_with_hook_card,
)
from media.production_core import ProductionCore
from media.short_strategy import (
    SHORT_MAX_BEATS,
    SHORT_MAX_BEAT_CHARS,
    SHORT_MIN_BEAT_FONT_PX,
    build_short_beats,
    shorten_short_beat_text,
    trim_short_beats,
)
from media.thumbnails import (
    _daily_thumb_hook,
    _draw_impact_thumb,
    build_daily_thumb_bottom_stats,
    mobile_thumb_preview,
)

DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


class ShortsSafeAreaTests(unittest.TestCase):
    def test_beats_are_capped_at_three_points(self):
        beats = build_short_beats(
            "市場出現反常訊號", "資金流向與價格背離",
            "鏈上數據顯示交易所流入增加", "完整解析請看長片",
            total_duration=60,
        )
        self.assertEqual(SHORT_MAX_BEATS, 3)
        self.assertEqual([item["role"] for item in beats],
                         ["hook", "conflict", "call_to_action"])
        self.assertLessEqual(len(beats), 3)

    def test_beat_text_is_truncated_to_display_budget(self):
        long_text = "比特幣現價四萬六千八百五十五美元，九十日均線八萬七千三百九十六美元，回撤四成六，市場情緒全面轉弱"
        shortened = shorten_short_beat_text(long_text)
        self.assertLessEqual(len(shortened), SHORT_MAX_BEAT_CHARS)
        self.assertNotEqual(shortened, long_text)
        beats = build_short_beats(long_text, "矛盾", "背景", "看正片", total_duration=60)
        self.assertTrue(all(len(item["text"]) <= SHORT_MAX_BEAT_CHARS for item in beats))

    def test_trim_short_beats_drops_context_first(self):
        beats = [
            {"role": "hook", "text": "鉤子"},
            {"role": "conflict", "text": "矛盾"},
            {"role": "context", "text": "背景"},
            {"role": "call_to_action", "text": "看正片"},
        ]
        self.assertEqual(
            [item["role"] for item in trim_short_beats(beats)],
            ["hook", "conflict", "call_to_action"],
        )

    def test_short_layout_keeps_28px_floor_and_truncates_copy_instead(self):
        source = inspect.getsource(short_renderer.render_short_video)
        self.assertEqual(SHORT_MIN_BEAT_FONT_PX, 28)
        self.assertIn("Math.max(28, size - 1)", source)
        self.assertIn('copy.textContent = text.slice(0, -2) + "…"', source)
        self.assertIn("fitMarginPx", source)
        self.assertIn('pointsEl.style.setProperty("min-height", "180px", "important")', source)
        self.assertNotIn("|| 18, 18", source)

    def test_optional_shorts_failure_is_a_loud_error_not_a_silent_skip(self):
        core = ProductionCore("daily")
        buffer = io.StringIO()
        status = {}
        with contextlib.redirect_stdout(buffer):
            result = core.render_optional_output(
                lambda: (_ for _ in ()).throw(RuntimeError("short render failed")),
                "short.mp4", "Daily Shorts",
                on_status=lambda payload: status.update(payload),
            )
        self.assertIsNone(result)
        self.assertEqual(status["status"], "failed")
        self.assertIn("::error::", buffer.getvalue())
        self.assertIn("不可視為完整成功", buffer.getvalue())


class HookCardTests(unittest.TestCase):
    def test_hook_card_title_takes_the_first_complete_clause(self):
        self.assertEqual(hook_card_title("FNG 5 極度恐慌，BTC 近 30 日現貨走勢轉弱"), "FNG 5 極度恐慌")
        self.assertEqual(hook_card_title(""), "今日加密貨幣市場深度解析")
        self.assertLessEqual(len(hook_card_title("量子電腦逼近，BTC 抗量子準備好了嗎？")), 14)

    def test_hook_card_frame_keeps_title_and_hosts_big(self):
        if not os.path.isfile(DEJAVU):
            self.skipTest("DejaVu test font unavailable")
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "hook.png")
            _, audit = create_hook_card_frame(
                1920, 1080, lambda: DEJAVU,
                title="FNG 5 極度恐慌", stat_line="BTC $46,855（-2.05%）・恐慌貪婪 5",
                output_path=output,
            )
            self.assertTrue(os.path.isfile(output))
            self.assertGreaterEqual(audit["title_font_size"], 130)
            self.assertGreaterEqual(audit["title_height_ratio"], 0.12)
            self.assertGreater(audit["avatar_group_width_ratio"], 1 / 3)

    def test_intro_animation_box_is_wider_than_one_third_of_the_frame(self):
        _, geometry = build_intro_animation_filter(
            1920, 1080, 15, 24, 120, box_width_ratio=0.40, box_height_ratio=0.62,
        )
        self.assertGreater(geometry["box"] / 1920, 1 / 3)
        _, default_geometry = build_intro_animation_filter(1920, 1080, 15, 24, 120)
        self.assertEqual(default_geometry["box"], 594)

    def test_intro_lead_in_is_three_seconds_of_hook_then_brand_animation(self):
        if not os.path.isfile(DEJAVU):
            self.skipTest("DejaVu test font unavailable")
        with tempfile.TemporaryDirectory() as directory:
            previous = os.getcwd()
            os.chdir(directory)
            try:
                calls = []
                with mock.patch("media.branding.subprocess.run") as run:
                    run.return_value = mock.Mock(returncode=0)
                    path, audit = render_intro_with_hook_card(
                        width=1920, height=1080, get_system_font_path=lambda: DEJAVU,
                        hook_title="FNG 5 極度恐慌", stat_line="BTC $46,855",
                        intro_input_args=["-loop", "1", "-i", "intro_frame.png", "-i", "info.mp4"],
                        intro_filter="[0:v]format=yuv420p[output]",
                        duration=15.0, fps=24, crf="18", preset="medium",
                    )
                    calls = [call.args[0] for call in run.call_args_list]
                self.assertEqual(path, "intro.mp4")
                self.assertEqual(audit["duration_seconds"], HOOK_CARD_SECONDS)
                self.assertTrue(any(
                    isinstance(args, list) and "-t" in args and "3.000" in args
                    for args in calls
                ))
                self.assertTrue(any(
                    isinstance(args, list) and "concat" in args for args in calls
                ))
            finally:
                os.chdir(previous)

    def test_daily_intro_uses_hook_card_lead_in(self):
        from pathlib import Path

        source = Path("media/main_renderer.py").read_text(encoding="utf-8")
        self.assertIn("render_intro_with_hook_card(", source)
        self.assertIn("hook_card_title(intro_topic)", source)
        self.assertIn("box_width_ratio=0.40, box_height_ratio=0.62", source)

    def test_mini_story_intro_uses_hook_card_before_brand_animation(self):
        from pathlib import Path

        source = Path("build_minimal_story.py").read_text(encoding="utf-8")
        self.assertIn("render_intro_with_hook_card(", source)
        # Hook title comes from the FIRST CONTENT slide headline, not the
        # title page (pages[0] is the topic page, so its big is the topic
        # title); the viewer learns the topic in the first 3 seconds; the
        # brand card itself is untouched and total intro length is unchanged.
        self.assertIn('hook_title=hook_title', source)
        self.assertIn("hook_title = _mini_story_hook_title(pages, topic_title)", source)
        self.assertIn("duration=intro_animation_duration", source)

    def test_mini_story_hook_title_uses_first_content_slide_not_title_page(self):
        from build_minimal_story import _mini_story_hook_title

        topic = "MVRV 估值溫度計：市值除以實現市值，到底在量什麼？"
        pages = [
            {"big": topic},
            {"big": "先分清楚：MVRV 是溫度計，不是水晶球"},
            {"big": "2個市值，差在哪裡？"},
        ]
        self.assertEqual(
            _mini_story_hook_title(pages, topic),
            "先分清楚：MVRV 是溫度計，不是水晶球",
        )
        self.assertEqual(_mini_story_hook_title([{"big": topic}], topic), topic)
        self.assertEqual(_mini_story_hook_title([], topic), topic)

    def test_mini_story_hook_card_renders_the_mvrv_opening_line(self):
        if not os.path.isfile(DEJAVU):
            self.skipTest("DejaVu test font unavailable")
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "hook.png")
            _, audit = create_hook_card_frame(
                1920, 1080, lambda: DEJAVU,
                title="先分清楚：MVRV 是溫度計，不是水晶球",
                stat_line="MVRV 估值溫度計：市值除以實現市值，到底在量什麼？",
                output_path=output,
            )
            self.assertTrue(os.path.isfile(output))
            self.assertEqual(audit["title"], "先分清楚：MVRV 是溫度計，不是水晶球")
            self.assertGreaterEqual(audit["title_font_size"], 130)


class ThumbnailReadabilityTests(unittest.TestCase):
    def test_long_fragment_hook_falls_back_to_a_complete_data_sentence(self):
        title = _daily_thumb_hook(
            {"fng_num": 5, "btc_pct": -2.05},
            {"editorial_lead": "在極度恐慌FNG 5與近30日現貨ETF流出"},
        )
        self.assertEqual(title, "極度恐慌FNG5BTC下跌")
        self.assertNotIn("近30日現貨", title)

    def test_hook_prefers_a_complete_clause_over_a_truncated_headline(self):
        title = _daily_thumb_hook(
            {"fng_num": 18, "btc_pct": -4.2},
            {"editorial_lead": "量子電腦逼近，BTC 抗量子準備好了嗎？"},
        )
        self.assertEqual(title, "BTC抗量子準備好了嗎")

    def test_bottom_stats_keep_one_prominent_badge_only(self):
        stats = build_daily_thumb_bottom_stats("$46,855", "-2.05%", 5)
        self.assertEqual(len(stats), 3)
        self.assertEqual(stats[0], ("BTC $46,855", "#0f766e", True))
        self.assertEqual(stats[1][0], "24H -2.05%")
        self.assertEqual(stats[2][0], "恐慌貪婪 5")
        self.assertEqual(sum(1 for item in stats if item[2]), 1)

    def test_thumbnail_bottom_bar_replaces_the_right_badge_column(self):
        if not os.path.isfile(DEJAVU):
            self.skipTest("DejaVu test font unavailable")
        image = Image.new("RGB", (1920, 1080), "#070b14")
        _draw_impact_thumb(
            image, "FNG 5 極度恐慌", [],
            (1280, 80, 560, 560) if os.path.exists("avatar.png") else None,
            lambda: DEJAVU,
            bottom_stats=build_daily_thumb_bottom_stats("$46,855", "-2.05%", 5),
        )
        self.assertEqual(image.size, (1920, 1080))
        # 底部橫條確實畫出來了；右側徽章欄（頭像下方）維持底色，沒有徽章疊上去。
        self.assertEqual(image.getpixel((1700, 1000)), (15, 23, 42))
        self.assertEqual(image.getpixel((1500, 700)), (7, 11, 20))

    def test_mobile_thumbnail_preview_is_360px_wide(self):
        image = Image.new("RGB", (1920, 1080), "#070b14")
        preview = mobile_thumb_preview(image)
        self.assertEqual(preview.size, (360, 202))


class IntroTitleWrapTests(unittest.TestCase):
    def test_long_intro_title_wraps_instead_of_overflowing(self):
        from media.branding import _wrap_title_lines

        if not os.path.isfile(DEJAVU):
            self.skipTest("DejaVu test font unavailable")
        image = Image.new("RGB", (1920, 1080), "#000000")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(DEJAVU, 130)
        lines = _wrap_title_lines(
            draw, "FNG 5 EXTREME FEAR BITCOIN THIRTY DAY", font, 1860,
        )
        self.assertGreater(len(lines), 1)
        self.assertEqual("".join(lines), "FNG 5 EXTREME FEAR BITCOIN THIRTY DAY")


if __name__ == "__main__":
    unittest.main()
