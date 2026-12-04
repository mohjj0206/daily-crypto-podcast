"""常青教學片頭與片尾素材準備。"""

import os
from media.branding import (
    create_intro_frame, prepare_intro_audio, probe_video_frame_count, render_intro_video,
)


def tutorial_intro_and_outro(intro_seconds, outro_seconds, outro_pause, *, create_outro_audio, create_outro_frame, create_outro_video, get_system_font_path, main_video_width, main_video_height, video_fps, video_crf):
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
    create_intro_frame(
        main_video_width, main_video_height, get_system_font_path,
        title="《幣看深潛》",
        subtitle="以太喵 × 比特汪｜加密資產深度解析",
        title_font_size=60, subtitle_font_size=51,
        title_y=837, subtitle_y=918,
        inner_frame={"rectangle": (606, 74, 1314, 782), "color": "#fbbf24", "width": 6},
        accent_lines=(
            {"coordinates": (60, 60, 270, 60), "color": "#38bdf8", "width": 3},
            {"coordinates": (1650, 1020, 1860, 1020), "color": "#38bdf8", "width": 3},
        ),
    )
    frame_count = probe_video_frame_count("info.mp4")
    intro_filter = (
        "[1:v]setpts=PTS-STARTPTS,scale=660:660:force_original_aspect_ratio=decrease,"
        "pad=660:660:(ow-iw)/2:(oh-ih)/2,setsar=1,split=2[forward][backward];"
        "[backward]reverse,setpts=PTS-STARTPTS[reversed];"
        f"[forward][reversed]concat=n=2:v=1:a=0,loop=loop=-1:size={frame_count * 2}:start=0,"
        f"fps={video_fps},trim=duration={intro_dur:.6f},setpts=PTS-STARTPTS[animation];"
        f"[0:v]scale={main_video_width}:{main_video_height}:flags=lanczos,setsar=1[base];"
        "[base][animation]overlay=630:98:shortest=1,"
        f"fade=t=out:st={max(0.0, intro_dur - 1.0):.6f}:d=1,format=yuv420p[output]"
    )
    render_intro_video(
        ["-loop", "1", "-framerate", str(video_fps), "-i", "intro_frame.png", "-i", "info.mp4"],
        intro_filter, "output", "intro.mp4",
        duration=intro_dur, fps=video_fps, crf=video_crf, preset="medium",
    )
    return intro_dur, has_intro


from media.tutorial_cards import tutorial_card_html as _tutorial_card_html
