"""Daily 修正第五輪：Shorts 零產出（run 49108840641）。

根因（實測，非推斷）：舞台從未放大。run 49108840641 的 short_visual
逐格複核：真進度條一直在 y≈407（設計 403.2，容差內），填充隨時間
122→718px 增長；頭像底部在 y≈1890，完整在框內。第四輪探針取「最長
連續金色橫段」，量到的是重點卡上框線（y=656、888px、x 自 96 起，
另有孿生下框線 y=967），誤判為 1.63 倍放大（656/403.2 只是巧合），
把正常成片擋到零產出；失敗又被 render_optional_output 吞成 None，
run 照樣報 success。另 publish gate 拿本集跟「同日」歷史紀錄比對，
快取劇本重跑必然 100% 重疊而誤擋。

本檔測試走真實呼叫路徑（PIL 合成幀／ffmpeg 真實編碼／真實函式），
並以 run 49108840641 的真實影格作對照（證據目錄存在時才跑）。
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

import build_and_upload as bau
from media.shorts_frame_check import (
    measure_shorts_progress_bar_y,
    verify_shorts_title_safe_area,
)
from scripts.production_learning import check_episode_differentiation

REPO = Path(__file__).resolve().parents[1]
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
EVIDENCE_DIR = Path(
    "/home/hatch/workspace/goals/goal/hidden_files/verify-run-49108840641"
)
GOLD = (251, 191, 36)
TRACK_GREY = (60, 63, 69)
BG = (10, 20, 40)


def _make_r5_frame(path, *, width=1080, height=1920, bar_y=None,
                   fill_ratio=0.4, scale=1.0, card=True, bar=True):
    """合成 Shorts 格：進度條（灰軌＋金填充）＋重點卡金框線。

    預設複刻 run 49108840641 的真實幾何（1080x1920：進度條 y≈407、
    卡框線 y=656／967、x 96..983）。scale 模擬舞台縮放：進度條 y 與
    軌道左緣同步外移，卡框線不動（縮放時卡上框會移出 10%–50% 搜尋帶，
    與真實縮放一致）。
    """
    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)
    expected_y = 0.21 * height
    if bar:
        y = int(round((bar_y if bar_y is not None else expected_y) * 1.0))
        half = 3 if height >= 1080 else 2
        track_left = int(round(0.07 * width * scale))
        track_right = min(width - 1, int(round(0.93 * width * scale)))
        draw.rectangle([track_left, y - half, track_right, y + half], fill=TRACK_GREY)
        fill_end = track_left + int((track_right - track_left) * fill_ratio)
        draw.rectangle([track_left, y - half, fill_end, y + half], fill=GOLD)
    if card:
        card_top = int(round(656 * height / 1920))
        card_bottom = int(round(967 * height / 1920))
        card_left = int(round(96 * width / 1080))
        card_right = int(round(983 * width / 1080))
        thick = 3 if height >= 1080 else 2
        draw.rectangle([card_left, card_top, card_right, card_top + thick - 1], fill=GOLD)
        draw.rectangle([card_left, card_bottom, card_right, card_bottom + thick - 1], fill=GOLD)
    image.save(str(path))
    return str(path)


def _make_r5_video(path, *, bar_y_by_second, duration=4.0, fps=10,
                   width=270, height=480, scale_by_second=None):
    """每秒指定進度條 Y（與縮放倍率）的合成 Shorts 視覺影片。"""
    with tempfile.TemporaryDirectory() as frames_dir:
        total_frames = int(duration * fps)
        for index in range(total_frames):
            second = int(index / fps)
            scale = scale_by_second(second) if scale_by_second else 1.0
            _make_r5_frame(
                os.path.join(frames_dir, f"frame_{index:04d}.png"),
                width=width, height=height,
                bar_y=bar_y_by_second(second), fill_ratio=0.4,
                scale=scale,
            )
        subprocess.run(
            [FFMPEG, "-y", "-v", "error", "-framerate", str(fps),
             "-i", os.path.join(frames_dir, "frame_%04d.png"),
             "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
             "-r", str(fps), "-t", f"{duration:.3f}", str(path)],
            check=True, capture_output=True, text=True,
        )
    return str(path)


class ShortsFrameProbeTests(unittest.TestCase):
    def test_probe_finds_real_bar_not_card_border(self):
        """run 49108840641 幾何：有卡框線時探針量到進度條 407，不是 656。"""
        with tempfile.TemporaryDirectory() as directory:
            frame = _make_r5_frame(
                os.path.join(directory, "frame.jpg"), bar_y=407, fill_ratio=0.2,
            )
            bar_y, run = measure_shorts_progress_bar_y(frame)
            self.assertIsNotNone(bar_y, "progress bar must be found")
            self.assertAlmostEqual(bar_y, 407, delta=4)
            self.assertGreaterEqual(run, 100)

    def test_probe_returns_none_when_only_card_borders(self):
        """只有卡框線、沒有進度條時：量不到，不誤認、不誤擋。"""
        with tempfile.TemporaryDirectory() as directory:
            frame = _make_r5_frame(
                os.path.join(directory, "card_only.jpg"), bar=False,
            )
            bar_y, run = measure_shorts_progress_bar_y(frame)
            self.assertIsNone(bar_y)
            self.assertEqual(run, 0)

    @unittest.skipUnless(
        (EVIDENCE_DIR / "frames_short_check" / "sv_1s.jpg").is_file(),
        "run 49108840641 evidence frames not present on this machine",
    )
    def test_probe_on_real_run_frames(self):
        """真實影格對照：sv_1s.jpg 量到 407（舊程式量到 656）。"""
        for name in ("sv_0s.jpg", "sv_1s.jpg", "sv_3s.jpg", "sv_5s.jpg"):
            bar_y, run = measure_shorts_progress_bar_y(
                str(EVIDENCE_DIR / "frames_short_check" / name)
            )
            self.assertIsNotNone(bar_y, name)
            self.assertAlmostEqual(bar_y, 407, delta=4, msg=name)
            self.assertGreaterEqual(run, 100, msg=name)

    @unittest.skipUnless(
        (EVIDENCE_DIR / "preview" / "short_visual.mp4").is_file(),
        "run 49108840641 short_visual.mp4 not present on this machine",
    )
    def test_verify_passes_real_run_short_visual(self):
        """真實成片對照：run 49108840641 的 short_visual 驗收應為 ok。"""
        report = verify_shorts_title_safe_area(
            str(EVIDENCE_DIR / "preview" / "short_visual.mp4")
        )
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["violations"], [])
        self.assertTrue(all(abs(y - 403.2) <= 57.6 for y in report["bar_y_values"]))

    def test_verify_passes_normal_video_with_card_borders(self):
        """正常影片＋卡框線：通過（舊程式誤判 656 而擋片）。"""
        with tempfile.TemporaryDirectory() as directory:
            video = _make_r5_video(
                os.path.join(directory, "normal.mp4"),
                bar_y_by_second=lambda second: 101, duration=4.0,
            )
            report = verify_shorts_title_safe_area(
                video, width=270, height=480, sample_fps=2.0,
            )
            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["violations"], [])

    def test_verify_fails_true_zoom(self):
        """真 2 倍／1.63 倍縮放仍被擋下（探針修好後不得放行真放大）。"""
        with tempfile.TemporaryDirectory() as directory:
            for label, bar_y, scale in (("2x", 202, 2.0), ("1.63x", 165, 1.63)):
                video = _make_r5_video(
                    os.path.join(directory, f"zoomed_{label}.mp4"),
                    bar_y_by_second=lambda second: bar_y, duration=4.0,
                    scale_by_second=lambda second: scale,
                )
                with self.assertRaises(RuntimeError, msg=label):
                    verify_shorts_title_safe_area(
                        video, width=270, height=480, sample_fps=2.0,
                    )

    def test_verify_fails_mild_zoom_outside_tolerance(self):
        """1.3 倍縮放（131px）：舊程式靜默放行，新程式必須擋下。"""
        with tempfile.TemporaryDirectory() as directory:
            video = _make_r5_video(
                os.path.join(directory, "mild.mp4"),
                bar_y_by_second=lambda second: 131, duration=4.0,
                scale_by_second=lambda second: 1.3,
            )
            with self.assertRaises(RuntimeError):
                verify_shorts_title_safe_area(
                    video, width=270, height=480, sample_fps=2.0,
                )


class DifferentiationSameDayTests(unittest.TestCase):
    def _history_dir(self, directory, *, same_day=True, yesterday=True):
        history = Path(directory) / "history_db"
        history.mkdir()
        title = "比特幣ETF終結六週流出"
        if same_day:
            (history / "2026-12-13.json").write_text(json.dumps({
                "date": "2026-12-13", "title": title,
                "slide_titles": [title, "均線與 RSI"],
            }, ensure_ascii=False), encoding="utf-8")
        if yesterday:
            (history / "2026-12-12.json").write_text(json.dumps({
                "date": "2026-12-12", "title": "以太坊升級進度追蹤",
                "slide_titles": ["以太坊升級時間表"],
            }, ensure_ascii=False), encoding="utf-8")
        return str(history)

    def test_same_day_identical_title_does_not_block(self):
        """同日同一標題（快取劇本重跑）不再誤擋：同日紀錄不納入比對。"""
        with tempfile.TemporaryDirectory() as directory:
            history_dir = self._history_dir(directory, yesterday=False)
            result = check_episode_differentiation(
                "比特幣ETF終結六週流出",
                ["比特幣ETF終結六週流出", "均線與 RSI"],
                history_dir=history_dir, reference_date="2026-12-13",
            )
            self.assertFalse(result["blocked"], result["reasons"])
            self.assertEqual(result["details"]["compared_episodes"], 0)
            self.assertEqual(result["details"]["title_keyword_overlap"], 0.0)

    def test_yesterday_identical_title_still_blocks(self):
        """昨日同一標題仍被擋：跨日重複偵測保留。"""
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / "history_db"
            history.mkdir()
            (history / "2026-12-12.json").write_text(json.dumps({
                "date": "2026-12-12", "title": "比特幣ETF終結六週流出",
                "slide_titles": ["全新主題一"],
            }, ensure_ascii=False), encoding="utf-8")
            result = check_episode_differentiation(
                "比特幣ETF終結六週流出",
                ["全新主題一", "全新主題二"],
                history_dir=str(history), reference_date="2026-12-13",
            )
            self.assertTrue(result["blocked"])
            self.assertGreaterEqual(result["details"]["title_keyword_overlap"], 0.6)

    def test_same_day_repeated_slides_do_not_block(self):
        """同日重複投影片標題不擋；昨日重複 ≥3 張仍擋。"""
        with tempfile.TemporaryDirectory() as directory:
            history_dir = self._history_dir(directory, yesterday=False)
            result = check_episode_differentiation(
                "以太坊升級進度追蹤",
                ["比特幣ETF終結六週流出", "均線與 RSI", "六幣掃描"],
                history_dir=history_dir, reference_date="2026-12-13",
            )
            self.assertFalse(result["blocked"], result["reasons"])

    def test_shorts_title_derived_from_main_is_not_compared(self):
        """Shorts 標題取自主片標題：同一標題的 Shorts＋主片組合不被誤擋。

        差異化檢查只比主片標題與「過去日子」的集數；Shorts 標題與父集
        主片相同是結構使然，絕不構成重複上傳的證據。
        """
        with tempfile.TemporaryDirectory() as directory:
            history_dir = self._history_dir(directory, yesterday=False)
            main_title = "比特幣ETF終結六週流出"
            short_title = f"{main_title} #Shorts"
            self.assertEqual(
                short_title.replace(" #Shorts", ""), main_title,
            )
            result = check_episode_differentiation(
                main_title, ["比特幣ETF終結六週流出", "均線與 RSI"],
                history_dir=history_dir, reference_date="2026-12-13",
            )
            self.assertFalse(result["blocked"])


class ShortsStatusWiringTests(unittest.TestCase):
    def test_safety_check_maps_render_status_truthfully(self):
        passed = bau._short_safety_check(
            {"label": "Daily Shorts", "status": "passed",
             "output_path": "short.mp4", "reason": None}
        )
        self.assertTrue(passed["produced"])
        self.assertEqual(passed["status"], "passed")
        failed = bau._short_safety_check(
            {"label": "Daily Shorts", "status": "failed",
             "output_path": None, "error_type": "RuntimeError",
             "reason": "Shorts 標題安全區驗收失敗：進度條落在約 2 倍縮放位置"}
        )
        self.assertFalse(failed["produced"])
        self.assertEqual(failed["status"], "failed")
        self.assertIn("安全區", failed["reason"])
        self.assertEqual(failed["error_type"], "RuntimeError")

    def test_require_shorts_produced_passes_and_fails(self):
        self.assertTrue(bau.require_shorts_produced(
            {"shorts_produced": True,
             "safety_check": {"status": "passed", "reason": None}}
        ))
        with self.assertRaises(RuntimeError) as caught:
            bau.require_shorts_produced(
                {"shorts_produced": False,
                 "safety_check": {"status": "failed",
                                  "reason": "Shorts 標題安全區驗收失敗"}},
            )
        self.assertIn("shorts_produced=false", str(caught.exception))
        self.assertIn("安全區", str(caught.exception))

    def test_build_and_upload_reports_shorts_produced_and_fails_run(self):
        """接線：short_report 含 shorts_produced＋safety_check，main 呼叫
        require_shorts_produced 讓無產出的 run 明確失敗。"""
        source = (REPO / "build_and_upload.py").read_text(encoding="utf-8")
        self.assertIn('"shorts_produced":', source)
        self.assertIn('"safety_check": _short_safety_check(short_render_status)', source)
        self.assertIn("require_shorts_produced(short_report)", source)

    def test_audio_alignment_wiring_preserved(self):
        """第四輪修好的 Shorts 音訊對齊不得弄壞：驗收＋有聲片尾仍在。"""
        source = (REPO / "media" / "short_renderer.py").read_text(encoding="utf-8")
        self.assertIn("verify_shorts_title_safe_area", source)
        self.assertIn("require_audible_audio=True", source)
        self.assertIn("render_duration = short_audio_duration", source)
        self.assertIn("mix_voice_with_bed", source)
        self.assertIn("__resetShortCapture", source)


if __name__ == "__main__":
    unittest.main()
