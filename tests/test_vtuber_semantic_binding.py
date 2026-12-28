"""GROK 055909d semantic binding copy 驗證（Mo 2026-12-28）。"""
import unittest

from media.host_line_lock import check_line_locked
from media.vtuber_semantic_binding import (
    AUTO_CLIP_ROTATION_ENABLED, HOST_FOLLOW, NEW_2026_12_27_CLIPS,
    VERIFIED_CLIP_MANIFEST, enforce_verified_clip,
    is_deceptive_warning_clip, pingpong_frame_indices,
)


class TestSemanticBinding(unittest.TestCase):
    def test_no_auto_rotation(self):
        self.assertFalse(AUTO_CLIP_ROTATION_ENABLED)
        self.assertEqual(HOST_FOLLOW, {})

    def test_13_clips_registered(self):
        self.assertEqual(len(NEW_2026_12_27_CLIPS), 13)
        for path in NEW_2026_12_27_CLIPS:
            self.assertIn(path, VERIFIED_CLIP_MANIFEST)

    def test_dog_solo_warn_blocked_for_serious(self):
        clip = "assets/vtuber_speaker_bound_clips/dog_solo_warn.mp4"
        self.assertTrue(is_deceptive_warning_clip(clip))
        self.assertFalse(VERIFIED_CLIP_MANIFEST[clip]["serious_warning_ok"])
        self.assertIn("dual_dog_talks_warn",
                      VERIFIED_CLIP_MANIFEST[clip]["use_instead_for_serious_warning"])

    def test_pingpong_indices(self):
        idx = pingpong_frame_indices(4, 10)
        self.assertEqual(len(idx), 10)
        self.assertEqual(idx[:4], [0, 1, 2, 3])

    def test_host_line_lock_blocks_deceptive(self):
        bad = [{"speaker": "比特汪", "emotion": "serious", "action": "speaking",
                "clip_id": "dog_solo_warn.mp4", "segment_tone": "serious"}]
        self.assertTrue(check_line_locked(bad))


if __name__ == "__main__":
    unittest.main()
