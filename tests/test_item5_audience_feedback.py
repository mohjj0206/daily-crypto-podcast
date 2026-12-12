"""第 5 項測試：數據回流＋差異化檢查、免責範本、主持人表情與情緒語速。

頻道精神（2026-12-11 更正版）：內容、數據、判斷、來源必須專業、準確、
有根據；表達可以有趣生動，但專業度不能打折。
"""

import json
import os
import tempfile
import unittest
from pathlib import Path

from scripts.youtube_analytics import MIN_IMPRESSIONS_FOR_CTR, build_audience_insights
from scripts.production_learning import (
    build_audience_feedback,
    check_episode_differentiation,
    generate_learning_report,
)
from scripts.youtube_metadata import (
    DESCRIPTION_DISCLAIMER,
    _generate_yt_title,
    with_reporting_disclaimer,
)
from script_writer import (
    _attach_differentiation,
    _audience_feedback_prompt_line,
    read_audience_feedback,
)


def _analytics_report(videos, recommendations):
    return {
        "status": "ok",
        "period": {"start_date": "2026-11-01", "end_date": "2026-11-28"},
        "videos": videos,
        "format_benchmarks": {"long": {"median_ctr_percent": 4.0}},
        "recommendations": recommendations,
    }


class AnalyticsThresholdTests(unittest.TestCase):
    def test_impression_threshold_is_50(self):
        self.assertEqual(MIN_IMPRESSIONS_FOR_CTR, 50)

    def test_sixty_impressions_can_trigger_low_ctr_but_forty_cannot(self):
        rows = [
            {"video_id": "a", "format": "long", "impressions": 60,
             "ctr_percent": 1.0, "average_view_percentage": 40},
            {"video_id": "b", "format": "long", "impressions": 60,
             "ctr_percent": 6.0, "average_view_percentage": 40},
            {"video_id": "c", "format": "long", "impressions": 40,
             "ctr_percent": 0.1, "average_view_percentage": 40},
        ]
        result = build_audience_insights(rows)
        low_ctr = {item["video_id"] for item in result["recommendations"]
                   if item["signal"] == "low_ctr"}
        self.assertIn("a", low_ctr)
        self.assertNotIn("c", low_ctr)

    def test_yt_title_suffix_is_shenqian(self):
        title = _generate_yt_title(
            {"cur_p": 0, "btc_pct": 0, "fng_num": None},
            {"core_conflict": "比特幣長期持有者正在改變供給結構",
             "opening_hook": "市場忽略的關鍵變化",
             "editorial_lead": "從鏈上證據重新理解供給"},
            "", is_test=True,
        )
        self.assertTrue(title.endswith("｜幣看深潛"))


class AudienceFeedbackTests(unittest.TestCase):
    def test_feedback_lists_low_ctr_topics_banned_and_next_directions(self):
        report = _analytics_report(
            [
                {"video_id": "low-1", "format": "long", "title": "比特幣暴跌全解析",
                 "impressions": 200, "ctr_percent": 1.0, "average_view_percentage": 20},
                {"video_id": "high-1", "format": "long", "title": "鏈上供給結構拆解",
                 "impressions": 300, "ctr_percent": 8.0, "average_view_percentage": 50},
            ],
            [
                {"video_id": "low-1", "signal": "low_ctr"},
                {"video_id": "low-1", "signal": "low_retention"},
            ],
        )
        feedback = build_audience_feedback(report)
        self.assertEqual(feedback["status"], "ok")
        self.assertIn("比特幣暴跌全解析", feedback["low_ctr_topics"])
        self.assertIn("比特幣暴跌全解析", feedback["banned_topics_next_week"])
        self.assertTrue(feedback["low_ctr_title_patterns"])
        self.assertTrue(feedback["downgraded_packaging_patterns"])
        self.assertTrue(any("鏈上供給結構拆解" in item
                            for item in feedback["suggested_next_directions"]))

    def test_feedback_without_analytics_is_honest_empty_state(self):
        feedback = build_audience_feedback({"status": "not_configured", "reason": "未設定"})
        self.assertEqual(feedback["status"], "not_configured")
        self.assertEqual(feedback["low_ctr_topics"], [])
        self.assertEqual(feedback["banned_topics_next_week"], [])
        self.assertEqual(feedback["suggested_next_directions"], [])

    def test_learning_report_writes_feedback_file_next_to_report(self):
        with tempfile.TemporaryDirectory() as directory:
            qa_path = Path(directory) / "qa.json"
            qa_path.write_text(json.dumps({
                "run_id": "feedback-run-1", "pipeline": "daily",
                "technical_status": "passed", "publish_ready": True,
                "warnings": [], "visual_reports": {}, "outputs": {},
            }, ensure_ascii=False), encoding="utf-8")
            report = generate_learning_report(
                str(qa_path),
                history_path=str(Path(directory) / "history.json"),
                report_path=str(Path(directory) / "learning.json"),
            )
            feedback_path = Path(directory) / "audience_feedback.json"
            self.assertTrue(feedback_path.is_file())
            feedback = json.loads(feedback_path.read_text(encoding="utf-8"))
            for key in ("low_ctr_topics", "low_ctr_title_patterns",
                        "downgraded_packaging_patterns", "banned_topics_next_week",
                        "suggested_next_directions"):
                self.assertIn(key, feedback)
            self.assertEqual(report["audience_feedback_path"], str(feedback_path))
            self.assertEqual(report["audience_feedback"], feedback)

    def test_read_feedback_missing_file_returns_empty_and_prompt_line_downgrades(self):
        self.assertEqual(read_audience_feedback("/nonexistent/audience_feedback.json"), {})
        line = _audience_feedback_prompt_line({
            "status": "ok",
            "banned_topics_next_week": ["比特幣暴跌全解析"],
            "downgraded_packaging_patterns": ["暴跌全解析"],
            "suggested_next_directions": ["延續鏈上供給結構拆解"],
        })
        self.assertIn("比特幣暴跌全解析", line)
        self.assertIn("暴跌全解析", line)
        self.assertIn("鏈上供給結構拆解", line)


