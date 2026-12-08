import tempfile
import unittest
from pathlib import Path

from scripts.visual_quality_2 import inspect_ass, export_review_frames


def _ass(events, *, width=1920, height=1080):
    return (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        + "\n".join(events)
    )


class VisualQuality2Tests(unittest.TestCase):
    def test_accepts_single_caption_inside_lower_safe_zone(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "captions.ass"
            path.write_text(_ass([
                r"Dialogue: 0,0:00:01.00,0:00:02.00,Main,,0,0,0,,{\an2\pos(960,1026)}測試字幕"
            ]), encoding="utf-8")
            result = inspect_ass(path)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["event_count"], 1)

    def test_rejects_overlapping_caption_events(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "captions.ass"
            path.write_text(_ass([
                r"Dialogue: 0,0:00:01.00,0:00:02.00,Main,,0,0,0,,{\pos(960,1026)}第一行",
                r"Dialogue: 0,0:00:01.50,0:00:02.50,Main,,0,0,0,,{\pos(960,1026)}第二行",
            ]), encoding="utf-8")
            result = inspect_ass(path)
        self.assertEqual(result["status"], "failed")
        self.assertIn("overlapping_subtitle_events", {item["code"] for item in result["errors"]})

    def test_rejects_subtitle_anchor_outside_safe_area(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "captions.ass"
            path.write_text(_ass([
                r"Dialogue: 0,0:00:01.00,0:00:02.00,Main,,0,0,0,,{\pos(10,1075)}裁切字幕"
            ]), encoding="utf-8")
            result = inspect_ass(path)
        self.assertEqual(result["status"], "failed")
        codes = {item["code"] for item in result["errors"]}
        self.assertIn("subtitle_x_outside_safe_area", codes)
        self.assertIn("subtitle_y_outside_safe_area", codes)


if __name__ == "__main__":
    unittest.main()
