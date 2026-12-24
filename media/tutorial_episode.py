"""常青教學長片的流程協調與成片輸出。"""


from media.production_plan import ProductionPlan
from media.tts import CHANNEL_TTS_PROFILE, write_voice_delivery_audit
from media.episode_assembly import assemble_episode_segments
from media.ffmpeg_utils import concat_media
from media.timeline import NarrationTimeline
from media.storyboard import normalize_scene
from media.broll_policy import format_broll_attribution
from scripts.orchestrator import require_publish_ready


def render_tutorial_episode(
    tutorial, chart_path, intro_seconds=8, outro_seconds=12, outro_pause=1.5, *, dependencies
):
    import base64
    import os
    sync_playwright = dependencies["sync_playwright"]
    presentation = dependencies["presentation"]
    broll_engine = dependencies["broll_engine"]
    production_core = dependencies["production_core"]
    synth_audio_segment = dependencies["synth_audio_segment"]
    tutorial_intro_and_outro = dependencies["tutorial_intro_and_outro"]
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
    # 圖卡意義閘門（Mo 2026-12-18）：教學卡上卡文字全查，
    # reasons 隨 rendered 進 publish bundle，公開時複核擋下。
    from media.meaning_gate import (
        cards_reasons, env_privacy, tutorial_cards_to_cards)
    _meaning_reasons = cards_reasons(
        tutorial_cards_to_cards(cards), "tutorial")
    if _meaning_reasons:
        _msg = ("[Meaning Gate] tutorial 圖卡意義閘門未過："
                + "；".join(_meaning_reasons))
        if env_privacy() == "public":
            raise RuntimeError(_msg + "（擋公開）")
        print(_msg + "（不公開驗收放行，公開前必須修正）")
    production_plan = ProductionPlan.from_tutorial(tutorial, cards)
    production_core.begin_episode(plan=production_plan)
    main_broll_scope = production_core.begin_broll_output("main")
    print(f"教學分鏡 {len(cards)} 張。")
    flat = []
    for card in cards:
        for line in card.get("lines") or []:
            flat.append((line.get("role") or "男", line.get("text") or ""))
    results = production_core.synthesize_segments(
        enumerate(flat),
        lambda item: synth_audio_segment(
            (item[0], item[1]), "tseg", voice_profile=CHANNEL_TTS_PROFILE
        ),
        max_workers=5,
        context="Tutorial Main",
    )
    write_voice_delivery_audit(
        "tutorial_voice_delivery_audit.json",
        "tutorial",
        flat,
        results,
        CHANNEL_TTS_PROFILE,
        presentation.infer_emotion,
    )
    intro_dur, has_intro = tutorial_intro_and_outro(intro_seconds, outro_seconds, outro_pause)
    narration_timeline = NarrationTimeline(start_time=intro_dur)
    speaker_intervals = narration_timeline.speaker_intervals
    card_starts = []
    line_cursor = 0
    card_durations = []
    for card in cards:
        lines = card.get("lines") or []
        card_timeline = narration_timeline.append_group([
            (line.get("role") or "男", results[line_cursor + offset][3])
            for offset, line in enumerate(lines)
        ])
        card_starts.append(card_timeline["start"])
        line_cursor += len(lines)
        card_durations.append(max(1.0, card_timeline["end"] - card_timeline["start"]))
    speech_end = narration_timeline.cursor
    narration_segments = []
    narration_cursor = float(intro_dur)
    for index, (dialogue_index, _filename, spoken_text, segment_duration) in enumerate(results, 1):
        role = flat[int(dialogue_index)][0]
        narration_segments.append({
            "segment": index, "speaker": role,
            "start_seconds": round(narration_cursor, 3),
            "end_seconds": round(narration_cursor + float(segment_duration), 3),
            "text": spoken_text,
        })
        narration_cursor += float(segment_duration)
    audio_segments = (
        (["intro_cut.mp3"] if has_intro else [])
        + [filename for _, filename, _, _ in results]
        + ["outro_pause.mp3", "outro_music.mp3"]
    )
    production_core.assemble_audio_segments(
        audio_segments,
        "tutorial_audio.txt",
        "tutorial.mp3",
        absolute_paths=False,
        context="Tutorial Main",
    )
    chart_markup = ""
    if chart_path and os.path.exists(chart_path):
        with open(chart_path, "rb") as chart_file:
            encoded = base64.b64encode(chart_file.read()).decode("ascii")
        chart_markup = f'<img alt="" src="data:image/png;base64,{encoded}">'
    tutorial_visual_timeline = []
    if has_intro and intro_dur > 0:
        tutorial_visual_timeline.append({
            "segment": "intro", "start_seconds": 0.0,
            "end_seconds": round(intro_dur, 3), "duration_seconds": round(intro_dur, 3),
            "orientation": "horizontal", "source": "native_fallback",
            "title": "教學片頭", "layout": "intro",
        })
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            if not production_core.has_broll_api_key():
                print("[Tutorial] 未設定 PIXABAY_API_KEY；改用原生動態背景，不中斷製片。")
            for index, card in enumerate(cards, 1):
                markup = chart_markup if card.get("layout") == "chart" else ""
                query = presentation.assign_broll_query({
                    "title": card.get("title", ""),
                    "body": " ".join(str(card.get(key) or "") for key in ("headline", "myth", "truth")),
                    "layout": "",
                })
                inferred_type = {
                    "chart": "chart", "steps": "broll",
                    "compare": "broll",
                }.get(str(card.get("layout") or ""), "broll")
                scene = normalize_scene(
                    {**card, "visual_type": card.get("visual_type") or inferred_type},
                    index, fallback_query=query,
                )
                card.update(scene)
                query = scene["visual_query"] or query
                preferred_image_types = ("photo",)
                try:
                    broll_path = production_core.resolve_scene_asset(
                        query, card_durations[index - 1], broll_engine.HORIZONTAL,
                        clip_seconds=4.0, max_clips=4,
                        image_types=preferred_image_types,
                        motion=scene["motion"], context=f"Tutorial card {index}",
                    )
                except Exception as error:
                    print(f"[Tutorial] 第 {index} 張 Pixabay 素材取得失敗，改用動態背景：{error}")
                    broll_path = None
                if not broll_path:
                    print(f"[Tutorial] 第 {index} 張沒有新 Pixabay 素材，改用動態背景，不重複舊素材。")
                card_start = float(card_starts[index - 1])
                card_duration = float(card_durations[index - 1])
                tutorial_visual_timeline.append({
                    "segment": index,
                    "start_seconds": round(card_start, 3),
                    "end_seconds": round(card_start + card_duration, 3),
                    "duration_seconds": round(card_duration, 3),
                    "orientation": "horizontal",
                    "source": "Pixabay" if broll_path else "native_fallback",
                    "query": query,
                    "visual_type": scene["visual_type"],
                    "composition": scene["composition"],
                    "motion": scene["motion"],
                    "title": str(card.get("title") or f"教學重點 {index}"),
                    "slide_text": " ".join(str(card.get(key) or "") for key in ("title", "headline", "myth", "truth", "body"))
                        + " " + " ".join(str(line.get("text") or "") for line in lines),
                    "layout": str(card.get("layout") or "tutorial_card"),
                })
                production_core.render_scene(
                    f"tutorial-{index:03d}",
                    lambda: record_tutorial_card(
                        browser, index, card, card_duration, markup, broll_path
                    ),
                    output_path=f"tutorial_p{index}.mp4",
                    context="tutorial_main",
                )
        finally:
            browser.close()
    tutorial_segments = []
    if has_intro:
        tutorial_segments.append(("intro.mp4", None))
    tutorial_segments.extend(
        (f"tutorial_p{index}.mp4", None)
        for index in range(1, len(cards) + 1)
    )
    tutorial_segments.append(("outro.mp4", None))
    assemble_episode_segments(
        tutorial_segments, "tutorial_video.txt", "tutorial_visual.mp4",
        label="Tutorial main visual", concat=concat_media,
    )
    tutorial_subtitle_timeline = write_broadcast_ass(
        "tutorial_main.ass",
        [(spoken, duration) for _, _, spoken, duration in results],
        intro_dur,
    )
    tutorial_reaction_events = []
    tutorial_cursor = float(intro_dur)
    for dialogue_index, _filename, spoken_text, duration in sorted(results, key=lambda item: item[0]):
        segment_end = tutorial_cursor + float(duration)
        tutorial_reaction_events.append({
            "start_seconds": tutorial_cursor,
            "end_seconds": segment_end,
            "text": spoken_text,
        })
        tutorial_cursor = segment_end
    expected_main_duration = speech_end + outro_pause + outro_seconds
    finalized_main = production_core.finalize_narrated_output(
        speech_path="tutorial.mp3",
        mixed_audio_path="tutorial_bed.mp3",
        transition_times=card_starts,
        base_video_path="tutorial_visual.mp4",
        output_video_path="tutorial_main.mp4",
        subtitle_path="tutorial_main.ass",
        speaker_intervals=speaker_intervals,
        speech_start=intro_dur,
        speech_end=speech_end,
        expected_duration=expected_main_duration,
        mix_audio=mix_voice_with_bed,
        mux_video=lambda **kwargs: mux_tutorial_avatars(
            kwargs["base_video_path"], kwargs["audio_path"], kwargs["output_path"],
            kwargs["speaker_intervals"], kwargs["speech_start"], kwargs["speech_end"],
            reaction_intervals=kwargs["reaction_intervals"],
        ),
        subtitle_events=tutorial_reaction_events,
        reaction_report_path="tutorial_host_reactions.json",
        output_label="Tutorial Main",
        reaction_report_pipeline="tutorial_main",
        tolerance=2.5,
    )
    main_duration = finalized_main["verified_duration"]
    print(f"[Tutorial Render QA] 主片通過：{main_duration:.2f}s")
    outro_start = speech_end
    outro_duration_total = max(0.0, expected_main_duration - outro_start)
    if outro_duration_total > 0:
        tutorial_visual_timeline.append({
            "segment": "outro", "start_seconds": round(outro_start, 3),
            "end_seconds": round(expected_main_duration, 3),
            "duration_seconds": round(outro_duration_total, 3),
            "orientation": "horizontal", "source": "native_fallback",
            "title": "教學片尾", "layout": "outro",
        })
    production_core.write_broll_output_report(
        "tutorial_broll_manifest.json", scope=main_broll_scope,
        report_pipeline="tutorial_main",
        timeline=tutorial_visual_timeline,
        extra={
            "output_path": "tutorial_main.mp4",
            "expected_output_duration": round(expected_main_duration, 3),
            "verified_output_duration": round(main_duration, 3),
            "timeline_source": "NarrationTimeline card groups + intro/outro durations",
            "narration_segments": narration_segments,
            "subtitle_timeline": tutorial_subtitle_timeline,
            "subtitle_window": {
                "start_seconds": round(float(intro_dur), 3),
                "end_seconds": round(float(speech_end), 3),
            },
        },
    )
    production_core.audit_outputs(
        "tutorial_broll_manifest.json",
        {"main": {"path": "tutorial_main.mp4", "expected_duration": expected_main_duration,
                  "tolerance": 2.5}},
    )
    short_validation = {}
    short_result = production_core.render_optional_output(
        lambda: render_tutorial_short(tutorial, production_core=production_core),
        "tutorial_short.mp4",
        "Tutorial Shorts",
        validate=lambda result: short_validation.update(
            duration=production_core.validate_output(
                result[0], "tutorial shorts",
                expected_duration=result[1], tolerance=0.5,
                expected_dimensions=(1080, 1920),
            )
        ),
        cleanup_paths=("tutorial_short.mp4", "tutorial_short_visual.mp4"),
    )
    if short_result is None:
        short_path = None
        short_duration = 0.0
    else:
        short_path = short_result[0]
        short_duration = short_validation["duration"]
        print(f"[Tutorial Render QA] Shorts 通過：{short_duration:.2f}s")
    episode_broll_report = production_core.write_broll_episode_report(
        "tutorial_broll_episode.json",
        extra={"main_output": "tutorial_main.mp4", "short_output": short_path},
    )
    production_core.write_broll_audit_report(
        "tutorial_broll_audit.json", episode_broll_report
    )
    # The preview/release bundle consumes this canonical ProductionCore report.
    production_core.write_broll_episode_report(
        "tutorial_broll_manifest.json",
        extra={
            "main_output": "tutorial_main.mp4",
            "short_output": short_path,
            "scopes": ["main", "short"],
        },
    )
    tutorial_broll_credits = format_broll_attribution(
        production_core.get_broll_manifest()
    )
    require_publish_ready("production_qa_report.json", pipeline="tutorial",
                          privacy_status=env_privacy())
    # 版型跨集輪替（Mo 2026-12-18）：主片完成後寫入 tutorial
    # 歷史，下一課 choose_for_line 避開近集 combo。is_test 未傳
    # 時讀 TEST_MODE；失敗不擋片。
    from media.presentation_capability import (
        record_line_episode_best_effort, taipei_now_key)
    record_line_episode_best_effort(
        "tutorial",
        f"tutorial-{tutorial.get('ep_id') or 'EP'}"
        f"-{taipei_now_key()[:10]}")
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
        "broll_credits": tutorial_broll_credits,
        "meaning_gate_reasons": _meaning_reasons,
    }
