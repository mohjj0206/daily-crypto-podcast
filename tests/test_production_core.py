import json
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

    def test_schedule_reactions_builds_and_persists_one_shared_report(self):
        core = ProductionCore("minimal_story")
        events = [(1.0, 2.0, "比特幣突破重要關卡")]
        speakers = {"F": [(0.0, 2.5)], "M": [(2.5, 4.0)]}
        reactions = {"cat": [{"start": 1.0, "end": 2.0}], "dog": [], "cat_nod_smug": []}
        with patch(
            "media.production_core.build_reaction_intervals",
            return_value=reactions,
        ) as build, patch(
            "media.production_core.write_reaction_report"
        ) as report:
            result = core.schedule_reactions(
                events,
                speakers,
                "story_short_host_reactions.json",
                report_pipeline="minimal_story_short",
            )

        build.assert_called_once_with(events, speakers)
        report.assert_called_once_with(
            "story_short_host_reactions.json", "minimal_story_short", reactions
        )
        self.assertIs(result, reactions)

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
             patch.object(core, "_record_output_validation") as record_validation, \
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
                reaction_report_pipeline="daily_main",
            )

        self.assertEqual(events[0], ("mix", "voice.mp3", "mixed.mp3", [2.0, 8.0]))
        self.assertEqual(events[1], ("mux", "final.mp4", "subs.ass"))
        report.assert_called_once_with("host_reactions.json", "daily_main", reactions)
        verify.assert_called_once()
        record_validation.assert_called_once_with(
            "final.mp4", "test main", 123.0, 123.0, 1.25
        )
        integrity.assert_called_once()
        self.assertEqual(result["verified_duration"], 123.0)
        self.assertEqual(result["reaction_intervals"], reactions)

    def test_audit_outputs_registers_the_shared_ffprobe_acceptance(self):
        core = ProductionCore("daily")
        with tempfile.TemporaryDirectory() as folder:
            output = os.path.join(folder, "main.mp4")
            report_path = os.path.join(folder, "manifest.json")
            with open(output, "wb") as handle:
                handle.write(b"audited output")
            payload = {
                "output_validation": {
                    "main": {"duration_seconds": 42.5, "status": "passed"}
                }
            }
            with patch(
                "media.broll_policy.attach_output_validation", return_value=payload
            ) as audit:
                result = core.audit_outputs(
                    report_path,
                    {"main": {"path": output, "expected_duration": 42.0, "tolerance": 1.0}},
                )
            audit.assert_called_once_with(
                report_path,
                {"main": {"path": output, "expected_duration": 42.0, "tolerance": 1.0}},
                default_tolerance=1.25,
            )
            self.assertIs(result, payload)
            accepted = core.get_output_validation(output)
            self.assertEqual(accepted["duration_seconds"], 42.5)
            self.assertEqual(accepted["expected_duration_seconds"], 42.0)
            self.assertEqual(accepted["tolerance_seconds"], 1.0)

    def test_output_validation_record_is_reused_only_while_file_is_unchanged(self):
        core = ProductionCore("daily")
        with tempfile.NamedTemporaryFile(suffix=".mp4") as output:
            output.write(b"valid output")
            output.flush()
            with patch("media.production_core.verify_media_output", return_value=8.5) as verify:
                duration = core.validate_output(
                    output.name, "test short", expected_duration=8.5, tolerance=0.35
                )
                record = core.get_output_validation(output.name)
                self.assertEqual(duration, 8.5)
                self.assertEqual(record["duration_seconds"], 8.5)
                self.assertEqual(record["expected_duration_seconds"], 8.5)
                verify.assert_called_once()

            with open(output.name, "ab") as handle:
                handle.write(b"changed")
            with self.assertRaisesRegex(RuntimeError, "changed after acceptance"):
                core.get_output_validation(output.name)

    def test_output_validation_can_be_re_recorded_after_known_post_acceptance_change(self):
        # run 48879650043：字幕混流在 finalize 之後原地改寫 mp4，舊驗收紀錄
        # 失效；已知改動後重新驗證必須能登記新的驗收紀錄，而非永遠報錯。
        core = ProductionCore("daily")
        with tempfile.NamedTemporaryFile(suffix=".mp4") as output:
            output.write(b"valid output")
            output.flush()
            with patch("media.production_core.verify_media_output", return_value=8.5):
                core.validate_output(
                    output.name, "test short", expected_duration=8.5, tolerance=0.35
                )
            with open(output.name, "ab") as handle:
                handle.write(b"changed")
            with self.assertRaisesRegex(RuntimeError, "changed after acceptance"):
                core.get_output_validation(output.name)
            with patch("media.production_core.verify_media_output", return_value=8.6) as verify:
                duration = core.validate_output(
                    output.name, "test short", expected_duration=8.5, tolerance=0.35
                )
                self.assertEqual(duration, 8.6)
                verify.assert_called_once()
            record = core.get_output_validation(output.name)
            self.assertEqual(record["duration_seconds"], 8.6)

    def test_broll_audit_report_is_valid_json_with_real_newline(self):
        episode = {
            "schema_version": 1,
            "pipeline": "minimal_story",
            "outputs": {
                "main": {
                    "search_audit_summary": {"count": 1},
                    "search_audit": [{"query": "quantum cryptography"}],
                    "source_assets": [],
                    "stats": {},
                }
            },
            "search_audit": [],
        }
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "broll_audit.json")
            ProductionCore.write_broll_audit_report(path, episode)
            with open(path, "r", encoding="utf-8") as handle:
                parsed = json.load(handle)
            self.assertEqual(parsed["pipeline"], "minimal_story")
            with open(path, "rb") as handle:
                self.assertTrue(handle.read().endswith(b"\n"))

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

    def test_optional_output_runs_validation_inside_isolated_boundary(self):
        core = ProductionCore("tutorial")
        validated = []
        result = core.render_optional_output(
            lambda: ("tutorial_short.mp4", 42.0),
            "tutorial_short.mp4",
            "Tutorial Shorts",
            validate=lambda output: validated.append(output),
        )
        self.assertEqual(result, ("tutorial_short.mp4", 42.0))
        self.assertEqual(validated, [("tutorial_short.mp4", 42.0)])

    def test_optional_output_validation_failure_cleans_all_partial_files(self):
        core = ProductionCore("tutorial")
        with tempfile.TemporaryDirectory() as folder:
            output = os.path.join(folder, "short.mp4")
            visual = os.path.join(folder, "short_visual.mp4")
            for path in (output, visual):
                with open(path, "wb") as handle:
                    handle.write(b"partial")
            result = core.render_optional_output(
                lambda: output,
                output,
                "Tutorial Shorts",
                validate=lambda _result: (_ for _ in ()).throw(
                    RuntimeError("portrait validation failed")
                ),
                cleanup_paths=(visual,),
            )
            self.assertIsNone(result)
            self.assertFalse(os.path.exists(output))
            self.assertFalse(os.path.exists(visual))



