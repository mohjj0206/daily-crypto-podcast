"""比特汪管線閘門 + 上傳/播放清單參數化測試（自包含，不依賴本機素材）。

validate() 需要 Noto CJK 字型量字寬；validate.yml 的 test profile
會安裝 fonts-noto-cjk。
"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import bitdog_pipeline as bp  # noqa: E402
import bitdog_upload as bu  # noqa: E402
import playlist_create_add as pca  # noqa: E402

HOST_CLIPS = ["analyze", "deadpan", "excited", "summarize", "warn"]


def make_episode(tmpdir):
    """短版（formal=False）合法 episode：主持 1 幕 + 動態素材 3 幕 + 靜態 1 幕。"""
    scenes = [{
        "type": "host_full", "host": "excited",
        "flame": "8,000顆BTC丟進垃圾場！",
        "chunks": [{"subtitle": "8,000顆BTC丟進垃圾場", "narration": "八千顆比特幣丟進垃圾場"}],
    }]
    for i in range(3):
        scenes.append({
            "type": "material_full",
            "material": {"url": f"https://example.org/clip{i}.webm",
                         "id": f"clip-{i}",
                         "credit": "Credit: Example / Wikimedia Commons (CC BY 4.0)",
                         "start": 0},
            "chunks": [{"subtitle": f"第{i + 1}段短句說明",
                        "narration": "這一段旁白說明事情經過"}],
        })
    scenes.append({
        "type": "material_static",
        "material": {"url": "https://example.org/evidence.jpg",
                     "id": "evidence-1",
                     "credit": "Credit: Example (CC0)"},
        "chunks": [{"subtitle": "證據畫面短句", "narration": "這是證據畫面"}],
    })
    ep = {
        "episode_id": "bitdog-test",
        "title": "8,000顆BTC丟進垃圾場？法院：不准挖！",
        "formal": False,
        "tts": {"provider": "piper", "max_chars_per_request": 0},
        "host_clip_dir": "assets/vtuber_speaker_bound_clips",
        "host_clip_pattern": "dog_solo_{name}.mp4",
        "thumbnail": {"lines": [{"text": "8,000顆BTC"}, {"text": "丟進垃圾場？"}]},
        "scenes": scenes,
    }
    path = Path(tmpdir) / "episode.json"
    path.write_text(json.dumps(ep, ensure_ascii=False), encoding="utf-8")
    return bp.load_episode(path)


class BitdogGateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ep = make_episode(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def errors_of(self, ep):
        errors, _, _ = bp.validate(ep, check_files=False)
        return errors

    def test_valid_short_episode_passes(self):
        self.assertEqual(self.errors_of(copy.deepcopy(self.ep)), [])

    def test_split_layout_rejected(self):
        ep = copy.deepcopy(self.ep)
        ep["scenes"][1]["type"] = "split_screen"
        self.assertTrue(any("非法場景類型" in e for e in self.errors_of(ep)))

    def test_dynamic_ratio_gate(self):
        ep = copy.deepcopy(self.ep)
        for s in ep["scenes"]:
            if s["type"] == "material_full":
                s["type"] = "material_static"
        self.assertTrue(any("動態素材幕占比" in e for e in self.errors_of(ep)))

    def test_material_repeat_gate(self):
        ep = copy.deepcopy(self.ep)
        ep["scenes"][2]["material_url"] = ep["scenes"][1]["material_url"]
        ep["scenes"][2]["material_id"] = ep["scenes"][1]["material_id"]
        self.assertTrue(any("重複" in e for e in self.errors_of(ep)))

    def test_flame_subtitle_coexist_in_separate_zones(self):
        # 火焰字只關鍵幕、位於字幕保留區上方分區共存，字幕全程保留
        self.assertEqual(self.errors_of(copy.deepcopy(self.ep)), [])
        self.assertEqual(bp.overlay_overlap_errors(
            "Credit: X", "字幕在底部保留區", "火焰大字"), [])

    def test_missing_subtitle_blocked(self):
        ep = copy.deepcopy(self.ep)
        ep["scenes"][1]["chunks"][0]["subtitle"] = None
        self.assertTrue(any("缺旁白字幕" in e for e in self.errors_of(ep)))

    def test_subtitle_coverage_and_zone(self):
        ep = copy.deepcopy(self.ep)
        ep["scenes"][1]["chunks"][0] = {
            "subtitles": ["這一段旁白", "說明事情經過"],
            "narration": "這一段旁白說明事情經過"}
        self.assertEqual(self.errors_of(ep), [])
        ep["scenes"][1]["chunks"][0]["subtitles"] = ["只剩一半"]
        self.assertTrue(any("未完整覆蓋" in e for e in self.errors_of(ep)))
        # 字幕過寬會侵入 logo 區，座標檢查擋下
        self.assertTrue(bp.overlay_overlap_errors("", "字" * 40, None))

    def test_subtitle_gates(self):
        for bad, keyword in [("，行首標點", "行首標點"),
                             ("八千顆比特幣", "中文數字"),
                             ("這是鉤子開場", "內部術語"),
                             ("字" * 40, "過寬")]:
            ep = copy.deepcopy(self.ep)
            ep["scenes"][1]["chunks"][0]["subtitle"] = bad
            self.assertTrue(any(keyword in e for e in self.errors_of(ep)), bad)

    def test_cn_numeral_allowlist(self):
        ep = copy.deepcopy(self.ep)
        ep["scenes"][1]["chunks"][0]["subtitle"] = "我們一起看一般情況"
        self.assertFalse(any("中文數字" in e for e in self.errors_of(ep)))

    def test_credit_required(self):
        ep = copy.deepcopy(self.ep)
        ep["scenes"][1]["credit"] = ""
        self.assertTrue(any("缺 Credit" in e for e in self.errors_of(ep)))

    def test_formal_gates_not_relaxed(self):
        ep = copy.deepcopy(self.ep)
        ep["formal"] = True  # 短版 + Piper + 無訂閱 CTA，正式閘門須擋
        errs = self.errors_of(ep)
        self.assertTrue(any("900-1200" in e for e in errs))
        self.assertTrue(any("provider 須 azure" in e for e in errs))
        self.assertTrue(any("訂閱 CTA" in e for e in errs))

    def test_publish_metadata_gate(self):
        ep = copy.deepcopy(self.ep)
        ep["publish"] = {"description": "看這裡 https://github.com/example/x"}
        self.assertTrue(any("github.com" in e for e in self.errors_of(ep)))
        ep["publish"] = {"tags": ["引流"]}
        self.assertTrue(any("內部術語" in e for e in self.errors_of(ep)))

    def test_group_chunks(self):
        chunks = [{"subtitle": "a", "narration": "x" * 20},
                  {"subtitle": "b", "narration": "y" * 20},
                  {"subtitle": "c", "narration": "z" * 20}]
        self.assertEqual([len(g) for g in bp.group_chunks(chunks, 48)], [2, 1])
        self.assertEqual([len(g) for g in bp.group_chunks(chunks, 0)], [1, 1, 1])

    def test_azure_voice_rate_locked(self):
        self.assertEqual(bp.AZURE_VOICE, "zh-TW-YunJheNeural")
        self.assertEqual(bp.AZURE_RATE_PERCENT, 20)  # 1.2 倍速

    def test_host_clips_in_repo(self):
        clips_dir = ROOT / "assets" / "vtuber_speaker_bound_clips"
        if not clips_dir.exists():
            self.skipTest("host clips dir not present in this checkout")
        for name in HOST_CLIPS:
            clip = clips_dir / f"dog_solo_{name}.mp4"
            self.assertTrue(clip.exists(), f"missing host clip {clip}")
            self.assertGreater(clip.stat().st_size, 1_000_000)


class BitdogUploadTests(unittest.TestCase):
    def _episode_file(self, tmpdir, publish):
        ep = {"episode_id": "bitdog-ep01", "title": "原始標題？",
              "publish": publish, "scenes": []}
        path = Path(tmpdir) / "ep01.json"
        path.write_text(json.dumps(ep, ensure_ascii=False), encoding="utf-8")
        return path

    def test_publish_from_episode_and_env_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._episode_file(tmp, {
                "title": "發布標題？", "description": "說明文字",
                "tags": ["比特汪", "BTC"]})
            meta = bu.load_publish(path, env={})
            self.assertEqual(meta["title"], "發布標題？")
            self.assertEqual(meta["tags"], ["比特汪", "BTC"])
            meta = bu.load_publish(path, env={
                "BITDOG_TITLE": "覆寫標題？", "BITDOG_TAGS": "比特幣, 加密貨幣"})
            self.assertEqual(meta["title"], "覆寫標題？")
            self.assertEqual(meta["tags"], ["比特幣", "加密貨幣"])

    def test_description_file_and_default_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            desc = Path(tmp) / "desc.txt"
            desc.write_text("檔案說明", encoding="utf-8")
            path = self._episode_file(
                tmp, {"description_file": "desc.txt"})
            meta = bu.load_publish(path, env={})
            self.assertEqual(meta["description"], "檔案說明")
            self.assertEqual(meta["tags"], bu.DEFAULT_TAGS)

    def test_validate_publish_blocks_missing_and_banned(self):
        meta = {"title": "", "description": "", "tags": [],
                "video_path": "/nonexistent/a.mp4",
                "thumbnail_path": "/nonexistent/t.jpg"}
        errors = bu.validate_publish(meta)
        self.assertGreaterEqual(len(errors), 4)
        meta.update({"title": "這是引流標題", "description": "說明"})
        self.assertTrue(any("內部術語" in e
                            for e in bu.validate_publish(meta)))

    def test_workflow_defaults_unlisted_and_test_mode(self):
        yml = (ROOT / ".github" / "workflows" / "bitdog.yml").read_text(
            encoding="utf-8")
        self.assertIn("default: unlisted", yml)
        self.assertNotIn("default: public", yml)
        self.assertIn("inputs.test_mode != true", yml)


class PlaylistConfigTests(unittest.TestCase):
    def test_legacy_call_defaults_not_hardcoded_series(self):
        cfg = pca.playlist_config(
            {"YT_PLAYLIST_TITLE": "比特汪", "YT_VIDEO_ID": "abc123"})
        self.assertEqual(cfg["description"], "")
        self.assertEqual(cfg["privacy"], "public")  # 維持既有行為

    def test_parameterized_description_and_privacy(self):
        cfg = pca.playlist_config({
            "YT_PLAYLIST_TITLE": "比特汪", "YT_VIDEO_ID": "abc123",
            "YT_PLAYLIST_DESCRIPTION": "比特汪系列說明",
            "YT_PLAYLIST_PRIVACY": "unlisted"})
        self.assertEqual(cfg["description"], "比特汪系列說明")
        self.assertEqual(cfg["privacy"], "unlisted")

    def test_invalid_privacy_blocked(self):
        with self.assertRaises(SystemExit):
            pca.playlist_config({
                "YT_PLAYLIST_TITLE": "x", "YT_VIDEO_ID": "y",
                "YT_PLAYLIST_PRIVACY": "everyone"})


if __name__ == "__main__":
    unittest.main()
