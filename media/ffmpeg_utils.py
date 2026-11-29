"""FFmpeg concat demuxer helper."""

import subprocess


def concat_media(list_name, output_name):
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_name, "-c", "copy", output_name],
        check=True,
    )
