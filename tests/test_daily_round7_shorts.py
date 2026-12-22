"""Daily 修正第七輪：Shorts 亮度＋結尾（run 49162120923）。

第六輪 Shorts 文對題、進度條正常、無近靜音空隙，但：
- 平均亮度 24.47 <40 下限（舞台仍深色，主片圖表已淺底化、Shorts 沒同步）；
- 結尾 CTA 靜止約 3.05 秒（3.0 秒品牌片尾無口播）；
- 口播結束後約 1.0 秒音量塌陷至 −35～−38 dBFS（short_outro 本身
  −35.6～−39.7 dBFS，bed_volume 0.25 太小）；
- QA short 維度 9/18 not_checked（含 ending_cta 缺 manifest 證據）。

本檔走真實呼叫路徑：finalize_short_output 真實 ffmpeg 合成／母帶／量測、
production_quality_audit 真實維度判定、shorts_frame_check 灰軌特徵。
舞台顏色以原始碼契約守護（實幀亮度由本機真渲染量測證明，不在此估算）。
"""
import inspect
import math
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from media import short_renderer
from media.production_quality_audit import audit_production_quality, check_ending_cta
from media.short_output import finalize_short_output
from media.shorts_frame_check import _is_grey_track_pixel

REPO = Path(__file__).resolve().parents[1]
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
BED_PATH = REPO / "assets" / "audio" / "custom_bgm.mp3"


def _hex_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def _luma(rgb):
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _contrast_ratio(foreground, background):
    def luminance(rgb):
        channels = []
        for channel in rgb:
            scaled = channel / 255.0
            channels.append(
                scaled / 12.92 if scaled <= 0.03928
                else ((scaled + 0.055) / 1.055) ** 2.4
            )
        return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]

    light, dark = sorted(
        (luminance(foreground), luminance(background)), reverse=True
    )
    return (light + 0.05) / (dark + 0.05)


def _tail_rms_windows(path, *, start_seconds, window_seconds=0.25):
    """測試自帶量測：解碼片尾段、逐 0.25 秒窗算 RMS（dBFS）。"""
    import array

    raw = subprocess.check_output(
        [FFMPEG, "-v", "error", "-ss", str(start_seconds), "-i", str(path),
         "-vn", "-ac", "1", "-ar", "48000", "-f", "f32le", "-"],
        timeout=120,
    )
    samples = array.array("f")
    samples.frombytes(raw[: len(raw) - (len(raw) % 4)])
    window = int(48000 * window_seconds)
    windows = []
    for offset in range(0, len(samples) - window + 1, window):
        chunk = samples[offset:offset + window]
        rms = math.sqrt(sum(v * v for v in chunk) / len(chunk))
        windows.append(20 * math.log10(rms) if rms > 0 else -999.0)
    return windows


class _Core:
    def validate_output(self, path, label, **kwargs):
        return kwargs["expected_duration"]


def _make_narration_video(path, duration=5.0):
    """口播段 fixture：淺色畫面＋人聲級音量正弦（真實 ffmpeg 編碼）。"""
    subprocess.run(
        [FFMPEG, "-y", "-v", "error",
         "-f", "lavfi", "-i", f"color=c=0x2A3D55:s=1080x1920:r=30:d={duration}",
         "-f", "lavfi", "-i", f"sine=frequency=180:sample_rate=48000:duration={duration}",
         "-af", "volume=0.2", "-shortest",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "128k", str(path)],
        check=True, timeout=180,
    )


