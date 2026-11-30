"""常青教學長片的流程協調與成片輸出。"""


from media.timeline import NarrationTimeline
from media.broll_policy import fetch_broll_reel
from media.ffmpeg_utils import verify_media_output


def render_tutorial_episode(
    tutorial, chart_path, intro_seconds=15, outro_seconds=12, outro_pause=1.5, *, dependencies
):
    import base64
    import os
    from concurrent.futures import ThreadPoolExecutor
    sync_playwright = dependencies["sync_playwright"]
    presentation = dependencies["presentation"]
    broll_engine = dependencies["broll_engine"]
    synth_audio_segment = dependencies["synth_audio_segment"]
    tutorial_intro_and_outro = dependencies["tutorial_intro_and_outro"]
    concat_media = dependencies["concat_media"]
    mix_voice_with_bed = dependencies["mix_voice_with_bed"]
    record_tutorial_card = dependencies["record_tutorial_card"]
    write_broadcast_ass = dependencies["write_broadcast_ass"]
    mux_tutorial_avatars = dependencies["mux_tutorial_avatars"]
    render_tutorial_short = dependencies["render_tutorial_short"]
    write_tutorial_thumb = dependencies["write_tutorial_thumb"]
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
    intro_dur, has_intro = tutorial_intro_and_outro(intro_seconds, outro_seconds, outro_pause)
    narration_timeline = NarrationTimeline(start_time=intro_dur)
    speaker_intervals = narration_timeline.speaker_intervals
    card_starts = []
    line_cursor = 0
    card_durations = []
    for card in cards:
        card_starts.append(narration_timeline.cursor)
        card_duration = 0.0
        for line in card.get("lines") or []:
            duration = results[line_cursor][3]
            speaker = "F" if line.get("role") == "女" else "M"
            segment_start, segment_end = narration_timeline.append(speaker, duration)
            card_duration += segment_end - segment_start
            line_cursor += 1
        card_durations.append(max(1.0, card_duration))
    speech_end = narration_timeline.cursor
    with open("tutorial_audio.txt", "w", encoding="utf-8") as handle:
        if has_intro:
            handle.write("file 'intro_cut.mp3'\n")
        for _, filename, _, _ in results:
            handle.write(f"file '{filename}'\n")
        handle.write("file 'outro_pause.mp3'\n")
        handle.write("file 'outro_music.mp3'\n")
    concat_media("tutorial_audio.txt", "tutorial.mp3")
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
                    broll_path = fetch_broll_reel(broll_engine,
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
                record_tutorial_card(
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
    write_broadcast_ass(
        "tutorial_main.ass",
        [(spoken, duration) for _, _, spoken, duration in results],
        intro_dur,
    )
    mux_tutorial_avatars(
        "tutorial_visual.mp4", "tutorial_bed.mp3", "tutorial_main.mp4",
        speaker_intervals, intro_dur, speech_end,
    )
    expected_main_duration = speech_end + outro_pause + outro_seconds
    main_duration = verify_media_output(
        "tutorial_main.mp4",
        expected_duration=expected_main_duration,
        tolerance=1.25,
        require_audio=True,
    )
    print(f"[Tutorial Render QA] 主片通過：{main_duration:.2f}s")
    short_path, short_duration = render_tutorial_short(tutorial)
    short_duration = verify_media_output(
        short_path,
        expected_duration=short_duration,
        tolerance=0.5,
        require_audio=True,
    )
    print(f"[Tutorial Render QA] Shorts 通過：{short_duration:.2f}s")
    thumb_path = write_tutorial_thumb(tutorial)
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
