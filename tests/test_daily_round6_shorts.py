"""Daily 修正第六輪：Shorts 文不對題＋結尾空隙（run 49131675876）。

本輪 Shorts 三重不符：
- 標題「Hylo Protocol 遭受 Solana 漏洞攻擊 #Shorts」，說明寫「50 秒快訊」，
  實際僅 10.872s、口播是 RSI 預告，全程沒提 Hylo；
- beat 01／02 卡片文字句中截斷（「……並於」「……並」皆未完成）；
- 結尾約 0.75s 近靜音空隙（7.87–8.6s 達 −66.5 dBFS；空隙 baked 在
  short_outro.mp4 本身的前 0.75s 淡入靜音——床音樂 custom_bgm.mp3
  開頭約 0.75 秒近靜音，片尾從 0 秒取音所致）。

本檔測試走真實呼叫路徑（真實 build_daily_short_title／
build_daily_publish_bundle／upload_short_video／create_short_outro_video，
真實 ffmpeg 編碼／量測），並以 run 49131675876 的真實數值作對照。
"""
import inspect
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import build_and_upload as bau
import youtube_uploader
from media.branding import create_short_outro_video
from media.short_strategy import (
    build_short_beats,
    shorten_short_beat_text,
)
from scripts.text import clean_slide_title

REPO = Path(__file__).resolve().parents[1]
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
BED_PATH = REPO / "assets" / "audio" / "custom_bgm.mp3"
CJK_FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"

# run 49131675876 的 Shorts 情境：本集核心主軸是 RSI 極度超賣預告，
# 第一張投影片才是 Hylo；舊程式標題取後者、口播取前者，文不對題。
RUN_SDATA = {
    "editorial_lead": "在比特幣下探 11.35 歷史超賣極端值後，放量換手是否意味築底",
    "core_conflict": "比特幣下探 11.35 歷史超賣極端值，價格卻下跌 27.20%，放量換手是否意味築底",
    "slide_news_details": [
        {"slide_title": "Hylo Protocol 遭受 Solana 漏洞攻擊"},
        {"slide_title": "比特幣現貨 ETF 終結六週流出"},
    ],
    "ai_title": "比特幣下探 11.35 歷史超賣極端值",
}

# 句中截斷的實例：36 字切口分別落在「並於」與「並」上（beat 01／02）。
TRUNCATED_BEAT_01 = "比特幣下探至十一點三五歷史超賣極端值並於本週出現放量換手訊號市場情緒全面轉弱"
TRUNCATED_BEAT_02_PREFIX = "比特幣下探十一點三五歷史超賣極端值市場放量換手情緒極度恐慌數據顯示市況"
TRUNCATED_BEAT_02 = TRUNCATED_BEAT_02_PREFIX + "並且後市仍待觀察"

_DANGLING_ENDINGS = "並於的了在向對和與是被把為以及或由從到"


