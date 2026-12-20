"""WordBoundary TTS synthesis, procedural SFX (including rimshot for cold jokes),
ducked BGM, channel outro integration, and -14 LUFS EBU R128 mastering."""

from __future__ import annotations

import asyncio
import json
import math
import os
import subprocess
import wave
from pathlib import Path
from typing import Any

import edge_tts
import numpy as np

from .text_tracks import build_tts_text, normalize_display_text

SR = 48000
VOICES = {
    "dog": "zh-TW-YunJheNeural",
    "cat": "zh-TW-HsiaoChenNeural",
}


def trim_wav_silence(wav_path: str | Path, thresh: float = 0.012, pad_ms: int = 22) -> tuple[float, float]:
    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if len(arr) == 0:
        return 0.1, 0.0
    win = max(1, int(sr * 0.01))
    rms = np.sqrt(np.convolve(arr * arr, np.ones(win) / win, mode="same"))
    idx = np.where(rms > thresh)[0]
    if len(idx) == 0:
        return len(arr) / sr, 0.0
    pad = int(sr * pad_ms / 1000.0)
    s = max(0, int(idx[0]) - pad)
    e = min(len(arr), int(idx[-1]) + pad)
    trimmed = (np.clip(arr[s:e], -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(trimmed.tobytes())
    return len(trimmed) / sr, s / sr


def estimate_word_boundaries(text: str, duration: float) -> list[dict[str, Any]]:
    """Azure 備援無 WordBoundary 時，以字數比例估算逐字時間。

    只供字幕高亮節奏，不冒充實測邊界；總長與音檔實測一致。
    """
    chars = [c for c in str(text or "") if not c.isspace()]
    if not chars or duration <= 0:
        return []
    step = float(duration) / len(chars)
    return [{"t": round(i * step, 3), "dur": round(step, 3), "w": c}
            for i, c in enumerate(chars)]


def azure_tts_fallback(text: str, voice: str, mp3_path: str) -> bool:
    """edge_tts 被服務端關連線時的 Azure 備援（同正式管線聲線）。

    2026-12-21 v2 run 50679294387：edge_tts ConnectionClosed
    BeforeAudio 重試 8 次仍失敗、整支無 artifact。無 key 回
    False 由呼叫端拋原錯誤，不靜默產無聲片。
    """
    import html as _html
    import urllib.request
    key = os.environ.get("AZURE_SPEECH_KEY", "").strip()
    region = (os.environ.get("AZURE_SPEECH_REGION", "").strip()
              or "eastasia")
    if not key:
        return False
    ssml = ("<speak version='1.0' xml:lang='zh-TW'>"
            f"<voice name='{voice}'>"
            f"<prosody rate='+10%'>"
            f"{_html.escape(str(text), quote=False)}"
            "</prosody></voice></speak>")
    req = urllib.request.Request(
        f"https://{region}.tts.speech.microsoft.com"
        "/cognitiveservices/v1",
        data=ssml.encode("utf-8"), method="POST",
        headers={"Ocp-Apim-Subscription-Key": key,
                 "Content-Type": "application/ssml+xml",
                 "X-Microsoft-OutputFormat":
                     "audio-24khz-96kbitrate-mono-mp3",
                 "User-Agent": "daily-crypto-podcast-v2"})
    with urllib.request.urlopen(req, timeout=60) as response:
        audio = response.read()
    if not audio:
        return False
    with open(mp3_path, "wb") as fp:
        fp.write(audio)
    print(f"[v2 TTS] edge_tts 失敗，Azure 備援成功 voice={voice}")
    return True


async def gen_tts_beats(beats: list[dict[str, Any]], out_dir: str | Path) -> dict[str, tuple[str, float, list[dict[str, Any]]]]:
    os.makedirs(out_dir, exist_ok=True)
    sem = asyncio.Semaphore(2)

    async def one(b: dict[str, Any]):
        mp3 = os.path.join(str(out_dir), f"beat_{b['id']}.mp3")
        wav = os.path.join(str(out_dir), f"beat_{b['id']}.wav")
        wb_json = os.path.join(str(out_dir), f"beat_{b['id']}.wb.json")
        if not (os.path.exists(wav) and os.path.exists(wb_json)):
            async with sem:
                wbs = []
                tts_spoken = build_tts_text(
                    normalize_display_text(b.get("tts_text") or b["text"]))
                for attempt in range(3):
                    try:
                        wbs = []
                        comm = edge_tts.Communicate(
                            tts_spoken,
                            VOICES[b["speaker"]],
                            rate="+10%",  # uniform rate only; no per-beat pitch/rate tags (channel rule)
                            boundary="WordBoundary",
                        )
                        with open(mp3, "wb") as fp:
                            async for chunk in comm.stream():
                                if chunk["type"] == "audio":
                                    fp.write(chunk["data"])
                                elif chunk["type"] == "WordBoundary":
                                    wbs.append({
                                        "t": round(chunk["offset"] / 1e7, 3),
                                        "dur": round(chunk["duration"] / 1e7, 3),
                                        "w": chunk["text"],
                                    })
                        break
                    except Exception:
                        if attempt == 2:
                            if azure_tts_fallback(
                                    tts_spoken, VOICES[b["speaker"]],
                                    mp3):
                                wbs = []
                                break
                            raise
                        await asyncio.sleep(0.8 * (attempt + 1))
                subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-i", mp3, "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", wav],
                    check=True,
                )
                dur, lead_trim = trim_wav_silence(wav)
                if not wbs:
                    wbs = estimate_word_boundaries(tts_spoken, dur)
                    lead_trim = 0.0
                for w in wbs:
                    w["t"] = round(max(0.0, w["t"] - lead_trim), 3)
                with open(wb_json, "w", encoding="utf-8") as fp:
                    json.dump({"dur": dur, "words": wbs}, fp, ensure_ascii=False)
                await asyncio.sleep(0.18)
        with open(wb_json, encoding="utf-8") as fp:
            meta = json.load(fp)
        return b["id"], wav, meta["dur"], meta["words"]

    res = await asyncio.gather(*[one(b) for b in beats])
    return {bid: (wav, dur, words) for bid, wav, dur, words in res}


def synth_sfx(kind: str, dur: float = 0.35) -> np.ndarray:
    n = max(1, int(SR * dur))
    t = np.linspace(0, dur, n, endpoint=False, dtype=np.float32)
    rng = np.random.RandomState(42)
    if kind == "slam":
        freq = 140 * np.exp(-t * 14) + 36
        sig = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 8.5)
        noise = rng.randn(n).astype(np.float32) * np.exp(-t * 28) * 0.35
        return (sig + noise) * 0.65
    if kind == "whoosh":
        noise = rng.randn(n).astype(np.float32)
        env = np.sin(np.pi * t / dur) ** 1.6
        filt = np.convolve(noise, np.ones(18) / 18, mode="same")
        tone = np.sin(2 * np.pi * (220 + 600 * t / dur) * t) * 0.14
        return (filt * 0.9 + tone) * env * 0.40
    if kind == "beep":
        return np.sin(2 * np.pi * 1000 * t) * (1.0 - np.exp(-t * 120)) * np.exp(-np.maximum(0, t - dur + 0.04) * 60) * 0.38
    if kind == "pop":
        freq = 540 * np.exp(-t * 18) + 270
        return np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 22) * 0.48
    if kind == "ding":
        return (np.sin(2 * np.pi * 1318 * t) + 0.5 * np.sin(2 * np.pi * 1975 * t)) * np.exp(-t * 9.0) * 0.36
    if kind == "rimshot":
        # Playful ba-dum-tss cue for cold jokes!
        out = np.zeros(n, dtype=np.float32)
        for offset_s, f0, dec in [(0.0, 175.0, 22.0), (0.13, 130.0, 18.0)]:
            i0 = int(offset_s * SR)
            if i0 < n:
                tt = t[: n - i0]
                out[i0:] += np.sin(2 * np.pi * f0 * tt) * np.exp(-tt * dec) * 0.48
        i_cym = int(0.26 * SR)
        if i_cym < n:
            tt = t[: n - i_cym]
            out[i_cym:] += rng.randn(n - i_cym).astype(np.float32) * np.exp(-tt * 9.0) * 0.25
        return out
    if kind == "subdrop":
        freq = 95 * np.exp(-t * 4.5) + 32
        return np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 3.8) * 0.72
    if kind == "glitch":
        sig = rng.randn(n).astype(np.float32)
        gate = ((t * 45).astype(int) % 2 == 0).astype(np.float32)
        return sig * gate * np.exp(-t * 8) * 0.34
    return np.zeros(n, dtype=np.float32)