class DifferentiationTests(unittest.TestCase):
    def _history_dir(self, directory):
        history = Path(directory) / "history_db"
        history.mkdir()
        (history / "2026-12-10.json").write_text(json.dumps({
            "date": "2026-12-10", "title": "比特幣暴跌 ETF資金流出",
            "slide_titles": ["比特幣暴跌 ETF資金流出", "均線與 RSI", "六幣掃描"],
        }, ensure_ascii=False), encoding="utf-8")
        return str(history)

    def test_repeated_slide_titles_block_publish(self):
        with tempfile.TemporaryDirectory() as directory:
            history_dir = self._history_dir(directory)
            result = check_episode_differentiation(
                "以太坊升級進度追蹤",
                ["比特幣暴跌 ETF資金流出", "均線與 RSI", "六幣掃描"],
                history_dir=history_dir, reference_date="2026-12-11",
            )
            self.assertTrue(result["blocked"])
            self.assertEqual(result["details"]["repeated_slide_count"], 3)
            self.assertTrue(result["reasons"])

    def test_title_keyword_overlap_blocks_publish(self):
        with tempfile.TemporaryDirectory() as directory:
            history_dir = self._history_dir(directory)
            result = check_episode_differentiation(
                "比特幣暴跌 ETF資金流出再追蹤",
                ["全新主題一", "全新主題二"],
                history_dir=history_dir, reference_date="2026-12-11",
            )
            self.assertTrue(result["blocked"])
            self.assertGreaterEqual(result["details"]["title_keyword_overlap"], 0.6)

    def test_different_episode_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            history_dir = self._history_dir(directory)
            result = check_episode_differentiation(
                "以太坊升級進度追蹤",
                ["以太坊升級時間表", "質押收益拆解"],
                history_dir=history_dir, reference_date="2026-12-11",
            )
            self.assertFalse(result["blocked"])
            self.assertEqual(result["details"]["compared_episodes"], 1)

    def test_attach_merges_block_into_packaging_check(self):
        with tempfile.TemporaryDirectory() as directory:
            history_dir = self._history_dir(directory)
            result = {"packaging_check": {
                "publish_blocked": False, "block_reasons": []}}
            _attach_differentiation(
                result, "以太坊升級進度追蹤",
                ["比特幣暴跌 ETF資金流出", "均線與 RSI", "六幣掃描"],
                history_dir=history_dir, reference_date="2026-12-11",
            )
            self.assertIn("differentiation_check", result)
            self.assertTrue(result["differentiation_check"]["blocked"])
            self.assertTrue(result["packaging_check"]["publish_blocked"])
            self.assertTrue(result["packaging_check"]["block_reasons"])


class ReportingDisclaimerTests(unittest.TestCase):
    def test_disclaimer_prepended_once_and_states_reporting_role(self):
        text = with_reporting_disclaimer("本集重點：供給結構。")
        self.assertTrue(text.startswith(DESCRIPTION_DISCLAIMER))
        self.assertIn("不構成投資建議", text)
        self.assertIn("請自行查核", text)
        self.assertEqual(with_reporting_disclaimer(text), text)

    def test_no_old_brand_suffix_in_youtube_metadata_source(self):
        source = Path("scripts/youtube_metadata.py").read_text(encoding="utf-8")
        self.assertNotIn("幣看趨勢", source)


