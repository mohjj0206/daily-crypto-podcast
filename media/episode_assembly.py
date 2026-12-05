"""Shared assembly contract for the narrated main-video segment sequence."""

import os

from media.ffmpeg_utils import concat_media, ensure_nonempty_file, write_concat_manifest


def assemble_episode_segments(
    entries,
    manifest_path,
    output_path,
    *,
    label="Episode video",
    concat=concat_media,
):
    """Validate and concatenate an ordered intro/scene/outro sequence.

    Entries are (path, duration) pairs. A None duration keeps FFmpeg's
    concat-demuxer stream-copy behavior; explicit durations are used by
    frame-count-driven renderers such as Mini Story. This helper deliberately
    does not retime or re-encode segments.
    """
    normalized = []
    for index, entry in enumerate(entries or [], start=1):
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            raise ValueError(
                f"{label}: segment {index} must be a (path, duration) pair."
            )
        path, duration = entry
        path = os.fspath(path)
        ensure_nonempty_file(path, f"{label} segment {index}", context=label)
        if duration is not None:
            try:
                duration = float(duration)
            except (TypeError, ValueError) as error:
                raise ValueError(
                    f"{label}: invalid duration for segment {index}: {duration!r}"
                ) from error
            if duration <= 0:
                raise ValueError(
                    f"{label}: segment {index} duration must be positive."
                )
        normalized.append((path, duration))

    if not normalized:
        raise ValueError(f"{label}: refusing to assemble an empty segment sequence.")

    write_concat_manifest(normalized, manifest_path)
    concat(manifest_path, output_path)
    output_size = ensure_nonempty_file(output_path, f"{label} output", context=label)
    return {
        "output_path": output_path,
        "manifest_path": manifest_path,
        "segment_count": len(normalized),
        "output_size_bytes": output_size,
    }
