"""Shorts 直式短影音的旁白、字幕、B-roll 與成片合成。"""

import math
import base64
from media.avatar_compositor import _scale_ass_font_sizes
import html
import io
import json
import os
import re
import subprocess
import tempfile
import time

from media.audio import ensure_sfx_bank, mix_voice_with_bed
from media.ffmpeg_utils import verify_media_output
from media.branding import create_short_outro_video, normalize_short_audio_for_concat
from media.timeline import NarrationTimeline
from media.subtitles import allocate_single_line_caption_events, build_caption_lines, clean_caption_text, validate_caption_timeline, validate_caption_widths
from media.production_core import ProductionCore
from media.tts import DAILY_TTS_PROFILE
from media.short_output import finalize_short_output
from media.browser_capture import BrowserVideoCapture
from media.storyboard import normalize_scene
from media.short_strategy import (
    SHORT_DURATION_GATE_MARKER, SHORT_MAX_NARRATION_CHARS,
    SHORT_MAX_NARRATION_SECONDS, SHORT_MAX_TOTAL_SECONDS,
    SHORT_TARGET_CHARS, build_short_beats, ensure_short_channel_stance,
    estimate_short_narration_seconds, extract_conflict_number,
    short_script_char_count, short_script_within_budget,
    shorten_short_beat_text, short_topic_headline,
)
from media.shorts_layout import SHORTS_SUBTITLE_BASELINE_RATIO, shorts_subtitle_baseline_y, wrap_short_display_lines


_SHORT_PANEL_TOPICS = (
    ("BTC 24H", "btc_pct", r"比特幣|比特币|Bitcoin|\bBTC\b"),
    ("ETH 24H", "eth_pct", r"以太幣|以太坊|Ethereum|\bETH\b"),
)


def short_technique_series(topic_text, mdata, fng_num=None,
                           existing_text=""):
    """引流 Shorts 技巧面板數據（元素分類：動態生成須與題材相關）。

    只收題材文字真的提到的指標（BTC/ETH/恐懼貪婪），且顯示數字
    已在既有 stat/beats 出現者剔除，避免同集重複數字。回傳 series，
    不足 2 項時呼叫端不顯示面板（不硬湊無關數據）。"""
    topic = str(topic_text or "")
    existing = str(existing_text or "")

    def _already_shown(display):
        # 以完整顯示字串或其數字本體比對（邊界避免 25 誤中 250）。
        core = display.lstrip("+-").rstrip("%")
        for token in {display, core}:
            if token and re.search(
                    r"(?<![\d.])" + re.escape(token) + r"(?![\d])",
                    existing):
                return True
        return False

    series = []
    for label, key, pattern in _SHORT_PANEL_TOPICS:
        if not re.search(pattern, topic, re.I):
            continue
        try:
            value = float(mdata[key])
        except (KeyError, TypeError, ValueError):
            continue
        display = f"{value:+.2f}%"
        if _already_shown(display):
            continue
        series.append({"label": label, "value": value,
                       "display": display})
    if fng_num is not None and re.search(
            r"恐懼|恐慌|貪婪|情緒|fear|greed", topic, re.I):
        display = str(fng_num)
        if not _already_shown(display):
            series.append({"label": "恐懼貪婪", "value": float(fng_num),
                           "display": display})
    return series