class HostExpressionTests(unittest.TestCase):
    def test_expression_map_uses_only_existing_files(self):
        from media.host_expressions import (
            HOST_EXPRESSION_MAP, MISSING_EXPRESSIONS, expression_for,
            reaction_asset_for, speaking_asset_for,
        )
        previous = os.getcwd()
        os.chdir(Path(__file__).resolve().parent.parent)
        try:
            self.assertEqual(speaking_asset_for("cat"), "cat_vtober.mp4")
            # 狗的說話檔名拼寫就是 dor_vtober.mp4，不是 dog_vtober.mp4。
            self.assertEqual(speaking_asset_for("dog"), "dor_vtober.mp4")
            self.assertEqual(reaction_asset_for("cat", "surprised"), "cat_shocked_react.mp4")
            self.assertEqual(reaction_asset_for("dog", "surprised"), "dog_shocked_react.mp4")
            self.assertEqual(reaction_asset_for("cat", "smug"), "cat_think_nod_smug_ez.mp4")
            # 狗沒有得意短片：如實回傳 None，不編造檔名。
            self.assertIsNone(reaction_asset_for("dog", "smug"))
            self.assertIsNone(reaction_asset_for("dog", "joke"))
            # 貓已有大笑反應短片（assets/generated/reusable/cat_laugh_react.mp4，
            # 2026-12-12 模型生成測試通過）；狗仍沒有對等素材。
            self.assertEqual(
                reaction_asset_for("cat", "joke"),
                "assets/generated/reusable/cat_laugh_react.mp4",
            )
            self.assertTrue(expression_for("surprised", "cat")["reaction_exists"])
            self.assertFalse(expression_for("serious_risk", "cat")["reaction_exists"])
            missing = {(item["scenario"], item["host"]) for item in MISSING_EXPRESSIONS}
            self.assertNotIn(("joke", "cat"), missing)
            self.assertIn(("joke", "dog"), missing)
            self.assertIn(("smug", "dog"), missing)
            self.assertIn(("serious_risk", "dog"), missing)
            for scenario in HOST_EXPRESSION_MAP:
                for host in ("cat", "dog"):
                    entry = expression_for(scenario, host)
                    self.assertTrue(entry["asset_exists"], (scenario, host))
        finally:
            os.chdir(previous)

    def test_reaction_events_carry_scenario_and_expression(self):
        from media.emotional_reactions import build_reaction_intervals
        result = build_reaction_intervals(
            [{"start_seconds": 0, "end_seconds": 10, "text": "比特幣暴跌引發清算潮"}],
            {"F": [(0, 10)], "M": [(0, 10)]},
        )
        self.assertEqual(result["cat"][0]["scenario"], "surprised")
        self.assertEqual(
            result["cat"][0]["expression"]["reaction_asset"], "cat_shocked_react.mp4")


class HostVoiceTests(unittest.TestCase):
    def test_voice_profile_is_taiwan_wavenet_and_switchable(self):
        from media.tts import HOST_VOICE_PROFILE, emotion_speaking_rate
        self.assertEqual(HOST_VOICE_PROFILE["language_code"], "cmn-TW")
        self.assertEqual(HOST_VOICE_PROFILE["female"], "cmn-TW-Wavenet-A")
        self.assertEqual(HOST_VOICE_PROFILE["male"], "cmn-TW-Wavenet-B")
        # C 方案：audioConfig 語速一律是基準 1.2x，情緒起伏由逐句 SSML 承擔；語音 ID 不變。
        self.assertEqual(emotion_speaking_rate("[excited]重大突破", 1.2), 1.2)
        self.assertEqual(emotion_speaking_rate("[serious]重大風險", 1.2), 1.2)
        self.assertEqual(emotion_speaking_rate("[data]關鍵數據是 12345", 1.2), 1.2)
        self.assertEqual(emotion_speaking_rate("一般內容", 1.2), 1.2)

    def test_cold_joke_pause_becomes_ssml_break(self):
        from scripts.voice_text import build_ssml_inner
        ssml = build_ssml_inner("哈哈這個冷笑話……女：真的嗎？")
        self.assertIn('<break time="400ms"/>', ssml)
        self.assertNotIn("……", ssml)


if __name__ == "__main__":
    unittest.main()
