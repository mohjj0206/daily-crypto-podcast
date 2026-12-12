"""跨節目共用的雙主持人合成器。"""

import os
import time

from media.production_telemetry import record_stage

def _scale_ass_font_sizes(path, factor=0.88):
    """Scale ASS style font sizes once; missing optional subtitle files are harmless."""
    if not path:
        return
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            lines = handle.readlines()
    except OSError:
        return
    marker = "; daily-crypto-podcast-font-scale-applied"
    if any(marker in line for line in lines):
        return
    scaled = []
    in_styles = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("["):
            in_styles = stripped.lower() in {"[v4+ styles]", "[v4 styles]"}
        if in_styles and stripped.lower().startswith("style:"):
            parts = line.rstrip("\r\n").split(",")
            if len(parts) > 2:
                try:
                    parts[2] = str(max(1, round(float(parts[2]) * factor)))
                    line = ",".join(parts) + "\n"
                except ValueError:
                    pass
        scaled.append(line)
    if scaled and scaled[0].strip().lower() == "[script info]":
        scaled.insert(1, marker + "\n")
    else:
        scaled.insert(0, marker + "\n")
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.writelines(scaled)
    except OSError:
        return

import subprocess

from media.ffmpeg_utils import escape_filter_path, verify_media_output
from media.host_expressions import reaction_asset_for, speaking_asset_for


def _existing_path(asset, checker):
    """對照表給檔名、合成器自己的 os 判斷存在與否。

    沿用原本的分工：說話動畫用 os.path.exists、反應短片用 os.path.isfile；
    測試 mock 的就是這裡的 os，不要改到別的模組去查。
    """
    return asset if asset and checker(asset) else None

# Auto-detect legacy full-range yuvj inputs and normalize before scaling.
_VIDEO_RANGE_NORMALIZATION = "scale=iw:ih:in_range=auto:out_range=tv"


def _full_avatar_animation_allowed(duration_seconds, max_seconds=None):
    """Avoid high-complexity per-utterance FFmpeg graphs on unusually long episodes."""
    if max_seconds is None:
        try:
            max_seconds = float(os.environ.get("AVATAR_FULL_ANIMATION_MAX_SECONDS", "3600"))
        except (TypeError, ValueError):
            max_seconds = 1800.0
    return float(duration_seconds) <= max(60.0, float(max_seconds))


from media.timeline import speaker_interval_expression as _interval_expression