def crop_broll_to_vertical(source_path, *, width=1080, height=1920):
    """把橫式 B-roll 中央裁切為直式（9:16），供 Shorts 當全螢幕背景。

    直式 Pixabay 取不到時用（2026-12-13：測試模式 Shorts 全片無 B-roll，
    只剩靜態深色底）。中央裁切保留畫面主體；輸出為 1080x1920 無聲 mp4。
    失敗回 None，呼叫端再退回原生動態背景。
    """
    if not source_path or not os.path.isfile(source_path):
        return None
    output_path = os.path.join(
        tempfile.gettempdir(), f"short_broll_vertical_{os.getpid()}.mp4"
    )
    command = [
        "ffmpeg", "-y", "-i", str(source_path),
        "-vf", f"crop=ih*9/16:ih,scale={int(width)}:{int(height)}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", output_path,
    ]
    try:
        subprocess.run(
            command, check=True, capture_output=True, text=True, timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as error:
        print(f"[Shorts B-Roll] 橫式裁切直式失敗：{error}")
        return None
    if not os.path.isfile(output_path) or os.path.getsize(output_path) <= 0:
        return None
    return output_path


def _build_short_speaker_timeline(short_segments, short_dialogues):
    """依共用旁白時鐘建立 Shorts 雙主持人狀態時間軸。"""
    narration_timeline = NarrationTimeline()
    timeline = []
    for segment in short_segments:
        dialogue_index = int(segment[0])
        duration = max(0.0, float(segment[3]))
        role = short_dialogues[dialogue_index][0]
        speaker = "cat" if role in ("女", "F") else "dog"
        label = "以太喵" if speaker == "cat" else "比特汪"
        if duration > 0:
            start, end = narration_timeline.append(role, duration)
            timeline.append({
                "start": round(start, 3),
                "end": round(end, 3),
                "speaker": speaker,
                "label": label,
            })
    return timeline


_SHORTS_CTA = "完整證據與反方分析，請看今天的正片。"

# 品牌片尾長度（第七輪，run 49162120923）：舊值 3.0 秒讓口播結束後
# CTA 卡靜止約 3.05 秒無口播，測試模式更佔全片近三分之一。1.8 秒足夠
# 讀完「完整分析看主片／追蹤訂閱」兩行，也讓結尾音樂塌陷段同步縮短。
SHORT_OUTRO_DURATION_SECONDS = 1.8
# 片尾卡實際文案（media/branding.create_short_outro_video 繪製的兩行）。
SHORT_OUTRO_CTA_TEXT = "完整分析看主片｜追蹤訂閱《幣看深潛》"


def _short_visual_timeline_entry(*, duration_seconds, broll_path, query, title,
                                 slide_text, motion):
    """Shorts 視覺時間軸單場景紀錄（QA 證據，第七輪）。

    asset_ids／transition／layout_type 是實際渲染事實：背景素材檔名
    （無 B-roll 時為原生淺底舞台）、beat 卡淡入轉場（CSS opacity
    transition）、short_news 版型。補上後 visual_asset_diversity 與
    visual_effect_coverage 不再是 not_checked；需要多場景才能評分的
    維度（版型多樣性、素材來源比例）維持誠實 not_checked，不拆假場景。
    """
    return {
        "segment": 1,
        "start": 0.0,
        "end": round(float(duration_seconds), 3),
        "duration_seconds": round(float(duration_seconds), 3),
        "orientation": "vertical",
        "source": "Pixabay" if broll_path else "native_fallback",
        "asset_ids": [
            os.path.basename(str(broll_path)) if broll_path
            else "native_light_stage"
        ],
        "query": query,
        "title": title,
        "slide_text": slide_text,
        "visual_type": "broll",
        "layout_type": "short_news",
        "motion": motion,
        "transition": "fade",
    }


def _short_manifest_extra(*, outro_path, outro_duration, subtitle_timeline,
                          narration_segments, narration_duration, frame_height):
    """Shorts manifest extra 證據（第七輪：接上 ending_cta 檢查）。

    extra.ending 是 production_quality_audit.check_ending_cta 的證據來源
    （主片早已提供、Shorts 一直缺，9/18 not_checked 含此項）。文案與
    片尾卡實際繪製文字一致，不是宣稱。
    """
    return {
        "brand_outro": {
            "path": outro_path,
            "duration_seconds": float(outro_duration),
            "music": True,
        },
        "ending": {
            "outro_duration_seconds": float(outro_duration),
            "closing_chapter": "品牌片尾",
            "outro_cta": SHORT_OUTRO_CTA_TEXT,
        },
        "subtitle_timeline": subtitle_timeline,
        "narration_segments": narration_segments,
        "subtitle_window": {
            "start_seconds": 0.0,
            "end_seconds": round(float(narration_duration), 3),
        },
        "subtitle_safe_area": {
            "baseline_y": shorts_subtitle_baseline_y(frame_height),
            "baseline_ratio": SHORTS_SUBTITLE_BASELINE_RATIO,
        },
    }


def _build_reuse_short_script(headline, core_conflict, target_chars):
    """Build the reuse-path (cached-headline) Shorts script within a char budget.

    Test mode targets ~45 chars / 15s speech; formal mode ≤185 chars /
    ≤40s narration so the finished Short stays ≤45s incl. outro.
    The full version (headline hook + conflict excerpt + CTA) is used when it
    fits; otherwise fall back to the condensed version (headline hook + CTA
    only) so the TTS duration stays under the limit without cutting speech.
    """
    full = (
        f"男：{headline}，這是本集最值得追查的核心問題。\n"
        f"女：{core_conflict[:70]}。{_SHORTS_CTA}"
    )
    if len(full) <= target_chars:
        return full
    return f"男：{headline}\n女：{_SHORTS_CTA}"


def _synthesize_short_segments(production_core, short_dialogues, synth_audio_segment, presentation):
    """Shorts 旁白合成：跨對話音高夾限＋動量煞車（第五輪）。

    先依對話順序算好每句的起始音高狀態，平行合成時每句帶入自己的起始
    狀態；不帶種子時每句對話的夾限都從 None 重置，對話邊界跳變可達整個
    情緒表跨度 3.5st（主片在第四輪已修，Shorts 這裡一直沒傳）。與
    media/main_renderer.py 的主片路徑相同（plan → 每句帶種子）。
    """
    short_pitch_plan = presentation.plan_dialogue_pitches(short_dialogues)
    return production_core.synthesize_segments(
        enumerate(short_dialogues),
        lambda item: synth_audio_segment(
            item, "short_seg", voice_profile=DAILY_TTS_PROFILE,
            prev_pitch_st=short_pitch_plan[item[0]] if item[0] < len(short_pitch_plan) else None,
        ),
        max_workers=5,
        context="Daily Shorts",
    )


def render_short_video(sdata, mdata, config, *, dependencies):
    Image = dependencies["Image"]
    ImageDraw = dependencies["ImageDraw"]
    ImageFont = dependencies["ImageFont"]
    get_system_font_path = dependencies["get_system_font_path"]
    split_caption_by_pixel_width = dependencies["split_caption_by_pixel_width"]
    OpenCC = dependencies["OpenCC"]
    ThreadPoolExecutor = dependencies["ThreadPoolExecutor"]
    sync_playwright = dependencies["sync_playwright"]
    SHORT_VIDEO_WIDTH = dependencies["SHORT_VIDEO_WIDTH"]
    SHORT_VIDEO_HEIGHT = dependencies["SHORT_VIDEO_HEIGHT"]
    SHORT_DESIGN_WIDTH = dependencies["SHORT_DESIGN_WIDTH"]
    SHORT_DESIGN_HEIGHT = dependencies["SHORT_DESIGN_HEIGHT"]
    SHORT_OUTPUT_SCALE = dependencies["SHORT_OUTPUT_SCALE"]
    VIDEO_FPS = dependencies["VIDEO_FPS"]
    VIDEO_CRF = dependencies["VIDEO_CRF"]
    broll_engine = dependencies["broll_engine"]
    production_core = dependencies.get("production_core") or ProductionCore(
        "daily", broll_engine=broll_engine
    )
    fmt_ass_t = dependencies["fmt_ass_t"]
    highlight_key_numbers = dependencies["highlight_key_numbers"]
    keyword_pattern = dependencies["keyword_pattern"]
    presentation = dependencies["presentation"]
    script_writer = dependencies["script_writer"]
    short_subtitle_visual_width = dependencies["short_subtitle_visual_width"]
    split_short_subtitle_text = dependencies["split_short_subtitle_text"]
    synth_audio_segment = dependencies["synth_audio_segment"]
    create_speaker_avatars = dependencies["create_speaker_avatars"]
    is_test = config["is_test"]
    today_str = config["today_str"]
    short_target_chars = 45 if is_test else SHORT_TARGET_CHARS
    # 旁白硬上限：正式 ≤40s（+1.8s 片尾 ≤45s 成片）；測試 ≤15s。
    short_duration_limit = 15.0 if is_test else SHORT_MAX_NARRATION_SECONDS

    # Shorts 主題與標題共用 short_topic_headline（見 media/short_strategy）：
    # editorial_lead → core_conflict → 第一張投影片標題。run 49131675876
    # 的文不對題就是口播取前者、標題取後者；改成同一來源後標題與口播
    # 結構上同一主題（選項 b：標題跟口播走）。
    # 標題不硬切殘字（2026-12-19 第一幀文字被截）：句讀處斷句縮短。
    headline_for_short = shorten_short_beat_text(
        short_topic_headline(sdata, script_writer.clean_slide_title)
        or "今日市場焦點", max_chars=24)
    today_fng = mdata.get("today_fng")
    fng_num = mdata.get("fng_num")
    slide_news_items = sdata.get("slide_news") or []
    short_summary = next(
        (str(item).strip() for item in slide_news_items if item and str(item).strip()),
        "本集依核心主軸與已提供數據進行分析，不自行補入未證實事件。",
    )
    short_core_conflict = str(
        sdata.get("core_conflict") or sdata.get("editorial_lead") or short_summary
    ).strip()
    short_news = (
        f"資料抓取時間：{mdata['data_fetched_at']}\n"
        f"核心主題：{headline_for_short}\n"
        f"核心矛盾：{short_core_conflict}\n"
        f"補充證據：{short_summary}\n"
        f"BTC：{presentation.format_usd(mdata['cur_p'])}，24H {'+' if mdata['btc_pct'] >= 0 else ''}{mdata['btc_pct']:.2f}%，"
        f"100日均線 {presentation.format_usd(mdata['ma100d'])}，200日均線 {presentation.format_usd(mdata['ma200d'])}，RSI {mdata['btc_rsi']}\n"
        f"ETH：{presentation.format_usd(mdata['spot_prices']['ETH'])}，24H {'+' if mdata['eth_pct'] >= 0 else ''}{mdata['eth_pct']:.2f}%，"
        f"RSI {mdata['eth_rsi']}\n"
        + (
            f"恐慌與貪婪指數：{today_fng['value']}（{today_fng['value_classification']}）"
            if today_fng else ""
        )
    )

    channel_guidance, _ = script_writer.sample_host_catchphrases()
    bitcoin_topic = bool(re.search(r"比特幣|比特币|Bitcoin|\bBTC\b", f"{headline_for_short} {short_core_conflict}", re.I))
    short_prompt = f"""你是【幣看深潛】短影音編劇，請使用下方當日頭條與市場數據，寫一段約{short_target_chars}字的繁體中文雙人快節奏短影音逐字稿。
【資料依循最高優先級】只能依據下列本次資料及抓取時間，不可使用預訓練記憶補入價格、事件日期或新聞；缺少的指標直接略過，不猜測或編造。
【頻道立場與主持人角色】{channel_guidance}
若本支短片核心主題是比特幣，需自然表達頻道支持比特幣長期發展與長期持有的觀點；不保證價格、報酬或特定時間創新高。以太喵負責拆解證據與限制，比特汪負責提出觀眾疑問與長期信念，兩人不可只輪流朗讀。
資料：
{short_news}

規格：
1. 正式模式總長約170字、絕對不得超過185字（口播約37至40秒，加上品牌片尾後整支不超過45秒，這是硬上限）。測試模式總長約45字，控制在15秒內。
2. 這是整集的重點摘要，要說成一段順的微型故事，不可把長片某一段原句照搬下來。
3. 第一位主持人在開頭3秒內用反直覺問題或數據落差當鉤子。
4. 全片只聚焦 1 個最值得觀眾理解的核心事件或數據矛盾；BTC／ETH 報價、均線、RSI 或恐慌指數只有在直接解釋這個核心問題時才可使用，不得為了每日例行格式全部塞入。
5. 口播要形成完整微型敘事：先提出具體問題，再用本次資料中的證據解釋，最後指出一個實際影響或仍待驗證的關鍵。
6. 最後約6秒、大約25個字，固定引導觀眾去看今天的正片，要清楚說出「正片」或「完整版」，答案不要講完、留好奇缺口。不得宣稱主片有固定片長，不得誇大、製造假危機或承諾價格方向。
7. 以「男：」與「女：」自然交替，至少各說一次；只輸出逐字稿，不要標題、註解或 Markdown。"""

    def _finalize_short_script(script):
        if not is_test:
            script = ensure_short_channel_stance(script, bitcoin_topic)
        return script

    if script_writer.reuse_script_enabled():
        raw_short_script = _finalize_short_script(_build_reuse_short_script(
            headline_for_short, short_core_conflict,
            SHORT_MAX_NARRATION_CHARS if not is_test else short_target_chars,
        ))
        print("[REUSE_SCRIPT] Shorts 使用快取頭條，不呼叫 Gemini。")
    else:
        raw_short_script = _finalize_short_script(
            script_writer.call_gemini(short_prompt))
        # 稿長硬上限（2026-12-19 三跑超時）：生成後量測預估時長，
        # 超標自動縮稿重生成（最多 2 次）；縮稿只刪冗句、不改數字事實。
        shrink_attempts = 0
        while (not is_test and not short_script_within_budget(raw_short_script)
               and shrink_attempts < 2):
            shrink_attempts += 1
            print(
                f"[Shorts Duration Gate] 稿長 {short_script_char_count(raw_short_script)} 字"
                f"／預估 {estimate_short_narration_seconds(raw_short_script):.1f}s 超標"
                f"（≤{SHORT_MAX_NARRATION_CHARS} 字／≤{SHORT_MAX_NARRATION_SECONDS:g}s），"
                f"第 {shrink_attempts} 次縮稿重生成。")
            shrink_prompt = (
                "把下面這段雙人短影音逐字稿縮短到總長 160 字以內"
                "（含主持人標記外的口播字數），保留：開頭衝突數字鉤子、"
                "核心證據一句、結尾引導看正片一句（答案不講完）。"
                "數字與事實一字不改、不新增任何數字或事件；"
                "「男：」「女：」交替、兩人都要說話；只輸出逐字稿。\n\n"
                + raw_short_script)
            raw_short_script = _finalize_short_script(
                script_writer.call_gemini(shrink_prompt))
    if not is_test:
        print(
            f"[Shorts Duration Gate] 稿長 {short_script_char_count(raw_short_script)} 字"
            f"／預估旁白 {estimate_short_narration_seconds(raw_short_script):.1f}s"
            f"（上限 {SHORT_MAX_NARRATION_CHARS} 字／{SHORT_MAX_NARRATION_SECONDS:g}s，"
            f"成片上限 {SHORT_MAX_TOTAL_SECONDS:g}s）。")
        if not short_script_within_budget(raw_short_script):
            raise RuntimeError(
                f"{SHORT_DURATION_GATE_MARKER}: 縮稿後仍 "
                f"{short_script_char_count(raw_short_script)} 字／預估 "
                f"{estimate_short_narration_seconds(raw_short_script):.1f}s，"
                f"超過 ≤{SHORT_MAX_TOTAL_SECONDS:g}s 成片上限，"
                "不上傳 Shorts（主片照常公開）。")
    cc = OpenCC("s2twp")
    short_dialogues = []
    for line in raw_short_script.splitlines():
        match = re.match(r"^(男|女)[：:]\s*(.+)", line.strip())
        if match:
            short_dialogues.append(
                (match.group(1), cc.convert(match.group(2).strip()))
            )
    if not short_dialogues or {role for role, _ in short_dialogues} != {"男", "女"}:
        raise RuntimeError("Gemini did not return valid dialogue for both short-video hosts.")

    short_segments = _synthesize_short_segments(
        production_core, short_dialogues, synth_audio_segment, presentation
    )
    invalid_short_segments = [
        (int(segment[0]), float(segment[3])) for segment in short_segments
        if not math.isfinite(float(segment[3])) or float(segment[3]) <= 0
    ]
    if invalid_short_segments:
        raise RuntimeError(
            f"Daily Shorts TTS 產生無效音檔長度，拒絕建立不同步時間軸：{invalid_short_segments}"
        )
    short_audio_duration = sum(float(segment[3]) for segment in short_segments)
    print(
        f"[Daily Shorts TTS Sync] Google speaking_rate={DAILY_TTS_PROFILE['speaking_rate']:.2f}x｜"
        f"逐句實測口播={short_audio_duration:.3f}s｜"
        "字幕、主持人動畫與重點畫面使用實際音檔秒數。"
    )
    if short_audio_duration <= 0 or short_audio_duration > short_duration_limit:
        # 渲染前時長閘門：實測旁白超標就不渲染/不上傳 Shorts，
        # 主片照常公開（build_and_upload 依 marker 放行主片）。
        raise RuntimeError(
            f"{SHORT_DURATION_GATE_MARKER}: 實測旁白 "
            f"{short_audio_duration:.2f}s 超過 {short_duration_limit:g}s 上限"
            f"（成片上限 {SHORT_MAX_TOTAL_SECONDS:g}s），不上傳 Shorts，"
            "主片照常公開；不剪斷口播硬塞。")

    def _concat_short_audio(manifest_path, output_path):
        # Preserve the Daily Shorts lossless PCM path; MP3 stream-copy can
        # carry encoder delay/padding across segment boundaries.
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "concat", "-safe", "0",
                "-i", manifest_path, "-vn", "-ar", "48000", "-ac", "2",
                "-c:a", "pcm_s16le", output_path,
            ],
            check=True,
        )

    production_core.assemble_audio_segments(
        [filename for _, filename, _, _ in short_segments],
        "short_audio_list.txt",
        "short_audio.wav",
        absolute_paths=False,
        concat=_concat_short_audio,
        context="Daily Shorts",
    )
    concatenated_audio_duration = float(subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", "short_audio.wav",
        ]
    ).decode().strip())
    estimated_audio_duration = short_audio_duration
    if abs(concatenated_audio_duration - estimated_audio_duration) > 0.35:
        raise RuntimeError(
            "Shorts audio timeline mismatch: "
            f"segments={estimated_audio_duration:.3f}s, "
            f"concatenated WAV={concatenated_audio_duration:.3f}s. "
            "Refusing to render potentially truncated narration/subtitles."
        )
    short_audio_duration = concatenated_audio_duration

    short_ass_header = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\n"
        f"PlayResX: {SHORT_VIDEO_WIDTH}\nPlayResY: {SHORT_VIDEO_HEIGHT}\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Noto Sans CJK TC,68,&H0000D7FF,&H000000FF,&H00101010,"
        "&HAA000000,1,0,0,0,100,100,0,0,1,4,2,2,100,100,90,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
    )
    short_caption_font = ImageFont.truetype(get_system_font_path(), 60)
    short_caption_measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    short_caption_max_width = SHORT_VIDEO_WIDTH - 440
    short_subtitle_events = []
    short_subtitle_timeline = []
    narration_segments = []
    subtitle_time = 0.0
    for dialogue_index, _, spoken_text, segment_duration in short_segments:
        narration_segments.append({
            "segment": int(dialogue_index) + 1,
            "speaker": short_dialogues[int(dialogue_index)][0],
            "start_seconds": round(subtitle_time, 3),
            "end_seconds": round(subtitle_time + segment_duration, 3),
            "text": spoken_text,
        })
        raw_spoken = re.sub(r"[{}\\]", "", str(spoken_text or ""))

        def _measure_short_caption(value):
            box = short_caption_measure.textbbox((0, 0), value, font=short_caption_font)
            # 量測字體可能非 CJK 字體，低估中文實際寬度約 1.5 倍，
            # 字幕左右被裁切（2026-12-24 引流 Shorts 實測）；加安全係數。
            return (box[2] - box[0]) * 1.55

        subtitle_chunks = build_caption_lines(
            raw_spoken,
            _measure_short_caption,
            short_caption_max_width,
            # wrap 路徑用原始量測寬，須同步除以安全係數，否則
            # 長子句仍整行溢出裁切（2026-12-24 Shorts 二度實測）。
            wrap_fn=lambda chunk: split_caption_by_pixel_width(
                short_caption_measure, chunk, short_caption_font,
                short_caption_max_width / 1.55,
            ),
        )
        caption_width_audit = validate_caption_widths(
            short_caption_measure, subtitle_chunks, short_caption_font,
            short_caption_max_width, label="Daily Shorts",
        )
        timed_chunks = allocate_single_line_caption_events(
            subtitle_chunks,
            subtitle_time,
            subtitle_time + segment_duration,
            weight_fn=short_caption_font.getlength,
        )
        for index, (chunk, segment_time, subtitle_end) in enumerate(timed_chunks):
            # 每日 Shorts 字幕維持一致配色，移除不完整的局部關鍵字變色提醒。
            subtitle_y = shorts_subtitle_baseline_y(SHORT_VIDEO_HEIGHT)
            rendered_line = (
                rf"{{\an2\q2\pos({SHORT_VIDEO_WIDTH // 2},{subtitle_y})}}"
                + chunk
            )
            short_subtitle_events.append(
                f"Dialogue: 0,{fmt_ass_t(segment_time)},{fmt_ass_t(subtitle_end)},"
                f"Default,,0,0,0,,{rendered_line}"
            )
            short_subtitle_timeline.append({
                "segment": len(short_subtitle_timeline) + 1,
                "start_seconds": round(segment_time, 3),
                "end_seconds": round(subtitle_end, 3),
                "text": chunk,
            })
            segment_time = subtitle_end
        subtitle_time += segment_duration
    short_subtitle_check = validate_caption_timeline(
        short_subtitle_timeline, 0.0, short_audio_duration, tolerance=0.025
    )
    if abs(subtitle_time - short_audio_duration) > 0.025:
        raise RuntimeError(
            "Daily Shorts TTS Sync：逐句字幕時鐘與合併後音檔長度不一致："
            f"subtitles={subtitle_time:.3f}s，audio={short_audio_duration:.3f}s。"
        )
    print(
        f"[Daily Shorts TTS Sync] 字幕完整性已驗證："
        f"{short_subtitle_check['start_seconds']:.3f}s–"
        f"{short_subtitle_check['end_seconds']:.3f}s｜"
        f"{short_subtitle_check['event_count']} 個非空字幕事件。"
    )
    with open("subs_short.ass", "w", encoding="utf-8") as subtitle_file:
        subtitle_file.write(short_ass_header + "\n".join(short_subtitle_events))

    speaker_timeline = _build_short_speaker_timeline(short_segments, short_dialogues)
    speaker_timeline_json = json.dumps(speaker_timeline, ensure_ascii=False)
    short_speaker_intervals = {"F": [], "M": []}
    for interval in speaker_timeline:
        speaker_code = "F" if interval["speaker"] == "cat" else "M"
        short_speaker_intervals[speaker_code].append((interval["start"], interval["end"]))
    short_reaction_events = []
    reaction_cursor = 0.0
    for segment in short_segments:
        segment_duration = max(0.0, float(segment[3]))
        short_reaction_events.append({
            "start_seconds": reaction_cursor,
            "end_seconds": reaction_cursor + segment_duration,
            "text": str(segment[2] or ""),
        })
        reaction_cursor += segment_duration
    short_reactions = production_core.schedule_reactions(
        short_reaction_events,
        short_speaker_intervals,
        "daily_short_host_reactions.json",
        report_pipeline="daily_short",
    )
    cat_nod_smug_json = json.dumps(
        short_reactions.get("cat_nod_smug", []), ensure_ascii=False
    )
    host_assets = create_speaker_avatars({
        "cat": "cat_vtober.mp4" if os.path.exists("cat_vtober.mp4") else None,
        "dog": "dor_vtober.mp4" if os.path.exists("dor_vtober.mp4") else None,
    })

    def host_image_data(path):
        with Image.open(path) as avatar:
            buffer = io.BytesIO()
            avatar.convert("RGBA").resize((132, 132), Image.LANCZOS).save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode("ascii")

    avatar_markup = (
        f'<img class="avatar cat" alt="以太喵" src="data:image/png;base64,{host_image_data(host_assets["cat_idle"])}">'
        f'<img class="avatar dog" alt="比特汪" src="data:image/png;base64,{host_image_data(host_assets["dog_idle"])}">'
    )
    if short_reactions.get("cat_nod_smug") and os.path.isfile("cat_think_nod_smug_ez.mp4"):
        with open("cat_think_nod_smug_ez.mp4", "rb") as handle:
            nod_smug_data = base64.b64encode(handle.read()).decode("ascii")
        avatar_markup += (
            '<video class="avatar cat cat-nod-smug" muted playsinline preload="auto" loop '
            f'src="data:video/mp4;base64,{nod_smug_data}"></video>'
        )

    short_highlight_state = {"remaining": 4}
    _slide_ctx = "。".join(
        str(d.get("slide_title") or "") for d in (sdata.get("slide_news_details") or [])
        if isinstance(d, dict) and d.get("slide_title"))
    short_beats = build_short_beats(
        headline_for_short, short_core_conflict,
        _slide_ctx or short_summary,
        "想看完整推演，請看今天的正片，順手訂閱",
        total_duration=short_audio_duration,
        cta_seconds=6.0,
    )

    def _beat_markup(text):
        cleaned = script_writer.clean_slide_text(text)
        # 4 行預算、完整呈現不截斷（卡片高度已預留，見 .points）。
        parts = wrap_short_display_lines(cleaned, 9, max_lines=4) or [cleaned]
        return "<br>".join(
            highlight_key_numbers(part, short_highlight_state) for part in parts
        )

    short_highlights = [_beat_markup(item["text"]) for item in short_beats]
    headline_markup = "<br>".join(
        html.escape(line)
        for line in (wrap_short_display_lines(headline_for_short, 11, max_lines=3) or [headline_for_short])
    )
    # 第一幀大衝突數字（2026-12-19 新規則）：從標題/核心矛盾/口播取
    # 已查證數字大字呈現；取不到就不顯示，絕不編造。
    # 領題數字來源優先：投影片標題（含 561萬顆BTC暴露）放最前，
    # 不讓口播次要數字搶第一幀（2026-12-23）。
    _slide_titles = " ".join(
        str(d.get("slide_title") or "")
        for d in (sdata.get("slide_news_details") or [])
        if isinstance(d, dict))
    conflict_number = extract_conflict_number(
        _slide_titles, headline_for_short, short_core_conflict,
        short_summary,
        " ".join(text for _, text in short_dialogues))
    conflict_number_markup = (
        f'<div class="price conflict-number">{html.escape(conflict_number)}</div>'
        if conflict_number else "")
    print(f"[Shorts] 第一幀衝突數字：{conflict_number or '（無，略過）'}")
    highlights_markup = "".join(
        f'<li class="short-beat" data-beat="{html.escape(item["role"])}" '
        f'data-start="{item["start_seconds"]:.3f}" data-end="{item["end_seconds"]:.3f}">'
        f'<span class="beat-index">{index:02d}</span><span class="beat-copy">{highlight}</span></li>'
        for index, (item, highlight) in enumerate(zip(short_beats, short_highlights), 1)
    )
    # 技巧庫接通（Mo 2026-12-16）：Shorts 數據面板用 34 種技巧直式
    # 子集逐幀揭示，但只在與題材相關時出現（元素分類：動態生成
    # 不得無條件塞 BTC/ETH/恐懼貪婪），且不與既有 stat/beats
    # 重複數字；相關數據不足 2 項不顯示，失敗只略過面板不擋片。
    technique_markup = ""
    # 直式版型變體輪替（Mo 2026-12-18）：依內容性質選版型，
    # 寫入 stage class 實際影響面板位置，並記入歷史避開近集。
    try:
        from media.shorts_layout import choose_shorts_layout
        from media.material_system import load_line_history
        _kind = ("data" if any(c.isdigit() for c in headline_for_short)
                 else "story" if any(w in headline_for_short for w in
                      ("故事", "人生", "日常", "經歷", "回憶"))
                 else "news")
        shorts_layout_variant = choose_shorts_layout(
            _kind, history=load_line_history("shorts"))
    except Exception:
        shorts_layout_variant = "data_card_bottom"
    print(f"[Shorts] 直式版型：{shorts_layout_variant}")
    try:
        from media.presentation_capability import (
            choose_for_line, technique_frames_html)
        _topic_text = " ".join([
            headline_for_short, short_core_conflict, short_summary,
            " ".join(str(b.get("text") or "") for b in short_beats)])
        _existing_text = " ".join([
            " ".join(str(b.get("text") or "") for b in short_beats),
            str(today_fng["value"]) if today_fng else ""])
        _series = short_technique_series(
            _topic_text, mdata, fng_num, _existing_text)
        # 圖卡意義閘門（Mo 2026-12-18）：無意義標籤的數字不上卡。
        from media.meaning_gate import is_meaningless_label
        _series = [s for s in _series
                   if not is_meaningless_label(s.get("label"))]
        if len(_series) >= 2:
            _spec = {"title_zh": headline_for_short, "series": _series,
                     "source_note": "幣圈報報整理"}
            _pick = choose_for_line("shorts", _spec)
            _spec["overlay_techniques"] = _pick.get(
                "overlay_techniques") or []
            technique_markup = technique_frames_html(
                _spec, _pick["chart_type"], size=(760, 428),
                layout=_pick["layout"],
                css_class="technique-frames short-technique")
            print(f"[Shorts] 簡報技巧：{_pick['combo']}"
                  f"（題材相關 {[s['label'] for s in _series]}）")
        else:
            print("[Shorts] 技巧面板略過：題材相關數據不足 2 項")
    except Exception as _tech_err:
        print(f"[Shorts] 技巧面板略過：{_tech_err}")
    fear_stat = ""
    if today_fng:
        fear_value = html.escape(str(today_fng["value"]))
        fear_classification = html.escape(str(today_fng["value_classification"]))
        fear_stat = (
            f'<div class="stat"><strong>{fear_value}</strong>'
            f"<small>恐懼貪婪・{fear_classification}</small></div>"
        )

    short_broll_scope = production_core.begin_broll_output("short")

    # Shorts 9:16 全面優先使用直式實景動態底片。
    short_broll_query = presentation.assign_broll_query({
        "title": headline_for_short,
        "body": short_core_conflict + " " + short_summary,
        "layout": "short_news",
    })
    short_scene = normalize_scene(
        {"visual_type": "broll", "visual_query": short_broll_query,
         "motion": "slow_zoom_in"},
        1, fallback_query=short_broll_query,
    )
    short_broll_query = short_scene["visual_query"]
    short_broll_path = production_core.resolve_scene_asset(
        short_broll_query, short_audio_duration,
        orientation=broll_engine.VERTICAL, clip_seconds=4.0, max_clips=12,
        context="Daily Shorts", motion=short_scene["motion"],
        cache_success=False,
    )
    if not short_broll_path:
        # 直式取不到時，改取橫式 B-roll 再中央裁切為直式（9:16），絕不能只剩
        # 靜態深色底（2026-12-13：測試模式 Shorts 全片無 B-roll）。橫式優先
        # 用主片同一集已下載的素材（library／cache），不再多查一次 Pixabay。
        horizontal_path = production_core.resolve_scene_asset(
            short_broll_query, short_audio_duration,
            orientation=broll_engine.HORIZONTAL, clip_seconds=4.0, max_clips=6,
            context="Daily Shorts (horizontal fallback)", motion=short_scene["motion"],
            cache_success=False,
        )
        if horizontal_path and os.path.exists(horizontal_path):
            short_broll_path = crop_broll_to_vertical(horizontal_path)
        if not short_broll_path:
            print("[Pixabay B-Roll] Shorts 未取得直式素材，橫式裁切也失敗，改用原生動態背景繼續製作，不中斷成片。")
        else:
            print(f"[Pixabay B-Roll] Shorts 直式缺貨，改用橫式裁切直式：{os.path.basename(short_broll_path)}")
    short_broll_markup = ""
    if short_broll_path and os.path.exists(short_broll_path):
        try:
            with open(short_broll_path, "rb") as short_broll_file:
                short_broll_data = base64.b64encode(short_broll_file.read()).decode("ascii")
            short_broll_markup = (
                '<video class="broll-bg" autoplay muted playsinline preload="auto" '
                f'src="data:video/mp4;base64,{short_broll_data}"></video>'
            )
        except OSError:
            short_broll_markup = ""

    # Shorts 與主片／專題使用相同 B-Roll 稽核格式，方便跨節目比較素材品質。
    short_broll_stats = production_core.get_broll_stats(short_broll_scope)[broll_engine.VERTICAL]
    short_broll_coverage = (
        short_broll_stats["success"] / short_broll_stats["requested"]
        if short_broll_stats["requested"] else 0.0
    )
    print(
        f"[Pixabay B-Roll] Shorts 素材統計：成功 {short_broll_stats['success']}/"
        f"{short_broll_stats['requested']}｜失敗 {short_broll_stats['failed']}｜"
        f"缺少金鑰 {short_broll_stats['missing_key']}｜覆蓋率 {short_broll_coverage:.0%}"
    )
    short_html = f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width={SHORT_VIDEO_WIDTH}, initial-scale=1">
