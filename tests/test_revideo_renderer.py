"""Offline contract tests for the Revideo production adapter."""
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from media.revideo_renderer import _chart_payload, _frame_normalization_filter, _layout, _manual_asset_schedule, _media_type, _resolve_manual_source, _scene_payload, _select_source_media
from media.story_capture import render_slide_video


class RevideoRendererTests(unittest.TestCase):
    def test_frame_normalization_filter_enforces_exact_cfr_frame_count(self):
        self.assertEqual(
            _frame_normalization_filter(60, 30),
            "fps=30,tpad=stop_mode=clone:stop_duration=1,trim=end_frame=60,setpts=N/(30*TB),format=yuv420p",
        )
        self.assertEqual(
            _frame_normalization_filter(91, 25),
            "fps=25,tpad=stop_mode=clone:stop_duration=1,trim=end_frame=91,setpts=N/(25*TB),format=yuv420p",
        )

    def test_shared_scene_entrypoint_calls_real_revideo_adapter_when_enabled(self):
        with patch.dict(os.environ, {"REVIDEO_ENABLED": "true"}):
            with patch("media.revideo_renderer.render_revideo_slide", return_value="scene.mp4") as render:
                result = render_slide_video(
                    7, {"title": "資金流向", "layout": "process_flow"},
                    3.0, [0.4, 1.2], None, None, "integration test",
                    frame_count=90, output_path="scene.mp4", audit_path="audit.jsonl",
                )
        self.assertEqual(result, "scene.mp4")
        render.assert_called_once()
        self.assertEqual(render.call_args.kwargs["frame_count"], 90)
        self.assertEqual(render.call_args.kwargs["reveal_seconds"], [0.4, 1.2])

    def test_daily_and_mini_story_workflows_enable_revideo(self):
        root = Path(__file__).resolve().parents[1]
        for workflow in ("render.yml", "minimal_story.yml"):
            content = (root / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
            self.assertIn("REVIDEO_ENABLED: 'true'", content, workflow)

    def test_layout_uses_visual_director_output(self):
        scene = {
            "layout": "impact_quote",
            "visual_direction": {"layout": "process_flow", "narrative_role": "mechanism"},
        }
        self.assertEqual(_layout(scene), "process_flow")

    def test_scene_payload_preserves_scene_specific_visual_data(self):
        payload = _scene_payload({
            "big": "穩定幣資金流",
            "layout": "process_flow",
            "visual_elements": {"steps": [
                {"label": "發行", "detail": "鑄造穩定幣"},
                {"label": "流通", "detail": "進入公鏈"},
            ]},
        }, 8, "/production-assets/demo.mp4")
        self.assertEqual(payload["title"], "穩定幣資金流")
        self.assertEqual(len(payload["steps"]), 2)
        self.assertEqual(payload["mediaType"], "video")
        self.assertEqual(payload["layout"], "process_flow")

    def test_plain_string_steps_are_not_duplicated_as_heading_and_body(self):
        payload = _scene_payload({
            "title": "穩定幣流向",
            "layout": "process_flow",
            "flow_steps": ["發行", "進入公鏈", "支付結算"],
        }, 8)
        self.assertEqual([item["label"] for item in payload["steps"]], ["發行", "進入公鏈", "支付結算"])
        self.assertTrue(all(not item["detail"] for item in payload["steps"]))

    def test_process_steps_apply_the_slide_number_cap_and_max_three_cards(self):
        # MVRV S1 總覽頁：舊版流程卡片一次出現 6 個數字（日期＋EP02＋冷熱區間），
        # 且 4 張卡片在 42px 下一定被截斷。密度上限擴到 steps 後，超標的步驟
        # 整列捨去（數字仍在口播裡）；卡片最多 3 張，卡寬 470px 才放得下標題。
        payload = _scene_payload({
            "title": "MVRV 估值溫度計：市值除以實現市值，到底在量什麼？",
            "big": "MVRV 估值溫度計：市值除以實現市值，到底在量什麼？",
            "layout": "process",
            "lines": [
                "以 2026-12-11 前可查證的公開資料",
                "拆解 MVRV 估值溫度計：市值除以實現市值",
                "量的是全市場平均未實現獲利",
                "依頻道 evergreen EP02 的4個冷熱區間（低於 1 1-2.4 2.4-3.5 高於 3.5）對照歷史頂部與底部",
                "說明頂部數值逐週期下降 ETF 時代區間可能下移",
                "再介紹 Z-Score 的標準化算法與長短期持有者的差異",
                "最後講清楚 MVRV 的限制：它描述週期溫度 不是買賣指令",
            ],
        }, 47.784)
        labels = [item["label"] for item in payload["steps"]]
        self.assertEqual(len(labels), 3)
        self.assertEqual(labels[0], "以 2026-12-11 前可查證的公開資料")
        self.assertNotIn("EP02", " ".join(labels))
        from media.slide_overlay_plan import _visible_numbers
        visible = set()
        for label in labels:
            visible |= _visible_numbers(label)
        self.assertLessEqual(len(visible), 3)

    def test_narration_reveal_timestamps_and_daily_comparison_data_are_forwarded(self):
        payload = _scene_payload({
            "title": "兩種受惠定義",
            "layout": "versus_clash",
            "compare_positive": "鏈上使用量增加",
            "compare_risk": "代幣價值捕捉有限",
        }, 8, None, [0.4, 3.2])
        self.assertEqual(payload["revealTimestamps"], [0.4, 3.2])
        self.assertEqual(payload["left"], ["鏈上使用量增加"])
        self.assertEqual(payload["right"], ["代幣價值捕捉有限"])

    def test_comparison_layout_preserves_authored_side_headings(self):
        payload = _scene_payload({
            "layout": "versus_clash",
            "visual_elements": {
                "left_title": "公鏈使用量",
                "left_points": ["穩定幣交易增加"],
                "right_title": "代幣價值捕捉",
                "right_points": ["手續費未必回流代幣"],
            },
        }, 8)
        self.assertEqual(payload["leftTitle"], "公鏈使用量")
        self.assertEqual(payload["rightTitle"], "代幣價值捕捉")

    def test_visual_director_media_composition_is_forwarded_to_revideo(self):
        payload = _scene_payload({
            "title": "資金流向",
            "layout": "process_flow",
            "visual_direction": {"layout": "process_flow", "media_composition": "split_right"},
        }, 8, "/production-assets/demo.mp4", media_role="broll")
        self.assertEqual(payload["mediaComposition"], "split_right")

    def test_visual_director_motion_and_beat_are_forwarded_to_renderer(self):
        payload = _scene_payload({
            "title": "資金流向",
            "layout": "process_flow",
            "visual_direction": {
                "layout": "process_flow",
                "narrative_role": "mechanism",
                "motion": "parallax",
                "reveal_motion": "process",
                "visual_beat": "mechanism_reveal",
            },
        }, 8)
        self.assertEqual(payload["role"], "mechanism")
        self.assertEqual(payload["motion"], "parallax")
        self.assertEqual(payload["revealMotion"], "process")
        self.assertEqual(payload["visualBeat"], "mechanism_reveal")

    def test_evidence_layout_keeps_claim_and_supporting_material_separate(self):
        payload = _scene_payload({
            "title": "數據顯示資金集中",
            "layout": "evidence",
            "visual_elements": {
                "headline": "Ethereum 穩定幣存量領先",
                "excerpt": "多種穩定幣與金融應用共同構成需求",
                "takeaway": "存量不等於單鏈交易量",
            },
        }, 8)
        self.assertEqual(payload["quote"], "Ethereum 穩定幣存量領先")
        self.assertEqual(len(payload["supporting"]), 2)
        self.assertIn("多種穩定幣", payload["supporting"][0]["label"])

    def test_timeline_layout_derives_events_from_authored_scene_lines(self):
        payload = _scene_payload({
            "title": "穩定幣採用演進",
            "layout": "timeline_steps",
            "lines": ["2020：支付開始擴大", "2024：金融機構加入"],
        }, 8)
        self.assertEqual(len(payload["events"]), 2)
        self.assertIn("2020", payload["events"][0]["label"])

    def test_metric_spotlight_is_converted_to_renderable_card(self):
        payload = _scene_payload({
            "title": "資金流入",
            "layout": "metric_spotlight",
            "visual_elements": {
                "label": "單日淨流入", "value": "US$420M",
                "period": "單日", "context": "資金需求增加",
            },
        }, 6)
        self.assertEqual(payload["cards"][0]["label"], "單日淨流入")
        self.assertEqual(payload["cards"][0]["value"], "US$420M")

    def test_visual_priority_uses_broll_before_studio_page(self):
        path, role = _select_source_media({
            "_visual_asset_path": "/studio/page.png",
            "_visual_asset_source": "notebooklm_studio",
            "notebooklm_slide_path": "/studio/page.png",
        }, "/broll/clip.mp4")
        self.assertEqual(path, "/broll/clip.mp4")
        self.assertEqual(role, "broll")

    def test_book_manual_asset_has_priority_over_broll_and_forwards_timing(self):
        path, role = _select_source_media({
            "_visual_asset_path": "/manual/clip.mp4",
            "_visual_asset_source": "book_manual",
            "book_manual_image": {"path": "/manual/clip.mp4"},
        }, "/broll/automatic.mp4")
        self.assertEqual(path, "/manual/clip.mp4")
        self.assertEqual(role, "book_manual")
        payload = _scene_payload({
            "title": "Coinbase 歷史",
            "_book_manual_media": {
                "start_seconds": 5,
                "duration_seconds": 7,
                "position": "left",
                "fit": "cover",
            },
        }, 20, "/production-assets/manual.mp4", media_role="book_manual")
        self.assertEqual(payload["manualMediaStart"], 5)
        self.assertEqual(payload["manualMediaDuration"], 7)
        self.assertEqual(payload["manualMediaPosition"], "left")
        self.assertEqual(payload["manualMediaFit"], "cover")
        self.assertEqual(payload["mediaRole"], "book_manual")
        for position in ("right", "left", "left_wide", "right_wide", "full_background", "full_overlay"):
            with self.subTest(position=position):
                positioned = _scene_payload({
                    "_book_manual_media": {"position": position, "motion": "process", "duration_seconds": 3600},
                }, 20, "/production-assets/manual.mp4", media_role="book_manual")
                self.assertEqual(positioned["manualMediaPosition"], position)
                self.assertEqual(positioned["manualMediaMotion"], "process")
                self.assertEqual(positioned["manualMediaDuration"], 3600)

    def test_manual_mp4_copy_trims_source_and_normalizes_silent_panel(self):
        import tempfile
        from media.revideo_renderer import _copy_media
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mp4"
            source.write_bytes(b"fake-mp4-source")
            engine = root / "revideo_engine"
            commands = []
            def fake_ffmpeg(command, **kwargs):
                commands.append(command)
                Path(command[-1]).write_bytes(b"x" * 2048)
            with patch("media.revideo_renderer.subprocess.run", side_effect=fake_ffmpeg):
                url = _copy_media(
                    engine, source, source_start_seconds=3.5,
                    source_end_seconds=11.5, panel=True, fit="cover",
                )
            self.assertTrue(url.endswith(".h264-v2.mp4"))
            command = commands[0]
            self.assertEqual(command[command.index("-ss") + 1], "3.500")
            self.assertEqual(command[command.index("-t") + 1], "8.000")
            self.assertIn("crop=720:600", command[command.index("-vf") + 1])
            self.assertIn("-an", command)

    def test_manual_media_normalization_matches_fullscreen_and_wide_layout_sizes(self):
        import tempfile
        from media.revideo_renderer import _copy_media

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mp4"
            source.write_bytes(b"fake-mp4-source")
            engine = root / "revideo_engine"
            commands = []

            def fake_ffmpeg(command, **kwargs):
                commands.append(command)
                Path(command[-1]).write_bytes(b"x" * 2048)

            with patch("media.revideo_renderer.subprocess.run", side_effect=fake_ffmpeg):
                _copy_media(engine, source, panel=True, fit="cover", panel_size=(1920, 1080))
                _copy_media(engine, source, panel=True, fit="cover", panel_size=(940, 660))

            filters = [command[command.index("-vf") + 1] for command in commands]
            self.assertIn("crop=1920:1080", filters[0])
            self.assertIn("crop=940:660", filters[1])

    def test_selected_studio_page_is_used_when_no_broll_exists(self):
        path, role = _select_source_media({
            "_visual_asset_path": "/studio/page.png",
            "_visual_asset_source": "notebooklm_studio",
            "notebooklm_slide_path": "/studio/page.png",
        })
        self.assertEqual(path, "/studio/page.png")
        self.assertEqual(role, "notebooklm")

    def test_native_chart_choice_does_not_fall_through_to_attached_studio_page(self):
        path, role = _select_source_media({
            "_visual_asset_path": None,
            "_visual_asset_source": "native",
            "notebooklm_slide_path": "/studio/page.png",
            "chart": {"points": [{"label": "A", "value": 1}]},
        })
        self.assertIsNone(path)
        self.assertEqual(role, "native")

    def test_eligible_bar_chart_prefers_native_animation_over_static_image(self):
        path, role = _select_source_media({
            "_visual_asset_path": "/charts/chart.png",
            "_visual_asset_source": "native",
            "chart_path": "/charts/chart.png",
            "layout": "bar_comparison",
            "chart": {"points": [
                {"label": "A", "value": 10},
                {"label": "B", "value": 20},
            ]},
        })
        self.assertIsNone(path)
        self.assertEqual(role, "native")

    def test_native_chart_image_is_preserved_when_studio_is_ineligible(self):
        path, role = _select_source_media({
            "_visual_asset_path": None,
            "_visual_asset_source": "native",
            "chart_path": "/charts/chart.png",
            "notebooklm_slide_path": "/studio/page.png",
        })
        self.assertEqual(path, "/charts/chart.png")
        self.assertEqual(role, "chart")

    def test_chart_data_is_forwarded_for_native_animated_bar_scene(self):
        payload = _scene_payload({
            "title": "各公鏈穩定幣供應量",
            "layout": "bar_comparison",
            "chart": {
                "unit": "US$B",
                "points": [
                    {"label": "Ethereum", "value": 120, "display": "120B"},
                    {"label": "Tron", "value": 75, "display": "75B"},
                ],
            },
        }, 8)
        self.assertEqual(payload["chart"]["unit"], "US$B")
        self.assertEqual(payload["chart"]["points"][0]["value"], 120)
        self.assertEqual(payload["chart"]["points"][1]["display"], "75B")

    def test_chart_payload_rejects_non_numeric_values(self):
        chart = _chart_payload({"points": [
            {"label": "Valid", "value": 12},
            {"label": "Invalid", "value": "unknown"},
        ]})
        self.assertEqual(len(chart["points"]), 1)

    def test_missing_visual_asset_stays_native_instead_of_becoming_notebooklm(self):
        for scene in (
            {},
            {"title": "原生動態圖表", "layout": "bar_comparison",
             "chart": {"points": [{"label": "A", "value": 10}, {"label": "B", "value": 20}]}},
        ):
            with self.subTest(scene=scene):
                path, role = _select_source_media(scene)
                self.assertIsNone(path)
                self.assertEqual(role, "native")

    def test_notebooklm_role_requires_an_actual_selected_asset(self):
        path, role = _select_source_media({
            "_visual_asset_path": None,
            "_visual_asset_source": "notebooklm_studio",
            "notebooklm_slide_path": None,
        })
        self.assertIsNone(path)
        self.assertEqual(role, "native")

    def test_media_type_is_explicit_and_rejects_unknown_assets(self):
        self.assertEqual(_media_type("clip.mp4"), "video")
        self.assertEqual(_media_type("chart.png"), "image")
        self.assertIsNone(_media_type("document.pdf"))

    def test_manual_visual_assets_are_scheduled_sequentially_with_gaps(self):
        schedule = _manual_asset_schedule([
            {"id": "second", "start_seconds": 8, "duration_seconds": 3},
            {"id": "first", "start_seconds": 1, "duration_seconds": 4},
        ], 20)
        self.assertEqual([row["asset"]["id"] for row in schedule], ["first", "second"])
        self.assertEqual(schedule[0]["start"], 1)
        self.assertEqual(schedule[0]["end"], 5)
        self.assertEqual(schedule[1]["start"], 8)

    def test_manual_visual_asset_schedule_rejects_overlapping_windows(self):
        with self.assertRaisesRegex(ValueError, "顯示時間重疊"):
            _manual_asset_schedule([
                {"id": "first", "start_seconds": 1, "duration_seconds": 5},
                {"id": "second", "start_seconds": 4, "duration_seconds": 3},
            ], 20)

    def test_manual_visual_assets_in_one_scene_must_share_panel_position(self):
        with self.assertRaisesRegex(ValueError, "相同畫面版型"):
            _manual_asset_schedule([
                {"id": "left", "start_seconds": 1, "duration_seconds": 2, "position": "left"},
                {"id": "right", "start_seconds": 5, "duration_seconds": 2, "position": "right"},
            ], 20)

    def test_overlay_plan_is_attached_only_to_broll_and_manual_scenes(self):
        scene = {
            "big": "公鑰是否曝光，決定風險類型",
            "lines": ["P2PK、P2TR：公鑰可直接在鏈上看見", "重複使用地址會增加長期暴露"],
            "visual_direction": {"media_composition": "split_left", "narrative_role": "mechanism"},
            "_narration_segments": [
                {"text": "P2PK 和 P2TR 的公鑰可以直接在鏈上看見。", "start": 0.0, "duration": 9.0},
                {"text": "重複使用地址會增加長期暴露的風險。", "start": 9.0, "duration": 9.0},
            ],
        }
        native = _scene_payload(scene, 18)
        self.assertIsNone(native["overlay"])
        broll = _scene_payload(scene, 18, "/production-assets/clip.mp4", [1.0, 2.0], "broll")
        overlay = broll["overlay"]
        self.assertEqual(overlay["composition"], "split_left")
        self.assertEqual(overlay["mode"], "points")
        self.assertEqual(overlay["timingSource"], "narration_aligned")
        self.assertEqual(overlay["accent"], "#39c6b0")
        self.assertEqual(overlay["findings"], [])
        self.assertEqual(
            [item["raw"] for item in overlay["texts"]],
            ["公鑰是否曝光，決定風險類型"] + scene["lines"],
        )
        # 口播內容不會被排版流程改寫或回寫到 payload 的其他欄位。
        self.assertEqual(scene["_narration_segments"][0]["text"], "P2PK 和 P2TR 的公鑰可以直接在鏈上看見。")
        import json
        json.dumps(broll, ensure_ascii=False)

    def test_manual_windows_and_gap_fill_state_are_forwarded(self):
        payload = _scene_payload({
            "title": "Coinbase 歷史",
            "_book_manual_media": {
                "position": "right_wide", "gap_fill": True,
                "windows": [
                    {"start": 2, "end": 9.5, "motion": "timeline", "id": "a"},
                    {"start": 14, "end": 20, "id": "b"},
                    "invalid",
                ],
            },
        }, 30, "/production-assets/manual.mp4", media_role="book_manual")
        self.assertEqual(payload["manualWindows"], [
            {"start": 2.0, "end": 9.5, "motion": "timeline"},
            {"start": 14.0, "end": 20.0, "motion": "evidence"},
        ])
        self.assertTrue(payload["manualGapFill"])
        panel = payload["overlay"]["manualPanel"]
        self.assertEqual((panel["mediaWidth"], panel["mediaHeight"]), (940, 600))
        self.assertEqual(payload["overlay"]["composition"], "right_wide")
        plain = _scene_payload({"title": "一般頁"}, 10)
        self.assertEqual(plain["manualWindows"], [])
        self.assertFalse(plain["manualGapFill"])

    def test_manual_timeline_gaps_are_filled_with_scene_broll_at_panel_size(self):
        from media.revideo_renderer import _manual_timeline_command, _manual_timeline_segments

        schedule = _manual_asset_schedule([
            {"id": "first", "start_seconds": 4, "duration_seconds": 6},
            {"id": "second", "start_seconds": 15, "duration_seconds": 5},
        ], 30)
        segments = _manual_timeline_segments(
            [(schedule[0], Path("first.png")), (schedule[1], Path("second.mp4"))], 30,
        )
        self.assertEqual(
            [(kind, round(seconds, 3), round(start, 3)) for kind, _, seconds, start in segments],
            [("gap", 4.0, 0.0), ("media", 6.0, 4.0), ("gap", 5.0, 10.0), ("media", 5.0, 15.0), ("gap", 10.0, 20.0)],
        )
        self.assertAlmostEqual(sum(seconds for _, _, seconds, _ in segments), 30.0)

        filled = _manual_timeline_command(segments, (940, 600), "out.mp4", 30, gap_fill_path="reel.mp4")
        graph = filled[filled.index("-filter_complex") + 1]
        self.assertEqual(filled.count("reel.mp4"), 3)
        # 空檔依本幕時間軸位置從 B-roll 取段，而不是每次都從頭播放。
        seeks = [filled[index + 1] for index, value in enumerate(filled) if value == "-ss"]
        self.assertEqual(seeks, ["0.000", "10.000", "20.000"])
        self.assertIn("scale=940:600:force_original_aspect_ratio=increase,crop=940:600", graph)
        self.assertIn("concat=n=5:v=1:a=0[outv]", graph)
        self.assertNotIn("color=c=0x080d16:s=940x600", " ".join(filled))
        self.assertIn("fade=t=in", graph)
        self.assertIn("-an", filled)
        self.assertEqual(filled[filled.index("-t", filled.index("-filter_complex")) + 1], "30.000")

        plain = _manual_timeline_command(segments, (700, 600), "out.mp4", 30)
        self.assertEqual(" ".join(plain).count("color=c=0x080d16:s=700x600:r=30"), 3)
        self.assertNotIn("reel.mp4", plain)

    def test_single_manual_asset_is_composited_at_the_on_screen_panel_size(self):
        import tempfile
        from media.revideo_renderer import _compose_manual_visual_timeline

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "figure.mp4"
            source.write_bytes(b"fake-mp4-source")
            reel = root / "reel.mp4"
            reel.write_bytes(b"fake-broll-reel")
            commands = []

            def fake_ffmpeg(command, **kwargs):
                commands.append(command)
                Path(command[-1]).write_bytes(b"x" * 2048)

            schedule = _manual_asset_schedule([
                {"id": "figure", "path": str(source), "start_seconds": 5, "duration_seconds": 8, "fit": "cover"},
            ], 40)
            with patch("media.revideo_renderer.subprocess.run", side_effect=fake_ffmpeg):
                result = _compose_manual_visual_timeline(
                    root / "revideo_engine", schedule, 40, panel_size=(940, 600), gap_fill_path=str(reel),
                )
            self.assertTrue(result["gap_fill"])
            self.assertTrue(result["path"].endswith(".manual-timeline.mp4"))
            # 第一道指令依素材自己的 fit=cover 轉成素材框尺寸；第二道合成整幕時間軸。
            self.assertIn("crop=940:600", commands[0][commands[0].index("-vf") + 1])
            timeline = commands[-1]
            self.assertEqual(timeline.count(str(reel)), 2)
            self.assertIn("concat=n=3:v=1:a=0[outv]", timeline[timeline.index("-filter_complex") + 1])

    def test_manual_timeline_skips_missing_auto_curated_assets(self):
        import tempfile
        from media.revideo_renderer import _compose_manual_visual_timeline

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "figure.mp4"
            source.write_bytes(b"fake-mp4-source")
            missing_auto = root / "gone-mini-auto.mp4"
            missing_flagged = root / "gone-book-auto.mp4"
            commands = []

            def fake_ffmpeg(command, **kwargs):
                commands.append(command)
                Path(command[-1]).write_bytes(b"x" * 2048)

            schedule = _manual_asset_schedule([
                {"id": "figure", "path": str(source), "start_seconds": 5, "duration_seconds": 8, "fit": "cover"},
                # run 48898128167：mini_auto_c6_p4 通過 apply 後被素材庫容量管理
                # 清掉，第 7 幕渲染時檔案已不存在；自動策展素材應跳過不擋片。
                {"id": "mini_auto_c6_p4", "path": str(missing_auto), "start_seconds": 15, "duration_seconds": 8},
                # Book 管線自動素材沒有 mini_auto_ 前綴，靠 apply 帶的旗標判斷。
                {"id": "bitcoin_standard_c0_p01", "path": str(missing_flagged), "start_seconds": 25,
                 "duration_seconds": 8, "auto_curated": True},
            ], 40)
            with patch("media.revideo_renderer.subprocess.run", side_effect=fake_ffmpeg):
                with patch("builtins.print"):
                    result = _compose_manual_visual_timeline(
                        root / "revideo_engine", schedule, 40, panel_size=(700, 600),
                    )
            self.assertIsNotNone(result)
            self.assertTrue(result["path"].endswith(".manual-timeline.mp4"))
            rendered = " ".join(" ".join(str(part) for part in command) for command in commands)
            self.assertIn(str(source), rendered)
            self.assertNotIn(str(missing_auto), rendered)
            self.assertNotIn(str(missing_flagged), rendered)

    def test_manual_timeline_returns_none_when_all_auto_assets_are_missing(self):
        import tempfile
        from media.revideo_renderer import _compose_manual_visual_timeline

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            commands = []
            schedule = _manual_asset_schedule([
                {"id": "mini_auto_c6_p4", "path": str(root / "gone.mp4"), "start_seconds": 5, "duration_seconds": 8},
            ], 40)
            with patch("media.revideo_renderer.subprocess.run", side_effect=lambda *a, **k: commands.append(a)):
                with patch("builtins.print"):
                    result = _compose_manual_visual_timeline(
                        root / "revideo_engine", schedule, 40, panel_size=(700, 600),
                    )
            self.assertIsNone(result)
            self.assertEqual(commands, [])

    def test_manual_timeline_still_fails_for_missing_handpicked_asset(self):
        import tempfile
        from media.revideo_renderer import _compose_manual_visual_timeline

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            schedule = _manual_asset_schedule([
                {"id": "handpicked", "path": str(root / "gone.mp4"), "start_seconds": 5, "duration_seconds": 8},
            ], 40)
            with patch("builtins.print"):
                with self.assertRaisesRegex(RuntimeError, "人工指定素材不存在"):
                    _compose_manual_visual_timeline(
                        root / "revideo_engine", schedule, 40, panel_size=(700, 600),
                    )

    def test_manual_timeline_falls_back_to_dark_gaps_when_broll_fill_fails(self):
        import subprocess
        import tempfile
        from media.revideo_renderer import _compose_manual_visual_timeline

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "figure.mp4"
            source.write_bytes(b"fake-mp4-source")
            reel = root / "reel.mp4"
            reel.write_bytes(b"fake-broll-reel")
            timeline_commands = []

            def fake_ffmpeg(command, **kwargs):
                if "-filter_complex" in command:
                    timeline_commands.append(command)
                    if str(reel) in command:
                        raise subprocess.CalledProcessError(1, command)
                Path(command[-1]).write_bytes(b"x" * 2048)

            schedule = _manual_asset_schedule([
                {"id": "figure", "path": str(source), "start_seconds": 5, "duration_seconds": 8},
            ], 40)
            with patch("media.revideo_renderer.subprocess.run", side_effect=fake_ffmpeg):
                with patch("builtins.print"):
                    result = _compose_manual_visual_timeline(
                        root / "revideo_engine", schedule, 40, panel_size=(700, 600), gap_fill_path=str(reel),
                    )
            self.assertFalse(result["gap_fill"])
            self.assertEqual(len(timeline_commands), 2)
            self.assertNotIn(str(reel), timeline_commands[-1])

    def test_resolve_manual_source_prefers_repo_root_for_relative_paths(self):
        # 相對路徑的人工素材成敗不應取決於當時 CWD 是否為 repo 根目錄。
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            asset = root / "assets" / "media_library" / "files" / "a.mp4"
            asset.parent.mkdir(parents=True)
            asset.write_bytes(b"x")
            engine_dir = root / "revideo_engine"
            engine_dir.mkdir()
            resolved = _resolve_manual_source(engine_dir, "assets/media_library/files/a.mp4")
            self.assertEqual(resolved, str(asset))
            # 絕對路徑與不存在的路徑原樣回傳，不亂改。
            self.assertEqual(_resolve_manual_source(engine_dir, str(asset)), str(asset))
            self.assertEqual(
                _resolve_manual_source(engine_dir, "assets/nope.mp4"), "assets/nope.mp4")



if __name__ == "__main__":
    unittest.main()
