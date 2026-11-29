"""Shared FFmpeg concat and filtergraph path utilities."""

import os
import subprocess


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
