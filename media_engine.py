import os
import re
import json
import time
import base64
import html
import io
import tempfile
import subprocess
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageDraw, ImageFont
from opencc import OpenCC
from playwright.sync_api import sync_playwright

from media.audio import (
    _ambient_pad_samples,
    _chime_samples,
    _write_pcm_wav,
    ensure_broadcast_audio,
    mix_voice_with_bed,
)

from media.timeline import (
    calculate_slide_durations,
    compute_slide_reveal_timestamps,
    extract_dialogues_and_slide_anchors as _extract_dialogues_and_slide_anchors,
)

from media.tts import (
    TTS_SSML_BYTE_LIMIT,
    _ssml_document as _tts_ssml_document,
    _split_tts_text as _tts_split_tts_text,
    synth_audio_segment as _tts_synth_audio_segment,
    create_outro_audio as _tts_create_outro_audio,
)

from media.subtitles import (
    SHORT_SUBTITLE_MAX_WIDTH,
    SHORT_SUBTITLE_SHRINK_LIMIT,
    SHORT_SUBTITLE_SHRINK_PERCENT,
    SHORT_SUBTITLE_SENTENCE_END,
    SHORT_SUBTITLE_BREAKS,
    SHORT_SUBTITLE_CONNECTORS,
    SHORT_SUBTITLE_EDGE_PUNCTUATION,
    _resolve_reveal_timestamps,
    fmt_ass_t,
    highlight_key_numbers,
    short_subtitle_visual_width,
    split_short_subtitle_text,
    wrap_by_width,
)

import presentation
import script_writer
import broll_engine


# ── 常數定義 ──────────────────────────────────────────

MAIN_VIDEO_WIDTH = 1920
MAIN_VIDEO_HEIGHT = 1080
MAIN_DESIGN_WIDTH = 1920
MAIN_DESIGN_HEIGHT = 1080
MAIN_OUTPUT_SCALE = 1
VIDEO_FPS = 30
VIDEO_CRF = "18"

SHORT_VIDEO_WIDTH = 1080
SHORT_VIDEO_HEIGHT = 1920
SHORT_DESIGN_WIDTH = 720
SHORT_DESIGN_HEIGHT = 1280
SHORT_OUTPUT_SCALE = 1.5

kw_pat = r'(\$[\d,.]+|\b\d+(?:,\d+)*(?:\.\d+)?%?\b|比特幣|以太幣|以太坊|BTC|ETH|SOL|XRP|ADA|ZEC|RSI|均線|恐慌與貪婪指數|超賣|超買|支撐|壓力|風險提醒|投資建議)'
punct_pat = r'[，。！？、；：「」『』（）【】《》—…!?;:\(\)\[\]]+|(?<!\d)[,\.](?!\d)'

