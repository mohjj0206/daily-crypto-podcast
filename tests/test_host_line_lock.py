"""逐句鎖定+素材先驗閘門測試（GROK 作法 copy 回主 repo，Mo 2026-12-28）。"""
import unittest

from media.host_line_lock import (
    assert_line_locked, assert_materials_preverified,
    check_line_locked, check_materials_preverified, pingpong_plan,
)

GOOD = [
    {"speaker": "以太喵", "text": "先停下來，不要加 LINE。", "emotion": "serious",
     "clip_id": "meow_serious_01", "action": "speaking", "duration_sec": 8.0,
     "segment_tone": "serious", "listener_action": "listening"},
    {"speaker": "比特汪", "text": "Apple 沒有 LINE 客服。", "emotion": "warning",
     "clip_id": "woof_warning_01", "action": "speaking", "duration_sec": 5.0,
     "segment_tone": "serious", "listener_action": "listening"},
]


class TestLineLock(unittest.TestCase):
    def test_good_lines_pass(self):
        assert_line_locked(GOOD)
        self.assertEqual(check_line_locked(GOOD), [])

    def test_auto_carousel_blocked(self):
        bad = [dict(GOOD[0], actions=["speaking", "wave"])]
        self.assertTrue(any("輪播" in p for p in check_line_locked(bad)))
        bad2 = [dict(GOOD[0], auto_carousel=True)]
        self.assertTrue(check_line_locked(bad2))

    def test_serious_cheer_blocked(self):
        bad = [dict(GOOD[0], action="wave")]
        self.assertTrue(any("嚴肅" in p for p in check_line_locked(bad)))

    def test_speaker_listening_blocked(self):
        bad = [dict(GOOD[0], action="listening")]
        self.assertTrue(check_line_locked(bad))

    def test_listener_cheer_blocked(self):
        bad = [dict(GOOD[0], listener_action="cheer")]
        self.assertTrue(check_line_locked(bad))

    def test_missing_lock_blocked(self):
        self.assertTrue(check_line_locked([{"text": "x"}]))
        with self.assertRaises(ValueError):
            assert_line_locked([{"text": "x"}])

    def test_pingpong_same_action(self):
        plan = pingpong_plan(8.0, 3.0)
        self.assertEqual([p["direction"] for p in plan],
                         ["forward", "reverse", "forward"])
        self.assertAlmostEqual(sum(p["duration_sec"] for p in plan), 8.0)


class TestMaterialPreverify(unittest.TestCase):
    def test_good_material_passes(self):
        assert_materials_preverified([{
            "source": "165 官網截圖", "visual_verified": True,
            "matches_narration": True, "contains_personal_info": True,
            "masked": True}])

    def test_unverified_blocked(self):
        problems = check_materials_preverified([{"source": ""}])
        self.assertGreaterEqual(len(problems), 3)
        with self.assertRaises(ValueError):
            assert_materials_preverified([{"fabricated": True}])


if __name__ == "__main__":
    unittest.main()
