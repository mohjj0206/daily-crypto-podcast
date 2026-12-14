"""驗證電影級簡報視覺強化與多層次專業音效引擎。"""

import os
import tempfile
import unittest
import wave
from pathlib import Path

from media import audio
from media.slide_layout_telemetry import build_revideo_text_layout
from media.slide_overlay_plan import build_overlay_plan


ROOT = Path(__file__).resolve().parent.parent


class TestMultiLayerSfxEngine(unittest.TestCase):
    """驗證純 Python 多層次音效合成、排程與混音指令建置。"""

    def test_all_synthesized_sfx_waveforms_are_valid_and_non_silent(self):
        for kind in ("whoosh", "pop", "impact", "chime", "riser", "transition"):
            samples, rate = audio._SFX_GENERATORS[kind]()
            self.assertEqual(rate, 44100, f"{kind} 取樣率應為 44100Hz")
            self.assertGreater(len(samples), 1000, f"{kind} 取樣長度過短")
            peak = max(abs(value) for value in samples)
            self.assertGreater(peak, 0.05, f"{kind} 不得為靜音")
            self.assertLessEqual(peak, 1.0, f"{kind} 波形峰值不可爆音 (> 1.0)")

    def test_ensure_sfx_bank_creates_wavs_and_respects_custom_overrides(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            custom_impact = os.path.join(tmpdir, "custom_sfx_impact.mp3")
            with open(custom_impact, "wb") as handle:
                handle.write(b"ID3-custom-impact")

            bank = audio.ensure_sfx_bank(tmpdir)
            self.assertEqual(bank["impact"], custom_impact)
            for kind in ("whoosh", "pop", "chime", "riser", "transition"):
                self.assertTrue(os.path.isfile(bank[kind]), f"應自動生成 {kind} WAV")
                with wave.open(bank[kind], "rb") as wav_file:
                    self.assertEqual(wav_file.getframerate(), 44100)
                    self.assertEqual(wav_file.getnchannels(), 1)
                    self.assertGreater(wav_file.getnframes(), 1000)

            # 既有 WAV 檔案不可被覆蓋
            existing_whoosh = bank["whoosh"]
            sentinel = b"KEEP-EXISTING-WHOOSH"
            with open(existing_whoosh, "wb") as handle:
                handle.write(sentinel)
            audio.ensure_sfx_bank(tmpdir)
            with open(existing_whoosh, "rb") as handle:
                self.assertEqual(handle.read(), sentinel)

    def test_normalize_sfx_cues_supports_legacy_floats_and_priority_dedup(self):
        cues = audio.normalize_sfx_cues(
            [
                0.0,
                3.0,
                (3.08, "pop"),
                {"time": 3.05, "kind": "impact"},
                (5.0, "pop"),
                (5.4, "pop"),
                (7.2, "pop"),
                (9.0, "chime"),
            ]
        )
        # 0.0 秒忽略；3.0 秒附近衝突由優先級最高的 impact 勝出；5.4 秒的 pop 因間隔不足被過濾
        simplified = [(item["time"], item["kind"]) for item in cues]
        self.assertEqual(
            simplified,
            [
                (3.05, "impact"),
                (5.0, "pop"),
                (7.2, "pop"),
                (9.0, "chime"),
            ],
        )

    def test_plan_episode_sfx_cues_assigns_role_reveal_and_reaction_sounds(self):
        cues = audio.plan_episode_sfx_cues(
            [0.0, 12.0, 24.0, 36.0, 48.0],
            scene_roles=["hook", "tension", "mechanism", "counterpoint", "payoff"],
            reveal_cues=[4.2, 8.1, 16.5],
            reaction_intervals={
                "cat": [{"start": 29.0, "end": 30.8}],
                "cat_nod_smug": [{"start": 42.0, "end": 43.2}],
            },
        )
        cue_map = {round(item["time"], 2): item["kind"] for item in cues}
        # tension 與 counterpoint 在換幕前 0.52 秒有 riser 預告，換幕點觸發 impact
        self.assertEqual(cue_map[11.48], "riser")
        self.assertEqual(cue_map[12.0], "impact")
        self.assertEqual(cue_map[24.0], "whoosh")
        self.assertEqual(cue_map[35.48], "riser")
        self.assertEqual(cue_map[36.0], "impact")
        self.assertEqual(cue_map[48.0], "chime")
        # 頁內重點彈出配置 pop
        self.assertEqual(cue_map[4.2], "pop")
        self.assertEqual(cue_map[8.1], "pop")
        self.assertEqual(cue_map[16.5], "pop")
        # 主持人表情反應配置 impact / chime
        self.assertEqual(cue_map[29.0], "impact")
        self.assertEqual(cue_map[42.0], "chime")

    def test_real_bgm_replaces_synthesized_pad_and_carries_credit(self):
        # 真實錄音墊音（Kevin MacLeod《Wallpaper》（Mo 16:03 換掉太空靈的 At Rest），CC BY）取代合成正弦墊音；
        # 說明欄必須有署名，否則授權不完整。
        credit = audio.bgm_attribution_text()
        self.assertIn("Wallpaper", credit)
        self.assertIn("Kevin MacLeod", credit)
        self.assertIn("CC BY", credit)
        bgm_path = ROOT / "assets" / "audio" / "custom_bgm.mp3"
        self.assertTrue(bgm_path.is_file(), "應提交真實墊音 custom_bgm.mp3")
        self.assertGreater(bgm_path.stat().st_size, 1_000_000)
        with open(bgm_path, "rb") as handle:
            magic = handle.read(3)
        self.assertIn(magic, (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"))

    def test_ensure_sfx_bank_prefers_custom_bgm_when_present(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            custom = os.path.join(tmpdir, "custom_bgm.mp3")
            with open(custom, "wb") as handle:
                handle.write(b"ID3-fake-bgm")
            bank = audio.ensure_sfx_bank(tmpdir)
            self.assertEqual(bank["bgm"], custom)

    def test_build_mix_voice_command_bed_is_audible_and_ducked(self):
        # 迴歸測試：舊版墊音 volume=0.0398（-28 dB）混入後約 -50 dBFS，
        # 比口播間隙底噪還低，手機上完全聽不到音樂。新版墊音要清楚可聞，
        # 且人聲出現時用 sidechain ducking 壓低，不搶口播。
        with tempfile.TemporaryDirectory() as tmpdir:
            cmd, resolved = audio.build_mix_voice_command(
                "speech.wav",
                "out.mp3",
                [(4.0, "whoosh"), (8.0, "pop"), (12.0, "impact"), (20.0, "chime")],
                audio_folder=tmpdir,
            )
            filter_complex = cmd[cmd.index("-filter_complex") + 1]
            self.assertIn(f"volume={audio.BGM_MIX_GAIN:.4f}", filter_complex)
            self.assertGreaterEqual(audio.BGM_MIX_GAIN, 0.2, "墊音增益過低，停頓處仍聽不到音樂")
            self.assertIn("sidechaincompress", filter_complex)
            self.assertIn(f"threshold={audio.BGM_DUCK_THRESHOLD}", filter_complex)
            self.assertIn(f"ratio={audio.BGM_DUCK_RATIO}", filter_complex)
            self.assertIn("[speech_sc]", filter_complex)
            # amix 輸入數不變：人聲＋墊音＋4 個音效
            self.assertIn("amix=inputs=6", filter_complex)
            gains = {item["kind"]: item["gain"] for item in resolved}
            for kind, expected in audio.SFX_DEFAULT_GAINS.items():
                if kind in gains:
                    self.assertEqual(gains[kind], expected, f"{kind} 增益應為新預設值")

    def test_build_mix_voice_command_uses_asplit_for_repeated_sfx_kinds(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cmd, resolved = audio.build_mix_voice_command(
                "speech.wav",
                "out.mp3",
                [(4.0, "pop"), (8.0, "pop"), (12.0, "impact"), (20.0, "whoosh")],
                audio_folder=tmpdir,
            )
            self.assertEqual(len(resolved), 4)
            pop_path = os.path.join(tmpdir, "sfx_pop.wav")
            # pop 出現兩次但只應掛載一次 -i，並透過 asplit=2 分流
            self.assertEqual(cmd.count(pop_path), 1)
            filter_complex = cmd[cmd.index("-filter_complex") + 1]
            self.assertIn("asplit=2", filter_complex)
            self.assertIn("adelay=12000|12000", filter_complex)
            self.assertIn("adelay=20000|20000", filter_complex)
            self.assertIn("amix=inputs=6", filter_complex)


class TestCinematicOverlayPlanAndTelemetry(unittest.TestCase):
    """驗證角色化色彩系統、重點聚焦高亮底卡與版面零重疊。"""

    def test_role_palettes_are_emitted_and_progress_bar_removed(self):
        plan = build_overlay_plan(
            title="比特幣突破關鍵壓力帶",
            points=["ETF 連續七日淨流入", "機構配置佔比創新高", "槓桿資金費率維持溫和"],
            duration=18.0,
            media_role="broll",
            composition="split_left",
            role="tension",
        )
        self.assertEqual(plan["version"], 2)
        self.assertEqual(plan["theme"]["role"], "tension")
        self.assertEqual(plan["theme"]["accent"], "#e77d67")
        self.assertTrue(plan["cornerBrackets"])
        self.assertFalse(plan["cinematicScrim"])

        rect_ids = {item["id"]: item for item in plan["rects"]}
        self.assertIn("caption_top_bar", rect_ids)
        self.assertTrue(rect_ids["caption_top_bar"].get("sweep"))
        self.assertIn("title_accent_strip", rect_ids)
        # 2026-12-13：進度條已移除（純文字投影片播放時不該出現進度條）。
        self.assertNotIn("scene_progress_track", rect_ids)
        self.assertNotIn("scene_progress_fill", rect_ids)
        self.assertIn("point0_highlight", rect_ids)
        self.assertIn("point1_highlight", rect_ids)
        self.assertIn("point2_highlight", rect_ids)

        manual_plan = build_overlay_plan(
            title="鏈上籌碼結構拆解",
            points=["長期持有者未見大幅派發", "交易所餘額續創波段低點"],
            duration=15.0,
            media_role="book_manual",
            manual_position="right",
            role="evidence",
        )
        manual_rect_ids = {item["id"]: item for item in manual_plan["rects"]}
        self.assertIn("text_panel_top_bar", manual_rect_ids)
        self.assertTrue(manual_rect_ids["text_panel_top_bar"].get("sweep"))

    def test_full_bleed_sets_cinematic_scrim_and_all_compositions_pass_telemetry(self):
        cases = [
            ("broll", "full_bleed", "right", "hook", True, False),
            ("broll", "inset", "right", "context", True, False),
            ("broll", "split_left", "right", "tension", False, True),
            ("broll", "split_right", "left", "counterpoint", False, True),
            ("broll", "top_band", "right", "evidence", False, False),
            ("broll", "lower_band", "right", "mechanism", False, False),
            ("book_manual", "full_bleed", "right", "evidence", False, True),
            ("book_manual", "full_bleed", "left", "payoff", False, True),
            ("book_manual", "full_bleed", "full_background", "payoff", True, False),
        ]
        for media_role, composition, manual_pos, role, expect_scrim, expect_brackets in cases:
            with self.subTest(media_role=media_role, composition=composition, manual_pos=manual_pos, role=role):
                plan = build_overlay_plan(
                    title="關鍵市場轉折與籌碼結構分析",
                    points=[
                        "現貨買盤主導上漲節奏",
                        "空單清算量集中在壓力區",
                        "期現基差仍未出現過熱訊號",
                    ],
                    duration=18.0,
                    media_role=media_role,
                    composition=composition,
                    manual_position=manual_pos,
                    role=role,
                )
                self.assertEqual(plan["cinematicScrim"], expect_scrim)
                self.assertEqual(plan["cornerBrackets"], expect_brackets)
                scene = {
                    "title": "關鍵市場轉折與籌碼結構分析",
                    "duration": 18.0,
                    "mediaRole": media_role,
                    "overlay": plan,
                }
                report = build_revideo_text_layout(scene, 1)
                self.assertEqual(report["overlap_count"], 0, f"{media_role}/{composition} 出現重疊: {report['overlap_pairs']}")
                self.assertEqual(report["overflow_findings"], [], f"{media_role}/{composition} 出現越界: {report['overflow_findings']}")
                self.assertEqual(report["low_contrast_count"], 0, f"{media_role}/{composition} 出現低對比")
                self.assertEqual(report["empty_required_content"], [], f"{media_role}/{composition} 缺少必要內容")


class TestRevideoAndPipelineContracts(unittest.TestCase):
    """驗證 Revideo 場景視覺契約與主片音效串接。"""

    def test_episode_tsx_contains_cinematic_motion_and_design_elements(self):
        source = (ROOT / "revideo_engine" / "src" / "scenes" / "episode.tsx").read_text(encoding="utf-8")
        for token in (
            "easeOutCubic",
            "easeOutBack",
            "addCornerBrackets",
            "overlay.cinematicScrim",
            "item.progressSweep",
            # 2026-12-13：nativeProgressRef 已移除（純文字投影片不該有進度條）。
            "cardAccentRefs",
            "vsRingRef",
            "isHighImpactBeat",
        ):
            self.assertIn(token, source, f"episode.tsx 缺少電影級視覺元素：{token}")
        self.assertNotIn("nativeProgressRef", source)
        self.assertLess(
            source.index("const overlay: OverlayPlan"),
            source.index("const roleGlow = overlay?.theme?.glow"),
            "overlay must be initialized before its theme is read",
        )

    def test_main_pipelines_wire_plan_episode_sfx_cues(self):
        for rel_path in ("media_engine.py", "build_minimal_story.py", "media/main_renderer.py"):
            source = (ROOT / rel_path).read_text(encoding="utf-8")
            self.assertIn("plan_episode_sfx_cues", source, f"{rel_path} 尚未串接多層次音效排程")


if __name__ == "__main__":
    unittest.main()
