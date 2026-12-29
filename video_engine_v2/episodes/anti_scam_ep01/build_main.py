#!/usr/bin/env python3
"""Assemble 防詐騙宣導 first episode main 16:9 video."""
from __future__ import annotations
import json, math, re, subprocess, sys, wave
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, "/workspace/anti_scam_ep01")
from engine_parts import (BROLL, SHOTS, HOST, OUT, WORK, ROOT, REPO, FPS, SR, font, run, dur_of, lufs_of,
                          render_broll, render_host, render_evidence, render_steps, render_pip, render_host_track, text_w)
from shot_plan import PLAN
exec(open("/workspace/anti_scam_ep01/outro_part.py").read())

TTS = ROOT / "tts"
SCRIPT = json.loads((ROOT / "script.json").read_text())
BEATS = SCRIPT["beats"]
CL = WORK / "clips_v2"
CL.mkdir(parents=True, exist_ok=True)

def load_wav(p):
    return np.frombuffer(subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(p), "-ar", str(SR), "-ac", "1", "-f", "f32le", "-"]), np.float32)

INTRO = REPO / "info.mp4"
intro_dur = dur_of(INTRO)
OUTRO_DUR = 20.0
GAP = 0.22
CHAPTER_GAP = 0.55

timeline = []
t = 0.0
placements = {}
prev_ch = None
intro_start = None
for b in BEATS:
    ch = b["chapter"]
    if prev_ch == "cold_open" and ch != "cold_open":
        intro_start = t
        timeline.append(dict(kind="intro", start=t, dur=intro_dur))
        t += intro_dur + 0.3
    elif prev_ch is not None and ch != prev_ch:
        t += CHAPTER_GAP
    d = dur_of(TTS / f"{b['id']}_{b['speaker']}.wav")
    placements[b["id"]] = (t, d)
    timeline.append(dict(kind="beat", beat=b, start=t, dur=d + GAP, shots=PLAN[b["id"]]))
    t += d + GAP
    prev_ch = ch
outro_start = t + 0.3
timeline.append(dict(kind="outro", start=outro_start, dur=OUTRO_DUR))
total = outro_start + OUTRO_DUR
print(f"timeline total {total:.2f}s intro@{intro_start:.2f} outro@{outro_start:.2f}", flush=True)

# Stretch each visual so chapter gaps and the pre-outro gap keep moving footage
# instead of freezing the last frame.
for i, item in enumerate(timeline):
    nxt = timeline[i + 1]["start"] if i + 1 < len(timeline) else total
    item["dur"] = max(item["dur"], nxt - item["start"])

def resolve_panels(panels):
    out = []
    for p in panels:
        q = dict(p)
        q["img"] = SHOTS[p["img"]]
        out.append(q)
    return out