def _mean_volume_db(path, start, duration):
    """ffmpeg volumedetect 量指定窗口的平均音量（dBFS）。"""
    result = subprocess.run(
        [FFMPEG, "-nostdin", "-ss", str(start), "-t", str(duration),
         "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True, text=True, timeout=120,
    )
    match = re.search(r"mean_volume:\s*(-?[\d.]+)\s*dB", result.stderr or "")
    if not match:
        raise RuntimeError(f"量不到音量：{path}（{result.stderr[-300:]}）")
    return float(match.group(1))


def _silence_gaps(path, *, noise_db=-50, min_silence=0.5):
    """silencedetect 回傳的靜音段（秒）；量不到回 None。"""
    result = subprocess.run(
        [FFMPEG, "-nostdin", "-i", str(path),
         "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}",
         "-f", "null", "-"],
        capture_output=True, text=True, timeout=120,
    )
    starts = [float(v) for v in re.findall(r"silence_start:\s*([\d.]+)", result.stderr or "")]
    ends = [float(v) for v in re.findall(r"silence_end:\s*([\d.]+)", result.stderr or "")]
    if not starts:
        return []
    return list(zip(starts, ends))


def _assert_complete_clause(testcase, original, shortened):
    """卡片文案必須是完整分句：是原文前綴，且切口落在句讀／連詞處，
    尾字不得是懸空虛詞／連詞。"""
    testcase.assertLessEqual(len(shortened), 36)
    testcase.assertTrue(original.startswith(shortened), shortened)
    testcase.assertFalse(
        shortened.endswith(tuple(_DANGLING_ENDINGS)),
        f"句中截斷：{shortened!r}",
    )
    if len(shortened) < len(original):
        remainder = original[len(shortened):]
        testcase.assertTrue(
            remainder[0] in "，。！？、；： " or shortened.endswith(tuple("，。！？、；："))
            or any(remainder.startswith(conn) for conn in
                   ("並且", "而且", "但是", "所以", "同時", "不過", "然而",
                    "接著", "然後", "以及", "並於", "並", "而", "且", "但", "與")),
            f"切口不在分句處：{shortened!r} + {remainder[:4]!r}",
        )


def _make_short_video(path, *, duration=11.0):
    """真實 1080x1920 帶音軌 Shorts 成片（ffprobe 長度約 duration 秒）。"""
    subprocess.run(
        [FFMPEG, "-nostdin", "-y",
         "-f", "lavfi", "-i",
         f"testsrc2=size=1080x1920:rate=30:duration={duration}",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "30",
         "-c:a", "aac", "-b:a", "128k", "-shortest", str(path)],
        check=True, capture_output=True, text=True, timeout=300,
    )
    return str(path)


class ShortsTitleNarrationAlignmentTests(unittest.TestCase):
    def test_short_title_follows_narration_headline_not_first_slide(self):
        """選項 (b)：標題跟口播走。run 情境下標題必須是 RSI 主題，不得是 Hylo。"""
        title = youtube_uploader.build_daily_short_title(RUN_SDATA)
        self.assertNotIn("Hylo", title)
        self.assertIn("11.35", title)
        self.assertTrue(title.endswith(" #Shorts"))

    def test_short_title_falls_back_to_first_slide_without_editorial_lead(self):
        """無本集主軸時才退回第一張投影片標題（舊 fallback 不變）。"""
        title = youtube_uploader.build_daily_short_title({
            "slide_news_details": [{"slide_title": "Hylo Protocol 遭受 Solana 漏洞攻擊"}],
        })
        self.assertIn("Hylo", title)

    def test_short_topic_headline_is_the_same_source_as_narration(self):
        """標題與口播共用 short_topic_headline；renderer 確實用它算 headline。"""
        from media.short_strategy import short_topic_headline
        headline = short_topic_headline(RUN_SDATA, clean_slide_title)
        self.assertIn("11.35", headline)
        self.assertNotIn("Hylo", headline)
        from media import short_renderer
        source = inspect.getsource(short_renderer.render_short_video)
        self.assertIn("short_topic_headline(sdata, script_writer.clean_slide_title)", source)

    def test_long_short_title_breaks_at_clause_not_mid_sentence(self):
        """超長標題在分句處斷開，不得句中硬截。"""
        sdata = dict(RUN_SDATA)
        sdata["editorial_lead"] = (
            "在比特幣下探十一點三五歷史超賣極端值後放量換手是否意味築底反彈"
            "市場情緒極度恐慌恐懼貪婪指數僅剩七點投資人該如何看待後市發展"
            "以及長期持有者是否應該繼續定期定額買進比特幣現貨部位"
        )
        title = youtube_uploader.build_daily_short_title(sdata)
        self.assertLessEqual(len(title), 100)
        self.assertTrue(title.endswith(" #Shorts"))
        topic = title[: -len(" #Shorts")]
        self.assertFalse(topic.endswith(tuple(_DANGLING_ENDINGS)), topic)
        # 切口必須落在分句處：剩下的原文以連詞／句讀開頭，否則就是句中硬截。
        lead = clean_slide_title(sdata["editorial_lead"])
        self.assertTrue(lead.startswith(topic), topic)
        remainder = lead[len(topic):]
        self.assertTrue(
            not remainder or remainder[0] in "，。！？、；： "
            or any(remainder.startswith(conn) for conn in
                   ("並且", "而且", "但是", "所以", "同時", "不過", "然而",
                    "接著", "然後", "以及", "並於", "並", "而", "且", "但", "與")),
            f"標題句中硬截：{topic!r} + {remainder[:4]!r}",
        )


class ShortsDescriptionDurationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tempdir = tempfile.TemporaryDirectory()
        cls.short_path = _make_short_video(
            os.path.join(cls._tempdir.name, "daily_short.mp4"), duration=11.0,
        )
        # 以 ffprobe 直接驗證 fixture 長度，不依賴被測的新 helper。
        probe = subprocess.run(
            [shutil.which("ffprobe") or "ffprobe", "-v", "error",
             "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", cls.short_path],
            capture_output=True, text=True, timeout=30,
        )
        cls.probed = float(probe.stdout.strip())
        assert abs(cls.probed - 11.0) < 0.5, cls.probed

    @classmethod
    def tearDownClass(cls):
        cls._tempdir.cleanup()

    def _chdir_temp(self):
        directory = tempfile.TemporaryDirectory()
        previous = os.getcwd()
        os.chdir(directory.name)
        self.addCleanup(lambda: (os.chdir(previous), directory.cleanup()))
        return directory.name

    def test_bundle_description_uses_actual_short_duration(self):
        """真實 build_daily_publish_bundle：11 秒成片寫「11 秒快訊」，不再寫 50 秒。"""
        self._chdir_temp()
        bundle = bau.build_daily_publish_bundle(
            main_render={"chapter_lines": "00:00 開場\n00:10 主題\n00:20 結尾"},
            short_video_path=self.short_path,
            yt_title="測試主片標題",
            yt_description="測試主片說明",
            short_title="測試 Shorts 標題 #Shorts",
            first_comment="測試首評論",
            main_video_id="PREVIEW_NO_UPLOAD",
            today_str="2026年12月14日",
            broll_credits="",
        )
        self.assertIn("11 秒快訊", bundle["short_description"])
        self.assertNotIn("50 秒快訊", bundle["short_description"])
        with open("publish_bundle.json", encoding="utf-8") as handle:
            on_disk = json.load(handle)
        self.assertIn("11 秒快訊", on_disk["short_description"])

    def test_upload_short_video_description_uses_actual_duration(self):
        """真實 upload_short_video（測試模式）：說明欄取實際片長。"""
        self._chdir_temp()
        video_id = youtube_uploader.upload_short_video(
            None, short_path=self.short_path, main_video_id="PREVIEW_NO_UPLOAD",
            cur_p=47758, fng_num=7, today_str="2026年12月14日",
            short_title="測試 Shorts 標題 #Shorts",
        )
        self.assertEqual(video_id, "TEST_SHORT_VIDEO_ID")
        with open("youtube_metadata.txt", encoding="utf-8") as handle:
            metadata = handle.read()
        self.assertIn("11 秒快訊", metadata)
        self.assertNotIn("50 秒快訊", metadata)

    def test_description_without_measurable_duration_writes_no_number(self):
        """量不到片長時不寫秒數，絕不寫推測數字。"""
        self._chdir_temp()
        bundle = bau.build_daily_publish_bundle(
            main_render={"chapter_lines": "00:00 開場\n00:10 主題\n00:20 結尾"},
            short_video_path=os.path.join(self._tempdir.name, "missing.mp4"),
            yt_title="測試主片標題",
            yt_description="測試主片說明",
            short_title="測試 Shorts 標題 #Shorts",
            first_comment="測試首評論",
            main_video_id="PREVIEW_NO_UPLOAD",
            today_str="2026年12月14日",
            broll_credits="",
        )
        self.assertNotIn("50 秒快訊", bundle["short_description"])
        self.assertNotRegex(bundle["short_description"], r"\d+ 秒快訊")
        from youtube_uploader import build_short_description_intro
        self.assertEqual(
            build_short_description_intro("2026年12月14日", None),
            "2026年12月14日 幣圈市場快訊。",
        )
        self.assertNotIn("50", build_short_description_intro("2026年12月14日", None))


class ShortsOutroSilenceTests(unittest.TestCase):
    def test_bed_leading_silence_measurement(self):
        """前導靜音量測：合成 0.75 秒靜音＋正弦波應量到約 0.75 秒；
        無前導靜音回 0。真實床音樂現開頭已可聞（0–0.25s mean
        -28.3dB），不再綁死舊素材的 0.75 秒淡入靜音假設，只驗
        量測值落在合理範圍。"""
        from media.branding import _bed_leading_silence_seconds
        if not BED_PATH.is_file():
            self.skipTest(f"床音樂缺失：{BED_PATH}")
        offset = _bed_leading_silence_seconds(str(BED_PATH))
        self.assertGreaterEqual(offset, 0.0)
        self.assertLessEqual(offset, 1.0)
        with tempfile.TemporaryDirectory() as directory:
            audible_path = os.path.join(directory, "audible.wav")
            subprocess.run(
                [FFMPEG, "-nostdin", "-y", "-f", "lavfi", "-i",
                 "sine=frequency=440:duration=2", "-c:a", "pcm_s16le", audible_path],
                check=True, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(
                _bed_leading_silence_seconds(audible_path), 0.0,
            )
            silent_lead_path = os.path.join(directory, "silent_lead.wav")
            subprocess.run(
                [FFMPEG, "-nostdin", "-y", "-f", "lavfi", "-i",
                 "anullsrc=r=48000:cl=stereo", "-f", "lavfi", "-i",
                 "sine=frequency=440:duration=2",
                 "-filter_complex",
                 "[0:a]atrim=0:0.75[sil];[1:a]aresample=48000,"
                 "aformat=channel_layouts=stereo[tone];"
                 "[sil][tone]concat=n=2:v=0:a=1[out]",
                 "-map", "[out]", "-c:a", "pcm_s16le", silent_lead_path],
                check=True, capture_output=True, text=True, timeout=60,
            )
            measured = _bed_leading_silence_seconds(silent_lead_path)
            self.assertGreaterEqual(measured, 0.5)
            self.assertLessEqual(measured, 1.0)

    def test_short_outro_bed_starts_audible(self):
        """真實 create_short_outro_video：片尾開頭 0.25 秒必須可聞，
        前 1.5 秒不得有 ≥0.5 秒靜音段（舊程式開頭 0.75 秒約 −66 dBFS）。"""
        if not BED_PATH.is_file():
            self.skipTest(f"床音樂缺失：{BED_PATH}")
        if not os.path.isfile(CJK_FONT):
            self.skipTest(f"CJK 字體缺失：{CJK_FONT}")
        with tempfile.TemporaryDirectory() as directory:
            output_path = os.path.join(directory, "short_outro.mp4")
            frame_path = os.path.join(directory, "short_outro.png")
            result = create_short_outro_video(
                output_path=output_path,
                frame_path=frame_path,
                cat_avatar_path=os.path.join(directory, "missing-cat.png"),
                dog_avatar_path=os.path.join(directory, "missing-dog.png"),
                get_system_font_path=lambda: CJK_FONT,
                width=360,
                height=640,
                duration=3.0,
                fps=30,
                bed_audio_path=str(BED_PATH),
            )
            self.assertEqual(result, output_path)
            first_quarter = _mean_volume_db(output_path, 0, 0.25)
            self.assertGreater(
                first_quarter, -50.0,
                f"片尾開頭 0.25 秒仍近靜音：{first_quarter} dB",
            )
            gaps = _silence_gaps(output_path, noise_db=-50, min_silence=0.5)
            leading_gaps = [gap for gap in gaps if gap[0] < 1.5]
            self.assertEqual(leading_gaps, [], f"片尾開頭仍有靜音段：{gaps}")


class ShortsBeatTruncationTests(unittest.TestCase):
    def test_beat_text_ends_on_complete_clause(self):
        """run 49131675876 的 beat 01／02 截斷實例：改寫後必須是完整分句。"""
        _assert_complete_clause(
            self, TRUNCATED_BEAT_01, shorten_short_beat_text(TRUNCATED_BEAT_01),
        )
        self.assertEqual(len(TRUNCATED_BEAT_02_PREFIX), 35)
        self.assertEqual(TRUNCATED_BEAT_02[35], "並")
        _assert_complete_clause(
            self, TRUNCATED_BEAT_02, shorten_short_beat_text(TRUNCATED_BEAT_02),
        )

    def test_build_short_beats_never_ends_on_dangling_word(self):
        beats = build_short_beats(
            TRUNCATED_BEAT_01, TRUNCATED_BEAT_02,
            "鏈上數據顯示交易所流入增加並且長期持有者仍在累積部位",
            "想看完整推演，請觀看今天的正片",
            total_duration=11.0,
        )
        self.assertTrue(beats)
        for beat in beats:
            self.assertLessEqual(len(beat["text"]), 36)
            self.assertFalse(
                beat["text"].endswith(tuple(_DANGLING_ENDINGS)), beat["text"],
            )

    def test_beat_shorten_keeps_existing_budget_contract(self):
        """舊契約不變：超長文案仍壓到 36 字內、且確實被縮短。"""
        long_text = "比特幣現價四萬六千八百五十五美元，九十日均線八萬七千三百九十六美元，回撤四成六，市場情緒全面轉弱"
        shortened = shorten_short_beat_text(long_text)
        self.assertLessEqual(len(shortened), 36)
        self.assertNotEqual(shortened, long_text)


if __name__ == "__main__":
    unittest.main()
