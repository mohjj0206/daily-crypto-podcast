import subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pytest
from scripts.audio_channel_gate import (
    EXPECTED_VOICES, MONO_TO_STEREO_AF, SPEECH_RATE_FACTOR,
    assert_voices, check_stereo_balance, prosody_rate_percent)


def _make(tmp, af, name="t.mp4"):
    p = tmp / name
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=3", "-af", af,
                    "-c:a", "aac", str(p)], check=True, capture_output=True)
    return str(p)


def test_voices_locked():
    assert_voices(EXPECTED_VOICES)
    with pytest.raises(ValueError):
        assert_voices({"cat": "zh-TW-HsiaoYuNeural", "dog": "zh-TW-YunJheNeural"})


def test_rate_12x():
    assert SPEECH_RATE_FACTOR == 1.2
    assert prosody_rate_percent() == "+20%"
    with pytest.raises(ValueError):
        prosody_rate_percent(1.0)


def test_mono_to_stereo_balanced(tmp_path):
    p = _make(tmp_path, f"{MONO_TO_STEREO_AF},loudnorm=I=-14:TP=-1.5:LRA=11")
    ev = check_stereo_balance(p)
    assert ev["channel_diff_db"] <= 3.0


def test_left_only_blocked(tmp_path):
    p = _make(tmp_path, "pan=stereo|c0=c0|c1=0*c0,loudnorm=I=-14:TP=-1.5:LRA=11")
    with pytest.raises(ValueError):
        check_stereo_balance(p)
