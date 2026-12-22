"""Cross-entry-point contracts and real FFmpeg smoke tests for the shared video core."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from media.avatar_compositor import mux_speaker_avatars
from media.ffmpeg_utils import mux_video_audio, verify_media_output
from PIL import Image


class SharedVideoPipelineContractTests(unittest.TestCase):
    def test_all_programmes_use_shared_audio_assembly_boundary(self):
        sources = {
            "daily_main": Path("media/main_renderer.py").read_text(encoding="utf-8"),
            "daily_short": Path("media/short_renderer.py").read_text(encoding="utf-8"),
            "mini_story": Path("build_minimal_story.py").read_text(encoding="utf-8"),
            "special_topic": Path("build_special_topic.py").read_text(encoding="utf-8"),
            "tutorial_main": Path("media/tutorial_episode.py").read_text(encoding="utf-8"),
            "tutorial_short": Path("media/tutorial_short.py").read_text(encoding="utf-8"),
        }
        for name, source in sources.items():
            token = "core.assemble_audio_segments(" if name == "mini_story" else "production_core.assemble_audio_segments("
            self.assertIn(token, source, name)

        self.assertIn('"audio_list.txt"', sources["daily_main"])
        self.assertIn('"podcast.mp3"', sources["daily_main"])
        self.assertIn('"short_audio_list.txt"', sources["daily_short"])
        self.assertIn('"short_audio.wav"', sources["daily_short"])
        self.assertIn('"pcm_s16le"', sources["daily_short"])
        self.assertIn('absolute_paths=True', sources["mini_story"])
        self.assertIn('concat_audio(page_audio, f"story_page_{page_index}.mp3", production_core)', sources["mini_story"])
        self.assertIn('concat_audio(all_audio, "story_voice.mp3", production_core)', sources["mini_story"])
        self.assertIn('"story_full_audio.mp3"', sources["mini_story"])
        self.assertIn('"podcast_topic.mp3"', sources["special_topic"])
        self.assertIn('"tutorial_audio.txt"', sources["tutorial_main"])
        self.assertIn('"tutorial.mp3"', sources["tutorial_main"])
        self.assertIn('"tutorial_short_audio.txt"', sources["tutorial_short"])
        self.assertIn('"tutorial_short.mp3"', sources["tutorial_short"])
        self.assertNotIn('concat_media("tutorial_audio.txt"', sources["tutorial_main"])
        self.assertNotIn('concat_media("tutorial_short_audio.txt"', sources["tutorial_short"])
        engine = Path("media_engine.py").read_text(encoding="utf-8")
        self.assertNotIn('_concat_media', engine)

    def test_special_topic_and_tutorial_use_shared_episode_assembly(self):
        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        tutorial = Path("media/tutorial_episode.py").read_text(encoding="utf-8")
        self.assertIn("from media.episode_assembly import assemble_episode_segments", special)
        self.assertIn("assemble_episode_segments(", special)
        self.assertIn('topic_segments.append(("intro.mp4", None))', special)
        self.assertIn('topic_segments.append(("outro.mp4", None))', special)
        self.assertIn('label="Special Topic main visual"', special)
        self.assertIn("from media.episode_assembly import assemble_episode_segments", tutorial)
        self.assertIn("assemble_episode_segments(", tutorial)
        self.assertIn('tutorial_segments.append(("outro.mp4", None))', tutorial)
        self.assertIn('label="Tutorial main visual"', tutorial)
        self.assertNotIn('_concat_media("topic_list.txt", "topic_base.mp4")', special)
        self.assertNotIn('_concat_media("tutorial_video.txt", "tutorial_visual.mp4")', tutorial)

    def test_tutorial_shorts_use_shared_portrait_finalizer(self):
        tutorial_short = Path("media/tutorial_short.py").read_text(encoding="utf-8")
        self.assertIn("from media.short_output import finalize_short_output", tutorial_short)
        self.assertIn("short_finalization = finalize_short_output(", tutorial_short)
        self.assertIn('outro_path="tutorial_short_outro.mp4"', tutorial_short)
        self.assertIn("width=1080", tutorial_short)
        self.assertIn("height=1920", tutorial_short)
        self.assertNotIn("normalize_short_audio_for_concat(", tutorial_short)
        self.assertNotIn("create_short_outro_video(", tutorial_short)

    def test_tutorial_publish_bundle_reuses_production_core_broll_report(self):
        tutorial = Path("media/tutorial_episode.py").read_text(encoding="utf-8")
        entry = Path("build_special_topic.py").read_text(encoding="utf-8")
        self.assertIn(
            'production_core.write_broll_episode_report(\n        "tutorial_broll_manifest.json"',
            tutorial,
        )
        self.assertIn('"broll_credits": tutorial_broll_credits', tutorial)
        self.assertIn(
            'format_broll_attribution(\n        production_core.get_broll_manifest()',
            tutorial,
        )
        self.assertNotIn("write_broll_report(", entry)
        self.assertNotIn("broll_engine.get_episode_manifest()", entry)
        self.assertIn('rendered.get("broll_credits", "")', entry)
        self.assertIn('pipeline_type="tutorial"', entry)

    def test_tutorial_broll_report_consolidation_keeps_daily_and_mini_story_lifecycles(self):
        daily_renderer = Path("media/main_renderer.py").read_text(encoding="utf-8")
        daily_entry = Path("build_and_upload.py").read_text(encoding="utf-8")
        story = Path("build_minimal_story.py").read_text(encoding="utf-8")
        self.assertIn("production_core.finalize_narrated_output(", daily_renderer)
        self.assertIn("production_core.finalize_narrated_output(", story)
        self.assertIn("production_core.write_broll_output_report(", daily_renderer)
        self.assertIn("production_core.audit_outputs(", daily_entry)
        self.assertIn("production_core.write_broll_episode_report(", daily_entry)
        self.assertIn("production_core.audit_outputs(", story)
        self.assertIn("production_core.write_broll_episode_report(", story)
        self.assertIn("render_optional_output(", daily_entry)
        self.assertIn("render_optional_output(", story)

    def test_release_preview_publisher_uses_shared_youtube_orchestrator(self):
        preview = Path("publish_preview_to_youtube.py").read_text(encoding="utf-8")
        uploader = Path("youtube_uploader.py").read_text(encoding="utf-8")
        self.assertIn("youtube_uploader.upload_episode_outputs(", preview)
        self.assertIn("engagement_comment=bundle.get", preview)
        self.assertNotIn("append_ledger_url", preview)
        self.assertIn("short_video_path=short_path", preview)
        self.assertNotIn("youtube_uploader._insert_video(", preview)
        self.assertNotIn("youtube_uploader.upload_thumbnail(", preview)
        self.assertIn("engagement_comment=None", uploader)
        self.assertNotIn("append_ledger_url", uploader)
        self.assertIn('replace("{short_main_url}"', uploader)

    def test_special_topic_uses_shared_youtube_publishing_lifecycle(self):
        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        uploader = Path("youtube_uploader.py").read_text(encoding="utf-8")
        self.assertIn("youtube_uploader.build_youtube_client(default=True)", special)
        self.assertIn("youtube_uploader.upload_episode_outputs(", special)
        self.assertIn('privacy_status="unlisted"', special)
        self.assertIn("publish_engagement=False", special)
        self.assertIn("add_to_playlist=False", special)
        self.assertIn('main_asset="Special Topic"', special)
        self.assertIn('main_thumbnail_asset="專題縮圖"', special)
        self.assertNotIn("youtube.videos().insert(", special)
        self.assertNotIn("MediaFileUpload(", special)
        self.assertNotIn("Credentials(", special)
        self.assertNotIn('build("youtube"', special)
        self.assertIn("privacy_status=privacy_status", uploader)
        self.assertIn("if publish_engagement:", uploader)
        self.assertIn("if add_to_playlist:", uploader)

    def test_all_four_programmes_use_shared_youtube_upload_lifecycle(self):
        daily = Path("build_and_upload.py").read_text(encoding="utf-8")
        story = Path("build_minimal_story.py").read_text(encoding="utf-8")
        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        uploader = Path("youtube_uploader.py").read_text(encoding="utf-8")
        tutorial_upload = uploader[uploader.index("def upload_tutorial_video("):]
        self.assertIn("youtube_uploader.upload_episode_outputs(", daily)
        self.assertIn("youtube_uploader.upload_episode_outputs(", story)
        self.assertIn("youtube_uploader.upload_episode_outputs(", special)
        self.assertIn("youtube_uploader.upload_tutorial_video(", special)
        self.assertIn("result = upload_episode_outputs(", tutorial_upload)
        self.assertNotIn("_insert_video(", tutorial_upload)
        self.assertNotIn("upload_short_video(", tutorial_upload)
        self.assertIn('main_asset="教學長片"', tutorial_upload)
        self.assertIn('main_thumbnail_asset="教學縮圖"', tutorial_upload)
        self.assertIn('short_upload_asset="教學Shorts"', tutorial_upload)
        self.assertIn("playlist_after_shorts=True", tutorial_upload)
        self.assertIn("create_playlist_if_missing=True", tutorial_upload)

    def test_all_four_main_programmes_use_shared_narrated_output_finalizer(self):
        for path in (
            "media/main_renderer.py",
            "build_minimal_story.py",
            "build_special_topic.py",
            "media/tutorial_episode.py",
        ):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("production_core.finalize_narrated_output(", source, path)
        core = Path("media/production_core.py").read_text(encoding="utf-8")
        self.assertIn("reaction_report_pipeline=None", core)
        self.assertIn("report_pipeline=reaction_report_pipeline", core)

    def test_all_four_programmes_use_shared_scene_execution_boundary(self):
        renderers = {
            "media/main_renderer.py": ("daily-", "production_core.render_scene("),
            "build_minimal_story.py": ("story-", "production_core.render_scene("),
            "build_special_topic.py": ("special-topic-", "production_core.render_scene("),
            "media/tutorial_episode.py": ("tutorial-", "production_core.render_scene("),
        }
        for path, tokens in renderers.items():
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn(tokens[1], source, path)
        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        tutorial = Path("media/tutorial_episode.py").read_text(encoding="utf-8")
        self.assertIn('output_path=f"topic_p{index}.mp4"', special)
        self.assertIn('output_path=f"tutorial_p{index}.mp4"', tutorial)
        self.assertIn('context="special_topic"', special)
        self.assertIn('context="tutorial_main"', tutorial)

    def test_daily_and_mini_story_use_shared_scene_execution_boundary(self):
        daily = Path("media/main_renderer.py").read_text(encoding="utf-8")
        story = Path("build_minimal_story.py").read_text(encoding="utf-8")
        core = Path("media/production_core.py").read_text(encoding="utf-8")
        self.assertIn("production_core.render_scene(", daily)
        self.assertIn("production_core.render_scene(", story)
        self.assertIn('f"daily-{idx:03d}"', daily)
        self.assertIn('f"story-{i + 1:03d}"', story)
        self.assertIn('with StageTimer(\n            "scene_render"', core)
        self.assertIn("ensure_nonempty_file(", core)

    def test_shared_scene_execution_boundary_requires_a_real_output_file(self):
        from media.production_core import ProductionCore
        core = ProductionCore("daily")
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "scene.mp4")
            def render():
                with open(output, "wb") as handle:
                    handle.write(b"scene")
            self.assertEqual(
                core.render_scene("daily-001", render, output_path=output),
                output,
            )
            with self.assertRaises((FileNotFoundError, RuntimeError)):
                core.render_scene(
                    "daily-002", lambda: None,
                    output_path=os.path.join(directory, "missing.mp4"),
                )

    def test_daily_and_mini_story_route_scene_assets_through_production_core(self):
        paths = (
            "media/main_renderer.py",
            "media/short_renderer.py",
            "build_minimal_story.py",
        )
        for path in paths:
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("production_core.resolve_scene_asset(", source, path)
            self.assertNotIn("broll_engine.fetch_pixabay_broll_reel(", source, path)

    def test_all_four_programmes_build_the_same_neutral_production_plan(self):
        plan = Path("media/production_plan.py").read_text(encoding="utf-8")
        tutorial = Path("media/tutorial_episode.py").read_text(encoding="utf-8")
        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        self.assertIn("def from_daily(", plan)
        self.assertIn("def from_story(", plan)
        self.assertIn("def from_special_topic(", plan)
        self.assertIn("def from_tutorial(", plan)
        self.assertIn("ProductionPlan.from_tutorial(tutorial, cards)", tutorial)
        self.assertIn("begin_episode(plan=production_plan)", tutorial)
        self.assertIn("ProductionPlan.from_special_topic(", special)
        self.assertIn("begin_episode(plan=production_plan)", special)

    def test_special_topic_and_tutorial_plans_validate_their_native_inputs(self):
        from media.production_plan import ProductionPlan

        special = ProductionPlan.from_special_topic(
            [("研究背景", {}, {}), ("市場影響", {}, {})],
            [("女", "先看這次事件的背景。"), ("男", "再看市場影響。")],
            title="Special Topic", coin_code="BTC",
        )
        tutorial = ProductionPlan.from_tutorial(
            {"title": "風險管理入門"},
            [
                {"title": "風險定義", "layout": "evidence",
                 "lines": [{"role": "女", "text": "風險不是單一價格。"}]},
                {"title": "部位控制", "layout": "process",
                 "lines": [{"role": "男", "text": "先設定可承受損失。"}]},
            ],
        )
        self.assertIs(special.validate_for("special_topic"), special)
        self.assertIs(tutorial.validate_for("tutorial"), tutorial)
        self.assertEqual((special.scene_count, special.narration_segment_count), (2, 2))
        self.assertEqual((tutorial.scene_count, tutorial.narration_segment_count), (2, 2))
        self.assertEqual(special.summary()["qa_profile"], "special_topic")
        self.assertEqual(tutorial.summary()["qa_profile"], "tutorial")

    def test_daily_mini_story_and_tutorial_share_browser_recording_lifecycle(self):
        for path in (
            "media/slide_capture.py", "media/story_capture.py",
            "media/tutorial_render.py", "media/tutorial_short.py",
        ):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("from media.browser_capture import BrowserVideoCapture", source)
            self.assertIn("with BrowserVideoCapture(", source)
        helper = Path("media/browser_capture.py").read_text(encoding="utf-8")
        self.assertIn("self.browser.new_context(", helper)
        self.assertIn("self.video.path()", helper)
        self.assertIn("self._temporary_directory.cleanup()", helper)
        tutorial_render = Path("media/tutorial_render.py").read_text(encoding="utf-8")
        tutorial_short = Path("media/tutorial_short.py").read_text(encoding="utf-8")
        self.assertIn("recording_path = capture.close()", tutorial_render)
        self.assertIn("recording_path = capture.close()", tutorial_short)
        self.assertNotIn("browser.new_context(", tutorial_render)
        self.assertNotIn("browser.new_context(", tutorial_short)

    def test_daily_and_mini_story_build_the_same_neutral_production_plan(self):
        daily = Path("media/main_renderer.py").read_text(encoding="utf-8")
        story = Path("build_minimal_story.py").read_text(encoding="utf-8")
        core = Path("media/production_core.py").read_text(encoding="utf-8")
        self.assertIn("ProductionPlan.from_daily(", daily)
        self.assertIn("ProductionPlan.from_story(", story)
        self.assertIn("begin_episode(plan=production_plan)", daily)
        self.assertIn("begin_episode(plan=production_plan)", story)
        self.assertLess(
            daily.index("ProductionPlan.from_daily("),
            daily.index("production_core.begin_episode(plan=production_plan)"),
        )
        self.assertIn("validator(self.pipeline)", core)

    def test_daily_and_mini_story_shorts_share_browser_capture_lifecycle(self):
        daily = Path("media/short_renderer.py").read_text(encoding="utf-8")
        story = Path("build_minimal_story.py").read_text(encoding="utf-8")
        self.assertIn("from media.browser_capture import BrowserVideoCapture", daily)
        self.assertIn("from media.browser_capture import BrowserVideoCapture", story)
        self.assertIn("with BrowserVideoCapture(", daily)
        self.assertIn("with BrowserVideoCapture(", story)
        self.assertIn("recording_path = capture.close()", daily)
        self.assertIn("recording_path = capture.close()", story)

    def test_mini_story_shorts_use_shared_ordered_segment_assembly(self):
        story = Path("build_minimal_story.py").read_text(encoding="utf-8")
        self.assertIn("short_clip_entries", story)
        self.assertIn('label="Mini Story Shorts"', story)
        self.assertIn('"story_short_base.mp4"', story)
        self.assertIn("assemble_episode_segments(", story)

    def test_daily_and_mini_story_use_one_shared_shorts_finalizer(self):
        for path in ("media/short_renderer.py", "build_minimal_story.py"):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("finalize_short_output(", source, path)
        helper = Path("media/short_output.py").read_text(encoding="utf-8")
        self.assertIn("expected_dimensions=(int(width), int(height))", helper)
        self.assertIn("create_short_outro_video(", helper)
        self.assertIn("normalize_short_audio_for_concat(", helper)

    def test_daily_and_mini_story_route_post_render_qa_through_production_core(self):
        daily = Path("build_and_upload.py").read_text(encoding="utf-8")
        story = Path("build_minimal_story.py").read_text(encoding="utf-8")
        core = Path("media/production_core.py").read_text(encoding="utf-8")
        for source in (daily, story):
            self.assertIn("production_core.audit_outputs(", source)
            self.assertNotIn("attach_output_validation(", source)
        self.assertIn("def audit_outputs(", core)
        self.assertIn("attach_output_validation(", core)
        self.assertIn("self._record_output_validation(", core)

    def test_daily_and_mini_story_use_shared_episode_upload_orchestrator(self):
        daily = Path("build_and_upload.py").read_text(encoding="utf-8")
        story = Path("build_minimal_story.py").read_text(encoding="utf-8")
        uploader = Path("youtube_uploader.py").read_text(encoding="utf-8")
        self.assertIn("upload_episode_outputs(", daily)
        self.assertIn("upload_episode_outputs(", story)
        self.assertIn("def upload_episode_outputs(", uploader)
        self.assertIn("short_video_id = upload_short_video(", uploader)
        self.assertIn("main_video_id = upload_main_video(", uploader)

    def test_daily_and_mini_story_share_episode_segment_assembly(self):
        daily = Path("media/main_renderer.py").read_text(encoding="utf-8")
        story = Path("build_minimal_story.py").read_text(encoding="utf-8")
        helper = Path("media/episode_assembly.py").read_text(encoding="utf-8")
        self.assertIn("assemble_episode_segments(", daily)
        self.assertIn("assemble_episode_segments(", story)
        self.assertIn("write_concat_manifest(normalized, manifest_path)", helper)
        self.assertIn("concat(manifest_path, output_path)", helper)
        self.assertIn("ensure_nonempty_file(output_path", helper)
        # Daily keeps concat-demuxer stream-copy timing; Mini Story keeps its
        # frame-derived per-scene durations. Shared assembly must not erase either.
        # Daily 片段清單改由 _slide_clips 組裝，時長仍為 None
        # （concat demuxer stream-copy timing 不變）。
        self.assertIn('_slide_clips = [f"p{i}.mp4"', daily)
        self.assertIn("episode_segments.extend((path, None) for path in _slide_clips)", daily)
        self.assertIn("(fn, frame_count / FPS)", story)

    def test_special_topic_routes_tts_through_production_core(self):
        source = Path("build_special_topic.py").read_text(encoding="utf-8")
        core = Path("media/production_core.py").read_text(encoding="utf-8")
        self.assertIn("def synthesize_dialogues(dialogues, production_core):", source)
        self.assertIn("return production_core.synthesize_segments(", source)
        self.assertIn("results = synthesize_dialogues(dialogues, production_core)", source)
        self.assertNotIn("from media.tts import synthesize_segments", source)
        self.assertIn("SPECIAL_TOPIC_TTS_PROFILE = CHANNEL_TTS_PROFILE", source)
        self.assertIn("pronounce_text=presentation.pronounce_for_tts", source)
        self.assertIn("write_voice_delivery_audit(", source)
        self.assertIn("CHANNEL_TTS_PROFILE", source)
        self.assertIn("def synthesize_segments(self, items, synthesize_one", core)
        self.assertLess(
            source.index('production_core = ProductionCore("special_topic"'),
            source.index("results = synthesize_dialogues(dialogues, production_core)"),
        )

    def test_other_programmes_keep_using_the_same_shared_broll_policy(self):
        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        special_run = special[special.index("def run_coin_special():"):special.index(chr(10) + "def _load_json(")]
        self.assertIn("production_core.resolve_scene_asset(", special_run)
        self.assertNotIn("fetch_broll_reel(", special_run)
        self.assertNotIn("broll_engine.fetch_pixabay_broll_reel(", special_run)
        self.assertIn('production_core.begin_broll_output("main")', special_run)
        self.assertIn("production_core.write_broll_output_report(", special_run)
        self.assertIn("production_core.write_broll_episode_report(", special_run)
        self.assertIn("production_core.write_broll_audit_report(", special_run)
        self.assertNotIn("write_broll_report(", special_run)
        self.assertNotIn("get_episode_stats(", special_run)
        self.assertNotIn("get_episode_manifest(", special_run)
        for path in ("media/tutorial_episode.py", "media/tutorial_short.py"):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("production_core.resolve_scene_asset(", source, path)
            self.assertNotIn("fetch_broll_reel(", source, path)

    def test_daily_and_mini_story_share_the_production_execution_core(self):
        contracts = {
            "media/main_renderer.py": (
                "production_core.synthesize_segments(",
                "production_core.append_narration_segment(",
                "production_core.resolve_scene_asset(",
                "production_core.finalize_narrated_output(",
            ),
            "build_minimal_story.py": (
                "production_core.synthesize_grouped_segments(",
                "production_core.append_narration_segment(",
                "production_core.resolve_scene_asset(",
                "production_core.finalize_narrated_output(",
                "production_core.render_optional_output(",
            ),
            "media/short_renderer.py": (
                "production_core.synthesize_segments(",
                "production_core.resolve_scene_asset(",
            ),
        }
        for path, tokens in contracts.items():
            source = Path(path).read_text(encoding="utf-8")
            for token in tokens:
                self.assertIn(token, source, f"{path}: {token}")
        daily_entry = Path("build_and_upload.py").read_text(encoding="utf-8")
        story_entry = Path("build_minimal_story.py").read_text(encoding="utf-8")
        self.assertIn('ProductionCore("daily", broll_engine=broll_engine)', daily_entry)
        self.assertIn('ProductionCore("minimal_story", broll_engine=broll_engine)', story_entry)
        self.assertIn("production_core=production_core", daily_entry)
        self.assertIn("production_core=production_core", story_entry)

    def test_all_video_formats_use_shared_single_line_subtitle_timing(self):
        paths = (
            "media/main_renderer.py",
            "media/short_renderer.py",
            "media/broadcast_subtitles.py",
            "media/tutorial_short.py",
            "media/story_subtitles.py",
            "build_special_topic.py",
        )
        for path in paths:
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("allocate_single_line_caption_events", source, path)
        story = Path("media/story_subtitles.py").read_text(encoding="utf-8")
        self.assertIn("WrapStyle: 2", story)
        self.assertIn(r"\\q2", story)
        self.assertNotIn(r"\\N", story)
        minimal = Path("build_minimal_story.py").read_text(encoding="utf-8")
        self.assertNotIn("max_lines=2", minimal)

    def test_all_main_and_short_programs_use_shared_narration_clock(self):
        for path in (
            "media/main_renderer.py",
            "media/short_renderer.py",
            "build_minimal_story.py",
            "build_special_topic.py",
            "media/tutorial_episode.py",
            "media/tutorial_short.py",
        ):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("NarrationTimeline", source, path)
        minimal = Path("build_minimal_story.py").read_text(encoding="utf-8")
        tutorial_short = Path("media/tutorial_short.py").read_text(encoding="utf-8")
        # Mini Story Shorts use measured per-utterance TTS durations, not the old incremental short_timeline variable.
        self.assertIn("def assign_story_short_timing(", minimal)
        self.assertIn("clock += dur", minimal)
        self.assertIn('"start_seconds": round(clock, 3)', minimal)
        self.assertIn("prepared = assign_story_short_timing(", minimal)
        self.assertIn('if abs(float(prepared["total"]) - short_total) > 0.05:', minimal)
        self.assertIn('short_narration_segments = list(prepared["narration_segments"])', minimal)
        self.assertIn("short_segment_times", tutorial_short)

    def test_every_renderer_exports_real_tts_intervals_for_shared_av_alignment(self):
        paths = (
            "media/main_renderer.py",
            "media/short_renderer.py",
            "build_minimal_story.py",
            "build_special_topic.py",
            "media/tutorial_episode.py",
            "media/tutorial_short.py",
        )
        for path in paths:
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("narration_segments", source, path)
        policy = Path("media/broll_policy.py").read_text(encoding="utf-8")
        timeline = Path("media/visual_timeline.py").read_text(encoding="utf-8")
        self.assertIn("build_narration_visual_alignment", policy)
        self.assertIn("tts_segment_interval_overlap", timeline)
        orchestrator = Path("scripts/orchestrator.py").read_text(encoding="utf-8")
        self.assertIn("narration_visual_subtitle_alignment", orchestrator)
        broadcast = Path("media/broadcast_subtitles.py").read_text(encoding="utf-8")
        self.assertIn("return subtitle_timeline", broadcast)

    def test_every_format_reserves_a_physical_twenty_percent_footer(self):
        compositor = Path("media/avatar_compositor.py").read_text(encoding="utf-8")
        # 2026-12-13：底部 20% 裁切＋底色補回已刻意移除——舊寫法毀掉 Hook 卡
        # 免責行／品牌行／底邊金框（成片 f_1.jpg 底部兩行與底框完全消失）。
        # 作用中的裁切必須不存在；只剩移除說明註解提到舊寫法。取代機制是
        # 頭像置中於底部 20% footer 區，不裁切畫面。
        crop_lines = [
            line for line in compositor.splitlines()
            if "crop=iw:trunc(ih*0.8/2)*2:0:0" in line
        ]
        self.assertTrue(
            crop_lines
            and all(line.strip().startswith("#") for line in crop_lines),
            "destructive 20% footer crop must only appear in the removal comment",
        )
        self.assertNotIn("pad=iw:ih*1.25:0:0:color=0x090d16", compositor)
        # 2026-12-22：橫式主持放大 310px 改由 host_layout 計算
        # （footer 錨定＋底邊留邊），直式仍用 footer 置中。
        self.assertIn("def host_layout(", compositor)
        self.assertGreaterEqual(
            compositor.count("footer_top = round"), 2)
        self.assertIn("ass='{subtitle}'[v_sub]", compositor)
        self.assertIn("subtitle_path=None", compositor)

        daily_short = Path("media/short_renderer.py").read_text(encoding="utf-8")
        self.assertIn("height:20%", daily_short)
        self.assertIn("height:80%", daily_short)
        # Shorts 面板放大：top 14% + max-height 62% = 76%，仍在
        # 底部 20% footer（80%）之上；舊 25%/47% 期待過時。
        self.assertIn("max-height:62%", daily_short)
        self.assertIn("shorts_subtitle_baseline_y(SHORT_VIDEO_HEIGHT)", daily_short)
        self.assertIn('panel.style.setProperty("max-height", "62%", "important")', daily_short)
        self.assertIn('panel.style.setProperty("top", "14%", "important")', daily_short)
        self.assertNotIn("pos(540,1902)", daily_short)
        self.assertIn("avatar.cat", daily_short)
        self.assertIn("avatar.dog", daily_short)

        tutorial_short = Path("media/tutorial_short.py").read_text(encoding="utf-8")
        self.assertIn("height:80%", tutorial_short)
        self.assertIn("bottom:48px", tutorial_short)
        self.assertIn("inset:0 0 20%", tutorial_short)

        minimal_short = Path("build_minimal_story.py").read_text(encoding="utf-8")
        self.assertIn("subtitle_path=subtitle_path", minimal_short)
        self.assertIn("subtitle_path=short_ass_path", minimal_short)
        self.assertIn("max_width=W - 200, margin_v=18", minimal_short)
        self.assertIn("baseline_y=shorts_subtitle_baseline_y(H)", minimal_short)
        self.assertIn("shorts_subtitle_baseline_y(1920)", tutorial_short)
        short_output = Path("media/short_output.py").read_text(encoding="utf-8")
        self.assertIn("expected_dimensions=(int(width), int(height))", short_output)
        self.assertIn("finalize_short_output(", daily_short)
        self.assertIn("finalize_short_output(", minimal_short)
        self.assertIn("expected_dimensions=(1080, 1920)", tutorial_short)
        self.assertIn("subtitle_safe_area", daily_short)
        self.assertIn("subtitle_safe_area", tutorial_short)
        self.assertIn("subtitle_safe_area", minimal_short)
        self.assertIn("不使用橫式素材硬裁切", minimal_short)

    def test_landscape_slides_use_transparent_80_percent_stage_without_case_file_label(self):
        slide_renderer = Path("media/slide_renderer.py").read_text(encoding="utf-8")
        self.assertIn("height:76% !important; max-height:76% !important", slide_renderer)
        self.assertIn("background:transparent !important; background-image:none !important", slide_renderer)
        self.assertIn(
            '.slide-stage.style-investigation h1::before {{ content:none !important; display:none !important; }}',
            slide_renderer,
        )

    def test_host_composition_is_owned_by_shared_compositor(self):
        daily = Path("media/main_renderer.py").read_text(encoding="utf-8")
        minimal = Path("build_minimal_story.py").read_text(encoding="utf-8")
        minimal_short = Path("build_minimal_story.py").read_text(encoding="utf-8")
        self.assertIn("story_short_host_reactions.json", minimal_short)
        compositor = Path("media/avatar_compositor.py").read_text(encoding="utf-8")
        self.assertIn('dependencies["mux_speaker_avatars"]', daily)
        self.assertIn("_mux_speaker_avatars(", minimal)
        self.assertIn("_mux_vertical_speaker_avatars(", minimal)
        self.assertIn("def mux_speaker_avatars(", compositor)
        self.assertIn("def mux_vertical_speaker_avatars(", compositor)

    def test_podcast_programs_share_contextual_mascot_reaction_scheduling(self):
        shared_main_contracts = {
            "media/main_renderer.py": "main_host_reactions.json",
            "build_minimal_story.py": "story_host_reactions.json",
        }
        for path, report_name in shared_main_contracts.items():
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("production_core.finalize_narrated_output(", source, path)
            self.assertIn(report_name, source, path)

        shared_short_contracts = {
            "media/short_renderer.py": "daily_short_host_reactions.json",
            "build_minimal_story.py": "story_short_host_reactions.json",
        }
        for path, report_name in shared_short_contracts.items():
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("production_core.schedule_reactions(", source, path)
            self.assertNotIn("build_reaction_intervals", source, path)
            self.assertNotIn("write_reaction_report", source, path)
            self.assertIn(report_name, source, path)

        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        self.assertIn("production_core.finalize_narrated_output(", special)
        self.assertIn('reaction_report_path="topic_host_reactions.json"', special)
        self.assertIn('reaction_report_pipeline="special_topic"', special)
        self.assertIn("shutil.copyfile(source, target)", special)
        self.assertNotIn("production_core.schedule_reactions(", special)
        self.assertNotIn("update_integrity_report(", special)
        self.assertNotIn("build_reaction_intervals", special)
        self.assertNotIn("write_reaction_report", special)
        self.assertIn('ProductionCore("special_topic", broll_engine=broll_engine)', special)
        self.assertIn("production_core.begin_episode(plan=production_plan)", special)
        self.assertIn("production_core.audit_outputs(", special)
        self.assertNotIn("attach_output_validation(", special)

        tutorial_main = Path("media/tutorial_episode.py").read_text(encoding="utf-8")
        self.assertIn("production_core.finalize_narrated_output(", tutorial_main)
        self.assertIn('reaction_report_path="tutorial_host_reactions.json"', tutorial_main)
        self.assertIn('reaction_report_pipeline="tutorial_main"', tutorial_main)
        self.assertNotIn("production_core.schedule_reactions(", tutorial_main)
        self.assertIn("production_core.audit_outputs(", tutorial_main)
        self.assertNotIn("attach_output_validation(", tutorial_main)
        self.assertIn("production_core.write_broll_output_report(", tutorial_main)
        self.assertNotIn("write_broll_report(", tutorial_main)
        self.assertIn("production_core.resolve_scene_asset(", tutorial_main)
        self.assertNotIn("fetch_broll_reel(", tutorial_main)

        tutorial_short = Path("media/tutorial_short.py").read_text(encoding="utf-8")
        self.assertIn("production_core.schedule_reactions(", tutorial_short)
        self.assertNotIn("build_reaction_intervals", tutorial_short)
        self.assertNotIn("write_reaction_report", tutorial_short)
        self.assertIn('"tutorial_short_host_reactions.json"', tutorial_short)
        self.assertIn("production_core.audit_outputs(", tutorial_short)
        self.assertNotIn("attach_output_validation(", tutorial_short)
        self.assertIn("production_core.write_broll_output_report(", tutorial_short)
        self.assertNotIn("write_broll_report(", tutorial_short)
        self.assertIn("production_core.resolve_scene_asset(", tutorial_short)
        self.assertNotIn("fetch_broll_reel(", tutorial_short)

        tutorial_entry = Path("media_engine.py").read_text(encoding="utf-8")
        self.assertIn('ProductionCore("tutorial", broll_engine=broll_engine)', tutorial_entry)
        self.assertIn("production_core=production_core", tutorial_entry)
        self.assertIn("production_core.begin_episode(plan=production_plan)", Path("media/tutorial_episode.py").read_text(encoding="utf-8"))

        core = Path("media/production_core.py").read_text(encoding="utf-8")
        self.assertIn("def schedule_reactions(", core)
        self.assertIn("self.schedule_reactions(", core)
        self.assertIn("build_reaction_intervals", core)
        self.assertIn("write_reaction_report", core)
        compositor = Path("media/avatar_compositor.py").read_text(encoding="utf-8")
        # 驚訝／得意短片檔名集中在 media/host_expressions.py 對照表；
        # 合成器改由 reaction_asset_for／speaking_asset_for 解析，不再各自寫死檔名。
        self.assertIn("from media.host_expressions import", compositor)
        self.assertIn("reaction_asset_for", compositor)
        self.assertIn("speaking_asset_for", compositor)
        expressions = Path("media/host_expressions.py").read_text(encoding="utf-8")
        self.assertIn("cat_shocked_react.mp4", expressions)
        self.assertIn("dog_shocked_react.mp4", expressions)
        self.assertIn("cat_think_nod_smug_ez.mp4", expressions)
        self.assertIn("cat_think_nod_smug_ez.mp4", compositor)
        reactions = Path("media/emotional_reactions.py").read_text(encoding="utf-8")
        self.assertIn("cat_nod_smug", reactions)
        self.assertIn("cat_think_nod_smug_ez.mp4", reactions)
        for path in ("media/short_renderer.py", "media/tutorial_short.py"):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("cat_think_nod_smug_ez.mp4", source, path)
            self.assertIn("cat_nod_smug", source, path)
        self.assertIn("reaction_intervals=None", compositor)

    def test_daily_youtube_chapters_use_rendered_audio_timeline_not_script_estimates(self):
        entry = Path("build_and_upload.py").read_text(encoding="utf-8")
        renderer = Path("media/main_renderer.py").read_text(encoding="utf-8")
        self.assertNotIn("chapters_block", entry)
        self.assertNotIn('sdata.get("yt_chapters")', entry)
        # 第五輪：入口改經 assemble_daily_description 組裝（署名移到
        # v_desc 之後），仍須取用 renderer 的 v_desc（實際 TTS 時間軸
        # 章節），不得改用劇本估算的章節。
        self.assertIn('v_desc=main_render["v_desc"]', entry)
        self.assertIn("slide_start_times[slide_number]", renderer)
        self.assertIn("chapter_lines", renderer)
        self.assertIn("⏱️ 本集簡報章節", renderer)
        story = Path("build_minimal_story.py").read_text(encoding="utf-8")
        self.assertIn('lines.append("00:00 主題動畫片頭")', story)
        self.assertIn("依實際語音秒數", story)

    def test_every_publishing_pipeline_persists_ffprobe_output_validation(self):
        contracts = {
            "build_and_upload.py": (
                '"main_broll_manifest.json"',
                '"short_broll_manifest.json"',
                '"daily_broll_manifest.json"',
            ),
            "build_minimal_story.py": ('"story_broll_manifest.json"', '"story_main.mp4"', '"story_short.mp4"'),
            "build_special_topic.py": ('"topic_broll_manifest.json"', '"output_topic.mp4"'),
            "media/tutorial_episode.py": ('"tutorial_broll_manifest.json"', '"tutorial_main.mp4"'),
            "media/tutorial_short.py": ('"tutorial_short_broll_manifest.json"', '"tutorial_short.mp4"'),
        }
        core = Path("media/production_core.py").read_text(encoding="utf-8")
        self.assertIn("def audit_outputs(", core)
        self.assertIn("attach_output_validation(", core)
        for path, expected in contracts.items():
            source = Path(path).read_text(encoding="utf-8")
            if path in ("build_and_upload.py", "build_minimal_story.py", "build_special_topic.py"):
                self.assertIn("production_core.audit_outputs(", source, path)
                self.assertNotIn("attach_output_validation(", source, path)
            elif path in ("media/tutorial_episode.py", "media/tutorial_short.py"):
                self.assertIn("production_core.audit_outputs(", source, path)
                self.assertNotIn("attach_output_validation(", source, path)
            else:
                self.assertIn("attach_output_validation(", source, path)
            for token in expected:
                self.assertIn(token, source, path)

    # Daily/Shorts 共用統一語速 profile（1.16）；Mo 定版禁逐句
    # pitch/rate 情緒標記，SSML 只留自然停頓。
    def test_daily_main_and_shorts_use_explicit_1_2x_tts_profile(self):
        tts = Path("media/tts.py").read_text(encoding="utf-8")
        daily_main = Path("media/main_renderer.py").read_text(encoding="utf-8")
        daily_shorts = Path("media/short_renderer.py").read_text(encoding="utf-8")
        self.assertIn(
            'DAILY_TTS_PROFILE = {"speaking_rate": 1.16, "azure_rate_percent": 22}',
            tts,
        )
        self.assertIn("from media.tts import DAILY_TTS_PROFILE", daily_main)
        self.assertIn("voice_profile=DAILY_TTS_PROFILE", daily_main)
        self.assertIn("from media.tts import DAILY_TTS_PROFILE", daily_shorts)
        self.assertIn("voice_profile=DAILY_TTS_PROFILE", daily_shorts)
        # TTS cache identity includes resolved voice settings, including speaking_rate.
        self.assertIn('"chunks": chunks, "settings": settings', tts)

    def test_daily_1_2x_sync_uses_measured_audio_for_subtitles_and_slides(self):
        daily_main = Path("media/main_renderer.py").read_text(encoding="utf-8")
        daily_short = Path("media/short_renderer.py").read_text(encoding="utf-8")
        self.assertIn("expected_speech_duration = sum(float(dur)", daily_main)
        self.assertIn("validate_caption_timeline(", daily_main)
        self.assertIn("tolerance=0.025", daily_main)
        self.assertIn("compute_slide_reveal_timestamps(", daily_main)
        self.assertIn("short_audio_duration = concatenated_audio_duration", daily_short)
        self.assertIn("subtitle_time - short_audio_duration", daily_short)
        # 測試模式片長與口播對齊（2026-12-13 修復 run 49093969374：
        # 舊的 15.0 固定測試片長讓口播 6.4 秒後全是靜音）。
        self.assertIn("expected_short_duration = short_audio_duration", daily_short)
        self.assertNotIn("expected_short_duration = 15.0 if is_test", daily_short)
        self.assertIn("render_duration = short_audio_duration", daily_short)
        self.assertNotIn("render_duration = 15.0 if is_test", daily_short)


    def test_all_programme_tts_workers_use_the_shared_batch_service(self):
        contracts = {
            "media/main_renderer.py": "Daily Main",
            "media/short_renderer.py": "Daily Shorts",
            "media/tutorial_episode.py": "Tutorial Main",
            "media/tutorial_short.py": "Tutorial Shorts",
            "build_minimal_story.py": "Mini Story",
            "build_special_topic.py": "Coin Special",
        }
        for path, context in contracts.items():
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("synthesize_segments(", source, path)
            if path in ("media/tutorial_episode.py", "media/tutorial_short.py"):
                self.assertIn("production_core.synthesize_segments(", source, path)
            self.assertIn(context, source, path)
        tts = Path("media/tts.py").read_text(encoding="utf-8")
        self.assertIn("def synthesize_segments(", tts)
        self.assertIn("TTS segment count mismatch", tts)
    def test_final_validation_is_shared_across_publishable_outputs(self):
        for path in (
            "build_and_upload.py",
            "build_minimal_story.py",
            "build_special_topic.py",
            "media/main_renderer.py",
        ):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("verify_media_output", source, path)
        tutorial_main = Path("media/tutorial_episode.py").read_text(encoding="utf-8")
        tutorial_short = Path("media/tutorial_short.py").read_text(encoding="utf-8")
        self.assertIn("production_core.finalize_narrated_output(", tutorial_main)
        self.assertNotIn("verify_media_output(", tutorial_main)
        self.assertIn("finalize_short_output(", tutorial_short)
        self.assertNotIn("verify_media_output(", tutorial_short)
        short_source = Path("media/short_renderer.py").read_text(encoding="utf-8")
        short_output = Path("media/short_output.py").read_text(encoding="utf-8")
        self.assertIn("finalize_short_output(", short_source)
        self.assertIn("production_core.validate_output(", short_output)
        self.assertIn("expected_dimensions=(int(width), int(height))", short_output)
        for path in ("build_and_upload.py", "build_minimal_story.py"):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("production_core.get_output_validation(", source, path)

    def test_all_shorts_are_portrait_at_the_shared_media_and_upload_boundaries(self):
        ffmpeg_utils = Path("media/ffmpeg_utils.py").read_text(encoding="utf-8")
        production_core = Path("media/production_core.py").read_text(encoding="utf-8")
        uploader = Path("youtube_uploader.py").read_text(encoding="utf-8")
        preview = Path("publish_preview_to_youtube.py").read_text(encoding="utf-8")
        self.assertIn("expected_dimensions", ffmpeg_utils)
        self.assertIn('validation_options["expected_dimensions"] = expected_dimensions', production_core)
        self.assertIn("expected_dimensions=(1080, 1920)", uploader)
        self.assertIn("expected_dimensions=(1080, 1920)", preview)

    def test_minimal_shorts_never_fills_with_generic_broll_or_fails_on_optional_media(self):
        source = Path("build_minimal_story.py").read_text(encoding="utf-8")
        self.assertNotIn('["cryptocurrency technology", "financial market screens"]', source)
        self.assertIn("改用原生動態背景；不以無關素材補位", source)
        self.assertIn("_short_html(item[\"page\"], item[\"reveal\"], short_broll_path", source)

    def test_daily_main_and_shorts_persist_subtitle_timeline_qa(self):
        for path in ("media/main_renderer.py", "media/short_renderer.py"):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("subtitle_timeline", source, path)
            self.assertIn("subtitle_window", source, path)

    def test_special_topic_and_tutorial_shorts_persist_subtitle_timeline_qa(self):
        for path in ("build_special_topic.py", "media/tutorial_short.py"):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("subtitle_timeline", source, path)
            self.assertIn("subtitle_window", source, path)

    def test_minimal_story_persists_main_subtitle_timeline_qa(self):
        # 證據組裝抽到 media.story_qa_evidence（run 50941457994：補 ending
        # CTA 證據）；契約改驗接線＋helper 內容，不再驗舊 inline dict 字面。
        source = Path("build_minimal_story.py").read_text(encoding="utf-8")
        self.assertIn("extra=story_main_manifest_extra(", source)
        self.assertIn("subtitle_timeline=subtitle_events", source)
        helper = Path("media/story_qa_evidence.py").read_text(encoding="utf-8")
        self.assertIn('"subtitle_timeline": subtitle_timeline', helper)
        self.assertIn('"subtitle_window"', helper)
        self.assertIn('"ending"', helper)

    def test_optional_dca_data_and_chart_failures_do_not_block_daily_episode(self):
        source = Path("build_and_upload.py").read_text(encoding="utf-8")
        self.assertIn("market_data.fetch_optional_dca_data(", source)
        self.assertIn("DCA chart generation failed; omitting the optional DCA", source)
        self.assertIn('config["show_dca"] = False', source)
        self.assertIn('config["SLIDE_COUNT"] = 14', source)
        self.assertIn("else {}", source)

    def test_daily_shorts_writes_shared_broll_quality_manifest(self):
        source = Path("media/short_renderer.py").read_text(encoding="utf-8")
        self.assertIn("write_broll_output_report", source)
        self.assertIn('"short_broll_manifest.json"', source)
        self.assertIn('"daily_shorts"', source)
        self.assertIn('"native_fallback"', source)
        self.assertIn("short_broll_stats[\'missing_key\']", source)


    def test_daily_main_writes_visual_timeline_quality_manifest(self):
        source = Path("media/main_renderer.py").read_text(encoding="utf-8")
        self.assertIn("write_broll_output_report", source)
        self.assertIn('"main_broll_manifest.json"', source)
        self.assertIn('"daily_main"', source)
        self.assertIn('"duration_seconds"', source)
        self.assertIn('"reveal_count"', source)
        self.assertIn('"pixabay_time_coverage"', source)
        self.assertIn('"NarrationTimeline slide anchors + TTS durations"', source)

    def test_minimal_story_writes_absolute_visual_timeline(self):
        source = Path("build_minimal_story.py").read_text(encoding="utf-8")
        self.assertIn('"start_seconds"', source)
        self.assertIn('"end_seconds"', source)
        self.assertIn('"duration_seconds"', source)
        self.assertIn('"orientation": "horizontal"', source)
        self.assertIn('"source": (', source)
        self.assertIn('cached_broll_record.get("source")', source)
        self.assertIn('"Pixabay" if pixabay_seconds > 0 else "native_fallback"', source)
        self.assertLess(
            source.index("checkpoint.load_scene_entry"),
            source.index("production_core.resolve_scene_asset", source.index("checkpoint.load_scene_entry")),
        )
        self.assertIn("沿用已燒錄的視覺素材", source)
        self.assertIn('"pixabay_video_seconds"', source)
        self.assertIn('"pixabay_image_seconds"', source)
        self.assertIn('"native_fallback_seconds"', source)

    def test_special_topic_writes_absolute_visual_timeline_quality_manifest(self):
        source = Path("build_special_topic.py").read_text(encoding="utf-8")
        self.assertIn('"topic_broll_manifest.json"', source)
        self.assertIn('"special_topic"', source)
        self.assertIn('"start_seconds"', source)
        self.assertIn('"spoken_end_seconds"', source)
        self.assertIn('"duration_seconds"', source)
        self.assertIn('"pixabay_visual_seconds"', source)
        self.assertIn('"pixabay_time_coverage"', source)
        self.assertIn('"NarrationTimeline slide anchors + TTS durations"', source)
        self.assertIn('"source": "native_fallback"', source)


@unittest.skipUnless(
    shutil.which("ffmpeg") and shutil.which("ffprobe"),
    "FFmpeg/ffprobe are not installed in this environment",
)
class SharedVideoRenderSmokeTests(unittest.TestCase):
    def test_real_ffmpeg_mux_and_dual_host_compositor(self):
        with tempfile.TemporaryDirectory(prefix="shared_video_smoke_") as directory:
            previous_cwd = os.getcwd()
            try:
                os.chdir(directory)
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-f", "lavfi", "-i",
                        "color=c=0x101827:s=320x180:r=24:d=1",
                        "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "base.mp4",
                    ],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-f", "lavfi", "-i",
                        "sine=frequency=440:sample_rate=48000:duration=1",
                        "-c:a", "libmp3lame", "-b:a", "96k", "voice.mp3",
                    ],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )

                for name, rgba in (
                    ("cat_idle.png", (240, 170, 80, 255)),
                    ("cat_talk.png", (255, 210, 120, 255)),
                    ("dog_idle.png", (90, 160, 240, 255)),
                    ("dog_talk.png", (130, 200, 255, 255)),
                ):
                    Image.new("RGBA", (32, 32), rgba).save(name)

                with open("smoke.ass", "w", encoding="utf-8") as handle:
                    handle.write(
                        "[Script Info]\nScriptType: v4.00+\nPlayResX: 320\nPlayResY: 180\n\n"
                        "[V4+ Styles]\n"
                        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
                        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
                        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
                        "Style: Default,Arial,16,&H00FFFFFF,&H000000FF,&H00000000,"
                        "&H64000000,0,0,0,0,100,100,0,0,1,1,0,2,10,10,10,1\n\n"
                        "[Events]\n"
                        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
                        "MarginV, Effect, Text\n"
                    )

                duration = mux_video_audio(
                    "base.mp4", "voice.mp3", "mux_smoke.mp4",
                    video_filter="ass=smoke.ass",
                    fps=24, crf="28", preset="ultrafast",
                    audio_bitrate="96k",
                    expected_duration=1.0, tolerance=0.35,
                )
                self.assertGreater(duration, 0.5)

                mux_speaker_avatars(
                    "base.mp4", "voice.mp3", "host_smoke.mp4",
                    {"F": [(0.0, 0.5)], "M": [(0.5, 1.0)]},
                    0.0, 1.0,
                    create_speaker_avatars=lambda _talk_videos: {
                        "cat_idle": "cat_idle.png",
                        "cat_speaking": "cat_talk.png",
                        "dog_idle": "dog_idle.png",
                        "dog_speaking": "dog_talk.png",
                    },
                    video_fps=24,
                    video_crf="28",
                    subtitle_path="smoke.ass",
                    cat_position=(8, 100),
                    dog_position=(280, 100),
                    avatar_size=32,
                    audio_bitrate="96k",
                )
                from PIL import ImageDraw
                circle_mask = Image.new("L", (32, 32), 0)
                ImageDraw.Draw(circle_mask).ellipse((0, 0, 31, 31), fill=255)
                circle_mask.save("circle_mask.png")
                cat_nod_asset = os.path.join(previous_cwd, "cat_think_nod_smug_ez.mp4")
                self.assertTrue(os.path.isfile(cat_nod_asset), "cat nod reaction asset must be in the repository")
                shutil.copy2(cat_nod_asset, "cat_think_nod_smug_ez.mp4")
                for filename, color in (
                    ("cat_shocked_react.mp4", "red"),
                    ("dog_shocked_react.mp4", "blue"),
                ):
                    subprocess.run(
                        [
                            "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                            f"color=c={color}:s=64x64:r=24:d=1",
                            "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", filename,
                        ],
                        check=True, capture_output=True,
                    )
                mux_speaker_avatars(
                    "base.mp4", "voice.mp3", "host_reaction_smoke.mp4",
                    {"F": [(0.0, 0.5)], "M": [(0.5, 1.0)]},
                    0.0, 1.0,
                    create_speaker_avatars=lambda _talk_videos: {
                        "cat_idle": "cat_idle.png",
                        "cat_speaking": "cat_talk.png",
                        "dog_idle": "dog_idle.png",
                        "dog_speaking": "dog_talk.png",
                        "circle_mask": "circle_mask.png",
                    },
                    video_fps=24, video_crf="28", subtitle_path="smoke.ass",
                    cat_position=(8, 100), dog_position=(280, 100), avatar_size=32,
                    audio_bitrate="96k",
                    reaction_intervals={
                        "cat": [{"start": 0.1, "end": 0.4}],
                        "dog": [{"start": 0.6, "end": 0.9}],
                        "cat_nod_smug": [{"start": 0.2, "end": 0.5}],
                    },
                )
                reaction_duration = verify_media_output(
                    "host_reaction_smoke.mp4", expected_duration=1.0, tolerance=0.35
                )
                self.assertGreater(reaction_duration, 0.5)
                self.assertGreater(os.path.getsize("host_reaction_smoke.mp4"), 0)

                host_duration = verify_media_output(
                    "host_smoke.mp4", expected_duration=1.0, tolerance=0.35
                )
                self.assertGreater(host_duration, 0.5)
                self.assertGreater(os.path.getsize("host_smoke.mp4"), 0)
            finally:
                os.chdir(previous_cwd)

    def test_all_production_workflows_use_shared_environment_action(self):
        action = Path(".github/actions/prepare-production-environment/action.yml").read_text(encoding="utf-8")
        self.assertIn("using: composite", action)
        self.assertIn("inputs.asset-library-key", action)
        for required in ("assets/youtube_analytics_history.json", "history_db",
                         "assets/broll_history.json", "library.tar.gz.enc.hmac"):
            self.assertIn(required, action)
        self.assertNotIn("Restore CLIP visual model cache", action)
        for path in (
            ".github/workflows/render.yml",
            ".github/workflows/minimal_story.yml",
            ".github/workflows/special_topic.yml",
        ):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("./.github/actions/prepare-production-environment", source, path)
            self.assertIn("Restore CLIP visual model cache", source, path)
        tutorial_workflow = Path(".github/workflows/special_topic.yml").read_text(encoding="utf-8")
        self.assertNotIn("Restore latest YouTube audience analytics", tutorial_workflow)
        self.assertNotIn("Unlock reusable media assets", tutorial_workflow)
        self.assertIn("actions/cache@v4", Path(".github/workflows/render.yml").read_text(encoding="utf-8"))
        self.assertIn("actions/cache/restore@v4", Path(".github/workflows/minimal_story.yml").read_text(encoding="utf-8"))


    def test_all_shorts_renderers_use_shared_optional_render_and_qa_boundary(self):
        for path in (
            "build_and_upload.py",
            "build_minimal_story.py",
            "media/tutorial_episode.py",
        ):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("production_core.render_optional_output(", source, path)
            self.assertIn("validate=lambda", source, path)
        core = Path("media/production_core.py").read_text(encoding="utf-8")
        self.assertIn("validate=None, cleanup_paths=None", core)
        self.assertIn("for path in dict.fromkeys", core)



    def test_daily_visual_timeline_preserves_actual_video_and_image_broll_seconds(self):
        source = Path("media/main_renderer.py").read_text(encoding="utf-8")
        self.assertIn('"pixabay_video_seconds"', source)
        self.assertIn('"pixabay_image_seconds"', source)
        self.assertIn('asset.get("asset_type") == "image"', source)
        self.assertIn('**broll_type_timeline', source)

if __name__ == "__main__":
    unittest.main()
