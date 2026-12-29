#!/usr/bin/env python3
"""Align Azure zh-TW audio to script characters with faster-whisper word timestamps."""
import json, subprocess, wave, difflib, sys
from pathlib import Path
import numpy as np
from faster_whisper import WhisperModel
try:
    from opencc import OpenCC
    conv = OpenCC("s2tw").convert
except Exception:
    conv = lambda x: x

ROOT = Path("/workspace/anti_scam_ep01")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "azure" / "azure-tts-batch-wavs"
OUTD = ROOT / "tts"
OUTD.mkdir(exist_ok=True)
script = json.loads((ROOT / "script.json").read_text())
model = WhisperModel("medium", device="cpu", compute_type="int8", local_files_only=True)

def clean(s):
    return "".join(c for c in conv(s) if c.isalnum())

report = {}
for b in script["beats"] + script["shorts_beats"]:
    name = f"{b['id']}_{b['speaker']}.wav"
    src = SRC / name
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(src), "-ar", "48000", "-ac", "1", "-f", "s16le", "-"])
    a = np.frombuffer(raw, np.int16)
    audio16 = np.frombuffer(subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(src), "-ar", "16000", "-ac", "1", "-f", "f32le", "-"]), np.float32)
    segs, info = model.transcribe(audio16, language="zh", word_timestamps=True, beam_size=5,
                                  condition_on_previous_text=False, vad_filter=False)
    def collect(segments):
        out = []
        for seg in segments:
            for w in seg.words or []:
                out.append(dict(t=float(w.start), dur=float(w.end - w.start), w=conv(w.word).strip()))
        return out
    ws = collect(segs)
    tries = 0
    while not ws and tries < 3:
        tries += 1
        segs, info = model.transcribe(audio16, language="zh", word_timestamps=True, beam_size=5,
                                      initial_prompt=b["tts"] if tries > 1 else None,
                                      condition_on_previous_text=False, vad_filter=False)
        ws = collect(segs)
    rc, rt = [], []
    for w in ws:
        cs = clean(w["w"])
        for j, c in enumerate(cs):
            rc.append(c)
            rt.append((w["t"] + w["dur"] * j / len(cs), w["t"] + w["dur"] * (j + 1) / len(cs)))
    target = clean(b["tts"])
    if not rc:
        raise RuntimeError("No recognition " + name)
    times = [None] * len(target)
    sm = difflib.SequenceMatcher(None, target, "".join(rc), autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                times[i1 + k] = rt[j1 + k]
        elif i2 > i1:
            if j2 > j1:
                lo = rt[j1][0]; hi = rt[j2 - 1][1]
            else:
                lo = rt[j1 - 1][1] if j1 > 0 else 0
                hi = rt[j1][0] if j1 < len(rt) else len(a) / 48000
            if hi < lo:
                hi = lo
            for k in range(i2 - i1):
                times[i1 + k] = (lo + (hi - lo) * k / (i2 - i1), lo + (hi - lo) * (k + 1) / (i2 - i1))
    af = a.astype(np.float32) / 32768
    hop = 480
    rms = np.array([np.sqrt(np.mean(af[k:k + hop] ** 2)) for k in range(0, len(af) - hop + 1, hop)])
    active = np.where(rms > max(0.008, float(rms.max()) * 0.035))[0]
    onset = float(active[0] * 0.01); offset = float((active[-1] + 1) * 0.01)
    start = max(0, onset - 0.08); end = min(len(a) / 48000, offset + 0.20)
    si = int(start * 48000); ei = int(end * 48000)
    with wave.open(str(OUTD / name), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000); w.writeframes(a[si:ei].tobytes())
    # map cleaned-char times back to original text chars (non-alnum chars inherit neighbours)
    words = []
    ci = 0
    last = (onset, onset)
    for ch in b["tts"]:
        if clean(ch):
            tm = times[ci] if ci < len(times) and times[ci] else last
            ci += 1
            last = tm
        else:
            tm = last
        t0, t1 = tm
        words.append(dict(offset=round(max(0.0, t0 - start), 4), duration=round(max(0.03, t1 - t0), 4), text=ch))
    (OUTD / (Path(name).stem + ".wb.json")).write_text(json.dumps(words, ensure_ascii=False))
    match = round(sum(m.size for m in sm.get_matching_blocks()) / max(1, len(target)), 3)
    report[b["id"]] = dict(dur=round((ei - si) / 48000, 3), match=match, recognized="".join(w["w"] for w in ws))
    print(b["id"], report[b["id"]]["dur"], match, flush=True)
(ROOT / "align_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
print("main speech", round(sum(v["dur"] for k, v in report.items() if not k.startswith("sh")), 2))
print("shorts speech", round(sum(v["dur"] for k, v in report.items() if k.startswith("sh")), 2))
