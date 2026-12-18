"""Daily 修正第四輪：Shorts 靜音（項目 2）＋ beat 01 縮放（項目 8）。

run 49093969374：Shorts 後 11 秒完全靜音（口播 6.43s、測試視覺 15s、
3 秒靜音片尾）；beat 01 期間整個舞台約 2 倍縮放、標題出框。
測試走真實 ffmpeg／真實呼叫路徑，不只測 helper。
"""

import math
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

from PIL import Image, ImageDraw

from media.audio import detect_silence_gaps, mix_voice_with_bed
from media.branding import create_short_outro_video
from media.short_output import finalize_short_output
from media.shorts_frame_check import (
    measure_shorts_progress_bar_y,
    verify_shorts_title_safe_area,
)

REPO = Path(__file__).resolve().parents[1]
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


def _write_tone_wav(path, *, duration=3.0, rate=48000, freq=440.0, gaps=()):
    """正弦音；gaps 為 [(start, end)] 靜音段（模擬口播停頓）。"""
    frames = bytearray()
    total = int(duration * rate)
    for index in range(total):
        moment = index / rate
        silent = any(start <= moment < end for start, end in gaps)
        value = 0.0 if silent else 0.5 * math.sin(2 * math.pi * freq * moment)
        frames.extend(struct.pack("<h", int(max(-1.0, min(1.0, value)) * 32767)))
    with wave.open(str(path), "w") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(bytes(frames))
    return str(path)


def _wav_duration(path):
    with wave.open(str(path), "r") as handle:
        return handle.getnframes() / handle.getframerate()


def _wav_rms_dbfs(path, start, end):
    """量一段 WAV 在 [start, end) 的 RMS（dBFS）。"""
    with wave.open(str(path), "r") as handle:
        rate = handle.getframerate()
        channels = handle.getnchannels()
        handle.setpos(int(start * rate))
        count = int((end - start) * rate)
        raw = handle.readframes(count)
    samples = struct.unpack(f"<{len(raw) // 2}h", raw)
    if channels == 2:
        samples = samples[0::2]
    if not samples:
        return float("-inf")
    mean_square = sum((value / 32768.0) ** 2 for value in samples) / len(samples)
    if mean_square <= 0:
        return float("-inf")
    return 10 * math.log10(mean_square)


def _make_mp4(path, *, duration=2.0, width=270, height=480, fps=15, audio=None):
    """最小直式 mp4；audio 為 wav 路徑或 None（靜音）。"""
    command = [
        FFMPEG, "-y", "-f", "lavfi",
        "-i", f"color=c=0x0a1428:s={width}x{height}:r={fps}:d={duration}",
    ]
    if audio:
        command += ["-i", str(audio)]
    else:
        command += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={duration}"]
    command += [
        "-t", f"{duration:.3f}", "-c:v", "libx264", "-preset", "veryfast",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
        "-shortest", str(path),
    ]
    subprocess.run(command, check=True, capture_output=True, text=True)
    return str(path)


def _make_bar_frame(path, *, bar_y, width=270, height=480, fill_ratio=0.4):
    """合成 Shorts 格：深色底＋金色進度條填充（左段）於 bar_y。"""
    image = Image.new("RGB", (width, height), (10, 20, 40))
    draw = ImageDraw.Draw(image)
    x_lo = int(width * 0.07)
    x_hi = int(width * 0.93)
    draw.rectangle([x_lo, bar_y - 1, x_hi, bar_y + 1], fill=(120, 120, 120))
    fill_end = x_lo + int((x_hi - x_lo) * fill_ratio)
    draw.rectangle([x_lo, bar_y - 2, fill_end, bar_y + 2], fill=(251, 191, 36))
    image.save(str(path))
    return str(path)


def _make_bar_video(path, *, bar_y_by_second, duration=4.0, fps=10, width=270, height=480):
    """每秒指定進度條 Y 的合成 Shorts 視覺影片。"""
    with tempfile.TemporaryDirectory() as frames_dir:
        total_frames = int(duration * fps)
        for index in range(total_frames):
            second = int(index / fps)
            _make_bar_frame(
                os.path.join(frames_dir, f"frame_{index:04d}.png"),
                bar_y=bar_y_by_second(second), width=width, height=height,
            )
        subprocess.run(
            [FFMPEG, "-y", "-v", "error", "-framerate", str(fps),
             "-i", os.path.join(frames_dir, "frame_%04d.png"),
             "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
             "-r", str(fps), "-t", f"{duration:.3f}", str(path)],
            check=True, capture_output=True, text=True,
        )
    return str(path)


