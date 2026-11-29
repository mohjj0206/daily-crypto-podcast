"""Shorts 直式短影音腳本、字幕、B-roll 與影音合成。"""


def render_short_video(
    sdata, mdata, config, *, script_writer, presentation, broll_engine,
    synth_audio_segment, split_short_subtitle_text, short_subtitle_visual_width,
    highlight_key_numbers, fmt_ass_t, keyword_pattern, short_video_width,
    short_video_height, short_design_width, short_design_height,
    short_output_scale, video_fps, video_crf,
):
    import base64
    import html
    import io
    import os
    import re
    import subprocess
    import tempfile
    import time
    from concurrent.futures import ThreadPoolExecutor
    from opencc import OpenCC
    from PIL import Image
    from playwright.sync_api import sync_playwright

        sdata, mdata, config, *, script_writer, presentation, broll_engine,
        synth_audio_segment, split_short_subtitle_text, short_subtitle_visual_width,
        highlight_key_numbers, fmt_ass_t, keyword_pattern, short_video_width,
        short_video_height, short_design_width, short_design_height,
        short_output_scale, video_fps, video_crf,
    ):
        is_test = config["is_test"]
        today_str = config["today_str"]
        short_target_chars = 45 if is_test else 230
        short_duration_limit = 15.0 if is_test else 60.0
    
        headline_for_short = script_writer.clean_slide_title(
            sdata.get("editorial_lead")
            or sdata.get("core_conflict")
            or (
                sdata["slide_news_details"][0]["slide_title"]
                if sdata.get("slide_news_details")
                else "今日市場焦點"
            )
        )[:22]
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
    
        short_prompt = f"""你是【幣看趨勢】短影音編劇，請使用下方當日頭條與市場數據，寫一段約{short_target_chars}字的繁體中文雙人快節奏短影音逐字稿。
    【資料依循最高優先級】只能依據下列本次資料及抓取時間，不可使用預訓練記憶補入價格、事件日期或新聞；缺少的指標直接略過，不猜測或編造。
    資料：
    {short_news}
    
    規格：
    1. 正式模式總長約230字，適合1.25倍速配音約45至50秒；測試模式總長約45字，控制在15秒內。
    2. 第一位主持人在開頭3秒內用反直覺問題或數據落差當鉤子。
    3. 全片只聚焦 1 個最值得觀眾理解的核心事件或數據矛盾；BTC／ETH 報價、均線、RSI 或恐慌指數只有在直接解釋這個核心問題時才可使用，不得為了每日例行格式全部塞入。
    4. 口播要形成完整微型敘事：先提出具體問題，再用本次資料中的證據解釋，最後指出一個實際影響或仍待驗證的關鍵；不可只是把長片摘要縮短。
    5. 結尾自然引導觀眾觀看完整市場解析，不得預設或宣稱固定片長；不得誇大、製造假危機或承諾價格方向。
    6. 以「男：」與「女：」自然交替，至少各說一次；只輸出逐字稿，不要標題、註解或 Markdown。"""
    
        if script_writer.reuse_script_enabled():
            raw_short_script = (
                f"男：{headline_for_short}，這是本集最值得追查的核心問題。\n"
                f"女：{short_core_conflict[:70]}。完整證據與反方分析，請看今天的正片。"
            )
            print("[REUSE_SCRIPT] Shorts 使用快取頭條，不呼叫 Gemini。")
        else:
            raw_short_script = script_writer.call_gemini(short_prompt)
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
    
        with ThreadPoolExecutor(max_workers=5) as executor:
            short_segments = list(
                executor.map(
                    lambda item: synth_audio_segment(item, "short_seg"),
                    enumerate(short_dialogues),
                )
            )
        short_segments.sort(key=lambda segment: segment[0])
        short_audio_duration = sum(segment[3] for segment in short_segments)
        if short_audio_duration <= 0 or short_audio_duration > short_duration_limit:
            raise RuntimeError(
                f"Short-video speech duration {short_audio_duration:.2f}s exceeds "
                f"the {short_duration_limit:g}s limit; refusing to cut off speech."
            )
    
        with open("short_audio_list.txt", "w", encoding="utf-8") as audio_list:
            for _, filename, _, _ in short_segments:
                audio_list.write(f"file '{filename}'\n")
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "concat", "-safe", "0",
                "-i", "short_audio_list.txt", "-c", "copy", "short_audio.mp3",
            ],
            check=True,
        )
    
        short_ass_header = (
            "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\n"
            f"PlayResX: {short_video_width}\nPlayResY: {short_video_height}\n\n"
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
        short_subtitle_events = []
        subtitle_time = 0.0
        for _, _, spoken_text, segment_duration in short_segments:
            clean_text = re.sub(r"[{}\\]", "", spoken_text).strip()
            subtitle_chunks = split_short_subtitle_text(clean_text)
            total_width = sum(
                short_subtitle_visual_width(chunk)
                for chunk, _ in subtitle_chunks
            )
            segment_time = subtitle_time
            for index, (chunk, scale_percent) in enumerate(subtitle_chunks):
                chunk_width = short_subtitle_visual_width(chunk)
                subtitle_end = (
                    subtitle_time + segment_duration
                    if index == len(subtitle_chunks) - 1
                    else segment_time + segment_duration * chunk_width / total_width
                )
                highlighted = re.sub(
                    keyword_pattern,
                    r"{\\b1\\c&H0024BFFF&}\1{\\b0\\c&H0000D7FF&}",
                    chunk,
                )
                if scale_percent != 100:
                    highlighted = (
                        f"{{\\fscx{scale_percent}\\fscy{scale_percent}}}{highlighted}"
                    )
                short_subtitle_events.append(
                    f"Dialogue: 0,{fmt_ass_t(segment_time)},{fmt_ass_t(subtitle_end)},"
                    f"Default,,60,60,0,,{highlighted}"
                )
                segment_time = subtitle_end
            subtitle_time += segment_duration
        with open("subs_short.ass", "w", encoding="utf-8") as subtitle_file:
            subtitle_file.write(short_ass_header + "\n".join(short_subtitle_events))
    
        avatar_markup = '<div class="avatar-placeholder">喵・汪</div>'
        if os.path.exists("avatar.png"):
            with Image.open("avatar.png") as avatar:
                avatar_buffer = io.BytesIO()
                avatar.convert("RGBA").resize(
                    (240, 240), Image.LANCZOS
                ).save(avatar_buffer, format="PNG")
            avatar_encoded = base64.b64encode(avatar_buffer.getvalue()).decode("ascii")
            avatar_markup = (
                '<img class="avatar" alt="以太喵與比特汪" '
                f'src="data:image/png;base64,{avatar_encoded}">'
            )
    
        short_highlight_state = {"remaining": 3}
        short_highlights = [
            highlight_key_numbers(headline_for_short[:34], short_highlight_state),
            highlight_key_numbers(script_writer.clean_slide_text(short_core_conflict)[:42], short_highlight_state),
            "完整市場解析，點擊頻道觀看",
        ]
        highlights_markup = "".join(
            f'<li style="--delay:{index * 0.6:.1f}s">{highlight}</li>'
            for index, highlight in enumerate(short_highlights)
        )
        fear_stat = ""
        if today_fng:
            fear_value = html.escape(str(today_fng["value"]))
            fear_classification = html.escape(str(today_fng["value_classification"]))
            fear_stat = (
                f'<div class="stat"><strong>{fear_value}</strong>'
                f"<small>恐懼貪婪・{fear_classification}</small></div>"
            )
    
        # Shorts 9:16 全面優先使用直式實景動態底片。
        short_broll_query = presentation.assign_broll_query({
            "title": headline_for_short,
            "body": short_core_conflict + " " + short_summary,
            "layout": "short_news",
        })
        short_broll_path = broll_engine.fetch_pixabay_broll_reel(
            short_broll_query,
            short_audio_duration,
            orientation=broll_engine.VERTICAL,
            clip_seconds=4.0,
            max_clips=12,
        )
        if not short_broll_path:
            print("[Pixabay B-Roll] Shorts 未取得直式素材，改用既有動態科技背景繼續製作，不中斷成片。")
        short_broll_markup = ""
        if short_broll_path and os.path.exists(short_broll_path):
            try:
                with open(short_broll_path, "rb") as short_broll_file:
                    short_broll_data = base64.b64encode(short_broll_file.read()).decode("ascii")
                short_broll_markup = (
                    '<video class="broll-bg" autoplay muted playsinline preload="auto" '
                    f'src="data:video/mp4;base64,{short_broll_data}"></video>'
                    '<div class="broll-veil"></div>'
                )
            except OSError:
                short_broll_markup = ""
    
        short_html = f"""<!doctype html>
    <html lang="zh-Hant"><head><meta charset="utf-8">
    <meta name="viewport" content="width={short_video_width}, initial-scale=1">
    <style>
    {presentation.dark_css(bool(short_broll_markup))}
    * {{ box-sizing: border-box; }}
    html, body {{ width:{short_video_width}px; height:{short_video_height}px; margin:0; overflow:hidden; }}
    body {{
      position:relative; width:{short_video_width}px; height:{short_video_height}px;
      color:#f8fafc; background:#090d16;
      font-family:'Noto Sans CJK TC',sans-serif;
    }}
    .short-stage {{
      position:relative; width:{short_design_width}px; height:{short_design_height}px;
      overflow:hidden; background:#090d16;
      transform:scale({short_output_scale}); transform-origin:top left;
    }}
    .short-stage::before {{
      position:absolute; inset:-8%; content:""; opacity:.5;
      background:
        radial-gradient(ellipse at 50% 38%,rgba(56,189,248,.2),transparent 40%),
        radial-gradient(ellipse at 20% 75%,rgba(167,139,250,.16),transparent 35%),
        linear-gradient(rgba(56,189,248,.05) 1px,transparent 1px),
        linear-gradient(90deg,rgba(56,189,248,.05) 1px,transparent 1px);
      background-size:auto,auto,42px 42px,42px 42px;
      animation:gridFlow 12s linear infinite;
    }}
    @keyframes gridFlow {{ to {{ transform:translate3d(42px,21px,0); }} }}
    .broll-bg {{
      /* 直式 Pixabay 全螢幕插播，與簡報卡輪流播放。 */
      position:absolute; inset:0; z-index:1; width:100%; height:100%;
      object-fit:cover; opacity:1;
      animation:none;
    }}
     .short-stage.has-broll .brand, .short-stage.has-broll .avatar, .short-stage.has-broll .avatar-placeholder, .short-stage.has-broll .panel {{
      animation:shortSlideInterlude var(--broll-cycle, 18s) linear infinite;
    }}
    @keyframes shortBrollInterlude {{
      0%,68%,94%,100% {{ opacity:0; }}
      72%,90% {{ opacity:1; }}
    }}
    @keyframes shortSlideInterlude {{
      0%,68%,94%,100% {{ opacity:1; }}
      72%,90% {{ opacity:0; }}
    }}
    /* Shorts 同樣採影片為底，主持人與資訊卡不再與 B-roll 互相輪播。 */
    .broll-bg {{ opacity:1 !important; animation:none !important; }}
    .short-stage.has-broll .brand,
    .short-stage.has-broll .avatar,
    .short-stage.has-broll .avatar-placeholder,
    .short-stage.has-broll .panel {{ animation:none !important; }}
    .short-stage.has-broll .panel {{
      background:rgba(15,23,42,.46) !important;
      backdrop-filter:blur(6px);
    }}
    .broll-veil {{ display:none; }}
    .brand {{
      position:absolute; top:24px; width:100%; text-align:center; z-index:3;
      color:#fbbf24; font-size:29px; font-weight:800; letter-spacing:2px;
    }}
    .brand::after {{
      display:block; width:210px; height:3px; margin:10px auto 0;
      background:linear-gradient(90deg,transparent,#38bdf8,transparent); content:"";
    }}
    .avatar {{
      position:absolute; top:78px; left:240px; width:240px; height:240px; z-index:3;
      object-fit:contain; border:3px solid #fbbf24; border-radius:50%;
      box-shadow:0 0 34px rgba(251,191,36,.38); animation:avatarIn .8s ease-out both;
    }}
    .avatar-placeholder {{
      position:absolute; top:78px; left:240px; width:240px; height:240px; z-index:3;
      display:grid; place-items:center; border:3px solid #fbbf24; border-radius:50%;
      color:#fbbf24; background:#111827; font-size:52px;
    }}
    @keyframes avatarIn {{
      from {{ opacity:0; transform:scale(.75); }}
      to {{ opacity:1; transform:scale(1); }}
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
    
    /* Shorts 改為全螢幕素材底片＋短暫文字，不再使用固定大面板。 */
    .short-stage {{ background:transparent !important; }}
    .short-stage::before {{ display:none !important; }}
    .short-stage .brand {{ display:none !important; }}
    .short-stage .panel {{
      position:absolute !important; left:7% !important; right:7% !important;
      top:34% !important; bottom:auto !important; width:auto !important; height:auto !important;
      min-height:0 !important; padding:0 !important; overflow:visible !important;
      border:0 !important; border-radius:0 !important; background:transparent !important;
      box-shadow:none !important; backdrop-filter:none !important;
    }}
    .short-stage .eyebrow {{ display:none !important; }}
    .short-stage .symbol {{
      margin:0 0 18px !important; color:#fff !important;
      font-size:34px !important; text-shadow:0 3px 18px rgba(0,0,0,.9) !important;
      animation:shortTextLife 5s ease both !important;
    }}
    .short-stage .price {{
      margin:0 0 20px !important; color:#fbbf24 !important;
      text-shadow:0 3px 18px rgba(0,0,0,.95) !important;
      animation:shortTextLife 5.5s ease both !important;
    }}
    .short-stage .points {{ text-align:left !important; }}
    .short-stage .points li {{
      margin:12px 0 !important; padding:0 !important; color:#fff !important;
      font-size:25px !important; text-shadow:0 3px 18px rgba(0,0,0,.95) !important;
      animation:shortTextLife 4.8s ease both !important;
      animation-delay:var(--delay) !important;
    }}
    .short-stage .points li::before {{ display:none !important; }}
    @keyframes shortTextLife {{
      0% {{ opacity:0; transform:translateY(18px); }}
      12%,76% {{ opacity:1; transform:translateY(0); }}
      100% {{ opacity:0; transform:translateY(-10px); }}
    }}
    </style></head>
    <body>
    <div class="short-stage{' has-broll' if short_broll_markup else ''}" style="--broll-cycle:{min(18.0, max(8.0, float(15.0 if is_test else short_audio_duration))):.3f}s;">
    {short_broll_markup}
    <header class="brand"></header>
    {avatar_markup}
    <main class="panel">
      <div class="eyebrow"></div>
      <div class="symbol">{html.escape(headline_for_short)}</div>
      <div class="price" style="font-size:36px;line-height:1.2;">{html.escape(short_core_conflict[:16])}</div>
      <ul class="points">{highlights_markup}</ul>
    </main>
    </div>
    <script>
    window.fitShortLayout = () => {{
      const panel = document.querySelector(".panel");
      const points = [...document.querySelectorAll(".points li")];
      for (let attempt = 0; attempt < 12 && panel.scrollHeight > panel.clientHeight + 1; attempt++) {{
        for (const point of points) {{
          const size = parseFloat(getComputedStyle(point).fontSize);
          if (size > 17) point.style.fontSize = `${{size - 1}}px`;
        }}
      }}
      return document.documentElement.scrollWidth <= {short_video_width} &&
        document.documentElement.scrollHeight <= {short_video_height} &&
        panel.scrollHeight <= panel.clientHeight + 1;
    }};
    </script>
    </body></html>"""
    
        render_duration = 15.0 if is_test else short_audio_duration
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                with tempfile.TemporaryDirectory(prefix="short_render_") as video_dir:
                    context = browser.new_context(
                        viewport={"width": short_video_width, "height": short_video_height},
                        device_scale_factor=2,
                        record_video_dir=video_dir,
                        record_video_size={
                            "width": short_video_width,
                            "height": short_video_height,
                        },
                    )
                    page = context.new_page()
                    recording_started_at = time.monotonic()
                    video = page.video
                    try:
                        page.set_content(short_html, wait_until="load")
                        page.evaluate("() => document.fonts.ready.then(() => true)")
                        if not page.evaluate("() => window.fitShortLayout()"):
                            raise ValueError("Short-video HTML exceeds its safe area.")
                        capture_preroll = 0.75
                        page.wait_for_timeout(round(capture_preroll * 1000))
                        capture_offset = time.monotonic() - recording_started_at
                        poster_path = os.path.join(video_dir, "short_poster.png")
                        page.screenshot(path=poster_path)
                        short_tail_record_seconds = max(0.1, render_duration - capture_preroll + 0.25)
                        page.wait_for_timeout(round(short_tail_record_seconds * 1000))
                    finally:
                        context.close()
                    recording_path = video.path()
                    short_tail_duration = max(0.1, render_duration - capture_preroll)
                    short_poster_filter = (
                        f"[0:v]fps={video_fps},scale={short_video_width}:{short_video_height}:flags=lanczos,"
                        f"trim=duration={capture_preroll:.6f},setpts=PTS-STARTPTS,format=yuv420p[poster];"
                        f"[1:v]trim=start={capture_offset:.6f},setpts=PTS-STARTPTS,fps={video_fps},"
                        f"scale={short_video_width}:{short_video_height}:flags=lanczos,"
                        f"tpad=stop_mode=clone:stop_duration={render_duration:.6f},"
                        f"trim=duration={short_tail_duration:.6f},format=yuv420p[tail];"
                        "[poster][tail]concat=n=2:v=1:a=0[v]"
                    )
                    subprocess.run(
                        [
                            "ffmpeg", "-y",
                            "-loop", "1", "-framerate", str(video_fps),
                            "-t", f"{capture_preroll:.6f}", "-i", poster_path,
                            "-i", recording_path,
                            "-filter_complex", short_poster_filter, "-map", "[v]",
                            "-t", f"{render_duration:.6f}", "-an", "-r", str(video_fps),
                            "-c:v", "libx264", "-preset", "medium", "-crf", video_crf,
                            "-pix_fmt", "yuv420p", "short_visual.mp4",
                        ],
                        check=True,
                    )
            finally:
                browser.close()
    
        mux_command = [
            "ffmpeg", "-y", "-i", "short_visual.mp4", "-i", "short_audio.mp3",
            "-vf", "ass=subs_short.ass",
        ]
        if is_test:
            mux_command.extend(["-af", "apad=whole_dur=15", "-t", "15"])
        else:
            mux_command.extend(["-t", f"{short_audio_duration:.6f}"])
        mux_command.extend(
            [
                "-c:v", "libx264", "-preset", "medium", "-crf", video_crf,
                "-r", str(video_fps), "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-shortest", "short.mp4",
            ]
        )
        subprocess.run(mux_command, check=True)
        return "short.mp4"