class ShortsLightStageContractTests(unittest.TestCase):
    """舞台淺底契約：顏色值本身必須把亮度拉回 40 以上且文字對比不退化。"""

    @classmethod
    def setUpClass(cls):
        cls.source = inspect.getsource(short_renderer.render_short_video)

    def test_stage_gradient_is_light_enough(self):
        match = re.search(
            r"\.short-stage \{\{\s*background:linear-gradient\(180deg,"
            r"(#[0-9A-Fa-f]{6}) 0%,(#[0-9A-Fa-f]{6}) 55%,(#[0-9A-Fa-f]{6}) 100%\)",
            self.source,
        )
        self.assertIsNotNone(match, "Shorts 舞台必須是藍灰漸層淺底（第七輪）")
        stops = [_luma(_hex_rgb(value)) for value in match.groups()]
        # 舊舞台 #090d16 luma 約 12；漸層每一段都必須明顯高於 40 下限，
        # 否則無 B-roll 時整面亮度仍會塌回第六輪的 24。
        for stop in stops:
            self.assertGreater(stop, 40.0)
        # 白字標題在漸層最亮段仍須可讀。
        self.assertGreaterEqual(
            _contrast_ratio((255, 255, 255), _hex_rgb(match.group(1))), 4.5
        )

    def test_beat_card_is_light_with_dark_text(self):
        match = re.search(
            r"color:(#[0-9A-Fa-f]{6}) !important; "
            r"background:rgba\((\d+),(\d+),(\d+),\.95\) !important",
            self.source,
        )
        self.assertIsNotNone(match, "重點卡必須是淺底＋深字（第七輪）")
        text_rgb = _hex_rgb(match.group(1))
        card_rgb = tuple(int(match.group(i)) for i in (2, 3, 4))
        self.assertGreater(_luma(card_rgb), 200.0)
        self.assertGreaterEqual(_contrast_ratio(text_rgb, card_rgb), 7.0)
        # 數字高亮在淺卡上必須是深色（舊 #fff2b3 淺黃不可讀）。
        hl = re.search(r"\.points \.hl \{\{ color:(#[0-9A-Fa-f]{6})", self.source)
        self.assertIsNotNone(hl)
        self.assertGreaterEqual(
            _contrast_ratio(_hex_rgb(hl.group(1)), card_rgb), 4.5
        )

    def test_progress_track_stays_measurable_grey(self):
        # 進度條位置（top:10.5%，面板 top:14% 上方），軌道必須是 shorts_frame_check
        # 三特徵認得的低飽和灰，否則提亮舞台會讓探針失效。
        self.assertIn("top:10.5%", self.source)
        match = re.search(
            r"\.short-beat-progress \{\{.*?background:(#[0-9A-Fa-f]{6});",
            self.source, re.S,
        )
        self.assertIsNotNone(match, "進度條軌道必須是實心灰色")
        self.assertTrue(_is_grey_track_pixel(*_hex_rgb(match.group(1))))


class ShortsOutroTests(unittest.TestCase):
    def test_outro_duration_shortened(self):
        # 第六輪 3.0 秒靜止 CTA；第七輪縮短，讀完兩行文案即可。
        self.assertLessEqual(short_renderer.SHORT_OUTRO_DURATION_SECONDS, 2.0)
        self.assertGreaterEqual(short_renderer.SHORT_OUTRO_DURATION_SECONDS, 1.2)
        source = inspect.getsource(short_renderer.render_short_video)
        self.assertIn(
            "short_outro_duration = SHORT_OUTRO_DURATION_SECONDS", source
        )

    def test_finalize_outro_tail_not_collapsed(self):
        """真實 finalize 路徑：片尾 0.25 秒窗 RMS 不得塌陷至 −35 以下。"""
        if not BED_PATH.is_file():
            self.skipTest("custom_bgm.mp3 不存在")
        with tempfile.TemporaryDirectory() as directory:
            narration = os.path.join(directory, "narration.mp4")
            _make_narration_video(narration, duration=5.0)
            output = os.path.join(directory, "short.mp4")
            result = finalize_short_output(
                _Core(),
                narration_video_path=narration,
                output_path=output,
                normalized_path=os.path.join(directory, "normalized.mp4"),
                outro_path=os.path.join(directory, "short_outro.mp4"),
                concat_manifest_path=os.path.join(directory, "concat.txt"),
                combined_path=os.path.join(directory, "combined.mp4"),
                narration_duration=5.0,
                label="Daily Shorts",
                get_system_font_path=lambda: None,
                width=1080, height=1920, fps=30, crf="23",
                outro_duration=getattr(
                    short_renderer, "SHORT_OUTRO_DURATION_SECONDS", 3.0
                ),
                outro_bed_path=str(BED_PATH),
                require_audible_audio=True,
            )
            windows = _tail_rms_windows(output, start_seconds=5.0)
            self.assertTrue(windows)
            # 成片口播後 0.25 秒窗不得塌陷至 −35 以下（第六輪實測
            # −35.1～−38.1 dBFS）。注意動態 loudnorm 會泵升安靜片尾，
            # 判別力來自下方 outro 本身的音量：第六輪 short_outro 本身
            # −35.6～−39.7 dBFS（bed_volume 0.25），第七輪拉回 bed 水準。
            self.assertGreaterEqual(min(windows), -35.0)
            outro_windows = _tail_rms_windows(
                result["outro_path"], start_seconds=0.0
            )
            self.assertTrue(outro_windows)
            self.assertGreaterEqual(min(outro_windows), -35.5)
            self.assertAlmostEqual(
                result["outro_tail_rms"]["min_rms_dbfs"], min(windows), places=1
            )

    def test_measure_outro_tail_rms_missing_file_not_checked(self):
        from media.short_output import measure_outro_tail_rms
        result = measure_outro_tail_rms("/nonexistent/short.mp4", start_seconds=5.0)
        self.assertEqual(result["status"], "not_checked")
        self.assertIsNone(result["min_rms_dbfs"])


