#!/usr/bin/env python3
"""Pick the better of prompt/no-prompt alignments, then re-recognize weak beats."""
import json, subprocess, wave, difflib, shutil
from pathlib import Path
import numpy as np
from faster_whisper import WhisperModel
try:
    from opencc import OpenCC
    conv = OpenCC("s2tw").convert
except Exception:
    conv = lambda x: x

ROOT = Path("/workspace/anti_scam_ep01")
SRC = ROOT / "azure_v3" / "azure-tts-batch-wavs"
A = ROOT / "tts_medium_prompt"
B = ROOT / "tts_noprompt_full"
OUT = ROOT / "tts"
script = json.loads((ROOT / "script.json").read_text())
ra = json.loads((ROOT / "align_report_prompt.json").read_text())
rb = json.loads((ROOT / "align_report.json").read_text())
beats = script["beats"] + script["shorts_beats"]

def clean(s):
    return "".join(c for c in conv(s) if c.isalnum())

chosen = {}
for b in beats:
    bid = b["id"]
    name = f"{bid}_{b['speaker']}"
    srcdir = A if ra[bid]["match"] >= rb[bid]["match"] else B
    shutil.copy(srcdir / f"{name}.wav", OUT / f"{name}.wav")
    shutil.copy(srcdir / f"{name}.wb.json", OUT / f"{name}.wb.json")
    chosen[bid] = dict(source="prompt" if srcdir == A else "noprompt", match=max(ra[bid]["match"], rb[bid]["match"]))

model = WhisperModel("medium", device="cpu", compute_type="int8", local_files_only=True)

def align_words(b, ws):
    name = f"{b['id']}_{b['speaker']}.wav"
    src = SRC / name
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(src), "-ar", "48000", "-ac", "1", "-f", "s16le", "-"])
    a = np.frombuffer(raw, np.int16)
    rc, rt = [], []
    for w in ws:
        cs = clean(w["w"])
        for j, c in enumerate(cs):
            rc.append(c)
            rt.append((w["t"] + w["dur"] * j / len(cs), w["t"] + w["dur"] * (j + 1) / len(cs)))
    target = clean(b["tts"])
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
    match = round(sum(m.size for m in sm.get_matching_blocks()) / max(1, len(target)), 3)
    return words, match, "".join(w["w"] for w in ws)

def recognize(audio16, **kw):
    segs, _ = model.transcribe(audio16, language="zh", word_timestamps=True, condition_on_previous_text=False, vad_filter=False, **kw)
    out = []
    for seg in segs:
        for w in seg.words or []:
            out.append(dict(t=float(w.start), dur=float(w.end - w.start), w=conv(w.word).strip()))
    return out

for b in beats:
    bid = b["id"]
    if chosen[bid]["match"] >= 0.86:
        continue
    src = SRC / f"{bid}_{b['speaker']}.wav"
    audio16 = np.frombuffer(subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(src), "-ar", "16000", "-ac", "1", "-f", "f32le", "-"]), np.float32)
    best = None
    for kw in [dict(beam_size=5), dict(beam_size=1), dict(beam_size=5, initial_prompt=b["tts"]), dict(beam_size=8)]:
        ws = recognize(audio16, **kw)
        if not ws:
            continue
        words, match, rec = align_words(b, ws)
        if best is None or match > best[1]:
            best = (words, match, rec)
    if best and best[1] > chosen[bid]["match"]:
        (OUT / f"{bid}_{b['speaker']}.wb.json").write_text(json.dumps(best[0], ensure_ascii=False))
        chosen[bid] = dict(source="retry", match=best[1], recognized=best[2])
    print(bid, chosen[bid], flush=True)

(ROOT / "align_choice.json").write_text(json.dumps(chosen, ensure_ascii=False, indent=1))
print("weak", {k: v["match"] for k, v in chosen.items() if v["match"] < 0.8})
