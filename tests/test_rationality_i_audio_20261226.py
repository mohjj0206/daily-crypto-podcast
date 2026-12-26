"""合理性 (i) 音效音樂×情緒（2026-12-26 早上審計）回歸測試。"""
import json
import os
import tempfile
import unittest

from media import audio


class TestSfxRoleMapping(unittest.TestCase):
    def test_unknown_and_evidence_roles_get_no_whoosh(self):
        cues = audio.plan_episode_sfx_cues(
            [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0],
            scene_roles=["hook", "context", "evidence", "", "calm",
                         "mechanism", "payoff"],
        )
        self.assertEqual([c["kind"] for c in cues],
                         ["impact", "whoosh", "whoosh", "chime"])

    def test_sfx_density_reasons(self):
        dense = [{"time": i * 2.0, "kind": "whoosh"} for i in range(30)]
        self.assertTrue(audio.sfx_plan_reasons(dense, 60.0))
        self.assertEqual(
            audio.sfx_plan_reasons([{"time": 5.0, "kind": "pop"}], 600.0), [])
        self.assertTrue(audio.sfx_plan_reasons(
            [{"time": 999.0, "kind": "pop"}], 600.0))


class TestBgmPick(unittest.TestCase):
    def _pool(self, folder):
        for name, moods in (("custom_bgm.mp3", ["news"]),
                            ("custom_bgm2.mp3", ["news", "calm"]),
                            ("custom_bgm3.mp3", ["calm"])):
            with open(os.path.join(folder, name), "wb") as handle:
                handle.write(b"x")
            with open(os.path.join(folder, name[:-4] + ".json"), "w") as handle:
                json.dump({"moods": moods}, handle)

    def test_history_penalty_rotates_and_mood_matches(self):
        with tempfile.TemporaryDirectory() as folder:
            self._pool(folder)
            history, picks = [], []
            for episode in range(30):
                picked = audio.pick_bgm_track(
                    folder, line="daily", history=history,
                    seed_text=f"ep{episode}")
                picks.append(os.path.basename(picked))
                history.append(os.path.basename(picked))
            self.assertEqual(
                sum(picks[i] == picks[i - 1] for i in range(1, 30)), 0)
            self.assertNotIn("custom_bgm3.mp3", picks)  # calm 曲不進日報
            book = audio.pick_bgm_track(folder, line="book", seed_text="x")
            self.assertIn(os.path.basename(book),
                          ("custom_bgm2.mp3", "custom_bgm3.mp3"))

    def test_no_candidates_returns_none(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(audio.pick_bgm_track(folder, line="daily"))


if __name__ == "__main__":
    unittest.main()
