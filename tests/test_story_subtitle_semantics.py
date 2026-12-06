"""Mini Story subtitle semantic-boundary regression tests."""

import os
import re
import tempfile
import unittest
from unittest.mock import patch

from media.story_subtitles import build_ass, clean_subtitle_text
from media.subtitles import allocate_single_line_caption_events


class PresentationStub:
    @staticmethod
    def sanitize_text(value):
        return value

    @staticmethod
    def strip_bracket_tags(value):
        return value

    @staticmethod
    def pronounce_for_tts(value):
        return value


class MediaEngineStub:
    @staticmethod
    def get_system_font_path():
        return "stub-font.ttf"


class FontStub:
    @staticmethod
    def getlength(value):
        return len(value) * 10


class StorySubtitleSemanticTests(unittest.TestCase):
    def test_shared_allocator_creates_contiguous_non_overlapping_single_line_events(self):
        events = allocate_single_line_caption_events(
            ["第一行", "第二行", "第三行"],
            2.0,
            8.0,
            weight_fn=len,
        )
        self.assertEqual([item[0] for item in events], ["第一行", "第二行", "第三行"])
        self.assertEqual(events[0][1], 2.0)
        self.assertEqual(events[-1][2], 8.0)
        for previous, current in zip(events, events[1:]):
            self.assertEqual(previous[2], current[1])
            self.assertLessEqual(previous[2], current[1])
        self.assertTrue(all("\\n" not in item[0] and "\\r" not in item[0] for item in events))

    def test_cleanup_removes_punctuation_but_preserves_numeric_decimals(self):
        text = "BTC 價格 1.25 美元，跌幅 27.53%！"
        self.assertEqual(
            clean_subtitle_text(text, PresentationStub),
            "BTC 價格 1.25 美元 跌幅 27.53%",
        )

    def test_long_tts_phrase_is_sequential_single_line_captions(self):
        spoken = "這是一段完整的口播句子，後面還有補充說明。"
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "story.ass")
            with patch("media.story_subtitles.ImageFont.truetype", return_value=FontStub()):
                build_ass(
                    [(1.0, 4.0, spoken)],
                    output,
                    main_width=1920,
                    main_height=1080,
                    media_engine=MediaEngineStub,
                    presentation=PresentationStub,
                    font_size=54,
                    max_width=100,
                )
            with open(output, encoding="utf-8") as handle:
                ass = handle.read()

        dialogue_lines = [line for line in ass.splitlines() if line.startswith("Dialogue:")]
        self.assertGreater(len(dialogue_lines), 1)
        self.assertNotIn(r"\N", ass)
        self.assertIn("WrapStyle: 2", ass)
        self.assertTrue(all(r"\q2" in line for line in dialogue_lines))
        parsed = []
        for line in dialogue_lines:
            fields = line.split(",", 9)
            parsed.append((fields[1], fields[2]))
        self.assertEqual(parsed[0][0], "0:00:01.00")
        self.assertEqual(parsed[-1][1], "0:00:04.00")
        for previous, current in zip(parsed, parsed[1:]):
            self.assertEqual(previous[1], current[0])
        visible_text = "".join(re.sub(r"^\{.*?\}", "", line.split(",", 9)[9]) for line in dialogue_lines)
        self.assertEqual(visible_text.replace(" ", ""), "這是一段完整的口播句子後面還有補充說明")


    def test_numeric_grouping_comma_remains_one_story_subtitle_token(self):
        spoken = "數值 570 ，332 代表同一組數值，後面繼續說明。"
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "grouped-number.ass")
            with patch("media.story_subtitles.ImageFont.truetype", return_value=FontStub()):
                build_ass(
                    [(1.0, 4.0, spoken)],
                    output,
                    main_width=1920,
                    main_height=1080,
                    media_engine=MediaEngineStub,
                    presentation=PresentationStub,
                    font_size=54,
                    max_width=60,
                )
            with open(output, encoding="utf-8") as handle:
                ass = handle.read()
        visible_text = "".join(
            re.sub(r"^\{.*?\}", "", line.split(",", 9)[9])
            for line in ass.splitlines() if line.startswith("Dialogue:")
        )
        self.assertIn("570，332", visible_text)
        self.assertNotIn("570，", visible_text.replace("570，332", ""))

if __name__ == "__main__":
    unittest.main()