def get_system_font_path():
    font_paths = (
        r"C:\Windows\Fonts\msjh.ttc",
        r"C:\Windows\Fonts\mingliu.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    )
    font_path = next((path for path in font_paths if os.path.isfile(path)), None)
    if font_path is None:
        raise RuntimeError("No supported font found.")
    return font_path


# ── 投影片時間與對話提取（相容介面） ──────────────────────────────


def extract_dialogues_and_slide_anchors(script, slide_count):
    return _extract_dialogues_and_slide_anchors(
        script,
        slide_count,
        normalize_dialogue=script_writer.normalize_long_term_terms,
    )


# ── Google TTS 語音合成（相容介面） ──────────────────────────────────────────



def _ssml_document(text):
    return _tts_ssml_document(text, presentation.build_ssml_inner)


def _split_tts_text(text):
    return _tts_split_tts_text(text, presentation.build_ssml_inner)


def synth_audio_segment(item, file_prefix):
    return _tts_synth_audio_segment(
        item,
        file_prefix,
        script_writer.normalize_long_term_terms,
        presentation.display_text,
        presentation.pronounce_for_tts,
        presentation.build_ssml_inner,
    )


def create_outro_audio(outro_duration, outro_pause):
    return _tts_create_outro_audio(outro_duration, outro_pause)


# ── ASS 字幕格式與斷句 ──────────────────────────────────────────

from media.slide_renderer import render_animated_slide as _render_animated_slide_impl


def render_animated_slide(idx, slide_data, dur_sec, out_mp4, browser, reveal_timestamps=None):
    return _render_animated_slide_impl(
        idx, slide_data, dur_sec, out_mp4, browser, reveal_timestamps,
        script_writer=script_writer,
        presentation=presentation,
        main_design_width=MAIN_DESIGN_WIDTH,
        main_design_height=MAIN_DESIGN_HEIGHT,
        main_output_scale=MAIN_OUTPUT_SCALE,
        main_video_width=MAIN_VIDEO_WIDTH,
        main_video_height=MAIN_VIDEO_HEIGHT,
        video_fps=VIDEO_FPS,
        video_crf=VIDEO_CRF,
        highlight_key_numbers=highlight_key_numbers,
        resolve_reveal_timestamps=_resolve_reveal_timestamps,
    )


# ── 主題圖片、片頭片尾與頭像 ──────────────────────────────────────────

from media.topic_art import generate_topic_icon as _generate_topic_icon_impl


def generate_topic_icon(topic_summary, coin_code):
    return _generate_topic_icon_impl(
        topic_summary, coin_code, script_writer, get_system_font_path
    )


from media.branding import (
    create_outro_frame as _create_outro_frame_impl,
    create_outro_video as _create_outro_video_impl,
)


def create_outro_frame():
    return _create_outro_frame_impl(
        MAIN_VIDEO_WIDTH, MAIN_VIDEO_HEIGHT, get_system_font_path, wrap_by_width
    )


def create_outro_video(outro_duration):
    return _create_outro_video_impl(
        outro_duration, MAIN_VIDEO_WIDTH, MAIN_VIDEO_HEIGHT, VIDEO_FPS, VIDEO_CRF
    )


from media.avatars import create_speaker_avatars


from media.thumbnails import (
    split_thumb_title,
    _cjk_chars,
    _fit_cjk_hook,
    _daily_thumb_hook,
    _draw_impact_thumb as _draw_impact_thumb_impl,
)


def _draw_impact_thumb(image, hook, badges, avatar_box):
    return _draw_impact_thumb_impl(
        image, hook, badges, avatar_box, get_system_font_path
    )


# ── 主片 1080p 影音合成 ──────────────────────────────────────────

def render_main_video(sdata, mdata, dca_data, chart_paths, config):
    is_test = config["is_test"]
    show_dca = config["show_dca"]
    today_str = config["today_str"]
    outro_duration = config["OUTRO_DURATION"]
    outro_pause = config["OUTRO_PAUSE"]
    slide_count = len(sdata.get("visual_slides") or []) or config["SLIDE_COUNT"]
    # 同集 B-Roll 輪換從乾淨狀態開始，避免跨集重複。
    broll_engine.reset_episode_rotation()

    full_script = sdata["full_script"]
    dialogues, slide_anchor_positions = extract_dialogues_and_slide_anchors(full_script, slide_count)

    # 1. 配音合成
    with ThreadPoolExecutor(max_workers=5) as ex:
        results = list(ex.map(lambda item: synth_audio_segment(item, "seg"), enumerate(dialogues)))
    results.sort(key=lambda x: x[0])

    # 2. 片頭片尾音樂
    create_outro_audio(outro_duration, outro_pause)
    has_intro_video = os.path.exists("info.mp4") and os.path.exists("info.mp3")
    intro_video_duration = 15.0 if has_intro_video else 0.0
    intro_dur = 0.0
    if has_intro_video:
        intro_source_duration = float(
            subprocess.check_output(
                [
                    "ffprobe", "-v", "error", "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1", "info.mp3",
                ]
            ).decode().strip()
        )
        fade_duration = min(1.5, intro_source_duration) if intro_source_duration > 0 else 1.5
        fade_start = max(0.0, min(13.5, intro_source_duration - fade_duration))
        intro_audio_filter = (
            f"afade=t=out:st={fade_start:.3f}:d={fade_duration:.3f},"
            "apad=whole_dur=15"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", "info.mp3", "-t", "15",
                "-af", intro_audio_filter,
                "-ar", "24000", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "64k",
                "intro_cut.mp3",
            ],
            check=True,
        )
        intro_dur = float(
            subprocess.check_output(
                [
                    "ffprobe", "-v", "error", "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1", "intro_cut.mp3",
                ]
            ).decode().strip()
        )
        # 投影片時間軸與字幕共用同一個「真實片頭秒數」，避免片頭 15.0s 銜接處
        # 因音檔實際長度與硬寫 15.0 的微小落差而讓簡報與播報逐漸脫鉤。
        intro_video_duration = intro_dur

    with open("audio_list.txt", "w", encoding="utf-8") as f:
        if intro_dur > 0:
            f.write("file 'intro_cut.mp3'\n")
        for _, fn, _, _ in results:
            f.write(f"file '{fn}'\n")
        f.write("file 'outro_pause.mp3'\n")
        f.write("file 'outro_music.mp3'\n")
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "audio_list.txt", "-c", "copy", "podcast.mp3"], check=True)

    # 3. 建立主片字幕與投影片時間點
    cc = OpenCC("s2twp")
    ass_head = (
        f"[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {MAIN_VIDEO_WIDTH}\nPlayResY: {MAIN_VIDEO_HEIGHT}\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Noto Sans CJK TC,66,&H00FFFFFF,&H000000FF,&H00000000,"
        "&H99000000,0,0,0,0,100,100,0,0,3,3,0,2,315,315,60,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
    )

    cur_t, evs = intro_dur, []
    speech_elapsed = 0.0
    slide_start_times = {}
    speaker_intervals = {"F": [], "M": []}
    for idx, _, txt, dur in results:
        role = dialogues[idx][0]
        speaker = "F" if role in ("女", "F") else "M"
        speaker_start = cur_t
        speaker_end = speaker_start + dur
        intervals = speaker_intervals[speaker]
        if intervals and abs(intervals[-1][1] - speaker_start) < 1e-6:
            intervals[-1] = (intervals[-1][0], speaker_end)
        else:
            intervals.append((speaker_start, speaker_end))

        for slide_number, anchor_position in slide_anchor_positions.items():
            anchor_dialogue_index = int(anchor_position)
            if idx == anchor_dialogue_index:
                fractional_offset = anchor_position - anchor_dialogue_index
                slide_start_times[slide_number] = (
                    intro_video_duration + speech_elapsed + dur * fractional_offset
                )
        # OpenCC 可能把「比特汪」轉成「位元汪」，轉換後必須再跑角色名正規化。
        tw_txt = presentation.display_text(cc.convert(txt))

        split_txt = [part.strip() for part in re.split(r'[，。！？、；：…!?;\n]+', tw_txt) if part.strip()]
        sub_segments = []
        for segment in split_txt:
            if len(segment) > 24:
                sub_segments.extend(presentation.split_keeping_numbers(segment, 20))
            else:
                sub_segments.append(segment)

        sub_segments = [re.sub(r'\s+', ' ', segment).strip() for segment in sub_segments if segment.strip()]
        # 依實際送入 TTS 的發音文字估算字幕片段權重，避免 0.587 等數字
        # 在字幕中只佔 5 個字元、口播卻需要較長時間而造成逐句偏移。
        segment_weights = [
            max(1, len(presentation.pronounce_for_tts(segment)))
            for segment in sub_segments
        ]
        total_chars = sum(segment_weights)
        if total_chars == 0:
            cur_t += dur
            speech_elapsed += dur
            continue

        segment_cur = cur_t
        for index, segment in enumerate(sub_segments):
            sub_txt = re.sub(r'\s+', ' ', re.sub(punct_pat, ' ', segment)).strip()
            if not sub_txt:
                continue

            if index == len(sub_segments) - 1:
                sub_end = cur_t + dur
            else:
                sub_end = segment_cur + dur * (segment_weights[index] / total_chars)

            hl = re.sub(kw_pat, r'{\\b1\\c&H0024BFFF&}\1{\\b0\\c&H00FFFFFF&}', sub_txt)
            if idx == results[-1][0] and index == len(sub_segments) - 1:
                # 最後一句在進入片尾前淡出，避免結尾字幕殘留在片尾畫面。
                hl = r"{\\fad(0,600)}" + hl
            evs.append(f"Dialogue: 0,{fmt_ass_t(segment_cur)},{fmt_ass_t(sub_end)},Default,,315,315,0,,{hl}")
            segment_cur = sub_end

        cur_t += dur
        speech_elapsed += dur
    speech_end_t = cur_t

    if set(slide_start_times) != set(range(1, slide_count + 1)):
        raise RuntimeError(
            "Not all slide anchors were mapped to synthesized dialogue: "
            f"{sorted(slide_start_times)}."
        )
    with open("subs.ass", "w", encoding="utf-8") as f:
        f.write(ass_head + "\n".join(evs))

    fp = get_system_font_path()
    fh = ImageFont.truetype(fp, 60)
    ft = ImageFont.truetype(fp, 51)
    if has_intro_video:
        intro_frame = Image.new(
            "RGB", (MAIN_VIDEO_WIDTH, MAIN_VIDEO_HEIGHT), "#090d16"
        )
        intro_draw = ImageDraw.Draw(intro_frame)
        intro_draw.rectangle((30, 30, 1890, 1050), outline="#fbbf24", width=6)
        intro_draw.rectangle((606, 74, 1314, 782), outline="#fbbf24", width=6)
        intro_draw.line((60, 60, 270, 60), fill="#38bdf8", width=3)
        intro_draw.line((1650, 1020, 1860, 1020), fill="#38bdf8", width=3)
        intro_draw.text(
            (960, 837),
            "幣看趨勢｜比特幣與加密貨幣情報",
            fill="#f8fafc",
            font=fh,
            anchor="mm",
        )
        intro_draw.text(
            (960, 918),
            f"以太喵 ＆ 比特汪・每日市場深度解析（{today_str}）",
            fill="#fbbf24",
            font=ft,
            anchor="mm",
        )
        intro_frame.save("intro_frame.png")

    # 4. 組裝投影片內容清單
    today_fng = mdata["today_fng"]
    yest_fng = mdata["yest_fng"]
    fng_num = mdata["fng_num"]
    sentiment_slide = ""
    if today_fng:
        if yest_fng:
            fng_yesterday = int(yest_fng["value"])
            fng_change = fng_num - fng_yesterday
            fng_direction = "升高" if fng_change > 0 else "降低" if fng_change < 0 else "持平"
            sentiment_slide = (
                f"今日：{fng_num}（{today_fng['value_classification']}）\n"
                f"昨日：{fng_yesterday}，{fng_direction} {abs(fng_change)} 點"
            )
        else:
            sentiment_slide = (
                f"今日：{fng_num}（{today_fng['value_classification']}）"
            )
    else:
        sentiment_slide = ""

    planned_slides = sdata.get("visual_slides") or []
    if planned_slides:
        slides_cfg = [
            (
                item.get("title") or f"分鏡 {index}",
                item.get("accent") or "#fbbf24",
                item.get("body") or "",
                item.get("chart"),
            )
            for index, item in enumerate(planned_slides, 1)
        ]
    if not planned_slides:
        slide_news_details = sdata["slide_news_details"]
        slide_news = sdata["slide_news"]
        news_slides = [
            (
                presentation.display_text(script_writer.clean_slide_title(slide_news_details[index]["slide_title"])),
                "#fbbf24",
                slide_news[index],
                "compare",
            )
            for index in range(3)
        ]
        condition_slides = [
            (f"未來 24 小時（今日至明晨）觀察條件 {index + 1}", "#f472b6", condition, "focus")
            for index, condition in enumerate(sdata["slide_24h_conditions"])
        ]
        slides_cfg = [
            ("今日核心衝突", "#38bdf8", presentation.opening_conflict_body(mdata), "summary"),
        ]
        if show_dca:
            slides_cfg.append(
                ("BTC 長期定投（DCA）模擬帳本成績單", "#fbbf24", sdata["dca_slide_body"], "dca")
            )
        slides_cfg += [
            ("市場情緒｜恐慌與貪婪指數", "#38bdf8", sentiment_slide, "gauge"),
            (
                "BTC 動態｜均線、RSI 與歷史超賣",
                "#38bdf8",
                f"{mdata['s1']}\n{mdata['btc_oversold_report']}",
                "btc_rsi",
            ),
            ("ETH 動態｜日線均線與 RSI", "#a78bfa", mdata["eth_slide"], "dual"),
        ] + news_slides + [
            ("六大主流幣｜報價與指標總表", "#34d399", cc.convert(mdata["coins_summary"]), None),
            ("六大主流幣｜24H 漲跌幅", "#34d399", "即時報價、漲跌幅與 RSI 對照", "bars"),
            (
                "BTC 價格結構與關鍵攻防",
                "#a78bfa",
                f"{mdata['btc_technical_report']}\n{mdata['eth_technical_report']}",
                "btc_structure",
            ),
        ] + condition_slides + [
            ("24小時策略｜先驗證、再行動", "#fbbf24", "核對價格與均線、量能結構及市場情緒。\n依可驗證訊號控管部位，避免追高殺低。", "focus"),
        ]
        dynamic_titles = script_writer.align_slide_titles(
            sdata.get("slide_titles"),
            mdata,
            show_dca,
            sdata.get("slide_news_details"),
            sdata.get("slide_24h_conditions"),
        )
        slides_cfg = [
            (dynamic_titles[index] if index < len(dynamic_titles) else title, color, body, ctype)
            for index, (title, color, body, ctype) in enumerate(slides_cfg)
        ]

    # 5. Playwright 渲染動畫投影片
    slide_durations = calculate_slide_durations(
        slide_start_times, speech_elapsed, intro_video_duration, slide_count, outro_pause
    )
    # 依真實 TTS 子音檔秒數，算出每頁各重點節點的揭示時間點（音畫對齊 <0.1s）。
    slide_reveal_map = compute_slide_reveal_timestamps(
        results, slide_anchor_positions, slide_count, sdata.get("visual_slides")
    )
    # 簡報節點與 TTS 時間必須一對一；不允許缺少對應時退回整頁平均揭示。
    for slide_number, slide in enumerate(sdata.get("visual_slides") or [], 1):
        timeline = slide.get("_body_timeline") or []
        reveal_times = slide_reveal_map.get(slide_number) or []
        if not timeline or len(timeline) != len(reveal_times):
            raise RuntimeError(
                f"第 {slide_number} 張簡報的文字節點與口播時間軸不匹配："
                f"nodes={len(timeline)}, timestamps={len(reveal_times)}；停止輸出錯配影片。"
            )
    spoken_by_index = {idx: line for idx, _fn, line, _dur in results}
    for slide_number, slide in enumerate(sdata.get("visual_slides") or [], 1):
        for node, reveal_at in zip(slide.get("_body_timeline") or [], slide_reveal_map[slide_number]):
            source_line = spoken_by_index.get(node.get("dialogue_index"), "")
            print(
                f"[Slide Sync] S{slide_number} +{reveal_at:.2f}s｜"
                f"畫面：{node.get('text', '')}｜"
                f"對應口播：{source_line[:100]}"
            )
    print(f"[Slide Sync] {slide_count} 張簡報已完成文字節點／TTS 時間一對一驗證。")
    dca_snapshot = mdata.get("dca_snapshot") or {}
    dca_return_pct = dca_snapshot.get("roi_pct")
    if dca_return_pct is None and show_dca:
        dca_return_pct = (dca_data.get("usd_view") or {}).get("roi_pct")
    fng_tone = (
        "negative" if fng_num <= 40 else "positive" if fng_num >= 60 else "neutral"
    ) if fng_num is not None else "neutral"
    ticker_items = [
        {
            "label": "BTC",
            "value": presentation.format_usd(mdata["cur_p"]),
            "detail": f"{mdata['btc_pct']:+.2f}% 24H",
            "tone": "positive" if mdata["btc_pct"] >= 0 else "negative",
        },
        {
            "label": "ETH",
            "value": presentation.format_usd(mdata["spot_prices"]["ETH"]),
            "detail": f"{mdata['eth_pct']:+.2f}% 24H",
            "tone": "positive" if mdata["eth_pct"] >= 0 else "negative",
        },
    ]
    if fng_num is not None:
        ticker_items.append({
            "label": "恐慌貪婪指數",
            "value": str(fng_num),
            "detail": str(today_fng["value_classification"]) if today_fng else "",
            "tone": fng_tone,
        })
    ticker_items.append({
            "label": "DCA 實戰帳本",
            "value": (
                presentation.format_metric(dca_return_pct, "percent")
                if dca_return_pct is not None else "沿用最近紀錄"
            ),
            "detail": (
                f"美元總值 {presentation.format_metric(dca_snapshot.get('current_value', 0), 'price')}"
                if dca_snapshot else "沒有新成交也沿用上次部位"
            ),
            "tone": (
                "neutral" if dca_return_pct is None
                else "positive" if float(dca_return_pct) >= 0 else "negative"
            ),
        })
    mvrv_info = mdata.get("mvrv") or {}
    market_zone = mvrv_info.get("zone") or ""
    slide_insights = {
        "mvrv_available": bool(mvrv_info.get("mvrv_type") == "z_score" and mvrv_info.get("value") is not None),
        "mvrv": presentation.format_metric(mvrv_info["value"], "mvrv") if mvrv_info.get("value") is not None else "",
        "mvrv_name": mvrv_info.get("display_name", "MVRV Z-Score"),
        "zone": market_zone,
        "mvrv_pct": mvrv_info.get("bar_pct", 40),
        "support": presentation.format_metric(mdata["btc_metrics"]["support"], "price"),
        "resistance": presentation.format_metric(mdata["btc_metrics"]["resistance"], "price"),
        "rsi": f"{mdata['btc_rsi']}",
        "sma": (
            f"100日 {presentation.format_metric(float(mdata['ma100d']), 'price')} / "
            f"200日 {presentation.format_metric(float(mdata['ma200d']), 'price')}"
        ),
        "headline": market_zone if market_zone else "先看價格確認",
        "detail": (
            f"帳本 {presentation.format_metric(dca_return_pct, 'percent')}"
            if dca_return_pct is not None else "部位沿用最近一筆有效紀錄"
        ),
    }

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for idx, (title, color, body, ctype) in enumerate(slides_cfg, 1):
                title = presentation.display_text(title)
                body = presentation.display_text(body)
                chart_path = (
                    chart_paths.get("dca") if ctype == "dca"
                    else chart_paths.get("bars") if ctype == "bars"
                    else chart_paths.get("dual") if ctype == "dual"
                    else chart_paths.get("price") if ctype == "btc_structure"
                    else chart_paths.get("rsi") if ctype == "btc_rsi"
                    else None
                )
                planned_item = planned_slides[idx - 1] if planned_slides and idx - 1 < len(planned_slides) else {}
                layout = planned_item.get("layout") or presentation.assign_daily_layout(
                    {"title": title, "chart": ctype, "role": planned_item.get("role", "")},
                    idx - 1,
                )
                if layout == "chart_spotlight" and not (chart_path or ctype == "gauge"):
                    layout = "impact_quote"

                # B-Roll：優先根據「本頁實際播報標題＋內文」即時產生搜尋詞，
                # 不再依賴上游可能不存在的 planned_item["broll_query"]。
                broll_query = presentation.assign_broll_query({
                    "title": title,
                    "body": body,
                    "layout": layout,
                    "role": planned_item.get("role", ""),
                })
                broll_path = None
                if broll_query:
                    print(f"[Pixabay B-Roll] 第 {idx} 頁依口播內容搜尋：{broll_query}")
                    broll_path = broll_engine.fetch_pixabay_broll_reel(
                        broll_query,
                        slide_durations[idx - 1],
                        orientation=broll_engine.HORIZONTAL,
                        clip_seconds=4.0,
                        max_clips=6,
                    )
                    if broll_path:
                        print(
                            f"[Pixabay B-Roll] 第 {idx} 頁已下載素材："
                            f"{os.path.basename(broll_path)}"
                        )
                    else:
                        # Pixabay 是畫面加值素材，不是主片必要依賴。
                        # API 暫時故障、搜尋無結果或下載失敗時，保留本頁原生動態簡報，
                        # 不重複套用舊素材，也不因此中止整支影片。
                        print(
                            f"[Pixabay B-Roll] 第 {idx} 頁未取得素材；"
                            "本頁改用原生動態簡報繼續渲染，不重複舊素材。"
                        )

                if layout == "versus_clash":
                    if "利多" in body or "風險" in body:
                        compare_positive, compare_risk = script_writer.split_news_summary(body)
                    else:
                        body_lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
                        compare_positive = body_lines[0] if body_lines else title
                        compare_risk = body_lines[1] if len(body_lines) > 1 else "若關鍵均線或量能未能確認，短線波動與回撤風險仍在。"
                else:
                    compare_positive, compare_risk = ("", "")

                slide_data = {
                    "label": f"幣看趨勢｜比特幣與加密貨幣情報　{today_str}",
                    "title": title,
                    "highlights": (
                        [] if layout == "versus_clash"
                        else [line for line in body.splitlines() if line.strip()]
                    ),
                    "body": body,
                    "chart_path": chart_path,
                    "chart_type": ctype,
                    "gauge_value": fng_num,
                    "caption": sdata.get("dca_slide_caption", "") if ctype == "dca" else "",
                    "accent": color,
                    "compact": ctype == "dca",
                    "layout": layout,
                    "visual_style": sdata.get("visual_style") or presentation.visual_style_for_format(sdata.get("format_id")),
                    "compare_positive": compare_positive,
                    "compare_risk": compare_risk,
                    "ticker_items": ticker_items,
                    "insights": slide_insights,
                    "insight_labels": {"mvrv": mvrv_info.get("display_name", "MVRV Z-Score")},
                    "broll_path": broll_path,
                    "overlay_duration": max(
                        0.1,
                        slide_durations[idx - 1] - (outro_pause if idx == slide_count else 0.0),
                    ),
                    "reveal_timestamps": slide_reveal_map.get(idx),
                }
                print(
                    f"[Slide Render] {idx}/{slide_count}｜"
                    f"口播對齊時長 {slide_durations[idx - 1]:.2f}s｜"
                    f"Pixabay={'已套用' if broll_path else '無素材'}｜"
                    f"重點揭示 {slide_reveal_map.get(idx, [])}"
                )
                render_animated_slide(
                    idx, slide_data, slide_durations[idx - 1], f"p{idx}.mp4", browser,
                    reveal_timestamps=slide_reveal_map.get(idx),
                )
        finally:
            browser.close()

    # 主片 B-Roll 覆蓋率驗收：有設定 API Key 卻沒有成功素材時，不再靜默輸出全暗底影片。
    broll_stats = broll_engine.get_episode_stats()[broll_engine.HORIZONTAL]
    coverage = (
        broll_stats["success"] / broll_stats["requested"]
        if broll_stats["requested"] else 0.0
    )
    print(
        f"[Pixabay B-Roll] 主片素材統計：成功 {broll_stats['success']}/"
        f"{broll_stats['requested']}｜失敗 {broll_stats['failed']}｜"
        f"缺少金鑰 {broll_stats['missing_key']}｜覆蓋率 {coverage:.0%}"
    )
    # 覆蓋率只作為品質觀察，不作為製片阻擋條件。
    # Pixabay API/金鑰/配額屬外部依賴；失敗時已由每頁原生動態簡報接手。
    if os.environ.get("PIXABAY_API_KEY", "").strip():
        try:
            min_coverage = float(os.environ.get("PIXABAY_MIN_COVERAGE", "0.5"))
        except (TypeError, ValueError):
            min_coverage = 0.5
        if broll_stats["requested"] and coverage < min_coverage:
            print(
                f"[Pixabay B-Roll] 品質警告：覆蓋率 {coverage:.0%}，"
                f"低於參考值 {min_coverage:.0%}；不阻擋主片輸出。"
            )
    elif broll_stats["requested"]:
        print(
            "[Pixabay B-Roll] 品質警告：未設定 PIXABAY_API_KEY；"
            "本集使用原生動態簡報備援，繼續輸出主片。"
        )

    create_outro_frame()
    if has_intro_video:
        frame_count_output = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-count_frames", "-show_entries", "stream=nb_read_frames",
                "-of", "default=noprint_wrappers=1:nokey=1", "info.mp4",
            ]
        ).decode().strip()
        source_frame_count = int(frame_count_output)
        if source_frame_count <= 0:
            raise RuntimeError("info.mp4 does not contain decodable video frames.")
        boomerang_frames = source_frame_count * 2
        intro_filter = (
            "[1:v]setpts=PTS-STARTPTS,"
            "scale=660:660:force_original_aspect_ratio=decrease,"
            "pad=660:660:(ow-iw)/2:(oh-ih)/2,setsar=1,"
            "split=2[forward][backward];"
            "[backward]reverse,setpts=PTS-STARTPTS[reversed];"
            f"[forward][reversed]concat=n=2:v=1:a=0,"
            f"loop=loop=-1:size={boomerang_frames}:start=0,"
            f"fps={VIDEO_FPS},trim=duration=15,setpts=PTS-STARTPTS[animation];"
            f"[0:v]scale={MAIN_VIDEO_WIDTH}:{MAIN_VIDEO_HEIGHT}:flags=lanczos,setsar=1[base];"
            "[base][animation]overlay=630:98:shortest=1,"
            "fade=t=out:st=14:d=1,format=yuv420p[output]"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-loop", "1", "-framerate", str(VIDEO_FPS),
                "-i", "intro_frame.png", "-i", "info.mp4",
                "-filter_complex", intro_filter, "-map", "[output]", "-an",
                "-t", "15", "-r", str(VIDEO_FPS), "-c:v", "libx264",
                "-tune", "stillimage", "-preset", "medium", "-crf", VIDEO_CRF,
                "-pix_fmt", "yuv420p", "intro.mp4",
            ],
            check=True,
        )

    create_outro_video(outro_duration)
    with open("list.txt", "w", encoding="utf-8") as f:
        if has_intro_video:
            f.write("file 'intro.mp4'\n")
        for i in range(1, slide_count + 1):
            f.write(f"file 'p{i}.mp4'\n")
        f.write("file 'outro.mp4'\n")

    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", "base.mp4"], check=True)

    # 6. VTuber 雙人動態與音軌多工合成
    talk_videos = {
        "cat": "cat_vtober.mp4" if os.path.exists("cat_vtober.mp4") else None,
        "dog": "dor_vtober.mp4" if os.path.exists("dor_vtober.mp4") else None,
    }
    speaker_avatar_paths = create_speaker_avatars(talk_videos)
    cat_speaking = "+".join(
        f"between(t,{start:.6f},{end:.6f})"
        for start, end in speaker_intervals["F"]
    ) or "0"
    dog_speaking = "+".join(
        f"between(t,{start:.6f},{end:.6f})"
        for start, end in speaker_intervals["M"]
    ) or "0"
    speech_window = f"between(t,{intro_dur:.6f},{speech_end_t:.6f})"
    mix_voice_with_bed("podcast.mp3", "podcast_bed.mp3", slide_start_times.values())
    mux_command = ["ffmpeg", "-y", "-i", "base.mp4", "-i", "podcast_bed.mp3"]
    input_indexes = {}

    def add_avatar_input(name, path, is_video=False):
        input_index = len(input_indexes) + 2
        if is_video:
            mux_command.extend(["-stream_loop", "-1", "-i", path])
        else:
            mux_command.extend(["-loop", "1", "-framerate", str(VIDEO_FPS), "-i", path])
        input_indexes[name] = input_index
        return input_index

    add_avatar_input("cat_idle", speaker_avatar_paths["cat_idle"])
    add_avatar_input(
        "cat_talk",
        talk_videos["cat"] or speaker_avatar_paths["cat_speaking"],
        is_video=bool(talk_videos["cat"]),
    )
    add_avatar_input("dog_idle", speaker_avatar_paths["dog_idle"])
    add_avatar_input(
        "dog_talk",
        talk_videos["dog"] or speaker_avatar_paths["dog_speaking"],
        is_video=bool(talk_videos["dog"]),
    )
    if any(talk_videos.values()):
        add_avatar_input("circle_mask", speaker_avatar_paths["circle_mask"])
    for speaker in ("cat", "dog"):
        if talk_videos[speaker]:
            add_avatar_input(f"{speaker}_ring", speaker_avatar_paths[f"{speaker}_ring"])

    avatar_filters = ["[0:v]ass=subs.ass[v_sub]"]
    active_speakers = [speaker for speaker in ("cat", "dog") if talk_videos[speaker]]
    if len(active_speakers) == 2:
        avatar_filters.append(
            f"[{input_indexes['circle_mask']}:v]format=gray,split=2"
            "[cat_mask][dog_mask]"
        )
    elif active_speakers:
        speaker = active_speakers[0]
        avatar_filters.append(
            f"[{input_indexes['circle_mask']}:v]format=gray[{speaker}_mask]"
        )
    for speaker in active_speakers:
        input_index = input_indexes[f"{speaker}_talk"]
        avatar_filters.extend(
            [
                f"[{input_index}:v]fps={VIDEO_FPS},"
                "scale=252:252:force_original_aspect_ratio=increase,"
                f"crop=252:252,setsar=1,format=rgba[{speaker}_square]",
                f"[{speaker}_square][{speaker}_mask]alphamerge[{speaker}_talk_circle]",
            ]
        )

    cat_talk_input = (
        "[cat_talk_circle]" if talk_videos["cat"]
        else f"[{input_indexes['cat_talk']}:v]"
    )
    dog_talk_input = (
        "[dog_talk_circle]" if talk_videos["dog"]
        else f"[{input_indexes['dog_talk']}:v]"
    )
    avatar_filters.extend(
        [
            f"[v_sub][{input_indexes['cat_idle']}:v]overlay=x=42:y=817.5:"
            f"enable='{speech_window}*not({cat_speaking})'[v_cat_idle]",
            f"[v_cat_idle]{cat_talk_input}"
            f"overlay=x=42:y='804+6*sin(t*14)':eval=frame:"
            f"enable='{cat_speaking}'[v_cat_talk]",
        ]
    )
    cat_stage = "v_cat_talk"
    if talk_videos["cat"]:
        avatar_filters.append(
            f"[{cat_stage}][{input_indexes['cat_ring']}:v]"
            f"overlay=x=42:y='804+6*sin(t*14)':eval=frame:"
            f"enable='{cat_speaking}'[v_cat_speaking]"
        )
        cat_stage = "v_cat_speaking"
    avatar_filters.append(
        f"[{cat_stage}][{input_indexes['dog_idle']}:v]overlay=x=1653:y=817.5:"
        f"enable='{speech_window}*not({dog_speaking})'[v_dog_idle]"
    )
    avatar_filters.append(
        f"[v_dog_idle]{dog_talk_input}"
        f"overlay=x=1653:y='804+6*sin(t*16)':eval=frame:"
        f"enable='{dog_speaking}'[v_dog_talk]"
    )
    dog_stage = "v_dog_talk"
    if talk_videos["dog"]:
        avatar_filters.append(
            f"[{dog_stage}][{input_indexes['dog_ring']}:v]"
            f"overlay=x=1653:y='804+6*sin(t*16)':eval=frame:"
            f"enable='{dog_speaking}'[v_dog_speaking]"
        )
        dog_stage = "v_dog_speaking"
    avatar_filters.append(f"[{dog_stage}]null[v_out]")
    avatar_filter = ";".join(avatar_filters)
    mux_command.extend(
        [
            "-filter_complex", avatar_filter,
            "-map", "[v_out]", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "medium", "-crf", VIDEO_CRF,
            "-threads", "4", "-r", str(VIDEO_FPS), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
            "-shortest", "output.mp4",
        ]
    )
    subprocess.run(mux_command, check=True)

    # 7. 計算章節時間軸
    actual_video_duration = intro_video_duration + speech_elapsed + outro_pause + outro_duration
    def fmt_chapter(sec):
        sec = max(0, min(int(round(sec)), int(round(actual_video_duration))))
        minutes, seconds = divmod(sec, 60)
        return f"{minutes:02d}:{seconds:02d}"

    chapter_indexes = [1]
    chapter_entries = [(0.0, "主題動畫片頭")] if has_intro_video else []
    for slide_number in range(2, slide_count + 1):
        if (
            round(slide_start_times[slide_number])
            - round(slide_start_times[chapter_indexes[-1]]) >= 10
        ):
            chapter_indexes.append(slide_number)
    for slide_number in chapter_indexes:
        chapter_entries.append(
            (slide_start_times[slide_number], slides_cfg[slide_number - 1][0])
        )
    chapter_entries.append(
        (intro_video_duration + speech_elapsed + outro_pause, "片尾互動與推薦影片")
    )
    chapter_times = [fmt_chapter(start) for start, _ in chapter_entries]
    chapter_lines = "\n".join(
        f"{chapter_times[position]} {title}"
        for position, (_, title) in enumerate(chapter_entries)
    )

    dca_description_section = (
        f"\n\n📊 BTC 長期定投（DCA）實戰帳本：\n{dca_data.get('dca_report', '')}"
        if show_dca else ""
    )
    v_desc = (
        f"歡迎收聽【幣看趨勢｜比特幣與加密貨幣情報】！本集為您彙整 {today_str} 最新市場指標與網路公開重點議題，"
        f"由「以太喵」與「比特汪」帶你透過多空理性打折視角掌握幣圈脈動！頻道以長期持有與紀律DCA為核心，不鼓勵盲目短線或高槓桿交易。\n\n"
        f"⏱️ 本集簡報章節（依{slide_count}張圖卡時間對齊，含12秒動態片尾）：\n{chapter_lines}\n\n"
        f"📊 BTC 核心數據：\n{mdata['s1']}{dca_description_section}\n\n"
        f"📊 ETH 核心數據：\n{mdata['eth_slide']}\n\n"
        f"⚠️ 免責聲明：\n本頻道所有內容均為網路公開資訊與市場數據整理分享，不構成任何形式之投資建議或買賣邀約。加密貨幣市場波動劇烈，投資前請務必自行研究並審慎評估風險。\n\n"
        f"#比特幣 #加密貨幣 #區塊鏈 #BTC #ETH #SOL #技術分析 #均線 #RSI #恐慌指數 #幣看趨勢 #DCA"
    )

    # 8. 製作封面縮圖 thumb.jpg
    hook = _daily_thumb_hook(mdata, sdata)
    pct_fill = "#16a34a" if mdata["btc_pct"] >= 0 else "#dc2626"
    badges = [(f"BTC {mdata['btc_pct']:+.2f}%", pct_fill)]
    mvrv_info = mdata.get("mvrv") or {}
    if mvrv_info.get("value") is not None:
        mvrv_label = mvrv_info.get("display_name", "MVRV")
        badges.append((f"{mvrv_label} {presentation.format_metric(mvrv_info['value'], 'mvrv')}", "#d97706"))
    elif fng_num is not None:
        badges.append((f"恐慌 {int(fng_num)}", "#0369a1"))
    t_img = Image.new("RGB", (MAIN_VIDEO_WIDTH, MAIN_VIDEO_HEIGHT), "#070b14")
    _draw_impact_thumb(
        t_img, hook, badges,
        (1280, 80, 560, 560) if os.path.exists("avatar.png") else None,
    )
    thumb_path = "thumb.jpg"
    t_img.save(thumb_path, "JPEG", quality=92)

    return {
        "output_path": "output.mp4",
        "thumb_path": thumb_path,
        "v_desc": v_desc,
        "chapter_lines": chapter_lines,
        "video_title": sdata["video_title"],
    }


