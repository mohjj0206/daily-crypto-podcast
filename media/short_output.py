"""Shared finalization path for portrait Shorts across programme renderers."""

import os
import shutil

from media.branding import create_short_outro_video, normalize_short_audio_for_concat
from media.ffmpeg_utils import concat_media, write_concat_manifest


def finalize_short_output(
    production_core, *, narration_video_path, output_path, normalized_path,
    outro_path, concat_manifest_path, combined_path, narration_duration, label,
    get_system_font_path, width, height, fps, crf, outro_duration=3.0,
    narration_tolerance=0.5, final_tolerance=1.25,
    subtitle_events=None, subtitle_time_offset=0.0,
):
    """Validate narration, append the shared silent brand outro, and validate portrait output.

    After the concat, the finished Shorts audio is mastered to −14 LUFS
    (loudnorm + alimiter) and a mov_text subtitle track is muxed in when
    subtitle_events are given — BEFORE the final validation, so the verified
    file is the file that ships (2026-12-13 修復 Shorts 響度 −19.74 LUFS、
    無內嵌字幕）。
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
    return {
        "output_path": output_path, "narration_duration": narration_duration,
        "outro_duration": outro_duration, "expected_duration": expected_duration,
        "verified_duration": float(verified_duration), "outro_path": outro,
        "final_audio_mastering": final_audio_report,
    }
