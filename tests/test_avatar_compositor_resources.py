"""Regression tests for resource-safe long-form avatar compositing."""

import unittest
from unittest.mock import patch

from media.avatar_compositor import _full_avatar_animation_allowed, _sample_reaction_intervals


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

    def test_full_animation_remains_enabled_for_30_minute_mini_stories(self):
        # Run #112 rendered 30:53; the old 1,800s cutoff disabled speaking clips
        # while leaving reaction clips active, producing static hosts except reactions.
        self.assertTrue(_full_avatar_animation_allowed(1853))
        self.assertTrue(_full_avatar_animation_allowed(3599))

    def test_unusually_long_episodes_still_use_low_complexity_avatar_mode(self):
        self.assertFalse(_full_avatar_animation_allowed(3600.1))
        self.assertFalse(_full_avatar_animation_allowed(8160))

    def test_long_episode_reactions_are_sampled_across_the_full_timeline(self):
        intervals = [{"start": index * 10, "end": index * 10 + 2} for index in range(20)]
        selected = _sample_reaction_intervals(intervals, 5)
        self.assertEqual(len(selected), 5)
        self.assertEqual(selected[0]["start"], 0)
        self.assertEqual(selected[-1]["start"], 190)
        self.assertGreater(selected[1]["start"], selected[0]["start"])
        self.assertGreater(selected[-1]["start"], selected[-2]["start"])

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