# ── Shorts 9:16 短片影音合成 ──────────────────────────────────────────

from media.shorts_renderer import render_short_video as _render_short_video_impl


def render_short_video(sdata, mdata, config):
    return _render_short_video_impl(
        sdata, mdata, config,
        script_writer=script_writer,
        presentation=presentation,
        broll_engine=broll_engine,
        synth_audio_segment=synth_audio_segment,
        split_short_subtitle_text=split_short_subtitle_text,
        short_subtitle_visual_width=short_subtitle_visual_width,
        highlight_key_numbers=highlight_key_numbers,
        fmt_ass_t=fmt_ass_t,
        keyword_pattern=kw_pat,
        short_video_width=SHORT_VIDEO_WIDTH,
        short_video_height=SHORT_VIDEO_HEIGHT,
        short_design_width=SHORT_DESIGN_WIDTH,
        short_design_height=SHORT_DESIGN_HEIGHT,
        short_output_scale=SHORT_OUTPUT_SCALE,
        video_fps=VIDEO_FPS,
        video_crf=VIDEO_CRF,
    )


def _concat_media(list_name, output_name):
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_name, "-c", "copy", output_name],
        check=True,
    )


def _write_tutorial_thumb(tutorial):
    title = presentation.strip_bracket_tags(
        tutorial.get("title") or tutorial.get("lesson_title") or "成本帶怎麼看"
    )
    hook = _fit_cjk_hook(title, "成本帶怎麼看")
    image = Image.new("RGB", (1280, 720), "#070b14")
    _draw_impact_thumb(
        image, hook,
        [(str(tutorial.get("ep_id") or "深潛"), "#d97706")],
        (860, 36, 360, 360) if os.path.exists("avatar.png") else None,
    )
    image.save("thumb_tutorial.jpg", "JPEG", quality=92)
    return "thumb_tutorial.jpg"


