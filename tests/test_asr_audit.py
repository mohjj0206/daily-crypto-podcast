import unittest
from media.asr_audit import _expected_text_for_window, _interval_union_seconds, _plain_text, _sample_windows


class FinalAudioASRTests(unittest.TestCase):
    def test_windows_are_distributed_and_non_overlapping(self):
        windows = _sample_windows(10, 130, count=3, window_seconds=18)
        self.assertEqual(len(windows), 3)
        for previous, current in zip(windows, windows[1:]):
            self.assertGreaterEqual(current[0], previous[0] + previous[1])

    def test_interval_union_excludes_gaps_and_merges_overlaps(self):
        self.assertEqual(
            _interval_union_seconds([(0, 6), (20, 26), (4, 8), (30, 30)]),
            14.0,
        )

    def test_narration_windows_select_whole_short_tts_chunks(self):
        from media.asr_audit import _narration_sample_windows
        rows = [
            {"start_seconds": 0, "end_seconds": 6, "text": "第一句"},
            {"start_seconds": 6, "end_seconds": 12, "text": "第二句"},
            {"start_seconds": 12, "end_seconds": 40, "text": "第三句"},
            {"start_seconds": 40, "end_seconds": 46, "text": "第四句"},
        ]
        self.assertEqual(_narration_sample_windows(rows, count=3),
                         [(0.0, 6.0), (12.0, 28.0), (40.0, 6.0)])

    def test_narration_windows_honour_configured_maximum_duration(self):
        from media.asr_audit import _narration_sample_windows
        rows = [
            {"start_seconds": 0, "end_seconds": 8, "text": "短句"},
            {"start_seconds": 8, "end_seconds": 25, "text": "長句"},
            {"start_seconds": 25, "end_seconds": 37, "text": "中句"},
        ]
        self.assertEqual(
            _narration_sample_windows(rows, count=5, max_segment_seconds=12),
            [(0.0, 8.0), (25.0, 12.0)],
        )

    def test_final_audio_audit_honours_window_setting_and_reports_coverage(self):
        import os
        import sys
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import patch
        from media.asr_audit import audit_final_audio

        class FakeModel:
            def __init__(self, *args, **kwargs):
                pass

            def transcribe(self, wav_path, **kwargs):
                return iter([SimpleNamespace(text="比特幣", avg_logprob=-0.1)]), SimpleNamespace(language="zh")

        with tempfile.TemporaryDirectory() as directory:
            media_path = os.path.join(directory, "render.mp4")
            with open(media_path, "wb") as handle:
                handle.write(b"fake media")
            narration = [{"start_seconds": 0, "end_seconds": 6, "text": "比特幣"}]

            def fake_ffmpeg(command, **kwargs):
                with open(command[-1], "wb") as handle:
                    handle.write(b"fake wav")
                return SimpleNamespace(stdout=b"", stderr=b"", returncode=0)

            with patch("media.asr_audit.shutil.which", return_value="/usr/bin/ffmpeg"), \
                 patch("media.asr_audit.subprocess.run", side_effect=fake_ffmpeg), \
                 patch("media.asr_audit._narration_sample_windows", return_value=[(0.0, 6.0)]) as planner, \
                 patch.dict(sys.modules, {"faster_whisper": SimpleNamespace(WhisperModel=FakeModel)}):
                result = audit_final_audio(
                    media_path, narration, duration_seconds=6,
                    sample_count=1, window_seconds=12, threshold=0.3,
                )
        planner.assert_called_once_with(narration, count=1, max_segment_seconds=12.0)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["requested_sample_window_seconds"], 12.0)
        self.assertEqual(result["sampled_narration_coverage_ratio"], 1.0)
        self.assertEqual(result["sampled_narration_seconds"], 6.0)

    def test_coverage_ratio_uses_spoken_duration_not_silence_gaps(self):
        import os
        import sys
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import patch
        from media.asr_audit import audit_final_audio

        class FakeModel:
            def __init__(self, *args, **kwargs):
                pass
            def transcribe(self, wav_path, **kwargs):
                return iter([SimpleNamespace(text="比特幣", avg_logprob=-0.1)]), SimpleNamespace(language="zh")

        with tempfile.TemporaryDirectory() as directory:
            media_path = os.path.join(directory, "render.mp4")
            with open(media_path, "wb") as handle:
                handle.write(b"fake media")
            narration = [
                {"start_seconds": 0, "end_seconds": 6, "text": "比特幣"},
                {"start_seconds": 20, "end_seconds": 26, "text": "比特幣"},
            ]
            def fake_ffmpeg(command, **kwargs):
                with open(command[-1], "wb") as handle:
                    handle.write(b"fake wav")
                return SimpleNamespace(stdout=b"", stderr=b"", returncode=0)
            with patch("media.asr_audit.shutil.which", return_value="/usr/bin/ffmpeg"), \
                 patch("media.asr_audit.subprocess.run", side_effect=fake_ffmpeg), \
                 patch("media.asr_audit._narration_sample_windows", return_value=[(0.0, 6.0)]), \
                 patch.dict(sys.modules, {"faster_whisper": SimpleNamespace(WhisperModel=FakeModel)}):
                result = audit_final_audio(
                    media_path, narration, duration_seconds=26,
                    sample_count=1, window_seconds=12, threshold=0.3,
                )
        self.assertEqual(result["narration_span_seconds"], 26.0)
        self.assertEqual(result["narration_duration_seconds"], 12.0)
        self.assertEqual(result["sampled_narration_seconds"], 6.0)
        self.assertEqual(result["sampled_narration_coverage_ratio"], 0.5)

    def test_short_range_uses_one_window(self):
        self.assertEqual(_sample_windows(2, 8, count=3, window_seconds=18), [(2.0, 6.0)])

    def test_invalid_range_returns_no_windows(self):
        self.assertEqual(_sample_windows(5, 5), [])
        self.assertEqual(_sample_windows("bad", 10), [])

    def test_text_normalization(self):
        self.assertEqual(_plain_text(" BTC 價格：$68,000！ "), "btc價格68000")

    def test_expected_text_uses_overlapping_narration(self):
        rows = [
            {"start_seconds": 0, "end_seconds": 4, "text": "第一段"},
            {"start_seconds": 5, "end_seconds": 9, "text": "第二段"},
            {"start_seconds": 10, "end_seconds": 14, "text": "第三段"},
        ]
        self.assertEqual(_expected_text_for_window(rows, 4, 10), "第二段")


if __name__ == "__main__":
    unittest.main()
