"""每日主影片的腳本時間軸、旁白、投影片與成片合成。"""

import os
import re
import subprocess


def _verify_rendered_video_duration(video_path, expected_duration, tolerance=1.25):
    """Reject a finished MP4 whose readable duration materially differs from its timeline."""
    try:
        expected = float(expected_duration)
        if expected <= 0 or expected != expected or expected == float("inf"):
            raise ValueError("expected video duration must be a positive finite number")
        if not os.path.isfile(video_path) or os.path.getsize(video_path) <= 0:
            raise RuntimeError(f"Rendered video is missing or empty: {video_path}")
        result = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", video_path,
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        actual = float((result.stdout or "").strip())
        if actual <= 0 or actual != actual or actual == float("inf"):
            raise RuntimeError(f"Rendered video has an invalid duration: {actual}")
        difference = abs(actual - expected)
        if difference > max(float(tolerance), 0.0):
            raise RuntimeError(
                "Rendered video duration does not match the narration timeline: "
                f"expected {expected:.2f}s, got {actual:.2f}s "
                f"(difference {difference:.2f}s)"
            )
        return actual
    except (OSError, subprocess.SubprocessError, TypeError, ValueError) as exc:
        raise RuntimeError(f"Unable to verify rendered video duration: {exc}") from exc


def render_main_video(sdata, mdata, dca_data, chart_paths, config, *, dependencies):
    Image = dependencies["Image"]
    ImageDraw = dependencies["ImageDraw"]
    ImageFont = dependencies["ImageFont"]
    OpenCC = dependencies["OpenCC"]
    ThreadPoolExecutor = dependencies["ThreadPoolExecutor"]
    sync_playwright = dependencies["sync_playwright"]
    MAIN_VIDEO_WIDTH = dependencies["MAIN_VIDEO_WIDTH"]
    MAIN_VIDEO_HEIGHT = dependencies["MAIN_VIDEO_HEIGHT"]
    VIDEO_FPS = dependencies["VIDEO_FPS"]
    VIDEO_CRF = dependencies["VIDEO_CRF"]
    kw_pat = dependencies["kw_pat"]
    punct_pat = dependencies["punct_pat"]
    _daily_thumb_hook = dependencies["_daily_thumb_hook"]
    _draw_impact_thumb = dependencies["_draw_impact_thumb"]
    broll_engine = dependencies["broll_engine"]
    calculate_slide_durations = dependencies["calculate_slide_durations"]
    compute_slide_reveal_timestamps = dependencies["compute_slide_reveal_timestamps"]
    create_outro_audio = dependencies["create_outro_audio"]
    create_outro_frame = dependencies["create_outro_frame"]
    create_outro_video = dependencies["create_outro_video"]
    create_speaker_avatars = dependencies["create_speaker_avatars"]
    extract_dialogues_and_slide_anchors = dependencies["extract_dialogues_and_slide_anchors"]
    fmt_ass_t = dependencies["fmt_ass_t"]
    get_system_font_path = dependencies["get_system_font_path"]
    mix_voice_with_bed = dependencies["mix_voice_with_bed"]
    presentation = dependencies["presentation"]
    render_animated_slide = dependencies["render_animated_slide"]
    script_writer = dependencies["script_writer"]
    synth_audio_segment = dependencies["synth_audio_segment"]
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
                        max_clips=12,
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
                        compare_risk = body_lines[1] if len(body_lines) > 1 else ""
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

    # 7. 驗收最終 MP4，避免合成音軌或片段提早結束卻仍回報成功。
    actual_video_duration = intro_video_duration + speech_elapsed + outro_pause + outro_duration
    verified_duration = _verify_rendered_video_duration(
        "output.mp4", actual_video_duration
    )
    print(
        f"Final video duration verified: {verified_duration:.2f}s "
        f"(timeline {actual_video_duration:.2f}s)"
    )

    # 8. 計算章節時間軸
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

    # 9. 製作封面縮圖 thumb.jpg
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

from media.short_renderer import render_short_video as _render_short_video_impl