class _Core:
    """只驗 duration／尺寸的假 ProductionCore（驗 finalize 邏輯，不驗主片）。"""

    def validate_output(self, path, label, **kwargs):
        return kwargs["expected_duration"]


class ShortsSilenceTests(unittest.TestCase):
    def test_bed_mix_is_wav_same_length_and_pause_is_audible(self):
        """混 bed 後：WAV 無損、長度等於口播、停頓處有 bed（非靜音）。"""
        with tempfile.TemporaryDirectory() as directory:
            voice = _write_tone_wav(
                os.path.join(directory, "voice.wav"),
                duration=3.0, gaps=[(1.0, 2.0)],
            )
            audio_folder = os.path.join(directory, "audio")
            os.makedirs(audio_folder, exist_ok=True)
            repo_bgm = REPO / "assets" / "audio" / "custom_bgm.mp3"
            if repo_bgm.is_file():
                shutil.copy(repo_bgm, os.path.join(audio_folder, "custom_bgm.mp3"))
            mixed = os.path.join(directory, "mixed.wav")
            cues = mix_voice_with_bed(
                voice, mixed, [0.0, 1.0, 2.0],
                outro_tail_seconds=0.0, audio_codec="pcm_s16le",
                audio_folder=audio_folder,
            )
            self.assertTrue(cues is not None)
            with wave.open(mixed, "r") as handle:
                self.assertEqual(handle.getsampwidth(), 2)
                self.assertEqual(handle.getnchannels(), 2)
            self.assertAlmostEqual(_wav_duration(mixed), 3.0, delta=0.15)
            # 停頓段（1.0–2.0s）原本是數位零；混 bed 後必須可聞（>-40 dBFS）。
            pause_rms = _wav_rms_dbfs(mixed, 1.2, 1.8)
            self.assertGreater(pause_rms, -40.0, f"pause RMS {pause_rms} dBFS")
            # 原始停頓段確實是靜音（對照：測試本身量得到靜音）。
            self.assertEqual(_wav_rms_dbfs(voice, 1.2, 1.8), float("-inf"))

    def test_outro_with_bed_is_audible_and_default_is_silent(self):
        """品牌片尾：傳 bed 就有聲（無 ≥1s 靜音）；預設仍靜音（舊行為不變）。"""
        with tempfile.TemporaryDirectory() as directory:
            bed = _write_tone_wav(os.path.join(directory, "bed.wav"), duration=2.0)
            with_bed = create_short_outro_video(
                output_path=os.path.join(directory, "outro_bed.mp4"),
                frame_path=os.path.join(directory, "frame_bed.png"),
                width=270, height=480, duration=1.0, fps=15,
                bed_audio_path=bed,
            )
            silent = create_short_outro_video(
                output_path=os.path.join(directory, "outro_silent.mp4"),
                frame_path=os.path.join(directory, "frame_silent.png"),
                width=270, height=480, duration=1.0, fps=15,
            )
            gaps_bed = detect_silence_gaps(with_bed, min_silence_seconds=1.0, noise_db=-40)
            self.assertEqual(gaps_bed.get("gaps"), [], f"bed outro gaps: {gaps_bed}")
            gaps_silent = detect_silence_gaps(silent, min_silence_seconds=1.0, noise_db=-40)
            self.assertTrue(gaps_silent.get("gaps"), "default outro should be silent")

    def test_finalize_rejects_silent_shorts_and_accepts_audible(self):
        """成片靜音驗收走真正 finalize 路徑：靜音口播擋下、有聲口播放行。"""
        with tempfile.TemporaryDirectory() as directory:
            bed = _write_tone_wav(os.path.join(directory, "bed.wav"), duration=2.0)
            voice = _write_tone_wav(
                os.path.join(directory, "voice.wav"),
                duration=2.0, gaps=[(0.7, 1.3)],
            )
            audio_folder = os.path.join(directory, "audio")
            os.makedirs(audio_folder, exist_ok=True)
            repo_bgm = REPO / "assets" / "audio" / "custom_bgm.mp3"
            if repo_bgm.is_file():
                shutil.copy(repo_bgm, os.path.join(audio_folder, "custom_bgm.mp3"))
            mixed_voice = os.path.join(directory, "mixed.wav")
            mix_voice_with_bed(
                voice, mixed_voice, [0.0, 1.0],
                outro_tail_seconds=0.0, audio_codec="pcm_s16le",
                audio_folder=audio_folder,
            )
            core = _Core()

            def _run(narration_audio, label):
                narration = _make_mp4(
                    os.path.join(directory, f"{label}.mp4"),
                    duration=2.0, width=270, height=480, fps=15,
                    audio=narration_audio,
                )
                return finalize_short_output(
                    core,
                    narration_video_path=narration,
                    output_path=os.path.join(directory, f"{label}_out.mp4"),
                    normalized_path=os.path.join(directory, f"{label}_norm.mp4"),
                    outro_path=os.path.join(directory, f"{label}_outro.mp4"),
                    concat_manifest_path=os.path.join(directory, f"{label}.txt"),
                    combined_path=os.path.join(directory, f"{label}_combined.mp4"),
                    narration_duration=2.0,
                    label=f"Test Shorts {label}",
                    get_system_font_path=lambda: "font.ttf",
                    width=270, height=480, fps=15, crf="28",
                    outro_duration=1.0,
                    outro_bed_path=bed,
                    require_audible_audio=True,
                )

            # 靜音口播（只有 anullsrc）＋有音樂片尾：仍因口播段靜音被擋下。
            with self.assertRaises(RuntimeError):
                _run(None, "silent")
            # bed 混音口播：停頓有音樂，全程無靜音，放行。
            result = _run(mixed_voice, "audible")
            self.assertAlmostEqual(result["verified_duration"], 3.0, delta=0.5)


