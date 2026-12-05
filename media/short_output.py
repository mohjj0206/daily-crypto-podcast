"""Shared finalization path for portrait Shorts across programme renderers."""

import os

from media.branding import create_short_outro_video, normalize_short_audio_for_concat
from media.ffmpeg_utils import concat_media, write_concat_manifest


def finalize_short_output(
    production_core, *, narration_video_path, output_path, normalized_path,
    outro_path, concat_manifest_path, combined_path, narration_duration, label,
    get_system_font_path, width, height, fps, crf, outro_duration=3.0,
    narration_tolerance=0.5, final_tolerance=1.25,
):
    """Validate narration, append the shared silent brand outro, and validate portrait output."""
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
        get_system_font_path=get_system_font_path, width=int(width), height=int(height),
        duration=outro_duration, fps=int(fps), crf=str(crf),
    )
    if outro_path and os.path.abspath(outro) != os.path.abspath(outro_path):
        os.replace(outro, outro_path)
        outro = outro_path
    write_concat_manifest(
        [(normalized_path, narration_duration), (outro, outro_duration)],
        concat_manifest_path,
    )
    concat_media(concat_manifest_path, combined_path)
    os.replace(combined_path, output_path)
    expected_duration = narration_duration + outro_duration
    verified_duration = production_core.validate_output(
        output_path, label, expected_duration=expected_duration,
        tolerance=float(final_tolerance), expected_dimensions=(int(width), int(height)),
    )
    return {
        "output_path": output_path, "narration_duration": narration_duration,
        "outro_duration": outro_duration, "expected_duration": expected_duration,
        "verified_duration": float(verified_duration), "outro_path": outro,
    }
