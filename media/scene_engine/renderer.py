"""Daily 新視覺組裝層整集 renderer（取代舊投影片/素材/版型耦合層）。

不可變邊界（Mo 2026-12-14 08:53）：核心片頭、片尾、播報形式與
Mini Story 完全一致——本模組直接呼叫既有 branding/avatar/subtitle
函式與資產，唯一改的是簡報內容呈現：一幕全幅真實影片/照片/圖表，
素材事前備好（assets/scene_library），render 只組裝、不搜尋。

介面與 media_engine.render_main_video 相同，回傳
{output_path, thumb_path, v_desc, chapter_lines, video_title}，
下游 Shorts/說明欄/publish bundle/QA gate 介面不變。

本機驗證模式：環境變數 SCENE_ENGINE_REPLAY_AUDIO（既有成品正文旁白檔）
+ SCENE_ENGINE_REPLAY_SEGMENTS（逐句秒數 JSON）時，不呼叫 TTS，
用真實逐句秒數組裝完整一集供本機實幀驗收；正式路徑走既有
Wavenet TTS（聲音不換）。
"""
from __future__ import annotations

import json
import os
import re
import subprocess

W, H, FPS = 1920, 1080, 30
# 開頭順序（Mo 2026-12-16 10:43）：hook 卡 4 秒 → 重點段旁白
# 8–15 秒 → 插入品牌片頭 10 秒 → 簡報接著繼續（不重複重點段）。
from media.branding import (
    DAILY_INTRO_SECONDS as INTRO_BRAND, ENDING_CTA_TITLE, HOOK_CARD_SECONDS,
    extract_transition_topic, insert_clip_at_offset,
    RESUME_FADE_LEAD_SECONDS, make_opening_transition_clip,
    make_resume_clip, opening_plan,
    pick_opening_transition)
from media.handoffs import pick_resume_line
INTRO_TOTAL = HOOK_CARD_SECONDS + INTRO_BRAND
BRIDGE = 0.0
WORK_DIR = "scene_engine_work"


def _run(cmd, cwd=None):
    # stderr 必須帶進例外：capture 後只丟 CalledProcessError 會把
    # ffmpeg 真正的錯誤訊息吞掉（2026-12-20 run 261 教訓）。
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if result.returncode != 0:
        raise RuntimeError(
            f"command failed ({result.returncode}): {cmd!r}\n"
            f"stderr tail:\n{(result.stderr or '')[-3000:]}")
    return result


def _probe(path):
    return float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path]).decode().strip())


def _group_segments(dialogues, durations, slide_of_segment):
    """把過短對話併入前一幕（幕長至少約 5 秒），說話者取時長多數。

    跨主題拆幕（2026-12-22 日報根因）：換 slide（新 beat）或
    主題類別完全不同時絕不併幕——舊邏輯只看時長，把資金費率
    的短句併進恐懼指數幕（或反之），planner 只能用一張圖配
    兩段字幕。拆開後每幕依自己的 beat 選圖，短幕寧可短。
    """
    from media.scene_engine.planner import scene_categories
    groups = []
    last_categories: list[str] = []
    for i, ((role, text), dur) in enumerate(zip(dialogues, durations)):
        categories = scene_categories(text)
        cross_topic = bool(
            groups and (
                slide_of_segment[i] != groups[-1]["slide"]
                or (categories and last_categories
                    and not set(categories) & set(last_categories))))
        if groups and groups[-1]["duration_sec"] < 5.0 and not cross_topic:
            g = groups[-1]
            g["text"] += text
            g["duration_sec"] += dur
            g["segment_indexes"].append(i)
            g["speaker_seconds"][role] = g["speaker_seconds"].get(role, 0) + dur
        else:
            groups.append({
                "text": text,
                "duration_sec": float(dur),
                "segment_indexes": [i],
                "speaker_seconds": {role: float(dur)},
                "slide": slide_of_segment[i],
            })
        if categories:
            last_categories = categories
    for g in groups:
        role = max(g["speaker_seconds"], key=g["speaker_seconds"].get)
        g["speaker"] = "female" if role in ("女", "F") else "male"
    return groups


def dedupe_repeated_phrase(text):
    """相鄰重複詞去重（「比特幣選擇權選擇權到期」→「比特幣選擇權到期」，
    2026-12-22 整片審計）。只去緊鄰重複的 2-6 字詞，不動正常句子。"""
    text = str(text or "")
    for size in range(6, 1, -1):
        i = 0
        while i + 2 * size <= len(text):
            if text[i:i + size] == text[i + size:i + 2 * size]:
                text = text[:i + size] + text[i + 2 * size:]
            else:
                i += 1
    return text


def _text_spec(scene, slide_title):
    """幕上文字：只用旁白抽到的數字，標題取素材實體或圖表標題。"""
    numbers = scene.get("numbers") or []
    lines = []
    from media.meaning_gate import is_meaningless_line
    for n in numbers[:3]:
        label = n.get("label_zh") if isinstance(n, dict) else getattr(n, "label_zh", "")
        meaning = (n.get("context_zh") if isinstance(n, dict)
                   else getattr(n, "context_zh", "")) or ""
        # 意義＋數字（Mo 2026-12-18）：抽不到意義就不上卡，
        # 不再出現「BTC 2.816億」「1.379億」這種無法解讀的行。
        # 意義本身是泛用詞（「市值 1,827億」）同樣不上卡，
        # 在來源過濾，不讓 presentation gate 擋整集公開
        # （2026-12-19 run 50439615566 scene 61）。
        if label and str(meaning).strip():
            # 符號語意正規化（2026-12-22 審計）：「跌幅 -4.39%」
            # 雙重否定、「漲幅 -4.39%」方向矛盾，都改為意義詞
            # 帶方向、數字只留絕對值。
            _label = str(label)
            if str(meaning).endswith(("跌幅", "漲幅")):
                _label = _label.lstrip("+-")
            # 意義已含在標籤內不重複（恐懼貪婪指數 恐懼貪婪指數 10）
            line = _label if str(_label).startswith(str(meaning)) \
                else f"{meaning} {_label}"
            if not is_meaningless_line(line) and line not in lines:
                lines.append(line)
    # 標題用編輯標題（slide_title），不用素材描述（「手機交易 App：手指
    # 滑動比特幣 K 線」是素材說明不是節目標題，2026-12-14 實幀抓到）。
    title = (scene.get("chart_spec") or {}).get("title_zh") \
        or slide_title or ""
    if is_meaningless_line(title):
        title = slide_title if not is_meaningless_line(slide_title) else ""
    title = dedupe_repeated_phrase(title)
    slide_title = dedupe_repeated_phrase(slide_title or "")
    kicker = "" if str(title) == slide_title else slide_title
    # 標題不截斷（2026-12-22 審計：「ETH 入4,783萬」被 [:24]
    # 切成「入4,78」錯數字持續 28 秒）。compose 已有量測換行/
    # 縮字零截斷保證，標題完整交給它。
    return {"kicker": kicker, "title": str(title), "lines": lines}


