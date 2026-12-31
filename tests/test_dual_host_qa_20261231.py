import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.narration_rules import check_dual_host_qa
from scripts.quality_gate import quality_gate_reasons

def qa_script():
    lines = []
    for i in range(3):
        lines += [
            {"speaker": "dog", "text": f"等一下，恐懼指數這麼低，是不是還沒到底？"},
            {"speaker": "cat", "text": f"先看數字，恐懼指數19，比特幣站回成本線，所以訊號在兌現。"},
            {"speaker": "dog", "text": f"那如果明天又跌回去怎麼辦？"},
            {"speaker": "cat", "text": f"因為成本線還在下面，跌破才算轉弱，判讀看這條線。"},
            {"speaker": "cat", "text": f"換我問你，短期拉回你怕不怕？"},
            {"speaker": "dog", "text": f"對，我怕追高，所以我分批不一次買滿。"},
            {"speaker": "cat", "text": f"那資金費率過熱的時候呢？"},
            {"speaker": "dog", "text": f"不過費率一熱我就先停手，數字太燙不追。"},
        ]
    return lines

class TestDualHostQA(unittest.TestCase):
    def test_qa_script_passes(self):
        r = check_dual_host_qa(qa_script())
        self.assertTrue(r["ok"], r["reasons"])
        self.assertGreaterEqual(r["stats"]["qa_pairs"], 4)
    def test_split_reading_blocked(self):
        # 分稿念：一份稿兩人輪流念、零提問
        lines = [{"speaker": "cat" if i % 2 == 0 else "dog",
                  "text": f"第{i}顆訊號的數據說明，趨勢維持不變。"}
                 for i in range(24)]
        r = check_dual_host_qa(lines)
        self.assertFalse(r["ok"])
    def test_monologue_blocked(self):
        lines = qa_script()
        lines[4:9] = [{"speaker": "cat", "text": "我連續講很多幕。"}] * 5
        self.assertFalse(check_dual_host_qa(lines)["ok"])
    def test_one_sided_questions_blocked(self):
        lines = []
        for i in range(12):
            lines.append({"speaker": "dog", "text": "是不是底部到了？"})
            lines.append({"speaker": "cat", "text": "先看數字，成本線翻正了。"})
        self.assertFalse(check_dual_host_qa(lines)["ok"])  # 以太喵從不提問
    def test_shorts_one_pair_passes(self):
        lines = [{"speaker": "dog", "text": "恐懼19，是不是還沒到底？"},
                 {"speaker": "cat", "text": "先看成本線，比特幣已經站回去了。"},
                 {"speaker": "dog", "text": "那我先分批，不一次買滿。"}]
        self.assertTrue(check_dual_host_qa(lines, is_shorts=True)["ok"])
    def test_quality_gate_requires_dual_host_qa(self):
        checks = {k: True for k in (
            "fact","claim_picture","subtitle","audio_stereo","voice",
            "speech_rate","thumbnail","joke_cta","material",
            "no_internal_terms","audience_fit","memory_point",
            "opening_no_preamble","script_fluency","monetization_authenticity")}
        ev = {"self_score": 95, "line": "bottom", "checks": checks}
        self.assertTrue(any("dual_host_qa" in r
                            for r in quality_gate_reasons(ev)))
        ev["checks"]["dual_host_qa"] = True
        self.assertEqual(quality_gate_reasons(ev), [])
    def test_builder_wired(self):
        src = (Path(__file__).resolve().parents[1]
               / "scripts/build_bottom_long_episode.py").read_text("utf-8")
        self.assertIn("check_dual_host_qa", src)
        self.assertIn("雙主持一問一答擋下", src)

if __name__ == "__main__":
    unittest.main()