def _sample_reaction_intervals(items, limit):
    """Keep representative moments across the full episode with a bounded filter graph."""
    rows = list(items or [])
    limit = max(1, int(limit))
    if len(rows) <= limit:
        return rows
    if limit == 1:
        return [rows[len(rows) // 2]]
    indexes = [round(index * (len(rows) - 1) / (limit - 1)) for index in range(limit)]
    return [rows[index] for index in indexes]


def _avatar_filter_threads():
    """Use bounded FFmpeg filter parallelism, configurable for runner memory/CPU."""
    cpu_count = max(1, int(os.cpu_count() or 1))
    default_threads = max(1, min(2, cpu_count))
    raw = os.getenv("AVATAR_FFMPEG_FILTER_THREADS", "").strip()
    if not raw:
        return default_threads
    try:
        requested = int(raw)
    except (TypeError, ValueError):
        return default_threads
    return max(1, min(4, cpu_count, requested))


def _reaction_clip_split_filter(input_index, branch_count, prefix):
    """Fan out one decoded reaction source to all of its intervals."""
    count = max(0, int(branch_count or 0))
    if not count:
        return ""
    outputs = "".join(
        f"[{prefix}_source_{index}]" for index in range(count)
    )
    return f"[{int(input_index)}:v]split={count}{outputs}"


def _cat_nod_smug_split_filter(input_index, branch_count):
    """Fan out one decoded nod/smug source to all reaction intervals."""
    return _reaction_clip_split_filter(input_index, branch_count, "cat_nod_smug")


def mux_speaker_avatars(
    video_path,
    audio_path,
    output_path,
    speaker_intervals,
    speech_start,
    speech_end,
    *,
    create_speaker_avatars,
    video_fps,
    video_crf,
    subtitle_path,
    cat_position=None,
    dog_position=None,
    avatar_size=None,
    video_width=1920,
    video_height=1080,
    audio_bitrate="128k",
    threads=None,
    movflags=None,
    capture_output=False,
    reaction_intervals=None,
):
    """統一主片主持人素材、說話狀態、情境反應、遮罩、位置與影音輸出。

    節目可傳入不同字幕檔、時間範圍、位置及輸出音訊規格；
    主持人素材解析、說話區間與 FFmpeg 合成只維護一份。
    """
    mux_started_at = time.monotonic()
    base_duration = verify_media_output(video_path, require_audio=False)
    full_animation_enabled = _full_avatar_animation_allowed(base_duration)
    reaction_animation_enabled = True
    if not full_animation_enabled:
        print(
            "[Avatar] 長片資源保護模式："
            f"{base_duration / 60:.1f} 分鐘超過逐句口型動畫門檻；"
            "停用高成本逐句口型，但保留精簡情境反應時間軸。"
        )
    # 說話動畫與驚訝反應素材改由 media/host_expressions.py 對照表解析；
    # 檔案不存在時回傳 None，呼叫端改用靜態頭像，不編造檔名。
    talk_videos = {
        "cat": _existing_path(speaking_asset_for("cat"), os.path.exists),
        "dog": _existing_path(speaking_asset_for("dog"), os.path.exists),
    }
    if not full_animation_enabled:
        talk_videos = {"cat": None, "dog": None}
    assets = create_speaker_avatars(talk_videos)
    reaction_intervals = reaction_intervals or {"cat": [], "dog": []}
    # Sample reaction moments across the whole episode. The complete report/timeline
    # remains intact, while the FFmpeg graph decodes a bounded number of clips.
    cat_reaction_intervals = _sample_reaction_intervals(reaction_intervals.get("cat"), 8)
    dog_reaction_intervals = _sample_reaction_intervals(reaction_intervals.get("dog"), 8)
    cat_nod_smug_intervals = _sample_reaction_intervals(
        reaction_intervals.get("cat_nod_smug"), 6
    )
    # H6：貓大笑反應（assets/generated/reusable/cat_laugh_react.mp4，
    # 3 秒短片，全集最多 4 次）；狗無對等素材。
    cat_laugh_intervals = _sample_reaction_intervals(reaction_intervals.get("cat_laugh"), 4)
    cat_laugh_asset = _existing_path(reaction_asset_for("cat", "joke"), os.path.isfile)
    cat_laugh_available = bool(cat_laugh_intervals) and bool(cat_laugh_asset)
    # H6：excited 段的程式縮放脈衝（不需新 clip），沿用 fallback pulse 寫法。
    emotion_intervals = reaction_intervals.get("emotion") or {}
    cat_excited = _interval_expression([
        (item["start"], item["end"]) for item in emotion_intervals.get("cat", [])
    ])
    dog_excited = _interval_expression([
        (item["start"], item["end"]) for item in emotion_intervals.get("dog", [])
    ])
    reaction_videos = {
        "cat": _existing_path(reaction_asset_for("cat", "surprised"), os.path.isfile)
        if cat_reaction_intervals else None,
        "dog": _existing_path(reaction_asset_for("dog", "surprised"), os.path.isfile)
        if dog_reaction_intervals else None,
    }
    cat_nod_smug_asset = _existing_path(reaction_asset_for("cat", "smug"), os.path.isfile)
    cat_nod_smug_available = bool(cat_nod_smug_intervals) and bool(cat_nod_smug_asset)
    cat_reacting = _interval_expression([
        (item["start"], item["end"]) for item in cat_reaction_intervals
    ]) if reaction_animation_enabled else "0"
    dog_reacting = _interval_expression([
        (item["start"], item["end"]) for item in dog_reaction_intervals
    ]) if reaction_animation_enabled else "0"
    cat_speaking = _interval_expression(speaker_intervals.get("F")) if full_animation_enabled else "0"
    dog_speaking = _interval_expression(speaker_intervals.get("M")) if full_animation_enabled else "0"
    speech_window = f"between(t,{float(speech_start):.6f},{float(speech_end):.6f})"
    command = ["ffmpeg", "-y", "-i", video_path, "-i", audio_path]
    indexes = {}

    def add_input(name, path, is_video=False):
        indexes[name] = len(indexes) + 2
        if is_video:
            command.extend(["-stream_loop", "-1", "-i", path])
        else:
            command.extend(["-loop", "1", "-framerate", str(video_fps), "-i", path])

    add_input("cat_idle", assets["cat_idle"])
    if full_animation_enabled:
        add_input("cat_talk", talk_videos["cat"] or assets["cat_speaking"], bool(talk_videos["cat"]))
    add_input("dog_idle", assets["dog_idle"])
    if full_animation_enabled:
        add_input("dog_talk", talk_videos["dog"] or assets["dog_speaking"], bool(talk_videos["dog"]))
    for speaker in ("cat", "dog"):
        if reaction_videos[speaker]:
            add_input(f"{speaker}_reaction", reaction_videos[speaker], True)
    cat_nod_smug_inputs = []
    if cat_nod_smug_available:
        # Decode the same reaction asset once; split the decoded stream into
        # independent timestamped branches instead of opening N duplicate inputs.
        add_input("cat_nod_smug_source", cat_nod_smug_asset, True)
        cat_nod_smug_inputs = [
            f"cat_nod_smug_source_{index}"
            for index, _event in enumerate(cat_nod_smug_intervals)
        ]
    cat_laugh_inputs = []
    if cat_laugh_available:
        add_input("cat_laugh_source", cat_laugh_asset, True)
        cat_laugh_inputs = [
            f"cat_laugh_source_{index}"
            for index, _event in enumerate(cat_laugh_intervals)
        ]
    fallback_reactions = {}
    for speaker in ("cat", "dog"):
        if reaction_intervals.get(speaker) and not reaction_videos[speaker]:
            fallback_reactions[speaker] = f"{speaker}_reaction_fallback"
            add_input(fallback_reactions[speaker], assets[f"{speaker}_speaking"])
    if any(talk_videos.values()) or any(reaction_videos.values()) or cat_nod_smug_inputs:
        add_input("circle_mask", assets["circle_mask"])
    for speaker in ("cat", "dog"):
        if talk_videos[speaker]:
            add_input(f"{speaker}_ring", assets[f"{speaker}_ring"])

    safe_video = "crop=iw:trunc(ih*0.8/2)*2:0:0,pad=iw:ih*1.25:0:0:color=0x090d16"
    _scale_ass_font_sizes(subtitle_path, 0.80)
    subtitle = escape_filter_path(subtitle_path)
    filters = [f"[0:v]{safe_video},ass='{subtitle}'[v_sub]"]
    avatar_size = int(round((avatar_size or max(72, round(int(video_height) * 0.135))) * 1.2))
    avatar_size = max(2, avatar_size - avatar_size % 2)
    # Center enlarged hosts inside the physical lower 20% footer.
    footer_top = round(int(video_height) * 0.80)
    footer_height = int(video_height) - footer_top
    avatar_y = footer_top + max(0, (footer_height - avatar_size) // 2)
    cat_position = cat_position or (round(int(video_width) * 0.025), avatar_y)
    dog_position = dog_position or (int(video_width) - avatar_size - round(int(video_width) * 0.025), avatar_y)
    for speaker in ("cat", "dog"):
        filters.append(
            f"[{indexes[f'{speaker}_idle']}:v]scale={avatar_size}:{avatar_size},"
            f"format=rgba[{speaker}_idle_scaled]"
        )
        if not talk_videos[speaker] and full_animation_enabled:
            filters.append(
                f"[{indexes[f'{speaker}_talk']}:v]scale={avatar_size}:{avatar_size},"
                f"format=rgba[{speaker}_talk_scaled]"
            )
        if talk_videos[speaker]:
            filters.append(
                f"[{indexes[f'{speaker}_ring']}:v]scale={avatar_size}:{avatar_size},"
                f"format=rgba[{speaker}_ring_scaled]"
            )

    active = [speaker for speaker in ("cat", "dog") if talk_videos[speaker]]
    mask_labels = [f"{speaker}_mask" for speaker in active]
    mask_labels.extend(
        f"{speaker}_reaction_mask"
        for speaker in ("cat", "dog") if reaction_videos[speaker]
    )
    mask_labels.extend(
        f"cat_nod_smug_mask_{index}"
        for index in range(len(cat_nod_smug_inputs))
    )
    mask_labels.extend(
        f"cat_laugh_mask_{index}"
        for index in range(len(cat_laugh_inputs))
    )
    if mask_labels:
        mask_source = f"[{indexes['circle_mask']}:v]scale={avatar_size}:{avatar_size},format=gray"
        if len(mask_labels) == 1:
            filters.append(f"{mask_source}[{mask_labels[0]}]")
        else:
            outputs = "".join(f"[{label}]" for label in mask_labels)
            filters.append(f"{mask_source},split={len(mask_labels)}{outputs}")
    if cat_nod_smug_inputs:
        filters.append(
            _cat_nod_smug_split_filter(
                indexes["cat_nod_smug_source"], len(cat_nod_smug_inputs)
            )
        )
    if cat_laugh_inputs:
        filters.append(
            _reaction_clip_split_filter(
                indexes["cat_laugh_source"], len(cat_laugh_inputs), "cat_laugh"
            )
        )
    for speaker in active:
        filters.append(
            f"[{indexes[f'{speaker}_talk']}:v]{_VIDEO_RANGE_NORMALIZATION},fps={video_fps},"
            f"scale={avatar_size}:{avatar_size}:force_original_aspect_ratio=increase,"
            f"crop={avatar_size}:{avatar_size},setsar=1,format=rgba"
            f"[{speaker}_square];[{speaker}_square][{speaker}_mask]alphamerge"
            f"[{speaker}_talk_circle]"
        )

    cat_talk = "[cat_talk_circle]" if talk_videos["cat"] else "[cat_talk_scaled]"
    dog_talk = "[dog_talk_circle]" if talk_videos["dog"] else "[dog_talk_scaled]"
    cat_x, cat_y = cat_position
    dog_x, dog_y = dog_position
    # H6：excited 脈衝分支。說話頭像的濾鏡輸出只能被接一次，先 split 一份
    # 做脈衝分支（1+0.10*|sin| 放大，沿用 fallback pulse 的寫法），主分支
    # 照常走 talk overlay；脈衝分支在 excited 區間內覆蓋上去。
    cat_pulse_enabled = cat_excited != "0" and bool(talk_videos["cat"] or full_animation_enabled)
    dog_pulse_enabled = dog_excited != "0" and bool(talk_videos["dog"] or full_animation_enabled)
    if cat_pulse_enabled:
        filters.append(
            f"{cat_talk}split=2[cat_talk_main][cat_emotion_src];"
            f"[cat_emotion_src]scale=w='trunc({avatar_size}*(1+0.10*abs(sin(2*PI*2.7*t)))/2)*2':"
            f"h='trunc({avatar_size}*(1+0.10*abs(sin(2*PI*2.7*t)))/2)*2':eval=frame[cat_emotion_pulse]"
        )
        cat_talk = "[cat_talk_main]"
    if dog_pulse_enabled:
        filters.append(
            f"{dog_talk}split=2[dog_talk_main][dog_emotion_src];"
            f"[dog_emotion_src]scale=w='trunc({avatar_size}*(1+0.10*abs(sin(2*PI*2.7*t)))/2)*2':"
            f"h='trunc({avatar_size}*(1+0.10*abs(sin(2*PI*2.7*t)))/2)*2':eval=frame[dog_emotion_pulse]"
        )
        dog_talk = "[dog_talk_main]"
    if full_animation_enabled:
        filters.extend([
            f"[v_sub][cat_idle_scaled]overlay=x={cat_x}:y={float(cat_y):g}:"
            f"enable='{speech_window}*not({cat_speaking})'[v_cat_idle]",
            f"[v_cat_idle]{cat_talk}overlay=x={cat_x}:y='{float(cat_y):g}+6*sin(t*14)':"
            f"eval=frame:enable='{cat_speaking}'[v_cat_talk]",
        ])
        stage = "v_cat_talk"
    else:
        filters.append(
            f"[v_sub][cat_idle_scaled]overlay=x={cat_x}:y={float(cat_y):g}:"
            f"enable='{speech_window}'[v_cat_idle]"
        )
        stage = "v_cat_idle"
    if reaction_videos["cat"]:
        filters.append(
            f"[{indexes['cat_reaction']}:v]{_VIDEO_RANGE_NORMALIZATION},fps={video_fps},"
            f"scale=w='trunc({avatar_size}*(1+0.08*abs(sin(2*PI*2.5*t)))/2)*2':"
            f"h='trunc({avatar_size}*(1+0.08*abs(sin(2*PI*2.5*t)))/2)*2':"
            f"force_original_aspect_ratio=increase:eval=frame,"
            f"crop={avatar_size}:{avatar_size},setsar=1,format=rgba[cat_reaction_square];"
            f"[cat_reaction_square][cat_reaction_mask]alphamerge[cat_reaction_circle];"
            f"[{stage}][cat_reaction_circle]overlay=x='{cat_x}+4*sin(t*38)':"
            f"y='{float(cat_y):g}+4*cos(t*31)':eval=frame:"
            f"enable='{cat_reacting}'[v_cat_reacting]"
        )
        stage = "v_cat_reacting"
    elif "cat" in fallback_reactions:
        filters.extend([
            f"[{indexes[fallback_reactions['cat']]}:v]scale=w='trunc({avatar_size}*(1+0.10*abs(sin(2*PI*2.7*t)))/2)*2':"
            f"h='trunc({avatar_size}*(1+0.10*abs(sin(2*PI*2.7*t)))/2)*2':eval=frame,format=rgba[cat_reaction_pulse]",
            f"[{stage}][cat_reaction_pulse]overlay=x='{cat_x}-(overlay_w-{avatar_size})/2+3*sin(2*PI*4*t)':"
            f"y='{float(cat_y):g}-(overlay_h-{avatar_size})/2+2*cos(2*PI*3*t)':eval=frame:"
            f"enable='{cat_reacting}'[v_cat_pulse]",
        ])
        stage = "v_cat_pulse"
    if talk_videos["cat"]:
        filters.append(
            f"[{stage}][cat_ring_scaled]overlay=x={cat_x}:"
            f"y='{float(cat_y):g}+6*sin(t*14)':eval=frame:"
            f"enable='{cat_speaking}'[v_cat_speaking]"
        )
        stage = "v_cat_speaking"
    for index, event in enumerate(cat_nod_smug_intervals[:len(cat_nod_smug_inputs)]):
        start = float(event["start"])
        end = float(event["end"])
        input_name = cat_nod_smug_inputs[index]
        clip_label = f"cat_nod_smug_square_{index}"
        circle_label = f"cat_nod_smug_circle_{index}"
        mask_label = f"cat_nod_smug_mask_{index}"
        output_label = f"v_cat_nod_smug_{index}"
        filters.append(
            f"[{input_name}]{_VIDEO_RANGE_NORMALIZATION},fps={video_fps},"
            f"setpts=PTS-STARTPTS+{start:.6f}/TB,"
            f"scale={avatar_size}:{avatar_size}:force_original_aspect_ratio=increase,"
            f"crop={avatar_size}:{avatar_size},setsar=1,format=rgba[{clip_label}];"
            f"[{clip_label}][{mask_label}]alphamerge[{circle_label}];"
            f"[{stage}][{circle_label}]overlay=x={cat_x}:y={float(cat_y):g}:"
            f"eval=frame:enable='between(t,{start:.6f},{end:.6f})'[{output_label}]"
        )
        stage = output_label
    # H6：貓大笑反應（與 nod_smug 同一 split 寫法，3 秒短片）。
    for index, event in enumerate(cat_laugh_intervals[:len(cat_laugh_inputs)]):
        start = float(event["start"])
        end = float(event["end"])
        input_name = cat_laugh_inputs[index]
        clip_label = f"cat_laugh_square_{index}"
        circle_label = f"cat_laugh_circle_{index}"
        mask_label = f"cat_laugh_mask_{index}"
        output_label = f"v_cat_laugh_{index}"
        filters.append(
            f"[{input_name}]{_VIDEO_RANGE_NORMALIZATION},fps={video_fps},"
            f"setpts=PTS-STARTPTS+{start:.6f}/TB,"
            f"scale={avatar_size}:{avatar_size}:force_original_aspect_ratio=increase,"
            f"crop={avatar_size}:{avatar_size},setsar=1,format=rgba[{clip_label}];"
            f"[{clip_label}][{mask_label}]alphamerge[{circle_label}];"
            f"[{stage}][{circle_label}]overlay=x={cat_x}:y={float(cat_y):g}:"
            f"eval=frame:enable='between(t,{start:.6f},{end:.6f})'[{output_label}]"
        )
        stage = output_label
    # H6：excited 脈衝覆蓋（貓）：在 excited 區間內以放大分支蓋住說話頭像。
    if cat_pulse_enabled:
        filters.append(
            f"[{stage}][cat_emotion_pulse]overlay=x='{cat_x}-(overlay_w-{avatar_size})/2':"
            f"y='{float(cat_y):g}-(overlay_h-{avatar_size})/2':eval=frame:enable='{cat_excited}'[v_cat_emotion]"
        )
        stage = "v_cat_emotion"
    if full_animation_enabled:
        filters.extend([
            f"[{stage}][dog_idle_scaled]overlay=x={dog_x}:y={float(dog_y):g}:"
            f"enable='{speech_window}*not({dog_speaking})'[v_dog_idle]",
            f"[v_dog_idle]{dog_talk}overlay=x={dog_x}:y='{float(dog_y):g}+6*sin(t*16)':"
            f"eval=frame:enable='{dog_speaking}'[v_dog_talk]",
        ])
        stage = "v_dog_talk"
    else:
        filters.append(
            f"[{stage}][dog_idle_scaled]overlay=x={dog_x}:y={float(dog_y):g}:"
            f"enable='{speech_window}'[v_dog_idle]"
        )
        stage = "v_dog_idle"
    if reaction_videos["dog"]:
        filters.append(
            f"[{indexes['dog_reaction']}:v]{_VIDEO_RANGE_NORMALIZATION},fps={video_fps},"
            f"scale=w='trunc({avatar_size}*(1+0.08*abs(sin(2*PI*2.5*t)))/2)*2':"
            f"h='trunc({avatar_size}*(1+0.08*abs(sin(2*PI*2.5*t)))/2)*2':"
            f"force_original_aspect_ratio=increase:eval=frame,"
            f"crop={avatar_size}:{avatar_size},setsar=1,format=rgba[dog_reaction_square];"
            f"[dog_reaction_square][dog_reaction_mask]alphamerge[dog_reaction_circle];"
            f"[{stage}][dog_reaction_circle]overlay=x='{dog_x}+4*sin(t*41)':"
            f"y='{float(dog_y):g}+4*cos(t*33)':eval=frame:"
            f"enable='{dog_reacting}'[v_dog_reacting]"
        )
        stage = "v_dog_reacting"
    elif "dog" in fallback_reactions:
        filters.extend([
            f"[{indexes[fallback_reactions['dog']]}:v]scale=w='trunc({avatar_size}*(1+0.10*abs(sin(2*PI*2.7*t)))/2)*2':"
            f"h='trunc({avatar_size}*(1+0.10*abs(sin(2*PI*2.7*t)))/2)*2':eval=frame,format=rgba[dog_reaction_pulse]",
            f"[{stage}][dog_reaction_pulse]overlay=x='{dog_x}-(overlay_w-{avatar_size})/2+3*sin(2*PI*4*t)':"
            f"y='{float(dog_y):g}-(overlay_h-{avatar_size})/2+2*cos(2*PI*3*t)':eval=frame:"
            f"enable='{dog_reacting}'[v_dog_pulse]",
        ])
        stage = "v_dog_pulse"
    if talk_videos["dog"]:
        filters.append(
            f"[{stage}][dog_ring_scaled]overlay=x={dog_x}:"
            f"y='{float(dog_y):g}+6*sin(t*16)':eval=frame:"
            f"enable='{dog_speaking}'[v_dog_speaking]"
        )
        stage = "v_dog_speaking"
    # H6：excited 脈衝覆蓋（狗）。
    if dog_pulse_enabled:
        filters.append(
            f"[{stage}][dog_emotion_pulse]overlay=x='{dog_x}-(overlay_w-{avatar_size})/2':"
            f"y='{float(dog_y):g}-(overlay_h-{avatar_size})/2':eval=frame:enable='{dog_excited}'[v_dog_emotion]"
        )
        stage = "v_dog_emotion"
    filters.append(f"[{stage}]null[v_out]")
    filter_threads = _avatar_filter_threads()
    command.extend([
        "-filter_complex_threads", str(filter_threads),
        "-filter_complex", ";".join(filters),
        "-map", "[v_out]", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", str(video_crf),
        "-r", str(video_fps), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", str(audio_bitrate),
    ])
    if threads:
        command.extend(["-threads", str(threads)])
    elif not full_animation_enabled:
        try:
            safe_threads = max(1, min(4, int(os.environ.get("AVATAR_FFMPEG_THREADS", "2"))))
        except (TypeError, ValueError):
            safe_threads = 2
        command.extend(["-threads", str(safe_threads)])
    if movflags:
        command.extend(["-movflags", str(movflags)])
    # Overlay inputs may be loop indefinitely; -shortest cannot reliably stop
    # the filtered video while secondary inputs keep producing frames. Cap the
    # final mux to the actual base-video duration to preserve the slide timeline.
    # The mixed narration/bed track can be a fraction shorter than the slide timeline
    # after MP3/AAC timestamp rounding. Pad only the missing tail with silence so
    # -shortest cannot truncate the final video frame or fail duration acceptance.
    # M-R1：apad 之後立刻接 alimiter——它是整條混音鏈最後一個音訊濾鏡，
    # 編碼前再沒有任何增益／轉碼能把峰值推回去（L 輪就是 MP3→AAC 這段
    # 把 -1.2 dB 的混音推回 -0.4 dBTP）。production_core 的成品守門
    # enforce_final_true_peak 還會再量一次成品、超標就修。
    from media.audio import final_audio_filter

    command.extend(["-af", final_audio_filter(base_duration)])
    command.extend(["-t", f"{base_duration:.6f}", "-shortest", output_path])
    try:
        result = subprocess.run(
            command, check=not capture_output, capture_output=capture_output,
            text=capture_output, timeout=max(600, int(base_duration * 3.0)),
        )
    except Exception:
        record_stage(
            "final_avatar_mux", time.monotonic() - mux_started_at,
            output=os.path.basename(output_path), target_seconds=round(base_duration, 3),
            preset="veryfast", filter_threads=filter_threads, nod_smug_decode_streams=1 if cat_nod_smug_inputs else 0, outcome="failed",
        )
        raise
    outcome = "failed" if capture_output and result.returncode != 0 else "passed"
    record_stage(
        "final_avatar_mux", time.monotonic() - mux_started_at,
        output=os.path.basename(output_path), target_seconds=round(base_duration, 3),
        preset="veryfast", filter_threads=filter_threads, nod_smug_decode_streams=1 if cat_nod_smug_inputs else 0, outcome=outcome,
    )
    if capture_output and result.returncode != 0:
        raise subprocess.CalledProcessError(
            result.returncode, result.args, output=result.stdout, stderr=result.stderr
        )
    return output_path



def mux_vertical_speaker_avatars(
    video_path,
    output_path,
    speaker_intervals,
    speech_end,
    *,
    create_speaker_avatars,
    video_fps,
    video_crf,
    video_width,
    video_height,
    avatar_size=None,
    side_margin=None,
    bottom_margin=None,
    subtitle_path=None,
    audio_bitrate="192k",
    movflags="+faststart",
    capture_output=True,
    reaction_intervals=None,
):
    """直式 Shorts 使用同一套主持人素材、口播與情境反應時間軸。"""
    talk_videos = {
        "cat": _existing_path(speaking_asset_for("cat"), os.path.exists),
        "dog": _existing_path(speaking_asset_for("dog"), os.path.exists),
    }
    assets = create_speaker_avatars(talk_videos)
    reaction_intervals = reaction_intervals or {"cat": [], "dog": []}
    reaction_videos = {
        "cat": _existing_path(reaction_asset_for("cat", "surprised"), os.path.isfile)
        if reaction_intervals.get("cat") else None,
        "dog": _existing_path(reaction_asset_for("dog", "surprised"), os.path.isfile)
        if reaction_intervals.get("dog") else None,
    }
    cat_nod_smug_intervals = list(reaction_intervals.get("cat_nod_smug", []))
    cat_nod_smug_asset = _existing_path(reaction_asset_for("cat", "smug"), os.path.isfile)
    cat_nod_smug_available = bool(cat_nod_smug_intervals) and bool(cat_nod_smug_asset)
    cat_reacting = _interval_expression([
        (item["start"], item["end"]) for item in reaction_intervals.get("cat", [])
    ])
    dog_reacting = _interval_expression([
        (item["start"], item["end"]) for item in reaction_intervals.get("dog", [])
    ])
    cat_speaking = _interval_expression(speaker_intervals.get("F"))
    dog_speaking = _interval_expression(speaker_intervals.get("M"))
    avatar_size = int(round((avatar_size or max(144, round(int(video_height) * 0.135))) * 1.2))
    avatar_size = max(2, avatar_size - avatar_size % 2)
    side_margin = int(side_margin if side_margin is not None else round(int(video_width) * 0.025))
    # Keep the enlarged hosts fully inside the physical lower 20% footer.
    footer_top = round(int(video_height) * 0.80)
    footer_height = int(video_height) - footer_top
    if bottom_margin is None:
        y = footer_top + max(0, (footer_height - int(avatar_size)) // 2)
    else:
        y = int(video_height) - int(avatar_size) - int(bottom_margin)
    cat_x = int(side_margin)
    dog_x = int(video_width) - int(avatar_size) - int(side_margin)
    command = ["ffmpeg", "-y", "-i", video_path]
    for key in ("cat_idle", "cat_speaking", "dog_idle", "dog_speaking"):
        command.extend(["-loop", "1", "-framerate", str(video_fps), "-i", assets[key]])
    input_indexes = {"cat_idle": 1, "cat_talk": 2, "dog_idle": 3, "dog_talk": 4}
    reaction_indexes = {}
    for speaker in ("cat", "dog"):
        if reaction_videos[speaker]:
            reaction_indexes[speaker] = 5 + len(reaction_indexes)
            command.extend(["-stream_loop", "-1", "-i", reaction_videos[speaker]])
    nod_smug_source_index = None
    nod_smug_indexes = []
    if cat_nod_smug_available:
        # One demux/decode input is shared by every Shorts reaction interval.
        nod_smug_source_index = 5 + len(reaction_indexes)
        command.extend(["-stream_loop", "-1", "-i", "cat_think_nod_smug_ez.mp4"])
        nod_smug_indexes = [
            f"cat_nod_smug_source_{index}"
            for index, _event in enumerate(cat_nod_smug_intervals)
        ]
    fallback_indexes = {}
    for speaker in ("cat", "dog"):
        if reaction_intervals.get(speaker) and not reaction_videos[speaker]:
            fallback_indexes[speaker] = (
                5 + len(reaction_indexes) + (1 if nod_smug_source_index is not None else 0)
                + len(fallback_indexes)
            )
            command.extend(["-loop", "1", "-framerate", str(video_fps), "-i", assets[f"{speaker}_speaking"]])
    mask_index = None
    if reaction_indexes or nod_smug_indexes:
        mask_index = (
            5 + len(reaction_indexes) + (1 if nod_smug_source_index is not None else 0)
            + len(fallback_indexes)
        )
        command.extend(["-loop", "1", "-framerate", str(video_fps), "-i", assets["circle_mask"]])
    safe_video = "crop=iw:trunc(ih*0.8/2)*2:0:0,pad=iw:ih*1.25:0:0:color=0x090d16"
    base_filter = f"[0:v]{safe_video}"
    if subtitle_path:
        _scale_ass_font_sizes(subtitle_path, 0.88)
        base_filter += f",ass='{escape_filter_path(subtitle_path)}'"
    filters = [
        f"{base_filter}[v_base]",
        f"[1:v]scale={avatar_size}:{avatar_size},format=rgba[cat_idle]",
        f"[2:v]scale={avatar_size}:{avatar_size},format=rgba[cat_talk]",
        f"[3:v]scale={avatar_size}:{avatar_size},format=rgba[dog_idle]",
        f"[4:v]scale={avatar_size}:{avatar_size},format=rgba[dog_talk]",
        f"[v_base][cat_idle]overlay=x={cat_x}:y={y}:enable='between(t,0,{float(speech_end):.6f})'[v1]",
        f"[v1][cat_talk]overlay=x={cat_x}:y={y}:enable='{cat_speaking}'[v2]",
    ]
    reaction_mask_labels = [
        f"{speaker}_reaction_mask"
        for speaker in ("cat", "dog") if speaker in reaction_indexes
    ]
    reaction_mask_labels.extend(
        f"cat_nod_smug_mask_{index}"
        for index in range(len(nod_smug_indexes))
    )
    if nod_smug_source_index is not None:
        filters.insert(
            1, _cat_nod_smug_split_filter(nod_smug_source_index, len(nod_smug_indexes))
        )
    if reaction_mask_labels:
        mask_source = f"[{mask_index}:v]scale={avatar_size}:{avatar_size},format=gray"
        if len(reaction_mask_labels) == 1:
            filters.insert(1, f"{mask_source}[{reaction_mask_labels[0]}]")
        else:
            outputs = "".join(f"[{label}]" for label in reaction_mask_labels)
            filters.insert(1, f"{mask_source},split={len(reaction_mask_labels)}{outputs}")
    stage = "v2"
    if "cat" in reaction_indexes:
        filters.extend([
            f"[{reaction_indexes['cat']}:v]fps={video_fps},"
            f"scale=w='trunc({avatar_size}*(1+0.08*abs(sin(2*PI*2.5*t)))/2)*2':"
            f"h='trunc({avatar_size}*(1+0.08*abs(sin(2*PI*2.5*t)))/2)*2':"
            f"force_original_aspect_ratio=increase:eval=frame,"
            f"crop={avatar_size}:{avatar_size},setsar=1,format=rgba[cat_reaction_src]",
            f"[cat_reaction_src][cat_reaction_mask]alphamerge[cat_reaction]",
            f"[{stage}][cat_reaction]overlay=x='{cat_x}+4*sin(t*38)':y='{y}+4*cos(t*31)':eval=frame:enable='{cat_reacting}'[v_cat_reacted]",
        ])
        stage = "v_cat_reacted"
    elif "cat" in fallback_indexes:
        size = int(avatar_size)
        filters.extend([
            f"[{fallback_indexes['cat']}:v]scale=w='trunc({size}*(1+0.10*abs(sin(2*PI*2.7*t)))/2)*2':"
            f"h='trunc({size}*(1+0.10*abs(sin(2*PI*2.7*t)))/2)*2':eval=frame,format=rgba[cat_pulse]",
            f"[{stage}][cat_pulse]overlay=x='{cat_x}-(overlay_w-{size})/2+3*sin(2*PI*4*t)':"
            f"y='{y}-(overlay_h-{size})/2+2*cos(2*PI*3*t)':eval=frame:enable='{cat_reacting}'[v_cat_pulse]",
        ])
        stage = "v_cat_pulse"
    for index, event in enumerate(cat_nod_smug_intervals[:len(nod_smug_indexes)]):
        start = float(event["start"])
        end = float(event["end"])
        clip_label = f"cat_nod_smug_square_{index}"
        circle_label = f"cat_nod_smug_circle_{index}"
        mask_label = f"cat_nod_smug_mask_{index}"
        output_label = f"v_cat_nod_smug_{index}"
        filters.extend([
            f"[{nod_smug_indexes[index]}]fps={video_fps},"
            f"setpts=PTS-STARTPTS+{start:.6f}/TB,"
            f"scale={avatar_size}:{avatar_size}:force_original_aspect_ratio=increase,"
            f"crop={avatar_size}:{avatar_size},setsar=1,format=rgba[{clip_label}]",
            f"[{clip_label}][{mask_label}]alphamerge[{circle_label}]",
            f"[{stage}][{circle_label}]overlay=x={cat_x}:y={y}:"
            f"eval=frame:enable='between(t,{start:.6f},{end:.6f})'[{output_label}]",
        ])
        stage = output_label
    filters.extend([
        f"[{stage}][dog_idle]overlay=x={dog_x}:y={y}:enable='between(t,0,{float(speech_end):.6f})'[v3]",
        f"[v3][dog_talk]overlay=x={dog_x}:y={y}:enable='{dog_speaking}'[v4]",
    ])
    stage = "v4"
    if "dog" in reaction_indexes:
        filters.extend([
            f"[{reaction_indexes['dog']}:v]fps={video_fps},"
            f"scale=w='trunc({avatar_size}*(1+0.08*abs(sin(2*PI*2.5*t)))/2)*2':"
            f"h='trunc({avatar_size}*(1+0.08*abs(sin(2*PI*2.5*t)))/2)*2':"
            f"force_original_aspect_ratio=increase:eval=frame,"
            f"crop={avatar_size}:{avatar_size},setsar=1,format=rgba[dog_reaction_src]",
            f"[dog_reaction_src][dog_reaction_mask]alphamerge[dog_reaction]",
            f"[{stage}][dog_reaction]overlay=x='{dog_x}+4*sin(t*41)':y='{y}+4*cos(t*33)':eval=frame:enable='{dog_reacting}'[v_dog_reacted]",
        ])
        stage = "v_dog_reacted"
    elif "dog" in fallback_indexes:
        size = int(avatar_size)
        filters.extend([
            f"[{fallback_indexes['dog']}:v]scale=w='trunc({size}*(1+0.10*abs(sin(2*PI*2.7*t)))/2)*2':"
            f"h='trunc({size}*(1+0.10*abs(sin(2*PI*2.7*t)))/2)*2':eval=frame,format=rgba[dog_pulse]",
            f"[{stage}][dog_pulse]overlay=x='{dog_x}-(overlay_w-{size})/2+3*sin(2*PI*4*t)':"
            f"y='{y}-(overlay_h-{size})/2+2*cos(2*PI*3*t)':eval=frame:enable='{dog_reacting}'[v_dog_pulse]",
        ])
        stage = "v_dog_pulse"
    filters.append(f"[{stage}]null[vout]")
    filter_threads = _avatar_filter_threads()
    # M-R1：Shorts 直式 mux 同樣在編碼前過一次 limiter——這裡沒有 apad，
    # 只有 alimiter 一道濾鏡，同樣是鏈上最後一環。
    from media.audio import final_true_peak_filter

    command.extend([
        "-filter_complex_threads", str(filter_threads),
        "-filter_complex", ";".join(filters),
        "-map", "[vout]", "-map", "0:a:0",
        "-af", final_true_peak_filter(),
        "-t", f"{float(speech_end):.4f}",
        "-c:v", "libx264", "-preset", "medium", "-crf", str(video_crf),
        "-r", str(video_fps), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", str(audio_bitrate),
    ])
    if movflags:
        command.extend(["-movflags", str(movflags)])
    command.extend(["-shortest", output_path])
    mux_started_at = time.monotonic()
    try:
        result = subprocess.run(
            command, check=not capture_output, capture_output=capture_output, text=capture_output
        )
    except Exception:
        record_stage(
            "short_avatar_mux", time.monotonic() - mux_started_at,
            target_seconds=round(float(speech_end), 3),
            filter_threads=filter_threads,
            nod_smug_decode_streams=1 if nod_smug_source_index is not None else 0,
            nod_smug_events=len(nod_smug_indexes),
            outcome="failed",
        )
        raise
    outcome = "failed" if capture_output and result.returncode != 0 else "passed"
    record_stage(
        "short_avatar_mux", time.monotonic() - mux_started_at,
        target_seconds=round(float(speech_end), 3),
        filter_threads=filter_threads,
        nod_smug_decode_streams=1 if nod_smug_source_index is not None else 0,
        nod_smug_events=len(nod_smug_indexes),
        outcome=outcome,
    )
    if capture_output and result.returncode != 0:
        raise subprocess.CalledProcessError(
            result.returncode, result.args, output=result.stdout, stderr=result.stderr
        )
    return output_path


def mux_tutorial_avatars(
    video_path, audio_path, output_path, speaker_intervals, intro_dur, speech_end,
    *, create_speaker_avatars, video_fps, video_crf, reaction_intervals=None,
):
    """舊介面相容層；教學片改由共用雙主持人合成器處理。"""
    return mux_speaker_avatars(
        video_path, audio_path, output_path, speaker_intervals, intro_dur, speech_end,
        create_speaker_avatars=create_speaker_avatars,
        video_fps=video_fps, video_crf=video_crf,
        subtitle_path="tutorial_main.ass",
        reaction_intervals=reaction_intervals,
    )
