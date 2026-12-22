"""Regression checks for readable, animated narration overlays on B-roll."""

import inspect
import unittest

import presentation
import build_minimal_story
from media import main_renderer, slide_capture, slide_renderer
from media import story_capture, story_slides


class SlideReadabilityTests(unittest.TestCase):
    def test_daily_and_ministory_main_captions_use_readable_safe_baselines(self):
        from media import avatar_compositor, broadcast_subtitles, story_subtitles
        daily_subtitles = inspect.getsource(broadcast_subtitles.write_broadcast_ass)
        story_subtitle_builder = inspect.getsource(story_subtitles.build_ass)
        story_main_builder = inspect.getsource(build_minimal_story.render_main_story)
        compositor = inspect.getsource(avatar_compositor.mux_speaker_avatars)
        self.assertIn("round(MAIN_VIDEO_HEIGHT * 0.95)", daily_subtitles)
        self.assertIn("int(main_height) - int(margin_v)", story_subtitle_builder)
        self.assertIn("round(int(MAIN_H) * 0.95)", story_main_builder)
        self.assertIn("_scale_ass_font_sizes(subtitle_path, 0.80)", compositor)
        # 主持尺寸計算移到 host_layout（310px，2026-12-22 放大）
        self.assertIn("* 1.2", inspect.getsource(
            avatar_compositor.host_layout))
        # BorderStyle 3 不透明底襯盒＋邊距 360 避開 310px 主持
        self.assertIn("3,3,0,2,360,360,60,1", daily_subtitles)
        # BorderStyle 3（不透明底框）+ Outline 6 + Shadow 0 + Align 2：
        # 字幕底框提高可讀性，邊距仍 120/120/{margin_v}。
        self.assertIn("3,6,0,2,120,120,{margin_v},1", story_subtitle_builder)

    def test_daily_and_ministory_main_titles_are_reduced_without_changing_layout_families(self):
        daily_renderer = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("font-size:clamp(24px,2.8vw,46px) !important", daily_renderer)
        self.assertIn(".stage .big", story_slides.CINEMATIC_STORY_CSS)
        self.assertIn("font-size:clamp(46px,3.7vw,73px)!important", story_slides.CINEMATIC_STORY_CSS)
        self.assertIn(".stage.layout-quote .big { font-size:clamp(55px,4.7vw,92px)!important; }", story_slides.CINEMATIC_STORY_CSS)

    def test_story_renderer_uses_cinematic_full_frame_scenes_not_generic_cards(self):
        css = story_slides.CINEMATIC_STORY_CSS
        self.assertIn(".stage.has-broll::after", css)
        self.assertIn("background:transparent!important", css)
        self.assertIn("border-radius:0!important", css)
        self.assertIn(".stage.layout-comparison .insights", css)
        self.assertIn(".stage.layout-process .insights", css)
        self.assertIn(".stage.layout-timeline .insights", css)
        self.assertIn(".stage.layout-quote .big", css)
        self.assertIn(".stage.layout-data .lower", css)
        self.assertIn("max-height:78%!important", css)

    def test_story_broll_remains_a_continuous_scene_behind_narration_overlays(self):
        source = inspect.getsource(story_slides._slide_html)
        broll_source = inspect.getsource(story_slides._broll_background_html)
        self.assertIn('loop playsinline', broll_source)
        self.assertIn("broll.loop = true", source)
        self.assertNotIn('broll.style.opacity = "0"', source)
        self.assertNotIn("hideBroll", source)

    def test_story_reveal_is_started_by_capture_timeline_and_cumulatively_keeps_points(self):
        source = inspect.getsource(story_slides._slide_html)
        self.assertIn("window.startRevealTimeline", source)
        self.assertIn('classList.toggle("is-revealed"', source)
        self.assertIn('nodes[i].classList.add("done")', source)

    def test_story_slides_fit_inside_the_upper_eighty_percent_before_recording(self):
        capture_source = inspect.getsource(story_capture.render_slide_video)
        slide_source = inspect.getsource(story_slides._slide_html)
        self.assertIn("top:2% !important", slide_source)
        self.assertIn("max-height:78% !important", slide_source)
        self.assertIn("hasClippedScrollContent", capture_source)
        # Parent content can overflow even when no individual text element does.
        self.assertIn("contentHasInternalOverflow", capture_source)
        self.assertIn("content.scrollHeight > content.clientHeight + 2", capture_source)
        self.assertIn("contentFitRatio", capture_source)
        self.assertIn("content.scrollWidth > content.clientWidth + 2", capture_source)
        self.assertIn("contentWidthFitRatio", capture_source)
        self.assertIn('selector: "content-container"', capture_source)
        self.assertIn("combined child content exceeds clipped container horizontally", capture_source)
        self.assertIn("overflowAxis:", capture_source)
        self.assertIn("scrollWidth: content.scrollWidth", capture_source)
        self.assertIn("if (!changed && attempt >= 2) break", capture_source)
        self.assertIn("overflow:visible", inspect.getsource(story_slides._slide_html))
        self.assertIn("attempt < 16", capture_source)
        self.assertIn("shrinkByRatio", capture_source)
        self.assertIn("ratio * 0.97", capture_source)
        self.assertIn("const floor = minSize(el)", capture_source)
        self.assertIn("Math.max(0.42, Math.min(0.98, ratio * 0.97))", capture_source)
        self.assertIn('el.matches(".big") ? 1.0 : 0.9', capture_source)
        self.assertIn("editorialBaseFontSize", capture_source)
        self.assertIn('const minSize = el => el.matches(".big") ? 20', capture_source)
        self.assertIn("geometryTolerance = 3", capture_source)
        self.assertIn("safeBottom() + geometryTolerance", capture_source)
        self.assertIn("overflowDetails", capture_source)
        self.assertIn("requestAnimationFrame(() => requestAnimationFrame(resolve))", capture_source)
        self.assertIn("STORY_SLIDE_LAYOUT_AUDIT", capture_source)
        self.assertIn("B-Roll 無法載入，改用內建動態簡報背景繼續製片", capture_source)
        self.assertIn("outcome=\"passed\" if (not broll_path or broll_ready) else \"fallback\"", capture_source)
        self.assertIn("video.remove()", capture_source)
        self.assertLess(
            capture_source.index("STORY_SLIDE_LAYOUT_AUDIT"),
            capture_source.index("window.startRevealTimeline"),
        )
    def test_daily_visual_system_has_data_comparison_timeline_and_metric_hierarchy(self):
        from media.slide_design import SLIDE_DESIGN_CSS
        self.assertIn(".editorial-timeline-layout", SLIDE_DESIGN_CSS)
        self.assertIn(".bar-comparison-layout", SLIDE_DESIGN_CSS)
        self.assertIn(".metric-spotlight-value", SLIDE_DESIGN_CSS)
        import script_writer
        prompt_source = inspect.getsource(script_writer)
        self.assertIn("bar_comparison", prompt_source)
        self.assertIn("metric_spotlight", prompt_source)
        self.assertIn("timeline", prompt_source)

    def test_daily_broll_uses_cinematic_full_bleed_not_opaque_cards(self):
        source = inspect.getsource(main_renderer.render_main_video)
        renderer = inspect.getsource(__import__("media.slide_renderer", fromlist=["render_animated_slide"]).render_animated_slide)
        self.assertIn(".slide-stage.has-broll .impact-quote-box", renderer)
        self.assertIn(".slide-stage.has-broll .spotlight-card", renderer)
        self.assertIn("documentaryPush", renderer)
        self.assertIn('autoplay muted loop playsinline', renderer)

    def test_daily_broll_composition_no_longer_defaults_to_side_panel(self):
        source = inspect.getsource(main_renderer.render_main_video)
        self.assertNotIn('"side_panel" if visual_type in ("photo", "infographic")', source)
        self.assertIn('else "full_bleed"', source)
        self.assertIn('planned_item.get("composition") == "split_panel"', source)

    def test_story_capture_audits_real_scene_coverage_and_opaque_card_surfaces(self):
        from media import story_capture
        source = inspect.getsource(story_capture.render_slide_video)
        self.assertIn("visual_scene:", source)
        self.assertIn("media_coverage_ratio", source)
        self.assertIn("content_background_alpha", source)
        self.assertIn("opaque_card_surface", source)
        self.assertIn("cinematic_full_bleed", source)

    def test_ministory_broll_is_full_bleed_unless_a_split_is_explicitly_authored(self):
        source = inspect.getsource(build_minimal_story.render_main_story)
        self.assertIn('"full_bleed"', source)
        self.assertIn('item["page"].get("composition") == "split_panel"', source)
        self.assertNotIn('"side_panel" if prior_broll_layouts', source)

    def test_daily_visual_design_fields_are_translated_into_shared_animated_primitives(self):
        source = inspect.getsource(main_renderer.render_main_video)
        for token in (
            "story_chart =",
            'layout == "bar_comparison"',
            'layout == "metric_spotlight"',
            'layout in {"metric_spotlight", "metric_cards"}',
            'layout in {"timeline", "timeline_steps", "timeline_visual"}',
            'layout == "news_highlight"',
            'layout in {"quote_impact", "impact_quote"}',
            '"chart": story_chart',
            '"metrics": story_metrics',
        ):
            self.assertIn(token, source)

    def test_daily_renderer_installs_shared_motion_engine(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        module_source = inspect.getsource(slide_renderer)
        self.assertIn("from media.slide_motion import MOTION_CSS, build_motion_script", module_source)
        self.assertIn('build_motion_script(dur_sec, "daily"', source)
        capture_source = inspect.getsource(slide_capture.capture_slide_video)
        self.assertIn("window.startPresentationMotion", capture_source)

    def test_timeline_and_comparison_keep_prior_evidence_visible(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn(".editorial-timeline-layout", source)
        self.assertIn(".bar-comparison-layout", source)
        self.assertIn(".metric-spotlight-layout", source)
        self.assertIn("const completed = cumulativeTimeline && i < activeIndex", source)

    def test_new_slide_types_animate_when_their_narration_reveal_becomes_active(self):
        from media import slide_motion
        source = inspect.getsource(slide_motion.build_motion_script)
        self.assertIn(".editorial-timeline-event", source)
        self.assertIn(".comparison-bar-row", source)
        self.assertIn(".metric-spotlight-comparison", source)
        self.assertIn(".comparison-bar-track i", source)
        self.assertIn(".metric-spotlight-value", source)

    def test_daily_layout_recognizes_process_and_fund_flow_topics(self):
        for title in ("資金流向如何傳導", "交易流程解析", "驗證者如何運作"):
            self.assertEqual(presentation.assign_daily_layout({"title": title}), "process_flow")
        self.assertEqual(
            presentation.assign_daily_layout({"title": "驗證流程", "layout": "process_flow"}),
            "process_flow",
        )
        self.assertEqual(
            presentation.assign_daily_layout({
                "title": "資金驗證流程",
                "chart": "summary",
                "role": "thermometer",
            }),
            "process_flow",
        )
        self.assertEqual(
            presentation.assign_daily_layout({"title": "資產變化", "body": "資金先流入交易所，再進入冷錢包"}),
            "process_flow",
        )

    def test_process_layout_is_available_and_flow_steps_reach_the_slide(self):
        pages = build_minimal_story.build_pages({
            "topic_title": "流程測試",
            "slides": [{
                "big": "交易如何完成",
                "layout": "process_flow",
                "flow_steps": ["發起交易", "驗證簽章", "寫入區塊"],
                "lines": ["不應覆蓋流程步驟"],
            }],
        })
        self.assertEqual(pages[1]["layout"], "process_flow")
        self.assertEqual(pages[1]["lines"], ["發起交易", "驗證簽章", "寫入區塊"])
        # Process-layout selection belongs to the layout resolver; _slide_html
        # consumes its resolved variant and exposes it as a CSS class.
        self.assertEqual(
            story_slides.resolve_story_layout_variant(pages[1]),
            "process",
        )
        rendered = story_slides._slide_html(
            pages[1], [0.0, 2.0, 4.0], None, "流程測試", slide_duration=8.0
        )
        self.assertRegex(rendered, r'class="stage layout-process(?: layout-variant-[0-2])?(?: content-(?:dense|long))?"')
        self.assertIn("發起交易", rendered)
        self.assertIn("驗證簽章", rendered)
        self.assertIn("寫入區塊", rendered)

    def test_daily_timeline_reveals_connectors_only_after_next_step(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn('const arrows = Array.from(document.querySelectorAll(".timeline-arrow"))', source)
        self.assertIn('const visible = cumulativeTimeline && activeIndex > index', source)
        self.assertIn('arrow.classList.toggle("is-flow-active", visible)', source)

    def test_daily_timeline_keeps_completed_steps_visible(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn('const cumulativeTimeline = !!document.querySelector(".timeline-steps-layout, .metric-cards-layout, .news-highlight-layout, .editorial-timeline-layout, .bar-comparison-layout, .metric-spotlight-layout")', source)
        self.assertIn('const completed = cumulativeTimeline && i < activeIndex', source)
        self.assertIn('node.classList.add(active ? "is-active" : "is-dimmed")', source)

    def test_daily_timeline_layout_fits_inner_title_and_detail_not_only_outer_card(self):
        renderer_source = inspect.getsource(slide_renderer.render_animated_slide)
        from media.slide_design import SLIDE_DESIGN_CSS
        self.assertIn(".editorial-timeline-title, .editorial-timeline-detail, .editorial-timeline-time", renderer_source)
        self.assertIn("box-sizing:border-box", SLIDE_DESIGN_CSS)
        self.assertIn("word-break:break-word", SLIDE_DESIGN_CSS)

    def test_story_overflow_audit_does_not_treat_visible_card_scroll_extent_as_clipping(self):
        source = inspect.getsource(story_capture.render_slide_video)
        self.assertIn("const hasHorizontalTextOverflow = el =>", source)
        self.assertIn("if (clipsX) return el.scrollWidth > el.clientWidth + 2", source)
        self.assertIn("const textRect = text.getBoundingClientRect()", source)
        self.assertIn("textRect.right > contentRight + 2", source)
        self.assertIn("hasHorizontalTextOverflow(el) || hasVerticalTextOverflow(el)", source)
        # A visible card may have scrollWidth from paint overflow; it is not
        # evidence of clipped text unless its own text span exceeds its box.
        self.assertNotIn("const hasTextBoxOverflow = el =>\\n                el.scrollWidth > el.clientWidth + 2", source)

    def test_story_layout_audit_serializes_with_python_json_and_preserves_chinese(self):
        payload = {"passed": True, "reason": "簡報版面正常"}
        serialized = story_capture._serialize_layout_audit(payload)
        self.assertEqual(__import__("json").loads(serialized), payload)
        self.assertIn("簡報版面正常", serialized)
        self.assertNotIn("\\u7c21", serialized)

    def test_overlay_uses_full_width_centered_layout_and_unclipped_text(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("left:5% !important; right:5% !important", source)
        self.assertIn("text-align:center !important", source)
        self.assertIn("-webkit-line-clamp:unset !important", source)
        self.assertIn("overflow-wrap:anywhere !important", source)
        self.assertIn("font-size:clamp(30px,2.45vw,42px)", source)

    def test_overlay_title_uses_large_responsive_type(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("font-size: clamp(44px, 3.6vw, 66px)", source)
        self.assertIn("border-left: 9px solid #fbbf24", source)

    def test_spoken_content_uses_large_type_and_high_contrast(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("font-size: clamp(32px, 2.65vw, 48px)", source)
        self.assertIn("text-shadow: 0 3px 18px rgba(0,0,0,.98)", source)

    def test_active_content_has_colored_glass_card_treatment(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn(".slide-stage .reveal-node.is-active", source)
        self.assertIn("backdrop-filter: blur(8px)", source)
        self.assertIn("rgba(76,18,36,.91)", source)
        self.assertIn("rgba(6,70,54,.90)", source)

    def test_storyboard_overlay_and_emphasis_are_rendered_safely(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("visual_overlay_markup", source)
        self.assertIn("scene-overlay", source)
        self.assertIn("html.escape(str(slide_data.get(\"overlay_text\")", source)
        self.assertIn("html.escape(str(word).strip())", source)
        self.assertIn("{visual_overlay_markup}", source)
        main_source = inspect.getsource(main_renderer.render_main_video)
        self.assertIn('"overlay_text": planned_item.get("overlay_text")', main_source)
        self.assertIn('"emphasis_words": planned_item.get("emphasis_words")', main_source)

    def test_editorial_prompt_includes_process_flow_and_real_visual_composition(self):
        import inspect
        import script_writer as writer
        source = inspect.getsource(writer)
        self.assertIn("process_flow（有明確先後順序的流程圖）", source)
        self.assertIn("真實事件影片與攝影照片預設必須使用 full_bleed", source)
        self.assertIn('"composition": "full_bleed|split_panel|chart_support|none"', source)
        self.assertNotIn('"composition": "side_panel|full_bleed', source)
        self.assertIn('"motion": "auto|slow_zoom_in', source)
        self.assertIn("連續頁不得使用相同版型", source)

    def test_daily_visual_panels_are_allowed_on_editorial_news_and_metric_slides(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("panel_layout_allowed = (", source)
        self.assertIn('slide_data.get("layout") not in {"chart_spotlight", "bar_comparison", "metric_spotlight"}', source)
        self.assertIn("or bool(not broll_path and notebooklm_slide_path)", source)

    def test_intro_title_uses_fixed_common_brand_identity(self):
        source = inspect.getsource(main_renderer.render_main_video)
        self.assertIn('title="《幣看深潛》"', source)
        self.assertIn('subtitle="以太喵 × 比特汪｜加密資產深度解析"', source)
        self.assertNotIn('title=f"《幣看深潛》｜{intro_topic}"', source)

    def test_shorts_render_one_timed_beat_at_a_time(self):
        source = inspect.getsource(slide_renderer) + inspect.getsource(__import__("media.short_renderer", fromlist=["render_short_video"]).render_short_video)
        self.assertIn('data-start="{item["start_seconds"]:.3f}"', source)
        self.assertIn('beat.classList.toggle("is-active", active)', source)
        self.assertIn('.short-stage .points li.is-active', source)

    def test_daily_renderer_places_real_photo_video_in_editorial_side_panels(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("build_visual_panel_markup", source)
        self.assertIn('composition in {"side_panel", "split_panel"}', source)
        self.assertIn("visual-composition__content", source)
        main_source = inspect.getsource(main_renderer.render_main_video)
        self.assertIn('planned_item.get("composition") == "split_panel"', main_source)
        self.assertIn('"full_bleed"', main_source)

    def test_main_renderer_has_no_obsolete_interlude_state(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertNotIn("@keyframes brollInterlude", source)
        self.assertNotIn("@keyframes slideInterlude", source)
        self.assertIn(".broll-veil", source)  # Static contrast veil, not an interlude or clip-cycle state.
        self.assertNotIn("--broll-cycle", source)

    def test_title_and_active_reveal_remain_visible_until_timeline_advances(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertNotIn("@keyframes spokenTitleLife", source)
        self.assertNotIn("@keyframes contentPopFade", source)
        self.assertNotIn("animation:contentPopFade 4.8s", source)
        self.assertIn("animation:none !important; opacity:1 !important; transform:none !important;", source)

    def test_overflow_fallback_shrinks_text_to_a_readable_floor(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("const minTitleSize = 20", source)
        self.assertIn("const minBodySize = 18", source)
        self.assertIn("shrinkByRatio", source)
        self.assertIn("ratio * 0.97", source)
        self.assertIn("originalSize * 0.45", source)
        self.assertIn("editorialBaseFontSize", source)
        self.assertIn("attempt < 24", source)



    def test_overflow_fit_has_enough_iterations_for_large_headlines(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        # Proportional fitting reaches the required size in a few measured steps.
        self.assertIn("attempt < 24", source)
        self.assertIn("ratio * 0.97", source)
        self.assertIn("const minTitleSize = 20", source)

    def test_capture_reserves_bottom_safe_area_for_active_slide_text(self):
        source = inspect.getsource(slide_capture.capture_slide_video)
        self.assertIn("frame.style.setProperty('height', '80%', 'important');", source)
        self.assertIn("frame.style.setProperty('max-height', '80%', 'important');", source)
        self.assertIn("rect.bottom > frameBox.bottom - 12", inspect.getsource(slide_renderer.render_animated_slide))


    def test_layout_audits_ignore_empty_structural_nodes_but_keep_real_text_media(self):
        daily_capture = inspect.getsource(slide_capture.capture_slide_video)
        daily_renderer = inspect.getsource(slide_renderer.render_animated_slide)
        story_capture_source = inspect.getsource(story_capture.render_slide_video)

        # Empty zero-height placeholders must not be mistaken for cropped text.
        self.assertIn("hasRenderableContent", daily_capture)
        self.assertIn("hasRenderableContent(el)", daily_capture)
        self.assertIn("hasRenderableContent", daily_renderer)
        self.assertIn("hasRenderableContent(item)", daily_renderer)
        self.assertIn("rect.width > 1 && rect.height > 1", daily_renderer)
        self.assertIn('style.visibility !== "hidden"', daily_renderer)
        self.assertIn("isVisibleContent", daily_capture)
        self.assertIn("r.width > 1 && r.height > 1", daily_capture)
        self.assertIn("hasRenderableContent", story_capture_source)
        self.assertIn("visibleTargets().some(el =>", story_capture_source)
        self.assertIn("visibleTargets().length", story_capture_source)
        # Media-only cards still count as visible content and remain audited.
        for source in (daily_capture, daily_renderer, story_capture_source):
            self.assertIn("img, svg, canvas, video", source)

    def test_final_layout_audit_reports_title_overflow_dimensions(self):
        source = inspect.getsource(slide_capture.capture_slide_video)
        self.assertIn("title:rect(title)", source)
        self.assertIn("title_width:", source)
        self.assertIn("title_height:", source)
        self.assertIn("title_below_frame:", source)

    def test_previous_spoken_overlay_is_removed_when_next_point_appears(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn('node.style.setProperty("display", "none", "important");', source)
        self.assertIn('node.style.removeProperty("display");', source)
        self.assertIn('frame.classList.toggle("is-overlay-hidden", !hasActiveOverlay)', source)
        self.assertIn("endTimes[activeIndex]", source)
        self.assertIn("if (!nodes.length || !times.length)", source)
        self.assertIn("const initialIndex = times.length ? 0 : -1", source)
        self.assertNotIn('if (i < activeIndex) node.classList.add("is-dimmed");', source)

    def test_readability_floor_prevents_tiny_auto_shrink(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("const minBodySize = 18", source)
        self.assertIn("const minTitleSize = 20", source)
        self.assertIn("Math.max(lowerBound, size * factor)", source)
        self.assertNotIn("frame.style.transform =", source)
        self.assertIn("visibleItems()", source)


    def test_reveal_nodes_have_finite_end_times_including_the_last_node(self):
        self.assertEqual(
            slide_renderer.build_reveal_end_timestamps([0, 4, 8], 20),
            [4.0, 8.0, 11.2],
        )
        self.assertEqual(
            slide_renderer.build_reveal_end_timestamps([0], 20),
            [3.2],
        )
        self.assertEqual(
            slide_renderer.build_reveal_end_timestamps([0, 9], 10),
            [9.0, 10.0],
        )

    def test_capture_fits_all_reveal_states_inside_the_final_container(self):
        source = inspect.getsource(slide_capture.capture_slide_video)
        self.assertLess(
            source.index("frame.style.setProperty('height', '80%'"),
            source.index("window.prepareSlideLayout"),
        )
        self.assertLess(
            source.index("window.prepareSlideLayout"),
            source.index("window.fitSlideLayout"),
        )
        self.assertIn("failed_state_count", source)
        self.assertIn("fit_layout_result:fitLayoutResult", source)
        self.assertIn("class_name:String(el.className || '').toString()", source)

    def test_slide_templates_do_not_force_fixed_editorial_labels(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)

        for fixed_label in (
            "CORE INSIGHT // 核心洞察",
            "關鍵價位與結構結論",
            "空方論點 ／ 籌碼風險",
            "多方反擊 ／ 支撐依據",
            "情境一：放量突破",
            "情境二：縮量回測",
            "情境三：跌破防守線",
        ):
            self.assertNotIn(fixed_label, source)

    def test_editorial_labels_are_optional_and_escaped(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)

        self.assertIn('slide_data.get("eyebrow")', source)
        self.assertIn('slide_data.get("chart_badge")', source)
        self.assertIn('slide_data.get("compare_positive_label")', source)
        self.assertIn('slide_data.get("compare_risk_label")', source)
        self.assertIn("html.escape", source)

    def test_incomplete_comparison_does_not_invent_a_counterpoint(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        renderer_source = inspect.getsource(main_renderer.render_main_video)

        self.assertIn("not compare_positive or not compare_risk", source)
        self.assertIn('len(body_lines) > 1 else ""', renderer_source)
        self.assertNotIn("若關鍵均線或量能未能確認", renderer_source)


    def test_daily_metric_cards_reserve_bottom_safe_area_for_stretched_active_card(self):
        from media.slide_design import SLIDE_DESIGN_CSS

        self.assertIn(".metric-cards-layout{padding:0 0 20px;box-sizing:border-box}", SLIDE_DESIGN_CSS)
        capture_source = inspect.getsource(slide_capture.capture_slide_video)
        self.assertIn("below_frame:r.bottom > (frame ? frame.getBoundingClientRect().bottom - 12 : innerHeight)", capture_source)
        # Keep the strict 12px frame safety margin; the layout itself must reserve space.


class MiniStoryEditorialDiversityTests(unittest.TestCase):
    def test_layout_audit_uses_the_real_story_slide_composition(self):
        from media.story_slides import resolve_story_layout_variant

        self.assertEqual(resolve_story_layout_variant({"lines": ["一"]}), "quote")
        self.assertEqual(resolve_story_layout_variant({"lines": ["一", "二", "三"]}), "evidence")
        self.assertEqual(resolve_story_layout_variant({"flow_steps": ["一", "二"]}), "process")
        self.assertEqual(resolve_story_layout_variant({"chart": {"points": [{"label": "BTC", "value": 1}]}}), "data")
        self.assertEqual(resolve_story_layout_variant({"metrics": [{"label": "A"}, {"label": "B"}]}), "metrics")

    def test_story_motion_default_is_rotated_across_slides(self):
        from media.slide_motion import resolve_slide_motion

        motions = [resolve_slide_motion(index, None) for index in range(1, 8)]
        self.assertEqual(len(set(motions)), 7)
        self.assertEqual(motions[0], "slow_zoom_in")
        self.assertEqual(motions[1], "pan_left")

    def test_story_shorts_speaker_interval_helper_is_imported(self):
        import inspect
        source = inspect.getsource(build_minimal_story)
        self.assertIn("append_speaker_interval", source.split("from media.timeline import", 1)[1])



class MiniStoryOverflowAuditRegressionTests(unittest.TestCase):
    def test_auto_height_text_line_box_rounding_is_not_vertical_overflow(self):
        source = inspect.getsource(story_capture.render_slide_video)
        self.assertIn("const hasVerticalTextOverflow = el => {", source)
        self.assertIn('const hasMaxHeight = style.maxHeight !== "none";', source)
        self.assertIn("hasInlineHeightConstraint", source)
        self.assertIn("el.scrollHeight > el.clientHeight + 2;", source)
        self.assertIn("hasHorizontalTextOverflow(el) || hasVerticalTextOverflow(el)", source)
        self.assertIn("text.scrollWidth > text.clientWidth + 2", source)
        self.assertIn("if (hasVerticalTextOverflow(el))", source)
        self.assertIn("hasVerticalTextOverflow(el) ? \"vertical\" : \"geometry\"", source)



class MiniStoryNestedTextSizingTests(unittest.TestCase):
    def test_nested_insight_text_is_explicitly_wrappable_and_shrinkable(self):
        source = inspect.getsource(story_capture.render_slide_video)
        self.assertIn("const normalizeTextTargets = () => {", source)
        self.assertIn('el.querySelector(":scope > span")', source)
        self.assertIn('text.style.setProperty("min-width", "0", "important")', source)
        self.assertIn('text.style.setProperty("max-width", "100%", "important")', source)
        self.assertIn('text.style.setProperty("overflow-wrap", "anywhere", "important")', source)
        self.assertIn('text.style.setProperty("word-break", "break-all", "important")', source)
        self.assertIn("textChild:", source)
        self.assertIn("whiteSpace: style.whiteSpace", source)


if __name__ == "__main__":
    unittest.main()
