"""常青教學片頭與片尾素材準備。"""

import os
import subprocess


def tutorial_intro_and_outro(intro_seconds, outro_seconds, outro_pause, *, create_outro_audio, create_outro_frame, create_outro_video, main_video_width, main_video_height, video_fps, video_crf):
    create_outro_audio(outro_seconds, outro_pause)
    create_outro_frame()
    create_outro_video(outro_seconds)
    has_intro = os.path.exists("info.mp4") and os.path.exists("info.mp3")
    intro_dur = 0.0
    if not has_intro:
        print("找不到 info.mp4 或 info.mp3，教學片頭改為略過。")
        return intro_dur, has_intro
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", "info.mp3", "-t", f"{intro_seconds:g}",
            "-af", "afade=t=out:st=13.5:d=1.5,apad=whole_dur=15",
            "-ar", "24000", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "64k",
            "intro_cut.mp3",
        ],
        check=True,
    )
    intro_dur = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", "intro_cut.mp3"]
    ).decode().strip())
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", "info.mp4", "-t", f"{intro_seconds:g}",
            "-vf", f"scale={main_video_width}:{main_video_height}:flags=lanczos,fps={video_fps},format=yuv420p",
            "-an", "-r", str(video_fps), "-c:v", "libx264", "-preset", "medium",
            "-crf", video_crf, "-pix_fmt", "yuv420p", "intro.mp4",
        ],
        check=True,
    )
    return intro_dur, has_intro


from media.tutorial_cards import tutorial_card_html as _tutorial_card_html
