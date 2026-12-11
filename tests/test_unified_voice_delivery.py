"""Regression coverage for the unified channel voice and emotion delivery contract."""

import json
import tempfile
import unittest
from pathlib import Path

import presentation
from media.tts import (
    CHANNEL_TTS_PROFILE,
    DAILY_TTS_PROFILE,
    _resolve_voice_settings,
    write_voice_delivery_audit,
)


class UnifiedVoiceDeliveryTests(unittest.TestCase):
    def test_all_channel_programmes_share_taiwan_wavenet_b_a_at_native_1_2x(self):
        self.assertIs(CHANNEL_TTS_PROFILE, DAILY_TTS_PROFILE)
        self.assertEqual(CHANNEL_TTS_PROFILE["speaking_rate"], 1.2)
        self.assertNotIn("uniform_audio_rate", CHANNEL_TTS_PROFILE)
        male = _resolve_voice_settings("男", CHANNEL_TTS_PROFILE)
        female = _resolve_voice_settings("女", CHANNEL_TTS_PROFILE)
        self.assertEqual(male["primary_voice"], "cmn-TW-Wavenet-B")
        self.assertEqual(female["primary_voice"], "cmn-TW-Wavenet-A")

    def test_emotion_changes_ssml_pitch_rate_and_pauses_with_uniform_audio_base(self):
        # D 方案：audioConfig 基準統一 1.2x，情緒起伏由逐句 SSML 承擔。
        from media.tts import emotion_speaking_rate
        for tag in ("[excited]", "[serious]", "[data]", "[analytical]", "[debate]"):
            self.assertEqual(emotion_speaking_rate(f"{tag}測試", 1.2), 1.2)
        # 單句樣本（抖動序號 0）直接對應情緒表。
        serious = presentation.build_ssml_inner("[serious]這個風險不能忽略。")
        self.assertIn('rate="84%"', serious)
        self.assertIn('pitch="-5.0st"', serious)
        debate = presentation.build_ssml_inner("[debate]難道趨勢真的反轉了嗎？")
        self.assertIn('rate="96%"', debate)
        self.assertIn('pitch="+5.0st"', debate)
        excited = presentation.build_ssml_inner("[excited]市場出現超出預期的突破！")
        self.assertIn('rate="105%"', excited)
        self.assertIn('pitch="+6.0st"', excited)
        ssml = presentation.build_ssml_inner(
            "[serious]這個風險不能忽略。[debate]難道趨勢真的反轉了嗎？"
            "[excited]市場出現超出預期的突破！",
        )
        self.assertIn('<break time="360ms"/>', ssml)
        self.assertIn('<break time="100ms"/>', ssml)
        self.assertIn('<emphasis level="strong">', presentation.build_ssml_inner(
            "[analytical]真正重要的是資金流向。"
        ))

    def test_punctuation_drives_emotion_without_explicit_tags(self):
        self.assertEqual(presentation.infer_emotion("這次突破太驚人了！"), "excited")
        self.assertEqual(presentation.infer_emotion("結果呢……"), "serious")
        self.assertEqual(presentation.infer_emotion("但是，事情沒有這麼簡單。"), "debate")
        contrast = presentation.build_ssml_inner("價格上漲了，但是成交量沒有跟上。")
        self.assertIn('<emphasis level="strong">但是</emphasis>', contrast)

    def test_mini_story_and_special_topic_pass_the_shared_profile_and_ssml(self):
        mini = Path("build_minimal_story.py").read_text(encoding="utf-8")
        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        self.assertIn("voice_profile=CHANNEL_TTS_PROFILE", mini)
        self.assertIn("write_voice_delivery_audit(", mini)
        self.assertIn("SPECIAL_TOPIC_TTS_PROFILE = CHANNEL_TTS_PROFILE", special)
        self.assertIn("pronounce_text=presentation.pronounce_for_tts", special)
        self.assertIn("write_voice_delivery_audit(", special)
        self.assertNotIn('"input_format": "text"', special)
        tutorial = Path("media/tutorial_episode.py").read_text(encoding="utf-8")
        tutorial_short = Path("media/tutorial_short.py").read_text(encoding="utf-8")
        self.assertIn("voice_profile=CHANNEL_TTS_PROFILE", tutorial)
        self.assertIn("voice_profile=CHANNEL_TTS_PROFILE", tutorial_short)
        self.assertIn("tutorial_voice_delivery_audit.json", tutorial)
        self.assertIn("tutorial_short_voice_delivery_audit.json", tutorial_short)

    def test_voice_delivery_audit_records_emotions_and_measured_durations(self):
        dialogues = [
            ("男", "比特幣出現突破，創下新高！"),
            ("女", "但這個風險不能忽略。"),
            ("女", "目前 RSI 是 42 點。"),
        ]
        results = [
            (0, "a.mp3", dialogues[0][1], 2.5),
            (1, "b.mp3", dialogues[1][1], 3.0),
            (2, "c.mp3", dialogues[2][1], 1.5),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "voice_audit.json"
            report = write_voice_delivery_audit(
                str(path), "unit_test", dialogues, results,
                CHANNEL_TTS_PROFILE, presentation.infer_emotion,
            )
            saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(report["speaking_rate"], 1.2)
        self.assertFalse(report["uniform_audio_rate"])
        self.assertEqual(report["segment_count"], 3)
        self.assertEqual(report["measured_audio_duration_seconds"], 7.0)
        self.assertEqual(report["segments_missing_duration"], 0)
        self.assertEqual(report["emotion_counts"]["excited"], 1)
        self.assertEqual(report["emotion_counts"]["serious"], 1)
        self.assertEqual(report["emotion_counts"]["data"], 1)
        self.assertEqual(saved["segments"][0]["configured_primary_voice"], "cmn-TW-Wavenet-B")
        self.assertEqual(saved["segments"][1]["configured_primary_voice"], "cmn-TW-Wavenet-A")


if __name__ == "__main__":
    unittest.main()
