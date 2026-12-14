"""Repair tests for run 49059413830 (Daily 4-issues test render, 2026-12-13).

Two failures, both regressions from the 11-item fix (commit 0aa7ef8):

1. media_engine wrapper did not accept/forward `visual_slides`, so
   main_renderer.py:246 crashed with
   TypeError: extract_dialogues_and_slide_anchors() got an unexpected
   keyword argument 'visual_slides' — the main video died before one frame.
2. The reuse-path Shorts script hardcoded the long template and ignored
   `short_target_chars`, so the cached headline read 23.904s > 15s limit.
"""

import unittest


class MediaEngineWrapperTest(unittest.TestCase):
    def test_wrapper_accepts_and_forwards_visual_slides(self):
        # Regression: run 49059413830 crashed with
        # TypeError: extract_dialogues_and_slide_anchors() got an unexpected
        # keyword argument 'visual_slides' — main_renderer.py:246 calls the
        # media_engine wrapper (injected via dependencies), not media.timeline
        # directly. The wrapper must accept and forward visual_slides.
        from media_engine import extract_dialogues_and_slide_anchors

        script = "\n".join([
            "男：[SLIDE_1]開場，今天聊比特幣。",
            "女：第二句話。",
            "男：第三句話。",
            "女：第四句話。",
            "男：第五句話。",
            "女：[SLIDE_6]最後一句話。",
        ])
        visual_slides = [{} for _ in range(6)]
        visual_slides[2] = {"_body_timeline": [{"dialogue_index": 4, "text": "第四句話。"}]}
        dialogues, positions = extract_dialogues_and_slide_anchors(
            script, 6, visual_slides=visual_slides
        )
        self.assertEqual(len(dialogues), 6)
        self.assertAlmostEqual(positions[3], 4.0, places=2)
        self.assertNotAlmostEqual(positions[3], 2.0, places=2)

    def test_wrapper_without_visual_slides_unchanged(self):
        from media_engine import extract_dialogues_and_slide_anchors

        script = "男：[SLIDE_1]開場。\n女：第二句。"
        dialogues, positions = extract_dialogues_and_slide_anchors(script, 2)
        self.assertEqual(len(dialogues), 2)
        self.assertIn(1, positions)


class ReuseShortScriptTest(unittest.TestCase):
    # Run 49059413830: reuse-path Shorts speech measured 23.904s > 15s limit.
    # Cached headline/conflict for 2026-12-13 (from cache_last_script.json).
    HEADLINE = "比特幣ETF終結六週流出"  # 12 chars
    CONFLICT = ("利多：上週淨流入5.709億美元，週一到週三連三天流入，"
                "富達FBTC單週吸金6.061億美元。；風險：週四週五回吐2.383億美元；"
                "累計淨流入跌破500億美元，淨資產為2024年9月以來最低。")

    def test_test_mode_condenses_to_budget(self):
        from media.short_renderer import _build_reuse_short_script

        script = _build_reuse_short_script(self.HEADLINE, self.CONFLICT, 45)
        self.assertIn("男：", script)
        self.assertIn("女：", script)
        self.assertIn(self.HEADLINE, script)
        self.assertIn("正片", script)
        self.assertLessEqual(len(script), 45)
        # Calibrated to the run's own measurement: 117 spoken chars -> 23.904s
        # at 1.2x Google TTS (4.895 chars/s). Condensed spoken chars ~30 -> ~6s.
        spoken = script.replace("男：", "").replace("女：", "").replace("\n", "")
        self.assertLess(len(spoken) / 4.895, 15.0)

    def test_formal_mode_keeps_full_version(self):
        from media.short_renderer import _build_reuse_short_script

        script = _build_reuse_short_script(self.HEADLINE, self.CONFLICT, 250)
        self.assertIn("這是本集最值得追查的核心問題", script)
        self.assertIn("完整證據與反方分析", script)
        self.assertLessEqual(len(script), 250)


if __name__ == "__main__":
    unittest.main()
