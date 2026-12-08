"""Regression tests for the Mini Story integration helpers."""

import os
import tempfile
import unittest
from unittest.mock import patch

from media.story_slides import (
    _broll_background_html, _slide_html, resolve_story_visual_asset,
)
from media.story_capture import render_slide_video

import build_minimal_story
from scripts.prebuilt_story import _mascot_banter_metrics, load_prebuilt_story, source_sha256


class MiniStoryTranscriptIntegrationTests(unittest.TestCase):
    def test_broll_manifest_timeline_uses_absolute_narration_origin_after_intro(self):
        self.assertEqual(
            build_minimal_story._story_visual_timeline_origin([
                {"start": 15.048, "dur": 26.16},
                {"start": 41.208, "dur": 44.424},
            ]),
            15.048,
        )
        self.assertEqual(build_minimal_story._story_visual_timeline_origin([]), 0.0)

    def test_shorts_reuses_validated_main_scene_query_not_unchecked_ai_prompt(self):
        page = {
            "big": "量子電腦威脅比特幣網路",
            "lines": ["量子運算可能影響加密安全"],
            "visual_query": "bitcoin quantum computer laboratory, quantum processor research lab",
        }
        resolved = build_minimal_story._resolve_story_broll_query(page)
        self.assertEqual(
            resolved,
            "bitcoin quantum computer laboratory, quantum processor research lab",
        )
        page["visual_query"] = "luxury yacht ocean sunset"
        resolved = build_minimal_story._resolve_story_broll_query(page)
        self.assertNotEqual(resolved, "luxury yacht ocean sunset")
        self.assertTrue(resolved)

    def test_final_story_duration_gate_remains_strict(self):
        import inspect
        source = inspect.getsource(build_minimal_story.render_main_story)
        self.assertIn("tolerance=1.25", source)
        self.assertNotIn("soft_duration_tolerance", source)
        self.assertNotIn("tolerance=3.0", source)
        self.assertNotIn("tolerance=5.0", source)

    def test_outro_video_timeline_includes_pause_and_full_music_duration(self):
        self.assertEqual(build_minimal_story.OUTRO_TOTAL_DURATION, 12.0)
        import inspect
        source = inspect.getsource(build_minimal_story.render_main_story)
        self.assertIn("create_outro_audio(OUTRO_DURATION - OUTRO_PAUSE, OUTRO_PAUSE)", source)
        self.assertIn("create_outro_video(OUTRO_TOTAL_DURATION)", source)
        self.assertIn("expected_duration = dialogue_end + OUTRO_TOTAL_DURATION", source)

    def test_story_broll_background_renders_photo_as_image(self):
        with tempfile.TemporaryDirectory() as directory:
            image_path = os.path.join(directory, "pixabay-photo.jpg")
            with open(image_path, "wb") as handle:
                handle.write(b"\xff\xd8\xff" + (b"image-data" * 150))
            markup = _broll_background_html(image_path)
            self.assertIn('<img class="broll broll-image"', markup)
            self.assertIn("data:image/jpeg;base64,", markup)
            self.assertNotIn("<video", markup)

    def test_visual_panel_renders_photo_as_image(self):
        from media.visual_composition import build_visual_panel_markup
        with tempfile.TemporaryDirectory() as directory:
            image_path = os.path.join(directory, "pixabay-photo.jpg")
            with open(image_path, "wb") as handle:
                handle.write(b"\xff\xd8\xff" + (b"image-data" * 150))
            markup = build_visual_panel_markup(image_path, title="測試照片")
            self.assertIn("<img src=\"data:image/jpeg;base64,", markup)
            self.assertNotIn("<video", markup)

    def test_oversized_transcripts_require_chatgpt_prebuilt_package_without_runtime_ai(self):
        import inspect
        source = inspect.getsource(build_minimal_story.build_custom_story)
        self.assertIn("CHATGPT_MINI_STORY.json", source)
        self.assertIn("load_prebuilt_story(", source)
        self.assertIn("不會呼叫 Gemini", source)
        self.assertNotIn("script_writer.call_gemini(", source)

    def test_actual_tts_duration_gate_stops_overlong_render_before_browser_capture(self):
        self.assertEqual(build_minimal_story._max_story_narration_seconds(), 36.5 * 60)
        with patch.dict(os.environ, {"MINI_STORY_MAX_NARRATION_MINUTES": "32"}):
            self.assertEqual(build_minimal_story._max_story_narration_seconds(), 32 * 60)
        with patch.dict(os.environ, {"MINI_STORY_MAX_NARRATION_MINUTES": "invalid"}):
            with self.assertRaisesRegex(ValueError, "必須是數字"):
                build_minimal_story._max_story_narration_seconds()
        import inspect
        source = inspect.getsource(build_minimal_story.render_main_story)
        self.assertIn("_max_story_narration_seconds()", source)
        self.assertIn("停止昂貴的逐頁動畫渲染", source)


    def test_successful_tts_flushes_audio_before_later_page_assembly(self):
        from unittest.mock import Mock

        production_core = Mock()
        expected = [[(0, "story_line_0.mp3", "第一句", 2.0)]]
        production_core.synthesize_grouped_segments.return_value = expected
        checkpoint = Mock()

        result = build_minimal_story._synthesize_story_dialogue_with_checkpoint(
            production_core, [[("女", "第一句")]], checkpoint
        )

        self.assertEqual(result, expected)
        checkpoint.flush.assert_called_once_with(force=True)

    def test_partial_tts_failure_flushes_completed_checkpoint_audio(self):
        from unittest.mock import Mock

        production_core = Mock()
        production_core.synthesize_grouped_segments.side_effect = RuntimeError("TTS provider failed")
        checkpoint = Mock()

        with self.assertRaisesRegex(RuntimeError, "TTS provider failed"):
            build_minimal_story._synthesize_story_dialogue_with_checkpoint(
                production_core, [[("女", "第一句")], [("男", "第二句")]], checkpoint
            )

        checkpoint.flush.assert_called_once_with(force=True)

    def test_overlength_script_is_rejected_before_any_tts_synthesis(self):
        import inspect
        source = inspect.getsource(build_minimal_story.render_main_story)
        self.assertLess(
            source.index("_story_spoken_char_count(story)"),
            source.index("_synthesize_story_dialogue_with_checkpoint("),
        )
        self.assertIn("_max_story_pre_tts_chars()", source)
        self.assertIn("尚未產生任何語音檔", source)
        self.assertEqual(
            build_minimal_story._story_spoken_char_count({
                "opening": [{"role": "男", "text": "開場"}],
                "slides": [{"dialogue": [{"role": "女", "text": "核心內容"}]}],
                "closing": [{"role": "男", "text": "收尾"}],
            }),
            8,
        )

    def test_episode_broll_query_cache_prevents_duplicate_searches(self):
        import inspect
        source = inspect.getsource(build_minimal_story.render_main_story)
        self.assertIn("production_core.resolve_scene_asset(", source)
        self.assertIn("cache_success=True", source)
        self.assertNotIn("broll_query_cache", source)
        self.assertIn("last_asset_reused", source)

    def test_broll_summary_counts_assets_from_the_rendered_manifest(self):
        import inspect
        source = inspect.getsource(build_minimal_story.render_main_story)
        self.assertIn('validated_broll_count = len({', source)
        self.assertIn('item["asset"] for item in broll_manifest', source)
        self.assertNotIn('len(validated_broll)', source)

    def test_story_title_query_overrides_mismatched_model_visual_query(self):
        page = {
            "big": "ECDSA 與 Schnorr 簽章如何保護比特幣",
            "lines": ["量子電腦帶來的長期風險"],
            "visual_query": "quantum computing cryptography bitcoin research",
            "dialogue": [{"role": "女", "text": "ECDSA 與 Schnorr 都是橢圓曲線簽章。"}],
        }
        with patch.object(
            build_minimal_story.presentation,
            "assign_broll_query",
            side_effect=[
                "bitcoin elliptic curve cryptography, bitcoin digital signature verification",
                "quantum computing cybersecurity, cryptography research lab",
            ],
        ):
            query = build_minimal_story._resolve_story_broll_query(page)

        self.assertIn("elliptic curve", query)
        self.assertNotIn("quantum computing", query)

    def test_story_narration_query_precedes_authored_query_when_title_is_generic(self):
        page = {
            "big": "這項技術真正改變了什麼？",
            "lines": ["比特幣挖礦與雜湊計算"],
            "visual_query": "quantum computing cryptography bitcoin research",
            "dialogue": [{"role": "男", "text": "礦工透過 SHA-256 不斷調整 nonce。"}],
        }
        with patch.object(
            build_minimal_story.presentation,
            "assign_broll_query",
            side_effect=[
                "",
                "bitcoin mining hardware, bitcoin hash calculation, bitcoin mining facility",
            ],
        ):
            query = build_minimal_story._resolve_story_broll_query(page)

        self.assertIn("mining hardware", query)
        self.assertNotIn("quantum computing", query)

    def test_story_uses_authored_query_only_when_mapper_cannot_identify_scene(self):
        page = {
            "big": "一個尚未有對應規則的技術主題",
            "visual_query": "post quantum cryptography research laboratory",
            "dialogue": [{"role": "男", "text": "這段內容沒有已知關鍵詞。"}],
        }
        with patch.object(
            build_minimal_story.presentation, "assign_broll_query", return_value=""
        ):
            query = build_minimal_story._resolve_story_broll_query(page)
        self.assertEqual(query, "post quantum cryptography research laboratory")

    def test_authored_query_is_used_when_two_scene_terms_match_content_mapper(self):
        page = {
            "big": "比特幣挖礦設備如何計算雜湊",
            "lines": ["ASIC 礦機持續執行 SHA-256 運算"],
            "visual_query": "bitcoin mining rigs hash calculation",
            "dialogue": [{"role": "男", "text": "礦機透過 ASIC 晶片執行雜湊運算。"}],
        }
        with patch.object(
            build_minimal_story.presentation,
            "assign_broll_query",
            side_effect=[
                "bitcoin mining rigs, mining facility, mining hardware",
                "bitcoin mining rigs, bitcoin hash calculation, mining hardware",
            ],
        ):
            query = build_minimal_story._resolve_story_broll_query(page)
        self.assertEqual(query, "bitcoin mining rigs hash calculation")

    def test_authored_query_with_only_one_scene_term_overlap_is_rejected(self):
        page = {
            "big": "ECDSA 與 Schnorr 數位簽章",
            "lines": ["橢圓曲線簽章保護私鑰"],
            "visual_query": "quantum computing cryptography bitcoin research",
            "dialogue": [{"role": "女", "text": "ECDSA 與 Schnorr 都是橢圓曲線數位簽章。"}],
        }
        with patch.object(
            build_minimal_story.presentation,
            "assign_broll_query",
            side_effect=[
                "bitcoin elliptic curve cryptography, digital signature verification",
                "bitcoin elliptic curve cryptography, digital signature verification",
            ],
        ):
            query = build_minimal_story._resolve_story_broll_query(page)
        self.assertIn("elliptic curve", query)
        self.assertNotIn("quantum computing", query)


    def test_generic_authored_query_does_not_trigger_unrelated_stock_footage(self):
        page = {
            "big": "市場與技術",
            "visual_query": "bitcoin blockchain finance documentary",
            "dialogue": [],
        }
        with patch.object(
            build_minimal_story.presentation, "assign_broll_query", return_value=""
        ):
            query = build_minimal_story._resolve_story_broll_query(page)
        self.assertEqual(query, "")

    def test_ecdsa_signature_scene_takes_priority_over_sha256_mining_scene(self):
        query = build_minimal_story.presentation.assign_broll_query({
            "title": "ECDSA、Schnorr 與 SHA-256，三種東西不能混成一團",
            "body": "",
        })
        self.assertIn("elliptic curve", query.lower())
        self.assertNotIn("mining hardware", query.lower())

    def test_shorts_native_fallback_uses_visible_ambient_motion(self):
        rendered = build_minimal_story._short_html(
            {"big": "動態背景測試", "lines": [], "dialogue": []},
            [0.0], broll_path=None,
        )
        self.assertIn("ambientDrift 7s", rendered)
        self.assertIn("translate3d(-5%,2%,0)", rendered)
        self.assertIn("translate3d(5%,-4%,0)", rendered)

    def test_minimal_story_telemetry_command_uses_valid_shell_continuations(self):
        from pathlib import Path
        workflow = (
            Path(__file__).resolve().parents[1]
            / ".github" / "workflows" / "minimal_story.yml"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "python3 -m scripts.production_telemetry_report \\\n"
            "            --stage-input production_stage_timings.jsonl \\\n"
            "            --ai-input ai_provider_usage.jsonl \\\n"
            "            --output production_telemetry_summary.json",
            workflow,
        )
        self.assertNotIn(
            "python3 -m scripts.production_telemetry_report \\\\\n",
            workflow,
        )
        self.assertNotIn("GEMINI_API_KEY", workflow)
        self.assertNotIn("OPENROUTER_API_KEY", workflow)
        self.assertNotIn("COPILOT_GITHUB_TOKEN", workflow)
        self.assertIn("MINI_STORY_PREBUILT_FILE", workflow)

    def test_build_pipeline_imports_the_transcript_act_detector(self):
        # build_custom_story calls this helper before deciding whether to bypass AI.
        self.assertTrue(callable(build_minimal_story._extract_transcript_act_sections))
        from scripts.story_research import _extract_transcript_act_sections
        self.assertIs(
            build_minimal_story._extract_transcript_act_sections,
            _extract_transcript_act_sections,
        )


    def test_shorts_uses_one_caption_source_and_adds_final_cta(self):
        page = {
            "big": "量子風險",
            "lines": ["這句口播字幕會重複", "視覺摘要"],
            "dialogue": [("男", "這句口播字幕會重複。")],
        }
        rendered = build_minimal_story._short_html(
            page, [0.0, 2.0], is_last=True, cta_delay=3.0
        )
        self.assertNotIn("這句口播字幕會重複", rendered)
        self.assertIn("視覺摘要", rendered)
        self.assertIn("觀看完整版", rendered)
        self.assertIn("追蹤訂閱《幣看深潛》", rendered)

