"""共用音訊素材生成與人聲／墊音混音功能。"""

import math
import os
import struct
import subprocess
import wave


def _write_pcm_wav(path, samples, rate):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "w") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        frames = bytearray()
        for sample in samples:
            clipped = max(-1.0, min(1.0, sample))
            frames.extend(struct.pack("<h", int(clipped * 32767)))
        handle.writeframes(frames)


def _ambient_pad_samples():
    rate = 22050
    seconds = 16
    count = rate * seconds
    tones = ((98.0, 0.22), (123.0, 0.14), (147.0, 0.09), (196.0, 0.04))
    samples = []
    for index in range(count):
        moment = index / rate
        tremolo = 0.84 + 0.16 * math.sin(2 * math.pi * 0.125 * moment)
        value = 0.0
        for frequency, gain in tones:
            value += gain * math.sin(2 * math.pi * frequency * moment)
        samples.append(value * tremolo * 0.5)
    return samples, rate


def _chime_samples():
    rate = 44100
    seconds = 0.35
    count = int(rate * seconds)
    samples = []
    for index in range(count):
        moment = index / rate
        first = math.sin(2 * math.pi * 740.0 * moment) * math.exp(-11 * moment)
        second_t = max(0.0, moment - 0.12)
        second = math.sin(2 * math.pi * 988.0 * moment) * math.exp(-10 * second_t) * (1 if moment >= 0.12 else 0)
        samples.append((first * 0.45 + second * 0.28) * 0.7)
    return samples, rate


def ensure_broadcast_audio():
    """缺少內建音檔時用標準庫生成。自訂 mp3 優先。"""
    folder = os.path.join("assets", "audio")
    os.makedirs(folder, exist_ok=True)
    bgm_path = os.path.join(folder, "bgm_ambient.wav")
    sfx_path = os.path.join(folder, "sfx_transition.wav")
    custom_bgm = os.path.join(folder, "custom_bgm.mp3")
    custom_sfx = os.path.join(folder, "custom_sfx.mp3")
    if not os.path.exists(bgm_path):
        samples, rate = _ambient_pad_samples()
        _write_pcm_wav(bgm_path, samples, rate)
        print(f"已生成內建環境墊音 {bgm_path}")
    if not os.path.exists(sfx_path):
        samples, rate = _chime_samples()
        _write_pcm_wav(sfx_path, samples, rate)
        print(f"已生成內建轉場提示音 {sfx_path}")
    return (
        custom_bgm if os.path.exists(custom_bgm) else bgm_path,
        custom_sfx if os.path.exists(custom_sfx) else sfx_path,
    )


def mix_voice_with_bed(speech_path, output_path, transition_times):
    """人聲維持原音量，墊音約 -28dB，轉場提示音約 -18dB。"""
    bgm_path, sfx_path = ensure_broadcast_audio()
    stamps = []
    for raw in transition_times or []:
        try:
            stamp = float(raw)
        except (TypeError, ValueError):
            continue
        if stamp < 0.05 or any(abs(stamp - old) < 0.25 for old in stamps):
            continue
        stamps.append(stamp)
    stamps = stamps[:40]
    command = ["ffmpeg", "-y", "-i", speech_path, "-stream_loop", "-1", "-i", bgm_path]
    for _stamp in stamps:
        command.extend(["-i", sfx_path])
    filters = [
        "[0:a]aformat=sample_rates=44100:channel_layouts=stereo[speech]",
        "[1:a]volume=0.0398,aformat=sample_rates=44100:channel_layouts=stereo[bgm]",
    ]
    labels = ["[speech]", "[bgm]"]
    for index, stamp in enumerate(stamps):
        delay = int(round(stamp * 1000))
        filters.append(
            f"[{index + 2}:a]volume=0.0794,adelay={delay}|{delay},"
            "aformat=sample_rates=44100:channel_layouts=stereo"
            f"[sfx{index}]"
        )
        labels.append(f"[sfx{index}]")
    filters.append(
        "".join(labels)
        + f"amix=inputs={len(labels)}:duration=first:normalize=0:dropout_transition=0[mix]"
    )
    command.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[mix]",
        "-c:a", "libmp3lame", "-b:a", "192k",
        output_path,
    ])
    subprocess.run(command, check=True)
    print(f"已混入墊音與 {len(stamps)} 個轉場提示音：{output_path}")
