import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from media.revideo_visual_audit import audit_revideo_pixels


TSV = """level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext
5\t1\t1\t1\t1\t1\t120\t100\t240\t42\t96.5\t穩定幣
5\t1\t1\t1\t1\t2\t380\t100\t160\t40\t94.0\t公鏈
"""


class RevideoPixelAuditTests(unittest.TestCase):
    def test_native_slide_uses_actual_ocr_bounds(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "scene.mp4"
            video.write_bytes(b"test-video")
            calls = []

            def fake_run(command, **kwargs):
                calls.append(command)
                if command[0] == "ffmpeg":
                    frame = Path(command[command.index("-i") + 1])
                    # ffmpeg's output path is the final argument
                    Path(command[-1]).write_bytes(b"frame")
                    return subprocess.CompletedProcess(command, 0, "", "")
                if command[0] == "tesseract":
                    return subprocess.CompletedProcess(command, 0, TSV, "")
                raise AssertionError(command)

            with patch("media.revideo_visual_audit.subprocess.run", side_effect=fake_run):
                result = audit_revideo_pixels(str(video), 2.0, media_role="native")

            self.assertTrue(result["available"])
            self.assertTrue(result["passed"])
            self.assertEqual(result["ocr_word_count"], 6)
            self.assertEqual([item["text"] for item in result["ocr_text_items"][:2]], ["穩定幣", "公鏈"])
            self.assertEqual(result["ocr_text_items"][0]["bbox"]["height"], 42)
            self.assertEqual(result["text_bbox"]["left"], 120)
            self.assertEqual(result["text_bbox"]["right"], 540)
            self.assertEqual(result["minimum_glyph_height_px_estimate"], 40)
            self.assertEqual(result["sample_timestamp_seconds"], 1.0)
            self.assertEqual(len(calls), 6)

    def test_native_slide_fails_when_ocr_finds_no_text(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "scene.mp4"
            video.write_bytes(b"test-video")

            def fake_run(command, **kwargs):
                if command[0] == "ffmpeg":
                    Path(command[-1]).write_bytes(b"frame")
                    return subprocess.CompletedProcess(command, 0, "", "")
                return subprocess.CompletedProcess(command, 0, TSV.splitlines()[0] + "\n", "")

            with patch("media.revideo_visual_audit.subprocess.run", side_effect=fake_run):
                result = audit_revideo_pixels(str(video), 2.0, media_role="native")

            self.assertFalse(result["passed"])
            self.assertIn("native_slide_text_not_detected", result["warnings"])

    def test_low_confidence_single_character_at_edge_does_not_fail_layout(self):
        noisy_tsv = TSV + "5\t1\t1\t1\t1\t3\t0\t0\t5\t8\t28.0\t家\n"
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "scene.mp4"
            video.write_bytes(b"test-video")

            def fake_run(command, **kwargs):
                if command[0] == "ffmpeg":
                    Path(command[-1]).write_bytes(b"frame")
                    return subprocess.CompletedProcess(command, 0, "", "")
                return subprocess.CompletedProcess(command, 0, noisy_tsv, "")

            with patch("media.revideo_visual_audit.subprocess.run", side_effect=fake_run):
                result = audit_revideo_pixels(str(video), 2.0, media_role="native")

        self.assertTrue(result["passed"])
        self.assertFalse(result["edge_risk"])
        self.assertEqual(result["low_confidence_ocr_ignored_count"], 3)
        self.assertEqual(result["ocr_word_count"], 9)
        self.assertEqual(result["ocr_metric_word_count"], 6)

    def test_high_confidence_text_near_edge_still_fails_layout(self):
        edge_tsv = TSV + "5\t1\t1\t1\t1\t3\t0\t100\t80\t32\t92.0\t重要資訊\n"
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "scene.mp4"
            video.write_bytes(b"test-video")

            def fake_run(command, **kwargs):
                if command[0] == "ffmpeg":
                    Path(command[-1]).write_bytes(b"frame")
                    return subprocess.CompletedProcess(command, 0, "", "")
                return subprocess.CompletedProcess(command, 0, edge_tsv, "")

            with patch("media.revideo_visual_audit.subprocess.run", side_effect=fake_run):
                result = audit_revideo_pixels(str(video), 2.0, media_role="native")

        self.assertFalse(result["passed"])
        self.assertTrue(result["edge_risk"])
        self.assertEqual(result["edge_evidence_count"], 3)

    def test_repeated_unreadable_small_text_fails_native_slide(self):
        tiny_tsv = """level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext
5\t1\t1\t1\t1\t1\t120\t100\t90\t10\t96.0\t黑字
5\t1\t1\t1\t1\t2\t220\t100\t90\t10\t94.0\t重疊
"""
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "scene.mp4"
            video.write_bytes(b"test-video")

            def fake_run(command, **kwargs):
                if command[0] == "ffmpeg":
                    Path(command[-1]).write_bytes(b"frame")
                    return subprocess.CompletedProcess(command, 0, "", "")
                return subprocess.CompletedProcess(command, 0, tiny_tsv, "")

            with patch("media.revideo_visual_audit.subprocess.run", side_effect=fake_run):
                result = audit_revideo_pixels(str(video), 2.0, media_role="native")

        self.assertFalse(result["passed"])
        self.assertTrue(result["small_text_failure"])
        self.assertIn("unreadable_small_text", result["warnings"])
        self.assertEqual(len(result["sample_timestamps_seconds"]), 3)

    def test_sub_ten_pixel_ocr_fragments_do_not_count_as_typography(self):
        tiny_tsv = """level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext
5\t1\t1\t1\t1\t1\t120\t100\t240\t40\t96.0\t正常標題
5\t1\t1\t1\t1\t2\t420\t100\t30\t6\t96.0\t—
5\t1\t1\t1\t1\t3\t520\t100\t25\t7\t94.0\t·
"""
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "scene.mp4"
            video.write_bytes(b"test-video")

            def fake_run(command, **kwargs):
                if command[0] == "ffmpeg":
                    Path(command[-1]).write_bytes(b"frame")
                    return subprocess.CompletedProcess(command, 0, "", "")
                return subprocess.CompletedProcess(command, 0, tiny_tsv, "")

            with patch("media.revideo_visual_audit.subprocess.run", side_effect=fake_run):
                result = audit_revideo_pixels(str(video), 2.0, media_role="native")

        self.assertTrue(result["passed"])
        self.assertEqual(result["small_text_count"], 0)
        self.assertEqual(result["minimum_glyph_height_px_estimate"], 40)
        self.assertEqual(len(result["ocr_text_items"]), 9)
    def test_overlapping_text_boxes_fail_native_slide(self):
        overlap_tsv = """level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext
5\t1\t1\t1\t1\t1\t120\t100\t240\t42\t96.5\t公鑰曝光
5\t1\t1\t1\t1\t2\t180\t120\t180\t42\t94.0\t私鑰風險
"""
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "scene.mp4"
            video.write_bytes(b"test-video")

            def fake_run(command, **kwargs):
                if command[0] == "ffmpeg":
                    Path(command[-1]).write_bytes(b"frame")
                    return subprocess.CompletedProcess(command, 0, "", "")
                return subprocess.CompletedProcess(command, 0, overlap_tsv, "")

            with patch("media.revideo_visual_audit.subprocess.run", side_effect=fake_run):
                result = audit_revideo_pixels(str(video), 2.0, media_role="native")

        self.assertFalse(result["passed"])
        self.assertTrue(result["overlap_failure"])
        self.assertGreater(result["ocr_severe_overlap_count"], 0)
    def test_broll_text_does_not_become_slide_occupancy(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "scene.mp4"
            video.write_bytes(b"test-video")

            def fake_run(command, **kwargs):
                if command[0] == "ffmpeg":
                    Path(command[-1]).write_bytes(b"frame")
                    return subprocess.CompletedProcess(command, 0, "", "")
                return subprocess.CompletedProcess(command, 0, TSV, "")

            with patch("media.revideo_visual_audit.subprocess.run", side_effect=fake_run):
                result = audit_revideo_pixels(str(video), 2.0, media_role="broll")

            self.assertTrue(result["passed"])
            self.assertIsNone(result["text_occupied_bbox_ratio"])
            self.assertIsNone(result["text_bbox"])
            self.assertEqual(result["ocr_word_count"], 6)


    def test_low_confidence_ocr_overlap_is_diagnostic_not_a_layout_failure(self):
        noisy_overlap_tsv = TSV + (
            "5\t1\t1\t1\t1\t3\t500\t300\t56\t14\t44.0\tSEAS\n"
            "5\t1\t1\t1\t1\t4\t500\t286\t56\t22\t42.0\tpeat\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "scene.mp4"
            video.write_bytes(b"test-video")

            def fake_run(command, **kwargs):
                if command[0] == "ffmpeg":
                    Path(command[-1]).write_bytes(b"frame")
                    return subprocess.CompletedProcess(command, 0, "", "")
                return subprocess.CompletedProcess(command, 0, noisy_overlap_tsv, "")

            with patch("media.revideo_visual_audit.subprocess.run", side_effect=fake_run):
                result = audit_revideo_pixels(str(video), 2.0, media_role="native")

        self.assertTrue(result["passed"])
        self.assertFalse(result["small_text_failure"])
        self.assertFalse(result["overlap_failure"])
        self.assertEqual(result["ocr_severe_overlap_count"], 0)
        self.assertEqual(result["low_confidence_ocr_ignored_count"], 0)
        self.assertEqual(result["ocr_metric_word_count"], 12)


if __name__ == "__main__":
    unittest.main()
