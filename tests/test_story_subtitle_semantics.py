"""Mini Story subtitle semantic-boundary regression tests."""

import os
import tempfile
import unittest
from unittest.mock import patch

from media.story_subtitles import build_ass, clean_subtitle_text


class PresentationStub:
    @staticmethod
    def sanitize_text(value):
        return value

    @staticmethod
    def strip_bracket_tags(value):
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
    def test_cleanup_preserves_sentence_punctuation(self):
        text = "BTC 價格 1.25 美元，跌幅 27.53%！"
        self.assertEqual(clean_subtitle_text(text, PresentationStub), text)

    def test_one_tts_phrase_remains_one_timed_caption_with_visual_line_breaks(self):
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
        self.assertEqual(len(dialogue_lines), 1)
        self.assertIn(r"\N", dialogue_lines[0])
        self.assertIn(spoken, dialogue_lines[0].replace(r"\N", ""))
        self.assertIn("0:00:01.00,0:00:04.00", dialogue_lines[0])
        self.assertIn(r"\\pos(960,1062)", dialogue_lines[0])


if __name__ == "__main__":
    unittest.main()