<style>
{presentation.dark_css(bool(short_broll_markup))}
* {{ box-sizing: border-box; }}
html, body {{ width:{SHORT_VIDEO_WIDTH}px; height:{SHORT_VIDEO_HEIGHT}px; margin:0; overflow:hidden; }}
body {{
  position:relative; width:{SHORT_VIDEO_WIDTH}px; height:{SHORT_VIDEO_HEIGHT}px;
  color:#f8fafc; background:#2A3D55;
  font-family:'Noto Sans CJK TC',sans-serif;
}}
.short-stage {{
  position:relative; width:{SHORT_DESIGN_WIDTH}px; height:{SHORT_DESIGN_HEIGHT}px;
  overflow:hidden; background:#2A3D55;
  transform:scale({SHORT_OUTPUT_SCALE}); transform-origin:top left;
}}
.short-stage::after {{
  content:""; position:absolute; left:0; right:0; bottom:0; height:20%;
  z-index:2; background:#22334A; border-top:2px solid rgba(251,191,36,.45);
}}
.broll-bg {{
  /* 直式 Pixabay 影片作為全螢幕背景，口播資訊固定疊加。 */
  position:absolute; inset:0 auto auto 0; z-index:1; width:100%; height:80%;
  object-fit:cover; opacity:1;
  animation:none;
}}
/* Shorts 以全螢幕 B-roll 為底，口播資訊持續顯示。 */
.broll-bg {{ opacity:1 !important; animation:none !important; }}
.short-stage.has-broll .brand,
.short-stage.has-broll .avatar,
.short-stage.has-broll .avatar-placeholder,
.short-stage.has-broll .panel {{ animation:none !important; }}
.brand {{
  position:absolute; top:24px; width:100%; text-align:center; z-index:3;
  color:#fbbf24; font-size:29px; font-weight:800; letter-spacing:2px;
}}
.brand::after {{
  display:block; width:210px; height:3px; margin:10px auto 0;
  background:linear-gradient(90deg,transparent,#38bdf8,transparent); content:"";
}}
.avatar {{
  position:absolute; bottom:28px; width:205px; height:205px; z-index:3;
  object-fit:cover; border:3px solid #fbbf24; border-radius:50%;
  box-shadow:0 0 20px rgba(251,191,36,.28);
}}
.avatar-placeholder {{
  position:absolute; bottom:28px; left:24px; width:205px; height:205px; z-index:3;
  display:grid; place-items:center; border:3px solid #fbbf24; border-radius:50%;
  color:#fbbf24; background:#2A3D55; font-size:78px;
}}
.avatar.cat {{ left:24px; }}
.avatar.dog {{ right:24px; }}
.avatar {{ transition:border-color .18s ease, box-shadow .18s ease; }}
.avatar.cat-nod-smug {{ z-index:4; opacity:0; pointer-events:none; }}
.avatar.cat-nod-smug.active {{ opacity:1; }}
.speaker-cue {{
  display:none !important;
  position:absolute; top:326px; left:0; right:0; z-index:4;
  width:max-content; max-width:80%; margin:0 auto; padding:8px 22px;
  border:2px solid rgba(148,163,184,.65); border-radius:999px;
  color:#f8fafc; background:rgba(8,15,28,.82);
  font-size:22px; font-weight:800; letter-spacing:1px;
  text-shadow:0 2px 8px rgba(0,0,0,.85);
}}
.short-stage[data-speaker="cat"] .speaker-cue {{
  color:#ddd6fe; border-color:#a78bfa; box-shadow:0 0 18px rgba(167,139,250,.28);
}}
.short-stage[data-speaker="dog"] .speaker-cue {{
  color:#fde68a; border-color:#fbbf24; box-shadow:0 0 18px rgba(251,191,36,.28);
}}
.short-stage[data-speaker="cat"] .avatar {{
  border-color:#a78bfa; box-shadow:0 0 38px rgba(167,139,250,.62);
}}
.short-stage[data-speaker="dog"] .avatar {{
  border-color:#fbbf24; box-shadow:0 0 38px rgba(251,191,36,.62);
}}
.panel {{
  position:absolute; top:348px; left:34px; right:34px; bottom:260px; z-index:3;
  padding:28px 26px; border:2px solid rgba(251,191,36,.78); border-radius:24px;
  background:rgba(15,23,42,.9); box-shadow:0 0 35px rgba(56,189,248,.14);
  overflow:hidden; text-align:center;
}}
.eyebrow {{ color:#94a3b8; font-size:22px; letter-spacing:4px; }}
.symbol {{ margin-top:6px; color:#38bdf8; font-size:26px; font-weight:800; }}
.price {{
  margin:2px 0 12px; color:#fbbf24; font-size:68px; font-weight:900;
  text-shadow:0 0 26px rgba(251,191,36,.38);
  animation:numberIn .8s cubic-bezier(.2,.8,.2,1) both,numberPulse 3.5s ease-in-out 1s infinite;
}}
@keyframes numberIn {{ from {{ opacity:0; transform:translateY(25px) scale(.92); }} to {{ opacity:1; transform:translateY(0) scale(1); }} }}
@keyframes numberPulse {{ 0%,100% {{ text-shadow:0 0 18px rgba(251,191,36,.25); }} 50% {{ text-shadow:0 0 34px rgba(251,191,36,.62); }} }}
.stats {{ display:grid; grid-template-columns:1fr 1fr; gap:12px; margin:12px 0 20px; }}
.stat {{
  padding:12px 6px; border:1px solid rgba(56,189,248,.35); border-radius:14px;
  background:rgba(8,15,28,.8); animation:fadeInUp .6s ease-out .55s both;
}}
.stat strong {{ display:block; color:#fbbf24; font-size:29px; }}
.stat small {{ color:#94a3b8; font-size:17px; }}
.points {{ list-style:none; margin:0; padding:0; text-align:left; }}
.points li {{
  position:relative; margin:13px 0; padding:0 4px 0 28px;
  color:#e2e8f0; font-size:22px; line-height:1.35; overflow-wrap:anywhere;
  animation:fadeInUp .6s ease-out var(--delay) both;
}}
.points li::before {{
  position:absolute; top:.48em; left:2px; width:9px; height:9px;
  border-radius:50%; background:#38bdf8; box-shadow:0 0 12px #38bdf8; content:"";
}}
.hl {{ position:relative; z-index:0; color:#fff2b3; }}
.hl::after {{
  position:absolute; z-index:-1; left:0; bottom:-.06em; width:100%; height:.32em;
  background:linear-gradient(90deg,rgba(251,191,36,.8),rgba(251,191,36,.14));
  content:""; transform:scaleX(0); transform-origin:left;
  animation:highlight .65s ease-out .6s forwards;
}}
@keyframes highlight {{ to {{ transform:scaleX(1); }} }}
@keyframes fadeInUp {{ from {{ opacity:0; transform:translateY(20px); }} to {{ opacity:1; transform:translateY(0); }} }}

/* Shorts 改為全螢幕素材底片＋短暫文字，不再使用固定大面板。
   第七輪淺底同步（run 49162120923：Shorts 平均亮度 24.47 <40 下限，
   主片第六輪已淺底化、Shorts 舞台仍 #090d16 深色）：舞台改藍灰漸層
   （比照主片淺底高對比方向），B-roll 在時覆蓋上 80%、舞台只露底部
   帶；無 B-roll 時整面提亮。白字標題在漸層上對比仍 >7:1。 */
.short-stage {{
  background:linear-gradient(180deg,#364C66 0%,#2A3D55 55%,#22334A 100%) !important;
}}
.short-stage::after {{
  background:#22334A !important;
  border-top:2px solid rgba(251,191,36,.45) !important;
}}
.short-stage .brand {{ display:none !important; }}
.short-stage .panel {{
  position:absolute !important; left:6% !important; right:6% !important;
  top:14% !important; bottom:auto !important; width:auto !important; height:auto !important;
  max-height:62% !important; min-height:0 !important; padding:0 !important; overflow:hidden !important;
  border:0 !important; border-radius:0 !important; background:transparent !important;
  box-shadow:none !important; backdrop-filter:none !important;
}}
.short-stage .eyebrow {{ display:none !important; }}
.short-stage .symbol {{
  margin:0 0 18px !important; color:#fff !important;
  font-size:40px !important; line-height:1.25 !important; text-shadow:0 3px 18px rgba(0,0,0,.9) !important;
  /* 不以 5 秒固定動畫隱藏主題；整段口播期間維持資訊脈絡。 */
  animation:none !important; opacity:1 !important; transform:none !important;
}}
.short-stage .price {{
  margin:0 0 20px !important; color:#fbbf24 !important;
  text-shadow:0 3px 18px rgba(0,0,0,.95) !important;
  animation:none !important; opacity:1 !important; transform:none !important;
}}
/* 第一幀大衝突數字：設計寬 720 下 96px，數字完整不截斷。 */
.short-stage .conflict-number {{
  font-size:96px !important; font-weight:950 !important; line-height:1.05 !important;
  white-space:nowrap !important; overflow:visible !important;
}}
.short-stage .points {{
  position:relative !important; display:block !important; width:100% !important;
  min-height:520px !important; margin:14px 0 0 !important; padding:0 !important;
  text-align:center !important;
}}
/* B-R2：未啟用的重點卡不要再 translateY 下移。卡片是絕對定位疊在 .points 框內，
   下移 24px 會讓卡片底部伸出面板內容框，算進 panel.scrollHeight；面板高度是 auto，
   clientHeight 永遠等於內容高度，所以自適應縮字、截短文案都消不掉這段溢出。
   只留 scale(.97) 做淡入＋微縮進場，進場效果不變。 */
.short-stage .points li {{
  position:absolute !important; inset:0 !important; display:flex !important;
  align-items:center !important; justify-content:center !important; gap:18px !important;
  margin:0 !important; padding:18px 18px !important; border:2px solid rgba(180,120,20,.55) !important;
  /* 第七輪淺底卡（比照 chart_maker LIGHT_CHART_FIG_BG #F2F5F9 方向）：
     深色半透明卡 rgba(5,12,25,.76) 是亮度塌陷主因之一；淺卡＋深藍字
     對比 >10:1，B-roll 深淺未知時也保證卡片區亮度與可讀性。 */
  border-radius:22px !important; color:#12263F !important; background:rgba(233,239,247,.95) !important;
  font-size:52px !important; font-weight:900 !important; line-height:1.45 !important;
  text-align:left !important; text-shadow:none !important;
  opacity:0 !important; visibility:hidden !important; transform:scale(.97) !important;
  transition:opacity .32s ease,transform .32s ease,visibility .32s ease !important;
  animation:none !important;
}}
.short-stage .points li.is-active {{
  opacity:1 !important; visibility:visible !important; transform:scale(1) !important;
  border-color:#B45309 !important; box-shadow:0 16px 42px rgba(0,0,0,.34),0 0 28px rgba(251,191,36,.16) !important;
}}
/* 淺卡上的數字高亮：深橘字（舊 #fff2b3 淺黃在淺卡上不可讀）。 */
.short-stage .points .hl {{ color:#9A3412 !important; }}
.short-stage .beat-index {{
  flex:0 0 56px; display:grid; place-items:center; width:56px; height:56px;
  border-radius:50%; color:#07101f; background:#fbbf24; font-size:22px; font-weight:950;
}}
.short-stage .beat-copy {{ display:block; min-width:0; word-break:keep-all; overflow-wrap:normal; line-break:strict; }}
.short-stage .symbol {{ word-break:keep-all !important; overflow-wrap:normal !important; line-break:strict !important; }}
.short-stage .points li[data-beat="hook"] .beat-index {{ background:#38bdf8; }}
.short-stage .points li[data-beat="conflict"] .beat-index {{ background:#fb7185; }}
.short-stage .points li[data-beat="context"] .beat-index {{ background:#34d399; }}
.short-stage .points li[data-beat="call_to_action"] .beat-index {{ background:#fbbf24; }}
.short-stage .points li::before {{ display:none !important; }}
.short-beat-progress {{
  /* 進度條在面板上方：面板 top:14%、進度條 10.5%（2026-12-16
     引流 Shorts 大面積空白修復：舊面板 top:25%＋卡高 210px，
     內容只占中間一帶；shorts_frame_check BAR_Y_RATIO 同步 0.105）。 */
  position:absolute; left:6%; right:6%; top:10.5%; height:5px; z-index:4;
  /* 軌道改實心灰（第七輪）：舊 rgba(255,255,255,.2) 疊在提亮後的藍灰
     舞台上會變藍灰、通不過 shorts_frame_check 的灰軌特徵（低飽和）；
     實心 #707880 在任何背景下都是可量測的灰軌，位置不變。 */
  overflow:hidden; border-radius:99px; background:#707880;
}}
.short-beat-progress i {{ display:block; width:0; height:100%; background:#fbbf24; transform-origin:left center; }}
.short-stage.layout-data_card_center .panel {{ top:34%; }}
.short-stage.layout-big_number_top .panel {{ top:12%; }}
.short-stage.layout-headline_top .panel {{ top:14%; }}
.short-stage.layout-quote_center .panel {{ top:36%; text-align:center; }}
.short-stage.layout-full_bleed_caption .panel {{ top:auto; bottom:18%; }}
.short-stage.layout-split_host_card .panel {{ top:46%; }}
.short-stage.layout-data_card_bottom .panel {{ top:auto; bottom:16%; }}
.short-stage.layout-vs_split .panel {{ top:22%; left:3%; right:3%; }}
.short-stage.layout-vs_split .points {{ display:grid; grid-template-columns:1fr 1fr; gap:10px; }}
.short-stage.layout-ranking_stack .panel {{ top:18%; left:10%; right:4%; }}
.short-stage.layout-ranking_stack .points li {{ margin-left:calc(var(--i,0)*0px); border-left:6px solid #facc15; }}
.short-stage.layout-timeline_vertical .panel {{ top:16%; left:14%; right:5%; border-left:4px solid #38bdf8; }}
.short-stage.layout-checklist_stack .panel {{ top:30%; left:8%; right:8%; }}
.short-stage.layout-checklist_stack .points li::before {{ display:inline-block !important; content:"✓ "; color:#34d399; }}
.short-stage.layout-card_array_2x2 .panel {{ top:24%; left:4%; right:4%; }}
.short-stage.layout-card_array_2x2 .points {{ display:grid; grid-template-columns:1fr 1fr; gap:12px; }}
.short-technique {{ position:relative; width:100%; height:190px;
  margin:10px 0 4px; overflow:hidden; border-radius:16px; }}
.short-technique img {{ position:absolute; inset:0; width:100%;
  height:100%; object-fit:contain; opacity:0;
  animation:techniqueReveal 1.6s ease-out both; }}
.short-technique img:last-child {{ opacity:1;
  animation-name:techniqueRevealLast; }}
@keyframes techniqueReveal {{
  0% {{ opacity:0; }} 18%,82% {{ opacity:1; }} 100% {{ opacity:0; }} }}
@keyframes techniqueRevealLast {{
  0% {{ opacity:0; }} 18%,100% {{ opacity:1; }} }}

</style></head>
<body>
<div class="short-stage layout-{shorts_layout_variant}{' has-broll' if short_broll_markup else ''}">
{short_broll_markup}
<header class="brand"></header>
{avatar_markup}
<div class="speaker-cue" aria-live="off">以太喵 × 比特汪</div>
<div class="short-beat-progress"><i></i></div>
<main class="panel">
  <div class="eyebrow">TODAY'S CRYPTO STORY</div>
  <div class="symbol">{headline_markup}</div>
  {conflict_number_markup}
  {technique_markup}
  <ul class="points">{highlights_markup}</ul>
</main>
</div>
<script>
const speakerTimeline = {speaker_timeline_json};
const catNodIntervals = {cat_nod_smug_json};
const catNodVideo = document.querySelector(".cat-nod-smug");
let activeCatNodIndex = -1;
const shortStage = document.querySelector(".short-stage");
const speakerCue = document.querySelector(".speaker-cue");
const shortBeats = [...document.querySelectorAll(".short-beat")];
const beatProgress = document.querySelector(".short-beat-progress i");
let speakerClockStart = performance.now();
// 錄影啟動初期 screencast 尺度可能不穩（2026-12-13：run 49093969374
// Shorts beat 01 期間整個舞台被放大約 2 倍、標題被推出右緣；截圖是
// 乾淨的，HTML/CSS/JS 沒有任何舞台縮放）。此假設未經瀏覽器證實，
// 第五輪亦確認 run 49108840641 的「放大」是探針誤判、舞台並未放大；
// 擷取流程仍先等錄影穩定再呼叫此函數，把 beat 時鐘、B-roll 與頭像
// 影片全部歸零重來，讓不穩定的前幾秒錄影落在成片時間軸之外。
// 預防成本每支 Shorts 僅 3 秒；若 CI 實測證明早期幀全程穩定可刪。
window.__resetShortCapture = () => {{
  speakerClockStart = performance.now();
  activeCatNodIndex = -1;
  const restartVideo = (video) => {{
    if (!video || video.currentTime === undefined) return;
    try {{
      video.pause();
      video.currentTime = 0;
      const playback = video.play();
      if (playback && playback.catch) playback.catch(() => {{}});
    }} catch (error) {{}}
  }};
  restartVideo(document.querySelector(".broll-bg"));
  document.querySelectorAll(".avatar").forEach(restartVideo);
  if (catNodVideo) {{
    try {{
      catNodVideo.pause();
      catNodVideo.currentTime = 0;
      catNodVideo.classList.remove("active");
    }} catch (error) {{}}
  }}
  if (beatProgress) beatProgress.style.width = "0%";
  updateSpeakerCue();
  return true;
}};
function updateSpeakerCue() {{
  const elapsed = (performance.now() - speakerClockStart) / 1000;
  shortBeats.forEach((beat, index) => {{
    const start = Number(beat.dataset.start || 0);
    const end = Number(beat.dataset.end || 0);
    const active = elapsed >= start && (elapsed < end || index === shortBeats.length - 1);
    beat.classList.toggle("is-active", active);
  }});
  if (beatProgress) beatProgress.style.width = Math.min(100, elapsed / {short_audio_duration:.3f} * 100) + "%";
  const active = speakerTimeline.find(item => elapsed >= item.start && elapsed < item.end);
  const speaker = active ? active.speaker : "both";
  shortStage.dataset.speaker = speaker;
  speakerCue.textContent = active ? active.label + " 正在說話" : "以太喵 × 比特汪";
  const nodIndex = catNodIntervals.findIndex(item => elapsed >= item.start && elapsed < item.end);
  if (catNodVideo && nodIndex !== activeCatNodIndex) {{
    if (activeCatNodIndex >= 0) {{
      catNodVideo.pause();
      catNodVideo.currentTime = 0;
      catNodVideo.classList.remove("active");
    }}
    if (nodIndex >= 0) {{
      catNodVideo.currentTime = 0;
      catNodVideo.classList.add("active");
      const playback = catNodVideo.play();
      if (playback && playback.catch) playback.catch(() => catNodVideo.classList.remove("active"));
    }}
    activeCatNodIndex = nodIndex;
  }}
  requestAnimationFrame(updateSpeakerCue);
}}

requestAnimationFrame(updateSpeakerCue);
window.shortLayoutDiagnostics = () => {{
  const panel = document.querySelector(".panel");
  const rect = panel.getBoundingClientRect();
  return {{
    viewport: [window.innerWidth, window.innerHeight],
    panel: [Math.round(rect.left), Math.round(rect.top), Math.round(rect.width), Math.round(rect.height)],
    panelScrollHeight: panel.scrollHeight,
    panelClientHeight: panel.clientHeight,
    // P0：安全區餘裕（px）。本次缺產只差 8px，驗收要求至少留 16px。
    fitMarginPx: panel.clientHeight - panel.scrollHeight,
    pointFontSizes: [...document.querySelectorAll(".beat-copy")].map(node => getComputedStyle(node).fontSize)
  }};
}};
window.fitShortLayout = () => {{
  const panel = document.querySelector(".panel");
  const points = [...document.querySelectorAll(".points li")];
  const copies = points.map(point => point.querySelector(".beat-copy") || point);
  // The stylesheet marks these geometry rules !important; normal inline
  // assignments cannot override them. Use important inline declarations so
  // the measured adaptive layout actually gets the extra safe-area height.
  panel.style.setProperty("top", "14%", "important");
  panel.style.setProperty("max-height", "62%", "important");
  for (let attempt = 0; attempt < 24 && panel.scrollHeight > panel.clientHeight + 1; attempt++) {{
    for (let index = 0; index < points.length; index++) {{
      const copy = copies[index];
      const size = parseFloat(getComputedStyle(copy).fontSize);
      // P0：顯示字體下限 28px（1080 寬）。低於這個尺寸在手機上不可讀，
      // 寧可截短文案也不要縮字硬塞；縮字到 18px 是本次 Shorts 缺產的成因之一。
      if (size > 28) copy.style.fontSize = Math.max(28, size - 1) + "px";
      if (size <= 32) {{
        points[index].style.padding = "10px 12px";
        const badge = points[index].querySelector(".beat-index");
        if (badge) {{
          badge.style.width = "44px";
          badge.style.height = "44px";
          badge.style.flexBasis = "44px";
          badge.style.fontSize = "19px";
        }}
      }}
    }}
  }}
  if (panel.scrollHeight > panel.clientHeight + 1) {{
    panel.style.setProperty("top", "12%", "important");
    panel.style.setProperty("max-height", "66%", "important");
    const symbol = panel.querySelector(".symbol");
    if (symbol) {{
      symbol.style.setProperty("font-size", "26px", "important");
      symbol.style.setProperty("margin", "0 0 8px", "important");
    }}
    // Keep the points container's intrinsic card height. Setting this to
    // zero makes the absolutely-positioned cards overflow an auto-height panel.
  }}
  // Last-resort compact pass: preserve every beat but reclaim vertical space
  // before failing the optional Shorts render. 28px is the readability floor
  // at 1080x1920; shrinking below it trades a missing Shorts for an unreadable one.
  if (panel.scrollHeight > panel.clientHeight + 1) {{
    panel.style.setProperty("top", "11%", "important");
    panel.style.setProperty("max-height", "68%", "important");
    panel.style.setProperty("padding", "14px 16px", "important");
    const eyebrow = panel.querySelector(".eyebrow");
    if (eyebrow) eyebrow.style.fontSize = "18px";
    const symbol = panel.querySelector(".symbol");
    if (symbol) {{
      symbol.style.setProperty("font-size", "24px", "important");
      symbol.style.setProperty("margin", "0 0 4px", "important");
    }}
    // Keep the points container's intrinsic card height. Setting this to
    // zero makes the absolutely-positioned cards overflow an auto-height panel.
    for (let index = 0; index < points.length; index++) {{
      const point = points[index];
      const copy = copies[index];
      point.style.setProperty("padding", "8px 10px", "important");
      point.style.setProperty("line-height", "1.18", "important");
      copy.style.setProperty("font-size", "28px", "important");
      const badge = point.querySelector(".beat-index");
      if (badge) {{
        badge.style.width = "38px";
        badge.style.height = "38px";
        badge.style.flexBasis = "38px";
        badge.style.fontSize = "17px";
      }}
    }}
  }}
  // A final micro-fit handles small residual overflows (for example 7px) without
  // reducing readable text below the 28px floor or removing any editorial beat.
  // P0：直接收回至少 24px 高度——重點卡最小高度由 210px 降為 180px（28px 字體
  // 三行加內距仍放得下），主題字邊距歸零；本次缺產只差 8px，這一步就留出餘裕。
  if (panel.scrollHeight > panel.clientHeight + 1) {{
    panel.style.setProperty("padding", "8px 12px", "important");
    const pointsEl = panel.querySelector(".points");
    if (pointsEl) pointsEl.style.setProperty("min-height", "180px", "important");
    const symbol = panel.querySelector(".symbol");
    if (symbol) symbol.style.setProperty("margin", "0", "important");
    for (let index = 0; index < points.length; index++) {{
      const point = points[index];
      const copy = copies[index];
      // B-R2：重點卡是絕對定位、全部疊在同一個 .points 框內，margin 在視覺上
      // 擠不出任何空隙，只會算進 panel.scrollHeight、製造溢出。設為 0 才是回收空間。
      point.style.setProperty("margin", "0", "important");
      point.style.setProperty("padding", "4px 8px", "important");
      point.style.setProperty("line-height", "1.10", "important");
      copy.style.setProperty("line-height", "1.10", "important");
    }}
  }}
  // P0：最後手段是截短文案，不是縮字、不是丟重點、不是整支失敗。
  // 每次從每個重點尾端各刪 2 字加刪節號，直到塞進安全區或每段只剩 8 字為止。
  // 敘事旁白不受影響，只有畫面上的重點卡文字會變短。
  if (panel.scrollHeight > panel.clientHeight + 1) {{
    for (let round = 0; round < 24 && panel.scrollHeight > panel.clientHeight + 1; round++) {{
      let shortened = false;
      for (const copy of copies) {{
        const text = (copy.textContent || "").replace(/…$/, "");
        if (text.length > 8) {{
          copy.textContent = text.slice(0, -2) + "…";
          shortened = true;
        }}
      }}
      if (!shortened) break;
    }}
  }}
  const rect = panel.getBoundingClientRect();
  return document.documentElement.scrollWidth <= {SHORT_VIDEO_WIDTH} &&
    document.documentElement.scrollHeight <= {SHORT_VIDEO_HEIGHT} &&
    panel.scrollHeight <= panel.clientHeight + 1 &&
    rect.bottom <= window.innerHeight * 0.90;
}};
</script>
</body></html>"""

    # 測試模式片長與口播對齊（2026-12-13 修復 run 49093969374 的 11 秒靜音）：
    # 舊行為測試模式固定 15 秒視覺、口播只有約 6.4 秒，apad 補靜音到 15 秒
    # 再加 3 秒靜音片尾，後 11 秒全是數位零音訊；beat 也只在前 6.4 秒跑完，
    # CTA 卡靜止約 9 秒。正式與測試一律以實測口播長度為準。
    render_duration = short_audio_duration
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            with BrowserVideoCapture(
                browser,
                viewport={"width": SHORT_VIDEO_WIDTH, "height": SHORT_VIDEO_HEIGHT},
                device_scale_factor=2,
                record_video_size={
                    "width": SHORT_VIDEO_WIDTH,
                    "height": SHORT_VIDEO_HEIGHT,
                },
                prefix="short_render_",
            ) as capture:
                page = capture.page
                recording_started_at = time.monotonic()
                page.set_content(short_html, wait_until="load")
                page.evaluate("() => document.fonts.ready.then(() => true)")
                if not page.evaluate("() => window.fitShortLayout()"):
                    diagnostics = page.evaluate("() => window.shortLayoutDiagnostics()")
                    raise ValueError(
                        "Short-video HTML exceeds its safe area after adaptive fitting: "
                        + str(diagnostics)
                    )
                capture_preroll = 0.75
                # 等錄影穩定再開始擷取（2026-12-13：run 49093969374 的
                # Shorts 在錄影前約 2.6 秒呈現約 2 倍舞台縮放，beat 01
                # 標題被推出右緣；截圖是乾淨的，問題在錄影啟動初期，
                # 不在頁面本身）。等到錄影年齡超過穩定門檻後，才重置
                # beat 時鐘並擷取 poster／tail，讓不穩定窗口落在成片外。
                # 重置後 beat 01 從擷取起點開始，時鐘與成片時間軸對齊。
                # 第五輪更正（run 49108840641）：該輪成片經逐格複核並無
                # 放大——誤判來自舊探針把重點卡框線（y=656）當成進度條，
                # 不是舞台真的被放大；「錄影前 2.6 秒不穩定」始終未經瀏覽
                # 器證實，本機亦無可用瀏覽器可驗。此等待保留為低成本預防
                # （每支 Shorts 僅多 3 秒），不宣稱為已證實的修復；若日後
                # 在 CI 瀏覽器實測證明早期幀全程穩定，可直接刪掉。
                # run 49700196206：違規只在成片 1.0/1.5s 兩格（y=814，
                # 其餘格 y=407 正常），錄影尺度不穩定窗口比 3 秒長；
                # 等待拉長到 7 秒讓不穩定窗口落在成片外。
                capture_settle_seconds = 7.0
                settle_remaining = capture_settle_seconds - (
                    time.monotonic() - recording_started_at
                )
                if settle_remaining > 0:
                    page.wait_for_timeout(round(settle_remaining * 1000))
                page.evaluate("() => window.__resetShortCapture()")
                page.wait_for_timeout(round(capture_preroll * 1000))
                capture_offset = time.monotonic() - recording_started_at
                poster_path = os.path.join(capture.record_dir, "short_poster.png")
                page.screenshot(path=poster_path)
                short_tail_record_seconds = max(0.1, render_duration - capture_preroll + 0.25)
                page.wait_for_timeout(round(short_tail_record_seconds * 1000))
                recording_path = capture.close()
                short_tail_duration = max(0.1, render_duration - capture_preroll)
                short_poster_filter = (
                    f"[0:v]fps={VIDEO_FPS},scale={SHORT_VIDEO_WIDTH}:{SHORT_VIDEO_HEIGHT}:flags=lanczos,"
                    f"trim=duration={capture_preroll:.6f},setpts=PTS-STARTPTS,format=yuv420p[poster];"
                    f"[1:v]trim=start={capture_offset:.6f},setpts=PTS-STARTPTS,fps={VIDEO_FPS},"
                    f"scale={SHORT_VIDEO_WIDTH}:{SHORT_VIDEO_HEIGHT}:flags=lanczos,"
                    f"tpad=stop_mode=clone:stop_duration={render_duration:.6f},"
                    f"trim=duration={short_tail_duration:.6f},format=yuv420p[tail];"
                    "[poster][tail]concat=n=2:v=1:a=0[v]"
                )
                subprocess.run(
                    [
                        "ffmpeg", "-y",
                        "-loop", "1", "-framerate", str(VIDEO_FPS),
                        "-t", f"{capture_preroll:.6f}", "-i", poster_path,
                        "-i", recording_path,
                        "-filter_complex", short_poster_filter, "-map", "[v]",
                        "-t", f"{render_duration:.6f}", "-an", "-r", str(VIDEO_FPS),
                        "-c:v", "libx264", "-preset", "medium", "-crf", VIDEO_CRF,
                        "-pix_fmt", "yuv420p", "short_visual.mp4",
                    ],
                    check=True,
                )
        finally:
            browser.close()

    # 逐格標題安全區驗收（2026-12-13：run 49093969374 beat 01 舞台 2 倍
    # 縮放、標題出框）。進度條 Y 位置是舞台縮放的探針（厚度＋起點＋灰軌
    # 三特徵認定，見 media/shorts_frame_check.py；第五輪修正：舊探針曾
    # 把重點卡框線 y=656 誤認成進度條、把正常成片擋到零產出）。進度條
    # 偏離設計位置即拋錯讓 run 失敗。量不到進度條時只警告、不擋片。
    from media.shorts_frame_check import verify_shorts_title_safe_area
    frame_check = verify_shorts_title_safe_area(
        "short_visual.mp4", width=SHORT_VIDEO_WIDTH, height=SHORT_VIDEO_HEIGHT,
    )
    if frame_check.get("status") != "ok":
        print(f"[Daily Shorts] 標題安全區逐格驗收未完成：{frame_check}")
    else:
        print(
            "[Daily Shorts] 標題安全區逐格驗收通過："
            f"{frame_check.get('frames_measured')} 格量到進度條、無縮放違規。"
        )

    _scale_ass_font_sizes("subs_short.ass", 0.88)
    # Shorts 口播混入墊音（2026-12-13 修復 run 49093969374：Shorts 全程
    # 沒有 bed，停頓與片尾都是數位靜音）。與主片同一顆 BGM、同一組
    # sidechain ducking；混音輸出無損 WAV、長度等於口播（片尾音樂由品牌
    # 片尾另外承接），避開 MP3 編碼延遲造成字幕時鐘偏移。
    # 音效 cue 取 beat 起點（hook／轉場／CTA），與主片轉場音效同一機制。
    _bgm_seed = "|".join(
        str(beat.get("text") or beat.get("title") or "")
        for beat in (short_beats or [])) or "shorts"
    short_bed_path = ensure_sfx_bank(
        line="shorts", seed_text=_bgm_seed)["bgm"]
    short_sfx_times = [
        float(beat.get("start_seconds") or 0.0) for beat in (short_beats or [])
    ]
    mix_voice_with_bed(
        "short_audio.wav", "short_audio_bed.wav", short_sfx_times,
        outro_tail_seconds=0.0, audio_codec="pcm_s16le",
        line="shorts", seed_text=_bgm_seed,
    )
    mux_command = [
        "ffmpeg", "-y", "-i", "short_visual.mp4", "-i", "short_audio_bed.wav",
        "-vf", "ass=subs_short.ass",
        "-t", f"{short_audio_duration:.6f}",
    ]
    mux_command.extend(
        [
            "-c:v", "libx264", "-preset", "medium", "-crf", VIDEO_CRF,
            "-r", str(VIDEO_FPS), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-shortest", "short.mp4",
        ]
    )
    subprocess.run(mux_command, check=True)
    expected_short_duration = short_audio_duration
    # Daily 與 Mini Story 共用同一個直式輸出驗收、靜音品牌片尾及最終尺寸檢查。
    # 第七輪：3.0 秒靜止 CTA 縮短為 1.8 秒（見 SHORT_OUTRO_DURATION_SECONDS）。
    short_outro_duration = SHORT_OUTRO_DURATION_SECONDS
    short_finalization = finalize_short_output(
        production_core,
        narration_video_path="short.mp4",
        output_path="short.mp4",
        normalized_path="short_normalized.mp4",
        outro_path="short_outro.mp4",
        concat_manifest_path="short_final_concat.txt",
        combined_path="short_with_outro.mp4",
        narration_duration=expected_short_duration,
        label="Daily Shorts",
        get_system_font_path=get_system_font_path,
        width=SHORT_VIDEO_WIDTH,
        height=SHORT_VIDEO_HEIGHT,
        fps=VIDEO_FPS,
        crf=VIDEO_CRF,
        outro_duration=short_outro_duration,
        narration_tolerance=0.35,
        final_tolerance=0.5,
        # Shorts 成片母帶＋內嵌字幕（2026-12-13 修復項目 8）。
        subtitle_events=short_subtitle_timeline,
        # 品牌片尾帶同一顆 BGM、不再靜音；成片跑靜音驗收，後段無聲即失敗
        #（2026-12-13 修復 run 49093969374 後 11 秒靜音）。
        outro_bed_path=short_bed_path,
        require_audible_audio=True,
    )
    short_outro_path = short_finalization["outro_path"]
    final_short_duration = short_finalization["expected_duration"]
    verified_duration = short_finalization["verified_duration"]
    print(
        f"Shorts output verified: {verified_duration:.2f}s "
        f"(narration {expected_short_duration:.2f}s + brand outro {short_outro_duration:.1f}s, with bed)"
    )
    production_core.write_broll_output_report(
        "short_broll_manifest.json",
        scope=short_broll_scope,
        report_pipeline="daily_shorts",
        timeline=[_short_visual_timeline_entry(
            duration_seconds=short_audio_duration,
            broll_path=short_broll_path if short_broll_markup else None,
            query=short_broll_query,
            title=str(sdata.get("yt_title") or "每日市場重點"),
            slide_text=" ".join(
                str(item.get("text") or "") for item in narration_segments
            ),
            motion=short_scene["motion"],
        )],
        extra={
            "applied_segments": int(bool(short_broll_markup)),
            **_short_manifest_extra(
                outro_path=short_outro_path,
                outro_duration=short_outro_duration,
                subtitle_timeline=short_subtitle_timeline,
                narration_segments=narration_segments,
                narration_duration=short_audio_duration,
                frame_height=SHORT_VIDEO_HEIGHT,
            ),
        },
    )
    # 版型跨集輪替（Mo 2026-12-18）：成片完成後寫入 shorts 歷史，
    # 下一支 choose_for_line 避開近集 combo。Shorts 一天多支，
    # key 帶時間不互相覆蓋；test 不寫、失敗不擋片。
    from media.presentation_capability import (
        record_line_episode_best_effort, taipei_now_key)
    record_line_episode_best_effort(
        "shorts", taipei_now_key("shorts"),
        combos=[f"layout:{shorts_layout_variant}/shorts"],
        is_test=is_test)
    return "short.mp4"

