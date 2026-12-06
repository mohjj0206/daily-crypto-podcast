"""Regression tests for accelerated Mini Story capture and duration preservation."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from media.slide_capture import _capture_speed
from media.story_capture import (
    _build_story_capture_filter,
    _capture_offset_from_recording_duration,
    _story_frame_count,
    _story_frame_counts,
    concat_story_segments,
)
from media.story_slides import _slide_html


class StoryCaptureTimingTests(unittest.TestCase):
    def test_capture_offset_uses_actual_recording_duration(self):
        offset = _capture_offset_from_recording_duration(
            recording_duration=12.4,
            record_seconds=8.0,
            capture_speed=2.0,
        )
        self.assertAlmostEqual(offset, 8.4, places=6)
        self.assertEqual(
            _capture_offset_from_recording_duration(3.0, 8.0, 2.0),
            0.0,
        )

    def test_capture_speed_uses_shared_safe_default(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(_capture_speed(), 2.0)

    def test_filter_discards_setup_and_retimes_motion(self):
        filters = _build_story_capture_filter(
            4.25, 2.6, 2.0, 1.0, width=64, height=64, fps=24
        )
        self.assertIn("trim=start=4.250000:duration=1.300000", filters)
        self.assertIn("setpts=2.000000*(PTS-STARTPTS)", filters)
        self.assertIn("trim=duration=1.000000", filters)

    def test_cumulative_frame_allocation_prevents_episode_drift(self):
        durations = [37.512, 40.176, 34.704, 33.192, 39.768] * 9
        counts = _story_frame_counts(durations, 30)
        self.assertEqual(len(counts), len(durations))
        self.assertEqual(sum(counts), _story_frame_count(sum(durations), 30))
        self.assertTrue(all(count >= 1 for count in counts))

    def test_explicit_global_frame_count_controls_filter_duration(self):
        filters = _build_story_capture_filter(
            0.0, 2.6, 2.0, 1.03, width=64, height=64, fps=24, frame_count=26
        )
        self.assertIn("trim=duration=1.083333", filters)

    def test_capture_output_uses_frame_aligned_duration(self):
        self.assertEqual(_story_frame_count(1.01, 24), 24)
        self.assertEqual(_story_frame_count(1.03, 24), 25)
        filters = _build_story_capture_filter(
            0.0, 2.6, 2.0, 1.03, width=64, height=64, fps=24
        )
        self.assertIn("trim=duration=1.041667", filters)

    def test_cumulative_frame_allocation_prevents_per_slide_rounding_drift(self):
        durations = [1.01, 1.01, 1.01]
        counts = _story_frame_counts(durations, 24)
        self.assertEqual(counts, [24, 24, 25])
        self.assertEqual(sum(counts), _story_frame_count(sum(durations), 24))

    def test_explicit_cumulative_frame_count_controls_filter_duration(self):
        filters = _build_story_capture_filter(
            0.0, 2.6, 2.0, 1.01, width=64, height=64, fps=24,
            frame_count=25,
        )
        self.assertIn("trim=duration=1.041667", filters)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg is required")
    def test_frame_accurate_concat_keeps_every_segment_and_outro_frame(self):
        with tempfile.TemporaryDirectory(prefix="story_concat_timing_") as work:
            segments = []
            actual_counts = [22, 36, 48]
            expected_counts = [24, 36, 48]
            for index, frames in enumerate(actual_counts):
                path = os.path.join(work, f"segment_{index}.mp4")
                subprocess.run([
                    "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                    "-i", f"color=c=black:s=64x64:r=24:d={frames / 24:.6f}",
                    "-frames:v", str(frames), "-an", "-r", "24",
                    "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", path,
                ], check=True)
                segments.append(path)
            output = os.path.join(work, "joined.mp4")
            concat_story_segments(
                segments, output, sum(expected_counts), frame_counts=expected_counts,
                fps=24, crf="23", width=64, height=64,
            )
            probe = subprocess.run([
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-count_frames", "-show_entries", "stream=nb_read_frames,duration",
                "-of", "json", output,
            ], check=True, capture_output=True, text=True)
            stream = json.loads(probe.stdout)["streams"][0]
            self.assertEqual(int(stream["nb_read_frames"]), sum(expected_counts))
            self.assertAlmostEqual(float(stream["duration"]), sum(expected_counts) / 24, delta=0.02)

    def test_reveal_timeline_uses_capture_time_scale(self):
        html_doc = _slide_html(
            {"big": "測試標題", "lines": ["第一重點", "第二重點"]},
            [0.0, 0.5], None, "1", slide_duration=1.0,
        )
        self.assertIn("(now - start) / 1000 * (window.__slideTimeScale || 1)", html_doc)

    def test_broll_wait_detects_decode_errors_without_waiting_for_timeout(self):
        from media.story_capture import _wait_for_broll_video

        page = type("FakePage", (), {})()
        page.wait_for_function = lambda *args, **kwargs: None
        page.evaluate = lambda script: {
            "present": True, "readyState": 3, "networkState": 3,
            "width": 1920, "height": 1080, "currentTime": 0.0,
            "duration": 4.0,
            "error": {"code": 3, "message": "decode failed"},
        }
        with self.assertRaisesRegex(RuntimeError, "B-roll decode error"):
            _wait_for_broll_video(page)

    def test_broll_wait_uses_extended_decode_timeout_and_confirms_playback(self):
        from media.story_capture import (
            _wait_for_broll_video, BROLL_READY_TIMEOUT_MS, BROLL_PLAY_TIMEOUT_MS,
        )

        class FakePage:
            def __init__(self):
                self.waits = []
                self.states = iter([
                    {"present": True, "readyState": 2, "width": 1920, "height": 1080,
                     "currentTime": 0.0, "duration": 4.0, "error": None},
                    {"present": True, "readyState": 4, "width": 1920, "height": 1080,
                     "currentTime": 0.2, "duration": 4.0, "error": None},
                ])

            def wait_for_function(self, script, timeout):
                self.waits.append(timeout)

            def evaluate(self, script):
                if ".play()" in script:
                    return None
                return next(self.states)

        page = FakePage()
        state = _wait_for_broll_video(page)
        self.assertEqual(page.waits, [BROLL_READY_TIMEOUT_MS, BROLL_PLAY_TIMEOUT_MS])
        self.assertGreaterEqual(BROLL_READY_TIMEOUT_MS, 8000)
        self.assertGreaterEqual(state["currentTime"], 0.15)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg is required")
    def test_ffmpeg_retime_outputs_original_narration_duration(self):
        with tempfile.TemporaryDirectory(prefix="story_capture_timing_") as work:
            source = os.path.join(work, "source.mp4")
            output = os.path.join(work, "retimed.mp4")
            subprocess.run([
                "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                "-i", "color=c=black:s=64x64:r=24:d=1.3",
                "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", source,
            ], check=True)
            target_frames = _story_frame_count(1.03, 24)
            filters = _build_story_capture_filter(
                0.0, 2.6, 2.0, 1.03, width=64, height=64, fps=24
            )
            subprocess.run([
                "ffmpeg", "-y", "-v", "error", "-i", source,
                "-vf", filters, "-frames:v", str(target_frames), "-an", "-r", "24",
                "-c:v", "libx264", "-preset", "ultrafast",
                "-pix_fmt", "yuv420p", output,
            ], check=True)
            probe = subprocess.run([
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", output,
            ], check=True, capture_output=True, text=True)
            duration = float(probe.stdout.strip())
            self.assertAlmostEqual(duration, target_frames / 24, delta=0.02)


    def test_story_capture_emits_rendered_typography_and_occupancy_metrics(self):
        import inspect
        from media import story_capture
        source = inspect.getsource(story_capture.render_slide_video)
        self.assertIn("typography:", source)
        self.assertIn("small_text_count:", source)
        self.assertIn("text_occupied_bbox_ratio:", source)
        self.assertIn("topic_alignment:", source)
        self.assertIn("audit_path", source)


if __name__ == "__main__":
    unittest.main()
