"""雙聲道平衡＋既定聲音＋1.2倍語速閘門（Mo 2026-12-29 定版）。

規則寫在程式裡，不是只記文件：
- 旁白只用以太喵 Azure zh-TW-HsiaoChenNeural、比特汪 zh-TW-YunJheNeural。
- 語速原來 1.2 倍（SPEECH_RATE_FACTOR=1.2），字幕時間軸依實際音檔重對齊。
- 成品左右聲道都必須有聲、平衡差異 <= MAX_CHANNEL_DIFF_DB，
  loudnorm 約 -14 LUFS（-16..-12），真峰值 <= -1 dBTP。
任一不合格 raise，擋交付/擋公開。
"""
from __future__ import annotations
import re, subprocess

EXPECTED_VOICES = {"cat": "zh-TW-HsiaoChenNeural", "dog": "zh-TW-YunJheNeural"}
SPEECH_RATE_FACTOR = 1.2
MAX_CHANNEL_DIFF_DB = 3.0
MIN_CHANNEL_MEAN_DB = -45.0
LUFS_RANGE = (-16.0, -12.0)
MAX_TRUE_PEAK_DBTP = -1.0
# mono TTS 置中轉雙聲道，避免 mono 被 concat 映射到左聲道（2026-12-29 根因）
MONO_TO_STEREO_AF = "pan=stereo|c0=c0|c1=c0"


def assert_voices(voices: dict) -> None:
    if dict(voices) != EXPECTED_VOICES:
        raise ValueError(f"聲音不符既定雙主持: {voices} != {EXPECTED_VOICES}")


def prosody_rate_percent(factor: float = SPEECH_RATE_FACTOR) -> str:
    if abs(factor - SPEECH_RATE_FACTOR) > 1e-9:
        raise ValueError(f"語速必須 1.2 倍，收到 {factor}")
    return f"+{round((factor - 1) * 100)}%"


def _channel_mean_max(path: str, channel: int) -> tuple[float, float]:
    r = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", path, "-map", "0:a",
         "-af", f"pan=mono|c0=c{channel},volumedetect", "-f", "null", "-"],
        capture_output=True, text=True)
    mean = re.search(r"mean_volume:\s*(-?[\d.]+) dB", r.stderr)
    mx = re.search(r"max_volume:\s*(-?[\d.]+) dB", r.stderr)
    if not mean or not mx:
        raise ValueError(f"volumedetect 無結果 ch{channel}: {r.stderr[-500:]}")
    return float(mean.group(1)), float(mx.group(1))


def _loudnorm(path: str) -> tuple[float, float]:
    r = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", path, "-map", "0:a",
         "-af", "loudnorm=print_format=json", "-f", "null", "-"],
        capture_output=True, text=True)
    i = re.search(r'"input_i"\s*:\s*"(-?[\d.]+)"', r.stderr)
    tp = re.search(r'"input_tp"\s*:\s*"(-?[\d.]+)"', r.stderr)
    if not i or not tp:
        raise ValueError(f"loudnorm 無結果: {r.stderr[-500:]}")
    return float(i.group(1)), float(tp.group(1))


def check_stereo_balance(path: str) -> dict:
    """量測左右聲道與響度，不合格 raise ValueError。回傳證據 dict。"""
    lm, lx = _channel_mean_max(path, 0)
    rm, rx = _channel_mean_max(path, 1)
    lufs, tp = _loudnorm(path)
    ev = {"left_mean_db": lm, "left_max_db": lx, "right_mean_db": rm,
          "right_max_db": rx, "channel_diff_db": round(abs(lm - rm), 2),
          "lufs": lufs, "true_peak_dbtp": tp}
    if lm < MIN_CHANNEL_MEAN_DB or rm < MIN_CHANNEL_MEAN_DB:
        raise ValueError(f"單聲道無聲: {ev}")
    if abs(lm - rm) > MAX_CHANNEL_DIFF_DB:
        raise ValueError(f"左右聲道不平衡 diff>{MAX_CHANNEL_DIFF_DB}dB: {ev}")
    if not (LUFS_RANGE[0] <= lufs <= LUFS_RANGE[1]):
        raise ValueError(f"響度不在 {LUFS_RANGE} LUFS: {ev}")
    if tp > MAX_TRUE_PEAK_DBTP:
        raise ValueError(f"真峰值爆音 >{MAX_TRUE_PEAK_DBTP}dBTP: {ev}")
    return ev
