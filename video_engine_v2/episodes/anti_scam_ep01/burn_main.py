#!/usr/bin/env python3
"""Burn 100% verbatim subtitles onto main video."""
import json, math, re, subprocess, sys
from pathlib import Path
sys.path.insert(0, "/workspace/anti_scam_ep01")
from engine_parts import OUT, WORK, ROOT, dur_of, lufs_of, run

TTS = ROOT / "tts"
SCRIPT = json.loads((ROOT / "script.json").read_text())
TL = json.loads((WORK / "main_timeline.json").read_text())
placements = {k: tuple(v) for k, v in TL["placements"].items()}

def norm(s):
    return re.sub(r"[\s\u3000]+", "", s or "")

def units(s):
    return sum(0.55 if ord(ch) < 128 else 1.0 for ch in s)

def split_lines(text, max_units=19.0):
    text = re.sub(r"\s+", " ", text.strip())
    clauses = [c.strip() for c in re.split(r"(?<=[，。！？；：、])", text) if c.strip()]
    merged = []
    for c in clauses:
        if merged and re.fullmatch(r"[」』）》\"'，。！？；：、—]+", c):
            merged[-1] += c
        else:
            merged.append(c)
    break_after = set("的了在把被讓從到與和卻竟才就都也已為是於中後前內上下而或但，。！？；：、 ")
    lines = []
    for cl in merged:
        if units(cl) <= max_units:
            lines.append(cl); continue
        toks, buf = [], ""
        for ch in cl:
            buf += ch
            if ch in break_after:
                toks.append(buf); buf = ""
        if buf: toks.append(buf)
        # keep latin/digit runs together
        cur = ""
        for tok in toks:
            if cur and units(cur + tok) > max_units:
                lines.append(cur.strip()); cur = tok
            else:
                cur += tok
        if cur.strip(): lines.append(cur.strip())
    compact = []
    for ln in lines:
        if compact and units(ln) < 4.0 and units(compact[-1] + ln) <= max_units + 3.2:
            compact[-1] += ln
        else:
            compact.append(ln)
    # avoid splitting inside latin words: ok
    return compact

def align(lines, wb, t0, dur):
    chars = []
    for w in wb:
        tok = norm(w["text"])
        if not tok: continue
        per = max(0.03, float(w["duration"])) / len(tok)
        for i, ch in enumerate(tok):
            chars.append((ch, float(w["offset"]) + i * per, float(w["offset"]) + (i + 1) * per))
    spans = []
    cursor = 0
    for ln in lines:
        ln_n = norm(ln)
        first = last = None
        for ch in ln_n:
            found = -1
            for k in range(cursor, min(len(chars), cursor + 6)):
                if chars[k][0] == ch:
                    found = k; break
            if found != -1:
                if first is None: first = chars[found][1]
                last = chars[found][2]
                cursor = found + 1
        spans.append((first, last) if first is not None else None)
    if any(s is None for s in spans) or not chars:
        weights = [max(1.0, len(norm(ln))) for ln in lines]
        tw = sum(weights); cur = t0 + 0.02
        out = []
        for ln, w in zip(lines, weights):
            seg = (dur - 0.04) * w / tw
            out.append((cur, cur + seg - 0.02, ln)); cur += seg
        return out
    raw = []
    for ln, (a, b) in zip(lines, spans):
        s = max(t0, min(t0 + dur - 0.15, t0 + a))
        e = max(s + 0.18, min(t0 + dur, t0 + b + 0.08))
        raw.append([s, e, ln])
    for i in range(len(raw) - 1):
        nxt = raw[i + 1][0]
        if raw[i][1] > nxt:
            mid = max(raw[i][0] + 0.15, (raw[i][1] + nxt) * 0.5)
            raw[i][1] = mid; raw[i + 1][0] = mid
        elif nxt - raw[i][1] <= 0.35:
            raw[i][1] = nxt - 0.01
    if raw and (t0 + dur - raw[-1][1]) <= 0.3:
        raw[-1][1] = t0 + dur
    return [tuple(x) for x in raw]

def fmt(sec):
    sec = max(0.0, sec)
    h = int(sec // 3600); m = int((sec % 3600) // 60); s = int(sec % 60)
    cs = int(round((sec - math.floor(sec)) * 100))
    if cs >= 100: s += 1; cs -= 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

def build(beats, placements, ass_path, vertical=False, max_units=19.0):
    cues = []
    for b in beats:
        if b["id"] not in placements: continue
        t0, d = placements[b["id"]]
        wb = json.loads((TTS / f"{b['id']}_{b['speaker']}.wb.json").read_text())
        lines = split_lines(b["tts"], max_units)
        for s, e, ln in align(lines, wb, t0, d):
            cues.append((s, e, ln, b["id"]))
    spoken = "".join(norm(b["tts"]) for b in beats if b["id"] in placements)
    subs = "".join(norm(c[2]) for c in cues)
    if spoken != subs:
        import difflib
        sm = difflib.SequenceMatcher(None, spoken, subs)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag != "equal":
                print("MISMATCH", tag, spoken[max(0,i1-10):i2+10], "||", subs[max(0,j1-10):j2+10])
        raise SystemExit("verbatim mismatch")
    if vertical:
        style = "Style: Sub,Noto Sans CJK TC,60,&H00FFFFFF,&H0000FFFF,&H0008111E,&HC8050B16,-1,0,0,0,100,100,1,0,3,3,0,2,60,150,420,1"
        res = "PlayResX: 1080\nPlayResY: 1920"
    else:
        style = "Style: Sub,Noto Sans CJK TC,54,&H00FFFFFF,&H0000FFFF,&H0008111E,&HC0050B16,-1,0,0,0,100,100,1,0,3,3,0,2,110,110,48,1"
        res = "PlayResX: 1920\nPlayResY: 1080"
    header = f"""[Script Info]
ScriptType: v4.00+
{res}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{style}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    body = "".join(f"Dialogue: 0,{fmt(s)},{fmt(e)},Sub,,0,0,0,,{txt}\n" for s, e, txt, _ in cues)
    ass_path.write_text(header + body, encoding="utf-8")
    return cues

if __name__ == "__main__":
    ass = OUT / "anti_scam_01_main.ass"
    cues = build(SCRIPT["beats"], placements, ass, vertical=False, max_units=20.0)
    # forbidden windows
    for s, e, txt, _ in cues:
        if e > TL["intro_start"] + 0.05 and s < TL["intro_start"] + TL["intro_dur"] - 0.05:
            raise SystemExit("subtitle in intro " + txt)
        if s >= TL["outro_start"] - 0.05:
            raise SystemExit("subtitle in outro " + txt)
    final = OUT / "anti_scam_01_main.mp4"
    esc = str(ass).replace(":", r"\:")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(WORK / "main_silent.mp4"), "-i", str(WORK / "main_audio_norm.wav"),
         "-vf", f"ass='{esc}',format=yuv420p", "-map", "0:v:0", "-map", "1:a:0", "-r", "30", "-fps_mode", "cfr",
         "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-maxrate", "5000k", "-bufsize", "10000k",
         "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(final)])
    print("cues", len(cues), "dur", dur_of(final), "size MiB", round(final.stat().st_size / 1048576, 1), "lufs", lufs_of(final))
