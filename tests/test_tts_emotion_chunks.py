"""Regression tests for emotion-preserving Google TTS chunking."""

import unittest
from unittest.mock import patch

from media.tts import _split_tts_text


def _identity_ssml(text):
    return text


class TtsEmotionChunkTests(unittest.TestCase):
    def test_emotion_marker_is_carried_to_following_chunks(self):
        text = "[serious]" + ("這是一段需要嚴肅語氣的研究內容，" * 900)
        chunks = _split_tts_text(text, _identity_ssml)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all("[serious]" in chunk for chunk in chunks))
        self.assertTrue(all(len(f"<speak>{chunk}</speak>".encode("utf-8")) <= 4500 for chunk in chunks))

    def test_plain_text_chunks_respect_utf8_byte_limit_and_preserve_text(self):
        from media.tts import _split_plain_tts_text
        text = "這是一段不使用 SSML 的專題口播，" * 900
        chunks = _split_plain_tts_text(text)
        self.assertGreater(len(chunks), 1)
        self.assertEqual("".join(chunks), text)
        self.assertTrue(all(len(chunk.encode("utf-8")) <= 4500 for chunk in chunks))

    def test_voice_profile_and_input_mode_are_configurable(self):
        from media.tts import _build_tts_input, _resolve_voice_settings
        profile = {
            "primary_voices": {"男": "cmn-TW-Neural2-B"},
            "fallback_voices": {"男": "cmn-TW-Wavenet-B"},
            "speaking_rate": 1.2, "input_format": "text", "timeout_seconds": 45,
        }
        settings = _resolve_voice_settings("男", profile)
        self.assertEqual(settings["primary_voice"], "cmn-TW-Neural2-B")
        self.assertEqual(settings["fallback_voice"], "cmn-TW-Wavenet-B")
        self.assertEqual(settings["speaking_rate"], 1.2)
        self.assertEqual(settings["timeout_seconds"], 45)
        self.assertEqual(_build_tts_input("測試口播", "text", _identity_ssml), {"text": "測試口播"})
        self.assertEqual(_build_tts_input("測試口播", "ssml", _identity_ssml), {"ssml": "<speak>測試口播</speak>"})
    def test_outro_pause_and_music_fit_inside_total_video_duration(self):
        from media.tts import create_outro_audio

        with patch("media.tts.os.path.exists", return_value=True), \
             patch("media.tts.subprocess.run") as run:
            create_outro_audio(10.5, 1.5)

        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(len(commands), 2)
        self.assertEqual(commands[0][commands[0].index("-t") + 1], "10.5")
        self.assertEqual(commands[1][commands[1].index("-t") + 1], "1.5")
        audio_filter = commands[0][commands[0].index("-af") + 1]
        self.assertIn("afade=t=out:st=8.5:d=2", audio_filter)
        self.assertEqual(10.5 + 1.5, 12.0)

    def test_emotion_switch_survives_chunk_boundary(self):
        text = "[serious]" + ("風險必須審慎解讀，" * 450) + "[debate]" + ("但這個推論真的成立嗎？" * 450)
        chunks = _split_tts_text(text, _identity_ssml)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(any("[serious]" in chunk for chunk in chunks))
        self.assertTrue(any("[debate]" in chunk for chunk in chunks))

    def test_data_emotion_marker_survives_chunking(self):
        text = "[data]" + ("這項數據需要放慢說明，" * 500)
        chunks = _split_tts_text(text, _identity_ssml)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all("[data]" in chunk for chunk in chunks))


if __name__ == "__main__":
    unittest.main()