def _tutorial_intro_and_outro(intro_seconds, outro_seconds, outro_pause):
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
            "-vf", f"scale={MAIN_VIDEO_WIDTH}:{MAIN_VIDEO_HEIGHT}:flags=lanczos,fps={VIDEO_FPS},format=yuv420p",
            "-an", "-r", str(VIDEO_FPS), "-c:v", "libx264", "-preset", "medium",
            "-crf", VIDEO_CRF, "-pix_fmt", "yuv420p", "intro.mp4",
        ],
        check=True,
    )
    return intro_dur, has_intro


from media.tutorial_cards import tutorial_card_html as _tutorial_card_html


from media.tutorial_render import record_tutorial_card as _record_tutorial_card_impl


def _record_tutorial_card(browser, index, card, duration, chart_markup, broll_path=None):
    return _record_tutorial_card_impl(
        browser, index, card, duration, chart_markup, broll_path,
        _tutorial_card_html, MAIN_VIDEO_WIDTH, MAIN_VIDEO_HEIGHT, VIDEO_FPS, VIDEO_CRF,
    )


def _mux_tutorial_avatars(video_path, audio_path, output_path, speaker_intervals, intro_dur, speech_end):
    talk_videos = {
        "cat": "cat_vtober.mp4" if os.path.exists("cat_vtober.mp4") else None,
        "dog": "dor_vtober.mp4" if os.path.exists("dor_vtober.mp4") else None,
    }
    assets = create_speaker_avatars(talk_videos)
    cat_speaking = "+".join(
        f"between(t,{start:.6f},{end:.6f})" for start, end in speaker_intervals["F"]
    ) or "0"
    dog_speaking = "+".join(
        f"between(t,{start:.6f},{end:.6f})" for start, end in speaker_intervals["M"]
    ) or "0"
    speech_window = f"between(t,{intro_dur:.6f},{speech_end:.6f})"
    command = ["ffmpeg", "-y", "-i", video_path, "-i", audio_path]
    indexes = {}

    def add_input(name, path, is_video=False):
        indexes[name] = len(indexes) + 2
        if is_video:
            command.extend(["-stream_loop", "-1", "-i", path])
        else:
            command.extend(["-loop", "1", "-framerate", str(VIDEO_FPS), "-i", path])

    add_input("cat_idle", assets["cat_idle"])
    add_input("cat_talk", talk_videos["cat"] or assets["cat_speaking"], bool(talk_videos["cat"]))
    add_input("dog_idle", assets["dog_idle"])
    add_input("dog_talk", talk_videos["dog"] or assets["dog_speaking"], bool(talk_videos["dog"]))
    if any(talk_videos.values()):
        add_input("circle_mask", assets["circle_mask"])
    for speaker in ("cat", "dog"):
        if talk_videos[speaker]:
            add_input(f"{speaker}_ring", assets[f"{speaker}_ring"])
    filters = ["[0:v]ass=tutorial_main.ass[v_sub]"]
    active = [speaker for speaker in ("cat", "dog") if talk_videos[speaker]]
    if len(active) == 2:
        filters.append(f"[{indexes['circle_mask']}:v]format=gray,split=2[cat_mask][dog_mask]")
    elif active:
        filters.append(f"[{indexes['circle_mask']}:v]format=gray[{active[0]}_mask]")
    for speaker in active:
        filters.append(
            f"[{indexes[f'{speaker}_talk']}:v]fps={VIDEO_FPS},"
            "scale=252:252:force_original_aspect_ratio=increase,crop=252:252,setsar=1,format=rgba"
            f"[{speaker}_square];[{speaker}_square][{speaker}_mask]alphamerge[{speaker}_talk_circle]"
        )
    cat_talk = "[cat_talk_circle]" if talk_videos["cat"] else f"[{indexes['cat_talk']}:v]"
    dog_talk = "[dog_talk_circle]" if talk_videos["dog"] else f"[{indexes['dog_talk']}:v]"
    filters.extend([
        f"[v_sub][{indexes['cat_idle']}:v]overlay=x=42:y=817.5:enable='{speech_window}*not({cat_speaking})'[v_cat_idle]",
        f"[v_cat_idle]{cat_talk}overlay=x=42:y='804+6*sin(t*14)':eval=frame:enable='{cat_speaking}'[v_cat_talk]",
    ])
    stage = "v_cat_talk"
    if talk_videos["cat"]:
        filters.append(
            f"[{stage}][{indexes['cat_ring']}:v]overlay=x=42:y='804+6*sin(t*14)':eval=frame:enable='{cat_speaking}'[v_cat_speaking]"
        )
        stage = "v_cat_speaking"
    filters.extend([
        f"[{stage}][{indexes['dog_idle']}:v]overlay=x=1653:y=817.5:enable='{speech_window}*not({dog_speaking})'[v_dog_idle]",
        f"[v_dog_idle]{dog_talk}overlay=x=1653:y='804+6*sin(t*16)':eval=frame:enable='{dog_speaking}'[v_dog_talk]",
    ])
    stage = "v_dog_talk"
    if talk_videos["dog"]:
        filters.append(
            f"[{stage}][{indexes['dog_ring']}:v]overlay=x=1653:y='804+6*sin(t*16)':eval=frame:enable='{dog_speaking}'[v_dog_speaking]"
        )
        stage = "v_dog_speaking"
    filters.append(f"[{stage}]null[v_out]")
    command.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[v_out]", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", VIDEO_CRF,
        "-r", str(VIDEO_FPS), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-shortest", output_path,
    ])
    subprocess.run(command, check=True)