manifest = []
clip_paths = []
idx = 0
for item in timeline:
    if item["kind"] == "intro":
        outp = CL / f"c{idx:03d}_intro.mp4"
        if not ("--vtuber-only" in sys.argv and outp.exists()):
            run(["ffmpeg", "-y", "-v", "error", "-i", str(INTRO), "-vf", f"scale=1920:1080:flags=lanczos,fps={FPS},setsar=1,tpad=stop_mode=clone:stop_duration=0.5",
             "-t", f"{item['dur']:.3f}", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(outp)])
        clip_paths.append(outp); manifest.append(dict(clip=outp.name, kind="intro", start=round(item["start"], 2), dur=round(item["dur"], 2)))
        idx += 1
        continue
    if item["kind"] == "outro":
        outp = CL / f"c{idx:03d}_outro.mp4"
        render_outro(outp, item["dur"])
        clip_paths.append(outp); manifest.append(dict(clip=outp.name, kind="outro", start=round(item["start"], 2), dur=round(item["dur"], 2)))
        idx += 1
        continue
    b = item["beat"]
    shots = item["shots"]
    seg = item["dur"] / len(shots)
    for sh in shots:
        outp = CL / f"c{idx:03d}_{b['id']}.mp4"
        vtuber_only = "--vtuber-only" in sys.argv
        if sh["kind"] == "host":
            cspec = sh["clip"]
            render_host(cspec, outp, seg, b["speaker"], sh.get("kicker", ""), sh.get("headline", ""))
            src = cspec if isinstance(cspec, str) else "+".join(x[0] for x in cspec)
        elif sh["kind"] == "broll":
            if not (vtuber_only and outp.exists()):
                render_broll(BROLL[sh["src"]], outp, seg, sh.get("ss", 0.5), sh.get("kicker", ""), sh.get("headline", ""))
            src = sh["src"]
        elif sh["kind"] == "evidence":
            if not (vtuber_only and outp.exists()):
                render_evidence(BROLL[sh["bg"]], outp, seg, resolve_panels(sh["panels"]), sh.get("ss", 0.5), sh.get("kicker", ""), sh.get("title", ""), sh.get("note", []))
            src = sh["bg"] + "+" + ",".join(p["img"] for p in sh["panels"])
        elif sh["kind"] == "pip":
            cspec = sh["clip"]
            render_pip(BROLL[sh["src"]], cspec, outp, seg, b["speaker"], sh.get("kicker", ""), sh.get("headline", ""), sh.get("ss", 0.4), sh.get("side", "right"))
            src = sh["src"] + "+" + (cspec if isinstance(cspec, str) else "+".join(x[0] for x in cspec))
        elif sh["kind"] == "steps":
            if not (vtuber_only and outp.exists()):
                render_steps(BROLL[sh["bg"]], outp, seg, sh.get("kicker", ""), sh.get("title", ""), sh["steps"], sh.get("ss", 0.5), sh.get("cols", 1))
            src = sh["bg"]
        clip_paths.append(outp)
        manifest.append(dict(clip=outp.name, kind=sh["kind"], beat=b["id"], speaker=b["speaker"], src=src, start=round(item["start"], 2), dur=round(seg, 2), text=b["tts"]))
        idx += 1
        print("rendered", outp.name, sh["kind"], round(seg, 2), flush=True)

# concat video (re-encode to be safe)
lst = WORK / "concat_main.txt"
lst.write_text("".join(f"file '{p}'\n" for p in clip_paths))
silent = WORK / "main_silent.mp4"
run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
     "-r", str(FPS), "-fps_mode", "cfr", "-pix_fmt", "yuv420p", "-an", str(silent)])

# audio
n = int(math.ceil(total * SR)) + SR
mix = np.zeros(n, np.float32)
for b in BEATS:
    t0, d = placements[b["id"]]
    arr = load_wav(TTS / f"{b['id']}_{b['speaker']}.wav")
    i0 = int(round(t0 * SR))
    mix[i0:i0 + len(arr)] += arr[: max(0, n - i0)]
info = load_wav(REPO / "info.mp3")[: int(intro_dur * SR)] * 0.45
fi = int(0.4 * SR)
info[:fi] *= np.linspace(0, 1, fi); info[-fi:] *= np.linspace(1, 0, fi)
i0 = int(round(intro_start * SR)); mix[i0:i0 + len(info)] += info
outro_music = load_wav(REPO / "outro.mp3")[: int((OUTRO_DUR - 0.5) * SR)] * 0.55
fi = int(0.8 * SR); fo = int(2.0 * SR)
outro_music[:fi] *= np.linspace(0, 1, fi); outro_music[-fo:] *= np.linspace(1, 0, fo)
i0 = int(round((outro_start + 0.3) * SR)); mix[i0:i0 + len(outro_music)] += outro_music
mix = mix[: int(total * SR)]
raw = WORK / "main_audio_raw.wav"
with wave.open(str(raw), "wb") as wf:
    wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(SR)
    wf.writeframes((np.clip(mix, -0.98, 0.98) * 32767).astype(np.int16).tobytes())
norm = WORK / "main_audio_norm.wav"
run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SR), "-ac", "2", str(norm)])

json.dump(dict(total=total, intro_start=intro_start, intro_dur=intro_dur, outro_start=outro_start,
               placements={k: [round(v[0], 3), round(v[1], 3)] for k, v in placements.items()}, manifest=manifest),
          open(WORK / "main_timeline.json", "w"), ensure_ascii=False, indent=1)
print("silent", dur_of(silent), "audio", dur_of(norm), flush=True)
