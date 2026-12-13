"""Shared finalization path for portrait Shorts across programme renderers."""

import array
import math
import os
import shutil
import subprocess

from media.branding import create_short_outro_video, normalize_short_audio_for_concat
from media.ffmpeg_utils import concat_media, write_concat_manifest

# Shorts 品牌片尾床音樂音量（第七輪，run 49162120923）：舊值 0.25（−12 dB）
# 讓 short_outro 本身只有 −35.6～−39.7 dBFS，口播結束後 0.25 秒窗塌陷至
# −35～−38 dBFS，聽感像聲音突然變小。0.80（約 −1.9 dB）把片尾拉回主片
# 片尾 bed 水準（每秒 −29.5～−19.4 dBFS）；BGM 峰值 −8.2 dBFS，放大後
# 仍在母帶 limiter（TP 目標 −2.0）之下，不會爆峰。
SHORT_OUTRO_BED_VOLUME = 0.80
# 口播結束後任何 0.25 秒窗的 RMS 下限：低於此值即為音量塌陷，拒絕出片。
SHORT_OUTRO_TAIL_MIN_RMS_DBFS = -35.0


def measure_outro_tail_rms(path, *, start_seconds, window_seconds=0.25):
    """量成片片尾段（start_seconds 之後）每個短窗的 RMS（dBFS）。

    回傳 {"status": "ok"/"not_checked", "min_rms_dbfs": ..., "windows": [...]}。
    量不到（檔案缺失／ffmpeg 失敗／片尾太短）回 not_checked，不假裝通過。
    """
    result = {"status": "not_checked", "min_rms_dbfs": None, "windows": []}
    if not path or not os.path.isfile(path):
        result["reason"] = "missing_media"
        return result
    try:
        raw = subprocess.check_output(
            [
                "ffmpeg", "-v", "error", "-ss", f"{float(start_seconds):.3f}",
                "-i", str(path), "-vn", "-ac", "1", "-ar", "48000",
                "-f", "f32le", "-",
            ],
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as error:
        result["reason"] = f"ffmpeg_unavailable:{type(error).__name__}"
        return result
    samples = array.array("f")
    samples.frombytes(raw[: len(raw) - (len(raw) % 4)])
    window = max(1, int(48000 * float(window_seconds)))
    windows = []
    for offset in range(0, len(samples) - window + 1, window):
        chunk = samples[offset:offset + window]
        rms = math.sqrt(sum(value * value for value in chunk) / len(chunk))
        windows.append(round(20 * math.log10(rms), 2) if rms > 0 else -999.0)
    if not windows:
        result["reason"] = "outro_tail_too_short"
        return result
    result.update(
        status="ok", windows=windows, min_rms_dbfs=min(windows),
        window_seconds=float(window_seconds),
    )
    return result


def finalize_short_output(
    production_core, *, narration_video_path, output_path, normalized_path,
    outro_path, concat_manifest_path, combined_path, narration_duration, label,
    get_system_font_path, width, height, fps, crf, outro_duration=3.0,
    narration_tolerance=0.5, final_tolerance=1.25,
    subtitle_events=None, subtitle_time_offset=0.0,
    outro_bed_path=None, require_audible_audio=False,
    outro_bed_volume=SHORT_OUTRO_BED_VOLUME,
):
    """Validate narration, append the shared brand outro, and validate portrait output.

    After the concat, the finished Shorts audio is mastered to −14 LUFS
    (loudnorm + alimiter) and a mov_text subtitle track is muxed in when
    subtitle_events are given — BEFORE the final validation, so the verified
    file is the file that ships (2026-12-13 修復 Shorts 響度 −19.74 LUFS、
    無內嵌字幕）。
    outro_bed_path：傳入時品牌片尾帶該音樂，不再是 3 秒數位靜音
    （Daily Shorts run 49093969374 的 11 秒靜音含這 3 秒）。
    require_audible_audio：為真時以 silencedetect（−40 dB、≥1.0 秒）
    驗收成片音訊，任何靜音段都讓 run 失敗——後段無聲不再悄悄出片。
    """
    narration_duration = float(narration_duration)
    outro_duration = float(outro_duration)
    if narration_duration <= 0 or outro_duration <= 0:
        raise ValueError("Shorts narration and outro durations must both be positive.")
    production_core.validate_output(
        narration_video_path, f"{label} narration",
        expected_duration=narration_duration, tolerance=float(narration_tolerance),
    )
    normalize_short_audio_for_concat(narration_video_path, normalized_path)
    outro = create_short_outro_video(
        output_path=outro_path or "assets/branding/short_outro.mp4",
        get_system_font_path=get_system_font_path, width=int(width), height=int(height),
        duration=outro_duration, fps=int(fps), crf=str(crf),
        bed_audio_path=outro_bed_path,
        bed_volume=float(outro_bed_volume),
    )
    write_concat_manifest(
        [(normalized_path, narration_duration), (outro, outro_duration)],
        concat_manifest_path,
    )
    concat_media(concat_manifest_path, combined_path)
    # 與 media/audio.py 同一類問題（run 49078296790）：os.replace 跨分割區拋
    # Errno 18。combined_path 目前在工作目錄所以沒爆，但改用 shutil.move
    # 後同裝置等價、跨裝置自動改用複製＋刪除，杜絕同一類失敗。
    shutil.move(combined_path, output_path)
    expected_duration = narration_duration + outro_duration
    final_audio_report = None
    try:
        from media.audio import master_final_video_audio as _master_final_video_audio
        final_audio_report = _master_final_video_audio(
            output_path,
            subtitle_events=subtitle_events,
            subtitle_time_offset=float(subtitle_time_offset or 0.0),
        )
    except Exception as error:
        import traceback
        last_frame = traceback.extract_tb(error.__traceback__)[-1] if error.__traceback__ else None
        location = (
            f"{last_frame.filename}:{last_frame.lineno}"
            if last_frame is not None else "unknown"
        )
        final_audio_report = {
            "status": "failed",
            "reason": (
                f"final_audio_master_error:{type(error).__name__}:"
                f"{error} ({location})"
            ),
            "subtitle_track": False,
            "outro_bed_tail_dbfs": None,
        }
        print(f"[{label}] Shorts 成片母帶／字幕處理失敗：{final_audio_report['reason']}")
        raise RuntimeError(
            "Shorts 成片母帶處理失敗，停止渲染："
            + str(final_audio_report["reason"])
        ) from error
    if not isinstance(final_audio_report, dict) or final_audio_report.get("status") != "ok":
        reason = str((final_audio_report or {}).get("reason") or "unknown")
        print(f"[{label}] Shorts 成片母帶／字幕處理失敗：{reason}")
        raise RuntimeError("Shorts 成片母帶處理失敗，停止渲染：" + reason)
    verified_duration = production_core.validate_output(
        output_path, label, expected_duration=expected_duration,
        tolerance=float(final_tolerance), expected_dimensions=(int(width), int(height)),
    )
    if require_audible_audio:
        # Shorts 成片靜音驗收（Daily run 49093969374：後 11 秒數位零音訊
        # 卻照常出片）。與 VERDICT 同方法：silencedetect −40 dB、≥1.0 秒
        # 即為靜音段；墊音在停頓處約 −35 dBFS，高於門檻，不會誤判。
        # 測不到（工具失效）時只警告、不擋片——沿用 audit_audio_qa
        #「量不到就報 not_checked、不假裝通過」的慣例。
        from media.audio import detect_silence_gaps as _detect_silence_gaps
        silence_report = _detect_silence_gaps(
            output_path, min_silence_seconds=1.0, noise_db=-40,
        )
        gaps = silence_report.get("gaps") or []
        if gaps:
            raise RuntimeError(
                f"{label} 成片含 {len(gaps)} 段靜音（silencedetect −40 dB、≥1.0 秒），"
                f"拒絕出片：{gaps[:3]}"
            )
        if silence_report.get("status") != "ok":
            print(
                f"[{label}] 靜音驗收無法執行（{silence_report.get('reason') or silence_report.get('status')}），"
                "成片未經靜音驗收，請人工確認後段有聲。"
            )
    outro_tail_rms = None
    if require_audible_audio and outro_bed_path:
        # 結尾音量塌陷驗收（第七輪，run 49162120923）：silencedetect −40 dB
        # 抓不到 −35～−38 dBFS 的塌陷段（不是真靜音、但聽感明顯變小）。
        # 口播結束後每個 0.25 秒窗 RMS 都必須 ≥ −35 dBFS；量不到只警告。
        outro_tail_rms = measure_outro_tail_rms(
            output_path, start_seconds=narration_duration,
        )
        if outro_tail_rms.get("status") == "ok":
            if outro_tail_rms["min_rms_dbfs"] < SHORT_OUTRO_TAIL_MIN_RMS_DBFS:
                raise RuntimeError(
                    f"{label} 結尾音量塌陷：口播結束後最弱 0.25 秒窗 "
                    f"{outro_tail_rms['min_rms_dbfs']:.1f} dBFS < "
                    f"{SHORT_OUTRO_TAIL_MIN_RMS_DBFS:.0f} dBFS，拒絕出片："
                    f"{outro_tail_rms['windows']}"
                )
            print(
                f"[{label}] 結尾音量驗收通過：片尾最弱 0.25 秒窗 "
                f"{outro_tail_rms['min_rms_dbfs']:.1f} dBFS。"
            )
        else:
            print(
                f"[{label}] 結尾音量驗收無法執行（{outro_tail_rms.get('reason')}），"
                "成片未經結尾音量驗收，請人工確認片尾音樂。"
            )
    return {
        "output_path": output_path, "narration_duration": narration_duration,
        "outro_duration": outro_duration, "expected_duration": expected_duration,
        "verified_duration": float(verified_duration), "outro_path": outro,
        "final_audio_mastering": final_audio_report,
        "outro_tail_rms": outro_tail_rms,
    }
