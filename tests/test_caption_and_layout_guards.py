"""Cross-check the active caption and slide quality gates."""
import inspect
import unittest

from media import broadcast_subtitles, main_renderer, short_renderer, slide_capture, slide_renderer, story_capture
from media.subtitles import clean_caption_text, highlight_ass_keywords, split_caption_sentences, split_caption_by_pixel_width


class CaptionAndLayoutGuardTests(unittest.TestCase):
    def test_short_ass_highlighting_never_emits_literal_backslash_one(self):
        import re
        rendered = highlight_ass_keywords("1", re.compile(r"\b1\b"))
        self.assertEqual(
            rendered,
            r"{\b1\c&H0024BFFF&}1{\b0\c&H0000D7FF&}",
        )
        # Render and Upload Podcast（Daily Main / Daily Shorts）已移除不完整的關鍵字變色提醒。
        short_source = inspect.getsource(short_renderer.render_short_video)
        main_source = inspect.getsource(main_renderer.render_main_video)
        self.assertNotIn("highlight_ass_keywords(", short_source)
        self.assertNotIn("highlight_ass_keywords(", main_source)

    def test_numeric_highlight_expands_partial_decimal_matches_to_the_full_value(self):
        import re
        rendered = highlight_ass_keywords("價格：541.56 美元", re.compile(r"\b\d+\b"))
        self.assertEqual(
            rendered,
            "價格：" + r"{\b1\c&H0024BFFF&}541.56{\b0\c&H0000D7FF&}" + " 美元",
        )

    def test_highlighting_keeps_full_width_grouped_number_as_one_value(self):
        import re
        rendered = highlight_ass_keywords("數值 570，332 美元", re.compile(r"\b\d+\b"))
        self.assertEqual(
            rendered,
            "數值 " + r"{\b1\c&H0024BFFF&}570，332{\b0\c&H0000D7FF&}" + " 美元",
        )

    def test_daily_caption_dwell_bias_uses_real_pronunciation_length(self):
        source = inspect.getsource(main_renderer.render_main_video)
        self.assertIn("len(presentation.pronounce_for_tts(segment)) + 3.0", source)
        self.assertIn("exact ffprobe-measured TTS boundary", source)

    def test_daily_caption_keeps_full_width_colon_visible(self):
        import re
        from media_engine import punct_pat
        source = "價格：541.56，市場數據"
        self.assertEqual(clean_caption_text("價格：541.56"), "價格：541.56")
        self.assertEqual(
            split_caption_sentences(source),
            ["價格：541.56", "市場數據"],
        )
        self.assertEqual(
            re.sub(punct_pat, " ", "價格：541.56").strip(),
            "價格：541.56",
        )

    def test_numeric_grouping_commas_are_preserved_and_not_sentence_boundaries(self):
        import re
        from media_engine import punct_pat
        source = "數值 123 ，456，接著是 570，332 美元"
        self.assertEqual(clean_caption_text("123 ，456"), "123，456")
        self.assertEqual(split_caption_sentences(source), ["數值 123，456", "接著是 570，332 美元"])
        cleaned = re.sub(punct_pat, " ", clean_caption_text("123 ，456")).strip()
        self.assertEqual(cleaned, "123，456")

    def test_grouped_number_is_an_atomic_caption_wrap_token(self):
        class Measure:
            @staticmethod
            def textbbox(origin, value, font=None):
                return (0, 0, len(value) * 10, 10)
        lines = split_caption_by_pixel_width(Measure(), "價格 570，332 美元", None, 70)
        self.assertEqual(lines, ["價格", "570，332", "美元"])

    def test_numeric_group_comma_is_preserved_and_never_split_between_caption_lines(self):
        from PIL import Image, ImageDraw, ImageFont
        from media.subtitles import split_caption_by_pixel_width, split_short_subtitle_text

        source = "成交量達到570，332枚，市場持續關注"
        self.assertEqual(clean_caption_text("570，332"), "570，332")
        self.assertEqual(split_caption_sentences(source), ["成交量達到570，332枚", "市場持續關注"])
        short_lines = split_short_subtitle_text("成交量達到570 ， 332枚", max_width=8, shrink_limit=8)
        self.assertTrue(any("570，332" in line for line, _scale in short_lines))
        self.assertFalse(any(line.endswith("570，") or line.startswith("332") for line, _scale in short_lines))

        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 20)
        draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        lines = split_caption_by_pixel_width(draw, "數值570，332枚", font, 65)
        self.assertTrue(any("570，332" in line for line in lines))
        self.assertFalse(any(line.endswith("570，") or line.startswith("332") for line in lines))

    def test_short_subtitles_keep_grouped_numbers_in_one_chunk(self):
        from media.subtitles import split_short_subtitle_text
        chunks = split_short_subtitle_text("市場價格570，332美元持續上升", max_width=5, shrink_limit=5)
        self.assertTrue(any("570，332" in text for text, _scale in chunks))

    def test_daily_report_uses_pixel_width_wrapping_and_center_position(self):
        source = inspect.getsource(main_renderer.render_main_video)
        self.assertIn("split_caption_by_pixel_width", source)
        self.assertIn(r"\an2\pos(960,1062)", source)

    def test_broadcast_captions_use_pixel_width_and_explicit_center(self):
        source = inspect.getsource(broadcast_subtitles.write_broadcast_ass)
        self.assertIn("split_caption_by_pixel_width", source)
        self.assertIn(r"\\an2\\q2\\pos({MAIN_VIDEO_WIDTH // 2}", source)

    def test_host_avatar_defaults_to_lower_twenty_percent_safe_area(self):
        from media import avatar_compositor
        # 2026-12-22 日報：主持 214px 太小，放大 ~310px，底邊
        # 錨定不溢出、左右不遮中央字幕（host_layout 統一計算）。
        size, cat_x, dog_x, y = avatar_compositor.host_layout(1920, 1080)
        self.assertEqual((size, cat_x, dog_x, y), (310, 24, 1586, 762))
        self.assertLessEqual(y + size, 1080)
        self.assertLess(cat_x + size, 384)   # 字幕左緣約 384
        self.assertGreater(dog_x, 1536)      # 字幕右緣約 1536

    def test_daily_timeline_refreshes_elapsed_after_final_tts_segment(self):
        source = inspect.getsource(main_renderer.render_main_video)
        cursor_line = source.index("speech_end_t = narration_timeline.cursor")
        # 現行寫法：最後一句 TTS 後以 speech_total（全部段落總長）刷新
        # speech_elapsed；總長＝hook＋10 秒片頭＋口播＋片尾（Mo
        # 2026-12-16 開場順序：hook→重點→片頭→簡報）。
        refresh_line = source.index("speech_elapsed = speech_total", cursor_line)
        self.assertGreater(refresh_line, cursor_line)
        self.assertIn(
            "actual_video_duration = hook_dur + intro_dur + speech_elapsed + outro_pause + outro_duration",
            source,
        )

    def test_shorts_refuse_audio_or_subtitle_timeline_mismatch(self):
        source = inspect.getsource(short_renderer.render_short_video)
        self.assertIn("short_audio.wav", source)
        self.assertIn("split_caption_by_pixel_width", source)
        self.assertIn("short_caption_max_width = SHORT_VIDEO_WIDTH - 440", source)
        self.assertIn("Shorts audio timeline mismatch", source)
        self.assertIn("validate_caption_timeline(", source)
        self.assertIn("Daily Shorts TTS Sync", source)
        self.assertIn("tolerance=0.025", source)

    def test_all_rendered_subtitles_use_1_1x_current_size_and_pixel_guards(self):
        from media import avatar_compositor, tutorial_short
        scale_source = inspect.getsource(avatar_compositor._scale_ass_font_sizes)
        self.assertIn("factor=0.88", scale_source)
        short_source = inspect.getsource(short_renderer.render_short_video)
        self.assertIn("ImageFont.truetype(get_system_font_path(), 60)", short_source)
        self.assertIn("validate_caption_widths(", short_source)
        self.assertIn('_scale_ass_font_sizes("subs_short.ass", 0.88)', short_source)
        tutorial_source = inspect.getsource(tutorial_short.render_tutorial_short)
        self.assertIn("max_width=10, shrink_limit=10", tutorial_source)
        self.assertIn('_scale_ass_font_sizes("tutorial_short.ass", 0.88)', tutorial_source)

    def test_daily_main_story_capture_writes_the_checkpoint_audit_contract(self):
        capture_source = inspect.getsource(story_capture.render_slide_video)
        self.assertIn("if audit_path:", capture_source)
        self.assertIn('"slide_metadata"', capture_source)
        self.assertIn('"effective_layout"', capture_source)
        renderer_source = inspect.getsource(main_renderer.render_main_video)
        self.assertIn('audit_path="daily_slide_layout_audit.jsonl"', renderer_source)
        self.assertIn('with open("daily_slide_layout_audit.jsonl", "w"', renderer_source)

    def test_shorts_adaptive_fit_has_a_compact_overflow_fallback(self):
        source = inspect.getsource(short_renderer.render_short_video)
        self.assertIn('panel.style.setProperty("padding", "14px 16px", "important")', source)
        self.assertIn('copy.style.setProperty(', source)
        self.assertIn('"font-size"', source)
        self.assertIn('point.style.setProperty("line-height", "1.18", "important")', source)
        self.assertIn("min-height:520px !important", source)
        self.assertNotIn('setProperty("min-height", "0px", "important")', source)
        # 緊湊 fallback：top 11% + max-height 68% = 79%，仍在底部
        # 20% footer 之上；舊 20%/54% 期待過時。
        self.assertIn('panel.style.setProperty("top", "11%", "important")', source)
        self.assertIn('panel.style.setProperty("max-height", "68%", "important")', source)

    def test_thumbnail_text_width_reserves_avatar_exclusion_zone(self):
        import inspect
        from media import thumbnails
        source = inspect.getsource(thumbnails._draw_impact_thumb)
        self.assertIn("int(avatar_box[0]) - text_x", source)
        self.assertIn("stroke_width=stroke", source)

    def test_broll_decode_failure_falls_back_without_aborting_slide(self):
        source = inspect.getsource(slide_capture.capture_slide_video)
        self.assertIn("改用簡報背景繼續渲染", source)
        self.assertIn("video.remove()", source)
        self.assertIn("stage.classList.remove('has-broll')", source)

    def test_slide_fit_detects_clipping_inside_nested_content(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("item.scrollHeight > item.clientHeight + 1", source)
        self.assertIn("rect.bottom > frameBox.bottom - 12", source)
        self.assertIn("title.scrollHeight > title.clientHeight + 1", source)
    def test_slide_capture_records_geometry_and_fails_on_overflow(self):
        source = inspect.getsource(slide_capture.capture_slide_video)
        self.assertIn("daily_slide_layout_audit.jsonl", source)
        self.assertIn("refusing to render cropped slide text", source)
        self.assertIn("frame.style.setProperty('left', '5%'", source)
        self.assertIn("const fullBleedBroll", source)
        self.assertIn("frame.style.setProperty('top', '2%'", source)
        self.assertIn("frame.style.setProperty('height', '80%'", source)
        self.assertIn("frame.style.setProperty('max-height', '80%'", source)
        # Split visual compositions intentionally align their text to a column,
        # not to the viewport center; only the overall frame is center-checked.
        self.assertIn('layout_audit["frame_center_offset_px"] <= 3', source)
        self.assertNotIn('all(value <= 12 for value in layout_audit.get("active_center_offsets_px", []))', source)


    def test_broadcast_subtitle_cleanup_uses_shared_numeric_punctuation_rules(self):
        from media import broadcast_subtitles
        source = inspect.getsource(broadcast_subtitles.write_broadcast_ass)
        self.assertIn("clean_caption_text(piece)", source)
        self.assertNotIn("re.sub(punct_pat", source)

if __name__ == "__main__":
    unittest.main()