def synth_bgm(total_dur: float, dropout_ranges: list[tuple[float, float]] | None = None) -> np.ndarray:
    n = int(math.ceil(total_dur * SR))
    t = np.arange(n, dtype=np.float32) / SR
    bpm = 118.0
    beat_len = 60.0 / bpm
    notes = [73.42, 73.42, 87.31, 110.0, 65.41, 65.41, 82.41, 98.0]
    step_idx = (t / (beat_len / 2)).astype(int)
    freqs = np.array([notes[i % len(notes)] for i in step_idx], dtype=np.float32)
    phase = np.cumsum(2 * np.pi * freqs / SR)
    sub_phase = (t % (beat_len / 2)) / (beat_len / 2)
    bass = (np.sin(phase) * 0.6 + np.sin(phase * 2) * 0.18) * np.exp(-sub_phase * 3.5)

    kick_t = t % beat_len
    kick_f = 108 * np.exp(-kick_t * 28) + 42
    kick = np.sin(2 * np.pi * np.cumsum(kick_f) / SR) * np.exp(-kick_t * 14) * 0.30
    pad = (np.sin(2 * np.pi * 293.66 * t) + 0.55 * np.sin(2 * np.pi * 349.23 * t) + 0.45 * np.sin(2 * np.pi * 440.0 * t)) * 0.075
    bgm = (bass * 0.28 + kick * 0.22 + pad) * 0.22

    fade = np.minimum(1.0, t / 0.4) * np.minimum(1.0, (total_dur - t) / 0.8)
    bgm *= np.clip(fade, 0.0, 1.0)
    for d0, d1 in (dropout_ranges or []):
        i0, i1 = max(0, int(d0 * SR)), min(n, int(d1 * SR))
        bgm[i0:i1] *= 0.02
    return bgm


