"""Tests for the shared narration-synchronised slide motion engine."""
import unittest
from media.slide_motion import MOTION_CSS, build_motion_script
from media import story_slides

class SlideMotionTests(unittest.TestCase):
    def test_script_exposes_capture_start_hook_and_mutation_observer(self):
        script = build_motion_script(14, "daily", "pan_left")
        self.assertIn("window.startPresentationMotion", script)
        self.assertIn("MutationObserver", script)
        self.assertIn('record.type !== "attributes" || !started', script)
        self.assertIn('querySelectorAll(".is-active, .active, .is-flow-active")', script)
        self.assertIn("pan_left", script)
        self.assertIn("duration = 14.0", script)

    def test_native_slides_never_receive_automatic_camera_zoom(self):
        script = build_motion_script(120, "daily", "pan_left")
        self.assertIn("const cameraTarget = media", script)
        self.assertNotIn("media || root.querySelector", script)
        self.assertIn('play(cameraTarget, cameraFrames()', script)
        self.assertIn('duration:9000', script)
        self.assertIn('iterations:Math.max(1, Math.ceil(duration / 9))', script)

    def test_story_layouts_use_multiple_content_appropriate_compositions(self):
        from media.story_slides import assign_story_layouts, resolve_story_layout_variant
        slides = [
            {"big": "鏈上數據", "chart": {"points": [{"label": "A", "value": 1}]}},
            {"big": "核心指標", "metrics": [{"label": "TVL", "value": "10", "detail": "USD"}, {"label": "收入", "value": "2", "detail": "USD"}]},
            {"big": "事件演進", "lines": ["2024 年事件", "2025 年事件"]},
            {"big": "雙方差異", "lines": ["一方主張", "另一方主張"]},
            {"big": "核心證據", "lines": ["證據一", "證據二"]},
        ]
        counts = assign_story_layouts(slides)
        self.assertEqual(
            [resolve_story_layout_variant(slide) for slide in slides],
            ["data", "metrics", "timeline", "comparison", "evidence"],
        )
        self.assertGreaterEqual(len(counts), 4)

    def test_story_layouts_have_distinct_kinetic_visual_grammars(self):
        source = story_slides._slide_html(
            {"big": "多空觀點", "layout": "comparison",
             "lines": ["需求可能增加", "供給壓力仍在"]},
            [0.0, 3.0], None, "1", slide_duration=8.0,
        )
        self.assertIn(".layout-comparison .insights::before", source)
        self.assertIn('content:"VS"', source)
        self.assertIn(".layout-comparison .insight:nth-child(even)", source)
        self.assertIn("@keyframes evidenceLift", source)
        self.assertIn("@keyframes chartGrow", source)
        self.assertIn(".layout-timeline .insights::before", source)
        self.assertIn(".layout-quote .headline::before", source)
        self.assertIn(".layout-metrics .metric-card:first-child", source)

    def test_explicit_editorial_layout_is_not_overwritten_by_generic_evidence_fallback(self):
        from media.story_slides import resolve_story_layout_variant
        self.assertEqual(
            resolve_story_layout_variant({"big": "核心觀點", "layout": "quote",
                                          "lines": ["證據一", "證據二"]}),
            "quote",
        )
        self.assertEqual(
            resolve_story_layout_variant({"big": "多空比較", "layout": "comparison",
                                          "lines": ["多頭", "空頭"]}),
            "comparison",
        )
        self.assertEqual(
            resolve_story_layout_variant({"big": "事件演進", "layout": "timeline_steps",
                                          "lines": ["第一階段", "第二階段"]}),
            "timeline",
        )

    def test_story_broll_uses_repeating_camera_cycles_on_long_slides(self):
        script = build_motion_script(60, "story", "pan_left")
        self.assertIn('mode === "story" ? {', script)
        self.assertIn("duration:9000", script)
        self.assertIn("iterations:Math.max(1, Math.ceil(duration / 9))", script)
        daily_script = build_motion_script(60, "daily", "pan_left")
        self.assertIn("duration:18000", daily_script)
        self.assertIn("iterations:Math.max(1, Math.ceil(duration / 18))", daily_script)

    def test_script_animates_charts_metrics_and_process_layouts(self):
        script = build_motion_script(18, "story", "auto")
        for selector in (".chart-bar", ".metric-value", ".metric-card",
                         ".timeline-card", ".step-node", ".chart-row"):
            self.assertIn(selector, script)
        self.assertIn("strokeDashoffset", script)
        self.assertIn("scale(1.12)", script)
        self.assertIn("animation.playbackRate = window.__slideTimeScale || 1", script)

    def test_story_motion_waits_for_timed_reveal_before_animating_metrics(self):
        script = build_motion_script(18, "story", "auto")
        self.assertIn('mode === "story" ? []', script)
        self.assertIn('el.classList.contains("is-revealed")', script)

    def test_script_sanitizes_duration_mode_and_motion(self):
        script = build_motion_script("bad", "unknown", "teleport")
        self.assertIn("duration = 12.0", script)
        self.assertIn('mode = "daily"', script)
        self.assertIn('motionHint = "slow_zoom_in"', script)
        self.assertIn("duration = 600.0", build_motion_script(9999))

    def test_mini_story_process_flow_html_uses_shared_motion_engine(self):
        html_doc = story_slides._slide_html(
            {
                "big": "交易如何完成",
                "layout": "process_flow",
                "flow_steps": ["發起交易", "驗證簽章", "寫入區塊"],
                "lines": ["一般摘要"],
            },
            [0.0, 3.0, 6.0],
            None,
            "1",
            slide_duration=9.0,
        )
        self.assertIn('class="stage layout-process', html_doc)
        self.assertIn("發起交易", html_doc)
        self.assertIn("驗證簽章", html_doc)
        self.assertIn("寫入區塊", html_doc)
        self.assertIn("window.startPresentationMotion", html_doc)

    def test_camera_motion_and_transition_are_resolved_deterministically(self):
        from media.slide_motion import resolve_slide_motion, resolve_slide_transition
        self.assertEqual(
            [resolve_slide_motion(index) for index in range(1, 6)],
            ["slow_zoom_in", "pan_left", "slow_zoom_out", "pan_right", "parallax"],
        )
        # 轉場依段落邏輯（合理性 (j)）：非章節邊界一律硬切，不再依幕號輪替。
        self.assertEqual(
            [resolve_slide_transition(index) for index in range(1, 5)],
            ["cut", "cut", "cut", "cut"],
        )
        self.assertEqual(resolve_slide_motion(4, "pan_down"), "pan_down")
        self.assertEqual(resolve_slide_transition(4, "cut"), "cut")
        self.assertEqual(
            resolve_slide_transition(4, chapter_boundary=True, chapter_index=1), "fade")
        self.assertEqual(
            resolve_slide_transition(4, chapter_boundary=True, chapter_index=2), "dissolve")
        self.assertEqual(
            resolve_slide_transition(4, chapter_boundary=True, relation="contrast"), "wipe")
        self.assertEqual(
            resolve_slide_transition(4, chapter_boundary=True, relation="time"), "fade")

    def test_auto_motion_and_transition_use_the_actual_slide_index(self):
        expected_motions = ["slow_zoom_in", "pan_left", "slow_zoom_out", "pan_right"]
        for index, motion in enumerate(expected_motions, 1):
            script = build_motion_script(12, "daily", "auto", "auto", index=index)
            self.assertIn(f'motionHint = "{motion}"', script)
            self.assertIn('transitionHint = "cut"', script)
        boundary_script = build_motion_script(
            12, "daily", "auto", "auto", index=5,
            chapter_boundary=True, relation="contrast")
        self.assertIn('transitionHint = "wipe"', boundary_script)

    def test_transition_animation_targets_content_without_fading_broll_background(self):
        script = build_motion_script(14, "daily", "pan_left", "wipe")
        self.assertIn('transitionHint = "wipe"', script)
        self.assertIn('root.querySelector(".frame, .lower, main")', script)
        self.assertIn('clipPath:"inset(0 100% 0 0)"', script)
        self.assertIn('transitionHint !== "cut"', script)

    def test_css_respects_reduced_motion(self):
        self.assertIn("prefers-reduced-motion: reduce", MOTION_CSS)
        self.assertIn("will-change: transform", MOTION_CSS)

if __name__ == "__main__":
    unittest.main()
