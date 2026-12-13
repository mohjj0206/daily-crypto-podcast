"""Shared FFmpeg concat and filtergraph path utilities."""

import json
import math
import os
import subprocess


def write_concat_manifest(entries, output_path):
    """Write an FFmpeg concat-demuxer manifest with real line separators."""
    lines = []
    for path, duration in entries:
        absolute = os.path.abspath(os.fspath(path)).replace("\\", "/")
        if "'" in absolute:
            absolute = absolute.replace("'", "'\\''")
        lines.append(f"file '{absolute}'")
        if duration is not None:
            seconds = float(duration)
            if not math.isfinite(seconds) or seconds <= 0:
                raise ValueError(f"Concat segment duration must be positive: {duration}")
            lines.append(f"duration {seconds:.9f}")
    if not lines:
        raise ValueError("FFmpeg concat manifest cannot be empty.")
    with open(output_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")

def concat_media(list_name, output_name):
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_name, "-c", "copy", output_name],
        check=True,
    )


def escape_filter_path(path):
    """Convert a path to a safely escaped FFmpeg filtergraph path."""
    absolute = os.path.abspath(path).replace("\\", "/")
    return absolute.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def ensure_nonempty_file(path, label, context="Media"):
    """Require a generated input file to exist and contain at least one byte."""
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"[{context}] 主片合成缺少輸入 [{label}]：{path} 不存在。"
            "請檢查前一步驟是否成功產出該檔案。"
        )
    size = os.path.getsize(path)
    if size <= 0:
        raise RuntimeError(
            f"[{context}] 主片合成輸入 [{label}] 為空檔（0 bytes）：{path}。"
        )
    return size



def verify_media_output(
    path, expected_duration=None, tolerance=1.25, require_audio=True,
    expected_dimensions=None,
):
    """Verify media streams, duration and optional exact video dimensions."""
    if not path or not os.path.isfile(path) or os.path.getsize(path) <= 0:
        raise RuntimeError(f"Rendered media is missing or empty: {path}")
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration:stream=codec_type,width,height,duration",
                "-of", "json", path,
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        metadata = json.loads(result.stdout or "{}")
        format_duration = float((metadata.get("format") or {}).get("duration") or 0)
        streams = metadata.get("streams") or []
        stream_types = {
            str(stream.get("codec_type") or "")
            for stream in streams
        }
        video_stream = next(
            (stream for stream in streams if stream.get("codec_type") == "video"),
            {},
        )
        video_dimensions = (
            int(video_stream.get("width") or 0),
            int(video_stream.get("height") or 0),
        )
        # 長度以「影片軌」為準，而非容器長度：容器長度取所有軌的最大值，會被
        # 較長的音軌尾巴（結尾墊音／靜音）拉長。run 49085360322：容器 680.74s、
        # 影片軌約 675.58s、預期（口播時間軸）675.68s——用容器長度比對會差
        # 5.06s 超過 1.25s 容差而誤判失敗，影片軌本身是對的。影片軌無 duration
        # 時退回容器長度（舊行為）。
        try:
            video_duration = float(video_stream.get("duration") or 0)
        except (TypeError, ValueError):
            video_duration = 0.0
        duration = (
            video_duration
            if (math.isfinite(video_duration) and video_duration > 0)
            else format_duration
        )
    except (OSError, subprocess.SubprocessError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Unable to inspect rendered media {path}: {exc}") from exc

    required_streams = {"video", "audio"} if require_audio else {"video"}
    if not math.isfinite(duration) or duration <= 0 or not required_streams.issubset(stream_types):
        raise RuntimeError(
            f"Rendered media stream validation failed for {path}: "
            f"{duration:.3f}s, streams={sorted(stream_types)}, "
            f"required={sorted(required_streams)}"
        )

    if expected_dimensions is not None:
        try:
            expected_width, expected_height = (
                int(expected_dimensions[0]), int(expected_dimensions[1])
            )
        except (TypeError, ValueError, IndexError) as exc:
            raise RuntimeError(f"Invalid expected video dimensions: {exc}") from exc
        if expected_width <= 0 or expected_height <= 0:
            raise RuntimeError("Expected video dimensions must be positive integers.")
        if video_dimensions != (expected_width, expected_height):
            raise RuntimeError(
                f"Rendered video dimensions mismatch for {path}: "
                f"expected {expected_width}x{expected_height}, "
                f"got {video_dimensions[0]}x{video_dimensions[1]}. "
                "Short-form outputs must remain portrait 9:16; do not crop a landscape export."
            )

    if expected_duration is not None:
        try:
            expected = float(expected_duration)
            allowed = max(float(tolerance), 0.0)
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"Invalid expected media duration: {exc}") from exc
        if not math.isfinite(expected) or expected <= 0:
            raise RuntimeError("Expected media duration must be a positive finite number.")
        difference = abs(duration - expected)
        if difference > allowed:
            raise RuntimeError(
                f"Rendered media duration mismatch for {path}: "
                f"expected {expected:.2f}s, got {duration:.2f}s "
                f"(difference {difference:.2f}s)"
            )
    return duration


def mux_video_audio(
    video_path,
    audio_path,
    output_path,
    *,
    video_filter=None,
    fps=24,
    crf="20",
    preset="medium",
    audio_bitrate="128k",
    movflags=None,
    expected_duration=None,
    tolerance=1.25,
    ffmpeg="ffmpeg",
    expected_dimensions=None,
):
    """共用最終影音封裝：統一 H.264/AAC/yuv420p，輸出後立即 ffprobe 驗收。"""
    command = [ffmpeg, "-y", "-i", video_path, "-i", audio_path]
    if video_filter:
        command.extend(["-vf", video_filter])
    command.extend([
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", str(preset), "-crf", str(crf),
        "-r", str(fps), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", str(audio_bitrate),
    ])
    if movflags:
        command.extend(["-movflags", str(movflags)])
    command.extend(["-shortest", output_path])
    subprocess.run(command, check=True)
    validation_options = {}
    if expected_dimensions is not None:
        validation_options["expected_dimensions"] = expected_dimensions
    return verify_media_output(
        output_path,
        expected_duration=expected_duration,
        tolerance=tolerance,
        require_audio=True,
        **validation_options,
    )