def load_audio_mono(path: str | Path, max_dur: float | None = None) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-i", str(path)]
    if max_dur is not None:
        cmd += ["-t", f"{max_dur:.3f}"]
    cmd += ["-ar", str(SR), "-ac", "1", "-f", "s16le", "-"]
    raw = subprocess.check_output(cmd)
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def mix_master_audio(
    work_dir: str | Path,
    total_dur: float,
    voice_buf: np.ndarray,
    sfx_events: list[dict[str, Any]],
    dropout_ranges: list[tuple[float, float]] | None = None,
    intro_audio_overlay: tuple[float, float, Path] | None = None,
    outro_audio_overlay: tuple[float, float, Path] | None = None,
) -> Path:
    n = len(voice_buf)
    bgm = synth_bgm(total_dur, dropout_ranges)[:n]

    win = int(SR * 0.08)
    v_env = np.sqrt(np.convolve(voice_buf * voice_buf, np.ones(win) / win, mode="same"))
    duck = np.where(v_env > 0.015, 0.30, 0.88).astype(np.float32)
    k = int(SR * 0.05)
    duck = np.convolve(duck, np.ones(k) / k, mode="same")

    mix = voice_buf * 0.98 + bgm * duck

    # Mix optional intro video audio cleanly during intro window
    if intro_audio_overlay is not None:
        t0, dur, src = intro_audio_overlay
        if src.exists():
            arr = load_audio_mono(src, max_dur=dur)
            i0 = int(t0 * SR)
            i1 = min(n, i0 + len(arr))
            if i1 > i0:
                mix[i0:i1] = arr[: i1 - i0] * 0.88

    # Mix channel outro.mp3 strictly AFTER last spoken word!
    if outro_audio_overlay is not None:
        t0, dur, src = outro_audio_overlay
        if src.exists():
            arr = load_audio_mono(src, max_dur=dur)
            fade_n = min(len(arr), int(SR * 1.2))
            if fade_n > 0:
                arr[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
            i0 = int(t0 * SR)
            i1 = min(n, i0 + len(arr))
            if i1 > i0:
                mix[i0:i1] = arr[: i1 - i0] * 0.78

    for ev in sfx_events:
        s_arr = synth_sfx(ev["kind"], ev.get("dur", 0.34))
        i0 = int(ev["t"] * SR)
        i1 = min(n, i0 + len(s_arr))
        if i1 > i0:
            mix[i0:i1] += s_arr[: i1 - i0] * ev.get("vol", 0.78)

    mix = np.tanh(mix * 1.04) * 0.92
    raw_wav = Path(work_dir) / "master_raw.wav"
    norm_wav = Path(work_dir) / "master_norm.wav"
    with wave.open(str(raw_wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(mix, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes())

    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(raw_wav),
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=8",
            "-ar", str(SR), "-ac", "2", str(norm_wav),
        ],
        check=True,
    )
    return norm_wav