def _render_tutorial_short(tutorial):
    lines = tutorial.get("short_lines") or []
    if len(lines) < 2:
        raise RuntimeError("Tutorial short script is missing dialogue lines.")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(
            lambda item: synth_audio_segment((item[0], (item[1]["role"], item[1]["text"])), "tshort"),
            list(enumerate(lines)),
        ))
    results.sort(key=lambda item: item[0])
    with open("tutorial_short_audio.txt", "w", encoding="utf-8") as handle:
        for _, filename, _, _ in results:
            handle.write(f"file '{filename}'\n")
    _concat_media("tutorial_short_audio.txt", "tutorial_short.mp3")
    duration = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", "tutorial_short.mp3"]
    ).decode().strip())
    events = []
    clock = 0.0
    for _, _, spoken, segment_duration in results:
        clean = presentation.strip_bracket_tags(re.sub(r"[{}\\]", "", spoken))
        chunks = split_short_subtitle_text(clean, max_width=11, shrink_limit=11)
        total_width = sum(short_subtitle_visual_width(chunk) for chunk, _ in chunks) or 1
        segment_time = clock
        for index, (chunk, scale_percent) in enumerate(chunks):
            end = clock + segment_duration if index == len(chunks) - 1 else segment_time + segment_duration * short_subtitle_visual_width(chunk) / total_width
            text = chunk if scale_percent == 100 else f"{{\\fscx{scale_percent}\\fscy{scale_percent}}}{chunk}"
            events.append(
                f"Dialogue: 0,{fmt_ass_t(segment_time)},{fmt_ass_t(end)},Default,,110,110,0,,{text}"
            )
            segment_time = end
        clock += segment_duration
    ass = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\n"
        "PlayResX: 1080\nPlayResY: 1920\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Noto Sans CJK TC,62,&H00FFFFFF,&H000000FF,&H00000000,&H96000000,1,0,0,0,100,100,0,0,1,4,0,2,110,110,420,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        + "\n".join(events)
    )
    with open("tutorial_short.ass", "w", encoding="utf-8") as handle:
        handle.write(ass)
    hook = html.escape(_fit_cjk_hook(tutorial.get("title") or "", "成本帶怎麼看"))
    badge = html.escape(presentation.tutorial_badge(tutorial.get("ep_id", "EP")))
    cards = []
    card_clock = 0.0
    for index, line in enumerate(lines):
        phrase = presentation.fit_complete_phrase(line.get("text"), 6, 18, "先看結構")
        line_duration = (
            float(results[index][3])
            if index < len(results)
            else 0.0
        )
        if line_duration <= 0:
            continue
        cards.append(
            f'<article style="--card-delay:{card_clock:.3f}s;'
            f'--card-duration:{line_duration:.3f}s">'
            f'{html.escape(phrase)}</article>'
        )
        card_clock += line_duration
    def png_data(path):
        with Image.open(path) as image:
            buffer = io.BytesIO()
            image.convert("RGBA").save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode("ascii")

    host_assets = create_speaker_avatars({
        "cat": "cat_vtober.mp4" if os.path.exists("cat_vtober.mp4") else None,
        "dog": "dor_vtober.mp4" if os.path.exists("dor_vtober.mp4") else None,
    })
    hosts = [
        f'<img class="host cat" alt="" src="data:image/png;base64,{png_data(host_assets["cat_idle"])}">',
        f'<img class="host dog" alt="" src="data:image/png;base64,{png_data(host_assets["dog_idle"])}">',
    ]
    talk_sources = {
        "女": png_data(host_assets["cat_speaking"]),
        "男": png_data(host_assets["dog_speaking"]),
    }
    clock = 0.0
    for index, (_, _, _, segment_duration) in enumerate(results):
        role = lines[index].get("role") if index < len(lines) else "男"
        side = "cat" if role == "女" else "dog"
        hosts.append(
            f'<img class="host {side} talk" alt="" src="data:image/png;base64,{talk_sources.get(role, talk_sources["男"])}" '
            f'style="animation-delay:{clock:.3f}s;animation-duration:{max(segment_duration, 0.1):.3f}s">'
        )
        clock += segment_duration
    avatars = "".join(hosts)
    short_broll_path = None
    try:
        short_broll_path = broll_engine.fetch_pixabay_broll_reel(
            presentation.assign_broll_query({
                "title": tutorial.get("title", ""),
                "body": " ".join(str(line.get("text") or "") for line in lines),
                "layout": "",
            }),
            card_clock,
            orientation=broll_engine.VERTICAL,
            clip_seconds=4.0,
            max_clips=12,
        )
    except Exception as error:
        print(f"Tutorial Shorts Pixabay 取得失敗，改用動態背景：{error}")
    if short_broll_path:
        with open(short_broll_path, "rb") as handle:
            short_broll_data = base64.b64encode(handle.read()).decode("ascii")
        short_broll_markup = (
            '<video class="tutorial-broll" autoplay muted playsinline preload="auto" '
            f'src="data:video/mp4;base64,{short_broll_data}"></video>'
        )
    else:
        short_broll_markup = ""
        print("Tutorial Shorts 未取得新直式素材，改用原生動態背景，不中斷製片。")
    short_html = f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><style>
{presentation.GLOBAL_DARK_CSS}
html,body {{ margin:0; width:1080px; height:1920px; overflow:hidden; color:#f8fafc; font-family:'Noto Sans CJK TC',sans-serif; }}
body {{ background:#070b14; }}
body::before {{ content:""; position:absolute; inset:-8%;
  background:radial-gradient(circle at 50% 30%,rgba(56,189,248,.25),transparent 42%),
  linear-gradient(rgba(56,189,248,.08) 1px,transparent 1px),linear-gradient(90deg,rgba(56,189,248,.08) 1px,transparent 1px);
  background-size:auto,48px 48px,48px 48px; animation:flow 14s linear infinite; }}
@keyframes flow {{ to {{ transform:translate3d(48px,24px,0); }} }}
.tutorial-broll {{ position:absolute; inset:0; width:100%; height:100%;
  object-fit:cover; z-index:0; opacity:.76; }}
body::after {{ content:""; position:absolute; inset:0; z-index:1; background:rgba(3,8,18,.14); }}
.badge {{ position:absolute; top:70px; left:50px; right:50px; z-index:2; color:#f59e0b; font-size:40px; font-weight:800; }}
h1 {{ position:absolute; top:160px; left:50px; right:50px; z-index:2; font-size:68px; line-height:1.2; }}
.deck {{ position:absolute; left:50px; right:50px; top:460px; height:900px; z-index:2; }}
article {{ position:absolute; inset:0; display:grid; place-items:center; padding:48px; border-radius:36px;
  background:rgba(15,23,42,.42); border:4px solid #f59e0b; font-size:64px; font-weight:800; text-align:center;
  opacity:0; animation:card var(--card-duration,2s) linear both;
  animation-delay:var(--card-delay,0s); }}
@keyframes card {{
  0% {{ opacity:0; transform:scale(.96); }}
  4%,94% {{ opacity:1; transform:scale(1); }}
  100% {{ opacity:0; transform:scale(.98); }}
}}
.host {{ position:absolute; bottom:90px; z-index:3; width:240px; height:240px; border-radius:50%; object-fit:cover; background:#111827; }}
.host.cat {{ left:150px; }}
.host.dog {{ right:150px; }}
.host.talk {{ opacity:0; animation:speak linear 1; }}
@keyframes speak {{ 0%,100% {{ opacity:1; }} }}
</style></head><body>{short_broll_markup}<div class="badge">{badge}</div><h1>{hook}</h1><div class="deck">{''.join(cards)}</div>{avatars}</body></html>"""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            with tempfile.TemporaryDirectory(prefix="tshort_") as video_dir:
                context = browser.new_context(
                    viewport={"width": 1080, "height": 1920},
                    record_video_dir=video_dir,
                    record_video_size={"width": 1080, "height": 1920},
                )
                page = context.new_page()
                video = page.video
                try:
                    page.set_content(short_html, wait_until="load")
                    page.wait_for_timeout(max(1, round(duration * 1000)))
                finally:
                    context.close()
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-i", video.path(),
                        "-vf", f"fps={VIDEO_FPS},scale=1080:1920:flags=lanczos,format=yuv420p",
                        "-t", f"{duration:.6f}", "-an", "-r", str(VIDEO_FPS),
                        "-c:v", "libx264", "-preset", "medium", "-crf", VIDEO_CRF,
                        "-pix_fmt", "yuv420p", "tutorial_short_visual.mp4",
                    ],
                    check=True,
                )
        finally:
            browser.close()
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", "tutorial_short_visual.mp4", "-i", "tutorial_short.mp3",
            "-vf", "ass=tutorial_short.ass",
            "-c:v", "libx264", "-preset", "medium", "-crf", VIDEO_CRF,
            "-r", str(VIDEO_FPS), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-shortest", "tutorial_short.mp4",
        ],
        check=True,
    )
    return "tutorial_short.mp4", duration


def _write_broadcast_ass(path, timed_lines, start_time):
    """66pt 底部字幕，左右讓開頭像，與每日晨報同一套安全區。"""
    cc = OpenCC("s2twp")
    events = []
    clock = start_time
    for spoken, duration in timed_lines:
        text = presentation.strip_bracket_tags(presentation.display_text(spoken))
        segments = [
            part.strip()
            for part in re.split(r"[，。！？、；：…!?;\n]+", cc.convert(text))
            if part.strip()
        ]
        pieces = []
        for segment in segments:
            if len(segment) > 24:
                pieces.extend(presentation.split_keeping_numbers(segment, 20))
            else:
                pieces.append(segment)
        pieces = [re.sub(r"\s+", " ", piece).strip() for piece in pieces if piece.strip()]
        total_chars = sum(len(piece) for piece in pieces)
        if total_chars == 0 or duration <= 0:
            clock += max(duration, 0)
            continue
        segment_cur = clock
        for index, piece in enumerate(pieces):
            sub_txt = re.sub(r"\s+", " ", re.sub(punct_pat, " ", piece)).strip()
            sub_txt = presentation.strip_bracket_tags(sub_txt)
            if not sub_txt:
                continue
            sub_end = clock + duration if index == len(pieces) - 1 else segment_cur + duration * (len(piece) / total_chars)
            highlighted = re.sub(kw_pat, r"{\\b1\\c&H0024BFFF&}\1{\\b0\\c&H00FFFFFF&}", sub_txt)
            events.append(
                f"Dialogue: 0,{fmt_ass_t(segment_cur)},{fmt_ass_t(sub_end)},Default,,315,315,0,,{highlighted}"
            )
            segment_cur = sub_end
        clock += duration
    header = (
        f"[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {MAIN_VIDEO_WIDTH}\nPlayResY: {MAIN_VIDEO_HEIGHT}\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Noto Sans CJK TC,66,&H00FFFFFF,&H000000FF,&H00000000,"
        "&H99000000,0,0,0,0,100,100,0,0,3,3,0,2,315,315,60,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
    )
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(header + "\n".join(events))


def render_tutorial_episode(tutorial, chart_path, intro_seconds=15, outro_seconds=12, outro_pause=1.5):
    """教學長片：依動態知識卡片數量渲染，搭配雙頭像與片頭片尾。"""
    sections = tutorial.get("sections") or []
    if not 1 <= len(sections) <= 8:
        raise RuntimeError("Tutorial render requires 1 to 8 topic-driven sections.")
    cards = tutorial.get("cards") or presentation.build_tutorial_cards(sections, tutorial)
    if not cards:
        raise RuntimeError("Tutorial script has no spoken lines.")
    print(f"教學分鏡 {len(cards)} 張。")
    flat = []
    for card in cards:
        for line in card.get("lines") or []:
            flat.append((line.get("role") or "男", line.get("text") or ""))
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(
            lambda item: synth_audio_segment((item[0], item[1]), "tseg"),
            list(enumerate(flat)),
        ))
    results.sort(key=lambda item: item[0])
    intro_dur, has_intro = _tutorial_intro_and_outro(intro_seconds, outro_seconds, outro_pause)
    cursor = intro_dur
    speaker_intervals = {"F": [], "M": []}
    card_starts = []
    line_cursor = 0
    card_durations = []
    for card in cards:
        card_starts.append(cursor)
        card_duration = 0.0
        for line in card.get("lines") or []:
            duration = results[line_cursor][3]
            speaker = "F" if line.get("role") == "女" else "M"
            speaker_intervals[speaker].append((cursor, cursor + duration))
            cursor += duration
            card_duration += duration
            line_cursor += 1
        card_durations.append(max(1.0, card_duration))
    speech_end = cursor
    with open("tutorial_audio.txt", "w", encoding="utf-8") as handle:
        if has_intro:
            handle.write("file 'intro_cut.mp3'\n")
        for _, filename, _, _ in results:
            handle.write(f"file '{filename}'\n")
        handle.write("file 'outro_pause.mp3'\n")
        handle.write("file 'outro_music.mp3'\n")
    _concat_media("tutorial_audio.txt", "tutorial.mp3")
    mix_voice_with_bed("tutorial.mp3", "tutorial_bed.mp3", card_starts)
    chart_markup = ""
    if chart_path and os.path.exists(chart_path):
        with open(chart_path, "rb") as chart_file:
            encoded = base64.b64encode(chart_file.read()).decode("ascii")
        chart_markup = f'<img alt="" src="data:image/png;base64,{encoded}">'
    broll_engine.reset_episode_rotation()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            if not broll_engine._api_key():
                print("[Tutorial] 未設定 PIXABAY_API_KEY；改用原生動態背景，不中斷製片。")
            for index, card in enumerate(cards, 1):
                markup = chart_markup if card.get("layout") == "chart" else ""
                query = presentation.assign_broll_query({
                    "title": card.get("title", ""),
                    "body": " ".join(str(card.get(key) or "") for key in ("headline", "myth", "truth")),
                    "layout": "",
                })
                try:
                    broll_path = broll_engine.fetch_pixabay_broll_reel(
                        query,
                        card_durations[index - 1],
                        orientation=broll_engine.HORIZONTAL,
                        clip_seconds=4.0,
                        max_clips=4,
                    )
                except Exception as error:
                    print(f"[Tutorial] 第 {index} 張 Pixabay 素材取得失敗，改用動態背景：{error}")
                    broll_path = None
                if not broll_path:
                    print(f"[Tutorial] 第 {index} 張沒有新 Pixabay 素材，改用動態背景，不重複舊素材。")
                _record_tutorial_card(
                    browser, index, card, card_durations[index - 1], markup, broll_path
                )
        finally:
            browser.close()
    with open("tutorial_video.txt", "w", encoding="utf-8") as handle:
        if has_intro:
            handle.write("file 'intro.mp4'\n")
        for index in range(1, len(cards) + 1):
            handle.write(f"file 'tutorial_p{index}.mp4'\n")
        handle.write("file 'outro.mp4'\n")
    _concat_media("tutorial_video.txt", "tutorial_visual.mp4")
    _write_broadcast_ass(
        "tutorial_main.ass",
        [(spoken, duration) for _, _, spoken, duration in results],
        intro_dur,
    )
    _mux_tutorial_avatars(
        "tutorial_visual.mp4", "tutorial_bed.mp3", "tutorial_main.mp4",
        speaker_intervals, intro_dur, speech_end,
    )
    short_path, short_duration = _render_tutorial_short(tutorial)
    thumb_path = _write_tutorial_thumb(tutorial)
    chapters = [f"00:00 片頭"] if has_intro else []
    for start, card in zip(card_starts, cards):
        chapters.append(f"{int(start) // 60:02d}:{int(start) % 60:02d} {card['title']}")
    return {
        "output_path": "tutorial_main.mp4",
        "short_path": short_path,
        "thumb_path": thumb_path,
        "chapters": chapters,
        "short_duration": short_duration,
    }