class ProductionCoreBrollLifecycleTests(unittest.TestCase):
    class FakeBrollEngine:
        def __init__(self):
            self.manifest = []
            self.audit = []
            self.stats = {
                "horizontal": {"requested": 0, "success": 0, "failed": 0, "missing_key": 0},
                "vertical": {"requested": 0, "success": 0, "failed": 0, "missing_key": 0},
            }
            self.reset_count = 0

        def reset_episode_rotation(self):
            self.reset_count += 1
            self.manifest.clear()
            self.audit.clear()
            for values in self.stats.values():
                for key in values:
                    values[key] = 0

        def get_episode_manifest(self):
            return [dict(item) for item in self.manifest]

        def get_episode_audit(self):
            return [dict(item) for item in self.audit]

        def get_episode_stats(self):
            return {key: dict(value) for key, value in self.stats.items()}

        def get_episode_audit_summary(self, audit=None, manifest=None):
            return {
                "audit_count": len(self.audit if audit is None else audit),
                "manifest_count": len(self.manifest if manifest is None else manifest),
            }

        def _api_key(self):
            return "test-key"

    def test_episode_and_output_scopes_are_owned_by_production_core(self):
        engine = self.FakeBrollEngine()
        core = ProductionCore("daily", broll_engine=engine)
        episode_scope = core.begin_episode()
        main_scope = core.begin_broll_output("main")

        engine.manifest.append({"asset_id": "main-asset"})
        engine.audit.append({"event": "main-search"})
        engine.stats["horizontal"]["requested"] = 1
        engine.stats["horizontal"]["success"] = 1

        main_data = core.get_broll_scope(main_scope)
        self.assertEqual(main_data["source_assets"], [{"asset_id": "main-asset"}])
        self.assertEqual(main_data["search_audit"], [{"event": "main-search"}])
        self.assertEqual(main_data["stats"]["horizontal"]["success"], 1)

        short_scope = core.begin_broll_output("short")
        engine.manifest.append({"asset_id": "short-asset"})
        engine.audit.append({"event": "short-search"})
        engine.stats["vertical"]["requested"] = 1
        engine.stats["vertical"]["success"] = 1

        short_data = core.get_broll_scope(short_scope)
        self.assertEqual(short_data["source_assets"], [{"asset_id": "short-asset"}])
        self.assertEqual(short_data["search_audit"], [{"event": "short-search"}])
        self.assertEqual(short_data["stats"]["vertical"]["success"], 1)

        episode_data = core.get_broll_scope(episode_scope)
        self.assertEqual(
            [item["asset_id"] for item in episode_data["source_assets"]],
            ["main-asset", "short-asset"],
        )
        self.assertEqual(engine.reset_count, 1)

    def test_named_output_reports_share_one_episode_registry_and_audit_schema(self):
        engine = self.FakeBrollEngine()
        core = ProductionCore("daily", broll_engine=engine)
        core.begin_episode()

        main_scope = core.begin_broll_output("main")
        engine.manifest.append({"asset_id": "main-asset"})
        engine.audit.append({"event": "main-search"})
        engine.stats["horizontal"]["requested"] = 1
        engine.stats["horizontal"]["success"] = 1
        with patch(
            "media.production_core._write_broll_report",
            side_effect=lambda path, engine, pipeline, **kwargs: {
                "schema_version": 1,
                "pipeline": pipeline,
                "source_assets": kwargs.get("source_assets") or [],
                "search_audit": kwargs.get("search_audit") or [],
                "search_audit_summary": kwargs.get("search_audit_summary") or {},
                "stats": kwargs.get("stats") or {},
                "unique_assets": len(kwargs.get("source_assets") or []),
                "visual_timeline_summary": {"segment_count": 1},
            },
        ):
            core.write_broll_output_report(
                "main_manifest.json", scope=main_scope, timeline=[{"duration_seconds": 3}]
            )

            short_scope = core.begin_broll_output("short")
            engine.manifest.append({"asset_id": "short-asset"})
            engine.audit.append({"event": "short-search"})
            engine.stats["vertical"]["requested"] = 1
            engine.stats["vertical"]["success"] = 1
            core.write_broll_output_report(
                "short_manifest.json", scope=short_scope, timeline=[{"duration_seconds": 2}]
            )

            with tempfile.TemporaryDirectory() as folder:
                episode_path = os.path.join(folder, "episode.json")
                episode = core.write_broll_episode_report(episode_path)
                with open(episode_path, "r", encoding="utf-8") as handle:
                    serialized_episode = handle.read()
                self.assertTrue(serialized_episode.endswith("\n"))
                self.assertFalse(serialized_episode.endswith("\\n"))
                self.assertEqual(json.loads(serialized_episode)["output_count"], 2)
                audit = core.write_broll_audit_report(
                    os.path.join(folder, "audit.json"), episode
                )

        self.assertEqual(episode["output_count"], 2)
        self.assertEqual(set(episode["outputs"]), {"main", "short"})
        self.assertEqual(
            [item["asset_id"] for item in episode["source_assets"]],
            ["main-asset", "short-asset"],
        )
        self.assertEqual(
            [item["asset_id"] for item in episode["outputs"]["main"]["source_assets"]],
            ["main-asset"],
        )
        self.assertEqual(
            [item["asset_id"] for item in episode["outputs"]["short"]["source_assets"]],
            ["short-asset"],
        )
        self.assertEqual(set(audit["summary"]), {"main", "short"})
        self.assertEqual(
            [item["event"] for item in episode["outputs"]["main"]["search_audit"]],
            ["main-search"],
        )
        self.assertEqual(
            [item["event"] for item in episode["outputs"]["short"]["search_audit"]],
            ["short-search"],
        )
        self.assertEqual(set(audit["stats"]), {"main", "short"})
        self.assertEqual(
            [item["event"] for item in audit["outputs"]["main"]["search_audit"]],
            ["main-search"],
        )
        self.assertEqual(
            [item["event"] for item in audit["outputs"]["short"]["search_audit"]],
            ["short-search"],
        )

    def test_daily_and_mini_story_renderers_use_the_same_broll_core_api(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        sources = {
            "daily_main": (root / "media" / "main_renderer.py").read_text(encoding="utf-8"),
            "daily_shorts": (root / "media" / "short_renderer.py").read_text(encoding="utf-8"),
            "daily_orchestrator": (root / "build_and_upload.py").read_text(encoding="utf-8"),
            "mini_story": (root / "build_minimal_story.py").read_text(encoding="utf-8"),
        }
        for name, source in sources.items():
            self.assertIn("ProductionCore", source, name)
            self.assertNotRegex(
                source,
                r"broll_engine\.(?:reset_episode_rotation|get_episode_manifest|get_episode_audit|get_episode_stats|get_episode_audit_summary)",
                name,
            )
        self.assertIn("production_core.begin_episode(plan=production_plan)", sources["daily_main"])
        self.assertIn("production_core.begin_episode(plan=production_plan)", sources["mini_story"])
        self.assertIn("production_core.write_broll_output_report(", sources["daily_main"])
        self.assertIn("production_core.write_broll_output_report(", sources["daily_shorts"])
        self.assertLess(
            sources["daily_shorts"].index("finalize_short_output("),
            sources["daily_shorts"].index("production_core.write_broll_output_report("),
            "Daily Shorts must register its output only after shared finalization",
        )
        self.assertLess(
            sources["mini_story"].rindex("finalize_short_output("),
            sources["mini_story"].rindex("production_core.write_broll_output_report("),
            "Mini Story Shorts must register its output only after shared finalization",
        )
        self.assertIn("production_core.write_broll_output_report(", sources["mini_story"])
        self.assertIn('begin_broll_output("main")', sources["daily_main"])
        self.assertIn('begin_broll_output("short")', sources["daily_shorts"])
        self.assertIn('begin_broll_output("main")', sources["mini_story"])
        self.assertIn('begin_broll_output("short")', sources["mini_story"])
        self.assertIn("production_core.write_broll_episode_report(", sources["daily_orchestrator"])
        self.assertIn("production_core.write_broll_episode_report(", sources["mini_story"])
        self.assertIn("production_core.write_broll_audit_report(", sources["daily_orchestrator"])
        self.assertIn("production_core.write_broll_audit_report(", sources["mini_story"])
        self.assertNotIn("get_broll_scope(production_core.main_broll_scope)", sources["daily_orchestrator"])
        self.assertNotIn("get_broll_scope(production_core.short_broll_scope)", sources["daily_orchestrator"])


    def test_audio_assembly_preserves_order_path_policy_and_stream_copy(self):
        core = ProductionCore("daily")
        with tempfile.TemporaryDirectory() as directory:
            previous = os.getcwd()
            try:
                os.chdir(directory)
                names = ["intro_cut.mp3", "voice_001.mp3", "outro_pause.mp3"]
                for name in names:
                    with open(name, "wb") as handle:
                        handle.write(name.encode("utf-8"))

                calls = []

                def concat(manifest_path, output_path):
                    with open(manifest_path, encoding="utf-8") as handle:
                        calls.append((manifest_path, output_path, handle.read()))
                    with open(output_path, "wb") as handle:
                        handle.write(b"concatenated-audio")

                result = core.assemble_audio_segments(
                    names,
                    "audio_list.txt",
                    "episode.mp3",
                    absolute_paths=False,
                    concat=concat,
                    context="Daily Main",
                )
                self.assertEqual(
                    calls[0][2],
                    "file 'intro_cut.mp3'\n"
                    "file 'voice_001.mp3'\n"
                    "file 'outro_pause.mp3'\n",
                )
                self.assertEqual(result["segment_count"], 3)
                self.assertEqual(result["output_path"], "episode.mp3")
                self.assertEqual(result["output_size_bytes"], len(b"concatenated-audio"))

                story_core = ProductionCore("minimal_story")
                story_core.assemble_audio_segments(
                    names,
                    "story_audio.txt",
                    "story_audio.mp3",
                    absolute_paths=True,
                    concat=concat,
                    context="Mini Story",
                )
                expected_absolute = "".join(
                    f"file '{os.path.abspath(name)}'\n" for name in names
                )
                self.assertEqual(calls[1][2], expected_absolute)

                with self.assertRaises(FileNotFoundError):
                    core.assemble_audio_segments(
                        ["missing.mp3"],
                        "missing.txt",
                        "missing.mp3",
                        concat=concat,
                    )
                self.assertEqual(len(calls), 2)
            finally:
                os.chdir(previous)

if __name__ == "__main__":
    unittest.main()
