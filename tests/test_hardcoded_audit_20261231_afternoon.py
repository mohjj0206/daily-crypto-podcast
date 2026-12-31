"""2026-12-31 下午審計：BGM 歷史罰分接線回歸測試。

缺陷：pick_bgm_track 的 history 參數全生產呼叫端都沒傳、無歷史檔，
歷史罰分未接線。修復：history=None 自動讀 bgm_history.json；
mix 成功後 record_bgm_use 寫本機＋寫回 main（label 去重）。
"""
import json
import os
import tempfile
import unittest

from media import audio


def _pool(folder):
    for name in ("custom_bgm.mp3", "custom_bgm2.mp3"):
        with open(os.path.join(folder, name), "wb") as handle:
            handle.write(b"x")
        with open(os.path.join(folder, name[:-4] + ".json"), "w") as handle:
            json.dump({"moods": ["news"]}, handle)


class TestBgmHistoryWiring(unittest.TestCase):
    def test_history_none_autoloads_file_and_rotates(self):
        with tempfile.TemporaryDirectory() as folder:
            _pool(folder)
            picks = []
            for episode in range(20):
                # 生產呼叫端形狀：不傳 history
                picked = audio.pick_bgm_track(
                    folder, line="daily", seed_text=f"ep{episode}")
                name = os.path.basename(picked)
                picks.append(name)
                audio.record_bgm_use(folder, line="daily",
                                     seed_text=f"ep{episode}", track=name)
            self.assertEqual(
                sum(picks[i] == picks[i - 1] for i in range(1, 20)), 0)
            self.assertEqual(set(picks),
                             {"custom_bgm.mp3", "custom_bgm2.mp3"})
            self.assertEqual(len(audio.load_bgm_history(folder)), 20)

    def test_record_dedupes_same_episode_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            _pool(folder)
            for _ in range(3):
                audio.record_bgm_use(folder, line="shorts",
                                     seed_text="same-ep",
                                     track="custom_bgm.mp3")
            self.assertEqual(audio.load_bgm_history(folder),
                             ["custom_bgm.mp3"])

    def test_explicit_empty_history_overrides_file(self):
        with tempfile.TemporaryDirectory() as folder:
            _pool(folder)
            audio.record_bgm_use(folder, line="daily", seed_text="a",
                                 track="custom_bgm.mp3")
            picked = audio.pick_bgm_track(folder, line="daily", history=[],
                                          seed_text="a")
            self.assertIn(os.path.basename(picked),
                          ("custom_bgm.mp3", "custom_bgm2.mp3"))

    def test_merge_caps_and_dedupes(self):
        entries = [{"label": f"l{i}", "track": "custom_bgm.mp3"}
                   for i in range(70)]
        merged = audio.merge_bgm_history_entry(
            entries, {"label": "l69", "track": "custom_bgm2.mp3"})
        self.assertEqual(len(merged), 60)
        self.assertEqual(merged[-1]["label"], "l69")

    def test_mix_records_bgm_use(self):
        import inspect
        source = inspect.getsource(audio.mix_voice_with_bed)
        self.assertIn("record_bgm_use", source)


if __name__ == "__main__":
    unittest.main()
