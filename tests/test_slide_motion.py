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

    def test_script_animates_charts_metrics_and_process_layouts(self):
        script = build_motion_script(18, "story", "auto")
        for selector in (".chart-bar", ".metric-value", ".metric-card",
                         ".timeline-card", ".step-node", ".chart-row"):
            self.assertIn(selector, script)
        self.assertIn("strokeDashoffset", script)
        self.assertIn("scale(1.12)", script)
        self.assertIn("animation.playbackRate = window.__slideTimeScale || 1", script)

    def test_script_sanitizes_duration_mode_and_motion(self):
        script = build_motion_script("bad", "unknown", "teleport")
        self.assertIn("duration = 12.0", script)
        self.assertIn('mode = "daily"', script)
        self.assertIn('motionHint = "auto"', script)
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

    def test_css_respects_reduced_motion(self):
        self.assertIn("prefers-reduced-motion: reduce", MOTION_CSS)
        self.assertIn("will-change: transform", MOTION_CSS)

if __name__ == "__main__":
    unittest.main()