class MiniStoryTranscriptCoverageTests(unittest.TestCase):
    def test_short_verbatim_act_passes_with_exact_tag_and_nonempty_dialogue(self):
        slides = [{
            "source_sections": ["第一幕：短章節"],
            "dialogue": [{"role": "男", "text": "這一幕雖然短，但原文口播完整保留。"}],
        }]
        self.assertTrue(
            build_minimal_story._transcript_section_has_dedicated_narration(
                "第一幕：短章節", slides
            )
        )

    def test_normalized_tuple_dialogue_is_recognized(self):
        slides = [{
            "source_sections": ["第一幕：標準化章節"],
            "dialogue": [("男", "標準化後的旁白仍必須算作有效內容。")],
        }]
        self.assertTrue(
            build_minimal_story._transcript_section_has_dedicated_narration(
                "第一幕：標準化章節", slides
            )
        )

    def test_transcript_act_fails_when_tag_is_missing_or_ambiguous(self):
        dialogue = [{"role": "男", "text": "有實際口播內容。"}]
        self.assertFalse(build_minimal_story._transcript_section_has_dedicated_narration(
            "第一幕：缺少標籤", [{"source_sections": [], "dialogue": dialogue}]
        ))
        self.assertFalse(build_minimal_story._transcript_section_has_dedicated_narration(
            "第一幕：多重標籤", [{
                "source_sections": ["第一幕：多重標籤", "第二幕：其他章節"],
                "dialogue": dialogue,
            }]
        ))

    def test_transcript_act_fails_when_dialogue_is_empty(self):
        self.assertFalse(build_minimal_story._transcript_section_has_dedicated_narration(
            "第一幕：空白", [{
                "source_sections": ["第一幕：空白"],
                "dialogue": [{"role": "男", "text": "   "}],
            }]
        ))

    def test_verbatim_coverage_uses_raw_titles_before_display_sanitization(self):
        first_narration = "第一幕的完整口播內容，保留研究脈絡、技術背景、推論依據與風險限制。" * 20
        second_narration = "第二幕的完整口播內容，說明 AI 對密碼學的影響、可能路徑與尚待驗證的限制。" * 20
        material = f"""第一幕：原始章節
主持人 A：
{first_narration}
主持人 B：
第一幕補充說明，逐項交代證據與判斷邊界。
第二幕：AI 對密碼學的影響
主持人 A：
{second_narration}
主持人 B：
第二幕補充說明，逐項交代證據與判斷邊界。
"""
        # Keep this fallback-path test independent of real production packages
        # in the repository root. Otherwise CHATGPT_MINI_STORY.json can hijack
        # the test and validate unrelated source chapter names.
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(build_minimal_story, "BASE_DIR", directory):
                with patch.object(
                    build_minimal_story, "_custom_target_range", return_value=(1, 10000)
                ):
                    story = build_minimal_story.build_custom_story(material, {})

        # Display normalization rewrites the acronym in the visible slide tag,
        # but the raw transcript coverage check must still accept its exact source.
        self.assertTrue(any(
            "自動化 對密碼學的影響" in " ".join(slide["source_sections"])
            for slide in story["slides"]
        ))
        self.assertGreaterEqual(len(story["slides"]), 2)