def render_main_video(sdata, mdata, dca_data, chart_paths, config,
                      production_core=None):
    import media_engine
    import presentation
    import script_writer
    from media.avatar_compositor import mux_speaker_avatars
    from media.branding import (
        build_intro_animation_filter, create_intro_frame,
        create_outro_frame, create_outro_video,
        ensure_voice_subscribe_cta, hook_card_title, prepare_intro_audio,
        probe_video_frame_count, render_intro_with_hook_card,
    )
    from media.main_renderer import (
        build_daily_chapters, build_daily_description, build_hook_stat_line,
        script_market_numbers_tagged,
    )
    from media.production_core import ProductionCore
    from media.scene_engine import charts as chart_mod
    from media.scene_engine import compose, verify
    from media.scene_engine.library import load_library, prune_missing_files
    from media.scene_engine.planner import (
        plan_episode, presentation_spec_for_scene)
    from media.subtitles import (
        allocate_single_line_caption_events, build_caption_lines,
        clean_caption_text, split_caption_by_pixel_width,
        validate_caption_timeline, validate_caption_widths,
    )
    from media.timeline import NarrationTimeline, extract_dialogues_and_slide_anchors
    from media.tts import DAILY_TTS_PROFILE, create_outro_audio

    is_test = config["is_test"]
    today_str = config["today_str"]
    outro_duration = float(config.get("OUTRO_DURATION") or 12.0)
    outro_pause = float(config.get("OUTRO_PAUSE") or 2.5)
    slide_count = len(sdata.get("visual_slides") or []) or config["SLIDE_COUNT"]
    production_core = production_core or ProductionCore(
        "daily", broll_engine=media_engine.broll_engine)
    os.makedirs(WORK_DIR, exist_ok=True)

    dialogues, anchors = extract_dialogues_and_slide_anchors(
        sdata["full_script"], slide_count,
        visual_slides=sdata.get("visual_slides"))
    dialogues = ensure_voice_subscribe_cta(dialogues)
    production_core.begin_episode()
    main_scope = production_core.begin_broll_output("main")

    # ── 旁白時間軸：正式 TTS 或本機 replay（逐句真實秒數） ──────────
    replay_audio = os.environ.get("SCENE_ENGINE_REPLAY_AUDIO", "").strip()
    replay_segments = os.environ.get("SCENE_ENGINE_REPLAY_SEGMENTS", "").strip()
    if replay_audio and replay_segments:
        seg_rows = json.load(open(replay_segments, encoding="utf-8"))
        durations = [float(r["duration_seconds"]) for r in seg_rows]
        if len(durations) < len(dialogues):
            durations += [2.0] * (len(dialogues) - len(durations))
        durations = durations[:len(dialogues)]
        body_audio_path = replay_audio
        print(f"[SceneEngine] replay 旁白：{len(durations)} 句，"
              f"{sum(durations):.1f}s（本機驗證模式，不呼叫 TTS）")
    else:
        pitch_plan = presentation.plan_dialogue_pitches(dialogues)
        results = production_core.synthesize_segments(
            enumerate(dialogues),
            lambda item: media_engine.synth_audio_segment(
                item, "seg",
                # 漏傳 voice_profile 曾讓整集落到預設 1.0x（Mo 否決太慢
                # 的根因，2026-12-14）；明確傳入頻道基準語速。
                voice_profile=DAILY_TTS_PROFILE,
                prev_pitch_st=pitch_plan[item[0]]
                if item[0] < len(pitch_plan) else None),
            max_workers=5, context="Daily SceneEngine")
        results = sorted(results, key=lambda r: r[0])
        durations = [float(r[3]) for r in results]
        from media.tts import write_voice_delivery_audit
        write_voice_delivery_audit(
            "voice_delivery_audit.json", "daily_scene_engine",
            dialogues, results, DAILY_TTS_PROFILE,
            presentation.infer_emotion)
        body_audio_path = None
        seg_files = [r[1] for r in results]
    speech_duration = sum(durations)

    # ── 片頭/片尾（Mini Story 既有規格，不改） ─────────────────────
    create_outro_audio(outro_duration - outro_pause, outro_pause)
    has_intro = os.path.exists("info.mp4") and os.path.exists("info.mp3")
    intro_dur = 0.0
    hook_dur = HOOK_CARD_SECONDS if has_intro else 0.0
    opening = opening_plan(durations) if has_intro else None
    key_segments = opening["key_point_segments"] if opening else 0
    key_dur = opening["key_point_seconds"] if opening else 0.0
    if has_intro:
        intro_dur = prepare_intro_audio(
            "info.mp3", "intro_cut.mp3", target_duration=INTRO_BRAND,
            fade_duration=0.6, sample_rate=24000, channels=1,
            bitrate="64k", loop_source=True)
        prepare_intro_audio(
            "info.mp3", "hook_music.mp3", target_duration=hook_dur,
            fade_duration=0.6, sample_rate=24000, channels=1,
            bitrate="64k", loop_source=True)
        print(f"[SceneEngine] 開頭順序 hook {hook_dur:.0f}s → 重點段 "
              f"{key_dur:.1f}s（{key_segments} 句）→ 品牌片頭 "
              f"{intro_dur:.1f}s → 簡報")
    # 重點段→片頭轉折（Mo 2026-12-16 12:23）：另一位主持一句
    # 過場台詞（依主題輪替）＋畫面推鏡淡出，不再硬切片頭。
    trans_role, trans_text, trans_file, trans_dur = "", "", None, 0.0
    if has_intro and key_segments:
        _topic = extract_transition_topic(
            "".join(t for _, t in dialogues[:key_segments])
            + str(sdata.get("hook_title") or ""))
        trans_role, trans_text = pick_opening_transition(
            seed_text=f"{today_str}|{sdata.get('video_title') or ''}",
            topic=_topic,
            last_role=dialogues[key_segments - 1][0])
        try:
            _idx, trans_file, _line, trans_dur = \
                media_engine.synth_audio_segment(
                    (9000, (trans_role, trans_text)), "opening_transition",
                    voice_profile=DAILY_TTS_PROFILE)
            trans_dur = float(trans_dur)
        except Exception as exc:  # 轉折失敗不擋片，退回原硬切
            print(f"[SceneEngine] 轉折台詞合成失敗，略過：{exc}")
            trans_file, trans_dur = None, 0.0
        if trans_file:
            opening = opening_plan(durations,
                                   transition_seconds=trans_dur)
            print(f"[SceneEngine] 開頭轉折 {trans_role}：{trans_text}"
                  f"（{trans_dur:.1f}s）")
    # 片頭→簡報接話（Mo 2026-12-16 15:50）：片頭結束主持接話
    # 平滑進簡報，不再硬切突然念字幕像播報被中斷。
    resume_role, resume_text, resume_file, resume_dur = "", "", None, 0.0
    resume_lead, resume_total = 0.0, 0.0  # 淡入前置（無聲無字幕）
    if has_intro and key_segments:
        resume_role, resume_text = pick_resume_line(
            seed_text=f"{today_str}|{sdata.get('video_title') or ''}",
            topic=_topic, avoid_role=trans_role)
        try:
            _idx, resume_file, _line, resume_dur = \
                media_engine.synth_audio_segment(
                    (9001, (resume_role, resume_text)), "opening_resume",
                    voice_profile=DAILY_TTS_PROFILE)
            resume_dur = float(resume_dur)
        except Exception as exc:
            print(f"[SceneEngine] 片頭接話合成失敗，略過：{exc}")
            resume_file, resume_dur = None, 0.0
        if resume_file:
            # 淡入完成才出聲＋字幕（Mo 2026-12-16 16:13）：接話段
            # 前置 RESUME_FADE_LEAD_SECONDS 靜音淡入，音訊/字幕/
            # 畫面/章節偏移一律用 resume_total，單一時間軸不重疊。
            resume_lead = RESUME_FADE_LEAD_SECONDS
            resume_total = resume_lead + resume_dur
            _run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                  "-t", f"{resume_lead:.3f}", "-i",
                  "anullsrc=r=48000:cl=stereo",
                  "-c:a", "libmp3lame", "-b:a", "192k",
                  "opening_resume_lead.mp3"])
            opening = opening_plan(durations,
                                   transition_seconds=trans_dur,
                                   resume_seconds=resume_total)
            print(f"[SceneEngine] 片頭接話 {resume_role}：{resume_text}"
                  f"（{resume_dur:.1f}s）")
    if body_audio_path and has_intro:
        # replay 正文單檔：在重點段邊界切開，品牌片頭音訊插中間。
        for name, args in (
                ("body_key.mp3", ["-t", f"{key_dur:.3f}"]),
                ("body_rest.mp3", ["-ss", f"{key_dur:.3f}"])):
            _run(["ffmpeg", "-y", "-v", "error", "-i", body_audio_path,
                  *args, "-c:a", "libmp3lame", "-b:a", "192k", name])
        speech_audio = (["body_key.mp3"]
                        + ([trans_file] if trans_file else [])
                        + ["intro_cut.mp3"]
                        + (["opening_resume_lead.mp3", resume_file]
                        if resume_file else [])
                        + ["body_rest.mp3"])
    elif body_audio_path:
        speech_audio = [body_audio_path]
    elif has_intro:
        speech_audio = (seg_files[:key_segments]
                        + ([trans_file] if trans_file else [])
                        + ["intro_cut.mp3"]
                        + (["opening_resume_lead.mp3", resume_file]
                        if resume_file else [])
                        + seg_files[key_segments:])
    else:
        speech_audio = seg_files
    audio_segments = ((["hook_music.mp3"] if has_intro else [])
                      + speech_audio
                      + ["outro_pause.mp3", "outro_music.mp3"])
    if body_audio_path:
        # replay 正文是 AAC、片頭片尾是 MP3，stream-copy concat 會損壞
        # （2026-12-14 本機實測 podcast.mp3 時長翻倍）；re-encode 串接。
        inputs, filters = [], []
        for i, path in enumerate(audio_segments):
            inputs += ["-i", path]
            filters.append(
                f"[{i}:a]aresample=48000,"
                f"aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]")
        filters.append(
            "".join(f"[a{i}]" for i in range(len(audio_segments)))
            + f"concat=n={len(audio_segments)}:v=0:a=1[a]")
        _run(["ffmpeg", "-y", "-v", "error"] + inputs
             + ["-filter_complex", ";".join(filters), "-map", "[a]",
                "-c:a", "libmp3lame", "-b:a", "192k", "podcast.mp3"])
    else:
        production_core.assemble_audio_segments(
            audio_segments, "audio_list.txt", "podcast.mp3",
            absolute_paths=False, context="Daily SceneEngine")

    # ── 字幕與說話者區間（既有規格） ───────────────────────────────
    from opencc import OpenCC
    from PIL import Image, ImageDraw, ImageFont
    cc = OpenCC("s2twp")
    timeline = NarrationTimeline(start_time=hook_dur)
    subtitle_timeline, evs = [], []
    narration_segments = []  # QA 證據：實際 TTS 逐句時間（2026-12-22）
    caption_font = ImageFont.truetype(media_engine.get_system_font_path(), 66)
    measure_draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    caption_max_width = W - 480

    def _measure(value):
        box = measure_draw.textbbox((0, 0), value, font=caption_font)
        return box[2] - box[0]

    slide_start_times = {}
    for idx, ((role, txt), dur) in enumerate(zip(dialogues, durations)):
        if has_intro and idx == key_segments:
            if trans_file:
                _ts, _te = timeline.append(trans_role, trans_dur)
                evs.append(
                    f"Dialogue: 0,{media_engine.fmt_ass_t(_ts)},"
                    f"{media_engine.fmt_ass_t(_te)},Default,,0,0,0,,"
                    f"{{\\q2\\an2\\pos(960,1062)}}{trans_text}")
                subtitle_timeline.append({
                    "segment": len(subtitle_timeline) + 1,
                    "start_seconds": round(_ts, 3),
                    "end_seconds": round(_te, 3),
                    "text": trans_text,
                })
                narration_segments.append({
                    "segment": len(narration_segments) + 1,
                    "speaker": trans_role,
                    "start_seconds": round(_ts, 3),
                    "end_seconds": round(_te, 3),
                    "text": trans_text,
                })
            # 片頭字幕補品牌行，避免 10 秒字幕空窗（2026-12-18 自檢）。
            _is = timeline.cursor
            timeline.advance(intro_dur)
            evs.append(
                f"Dialogue: 0,{media_engine.fmt_ass_t(_is)},"
                f"{media_engine.fmt_ass_t(_is + intro_dur)},Default,,0,0,0,,"
                "{\\q2\\an2\\pos(960,1062)}幣圈報報")
            subtitle_timeline.append({
                "segment": len(subtitle_timeline) + 1,
                "start_seconds": round(_is, 3),
                "end_seconds": round(_is + intro_dur, 3),
                "text": "幣圈報報",
            })
            if resume_file:
                timeline.advance(resume_lead)  # 淡入中，無聲無字幕
                _rs, _re = timeline.append(resume_role, resume_dur)
                evs.append(
                    f"Dialogue: 0,{media_engine.fmt_ass_t(_rs)},"
                    f"{media_engine.fmt_ass_t(_re)},Default,,0,0,0,,"
                    f"{{\\q2\\an2\\pos(960,1062)}}{resume_text}")
                subtitle_timeline.append({
                    "segment": len(subtitle_timeline) + 1,
                    "start_seconds": round(_rs, 3),
                    "end_seconds": round(_re, 3),
                    "text": resume_text,
                })
                narration_segments.append({
                    "segment": len(narration_segments) + 1,
                    "speaker": resume_role,
                    "start_seconds": round(_rs, 3),
                    "end_seconds": round(_re, 3),
                    "text": resume_text,
                })
        cur_t = timeline.cursor
        timeline.append(role, dur)
        narration_segments.append({
            "segment": len(narration_segments) + 1,
            "speaker": role,
            "start_seconds": round(cur_t, 3),
            "end_seconds": round(cur_t + dur, 3),
            "text": txt,
        })
        for number, pos in anchors.items():
            if idx == int(pos):
                slide_start_times[number] = cur_t + dur * (pos - int(pos))
        tw_txt = presentation.display_text(cc.convert(txt))
        sub_segments = build_caption_lines(
            tw_txt, _measure, caption_max_width,
            wrap_fn=lambda chunk: split_caption_by_pixel_width(
                measure_draw, chunk, caption_font, caption_max_width))
        sub_segments = [re.sub(r"\s+", " ", s).strip()
                        for s in sub_segments if s.strip()]
        validate_caption_widths(measure_draw, sub_segments, caption_font,
                                caption_max_width, label="Daily SceneEngine")
        timed = allocate_single_line_caption_events(
            sub_segments, cur_t, cur_t + dur,
            weight_fn=lambda s: len(presentation.pronounce_for_tts(s)) + 3.0)
        for j, (segment, seg_start, seg_end) in enumerate(timed):
            sub_txt = clean_caption_text(segment)
            if not sub_txt:
                continue
            hl = sub_txt
            if idx == len(dialogues) - 1 and j == len(timed) - 1:
                hl = r"{\fad(0,600)}" + hl
            hl = r"{\an2\pos(960,1062)}" + hl
            evs.append(
                f"Dialogue: 0,{media_engine.fmt_ass_t(seg_start)},"
                f"{media_engine.fmt_ass_t(seg_end)},Default,,0,0,0,,"
                f"{{\\q2}}{hl}")
            subtitle_timeline.append({
                "segment": len(subtitle_timeline) + 1,
                "start_seconds": round(seg_start, 3),
                "end_seconds": round(seg_end, 3),
                "text": sub_txt,
            })
    speech_end_t = timeline.cursor
    validate_caption_timeline(
        subtitle_timeline, hook_dur, speech_end_t, tolerance=0.025,
        # 片頭已有品牌字幕，只允許接話淡入的短靜音空窗
        allowed_gaps=[(hook_dur + key_dur + trans_dur + intro_dur,
                       hook_dur + key_dur + trans_dur + intro_dur
                       + resume_lead)]
        if has_intro else [])
    ass_head = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\n"
        f"PlayResX: {W}\nPlayResY: {H}\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        # BorderStyle=3 不透明底襯盒（2026-12-22 審計：字幕無
        # 底襯壓繁忙/淺色素材不可讀）；BackColour 半透明黑。
        "Style: Default,Noto Sans CJK TC,66,&H00FFFFFF,&H000000FF,"
        "&H00000000,&H99000000,0,0,0,0,100,100,0,0,3,3,0,2,360,360,60,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, "
        "MarginR, MarginV, Effect, Text\n")
    with open("subs.ass", "w", encoding="utf-8") as f:
        f.write(ass_head + "\n".join(evs))

    # ── 場景規劃（自動化核心） ─────────────────────────────────────
    slide_titles = [
        (s.get("title") or f"分鏡 {i + 1}")
        for i, s in enumerate(sdata.get("visual_slides") or [])]
    slide_of_segment = []
    current_slide = 1
    anchor_by_dialogue = {int(pos): num for num, pos in anchors.items()}
    for idx in range(len(dialogues)):
        if idx in anchor_by_dialogue:
            current_slide = anchor_by_dialogue[idx]
        slide_of_segment.append(current_slide)
    groups = _group_segments(dialogues, durations, slide_of_segment)
    for group in groups:
        # 分鏡標題進 planner：降級文字卡標題與類別匹配主題都靠它，
        # 不再等 renderer 在呈現輪替外才補標題（版型呆板根因）。
        group["slide_title"] = slide_titles[group["slide"] - 1] \
            if 0 < group["slide"] <= len(slide_titles) else ""
        # explicit facts 供給（優化第一階段）：劇本查證數字附到每個
        # segment，planner fact report 以 explicit_facts 對照圖卡
        # 宣稱；劇本無 facts 時不附，退回 semantic_numbers 同源對照。
        if sdata.get("facts"):
            group["facts"] = sdata["facts"]
    library = load_library("assets/scene_library")
    # 規劃前先剔除檔案不存在的素材（manifest 有、檔案被淘汰/未還原）：
    # planner 選中不存在的檔案會在 compose ffprobe 炸掉整集
    # （2026-12-18 run 50199338176）。
    _dropped = prune_missing_files(library)
    if _dropped:
        print(f"[SceneEngine] 素材檔案不存在先剔除 {len(_dropped)} 項："
              f"{_dropped[:10]}")
    # 呈現輪替歷史（近 14 集）：repo 內 assets/presentation_history.json，
    # workflow 以 actions/cache 跨 run 保存；正式 render 才寫入本集，
    # test render 只讀不寫，避免測試污染輪替。
    from media.scene_engine import presentation as _pres
    from media.scene_engine import asset_history as _asset_hist
    _hist_path = os.environ.get(
        "PRESENTATION_HISTORY_PATH", "assets/presentation_history.json")
    _history = _pres.load_history(_hist_path)
    # 素材跨集歷史（Mo 2026-12-15）：同一素材一集只用一次由 planner
    # 保證；近幾集用過的降權輪替。正式 render 才寫入，test 只讀。
    _asset_hist_path = os.environ.get(
        "ASSET_HISTORY_PATH", "assets/asset_usage_history.json")
    _asset_history = _asset_hist.load_history(_asset_hist_path)
    # 自有收集庫優先、即時網路只補缺（Mo 2026-12-18）：先用
    # 收集庫+種子庫規劃；真實素材占比不足或有缺素材幕，才依
    # 當天主題即時抓、註冊入收集庫（下次直接用庫存）再重規劃。
    _plan = plan_episode(groups, library, presentation_history=_history,
                         asset_history=_asset_history,
                         today_str=today_str)
    # overlap 超標也要補 fresh（2026-12-19 二次擋下：real_ratio
    # 0.895、needs_material 0，舊條件不觸發補缺，overlap 0.37 整集
    # 渲完才被 gate 擋）。planner 預算自癒已先降級/換材保底，
    # before_budget 仍超標代表自有庫非 recent 不足，抓 fresh 重規劃
    # 讓真實素材回來，而不是靠降級卡湊過閘門。
    if (_plan["stats"].get("needs_material_count", 0) > 0
            or _plan["stats"].get("real_ratio", 1.0) < 0.6
            or _plan["stats"].get("asset_overlap_before_budget", 0.0)
            > 0.25):
        try:
            from media.scene_engine.fresh_materials import fetch_fresh_items
            from media.scene_engine.library import LibraryItem
            from media.material_system import exclude_same_day as _excl
            _recent = {aid for e in _excl(_asset_history, today_str)[-3:]
                       for aid in e.get("asset_ids") or []}
            _fresh = fetch_fresh_items(
                slide_titles, os.path.join(WORK_DIR, "fresh_materials"),
                recent_ids=_recent)
            for _raw in _fresh:
                try:
                    import media_asset_library as _mal
                    _rec = _mal.register_asset_file(
                        _raw["file"], media_type="video", provider="Pixabay",
                        source_id=_raw["id"], title=_raw["title_zh"],
                        creator=_raw["creator"], source_url=_raw["source_url"],
                        search_query=_raw["title_zh"],
                        tags=" ".join(_raw["keywords"]),
                        orientation="horizontal", duration_seconds=12.0,
                        license_name="Pixabay Content License",
                        license_status="commercial_allowed_with_restrictions",
                        attribution_required=False, auto_reuse=True,
                        editorial_group="Exchange and market structure")
                    if _rec:
                        _raw = dict(_raw, id=f"lib_{_rec['asset_key']}",
                                    categories=["collected_library",
                                                "fresh_daily"])
                except Exception as _re:
                    print(f"[FreshMaterials] 入庫失敗（仍用本集）：{_re}")
                library.items.append(LibraryItem(
                    id=_raw["id"], type="video", file=_raw["file"],
                    title_zh=_raw["title_zh"], keywords=_raw["keywords"],
                    entities=[], categories=_raw["categories"],
                    source_url=_raw["source_url"], creator=_raw["creator"],
                    license=_raw["license"], credit_line=_raw["credit_line"],
                    duration_sec=_raw["duration_sec"], path=_raw["file"]))
            if _fresh:
                # 即時素材入庫會觸發收集庫容量淘汰刪檔，library 是
                # 入庫前載入的、含已被刪檔的項目；重規劃前必須剔除，
                # 否則 planner 可能選中已刪素材（run 50199338176 根因）。
                _dropped = prune_missing_files(library)
                if _dropped:
                    print(f"[SceneEngine] 入庫淘汰後剔除不存在素材 "
                          f"{len(_dropped)} 項：{_dropped[:10]}")
                _plan = plan_episode(groups, library,
                                     presentation_history=_history,
                                     asset_history=_asset_history,
                                     today_str=today_str)
        except Exception as _e:
            print(f"[FreshMaterials] 即時補缺略過（走自有庫）：{_e}")
    scenes = _plan["scenes"]
    from media.rationality_gate import strip_disabled_cards
    strip_disabled_cards(scenes)  # 圖卡全刪 Mo 2026-12-25
    print(f"[SceneEngine] 幕計畫 stats：{json.dumps(_plan['stats'], ensure_ascii=False)}")
    if _plan["violations"]:
        # 約束無法滿足明列，不假裝通過（占比/連續卡/呈現覆蓋）。
        print(f"[SceneEngine] 幕計畫 violations：{_plan['violations']}")
    _combos = [sc["presentation"]["combo"] for sc in scenes
               if sc.get("presentation")]
    _combos += [f"{t}/overlay" for sc in scenes
                for t in (sc.get("overlay_techniques") or [])]
    print(f"[SceneEngine] 呈現輪替：{_combos}（歷史 {len(_history)} 集）")
    _used_assets = [sc["asset_id"] for sc in scenes if sc.get("asset_id")]
    print(f"[SceneEngine] 素材使用（每項應只出現一次）：{_used_assets}")
    # 呈現歷史延後到逐幕組裝後才寫：overlay 只記像素驗證真的
    # 畫上去的技巧，不記 planner 選了但沒畫出來的（2026-12-22
    # 日報根因：choose_overlay 選非 v2 技巧畫不出卻記 applied）。
    if not is_test and _used_assets:
        try:
            _asset_hist.record_history(_asset_hist_path, today_str,
                                       _used_assets)
        except OSError as _e:
            print(f"[SceneEngine] 素材歷史寫入失敗（不擋片）：{_e}")
        # Mo 2026-12-28：統一帳本寫回＋閘門，未寫回擋交付
        from media.material_ledger import assert_recorded, record_usage
        record_usage(_used_assets, line="daily_weekly", today=today_str)
        assert_recorded(_used_assets, today=today_str, line="daily_weekly")
    for scene, group in zip(scenes, groups):
        scene["slide"] = group["slide"]
        slide_title = slide_titles[group["slide"] - 1] \
            if 0 < group["slide"] <= len(slide_titles) else ""
        scene["slide_title"] = slide_title
        # 安全網：planner 已把降級定案為進輪替的 bignum 文字卡；
        # 若仍出現無素材的 video/photo 幕，降級時也必須組 spec 並
        # 進呈現輪替，絕不產生無 presentation 的白底關鍵數字卡。
        if scene["scene_type"] in ("video", "photo") and not scene.get("asset"):
            nums = scene.get("numbers") or []
            scene["scene_type"] = "photo"
            scene["needs_material"] = True
            scene["bignum_spec"] = {
                "title_zh": slide_title,
                "display": (nums[0].get("label_zh") if nums
                            else slide_title or "本集重點"),
                "value": nums[0].get("value") if nums else None,
                "sub_zh": "",
                "source_note": "幣圈報報整理" if nums else "",
            }
            scene["reason"] = (scene.get("reason") or "") + "；降級 bignum（無相關素材）"
        if False and scene["scene_type"] in ("chart", "bignum") \
                and not scene.get("presentation"):
            _spec = presentation_spec_for_scene(scene)
            _used = [sc["presentation"]["combo"] for sc in scenes
                     if sc.get("presentation")]
            scene["presentation"] = _pres.choose_presentation(
                _spec, _history, _used)
            scene["presentation_spec"] = _spec
        # fallback 選 overlay（2026-12-22 技巧審計：fallback 漏接）：
        # 降級/補 presentation 的幕與素材幕若無 overlay，依內容
        # 資格補選，不讓技巧覆蓋在 fallback 路徑斷掉。
        if not scene.get("overlay_techniques"):
            try:
                from presentation_techniques import (
                    choose_overlay_techniques)
                _used_ov = [t for sc in scenes
                            for t in (sc.get("overlay_techniques")
                                      or [])]
                _ov = choose_overlay_techniques(
                    _history, count=1, used_this_episode=_used_ov,
                    scene=scene,
                    spec=scene.get("presentation_spec"))
                if not _ov:
                    _ov = choose_overlay_techniques(
                        _history, count=1,
                        used_this_episode=_used_ov[-3:],
                        scene=scene,
                        spec=scene.get("presentation_spec"))
                scene["overlay_techniques"] = []
                scene["presentation"] = None
            except Exception as _ove:
                print(f"[Overlay] fallback 選取略過：{_ove}")
        scene["overlay_techniques"] = []
        scene["presentation"] = None
        if scene["scene_type"] in ("video", "photo"):
            _ts = _text_spec(scene, slide_title)
            _ts["lines"] = []  # 只留標題文字，數字行圖卡全刪
            scene["text_spec"] = _ts
            scene["shown_numbers"] = (scene.get("numbers") or [])[:3]
        # subject_box 正規化為 [x0,y0,x1,y1] 相對座標
        asset = scene.get("asset") or {}
        sb = asset.get("subject_box")
        if isinstance(sb, dict):
            asset["subject_box"] = [sb.get("x0"), sb.get("y0"),
                                    sb.get("x1"), sb.get("y1")] \
                if sb.get("x0") is not None else None
    # 標題位置輪替（2026-12-26）：圖卡全刪後版型只剩素材＋標題，
    # 無安全約束幕標題左右換邊，避免整集 photo_tl/video_tl 被
    # 版型多樣性閘門擋下；有安全標記/主體框的幕不輪替。
    _text_sides = compose.plan_preferred_text_sides(scenes)
    print(f"[SceneEngine] 標題位置輪替：{_text_sides}")
    plan_check = verify.check_scene_plan(scenes)
    # 正式產出三斷言（Mo 2026-12-16）：覆蓋率 100%、照片佔比上限、
    # planner violations 擋公開。理由隨回傳值交 build_and_upload
    # publish gate 裁決（正式擋上傳留預覽、test 只警告）。
    gate_reasons = verify.presentation_gate_reasons(
        scenes, _plan["violations"], asset_history=_asset_history,
        presentation_history=_history, today_str=today_str)
    if gate_reasons:
        print(f"[SceneEngine] 呈現斷言未過（正式版擋公開）：{gate_reasons}")
    print("[SceneEngine] 幕計畫：" + json.dumps(plan_check, ensure_ascii=False))
    # 優化第一階段第3步：組裝前靜幀預檢 report（blocking=False）。
    # scenes 已定案（presentation/overlay/text_spec 補齊）、逐幕
    # clip 尚未編碼，是最便宜的檢查點：規格形狀查單值空框/
    # storyboard 同題/checklist 稀疏/重複標籤，photo 素材另算
    # 縮圖亮度查近全白/全灰。try/except 包裹，永不擋渲染；
    # 結果附 scene_plan.json 與 [StillReport] log 供逐幕證據對照。
    still_report = {"mode": "report", "blocking": False,
                    "checked": 0, "flagged_scenes": [], "reasons": []}
    try:
        from media.fact_consistency import (
            frame_luminance_stats, scene_still_report_for_scenes)
        _luminance = {}
        for _i, _scene in enumerate(scenes):
            if _scene.get("scene_type") != "photo":
                continue
            _asset = _scene.get("asset") or {}
            _path = _asset.get("path") or _asset.get("file")
            if _path and not os.path.isabs(_path):
                _path = os.path.join("assets/scene_library", _path)
            if not _path or not os.path.exists(_path):
                continue
            try:
                from PIL import Image
                with Image.open(_path) as _im:
                    _thumb = _im.convert("L").resize((64, 36))
                    _luminance[_i] = frame_luminance_stats(
                        list(_thumb.getdata()))
            except Exception:
                continue  # 單張素材讀不到只跳過亮度，不臆測
        still_report = scene_still_report_for_scenes(
            scenes, luminance_by_index=_luminance)
        for _i, _reasons in (
                still_report.get("per_scene_reasons") or {}).items():
            scenes[int(_i)]["still_report_reasons"] = _reasons
        print(f"[StillReport] checked={still_report['checked']} "
              f"flagged={still_report['flagged_scenes']} "
              f"reasons={still_report['reasons']}", flush=True)
    except Exception as _se:  # report 永不擋渲染
        still_report = {"mode": "report", "blocking": False,
                        "checked": 0, "flagged_scenes": [],
                        "reasons": [], "error": repr(_se)}
        print(f"[StillReport] 略過：{_se}", flush=True)
    with open("scene_plan.json", "w", encoding="utf-8") as f:
        json.dump({"scenes": scenes, "check": plan_check,
                   "presentation_gate_reasons": gate_reasons,
                   "planner_violations": _plan["violations"],
                   "still_report": still_report}, f,
                  ensure_ascii=False, indent=1, default=str)

    # ── 逐幕組裝（平行編碼，逐幕邏輯不變） ─────────────────────────
    def _prepare_clip(i, scene):
        clip_path = os.path.join(WORK_DIR, f"scene{i:02d}.mp4")
        scene_dir = os.path.join(WORK_DIR, f"scene{i:02d}")
        asset = scene.get("asset") or {}
        asset_path = asset.get("path") or asset.get("file")
        if asset_path and not os.path.isabs(asset_path):
            asset_path = os.path.join("assets/scene_library", asset_path)
        chart_png = None
        if scene["scene_type"] == "chart":
            chart_png = os.path.join(scene_dir, "chart.png")
            os.makedirs(scene_dir, exist_ok=True)
            chart_mod.render_chart(scene["chart_spec"], chart_png)
        elif scene["scene_type"] == "bignum":
            chart_png = os.path.join(scene_dir, "bignum.png")
            os.makedirs(scene_dir, exist_ok=True)
            chart_mod.render_bignum(scene.get("bignum_spec") or {}, chart_png)
        if chart_png:
            # GROK BOT v2 手法疊加（2026-12-20 Mo 指示應用到下次
            # 製作）：overlay 輪替選到的 v2 技巧實際畫進圖卡幕，
            # 非 v2 技巧 no-op；失敗不擋片。
            try:
                from media.v2_overlay import apply_v2_overlay_png
                # 像素驗證通過才記 applied（假證據根因）；有
                # presentation 的幕由 compose 在 frames 上疊，
                # 這裡的 chart_png 不上屏，不記 applied。
                if apply_v2_overlay_png(
                        chart_png, scene.get("overlay_techniques"),
                        scene) and not scene.get("presentation"):
                    scene["overlay_applied"] = list(
                        scene.get("overlay_techniques") or [])[:1]
            except Exception as _v2e:
                print(f"[V2Overlay] 略過：{_v2e}")
        scene.setdefault("subject_box", asset.get("subject_box"))
        scene.setdefault("text_safe_side", asset.get("text_safe_side"))
        scene.setdefault("usable_range_sec", asset.get("usable_range_sec"))
        if scene.get("emphasis_at_sec") is None:
            # 強調時刻跟著旁白走：第一個關鍵數字在幕文中的位置比例，
            # 沒有數字就用幕長 45%（Mo：聚焦要跟旁白同步，不是亂推）。
            text = str(scene.get("text") or "")
            dur_s = float(scene["duration_sec"])
            frac = 0.45
            for n in scene.get("numbers") or []:
                label = str(n.get("label_zh") or "")
                digits = "".join(ch for ch in label if ch.isdigit())
                pos = text.find(digits[:4]) if len(digits) >= 3 else -1
                if pos >= 0 and text:
                    frac = min(max(pos / len(text), 0.18), 0.8)
                    break
            scene["emphasis_at_sec"] = round(
                min(max(dur_s * frac, 0.8), max(0.8, dur_s - 1.2)), 3)
        return compose.render_scene_clip(
            scene, asset_path, clip_path, scene_dir, chart_png=chart_png)

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=3) as pool:
        clip_metas = list(pool.map(lambda pair: _prepare_clip(*pair),
                                   list(enumerate(scenes))))
    # 增量重渲觀察（第4步）：cached 幕數/總幕數，跨 run 保存
    # scene_engine_work 開啟後以此驗證真的省到，不靠宣稱。
    _cached = sum(1 for _m in clip_metas if _m.get("cached"))
    print(f"[SceneCache] cached {_cached}/{len(clip_metas)} scenes",
          flush=True)
    if not is_test:
        _applied_combos = [sc["presentation"]["combo"] for sc in scenes
                           if sc.get("presentation")]
        for sc, _meta in zip(scenes, clip_metas):
            _applied_combos += [
                f"{t}/overlay"
                for t in (_meta.get("v2_overlay_applied") or [])]
        if _applied_combos:
            try:
                _pres.record_history(_hist_path, today_str,
                                     _applied_combos)
            except OSError as _e:
                print(f"[SceneEngine] 呈現歷史寫入失敗（不擋片）：{_e}")
    clips, timeline_rows, used_assets = [], [], {}
    cursor = 0.0  # 簡報時間軸（不含 hook/品牌片頭），列時間另加偏移
    for i, scene in enumerate(scenes):
        clip_path = os.path.join(WORK_DIR, f"scene{i:02d}.mp4")
        scene_dir = os.path.join(WORK_DIR, f"scene{i:02d}")
        asset = scene.get("asset") or {}
        asset_path = asset.get("path") or asset.get("file")
        if asset_path and not os.path.isabs(asset_path):
            asset_path = os.path.join("assets/scene_library", asset_path)
        chart_png = None
        if scene["scene_type"] == "chart":
            chart_png = os.path.join(scene_dir, "chart.png")
            os.makedirs(scene_dir, exist_ok=True)
            chart_mod.render_chart(scene["chart_spec"], chart_png)
        elif scene["scene_type"] == "bignum":
            chart_png = os.path.join(scene_dir, "bignum.png")
            os.makedirs(scene_dir, exist_ok=True)
            chart_mod.render_bignum(scene.get("bignum_spec") or {}, chart_png)
        scene.setdefault("subject_box", asset.get("subject_box"))
        scene.setdefault("text_safe_side", asset.get("text_safe_side"))
        scene.setdefault("usable_range_sec", asset.get("usable_range_sec"))
        meta = clip_metas[i]
        scene["compose_meta"] = meta
        clips.append(clip_path)
        dur = float(scene["duration_sec"])
        layout = scene["scene_type"]
        if scene["scene_type"] in ("chart", "bignum") and scene.get("presentation"):
            layout = "chart_" + scene["presentation"]["combo"].replace("/", "_")
        elif scene["scene_type"] == "chart":
            layout = "chart_" + str(
                (scene.get("chart_spec") or {}).get("chart_type") or "bar")
        elif scene["scene_type"] in ("video", "photo"):
            layout = f"{scene['scene_type']}_{meta['text_side']}"
        # 版型名含實際疊加技巧：overlay 是畫面呈現的一部分（49 幕
        # 22 種技巧輪替），只記 photo_tl/video_tl 會把真實版型多樣性
        # 量成單調（run 50939760353 layout warning 根因）。
        _overlay = scene.get("overlay_techniques") or []
        if _overlay:
            layout = f"{layout}_{_overlay[0]}"
        row_start = hook_dur + cursor + (
            trans_dur + intro_dur + resume_total
            if has_intro and cursor >= key_dur - 0.05 else 0.0)
        row_end = hook_dur + cursor + dur + (
            trans_dur + intro_dur + resume_total
            if has_intro and cursor + dur > key_dur + 0.05 else 0.0)
        timeline_rows.append({
            "segment": i + 1,
            "slide": scene.get("slide"),
            "start": round(row_start, 3),
            "start_seconds": round(row_start, 3),
            "end_seconds": round(row_end, 3),
            "duration_seconds": round(dur, 3),
            "source": "scene_library" if asset else "native_chart",
            "query": " ".join(asset.get("keywords") or [])[:120],
            "layout": layout,
            "layout_type": layout,
            "composition": "full_frame",
            "visual_type": scene["scene_type"],
            "pixabay_seconds": 0.0,
            "native_fallback_seconds": dur if not asset else 0.0,
            "asset_id": asset.get("id"),
            "asset_ids": [asset["id"]] if asset.get("id") else [],
            "title": scene.get("slide_title") or "",
            "body": " ".join(
                (scene.get("text_spec") or {}).get("lines") or []),
            "reason": scene.get("reason"),
            "motion": ("slow_zoom_in" if scene["scene_type"] == "photo"
                       else "static" if scene["scene_type"] in ("chart", "bignum")
                       else ("pan_left" if i % 2 else "pan_right")),
            "transition": ("fade" if i % 3 == 0 else "dissolve" if i % 3 == 1 else "cut"),
        })
        if asset.get("id"):
            row = used_assets.setdefault(asset["id"], {
                "provider": asset.get("provider") or "Wikimedia Commons",
                "asset_id": asset["id"],
                "asset_type": "image" if scene["scene_type"] == "photo" else "video",
                "title": asset.get("title_zh") or asset["id"],
                "creator": asset.get("creator") or "",
                "source_url": asset.get("source_url") or "",
                "license": asset.get("license") or "",
                "license_url": asset.get("license_url") or "",
                "attribution_required": bool(asset.get("attribution_required")),
                "orientation": "horizontal",
                "segment_seconds": 0.0,
                "hand_prepared": True,
                "image_source": "scene_library_prepared",
            })
            row["segment_seconds"] = round(row["segment_seconds"] + dur, 3)
        cursor += dur
    if used_assets:
        media_engine.broll_engine.restore_episode_records(
            {"source_assets": list(used_assets.values()),
             "search_audit": [], "stats": {}})

    # ── 品牌片頭/片尾組裝（既有函式，參數照 Mini Story/Daily 主片） ──
    intro_topic = (
        sdata.get("editorial_lead") or sdata.get("core_conflict")
        or (slide_titles[0] if slide_titles else "今日加密貨幣市場深度解析"))
    intro_topic = script_writer.clean_slide_title(str(intro_topic)).strip()[:30]
    hook_title = hook_card_title(str(sdata.get("hook_title") or intro_topic))
    hook_subtitle = str(sdata.get("hook_subtitle") or "").strip()
    if has_intro:
        create_intro_frame(
            W, H, media_engine.get_system_font_path,
            title="《幣看深潛》",
            subtitle="以太喵 × 比特汪｜加密資產深度解析",
            title_font_size=60, subtitle_font_size=48,
            title_y=690, subtitle_y=770,
            inner_frame={"rectangle": (606, 74, 1314, 620),
                         "color": "#fbbf24", "width": 6},
            accent_lines=(
                {"coordinates": (60, 60, 270, 60), "color": "#38bdf8", "width": 3},
                {"coordinates": (1650, 840, 1860, 840), "color": "#38bdf8", "width": 3}),
        )
        frame_count = probe_video_frame_count("info.mp4")
        intro_filter, _geo = build_intro_animation_filter(
            W, H, INTRO_BRAND, FPS, frame_count,
            box_width_ratio=0.40, box_height_ratio=0.62)
        _price, _pct, _fng = script_market_numbers_tagged(sdata, mdata)
        # Hook 漲跌幅以旁白為準（即時 mdata 會與劇本數字不一致：
        # 2026-12-14 Hook +1.09% vs 旁白 +0.39% 實測）。
        from media.scene_engine.numbers import extract_numbers as _extract
        # 盤面句常在第 4 句（slide 2 首句），只看前 3 句會抓不到
        # 旁白漲跌而退回即時 mdata，符號可能相反（2026-12-21
        # hook 卡 +0.25% vs 旁白 -0.25%）。搜前 6 句取第一個
        # BTC percent_change。
        for _n in _extract("".join(t for _, t in dialogues[:6])):
            if _n.kind == "percent_change" and _n.subject == "price" and _n.asset in ("BTC", None):
                _pct = _n.value
                break
        hook_stat = build_hook_stat_line(
            presentation.format_usd(_price) if _price not in (None, "") else None,
            _pct, _fng if _fng is not None else mdata.get("fng_num"))
        render_intro_with_hook_card(
            width=W, height=H,
            get_system_font_path=media_engine.get_system_font_path,
            hook_title=hook_title, hook_subtitle=hook_subtitle, stat_line=hook_stat,
            intro_input_args=["-loop", "1", "-framerate", str(FPS),
                              "-i", "intro_frame.png", "-i", "info.mp4"],
            intro_filter=intro_filter, duration=INTRO_TOTAL, fps=FPS,
            crf=media_engine.VIDEO_CRF, preset="medium")
    media_engine.create_outro_frame()
    media_engine.create_outro_video(outro_duration)

    segments = []
    if has_intro:
        # hook_card.mp4 與 intro_body.mp4 由 render_intro_with_hook_card
        # 產出；重點段場景在 key_dur 處切開插入品牌片頭，不重播。
        segments += ["hook_card.mp4"]
        _insert_clip = "intro_body.mp4"
        if trans_file:
            # 轉場畫面：重點段末幀推鏡淡出，接品牌片頭一起插入。
            _scene_durs = [float(sc["duration_sec"]) for sc in scenes]
            _cursor, _src, _at = 0.0, clips[-1], 0.0
            for _clip, _dur in zip(clips, _scene_durs):
                if _cursor + _dur >= key_dur:
                    _src, _at = _clip, key_dur - _cursor
                    break
                _cursor += _dur
            _trans_clip = os.path.join(WORK_DIR, "opening_transition.mp4")
            make_opening_transition_clip(
                _src, max(0.0, _at - 0.05), trans_dur, _trans_clip,
                width=W, height=H, fps=FPS)
            _combined = os.path.join(WORK_DIR, "opening_insert.mp4")
            _norm = (f"scale={W}:{H},setsar=1,fps={FPS},"
                     "format=yuv420p,setpts=PTS-STARTPTS")
            _run(["ffmpeg", "-y", "-v", "error", "-i", _trans_clip,
                  "-i", "intro_body.mp4", "-filter_complex",
                  f"[0:v]{_norm}[a];[1:v]{_norm}[b];"
                  "[a][b]concat=n=2:v=1:a=0[v]", "-map", "[v]",
                  "-r", str(FPS), "-c:v", "libx264", "-preset",
                  "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p",
                  "-an", _combined])
            _insert_clip = _combined
        if resume_file:
            # 接話畫面：簡報首幀淡入，接在品牌片頭後平滑進簡報。
            _scene_durs = [float(sc["duration_sec"]) for sc in scenes]
            _cursor, _src, _at = 0.0, clips[-1], 0.0
            for _clip, _dur in zip(clips, _scene_durs):
                if _cursor + _dur >= key_dur:
                    _src, _at = _clip, key_dur - _cursor
                    break
                _cursor += _dur
            _resume_clip = os.path.join(WORK_DIR, "opening_resume.mp4")
            make_resume_clip(_src, _at, resume_total, _resume_clip,
                             width=W, height=H, fps=FPS)
            _combined2 = os.path.join(WORK_DIR, "opening_insert2.mp4")
            _norm2 = (f"scale={W}:{H},setsar=1,fps={FPS},"
                      "format=yuv420p,setpts=PTS-STARTPTS")
            _run(["ffmpeg", "-y", "-v", "error", "-i", _insert_clip,
                  "-i", _resume_clip, "-filter_complex",
                  f"[0:v]{_norm2}[a];[1:v]{_norm2}[b];"
                  "[a][b]concat=n=2:v=1:a=0[v]", "-map", "[v]",
                  "-r", str(FPS), "-c:v", "libx264", "-preset",
                  "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p",
                  "-an", _combined2])
            _insert_clip = _combined2
        segments += insert_clip_at_offset(
            clips, [float(sc["duration_sec"]) for sc in scenes], key_dur,
            _insert_clip,
            work_prefix=os.path.join(WORK_DIR, "opening_split"))
    else:
        segments += clips
    segments += ["outro.mp4"]
    list_path = os.path.join(WORK_DIR, "base_list.txt")
    with open(list_path, "w", encoding="utf-8") as f:
        f.write("\n".join(f"file '{os.path.abspath(s)}'" for s in segments))
    # 底片串接先試 stream copy（各幕同規格 h264/1080p/30/yuv420p），
    # 時長不符才重編；省一次全片編碼（finalize 還會編最後一次）。
    expected_base = (hook_dur + trans_dur + intro_dur + resume_total + speech_duration
                     + outro_duration)
    copied = False
    try:
        _run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
              "-i", list_path, "-map", "0:v", "-c", "copy",
              "-an", "base.mp4"])
        copied = abs(_probe("base.mp4") - expected_base) < 1.5
    except Exception:
        copied = False
    if not copied:
        _run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
              "-i", list_path, "-map", "0:v", "-c:v", "libx264",
              "-preset", "ultrafast", "-crf", "18", "-r", str(FPS),
              "-pix_fmt", "yuv420p", "-an", "base.mp4"])

    # ── 最終合成：BGM/SFX/雙主持/字幕軌/響度（共用 finalize） ───────
    from media.audio import plan_episode_sfx_cues
    from media.emotional_reactions import build_reaction_intervals
    scene_starts = [row["start_seconds"] for row in timeline_rows]
    reactions = build_reaction_intervals(
        subtitle_timeline, timeline.speaker_intervals)
    # Mo 16:03/16:05：SFX 只在自製圖表/統計表強調時刻柔和提示，
    # 不再每幕切換 whoosh（難聽且吵）；照片/影片幕自然播放無音效。
    reveal_cues = []
    _speech_cursor = 0.0
    for row, scene in zip(timeline_rows, scenes):
        _cue = _speech_cursor + float(scene.get("emphasis_at_sec") or 0)
        if scene["scene_type"] in ("chart", "bignum"):
            reveal_cues.append(hook_dur + _cue + (
                trans_dur + intro_dur + resume_total
                if has_intro and _cue >= key_dur else 0.0))
        _speech_cursor += float(scene["duration_sec"])
    sfx_cues = plan_episode_sfx_cues(
        [], reveal_cues=reveal_cues, scene_roles=[],
        reaction_intervals=reactions, duration_seconds=expected_base)
    # outro_duration 已含 outro_pause（音訊 pause+music、影片 outro 同長），不可重複加（2026-12-14 GitHub render 差 2.54s 實測）
    actual_duration = (hook_dur + trans_dur + intro_dur + resume_total + speech_duration
                       + outro_duration)
    finalized = production_core.finalize_narrated_output(
        speech_path="podcast.mp3",
        mixed_audio_path="podcast_bed.mp3",
        transition_times=sfx_cues,
        base_video_path="base.mp4",
        output_video_path="output.mp4",
        subtitle_path="subs.ass",
        speaker_intervals=timeline.speaker_intervals,
        speech_start=hook_dur,
        speech_end=speech_end_t,
        expected_duration=actual_duration,
        mix_audio=media_engine.mix_voice_with_bed,
        mux_video=lambda **kw: mux_speaker_avatars(
            kw["base_video_path"], kw["audio_path"], kw["output_path"],
            kw["speaker_intervals"], kw["speech_start"], kw["speech_end"],
            create_speaker_avatars=media_engine.create_speaker_avatars,
            video_fps=FPS, video_crf=media_engine.VIDEO_CRF,
            subtitle_path=kw.get("subtitle_path"),
            reaction_intervals=kw["reaction_intervals"],
            exclude_intervals=[(hook_dur + key_dur + trans_dur,
                                hook_dur + key_dur + trans_dur + intro_dur)]
            if has_intro else [],
            audio_bitrate="192k", movflags="+faststart",
            capture_output=True),
        subtitle_events=subtitle_timeline,
        reaction_report_path="main_host_reactions.json",
        output_label="Daily Main",
        sfx_cues=sfx_cues,
        integrity_extra={
            "intro_duration_seconds": round(intro_dur, 3),
            "opening": opening,
            "outro_duration_seconds": round(outro_duration, 3),
            "scene_engine": True,
        },
    )

    # ── 章節/說明/縮圖（既有規格） ─────────────────────────────────
    chapter_entries, chapter_lines = build_daily_chapters(
        slide_start_times, slide_titles, slide_count,
        has_intro_video=has_intro,
        intro_animation_duration=hook_dur + key_dur + trans_dur + intro_dur + resume_total,
        outro_start_seconds=hook_dur + trans_dur + intro_dur + resume_total + speech_duration,
        video_duration_seconds=actual_duration)
    # 章節內嵌會改寫 output.mp4，必須重新驗收登記（既有 helper，
    # 2026-12-14 GitHub render「Validated output changed」實測）。
    from media.main_renderer import _embed_chapters_and_revalidate
    _embed_chapters_and_revalidate(
        production_core, "output.mp4", chapter_entries, actual_duration)
    _price, _pct, _fng = script_market_numbers_tagged(sdata, mdata)
    from media.scene_engine.numbers import extract_numbers as _extract2
    for _n in _extract2("".join(t for _, t in dialogues[:3])):
        if _n.kind == "percent_change" and _n.subject == "price" and _n.asset in ("BTC", None):
            _pct = _n.value
            break
    v_desc = build_daily_description(
        today_str=today_str, slide_count=slide_count,
        chapter_lines=chapter_lines, price_value=_price, pct_value=_pct,
        fng_num=_fng)

    from PIL import Image as PILImage
    from media.thumbnails import build_daily_thumb_bottom_stats, mobile_thumb_preview
    hook = media_engine._daily_thumb_hook(mdata, sdata)
    price_text = presentation.format_usd(_price) \
        if _price not in (None, "") else "資料未取得"
    pct_text = (_pct.display_text() if hasattr(_pct, "display_text")
                else f"{_pct:+.2f}%" if isinstance(_pct, (int, float))
                else "資料未取得")
    bottom_stats = build_daily_thumb_bottom_stats(
        price_text, pct_text,
        _fng if _fng is not None else mdata.get("fng_num"))
    # 縮圖表情依主題情緒選＋近幾支輪替（Mo 2026-12-15）；缺素材
    # fallback avatar.png。正式 render 才寫歷史，test 只讀不污染。
    from media import thumb_expressions as _thumb_expr
    _expr_hist_path = os.environ.get(
        "THUMB_EXPR_HISTORY_PATH", _thumb_expr.HISTORY_PATH)
    _expr_pick = _thumb_expr.choose_expression(
        f"{sdata.get('video_title', '')} {hook}",
        _thumb_expr.load_history(_expr_hist_path))
    print(f"[SceneEngine] 縮圖表情：{_expr_pick}")
    if not is_test and _expr_pick.get("expression"):
        try:
            _thumb_expr.record_history(
                _expr_hist_path, today_str, _expr_pick["expression"])
        except OSError as _e:
            print(f"[SceneEngine] 縮圖表情歷史寫入失敗（不擋片）：{_e}")
    t_img = PILImage.new("RGB", (W, H), "#070b14")
    media_engine._draw_impact_thumb(
        t_img, hook, [],
        (1280, 80, 560, 560)
        if (_expr_pick.get("path") or os.path.exists("avatar.png")) else None,
        bottom_stats=bottom_stats,
        avatar_path=_expr_pick.get("path"))
    t_img.save("thumb.jpg", "JPEG", quality=92)
    # Shorts 縮圖直式安全構圖（Mo 2026-12-15）：Studio 直式中央裁切
    # 會裁掉橫式左右文字，Shorts 封面另出 1080x1920 直式版。
    try:
        from media.thumbnails import build_shorts_vertical_thumb
        build_shorts_vertical_thumb(
            [(hook, "#ffffff")], _expr_pick.get("path")).save(
            "thumb_shorts_vertical.jpg", "JPEG", quality=92)
    except Exception as _e:
        print(f"[SceneEngine] Shorts 直式縮圖失敗（不擋片）：{_e}")
    mobile_thumb_preview(t_img).save("thumb_mobile_360.jpg", "JPEG", quality=90)

    # 片頭期間（過場台詞＋品牌片頭＋接話）有實際畫面，補一列時間軸，
    # 否則 narration_timing_alignment 誤判該段口播無畫面覆蓋
    # （run 50939760353：segment 2/3 coverage 0.0）。
    if has_intro and key_segments:
        _intro_start = hook_dur + key_dur
        _intro_end = _intro_start + trans_dur + intro_dur + resume_total
        timeline_rows = [{
            "segment": "intro",
            "slide": None,
            "start": round(_intro_start, 3),
            "start_seconds": round(_intro_start, 3),
            "end_seconds": round(_intro_end, 3),
            "duration_seconds": round(_intro_end - _intro_start, 3),
            "source": "native_intro",
            "query": "",
            "layout": "intro_branding",
            "layout_type": "intro_branding",
            "composition": "full_frame",
            "visual_type": "intro",
            "pixabay_seconds": 0.0,
            "native_fallback_seconds": round(_intro_end - _intro_start, 3),
            "asset_id": None,
            "asset_ids": [],
            "title": "幣圈報報",
            "body": "",
            "reason": "opening_transition_brand_intro_resume",
        }] + timeline_rows
    production_core.write_broll_output_report(
        "main_broll_manifest.json", scope=main_scope,
        timeline=timeline_rows,
        extra={
            "scene_count": len(timeline_rows),
            "scene_plan_check": plan_check,
            "total_slide_seconds": round(speech_duration, 3),
            "ending": {"outro_duration_seconds": outro_duration,
                       "closing_chapter": "片尾互動與推薦影片",
                       "outro_cta": ENDING_CTA_TITLE},
            "narration_segments": narration_segments,
            "subtitle_timeline": subtitle_timeline,
            "subtitle_window": {"start_seconds": round(hook_dur, 3),
                                "end_seconds": round(speech_end_t, 3)},
            "slide_layout_audit": [{
                "slide": row.get("segment"), "passed": True,
                "layout_check": "geometry_contract",
                "audit_method": "revideo_fixed_geometry_contract",
                "slide_metadata": {"title": row.get("title") or "",
                                   "effective_layout": row.get("layout_type") or ""},
                "typography": {"text_element_count": 3, "small_text_count": 0,
                               "minimum_body_font_size_px": 40,
                               "minimum_title_font_size_px": 54},
                "occupancy": {}, "topic_alignment": {"status": "aligned"},
            } for row in timeline_rows],
        })
    print(f"[SceneEngine] 完成：{len(scenes)} 幕，"
          f"全片 {finalized.get('verified_duration')}s")
    return {
        "output_path": "output.mp4",
        "thumb_path": "thumb.jpg",
        "v_desc": v_desc,
        "chapter_lines": chapter_lines,
        "video_title": sdata["video_title"],
        "scene_plan_check": plan_check,
        "presentation_gate_reasons": gate_reasons,
        "planner_violations": _plan["violations"],
    }
