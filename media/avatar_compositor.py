"""跨節目共用的雙主持人合成器。"""

import os
import time

from media.production_telemetry import record_stage

# 燒錄字幕字級下限（第七輪小修，驗收項目 6）：libass 實際渲染的 em 約為
# ASS 名義 Fontsize 的 0.678 倍（2026-12-14 實測：名義 53→墨高 33px、
# 66→41px、72→46px、80→50px，1920×1080／Noto Sans CJK TC）。舊路徑
# 名義 66 再乘 0.80 縮放＝53，墨高只剩 33px，低於 42px 下限。縮放後一律
# 墊高到名義 72（墨高約 46px ≥42px）；各節目字幕行寬量測（PIL 54–66px）
# 都比實際渲染 em（約 49px）保守，墊高不會溢出安全寬度。
MIN_BURNED_SUBTITLE_FONT_SIZE = 72


def _scale_ass_font_sizes(path, factor=0.88):
    """Scale ASS style font sizes once, floored at the burned-subtitle minimum.

    Missing optional subtitle files are harmless. The floor guarantees the
    rendered glyph ink height stays >=42px (see MIN_BURNED_SUBTITLE_FONT_SIZE).
    """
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
                    parts[2] = str(max(
                        MIN_BURNED_SUBTITLE_FONT_SIZE,
                        round(float(parts[2]) * factor),
                    ))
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


def _cat_nod_smug_split_filter(input_index, branch_count):
    """Fan out one decoded nod/smug source to all reaction intervals."""
    count = max(0, int(branch_count or 0))
    if not count:
        return ""
    outputs = "".join(
        f"[cat_nod_smug_source_{index}]" for index in range(count)
    )
    return f"[{int(input_index)}:v]split={count}{outputs}"


def host_layout(video_width=1920, video_height=1080, avatar_size=None):
    """雙主持尺寸/位置（2026-12-22 日報：214px 太小，放大 ~310px）。

    1080p 預設 310px、左右邊距 24px、底邊留 8px：cat 佔
    x 24..334、dog 佔 1586..1896；日報字幕縮放後寬度上限
    約 1152px 置中（x 384..1536），與主持不重疊、不遮字幕。
    明確傳 avatar_size 時沿用舊語意（x1.2 放大、偶數）。
    回傳 (size, cat_x, dog_x, y)。
    """
    width, height = int(video_width), int(video_height)
    if avatar_size:
        size = int(round(int(avatar_size) * 1.2))
    else:
        size = int(round(height * 310 / 1080))
    size = max(2, size - size % 2)
    margin = max(8, round(width * 0.0125))
    footer_top = round(height * 0.80)
    footer_height = height - footer_top
    if size <= footer_height:
        y = footer_top + max(0, (footer_height - size) // 2)
    else:
        # 放大後高於 footer：底邊錨定留 8px，向上延伸進畫面
        # 兩側（不遮中央字幕），不溢出畫面底邊。
        y = max(0, height - size - 8)
    return size, margin, width - size - margin, y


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
    exclude_intervals=None,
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
    for _ex_start, _ex_end in (exclude_intervals or []):
        # 插入的品牌片頭期間不疊角落主持人（片頭本身已有貓狗）。
        speech_window += (
            f"*not(between(t,{float(_ex_start):.6f},{float(_ex_end):.6f}))")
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

    # 2026-12-13：移除底部 20% 裁切＋底色補回。舊寫法
    # crop=iw:trunc(ih*0.8/2)*2:0:0,pad=iw:ih*1.25:0:0 把 base 影片底部
    # 20%（y=864–1080）切掉再用 #090d16 補回，毀掉所有在底部 20% 的內容：
    # Hook 卡免責行／品牌行、底邊金框、投影片底部——成片 f_1.jpg 底部兩行
    # 與底框完全消失就是它造成的（intro.mp4／base.mp4 本來都有）。
    # 頭像直接疊在影片角落即可（圓形頭像只佔角落，不遮中央內容），
    # 不需要為了頭像把整條底部 20% 的畫面都毀掉。
    _scale_ass_font_sizes(subtitle_path, 0.80)
    subtitle = escape_filter_path(subtitle_path)
    filters = [f"[0:v]ass='{subtitle}'[v_sub]"]
    # 主持放大 ~310px（2026-12-22 日報：214px 太小），位置由
    # host_layout 統一計算，保證不遮中央字幕、不溢出底邊。
    avatar_size, _cat_x, _dog_x, avatar_y = host_layout(
        video_width, video_height, avatar_size)
    cat_position = cat_position or (_cat_x, avatar_y)
    dog_position = dog_position or (_dog_x, avatar_y)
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
    command.extend(["-af", f"apad=whole_dur={base_duration:.6f}"])
    command.extend(["-t", f"{base_duration:.6f}", "-shortest", output_path])
    try:
        result = subprocess.run(
            command, check=not capture_output, capture_output=capture_output,
            text=capture_output, timeout=max(900, int(base_duration * 6.0)),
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
    # 2026-12-13：移除底部 20% 裁切＋底色補回（與主片 mux_speaker_avatars
    # 同一根因）。舊寫法把 Shorts 底部 20% 切掉再補底色，毀掉底部內容。
    # 注意：base_filter 從 "[0:v]" 起，接字幕濾鏡時直接寫 ass=...（不加逗號；
    # "[0:v],ass=..." 是無效語法，ffmpeg 會報 No such filter: ''）。
    base_filter = "[0:v]"
    if subtitle_path:
        _scale_ass_font_sizes(subtitle_path, 0.88)
        base_filter += f"ass='{escape_filter_path(subtitle_path)}'"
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
    command.extend([
        "-filter_complex_threads", str(filter_threads),
        "-filter_complex", ";".join(filters),
        "-map", "[vout]", "-map", "0:a:0",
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
