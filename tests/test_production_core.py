import os
import tempfile
import unittest
from unittest.mock import patch

from media.production_core import ProductionCore
from media.timeline import NarrationTimeline


class ProductionCoreTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"PRODUCTION_STAGE_TIMINGS": ""})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_grouped_tts_uses_one_global_batch_and_restores_page_order(self):
        core = ProductionCore("minimal_story")
        calls = []

        def synthesize(item):
            index, dialogue = item
            calls.append(index)
            return index, f"segment_{index}.mp3", dialogue[1], float(index + 1)

        groups = [
            [("男", "第一頁第一句"), ("女", "第一頁第二句")],
            [("男", "第二頁第一句")],
            [("女", "第三頁第一句"), ("男", "第三頁第二句")],
        ]
        result = core.synthesize_grouped_segments(
            groups, synthesize, max_workers=1, context="test grouped story"
        )

        self.assertEqual(calls, [0, 1, 2, 3, 4])
        self.assertEqual(
            [[row[0] for row in group] for group in result],
            [[0, 1], [2], [3, 4]],
        )
        self.assertEqual(
            [[row[2] for row in group] for group in result],
            [["第一頁第一句", "第一頁第二句"], ["第二頁第一句"], ["第三頁第一句", "第三頁第二句"]],
        )

    def test_grouped_tts_rejects_an_empty_page_before_render(self):
        core = ProductionCore("minimal_story")
        with self.assertRaisesRegex(RuntimeError, "沒有口播"):
            core.synthesize_grouped_segments(
                [[("男", "有內容")], []],
                lambda item: (item[0], "audio.mp3", item[1][1], 1.0),
            )

    def test_append_narration_segment_uses_authoritative_timeline(self):
        core = ProductionCore("daily")
        timeline = NarrationTimeline(start_time=4.25)

        record = core.append_narration_segment(
            timeline, "女", 1.75, "實際合成的旁白", 3
        )

        self.assertEqual(record["start_seconds"], 4.25)
        self.assertEqual(record["end_seconds"], 6.0)
        self.assertEqual(timeline.cursor, 6.0)
        self.assertEqual(timeline.speaker_intervals["F"], [(4.25, 6.0)])

    def test_scene_asset_resolver_reuses_only_validated_matching_asset(self):
        core = ProductionCore("minimal_story", broll_engine=object())
        with tempfile.NamedTemporaryFile(suffix=".mp4") as asset:
            asset.write(b"validated video fixture")
            asset.flush()
            with patch("media.production_core.fetch_broll_reel", return_value=asset.name) as fetch, \
                 patch.object(core, "_validate_video_asset", return_value=True) as validate:
                first = core.resolve_scene_asset(
                    "bitcoin mining facility", 12.0, "horizontal",
                    max_clips=12, motion="slow_zoom_in", cache_success=True,
                )
                self.assertFalse(core.last_asset_reused)
                second = core.resolve_scene_asset(
                    "bitcoin mining facility", 12.0, "horizontal",
                    max_clips=12, motion="slow_zoom_in", cache_success=True,
                )

            self.assertEqual(first, second)
            self.assertTrue(core.last_asset_reused)
            fetch.assert_called_once()
            self.assertGreaterEqual(validate.call_count, 2)

    def test_finalization_uses_one_shared_mix_mux_and_output_acceptance_path(self):
        core = ProductionCore("daily")
        events = []
        reactions = {"cat": [], "dog": [], "cat_nod_smug": []}

        def mix(speech_path, output_path, transitions):
            events.append(("mix", speech_path, output_path, list(transitions)))

        def mux(**kwargs):
            events.append(("mux", kwargs["output_path"], kwargs["subtitle_path"]))

        with patch("media.production_core.build_reaction_intervals", return_value=reactions), \
             patch("media.production_core.write_reaction_report") as report, \
             patch("media.production_core.verify_media_output", return_value=123.0) as verify, \
             patch("scripts.content_integrity.update_integrity_report") as integrity:
            result = core.finalize_narrated_output(
                speech_path="voice.mp3",
                mixed_audio_path="mixed.mp3",
                transition_times=[2.0, 8.0],
                base_video_path="base.mp4",
                output_video_path="final.mp4",
                subtitle_path="subs.ass",
                speaker_intervals={"F": [], "M": []},
                speech_start=0.0,
                speech_end=100.0,
                expected_duration=123.0,
                mix_audio=mix,
                mux_video=mux,
                subtitle_events=[(0.0, 1.0, "測試字幕")],
                reaction_report_path="host_reactions.json",
                output_label="test main",
            )

        self.assertEqual(events[0], ("mix", "voice.mp3", "mixed.mp3", [2.0, 8.0]))
        self.assertEqual(events[1], ("mux", "final.mp4", "subs.ass"))
        report.assert_called_once_with("host_reactions.json", "daily", reactions)
        verify.assert_called_once()
        integrity.assert_called_once()
        self.assertEqual(result["verified_duration"], 123.0)
        self.assertEqual(result["reaction_intervals"], reactions)

    def test_optional_shorts_failure_is_isolated_and_removes_partial_file(self):
        core = ProductionCore("daily")
        with tempfile.TemporaryDirectory() as folder:
            output = os.path.join(folder, "short.mp4")
            with open(output, "wb") as handle:
                handle.write(b"partial")
            result = core.render_optional_output(
                lambda: (_ for _ in ()).throw(RuntimeError("short render failed")),
                output,
                "test shorts",
            )
            self.assertIsNone(result)
            self.assertFalse(os.path.exists(output))


if __name__ == "__main__":
    unittest.main()
