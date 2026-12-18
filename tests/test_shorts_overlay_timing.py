"""Regression tests for narration-length Shorts overlays."""

import inspect
import unittest

from media.short_renderer import _build_short_speaker_timeline, render_short_video


class ShortsOverlayTimingTests(unittest.TestCase):
    def test_broll_and_narration_overlay_are_not_interleaved(self):
        source = inspect.getsource(render_short_video)

        self.assertIn("object-fit:cover; opacity:1;", source)
        self.assertIn("background:transparent !important;", source)
        self.assertNotIn("@keyframes shortSlideInterlude", source)
        self.assertNotIn("@keyframes shortBrollInterlude", source)
        self.assertNotIn("animation:shortSlideInterlude", source)

    def test_topic_overlays_do_not_disappear_after_fixed_five_seconds(self):
        source = inspect.getsource(render_short_video)

        self.assertIn("animation:none !important; opacity:1 !important; transform:none !important;", source)
        self.assertNotIn("animation:shortTextLife 5s", source)
        self.assertNotIn("animation:shortTextLife 5.5s", source)
        self.assertNotIn("animation:shortTextLife 4.8s", source)
        self.assertNotIn("@keyframes shortTextLife", source)
        self.assertNotIn("--broll-cycle", source)
        self.assertNotIn("broll-veil", source)


    def test_long_copy_uses_adaptive_safe_area_fit_instead_of_fixed_retry_limit(self):
        source = inspect.getsource(render_short_video)

        self.assertIn("window.shortLayoutDiagnostics", source)
        self.assertIn("for (let attempt = 0; attempt < 24", source)
        self.assertIn("Math.max(28, size - 1)", source)
        # 面板放大到 top 14% + max-height 62%（=76%，仍在底部
        # 20% footer 之上）；舊 25%/47% 期待過時。
        self.assertIn('panel.style.setProperty("max-height", "62%", "important")', source)
        self.assertIn('panel.style.setProperty("top", "14%", "important")', source)
        self.assertIn("panel.scrollHeight <= panel.clientHeight + 1", source)
        self.assertIn("after adaptive fitting", source)

    def test_speaker_timeline_uses_actual_tts_durations_for_both_hosts(self):
        segments = [
            (0, "cat.mp3", "貓主持人開場", 2.35),
            (1, "dog.mp3", "狗主持人補充", 3.1),
            (2, "cat2.mp3", "貓主持人結論", 1.25),
        ]
        dialogues = [
            ("女", "貓主持人開場"),
            ("男", "狗主持人補充"),
            ("女", "貓主持人結論"),
        ]

        timeline = _build_short_speaker_timeline(segments, dialogues)

        self.assertEqual(
            timeline,
            [
                {"start": 0.0, "end": 2.35, "speaker": "cat", "label": "以太喵"},
                {"start": 2.35, "end": 5.45, "speaker": "dog", "label": "比特汪"},
                {"start": 5.45, "end": 6.7, "speaker": "cat", "label": "以太喵"},
            ],
        )

    def test_shorts_keep_both_hosts_visible_and_show_active_speaker_cue(self):
        source = inspect.getsource(render_short_video)

        self.assertIn("以太喵 × 比特汪", source)
        self.assertIn("正在說話", source)
        self.assertIn("requestAnimationFrame(updateSpeakerCue)", source)
        self.assertIn('data-speaker="cat"', source)
        self.assertIn('data-speaker="dog"', source)


if __name__ == "__main__":
    unittest.main()
