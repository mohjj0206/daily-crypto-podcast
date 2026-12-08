"""Regression tests for resource-safe long-form avatar compositing."""

import unittest
from unittest.mock import patch

from media.avatar_compositor import (
    _avatar_filter_threads,
    _cat_nod_smug_split_filter,
    _full_avatar_animation_allowed,
    _sample_reaction_intervals,
)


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

    def test_filter_graph_uses_bounded_parallelism_by_default(self):
        with patch("media.avatar_compositor.os.cpu_count", return_value=2):
            with patch.dict("os.environ", {}, clear=True):
                self.assertEqual(_avatar_filter_threads(), 2)

    def test_filter_graph_threads_can_be_overridden_but_never_exceed_cpu_count(self):
        with patch("media.avatar_compositor.os.cpu_count", return_value=2):
            with patch.dict("os.environ", {"AVATAR_FFMPEG_FILTER_THREADS": "1"}):
                self.assertEqual(_avatar_filter_threads(), 1)
            with patch.dict("os.environ", {"AVATAR_FFMPEG_FILTER_THREADS": "4"}):
                self.assertEqual(_avatar_filter_threads(), 2)
            with patch.dict("os.environ", {"AVATAR_FFMPEG_FILTER_THREADS": "invalid"}):
                self.assertEqual(_avatar_filter_threads(), 2)

    def test_nod_smug_intervals_share_one_decoded_source(self):
        self.assertEqual(
            _cat_nod_smug_split_filter(7, 6),
            "[7:v]split=6[cat_nod_smug_source_0][cat_nod_smug_source_1]"
            "[cat_nod_smug_source_2][cat_nod_smug_source_3]"
            "[cat_nod_smug_source_4][cat_nod_smug_source_5]",
        )
        self.assertEqual(_cat_nod_smug_split_filter(7, 0), "")

    def test_vertical_short_mux_decodes_nod_smug_source_once_and_splits_events(self):
        import inspect
        from media.avatar_compositor import mux_vertical_speaker_avatars

        source = inspect.getsource(mux_vertical_speaker_avatars)
        self.assertEqual(
            source.count('command.extend(["-stream_loop", "-1", "-i", "cat_think_nod_smug_ez.mp4"])'),
            1,
        )
        self.assertIn("_cat_nod_smug_split_filter(nod_smug_source_index", source)
        self.assertIn('f"[{nod_smug_indexes[index]}]fps={video_fps},"', source)
        self.assertIn('"-filter_complex_threads", str(filter_threads)', source)
        self.assertIn('"short_avatar_mux"', source)
        self.assertNotIn("for _event in cat_nod_smug_intervals:", source)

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