class ShortsQaEvidenceTests(unittest.TestCase):
    """QA 維度接線：ending_cta／素材多樣性／效果覆蓋不再 not_checked。"""

    def _manifest(self):
        entry = short_renderer._short_visual_timeline_entry(
            duration_seconds=6.528,
            broll_path=None,
            query="bitcoin liquidation",
            title="第四季多單爆倉逾一百億美元",
            slide_text="第四季多單爆倉逾一百億美元 完整證據與反方分析",
            motion="slow_zoom_in",
        )
        extra = short_renderer._short_manifest_extra(
            outro_path="short_outro.mp4",
            outro_duration=getattr(
                short_renderer, "SHORT_OUTRO_DURATION_SECONDS", 3.0
            ),
            subtitle_timeline=[{
                "segment": 1, "start_seconds": 0.0, "end_seconds": 6.528,
                "text": "第四季多單爆倉逾一百億美元",
            }],
            narration_segments=[{
                "segment": 1, "speaker": "男", "start_seconds": 0.0,
                "end_seconds": 6.528, "text": "第四季多單爆倉逾一百億美元",
            }],
            narration_duration=6.528,
            frame_height=1920,
        )
        return {"pipeline": "daily_shorts", "visual_timeline": [entry],
                "extra": extra}

    def test_ending_cta_passes_with_short_manifest_evidence(self):
        result = check_ending_cta(self._manifest())
        self.assertEqual(result["status"], "passed")
        self.assertIn("訂閱", result["outro_cta"])

    def test_audit_dimensions_connected_honestly(self):
        audit = audit_production_quality(
            self._manifest(), {"duration_seconds": 8.328}, enable_asr=False,
        )
        dimensions = audit["dimensions"]
        self.assertEqual(dimensions["ending_cta"]["status"], "passed")
        self.assertEqual(dimensions["visual_asset_diversity"]["status"], "passed")
        self.assertEqual(dimensions["visual_effect_coverage"]["status"], "passed")
        # 量不到／結構上評不了的維度誠實維持 not_checked，不假裝通過：
        # 版型多樣性與素材來源比例需要多場景。
        self.assertEqual(dimensions["visual_layout_diversity"]["status"], "not_checked")
        self.assertEqual(dimensions["visual_source_mix"]["status"], "not_checked")
        # ASR 由呼叫端依設計停用（Shorts）：not_applicable，與未查區分，
        # 不得讓 publish gate 把 by-design 停用當缺證據（run 50932873788）。
        self.assertEqual(dimensions["final_audio_asr"]["status"], "not_applicable")


if __name__ == "__main__":
    unittest.main()