class ShortsFrameCheckTests(unittest.TestCase):
    def test_progress_bar_y_measures_normal_and_zoomed(self):
        """進度條探針：正常 y≈10.5% 高、2 倍縮放 y≈21% 高，量得出來。
        （2026-12-16 面板上移，設計位置 21%→10.5%。）"""
        with tempfile.TemporaryDirectory() as directory:
            normal = _make_bar_frame(
                os.path.join(directory, "normal.jpg"), bar_y=50, width=270, height=480,
            )
            zoomed = _make_bar_frame(
                os.path.join(directory, "zoomed.jpg"), bar_y=101, width=270, height=480,
            )
            plain = os.path.join(directory, "plain.jpg")
            Image.new("RGB", (270, 480), (10, 20, 40)).save(plain)
            bar_y, run = measure_shorts_progress_bar_y(normal, width=270, height=480)
            self.assertIsNotNone(bar_y)
            self.assertAlmostEqual(bar_y, 50, delta=4)
            bar_y, _run = measure_shorts_progress_bar_y(zoomed, width=270, height=480)
            self.assertIsNotNone(bar_y)
            self.assertAlmostEqual(bar_y, 101, delta=4)
            bar_y, _run = measure_shorts_progress_bar_y(plain, width=270, height=480)
            self.assertIsNone(bar_y)

    def test_frame_check_passes_normal_video_and_fails_zoomed(self):
        """逐格驗收：正常影片通過；前 2 秒 2 倍縮放的影片被擋下。"""
        with tempfile.TemporaryDirectory() as directory:
            normal_video = _make_bar_video(
                os.path.join(directory, "normal.mp4"),
                bar_y_by_second=lambda second: 50, duration=4.0,
            )
            report = verify_shorts_title_safe_area(
                normal_video, width=270, height=480, sample_fps=2.0,
            )
            self.assertEqual(report["status"], "ok")
            zoomed_video = _make_bar_video(
                os.path.join(directory, "zoomed.mp4"),
                bar_y_by_second=lambda second: 101 if second < 2 else 50,
                duration=4.0,
            )
            with self.assertRaises(RuntimeError):
                verify_shorts_title_safe_area(
                    zoomed_video, width=270, height=480, sample_fps=2.0,
                )

    def test_shorts_capture_reset_mechanism_present(self):
        """擷取流程含穩定等待＋時鐘重置；測試模式 15 秒固定片長已移除。"""
        source = (REPO / "media" / "short_renderer.py").read_text(encoding="utf-8")
        self.assertIn("__resetShortCapture", source)
        self.assertIn("let speakerClockStart", source)
        self.assertIn("capture_settle_seconds", source)
        self.assertIn('window.__resetShortCapture()', source)
        self.assertIn("render_duration = short_audio_duration", source)
        self.assertNotIn("render_duration = 15.0 if is_test", source)
        self.assertNotIn("apad=whole_dur=15", source)
        self.assertIn("verify_shorts_title_safe_area", source)
        self.assertIn("require_audible_audio=True", source)


if __name__ == "__main__":
    unittest.main()
