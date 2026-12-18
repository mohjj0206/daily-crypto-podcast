"""2026-12-18 日報 run 50199338176 失敗回歸測試。

根因一（整集炸掉）：即時素材入庫觸發收集庫容量淘汰刪檔，但
renderer 的 library 是入庫前載入的，重規劃選中已刪檔素材
lib_2c6373…，compose ffprobe No such file 整集失敗。
修法：規劃前 prune_missing_files 剔除檔案不存在的素材。

根因二（發布誤擋）：標題「以太幣漲10.6%奪回第二！…」關鍵詞
抽取把 10.6% 切成 10＋6%，且「以太幣漲」在口播被「24小時」
隔開，Publish Gate 誤判文不對題、跳過 YouTube 上傳。
修法：小數 token、數字四捨五入容忍、中文子序列小窗比對；
文不對題與方向反義仍擋。
"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PruneMissingFilesTests(unittest.TestCase):
    def test_drops_deleted_keeps_existing(self):
        import tempfile

        from media.scene_engine.library import (
            Library, LibraryItem, prune_missing_files)

        with tempfile.TemporaryDirectory() as tmp:
            kept_file = Path(tmp) / "kept.mp4"
            kept_file.write_bytes(b"x")
            gone_file = Path(tmp) / "gone.mp4"
            gone_file.write_bytes(b"x")
            library = Library(items=[
                LibraryItem(id="lib_kept", type="video",
                            file=str(kept_file), path=str(kept_file)),
                LibraryItem(id="lib_gone", type="video",
                            file=str(gone_file), path=str(gone_file)),
            ])
            gone_file.unlink()  # 模擬入庫容量淘汰刪檔
            removed = prune_missing_files(library)
            self.assertEqual(removed, ["lib_gone"])
            self.assertEqual([i.id for i in library.items], ["lib_kept"])

    def test_renderer_prunes_before_first_plan_and_after_fresh_ingest(self):
        source = (ROOT / "media/scene_engine/renderer.py").read_text(
            encoding="utf-8")
        self.assertGreaterEqual(source.count("prune_missing_files(library)"), 2)
        fresh_at = source.index("fetch_fresh_items")
        prune_after_fresh = source.index(
            "prune_missing_files(library)", fresh_at)
        replan_at = source.index("_plan = plan_episode", fresh_at)
        self.assertLess(prune_after_fresh, replan_at)


class TitleGate20261218Tests(unittest.TestCase):
    def test_today_title_and_opening_pass(self):
        from script_writer import check_title_content_consistency

        cache = json.loads(
            (ROOT / "cache_last_script.json").read_text(encoding="utf-8"))
        if cache.get("cache_date") != "2026-12-18":
            self.skipTest("劇本快取已換日，改用下方固定案例")
        result = check_title_content_consistency(
            cache["video_title"], cache["full_script"])
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["publish_blocked"], result)

    def test_decimal_and_interrupted_keyword_pass(self):
        from script_writer import check_title_content_consistency

        script = ("女：以太幣24小時漲10.57%，衝到1,493美元，"
                  "重新奪回加密貨幣第二名；比特幣也漲5.47%。")
        result = check_title_content_consistency(
            "以太幣漲10.6%奪回第二！ETF連五天撤10.6億，反彈誰在買？",
            script)
        self.assertTrue(result["ok"], result)

    def test_wrong_number_still_blocked(self):
        from script_writer import check_title_content_consistency

        script = "女：以太幣24小時漲10.57%，重新奪回加密貨幣第二名。"
        result = check_title_content_consistency(
            "以太幣漲20.6%奪回第二！", script)
        self.assertTrue(result["publish_blocked"], result)

    def test_unrelated_and_opposite_still_blocked(self):
        from script_writer import check_title_content_consistency

        script = "女：今天聊比特幣價格與ETF資金流向，市場橫盤震盪。"
        self.assertTrue(check_title_content_consistency(
            "量子電腦威脅比特幣安全", script)["publish_blocked"])
        script2 = "女：比特幣暴跌創新低，槓桿多單連環爆倉，市場恐慌蔓延。"
        self.assertTrue(check_title_content_consistency(
            "比特幣暴漲創新高", script2)["publish_blocked"])


if __name__ == "__main__":
    unittest.main()
