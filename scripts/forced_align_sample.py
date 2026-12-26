#!/usr/bin/env python3
"""Forced alignment 小樣（Mo 2026-12-26 同意試，不接正式管線）。

做法：Azure TTS 逐句合成已知劇本，句間插入已知長度靜音拼成一檔，
每句真實起訖時間已知（ground truth）。再跑 sub-align（WhisperX forced
alignment）對齊原劇本，量測逐句起訖誤差；同時跑 Azure STT 對照。
結果寫 docs/forced_align_sample_result.json。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path

SENTENCES = [
    "比特幣今天站回五萬美元，市場情緒明顯回溫。",
    "以太幣質押退出排隊，牽動短線賣壓。",
    "交易所存款漏洞已經修補，客戶資金沒有受影響。",
    "長期持有現貨分批買進，不用槓桿。",
]
GAP = 0.7  # 句間靜音秒數
WORK = Path("fa_sample")
WORK.mkdir(exist_ok=True)


def tts(text: str, out: Path) -> None:
    key = os.environ["AZURE_SPEECH_KEY"]
    region = os.environ.get("AZURE_SPEECH_REGION", "eastasia")
    ssml = (f"<speak version='1.0' xml:lang='zh-TW'>"
            f"<voice name='zh-TW-HsiaoChenNeural'>{text}</voice></speak>")
    req = urllib.request.Request(
        f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml.encode(), method="POST",
        headers={"Ocp-Apim-Subscription-Key": key,
                 "Content-Type": "application/ssml+xml",
                 "X-Microsoft-OutputFormat": "riff-16khz-16bit-mono-pcm"})
    out.write_bytes(urllib.request.urlopen(req, timeout=60).read())


def build_audio() -> list[dict]:
    frames, truth, t = [], [], 0.0
    rate = 16000
    for i, s in enumerate(SENTENCES):
        p = WORK / f"s{i}.wav"
        tts(s, p)
        with wave.open(str(p)) as w:
            assert w.getframerate() == rate
            data = w.readframes(w.getnframes())
        dur = len(data) / 2 / rate
        import struct
        samples = struct.unpack(f"<{len(data)//2}h", data)
        loud = [i for i, v in enumerate(samples) if abs(v) > 300]
        lead = loud[0] / rate if loud else 0
        trail = (loud[-1] + 1) / rate if loud else dur
        truth.append({"text": s, "start": round(t + lead, 3),
                      "end": round(t + trail, 3)})
        frames.append(data)
        frames.append(b"\x00\x00" * int(GAP * rate))
        t += dur + GAP
    with wave.open(str(WORK / "sample.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b"".join(frames))
    (WORK / "script.txt").write_text("\n".join(SENTENCES), encoding="utf-8")
    return truth


def parse_srt(path: Path) -> list[dict]:
    cues = []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8")):
        m = re.search(r"(\d+):(\d+):([\d,]+) --> (\d+):(\d+):([\d,]+)", block)
        if not m:
            continue
        g = m.groups()
        conv = lambda h, mi, s: int(h) * 3600 + int(mi) * 60 + float(s.replace(",", "."))
        text = block[m.end():].strip().replace("\n", "")
        cues.append({"start": conv(*g[:3]), "end": conv(*g[3:]), "text": text})
    return cues


def errors(truth: list[dict], cues: list[dict]) -> dict:
    pairs = []
    for i, tr in enumerate(truth):
        c = cues[i] if i < len(cues) else None
        pairs.append({"text": tr["text"], "truth_start": tr["start"],
                      "truth_end": tr["end"],
                      "cue_start": c["start"] if c else None,
                      "cue_end": c["end"] if c else None,
                      "start_err_ms": round(abs(c["start"] - tr["start"]) * 1000) if c else None,
                      "end_err_ms": round(abs(c["end"] - tr["end"]) * 1000) if c else None})
    se = [p["start_err_ms"] for p in pairs if p["start_err_ms"] is not None]
    ee = [p["end_err_ms"] for p in pairs if p["end_err_ms"] is not None]
    return {"pairs": pairs, "cue_count": len(cues),
            "mean_start_err_ms": round(sum(se) / len(se)) if se else None,
            "mean_end_err_ms": round(sum(ee) / len(ee)) if ee else None}


def main() -> int:
    truth = build_audio()
    result = {"tool": "sub-align 0.3.0 (MIT) + WhisperX forced alignment",
              "sentences": len(SENTENCES), "gap_s": GAP}
    t0 = time.time()
    r = subprocess.run([sys.executable, "-m", "sub_align.cli",
                        str(WORK / "sample.wav"), str(WORK / "script.txt"),
                        "--language", "zh", "--model", "small",
                        "-o", str(WORK / "aligned.srt")],
                       capture_output=True, text=True)
    result["sub_align_seconds"] = round(time.time() - t0, 1)
    result["sub_align_rc"] = r.returncode
    if r.returncode == 0 and (WORK / "aligned.srt").exists():
        result["sub_align"] = errors(truth, parse_srt(WORK / "aligned.srt"))
    else:
        result["sub_align_stderr_tail"] = r.stderr[-1500:]
    t0 = time.time()
    r = subprocess.run([sys.executable, "scripts/azure_free.py", "stt",
                        str(WORK / "sample.wav"), "--language", "zh-TW",
                        "--srt", str(WORK / "azure_stt.srt")],
                       capture_output=True, text=True)
    result["azure_stt_seconds"] = round(time.time() - t0, 1)
    result["azure_stt_rc"] = r.returncode
    if (WORK / "azure_stt.srt").exists():
        result["azure_stt"] = errors(truth, parse_srt(WORK / "azure_stt.srt"))
    else:
        result["azure_stt_stderr_tail"] = (r.stdout + r.stderr)[-1500:]
    Path("docs/forced_align_sample_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("sub_align") else 1


if __name__ == "__main__":
    raise SystemExit(main())
