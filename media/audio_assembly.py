"""Shared, order-preserving FFmpeg concat lifecycle for narration audio."""

import os

from media.ffmpeg_utils import concat_media, ensure_nonempty_file


def assemble_audio_segments(
    paths,
    manifest_path,
    output_path,
    *,
    absolute_paths=False,
    concat=None,
    label="Episode audio",
):
    """Concatenate ordered audio files without re-encoding or changing their timing.

    `absolute_paths` preserves the Mini Story manifest convention. Daily,
    Special Topic and Tutorial retain their existing relative-path manifests.
    """
    concat = concat or concat_media
    normalized = [os.fspath(path) for path in (paths or [])]
    if not normalized:
        raise ValueError(f"{label}: refusing to assemble an empty audio sequence.")

    for index, path in enumerate(normalized, start=1):
        ensure_nonempty_file(path, f"{label} segment {index}", context=label)

    lines = []
    for path in normalized:
        manifest_path_value = (
            os.path.abspath(path) if absolute_paths else path
        )
        lines.append(f"file '{manifest_path_value}'")

    directory = os.path.dirname(os.fspath(manifest_path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(manifest_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")

    concat(manifest_path, output_path)
    output_size = ensure_nonempty_file(output_path, f"{label} output", context=label)
    return {
        "output_path": os.fspath(output_path),
        "manifest_path": os.fspath(manifest_path),
        "segment_count": len(normalized),
        "output_size_bytes": output_size,
    }