class MiniStoryPrebuiltIntegrationTests(unittest.TestCase):
    def test_prebuilt_story_requires_contextual_mascot_banter_and_a_two_host_exchange(self):
        material = "第一幕：研究背景\n主持人 A：研究內容。\n"
        story = {
            "opening": [{"role": "男", "text": "今天直接進入研究。"}],
            "closing": [{"role": "女", "text": "以上是本集整理。"}],
            "slides": [{
                "source_sections": ["第一幕：研究背景"],
                "dialogue": [
                    {"role": "男", "text": "一般研究說明。"},
                    {"role": "女", "text": "一般研究補充。"},
                ],
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            source_path = os.path.join(directory, "CHATGPT.TXT")
            package_path = os.path.join(directory, "CHATGPT_MINI_STORY.json")
            with open(source_path, "w", encoding="utf-8") as handle:
                handle.write(material)
            package = {
                "schema_version": 1,
                "source": {"file": "CHATGPT.TXT", "sha256": source_sha256(source_path)},
                "story": story,
            }
            with open(package_path, "w", encoding="utf-8") as handle:
                import json
                json.dump(package, handle, ensure_ascii=False)
            with self.assertRaisesRegex(ValueError, "至少需要 3 段"):
                load_prebuilt_story(
                    material, source_path, package_path, {}, ["第一幕：研究背景"],
                    1, 1000, lambda raw, *args, **kwargs: __import__("json").loads(raw),
                )

            story["slides"][0]["dialogue"] = [
                {"role": "男", "text": "汪，本汪先把這個風險拆開。"},
                {"role": "女", "text": "本喵先踩煞車，證據還沒到位。"},
                {"role": "男", "text": "收到，尾巴先不搖，繼續看數據。"},
            ]
            package["story"] = story
            with open(package_path, "w", encoding="utf-8") as handle:
                import json
                json.dump(package, handle, ensure_ascii=False)
            normalized, metadata = load_prebuilt_story(
                material, source_path, package_path, {}, ["第一幕：研究背景"],
                1, 1000, lambda raw, *args, **kwargs: __import__("json").loads(raw),
            )
        self.assertEqual(metadata["mascot_moment_count"], 3)
        self.assertGreaterEqual(metadata["banter_exchange_count"], 2)
        self.assertEqual(len(normalized["slides"]), 1)

    def test_mascot_banter_metrics_accept_structured_identity_and_pair_ids(self):
        metrics = _mascot_banter_metrics({
            "opening": [
                {"role": "男", "text": "先把風險拆開。", "mascot_cue": "dog", "interaction_id": "opening-1"},
                {"role": "女", "text": "我來檢查證據。", "mascot_cue": "cat", "interaction_id": "opening-1"},
            ],
            "slides": [{"dialogue": [
                {"role": "女", "text": "這個數字有問題。", "mascot_cue": "cat", "interaction_id": "slide-1"},
                {"role": "男", "text": "收到，我們重新核對。", "mascot_cue": "dog", "interaction_id": "slide-1"},
            ]}],
            "closing": [
                {"role": "女", "text": "本集先到這裡。", "mascot_cue": "cat"},
            ],
        })
        self.assertEqual(metrics["mascot_moment_count"], 5)
        self.assertEqual(metrics["banter_exchange_count"], 2)
        self.assertEqual(metrics["structured_mascot_moment_count"], 5)
        self.assertEqual(metrics["structured_banter_exchange_count"], 2)

    def test_structured_mascot_pairs_require_matching_interaction_ids(self):
        metrics = _mascot_banter_metrics({
            "opening": [
                {"role": "男", "text": "先看證據。", "mascot_cue": "dog", "interaction_id": "a"},
                {"role": "女", "text": "我來確認。", "mascot_cue": "cat", "interaction_id": "b"},
            ],
            "slides": [],
            "closing": [],
        })
        self.assertEqual(metrics["mascot_moment_count"], 2)
        self.assertEqual(metrics["banter_exchange_count"], 0)

    def test_mascot_banter_metrics_support_normalized_tuple_dialogue(self):
        metrics = _mascot_banter_metrics({
            "opening": [("男", "本汪先確認數據。")],
            "slides": [{"dialogue": [
                ("女", "本喵先踩煞車。"),
                ("男", "收到，尾巴先不搖。"),
            ]}],
            "closing": [],
        })
        self.assertEqual(metrics["mascot_moment_count"], 3)
        self.assertEqual(metrics["banter_exchange_count"], 1)

    def test_story_capture_keeps_body_smaller_and_can_fit_dense_slides(self):
        import inspect
        from media.story_capture import (
            BROLL_READY_TIMEOUT_MS, BROLL_PLAY_TIMEOUT_MS, _wait_for_broll_video,
        )
        source = inspect.getsource(render_slide_video)
        wait_source = inspect.getsource(_wait_for_broll_video)
        self.assertIn('el.matches(".big") ? 1.0 : 0.9', source)
        self.assertIn("const floor = minSize(el)", source)
        self.assertIn("Math.max(0.42, Math.min(0.98, ratio * 0.97))", source)
        self.assertIn("broll_state = _wait_for_broll_video(page)", source)
        self.assertIn("readyState >= 2 || !!v.error", wait_source)
        self.assertIn("currentTime > 0.15 || !!v.error", wait_source)
        self.assertEqual(BROLL_READY_TIMEOUT_MS, 12000)
        self.assertEqual(BROLL_PLAY_TIMEOUT_MS, 4000)

    def test_research_notes_without_prebuilt_package_stop_without_model_calls(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(build_minimal_story, "BASE_DIR", directory):
                with patch.object(
                    build_minimal_story.script_writer,
                    "call_gemini",
                    side_effect=AssertionError("runtime Gemini call is forbidden"),
                ):
                    with self.assertRaisesRegex(RuntimeError, "缺少 CHATGPT_MINI_STORY.json"):
                        build_minimal_story.build_custom_story(
                            "# 研究主題\n" + ("這是完整研究內容。" * 80), {}
                        )

    def test_prebuilt_package_is_selected_before_transcript_fallback(self):
        material = (
            "第一幕：研究背景\n主持人 A：研究背景與核心問題。\n"
            "第二幕：風險分析\n主持人 B：風險與限制。\n"
        )
        expected_story = {"topic_title": "預製片", "slides": [{"dialogue": [("男", "完整口播")]}]}
        with tempfile.TemporaryDirectory() as directory:
            source_path = os.path.join(directory, "CHATGPT.TXT")
            package_path = os.path.join(directory, "CHATGPT_MINI_STORY.json")
            with open(source_path, "w", encoding="utf-8") as handle:
                handle.write(material)
            with open(package_path, "w", encoding="utf-8") as handle:
                handle.write("{}")
            with patch.object(build_minimal_story, "BASE_DIR", directory):
                with patch.object(build_minimal_story, "_custom_target_range", return_value=(1, 1000)):
                    with patch.object(
                        build_minimal_story, "_extract_source_sections",
                        return_value=["第一幕：研究背景", "第二幕：風險分析"],
                    ):
                        with patch.object(
                            build_minimal_story, "load_prebuilt_story",
                            return_value=(expected_story, {
                                "section_count": 2, "slide_count": 1, "spoken_chars": 20
                            }),
                        ) as loader:
                            result = build_minimal_story.build_custom_story(material, {})
            self.assertIs(result, expected_story)
            loader.assert_called_once()

class MiniStoryChatGPTSourceTests(unittest.TestCase):
    def test_chatgpt_material_preserves_full_markdown_and_blank_lines(self):
        content = "《Mini Story 原稿》\n\n# 第一章\n\n" + ("保留第一段的完整研究內容與原始論證細節。\n\n" * 5) + "## 第二節\n" + ("保留第二段及其數據脈絡。\n" * 5)
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "CHATGPT.TXT")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(content)
            with patch.object(build_minimal_story, "BASE_DIR", directory):
                material, used_path = build_minimal_story.read_chatgpt_material()
        self.assertEqual(material, content.strip())
        self.assertEqual(used_path, path)

    def test_chatgpt_source_is_mandatory_and_never_falls_back(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(build_minimal_story, "BASE_DIR", directory):
                with self.assertRaisesRegex(FileNotFoundError, "必須使用"):
                    build_minimal_story.read_chatgpt_material()

    def test_chatgpt_source_too_short_stops_instead_of_using_news(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "CHATGPT.TXT")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("太短的腳本")
            with patch.object(build_minimal_story, "BASE_DIR", directory):
                with self.assertRaisesRegex(ValueError, "內容不足"):
                    build_minimal_story.read_chatgpt_material()


class MiniStoryMarketDataTests(unittest.TestCase):
    @patch(
        "build_minimal_story.market_data.fetch_market_quote",
        side_effect=[(65000.0, 1.25), (3200.0, -0.75)],
    )
    @patch(
        "build_minimal_story.market_data.fetch_coingecko_quotes",
        return_value={"BTCUSDT": {"price": 65000.0}},
    )
    def test_opening_prices_use_shared_validated_quote_provider(
        self, fetch_quotes, fetch_market_quote
    ):
        prices = build_minimal_story.fetch_opening_prices()

        self.assertEqual(prices["BTC"], {"usd": 65000.0, "change": 1.25})
        self.assertEqual(prices["ETH"], {"usd": 3200.0, "change": -0.75})
        fetch_quotes.assert_called_once_with()
        self.assertEqual(fetch_market_quote.call_count, 2)
        self.assertEqual(
            [call.args[0] for call in fetch_market_quote.call_args_list],
            ["BTCUSDT", "ETHUSDT"],
        )




class MiniStorySlideHtmlTests(unittest.TestCase):
    def test_slide_capture_entry_is_importable(self):
        self.assertTrue(callable(render_slide_video))

    def test_slide_html_escapes_user_text_and_applies_timing(self):
        document = _slide_html(
            {
                "big": "<測試標題>",
                "lines": ["來源支持的重點"],
                "metrics": [],
                "chart": None,
            },
            [0.75],
            None,
            "第 1 頁",
            slide_duration=5.0,
        )
        self.assertIn("&lt;測試標題&gt;", document)
        self.assertIn("--slide-duration:5.000s", document)

    def test_broll_background_is_embedded_as_data_uri(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as handle:
            handle.write(b"x" * 2048)
            path = handle.name
        try:
            markup = _broll_background_html(path)
            self.assertIn("data:video/mp4;base64,", markup)
            self.assertIn('class="broll"', markup)
        finally:
            os.unlink(path)


    def test_mini_story_uses_large_high_contrast_overlays(self):
        document = _slide_html(
            {"big": "BTC 市場觀察", "lines": ["價格跌破重要支撐"], "metrics": [], "chart": None},
            [0.0],
            None,
            "第 1 頁",
            slide_duration=8.0,
        )
        self.assertIn("font-size:clamp(68px,4.1vw,82px)", document)
        self.assertIn("font-size:clamp(34px,2.25vw,42px)", document)
        self.assertIn("font-size:clamp(52px,3.4vw,64px)", document)
        self.assertIn("text-shadow:0 2px 12px rgba(0,0,0,.98)", document)

    def test_slide_reveals_accumulate_instead_of_replacing_previous_points(self):
        document = _slide_html(
            {"big": "完整標題", "lines": ["第一個完整重點", "第二個完整重點"], "metrics": [], "chart": None},
            [0.0, 2.0],
            None,
            "第 1 頁",
            slide_duration=8.0,
        )
        self.assertIn(".insight.done { opacity:.72 !important; visibility:visible !important; }", document)
        self.assertIn("grid-template-columns:minmax(0,1fr)", document)
        self.assertIn("background:rgba(13,32,56,.96)", document)

    def test_broll_stays_full_screen_behind_editorial_card(self):
        document = _slide_html(
            {"big": "BTC 市場觀察", "lines": ["價格跌破重要支撐"], "metrics": [], "chart": None},
            [0.0],
            None,
            "第 1 頁",
            slide_duration=8.0,
        )
        self.assertIn("object-fit:cover; z-index:0; opacity:1", document)
        self.assertIn("z-index:3;", document)
        self.assertIn("background:rgba(10,25,46,.94)", document)



class MiniStoryConfigurationTests(unittest.TestCase):
    def test_mini_story_requests_enough_unique_broll_clips(self):
        import inspect

        source = inspect.getsource(build_minimal_story)
        self.assertIn("max_clips=3", source)
        self.assertIn("clip_seconds=5.0", source)

    def test_mini_story_shorts_validate_audio_video_and_narration_duration(self):
        import inspect

        source = inspect.getsource(build_minimal_story.render_short_story)
        helper = inspect.getsource(__import__("media.short_output", fromlist=["finalize_short_output"]).finalize_short_output)
        self.assertIn("finalize_short_output(", source)
        self.assertIn("narration_duration=short_total", source)
        self.assertIn("final_tolerance=1.25", source)
        self.assertIn("production_core.validate_output(", helper)
        self.assertIn("expected_dimensions=", helper)

    def test_story_pages_preserve_model_visual_metadata(self):
        story = {
            "topic_title": "量子威脅",
            "opening": [("男", "先介紹威脅。")],
            "slides": [{
                "big": "SHA-256 雜湊",
                "lines": ["量子運算可能改變安全假設"],
                "visual_type": "broll",
                "composition": "side_panel",
                "visual_query": "SHA-256 hashing computer security laboratory",
                "visual_prompt": "documentary photograph of cryptographic hash computation",
                "overlay_text": "雜湊安全性",
                "emphasis_words": ["SHA-256"],
                "transition": "wipe",
                "notebooklm_slide_path": "/tmp/studio-page.png",
                "notebooklm_slide_sha256": "a" * 64,
                "notebooklm_slide_page": 3,
                "notebooklm_slide_score": 0.81,
                "notebooklm_slide_title": "SHA-256 雜湊證據",
                "visual_direction": {
                    "narrative_role": "evidence",
                    "visual_beat": "evidence_reveal",
                },
                "narrative_role": "evidence",
                "visual_beat": "evidence_reveal",
                "dialogue": [("女", "量子電腦可能影響現有密碼學。")],
            }],
        }
        page = build_minimal_story.build_pages(story)[1]
        self.assertEqual(page["visual_type"], "broll")
        self.assertEqual(page["visual_query"], "SHA-256 hashing computer security laboratory")
        self.assertEqual(page["visual_prompt"], "documentary photograph of cryptographic hash computation")
        self.assertEqual(page["composition"], "full_bleed")
        self.assertEqual(page["overlay_text"], "雜湊安全性")
        self.assertEqual(page["emphasis_words"], ["SHA-256"])
        self.assertEqual(page["transition"], "wipe")
        self.assertEqual(page["notebooklm_slide_path"], "/tmp/studio-page.png")
        self.assertEqual(page["notebooklm_slide_sha256"], "a" * 64)
        self.assertEqual(page["notebooklm_slide_page"], 3)
        self.assertEqual(page["notebooklm_slide_score"], 0.81)
        self.assertEqual(page["notebooklm_slide_title"], "SHA-256 雜湊證據")
        self.assertEqual(page["visual_direction"]["narrative_role"], "evidence")
        self.assertEqual(page["narrative_role"], "evidence")
        self.assertEqual(page["visual_beat"], "evidence_reveal")
        rendered = _slide_html(page, [0.0], None, "evidence", slide_duration=5.0)
        self.assertIn('data-narrative-role="evidence"', rendered)
        self.assertIn('data-visual-beat="evidence_reveal"', rendered)

    def test_notebooklm_studio_is_selected_only_when_validated_broll_is_absent(self):
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as handle:
            handle.write(b"\xff\xd8\xff" + b"studio-page" * 200)
            studio_path = handle.name
        try:
            slide = {
                "big": "穩定幣供給版圖",
                "layout": "evidence",
                "visual_type": "broll",
                "notebooklm_slide_path": studio_path,
            }
            selected = resolve_story_visual_asset(slide, None)
            self.assertEqual(selected["source"], "notebooklm_studio")
            self.assertEqual(selected["path"], studio_path)
            rendered = _slide_html(slide, [0.0], None, "Studio scene", slide_duration=5.0)
            self.assertIn("visual-panel", rendered)
            self.assertIn("data:image/jpeg;base64,", rendered)
            preferred = resolve_story_visual_asset(slide, "pixabay.mp4")
            self.assertEqual(preferred["source"], "pixabay")
            self.assertEqual(preferred["path"], "pixabay.mp4")
        finally:
            os.unlink(studio_path)

    def test_story_visual_query_rejects_generic_crypto_searches(self):
        self.assertFalse(build_minimal_story._story_visual_query_is_specific("bitcoin trading chart"))
        self.assertFalse(build_minimal_story._story_visual_query_is_specific(
            "bitcoin financial market trading data chart"
        ))
        self.assertTrue(build_minimal_story._story_visual_query_is_specific(
            "SHA-256 cryptographic hashing laboratory"
        ))
        self.assertTrue(build_minimal_story._story_visual_query_is_specific(
            "bitcoin mining rigs industrial facility"
        ))

    def test_story_opening_title_and_summary_keep_complete_text(self):
        title = "2026年重大安控考驗：Orchid 與 Ironwood"
        summary = "第一個完整論點，第二個完整論點，以及第三個完整論點。"
        pages = build_minimal_story.build_pages({
            "topic_title": title,
            "topic_summary": summary,
            "opening": [("男", "開場完整口播")],
            "slides": [],
        })
        self.assertEqual(pages[0]["big"], title)
        self.assertEqual("".join(pages[0]["lines"]), "第1個完整論點第2個完整論點以及第3個完整論點")

    def test_story_build_pages_appends_a_spoken_closing_page(self):
        pages = build_minimal_story.build_pages({
            "topic_title": "完整主題",
            "topic_summary": "開場摘要。",
            "opening": [("男", "先提出問題。")],
            "slides": [
                {
                    "big": "核心證據",
                    "lines": ["數據支持的重點"],
                    "dialogue": [("女", "這是核心證據。")],
                }
            ],
            "closing_title": "目前證據仍有邊界",
            "closing": [("男", "目前證據支持這個結論。"), ("女", "後續仍要觀察新證據。")],
        })
        self.assertEqual(pages[-1]["big"], "目前證據仍有邊界")
        self.assertEqual(
            pages[-1]["dialogue"],
            [("男", "目前證據支持這個結論。"), ("女", "後續仍要觀察新證據。")],
        )
        self.assertEqual(
            pages[-1]["lines"],
            [],
            "Closing narration must remain subtitles/audio, not be copied into slide content.",
        )

    def test_shorts_composite_both_hosts_and_rebase_speaker_intervals(self):
        import inspect

        source = inspect.getsource(build_minimal_story)
        short_source = inspect.getsource(build_minimal_story.render_short_story)
        self.assertIn("def _mux_short_story_avatars", source)
        self.assertIn("mux_vertical_speaker_avatars", source)
        self.assertIn("_mux_vertical_speaker_avatars(", source)
        self.assertIn("short_speaker_intervals", short_source)
        self.assertIn('"story_short.mp4", "story_short_avatars.mp4"', short_source)
        self.assertIn("以太喵與比特汪", source)

    def test_shorts_requires_vertical_broll_or_native_background_without_landscape_crop(self):
        import inspect

        source = inspect.getsource(build_minimal_story.render_short_story)
        self.assertIn("orientation=broll_engine.VERTICAL", source)
        self.assertNotIn("orientation=broll_engine.HORIZONTAL", source)
        self.assertIn("不使用橫式素材硬裁切", source)
        self.assertIn("改用原生動態背景；不以無關素材補位", source)
        self.assertIn("_short_html(item[\"page\"], item[\"reveal\"], short_broll_path", source)

    def test_short_story_selects_opening_content_and_closing_pages(self):
        import inspect

        source = inspect.getsource(build_minimal_story.render_short_story)
        self.assertIn("_select_minimal_short_story_pages", source)
        self.assertIn("short_offset + max(0.0, start - page_start)", source)

    def test_short_story_selection_keeps_full_ending_under_90_seconds(self):
        pages = [
            {"dur": 20.0, "page": {"big": "開場"}},
            {"dur": 25.0, "page": {"big": "核心證據"}},
            {"dur": 30.0, "page": {"big": "補充分析"}},
            {"dur": 25.0, "page": {"big": "結論"}},
        ]

        selected = build_minimal_story._select_minimal_short_story_pages(pages)

        self.assertEqual([item["page"]["big"] for item in selected],
                         ["開場", "核心證據", "結論"])
        self.assertEqual(sum(item["dur"] for item in selected), 70.0)

    def test_short_story_selection_stops_before_oversized_middle_page(self):
        pages = [
            {"dur": 20.0, "page": {"big": "開場"}},
            {"dur": 55.0, "page": {"big": "過長核心"}},
            {"dur": 15.0, "page": {"big": "不應跳接的後續"}},
            {"dur": 25.0, "page": {"big": "結論"}},
        ]

        selected = build_minimal_story._select_minimal_short_story_pages(pages)

        self.assertEqual([item["page"]["big"] for item in selected],
                         ["開場", "結論"])
        self.assertEqual(sum(item["dur"] for item in selected), 45.0)

    def test_short_story_selection_rejects_opening_and_ending_over_limit(self):
        pages = [
            {"dur": 50.0, "page": {"big": "開場"}},
            {"dur": 45.0, "page": {"big": "結論"}},
        ]

        with self.assertRaisesRegex(RuntimeError, "必須縮寫旁白"):
            build_minimal_story._select_minimal_short_story_pages(pages)

    def test_reveal_timeline_starts_after_capture_assets_are_ready(self):
        import inspect

        slide_html = _slide_html(
            {"big": "同步測試", "lines": ["第一點", "第二點"], "metrics": [], "chart": None},
            [0.0, 2.0], None, "第 1 頁", slide_duration=5.0,
        )
        capture_source = inspect.getsource(render_slide_video)
        self.assertIn("window.startRevealTimeline", slide_html)
        self.assertIn("window.startRevealTimeline && window.startRevealTimeline()", capture_source)

    def test_summary_line_split_does_not_cut_or_drop_phrases(self):
        summary = "Ironwood 新池強化供給，可能改變流動性結構；Orchid 安全模型仍需觀察。"
        lines = build_minimal_story._split_summary_lines(summary)
        self.assertIn("Ironwood 新池強化供給", lines[0])
        self.assertIn("可能改變流動性結構", lines[1])
        self.assertTrue(any("Orchid" in line for line in lines))

    def test_story_configuration_is_present(self):
        self.assertEqual(
            (build_minimal_story.TARGET_MIN_CHARS, build_minimal_story.TARGET_MAX_CHARS),
            (2600, 3400),
        )
        self.assertEqual(
            (build_minimal_story.MAX_LINES_PER_SLIDE, build_minimal_story.MAX_LINE_CHARS),
            (4, 42),
        )
        self.assertIn("CHATGPT.TXT", build_minimal_story.CHATGPT_FILENAMES)
        self.assertEqual(build_minimal_story.CHATGPT_MIN_CHARS, 100)

class MiniStoryScenePreflightTests(unittest.TestCase):
    def test_preflight_report_is_written_incrementally_with_counts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "scene_preflight.json")
            report = {
                "scenes": [
                    {"scene": 1, "status": "passed", "decision": "keep_selected_visual"},
                    {"scene": 2, "status": "warning", "decision": "recovered_with_native_fallback"},
                ],
            }
            build_minimal_story._write_story_scene_preflight(report, path)
            with open(path, "r", encoding="utf-8") as handle:
                saved = __import__("json").load(handle)
            self.assertEqual(saved["completed_scenes"], 2)
            self.assertEqual(saved["fallback_scene_count"], 1)
            self.assertEqual(saved["failed_scene_count"], 0)
            self.assertFalse(os.path.exists(path + ".tmp"))

    def test_scene_preflight_rejects_unreadable_or_wrong_duration_segment(self):
        with patch(
            "media.ffmpeg_utils.verify_media_output",
            side_effect=RuntimeError("segment_duration_invalid"),
        ):
            with self.assertRaisesRegex(RuntimeError, "segment_duration_invalid"):
                build_minimal_story._audit_story_scene_preflight(
                    "scene.mp4", 12.0, "bitcoin mining hardware", "full_bleed",
                    has_broll=True,
                )

    def test_scene_preflight_keeps_motion_warning_advisory_but_reports_it(self):
        with patch("media.ffmpeg_utils.verify_media_output", return_value=12.0), patch(
            "media.visual_qa.analyze_rendered_video",
            return_value={
                "status": "warning",
                "warnings": [{"code": "visual_stall_suspected"}],
            },
        ), patch(
            "media.visual_qa.audit_rendered_scene_relevance",
            return_value={"status": "ok", "accepted": 1, "rejected": 0},
        ):
            result = build_minimal_story._audit_story_scene_preflight(
                "scene.mp4", 12.0, "bitcoin mining hardware", "full_bleed",
                has_broll=True,
            )
        self.assertEqual(result["status"], "warning")
        self.assertEqual(result["hard_frame_warnings"], [])

    def test_scene_preflight_flags_persistent_black_frames_as_hard_failure(self):
        with patch("media.ffmpeg_utils.verify_media_output", return_value=12.0), patch(
            "media.visual_qa.analyze_rendered_video",
            return_value={
                "status": "warning",
                "warnings": [{"code": "dark_frames_detected"}],
            },
        ), patch(
            "media.visual_qa.audit_rendered_scene_relevance",
            return_value={"status": "ok", "accepted": 1, "rejected": 0},
        ):
            result = build_minimal_story._audit_story_scene_preflight(
                "scene.mp4", 12.0, "bitcoin mining hardware", "full_bleed",
                has_broll=True,
            )
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["hard_frame_warnings"][0]["code"], "dark_frames_detected")


if __name__ == "__main__":
    unittest.main()


class MiniStoryQualityGuardTests(unittest.TestCase):
    def test_custom_story_requires_prebuilt_package_instead_of_runtime_expansion(self):
        import inspect
        source = inspect.getsource(build_minimal_story.build_custom_story)
        self.assertIn("load_prebuilt_story(", source)
        self.assertIn("CHATGPT_MINI_STORY.json", source)
        self.assertNotIn("script_writer.call_gemini(", source)
        self.assertIn("不會呼叫 Gemini", source)

"""Regression tests for the Mini Story integration helpers."""

import os
import tempfile
import unittest
from unittest.mock import patch

from media.story_slides import (
    _broll_background_html, _slide_html, resolve_story_visual_asset,
)
from media.story_capture import render_slide_video

import build_minimal_story
from scripts.prebuilt_story import _mascot_banter_metrics, load_prebuilt_story, source_sha256


class MiniStoryTranscriptIntegrationTests(unittest.TestCase):
    def test_broll_manifest_timeline_uses_absolute_narration_origin_after_intro(self):
        self.assertEqual(
            build_minimal_story._story_visual_timeline_origin([
                {"start": 15.048, "dur": 26.16},
                {"start": 41.208, "dur": 44.424},
            ]),
            15.048,
        )
        self.assertEqual(build_minimal_story._story_visual_timeline_origin([]), 0.0)

    def test_shorts_reuses_validated_main_scene_query_not_unchecked_ai_prompt(self):
        page = {
            "big": "量子電腦威脅比特幣網路",
            "lines": ["量子運算可能影響加密安全"],
            "visual_query": "bitcoin quantum computer laboratory, quantum processor research lab",
        }
        resolved = build_minimal_story._resolve_story_broll_query(page)
        self.assertEqual(
            resolved,
            "bitcoin quantum computer laboratory, quantum processor research lab",
        )
        page["visual_query"] = "luxury yacht ocean sunset"
        resolved = build_minimal_story._resolve_story_broll_query(page)
        self.assertNotEqual(resolved, "luxury yacht ocean sunset")
        self.assertTrue(resolved)

    def test_final_story_duration_gate_remains_strict(self):
        import inspect
        source = inspect.getsource(build_minimal_story.render_main_story)
        self.assertIn("tolerance=1.25", source)
        self.assertNotIn("soft_duration_tolerance", source)
        self.assertNotIn("tolerance=3.0", source)
        self.assertNotIn("tolerance=5.0", source)

    def test_outro_video_timeline_includes_pause_and_full_music_duration(self):
        self.assertEqual(build_minimal_story.OUTRO_TOTAL_DURATION, 12.0)
        import inspect
        source = inspect.getsource(build_minimal_story.render_main_story)
        self.assertIn("create_outro_audio(OUTRO_DURATION - OUTRO_PAUSE, OUTRO_PAUSE)", source)
        self.assertIn("create_outro_video(OUTRO_TOTAL_DURATION)", source)
        self.assertIn("expected_duration = dialogue_end + OUTRO_TOTAL_DURATION", source)

    def test_story_broll_background_renders_photo_as_image(self):
        with tempfile.TemporaryDirectory() as directory:
            image_path = os.path.join(directory, "pixabay-photo.jpg")
            with open(image_path, "wb") as handle:
                handle.write(b"\xff\xd8\xff" + (b"image-data" * 150))
            markup = _broll_background_html(image_path)
            self.assertIn('<img class="broll broll-image"', markup)
            self.assertIn("data:image/jpeg;base64,", markup)
            self.assertNotIn("<video", markup)

    def test_visual_panel_renders_photo_as_image(self):
        from media.visual_composition import build_visual_panel_markup
        with tempfile.TemporaryDirectory() as directory:
            image_path = os.path.join(directory, "pixabay-photo.jpg")
            with open(image_path, "wb") as handle:
                handle.write(b"\xff\xd8\xff" + (b"image-data" * 150))
            markup = build_visual_panel_markup(image_path, title="測試照片")
            self.assertIn("<img src=\"data:image/jpeg;base64,", markup)
            self.assertNotIn("<video", markup)

    def test_oversized_transcripts_require_chatgpt_prebuilt_package_without_runtime_ai(self):
        import inspect
        source = inspect.getsource(build_minimal_story.build_custom_story)
        self.assertIn("CHATGPT_MINI_STORY.json", source)
        self.assertIn("load_prebuilt_story(", source)
        self.assertIn("不會呼叫 Gemini", source)
        self.assertNotIn("script_writer.call_gemini(", source)

    def test_actual_tts_duration_gate_stops_overlong_render_before_browser_capture(self):
        self.assertEqual(build_minimal_story._max_story_narration_seconds(), 36.5 * 60)
        with patch.dict(os.environ, {"MINI_STORY_MAX_NARRATION_MINUTES": "32"}):
            self.assertEqual(build_minimal_story._max_story_narration_seconds(), 32 * 60)
        with patch.dict(os.environ, {"MINI_STORY_MAX_NARRATION_MINUTES": "invalid"}):
            with self.assertRaisesRegex(ValueError, "必須是數字"):
                build_minimal_story._max_story_narration_seconds()
        import inspect
        source = inspect.getsource(build_minimal_story.render_main_story)
        self.assertIn("_max_story_narration_seconds()", source)
        self.assertIn("停止昂貴的逐頁動畫渲染", source)


    def test_successful_tts_flushes_audio_before_later_page_assembly(self):
        from unittest.mock import Mock

        production_core = Mock()
        expected = [[(0, "story_line_0.mp3", "第一句", 2.0)]]
        production_core.synthesize_grouped_segments.return_value = expected
        checkpoint = Mock()

        result = build_minimal_story._synthesize_story_dialogue_with_checkpoint(
            production_core, [[("女", "第一句")]], checkpoint
        )

        self.assertEqual(result, expected)
        checkpoint.flush.assert_called_once_with(force=True)

    def test_partial_tts_failure_flushes_completed_checkpoint_audio(self):
        from unittest.mock import Mock

        production_core = Mock()
        production_core.synthesize_grouped_segments.side_effect = RuntimeError("TTS provider failed")
        checkpoint = Mock()

        with self.assertRaisesRegex(RuntimeError, "TTS provider failed"):
            build_minimal_story._synthesize_story_dialogue_with_checkpoint(
                production_core, [[("女", "第一句")], [("男", "第二句")]], checkpoint
            )

        checkpoint.flush.assert_called_once_with(force=True)

    def test_overlength_script_is_rejected_before_any_tts_synthesis(self):
        import inspect
        source = inspect.getsource(build_minimal_story.render_main_story)
        self.assertLess(
            source.index("_story_spoken_char_count(story)"),
            source.index("_synthesize_story_dialogue_with_checkpoint("),
        )
        self.assertIn("_max_story_pre_tts_chars()", source)
        self.assertIn("尚未產生任何語音檔", source)
        self.assertEqual(
            build_minimal_story._story_spoken_char_count({
                "opening": [{"role": "男", "text": "開場"}],
                "slides": [{"dialogue": [{"role": "女", "text": "核心內容"}]}],
                "closing": [{"role": "男", "text": "收尾"}],
            }),
            8,
        )

    def test_episode_broll_query_cache_prevents_duplicate_searches(self):
        import inspect
        source = inspect.getsource(build_minimal_story.render_main_story)
        self.assertIn("production_core.resolve_scene_asset(", source)
        self.assertIn("cache_success=True", source)
        self.assertNotIn("broll_query_cache", source)
        self.assertIn("last_asset_reused", source)

    def test_broll_summary_counts_assets_from_the_rendered_manifest(self):
        import inspect
        source = inspect.getsource(build_minimal_story.render_main_story)
        self.assertIn('validated_broll_count = len({', source)
        self.assertIn('item["asset"] for item in broll_manifest', source)
        self.assertNotIn('len(validated_broll)', source)

    def test_story_title_query_overrides_mismatched_model_visual_query(self):
        page = {
            "big": "ECDSA 與 Schnorr 簽章如何保護比特幣",
            "lines": ["量子電腦帶來的長期風險"],
            "visual_query": "quantum computing cryptography bitcoin research",
            "dialogue": [{"role": "女", "text": "ECDSA 與 Schnorr 都是橢圓曲線簽章。"}],
        }
        with patch.object(
            build_minimal_story.presentation,
            "assign_broll_query",
            side_effect=[
                "bitcoin elliptic curve cryptography, bitcoin digital signature verification",
                "quantum computing cybersecurity, cryptography research lab",
            ],
        ):
            query = build_minimal_story._resolve_story_broll_query(page)

        self.assertIn("elliptic curve", query)
        self.assertNotIn("quantum computing", query)

    def test_story_narration_query_precedes_authored_query_when_title_is_generic(self):
        page = {
            "big": "這項技術真正改變了什麼？",
            "lines": ["比特幣挖礦與雜湊計算"],
            "visual_query": "quantum computing cryptography bitcoin research",
            "dialogue": [{"role": "男", "text": "礦工透過 SHA-256 不斷調整 nonce。"}],
        }
        with patch.object(
            build_minimal_story.presentation,
            "assign_broll_query",
            side_effect=[
                "",
                "bitcoin mining hardware, bitcoin hash calculation, bitcoin mining facility",
            ],
        ):
            query = build_minimal_story._resolve_story_broll_query(page)

        self.assertIn("mining hardware", query)
        self.assertNotIn("quantum computing", query)

    def test_story_uses_authored_query_only_when_mapper_cannot_identify_scene(self):
        page = {
            "big": "一個尚未有對應規則的技術主題",
            "visual_query": "post quantum cryptography research laboratory",
            "dialogue": [{"role": "男", "text": "這段內容沒有已知關鍵詞。"}],
        }
        with patch.object(
            build_minimal_story.presentation, "assign_broll_query", return_value=""
        ):
            query = build_minimal_story._resolve_story_broll_query(page)
        self.assertEqual(query, "post quantum cryptography research laboratory")

    def test_authored_query_is_used_when_two_scene_terms_match_content_mapper(self):
        page = {
            "big": "比特幣挖礦設備如何計算雜湊",
            "lines": ["ASIC 礦機持續執行 SHA-256 運算"],
            "visual_query": "bitcoin mining rigs hash calculation",
            "dialogue": [{"role": "男", "text": "礦機透過 ASIC 晶片執行雜湊運算。"}],
        }
        with patch.object(
            build_minimal_story.presentation,
            "assign_broll_query",
            side_effect=[
                "bitcoin mining rigs, mining facility, mining hardware",
                "bitcoin mining rigs, bitcoin hash calculation, mining hardware",
            ],
        ):
            query = build_minimal_story._resolve_story_broll_query(page)
        self.assertEqual(query, "bitcoin mining rigs hash calculation")

    def test_authored_query_with_only_one_scene_term_overlap_is_rejected(self):
        page = {
            "big": "ECDSA 與 Schnorr 數位簽章",
            "lines": ["橢圓曲線簽章保護私鑰"],
            "visual_query": "quantum computing cryptography bitcoin research",
            "dialogue": [{"role": "女", "text": "ECDSA 與 Schnorr 都是橢圓曲線數位簽章。"}],
        }
        with patch.object(
            build_minimal_story.presentation,
            "assign_broll_query",
            side_effect=[
                "bitcoin elliptic curve cryptography, digital signature verification",
                "bitcoin elliptic curve cryptography, digital signature verification",
            ],
        ):
            query = build_minimal_story._resolve_story_broll_query(page)
        self.assertIn("elliptic curve", query)
        self.assertNotIn("quantum computing", query)


    def test_generic_authored_query_does_not_trigger_unrelated_stock_footage(self):
        page = {
            "big": "市場與技術",
            "visual_query": "bitcoin blockchain finance documentary",
            "dialogue": [],
        }
        with patch.object(
            build_minimal_story.presentation, "assign_broll_query", return_value=""
        ):
            query = build_minimal_story._resolve_story_broll_query(page)
        self.assertEqual(query, "")

    def test_ecdsa_signature_scene_takes_priority_over_sha256_mining_scene(self):
        query = build_minimal_story.presentation.assign_broll_query({
            "title": "ECDSA、Schnorr 與 SHA-256，三種東西不能混成一團",
            "body": "",
        })
        self.assertIn("elliptic curve", query.lower())
        self.assertNotIn("mining hardware", query.lower())

    def test_shorts_native_fallback_uses_visible_ambient_motion(self):
        rendered = build_minimal_story._short_html(
            {"big": "動態背景測試", "lines": [], "dialogue": []},
            [0.0], broll_path=None,
        )
        self.assertIn("ambientDrift 7s", rendered)
        self.assertIn("translate3d(-5%,2%,0)", rendered)
        self.assertIn("translate3d(5%,-4%,0)", rendered)

    def test_minimal_story_telemetry_command_uses_valid_shell_continuations(self):
        from pathlib import Path
        workflow = (
            Path(__file__).resolve().parents[1]
            / ".github" / "workflows" / "minimal_story.yml"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "python3 -m scripts.production_telemetry_report \\\n"
            "            --stage-input production_stage_timings.jsonl \\\n"
            "            --ai-input ai_provider_usage.jsonl \\\n"
            "            --output production_telemetry_summary.json",
            workflow,
        )
        self.assertNotIn(
            "python3 -m scripts.production_telemetry_report \\\\\n",
            workflow,
        )
        self.assertNotIn("GEMINI_API_KEY", workflow)
        self.assertNotIn("OPENROUTER_API_KEY", workflow)
        self.assertNotIn("COPILOT_GITHUB_TOKEN", workflow)
        self.assertIn("MINI_STORY_PREBUILT_FILE", workflow)

    def test_build_pipeline_imports_the_transcript_act_detector(self):
        # build_custom_story calls this helper before deciding whether to bypass AI.
        self.assertTrue(callable(build_minimal_story._extract_transcript_act_sections))
        from scripts.story_research import _extract_transcript_act_sections
        self.assertIs(
            build_minimal_story._extract_transcript_act_sections,
            _extract_transcript_act_sections,
        )


    def test_shorts_uses_one_caption_source_and_adds_final_cta(self):
        page = {
            "big": "量子風險",
            "lines": ["這句口播字幕會重複", "視覺摘要"],
            "dialogue": [("男", "這句口播字幕會重複。")],
        }
        rendered = build_minimal_story._short_html(
            page, [0.0, 2.0], is_last=True, cta_delay=3.0
        )
        self.assertNotIn("這句口播字幕會重複", rendered)
        self.assertIn("視覺摘要", rendered)
        self.assertIn("觀看完整版", rendered)
        self.assertIn("追蹤訂閱《幣看深潛》", rendered)

class MiniStoryTranscriptCoverageTests(unittest.TestCase):
    def test_short_verbatim_act_passes_with_exact_tag_and_nonempty_dialogue(self):
        slides = [{
            "source_sections": ["第一幕：短章節"],
            "dialogue": [{"role": "男", "text": "這一幕雖然短，但原文口播完整保留。"}],
        }]
        self.assertTrue(
            build_minimal_story._transcript_section_has_dedicated_narration(
                "第一幕：短章節", slides
            )
        )

    def test_normalized_tuple_dialogue_is_recognized(self):
        slides = [{
            "source_sections": ["第一幕：標準化章節"],
            "dialogue": [("男", "標準化後的旁白仍必須算作有效內容。")],
        }]
        self.assertTrue(
            build_minimal_story._transcript_section_has_dedicated_narration(
                "第一幕：標準化章節", slides
            )
        )

    def test_transcript_act_fails_when_tag_is_missing_or_ambiguous(self):
        dialogue = [{"role": "男", "text": "有實際口播內容。"}]
        self.assertFalse(build_minimal_story._transcript_section_has_dedicated_narration(
            "第一幕：缺少標籤", [{"source_sections": [], "dialogue": dialogue}]
        ))
        self.assertFalse(build_minimal_story._transcript_section_has_dedicated_narration(
            "第一幕：多重標籤", [{
                "source_sections": ["第一幕：多重標籤", "第二幕：其他章節"],
                "dialogue": dialogue,
            }]
        ))

    def test_transcript_act_fails_when_dialogue_is_empty(self):
        self.assertFalse(build_minimal_story._transcript_section_has_dedicated_narration(
            "第一幕：空白", [{
                "source_sections": ["第一幕：空白"],
                "dialogue": [{"role": "男", "text": "   "}],
            }]
        ))

    def test_verbatim_coverage_uses_raw_titles_before_display_sanitization(self):
        first_narration = "第一幕的完整口播內容，保留研究脈絡、技術背景、推論依據與風險限制。" * 20
        second_narration = "第二幕的完整口播內容，說明 AI 對密碼學的影響、可能路徑與尚待驗證的限制。" * 20
        material = f"""第一幕：原始章節
主持人 A：
{first_narration}
主持人 B：
第一幕補充說明，逐項交代證據與判斷邊界。
第二幕：AI 對密碼學的影響
主持人 A：
{second_narration}
主持人 B：
第二幕補充說明，逐項交代證據與判斷邊界。
"""
        # Keep this fallback-path test independent of real production packages
        # in the repository root. Otherwise CHATGPT_MINI_STORY.json can hijack
        # the test and validate unrelated source chapter names.
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(build_minimal_story, "BASE_DIR", directory):
                with patch.object(
                    build_minimal_story, "_custom_target_range", return_value=(1, 10000)
                ):
                    story = build_minimal_story.build_custom_story(material, {})

        # Display normalization rewrites the acronym in the visible slide tag,
        # but the raw transcript coverage check must still accept its exact source.
        self.assertTrue(any(
            "自動化 對密碼學的影響" in " ".join(slide["source_sections"])
            for slide in story["slides"]
        ))
        self.assertGreaterEqual(len(story["slides"]), 2)



class MiniStoryPrebuiltIntegrationTests(unittest.TestCase):
    def test_prebuilt_story_requires_contextual_mascot_banter_and_a_two_host_exchange(self):
        material = "第一幕：研究背景\n主持人 A：研究內容。\n"
        story = {
            "opening": [{"role": "男", "text": "今天直接進入研究。"}],
            "closing": [{"role": "女", "text": "以上是本集整理。"}],
            "slides": [{
                "source_sections": ["第一幕：研究背景"],
                "dialogue": [
                    {"role": "男", "text": "一般研究說明。"},
                    {"role": "女", "text": "一般研究補充。"},
                ],
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            source_path = os.path.join(directory, "CHATGPT.TXT")
            package_path = os.path.join(directory, "CHATGPT_MINI_STORY.json")
            with open(source_path, "w", encoding="utf-8") as handle:
                handle.write(material)
            package = {
                "schema_version": 1,
                "source": {"file": "CHATGPT.TXT", "sha256": source_sha256(source_path)},
                "story": story,
            }
            with open(package_path, "w", encoding="utf-8") as handle:
                import json
                json.dump(package, handle, ensure_ascii=False)
            with self.assertRaisesRegex(ValueError, "至少需要 3 段"):
                load_prebuilt_story(
                    material, source_path, package_path, {}, ["第一幕：研究背景"],
                    1, 1000, lambda raw, *args, **kwargs: __import__("json").loads(raw),
                )

            story["slides"][0]["dialogue"] = [
                {"role": "男", "text": "汪，本汪先把這個風險拆開。"},
                {"role": "女", "text": "本喵先踩煞車，證據還沒到位。"},
                {"role": "男", "text": "收到，尾巴先不搖，繼續看數據。"},
            ]
            package["story"] = story
            with open(package_path, "w", encoding="utf-8") as handle:
                import json
                json.dump(package, handle, ensure_ascii=False)
            normalized, metadata = load_prebuilt_story(
                material, source_path, package_path, {}, ["第一幕：研究背景"],
                1, 1000, lambda raw, *args, **kwargs: __import__("json").loads(raw),
            )
        self.assertEqual(metadata["mascot_moment_count"], 3)
        self.assertGreaterEqual(metadata["banter_exchange_count"], 2)
        self.assertEqual(len(normalized["slides"]), 1)

    def test_mascot_banter_metrics_accept_structured_identity_and_pair_ids(self):
        metrics = _mascot_banter_metrics({
            "opening": [
                {"role": "男", "text": "先把風險拆開。", "mascot_cue": "dog", "interaction_id": "opening-1"},
                {"role": "女", "text": "我來檢查證據。", "mascot_cue": "cat", "interaction_id": "opening-1"},
            ],
            "slides": [{"dialogue": [
                {"role": "女", "text": "這個數字有問題。", "mascot_cue": "cat", "interaction_id": "slide-1"},
                {"role": "男", "text": "收到，我們重新核對。", "mascot_cue": "dog", "interaction_id": "slide-1"},
            ]}],
            "closing": [
                {"role": "女", "text": "本集先到這裡。", "mascot_cue": "cat"},
            ],
        })
        self.assertEqual(metrics["mascot_moment_count"], 5)
        self.assertEqual(metrics["banter_exchange_count"], 2)
        self.assertEqual(metrics["structured_mascot_moment_count"], 5)
        self.assertEqual(metrics["structured_banter_exchange_count"], 2)

    def test_structured_mascot_pairs_require_matching_interaction_ids(self):
        metrics = _mascot_banter_metrics({
            "opening": [
                {"role": "男", "text": "先看證據。", "mascot_cue": "dog", "interaction_id": "a"},
                {"role": "女", "text": "我來確認。", "mascot_cue": "cat", "interaction_id": "b"},
            ],
            "slides": [],
            "closing": [],
        })
        self.assertEqual(metrics["mascot_moment_count"], 2)
        self.assertEqual(metrics["banter_exchange_count"], 0)

    def test_mascot_banter_metrics_support_normalized_tuple_dialogue(self):
        metrics = _mascot_banter_metrics({
            "opening": [("男", "本汪先確認數據。")],
            "slides": [{"dialogue": [
                ("女", "本喵先踩煞車。"),
                ("男", "收到，尾巴先不搖。"),
            ]}],
            "closing": [],
        })
        self.assertEqual(metrics["mascot_moment_count"], 3)
        self.assertEqual(metrics["banter_exchange_count"], 1)

    def test_story_capture_keeps_body_smaller_and_can_fit_dense_slides(self):
        import inspect
        from media.story_capture import (
            BROLL_READY_TIMEOUT_MS, BROLL_PLAY_TIMEOUT_MS, _wait_for_broll_video,
        )
        source = inspect.getsource(render_slide_video)
        wait_source = inspect.getsource(_wait_for_broll_video)
        self.assertIn('el.matches(".big") ? 1.0 : 0.9', source)
        self.assertIn("const floor = minSize(el)", source)
        self.assertIn("Math.max(0.42, Math.min(0.98, ratio * 0.97))", source)
        self.assertIn("broll_state = _wait_for_broll_video(page)", source)
        self.assertIn("readyState >= 2 || !!v.error", wait_source)
        self.assertIn("currentTime > 0.15 || !!v.error", wait_source)
        self.assertEqual(BROLL_READY_TIMEOUT_MS, 12000)
        self.assertEqual(BROLL_PLAY_TIMEOUT_MS, 4000)

    def test_research_notes_without_prebuilt_package_stop_without_model_calls(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(build_minimal_story, "BASE_DIR", directory):
                with patch.object(
                    build_minimal_story.script_writer,
                    "call_gemini",
                    side_effect=AssertionError("runtime Gemini call is forbidden"),
                ):
                    with self.assertRaisesRegex(RuntimeError, "缺少 CHATGPT_MINI_STORY.json"):
                        build_minimal_story.build_custom_story(
                            "# 研究主題\n" + ("這是完整研究內容。" * 80), {}
                        )

    def test_prebuilt_package_is_selected_before_transcript_fallback(self):
        material = (
            "第一幕：研究背景\n主持人 A：研究背景與核心問題。\n"
            "第二幕：風險分析\n主持人 B：風險與限制。\n"
        )
        expected_story = {"topic_title": "預製片", "slides": [{"dialogue": [("男", "完整口播")]}]}
        with tempfile.TemporaryDirectory() as directory:
            source_path = os.path.join(directory, "CHATGPT.TXT")
            package_path = os.path.join(directory, "CHATGPT_MINI_STORY.json")
            with open(source_path, "w", encoding="utf-8") as handle:
                handle.write(material)
            with open(package_path, "w", encoding="utf-8") as handle:
                handle.write("{}")
            with patch.object(build_minimal_story, "BASE_DIR", directory):
                with patch.object(build_minimal_story, "_custom_target_range", return_value=(1, 1000)):
                    with patch.object(
                        build_minimal_story, "_extract_source_sections",
                        return_value=["第一幕：研究背景", "第二幕：風險分析"],
                    ):
                        with patch.object(
                            build_minimal_story, "load_prebuilt_story",
                            return_value=(expected_story, {
                                "section_count": 2, "slide_count": 1, "spoken_chars": 20
                            }),
                        ) as loader:
                            result = build_minimal_story.build_custom_story(material, {})
            self.assertIs(result, expected_story)
            loader.assert_called_once()

class MiniStoryChatGPTSourceTests(unittest.TestCase):
    def test_chatgpt_material_preserves_full_markdown_and_blank_lines(self):
        content = "《Mini Story 原稿》\n\n# 第一章\n\n" + ("保留第一段的完整研究內容與原始論證細節。\n\n" * 5) + "## 第二節\n" + ("保留第二段及其數據脈絡。\n" * 5)
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "CHATGPT.TXT")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(content)
            with patch.object(build_minimal_story, "BASE_DIR", directory):
                material, used_path = build_minimal_story.read_chatgpt_material()
        self.assertEqual(material, content.strip())
        self.assertEqual(used_path, path)

    def test_chatgpt_source_is_mandatory_and_never_falls_back(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(build_minimal_story, "BASE_DIR", directory):
                with self.assertRaisesRegex(FileNotFoundError, "必須使用"):
                    build_minimal_story.read_chatgpt_material()

    def test_chatgpt_source_too_short_stops_instead_of_using_news(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "CHATGPT.TXT")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("太短的腳本")
            with patch.object(build_minimal_story, "BASE_DIR", directory):
                with self.assertRaisesRegex(ValueError, "內容不足"):
                    build_minimal_story.read_chatgpt_material()


class MiniStoryMarketDataTests(unittest.TestCase):
    @patch(
        "build_minimal_story.market_data.fetch_market_quote",
        side_effect=[(65000.0, 1.25), (3200.0, -0.75)],
    )
    @patch(
        "build_minimal_story.market_data.fetch_coingecko_quotes",
        return_value={"BTCUSDT": {"price": 65000.0}},
    )
    def test_opening_prices_use_shared_validated_quote_provider(
        self, fetch_quotes, fetch_market_quote
    ):
        prices = build_minimal_story.fetch_opening_prices()

        self.assertEqual(prices["BTC"], {"usd": 65000.0, "change": 1.25})
        self.assertEqual(prices["ETH"], {"usd": 3200.0, "change": -0.75})
        fetch_quotes.assert_called_once_with()
        self.assertEqual(fetch_market_quote.call_count, 2)
        self.assertEqual(
            [call.args[0] for call in fetch_market_quote.call_args_list],
            ["BTCUSDT", "ETHUSDT"],
        )




class MiniStorySlideHtmlTests(unittest.TestCase):
    def test_slide_capture_entry_is_importable(self):
        self.assertTrue(callable(render_slide_video))

    def test_slide_html_escapes_user_text_and_applies_timing(self):
        document = _slide_html(
            {
                "big": "<測試標題>",
                "lines": ["來源支持的重點"],
                "metrics": [],
                "chart": None,
            },
            [0.75],
            None,
            "第 1 頁",
            slide_duration=5.0,
        )
        self.assertIn("&lt;測試標題&gt;", document)
        self.assertIn("--slide-duration:5.000s", document)

    def test_broll_background_is_embedded_as_data_uri(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as handle:
            handle.write(b"x" * 2048)
            path = handle.name
        try:
            markup = _broll_background_html(path)
            self.assertIn("data:video/mp4;base64,", markup)
            self.assertIn('class="broll"', markup)
        finally:
            os.unlink(path)


    def test_mini_story_uses_large_high_contrast_overlays(self):
        document = _slide_html(
            {"big": "BTC 市場觀察", "lines": ["價格跌破重要支撐"], "metrics": [], "chart": None},
            [0.0],
            None,
            "第 1 頁",
            slide_duration=8.0,
        )
        self.assertIn("font-size:clamp(68px,4.1vw,82px)", document)
        self.assertIn("font-size:clamp(34px,2.25vw,42px)", document)
        self.assertIn("font-size:clamp(52px,3.4vw,64px)", document)
        self.assertIn("text-shadow:0 2px 12px rgba(0,0,0,.98)", document)

    def test_slide_reveals_accumulate_instead_of_replacing_previous_points(self):
        document = _slide_html(
            {"big": "完整標題", "lines": ["第一個完整重點", "第二個完整重點"], "metrics": [], "chart": None},
            [0.0, 2.0],
            None,
            "第 1 頁",
            slide_duration=8.0,
        )
        self.assertIn(".insight.done { opacity:.72 !important; visibility:visible !important; }", document)
        self.assertIn("grid-template-columns:minmax(0,1fr)", document)
        self.assertIn("background:rgba(13,32,56,.96)", document)

    def test_broll_stays_full_screen_behind_editorial_card(self):
        document = _slide_html(
            {"big": "BTC 市場觀察", "lines": ["價格跌破重要支撐"], "metrics": [], "chart": None},
            [0.0],
            None,
            "第 1 頁",
            slide_duration=8.0,
        )
        self.assertIn("object-fit:cover; z-index:0; opacity:1", document)
        self.assertIn("z-index:3;", document)
        self.assertIn("background:rgba(10,25,46,.94)", document)



class MiniStoryConfigurationTests(unittest.TestCase):
    def test_mini_story_requests_enough_unique_broll_clips(self):
        import inspect

        source = inspect.getsource(build_minimal_story)
        self.assertIn("max_clips=3", source)
        self.assertIn("clip_seconds=5.0", source)

    def test_mini_story_shorts_validate_audio_video_and_narration_duration(self):
        import inspect

        source = inspect.getsource(build_minimal_story.render_short_story)
        helper = inspect.getsource(__import__("media.short_output", fromlist=["finalize_short_output"]).finalize_short_output)
        self.assertIn("finalize_short_output(", source)
        self.assertIn("narration_duration=short_total", source)
        self.assertIn("final_tolerance=1.25", source)
        self.assertIn("production_core.validate_output(", helper)
        self.assertIn("expected_dimensions=", helper)

    def test_story_pages_preserve_model_visual_metadata(self):
        story = {
            "topic_title": "量子威脅",
            "opening": [("男", "先介紹威脅。")],
            "slides": [{
                "big": "SHA-256 雜湊",
                "lines": ["量子運算可能改變安全假設"],
                "visual_type": "broll",
                "composition": "side_panel",
                "visual_query": "SHA-256 hashing computer security laboratory",
                "visual_prompt": "documentary photograph of cryptographic hash computation",
                "overlay_text": "雜湊安全性",
                "emphasis_words": ["SHA-256"],
                "transition": "wipe",
                "notebooklm_slide_path": "/tmp/studio-page.png",
                "notebooklm_slide_sha256": "a" * 64,
                "notebooklm_slide_page": 3,
                "notebooklm_slide_score": 0.81,
                "notebooklm_slide_title": "SHA-256 雜湊證據",
                "visual_direction": {
                    "narrative_role": "evidence",
                    "visual_beat": "evidence_reveal",
                },
                "narrative_role": "evidence",
                "visual_beat": "evidence_reveal",
                "dialogue": [("女", "量子電腦可能影響現有密碼學。")],
            }],
        }
        page = build_minimal_story.build_pages(story)[1]
        self.assertEqual(page["visual_type"], "broll")
        self.assertEqual(page["visual_query"], "SHA-256 hashing computer security laboratory")
        self.assertEqual(page["visual_prompt"], "documentary photograph of cryptographic hash computation")
        self.assertEqual(page["composition"], "full_bleed")
        self.assertEqual(page["overlay_text"], "雜湊安全性")
        self.assertEqual(page["emphasis_words"], ["SHA-256"])
        self.assertEqual(page["transition"], "wipe")
        self.assertEqual(page["notebooklm_slide_path"], "/tmp/studio-page.png")
        self.assertEqual(page["notebooklm_slide_sha256"], "a" * 64)
        self.assertEqual(page["notebooklm_slide_page"], 3)
        self.assertEqual(page["notebooklm_slide_score"], 0.81)
        self.assertEqual(page["notebooklm_slide_title"], "SHA-256 雜湊證據")
        self.assertEqual(page["visual_direction"]["narrative_role"], "evidence")
        self.assertEqual(page["narrative_role"], "evidence")
        self.assertEqual(page["visual_beat"], "evidence_reveal")
        rendered = _slide_html(page, [0.0], None, "evidence", slide_duration=5.0)
        self.assertIn('data-narrative-role="evidence"', rendered)
        self.assertIn('data-visual-beat="evidence_reveal"', rendered)

    def test_notebooklm_studio_is_selected_only_when_validated_broll_is_absent(self):
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as handle:
            handle.write(b"\xff\xd8\xff" + b"studio-page" * 200)
            studio_path = handle.name
        try:
            slide = {
                "big": "穩定幣供給版圖",
                "layout": "evidence",
                "visual_type": "broll",
                "notebooklm_slide_path": studio_path,
            }
            selected = resolve_story_visual_asset(slide, None)
            self.assertEqual(selected["source"], "notebooklm_studio")
            self.assertEqual(selected["path"], studio_path)
            rendered = _slide_html(slide, [0.0], None, "Studio scene", slide_duration=5.0)
            self.assertIn("visual-panel", rendered)
            self.assertIn("data:image/jpeg;base64,", rendered)
            preferred = resolve_story_visual_asset(slide, "pixabay.mp4")
            self.assertEqual(preferred["source"], "pixabay")
            self.assertEqual(preferred["path"], "pixabay.mp4")
        finally:
            os.unlink(studio_path)

    def test_story_visual_query_rejects_generic_crypto_searches(self):
        self.assertFalse(build_minimal_story._story_visual_query_is_specific("bitcoin trading chart"))
        self.assertFalse(build_minimal_story._story_visual_query_is_specific(
            "bitcoin financial market trading data chart"
        ))
        self.assertTrue(build_minimal_story._story_visual_query_is_specific(
            "SHA-256 cryptographic hashing laboratory"
        ))
        self.assertTrue(build_minimal_story._story_visual_query_is_specific(
            "bitcoin mining rigs industrial facility"
        ))

    def test_story_opening_title_and_summary_keep_complete_text(self):
        title = "2026年重大安控考驗：Orchid 與 Ironwood"
        summary = "第一個完整論點，第二個完整論點，以及第三個完整論點。"
        pages = build_minimal_story.build_pages({
            "topic_title": title,
            "topic_summary": summary,
            "opening": [("男", "開場完整口播")],
            "slides": [],
        })
        self.assertEqual(pages[0]["big"], title)
        self.assertEqual("".join(pages[0]["lines"]), "第1個完整論點第2個完整論點以及第3個完整論點")

    def test_story_build_pages_appends_a_spoken_closing_page(self):
        pages = build_minimal_story.build_pages({
            "topic_title": "完整主題",
            "topic_summary": "開場摘要。",
            "opening": [("男", "先提出問題。")],
            "slides": [
                {
                    "big": "核心證據",
                    "lines": ["數據支持的重點"],
                    "dialogue": [("女", "這是核心證據。")],
                }
            ],
            "closing_title": "目前證據仍有邊界",
            "closing": [("男", "目前證據支持這個結論。"), ("女", "後續仍要觀察新證據。")],
        })
        self.assertEqual(pages[-1]["big"], "目前證據仍有邊界")
        self.assertEqual(
            pages[-1]["dialogue"],
            [("男", "目前證據支持這個結論。"), ("女", "後續仍要觀察新證據。")],
        )
        self.assertEqual(
            pages[-1]["lines"],
            [],
            "Closing narration must remain subtitles/audio, not be copied into slide content.",
        )

    def test_shorts_composite_both_hosts_and_rebase_speaker_intervals(self):
        import inspect

        source = inspect.getsource(build_minimal_story)
        short_source = inspect.getsource(build_minimal_story.render_short_story)
        self.assertIn("def _mux_short_story_avatars", source)
        self.assertIn("mux_vertical_speaker_avatars", source)
        self.assertIn("_mux_vertical_speaker_avatars(", source)
        self.assertIn("short_speaker_intervals", short_source)
        self.assertIn('"story_short.mp4", "story_short_avatars.mp4"', short_source)
        self.assertIn("以太喵與比特汪", source)

    def test_shorts_requires_vertical_broll_or_native_background_without_landscape_crop(self):
        import inspect

        source = inspect.getsource(build_minimal_story.render_short_story)
        self.assertIn("orientation=broll_engine.VERTICAL", source)
        self.assertNotIn("orientation=broll_engine.HORIZONTAL", source)
        self.assertIn("不使用橫式素材硬裁切", source)
        self.assertIn("改用原生動態背景；不以無關素材補位", source)
        self.assertIn("_short_html(item[\"page\"], item[\"reveal\"], short_broll_path", source)

    def test_short_story_selects_opening_content_and_closing_pages(self):
        import inspect

        source = inspect.getsource(build_minimal_story.render_short_story)
        self.assertIn("_select_minimal_short_story_pages", source)
        self.assertIn("short_offset + max(0.0, start - page_start)", source)

    def test_short_story_selection_keeps_full_ending_under_90_seconds(self):
        pages = [
            {"dur": 20.0, "page": {"big": "開場"}},
            {"dur": 25.0, "page": {"big": "核心證據"}},
            {"dur": 30.0, "page": {"big": "補充分析"}},
            {"dur": 25.0, "page": {"big": "結論"}},
        ]

        selected = build_minimal_story._select_minimal_short_story_pages(pages)

        self.assertEqual([item["page"]["big"] for item in selected],
                         ["開場", "核心證據", "結論"])
        self.assertEqual(sum(item["dur"] for item in selected), 70.0)

    def test_short_story_selection_stops_before_oversized_middle_page(self):
        pages = [
            {"dur": 20.0, "page": {"big": "開場"}},
            {"dur": 55.0, "page": {"big": "過長核心"}},
            {"dur": 15.0, "page": {"big": "不應跳接的後續"}},
            {"dur": 25.0, "page": {"big": "結論"}},
        ]

        selected = build_minimal_story._select_minimal_short_story_pages(pages)

        self.assertEqual([item["page"]["big"] for item in selected],
                         ["開場", "結論"])
        self.assertEqual(sum(item["dur"] for item in selected), 45.0)

    def test_short_story_selection_rejects_opening_and_ending_over_limit(self):
        pages = [
            {"dur": 50.0, "page": {"big": "開場"}},
            {"dur": 45.0, "page": {"big": "結論"}},
        ]

        with self.assertRaisesRegex(RuntimeError, "必須縮寫旁白"):
            build_minimal_story._select_minimal_short_story_pages(pages)

    def test_reveal_timeline_starts_after_capture_assets_are_ready(self):
        import inspect

        slide_html = _slide_html(
            {"big": "同步測試", "lines": ["第一點", "第二點"], "metrics": [], "chart": None},
            [0.0, 2.0], None, "第 1 頁", slide_duration=5.0,
        )
        capture_source = inspect.getsource(render_slide_video)
        self.assertIn("window.startRevealTimeline", slide_html)
        self.assertIn("window.startRevealTimeline && window.startRevealTimeline()", capture_source)

    def test_summary_line_split_does_not_cut_or_drop_phrases(self):
        summary = "Ironwood 新池強化供給，可能改變流動性結構；Orchid 安全模型仍需觀察。"
        lines = build_minimal_story._split_summary_lines(summary)
        self.assertIn("Ironwood 新池強化供給", lines[0])
        self.assertIn("可能改變流動性結構", lines[1])
        self.assertTrue(any("Orchid" in line for line in lines))

    def test_story_configuration_is_present(self):
        self.assertEqual(
            (build_minimal_story.TARGET_MIN_CHARS, build_minimal_story.TARGET_MAX_CHARS),
            (2600, 3400),
        )
        self.assertEqual(
            (build_minimal_story.MAX_LINES_PER_SLIDE, build_minimal_story.MAX_LINE_CHARS),
            (4, 42),
        )
        self.assertIn("CHATGPT.TXT", build_minimal_story.CHATGPT_FILENAMES)
        self.assertEqual(build_minimal_story.CHATGPT_MIN_CHARS, 100)

class MiniStoryScenePreflightTests(unittest.TestCase):
    def test_preflight_report_is_written_incrementally_with_counts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "scene_preflight.json")
            report = {
                "scenes": [
                    {"scene": 1, "status": "passed", "decision": "keep_selected_visual"},
                    {"scene": 2, "status": "warning", "decision": "recovered_with_native_fallback"},
                ],
            }
            build_minimal_story._write_story_scene_preflight(report, path)
            with open(path, "r", encoding="utf-8") as handle:
                saved = __import__("json").load(handle)
            self.assertEqual(saved["completed_scenes"], 2)
            self.assertEqual(saved["fallback_scene_count"], 1)
            self.assertEqual(saved["failed_scene_count"], 0)
            self.assertFalse(os.path.exists(path + ".tmp"))

    def test_scene_preflight_rejects_unreadable_or_wrong_duration_segment(self):
        with patch(
            "media.ffmpeg_utils.verify_media_output",
            side_effect=RuntimeError("segment_duration_invalid"),
        ):
            with self.assertRaisesRegex(RuntimeError, "segment_duration_invalid"):
                build_minimal_story._audit_story_scene_preflight(
                    "scene.mp4", 12.0, "bitcoin mining hardware", "full_bleed",
                    has_broll=True,
                )

    def test_scene_preflight_keeps_motion_warning_advisory_but_reports_it(self):
        with patch("media.ffmpeg_utils.verify_media_output", return_value=12.0), patch(
            "media.visual_qa.analyze_rendered_video",
            return_value={
                "status": "warning",
                "warnings": [{"code": "visual_stall_suspected"}],
            },
        ), patch(
            "media.visual_qa.audit_rendered_scene_relevance",
            return_value={"status": "ok", "accepted": 1, "rejected": 0},
        ):
            result = build_minimal_story._audit_story_scene_preflight(
                "scene.mp4", 12.0, "bitcoin mining hardware", "full_bleed",
                has_broll=True,
            )
        self.assertEqual(result["status"], "warning")
        self.assertEqual(result["hard_frame_warnings"], [])

    def test_scene_preflight_flags_persistent_black_frames_as_hard_failure(self):
        with patch("media.ffmpeg_utils.verify_media_output", return_value=12.0), patch(
            "media.visual_qa.analyze_rendered_video",
            return_value={
                "status": "warning",
                "warnings": [{"code": "dark_frames_detected"}],
            },
        ), patch(
            "media.visual_qa.audit_rendered_scene_relevance",
            return_value={"status": "ok", "accepted": 1, "rejected": 0},
        ):
            result = build_minimal_story._audit_story_scene_preflight(
                "scene.mp4", 12.0, "bitcoin mining hardware", "full_bleed",
                has_broll=True,
            )
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["hard_frame_warnings"][0]["code"], "dark_frames_detected")


if __name__ == "__main__":
    unittest.main()


class MiniStoryQualityGuardTests(unittest.TestCase):
    def test_custom_story_requires_prebuilt_package_instead_of_runtime_expansion(self):
        import inspect
        source = inspect.getsource(build_minimal_story.build_custom_story)
        self.assertIn("load_prebuilt_story(", source)
        self.assertIn("CHATGPT_MINI_STORY.json", source)
        self.assertNotIn("script_writer.call_gemini(", source)
        self.assertIn("不會呼叫 Gemini", source)

    def test_custom_story_prompt_includes_tts_emotion_tags(self):
        prompt = build_minimal_story._build_custom_prompt(
            "# 第一篇｜測試章節\\n原稿內容" * 20,
            {"BTC": None, "ETH": None}, 4500, 6000,
        )
        for tag in ("[serious]", "[analytical]", "[debate]", "[excited]"):
            self.assertIn(tag, prompt)
