"""Regression tests for resource-safe long-form avatar compositing."""

import unittest
from unittest.mock import patch

from media.avatar_compositor import _full_avatar_animation_allowed


class AvatarCompositorResourceTests(unittest.TestCase):
    def test_legacy_full_range_video_is_normalized_before_scaling(self):
        from media.avatar_compositor import _VIDEO_RANGE_NORMALIZATION

        self.assertEqual(
            _VIDEO_RANGE_NORMALIZATION,
            "scale=iw:ih:in_range=auto:out_range=tv",
        )

    def test_full_animation_is_kept_for_normal_length_episodes(self):
        self.assertTrue(_full_avatar_animation_allowed(900))
        self.assertTrue(_full_avatar_animation_allowed(1800))

    def test_long_episodes_use_low_complexity_avatar_mode(self):
        self.assertFalse(_full_avatar_animation_allowed(1800.1))
        self.assertFalse(_full_avatar_animation_allowed(8160))

    def test_animation_threshold_can_be_configured(self):
        with patch.dict("os.environ", {"AVATAR_FULL_ANIMATION_MAX_SECONDS": "2400"}):
            self.assertTrue(_full_avatar_animation_allowed(2400))
            self.assertFalse(_full_avatar_animation_allowed(2401))

    def test_invalid_animation_threshold_uses_safe_default(self):
        with patch.dict("os.environ", {"AVATAR_FULL_ANIMATION_MAX_SECONDS": "invalid"}):
            self.assertTrue(_full_avatar_animation_allowed(1800))
            self.assertFalse(_full_avatar_animation_allowed(1801))


if __name__ == "__main__":
    unittest.main()
