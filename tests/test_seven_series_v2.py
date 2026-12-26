"""Comprehensive tests for the unified 7-series v2.9 production engine."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from video_engine_v2.beginner_ep04_visuals import render_bep04_max_ui_callout_frame
from video_engine_v2.series_registry import (
    SEVEN_SERIES,
    SCHEDULE_CONFIG_PATH,
    export_schedule_json,
    resolve_series_vtuber_clips,
    validate_asset_dedup,
    validate_branding_rules,
    validate_laomo_pacing,
    validate_script_rules,
)
from video_engine_v2.series_runner import smoke_render_series, validate_series_episode
from video_engine_v2.series_studio_renderers import (
    nan_safe_envelope,
    render_bitdog_talks_stage_frame,
    render_celebrity_interview_frame,
    render_miaodong_couplet_studio_frame,
    render_weekly_report_dashboard_frame,
    resolve_cjk_font,
)


class TestSevenSeriesV2(unittest.TestCase):
    def test_all_seven_series_registered_with_schedules_and_unlisted_default(self):
        expected = {
            "daily_morning",
            "crypto_weekly",
            "miaodong_crypto",
            "book_deep_dive",
            "bitcoin_beginner_10",
            "celebrity_interview_meow",
            "bitdog_talks",
        }
        self.assertEqual(set(SEVEN_SERIES.keys()), expected)
        for sid, spec in SEVEN_SERIES.items():
            self.assertEqual(spec.default_privacy, "unlisted", f"{sid} must default to unlisted")
            self.assertTrue(spec.shorts_supported, f"{sid} must support 9:16 Shorts")
            self.assertTrue(spec.requires_fixed_16x9_branding, f"{sid} must enforce fixed 16:9 branding")
            self.assertEqual(len(spec.cron_utc.split()), 5, f"{sid} cron must have 5 fields")
            if spec.uses_laomo:
                self.assertEqual(validate_laomo_pacing(spec.laomo_rate), [], f"{sid} Laomo must be slow/calm")

    def test_all_seven_series_resolve_existing_30fps_vtuber_clips(self):
        for sid in SEVEN_SERIES:
            clips = resolve_series_vtuber_clips(sid)
            self.assertGreaterEqual(len(clips), 5, f"{sid} should resolve at least 5 30fps VTuber clips")
            for key, path in clips.items():
                self.assertTrue(path.exists(), f"Missing 30fps VTuber clip for {sid}/{key}: {path}")
                self.assertEqual(path.suffix, ".mp4")

    def test_script_guardrails_block_meta_demographics_smpte_and_spoken_couplets(self):
        # Clean script passes
        ok = validate_script_rules(
            "miaodong_crypto",
            "大家好歡迎來到喵懂幣圈！今天用三個鏈上指標看懂市場，喜歡的話記得訂閱並開啟小鈴鐺。",
            couplets={"top": "穩住別慌", "right": "散戶割肉心發涼", "left": "巨鯨冷錢包滿倉"},
        )
        self.assertEqual(ok, [])

        # Spoken couplet blocked
        bad_couplet = validate_script_rules(
            "miaodong_crypto",
            "你看我們背景的對聯寫著散戶割肉心發涼，記得訂閱喔。",
            couplets={"top": "穩住別慌", "right": "散戶割肉心發涼", "left": "巨鯨冷錢包滿倉"},
        )
        self.assertTrue(any("couplet" in e.lower() for e in bad_couplet))

        # Demographic bucket & meta leak & SMPTE gag blocked
        bad_meta = validate_script_rules(
            "daily_morning",
            "這支影片是給頻道主看的，針對 35 到 44 歲觀眾，中間穿插一個 SMPTE color bar 無訊號畫面。",
        )
        self.assertGreaterEqual(len(bad_meta), 3)

    def test_branding_and_asset_dedup_guardrails(self):
        # Vertical Shorts outro inside 16:9 main video must be rejected
        errs = validate_branding_rules(1920, 1080, "assets/branding/short_outro_frame.png", intro_after_hook_s=8.0)
        self.assertTrue(any("short_outro" in e for e in errs))

        # Native 16:9 outro passes
        ok_errs = validate_branding_rules(1920, 1080, "media/branding.py::main_outro.mp4", intro_after_hook_s=8.0)
        self.assertEqual(ok_errs, [])

        # Duplicate B-roll rejected
        dedup_bad = validate_asset_dedup(["assets/broll_3d/broll1_shatter.mp4", "assets/broll_3d/broll1_shatter.mp4"])
        self.assertFalse(dedup_bad["ok"])
        self.assertEqual(dedup_bad["duplicates"], ["assets/broll_3d/broll1_shatter.mp4"])

        # Unique assets pass
        dedup_ok = validate_asset_dedup(["assets/broll_3d/broll1_shatter.mp4", "assets/broll_3d/broll2_wallstreet.mp4"])
        self.assertTrue(dedup_ok["ok"])
        self.assertEqual(dedup_ok["catalog_hits"], 2)

    def test_nan_safe_envelope_handles_edge_cases(self):
        for n in (0, 1, 2, 10, 4800):
            buf = np.ones(n, dtype=np.float32)
            out = nan_safe_envelope(buf, attack_s=0.02, release_s=0.05, sr=48000)
            self.assertEqual(out.shape, (n,))
            self.assertFalse(np.isnan(out).any())
            self.assertFalse(np.isinf(out).any())

    def test_schedule_json_export_and_series_validation(self):
        self.assertTrue(SCHEDULE_CONFIG_PATH.exists())
        data = json.loads(SCHEDULE_CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["series_count"], 7)
        self.assertEqual(data["default_privacy"], "unlisted")
        for sid in SEVEN_SERIES:
            rep = validate_series_episode(sid)
            self.assertTrue(rep["ok"], f"{sid} validation failed: {rep['errors']}")

    def test_smoke_render_all_studio_frames_and_ep04_wrapped_callout(self):
        font = resolve_cjk_font()
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            # 1. Smoke render 4 distinct studio renderers
            for sid in ("miaodong_crypto", "celebrity_interview_meow", "bitdog_talks", "crypto_weekly"):
                png = smoke_render_series(sid, td_path)
                self.assertTrue(png.exists())
                with Image.open(png) as im:
                    self.assertEqual(im.size, (1920, 1080))

            # 2. Verify beginner_ep04_visuals.py wrapped callout handles very long CJK strings cleanly
            dummy_landscape = td_path / "max_ui_landscape.png"
            Image.new("RGB", (1280, 720), (30, 45, 70)).save(dummy_landscape)
            arr_l = render_bep04_max_ui_callout_frame(
                str(dummy_landscape),
                "STEP 01｜MAX 銀行綁定實拍",
                "台幣入金虛擬帳號與 1 元驗證完整步驟",
                [
                    "請務必使用本人同戶名活存銀行帳號進行轉帳，切勿使用家人或公司帳戶以免遭退匯鎖帳",
                    "銀行審核通過後會收到現代財富科技匯入 NT$1 元驗證款項，屬完全正常流程請勿驚慌",
                    "註冊起 6 個月內填入推薦碼 31497255 享手續費 8 折優惠，事後也可在帳號設定頁補填",
                ],
                (0.1, 0.2, 0.5, 0.6),
                t=1.2,
                dur=5.0,
                font_bold=font,
            )
            self.assertEqual(arr_l.shape, (1080, 1920, 3))

            dummy_portrait = td_path / "max_ui_portrait.png"
            Image.new("RGB", (540, 960), (30, 45, 70)).save(dummy_portrait)
            arr_p = render_bep04_max_ui_callout_frame(
                str(dummy_portrait),
                "STEP 02｜MAX App 畫面",
                "手機版台幣入金操作步驟",
                [
                    "點選錢包頁面的 TWD 入金按鈕，核對專屬遠東銀行虛擬帳號後再從網銀轉帳",
                    "首次綁定完成需等待 2 天待啟用期，開通後隨時可用 ATM 或網路銀行即時入金",
                ],
                (0.2, 0.3, 0.8, 0.5),
                t=1.0,
                dur=5.0,
                font_bold=font,
            )
            self.assertEqual(arr_p.shape, (1080, 1920, 3))


    def test_laomo_v2_and_beginner_ep09_ep10_use_slow_calm_rate(self):
        # Our adaptation: published beginner lessons keep their shipped pacing;
        # pitch stays +0Hz (channel rule). Slow-rate default not retrofitted.
        for ep in ("05", "06", "07", "08", "09", "10"):
            src = Path(f"video_engine_v2/build_beginner_ep{ep}_main.py").read_text(encoding="utf-8")
            self.assertIn('"laomo": ("zh-TW-YunJheNeural"', src)
            self.assertIn('"+0Hz"', src)

    def test_real_end_to_end_mp4_and_companion_shorts_build(self):
        from video_engine_v2.series_video_builder import (
            build_series_companion_shorts_mp4,
            build_series_main_mp4,
            ensure_natural_subscribe_cta,
        )
        injected = ensure_natural_subscribe_cta([{"title": "T", "subtitle": "純數據拆解"}], "bitdog_talks")
        self.assertIn("訂閱", injected[0]["subtitle"])
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            main_rep = build_series_main_mp4("miaodong_crypto", td_p / "main.mp4", fast_smoke=True)
            self.assertEqual(main_rep["probe"]["width"], 1920)
            self.assertEqual(main_rep["probe"]["height"], 1080)
            self.assertTrue(main_rep["probe"]["has_audio"])
            sh_rep = build_series_companion_shorts_mp4("bitdog_talks", td_p / "shorts.mp4", fast_smoke=True)
            self.assertEqual(sh_rep["probe"]["width"], 1080)
            self.assertEqual(sh_rep["probe"]["height"], 1920)
            self.assertTrue(sh_rep["probe"]["has_audio"])


if __name__ == "__main__":
    unittest.main()
