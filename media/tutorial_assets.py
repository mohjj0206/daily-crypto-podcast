"""常青教學片頭與片尾素材準備。"""

import os
from media.branding import prepare_intro_audio, render_intro_video


def tutorial_intro_and_outro(intro_seconds, outro_seconds, outro_pause, *, create_outro_audio, create_outro_frame, create_outro_video, main_video_width, main_video_height, video_fps, video_crf):
    create_outro_audio(outro_seconds, outro_pause)
    create_outro_frame()
    create_outro_video(outro_seconds)
    has_intro = os.path.exists("info.mp4") and os.path.exists("info.mp3")
    intro_dur = 0.0
    if not has_intro:
        print("找不到 info.mp4 或 info.mp3，教學片頭改為略過。")
        return intro_dur, has_intro
    intro_dur = prepare_intro_audio(
        "info.mp3", "intro_cut.mp3",
        target_duration=intro_seconds, fade_duration=1.5,
        sample_rate=24000, channels=1, bitrate="64k",
    )
    render_intro_video(
        ["-i", "info.mp4"],
        f"[0:v]scale={main_video_width}:{main_video_height}:flags=lanczos,"
        f"fps={video_fps},format=yuv420p[output]",
        "output", "intro.mp4",
        duration=intro_dur, fps=video_fps, crf=video_crf, preset="medium",
    )
    return intro_dur, has_intro


from media.tutorial_cards import tutorial_card_html as _tutorial_card_html
