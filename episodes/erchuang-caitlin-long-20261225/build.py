#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render Caitlin Long commentary episode (1920x1080).
Narration: Azure zh-TW-HsiaoChenNeural at +20% (1.2x) when AZURE_SPEECH_KEY set;
local QA fallback: Piper when TTS_ENGINE=piper.
Original interview excerpts <=12s each with aligned zh translation subtitles.
Cat host (warn/shocked/audit/serious only) bottom-right on narration scenes,
absent on excerpt scenes. Subtitles: full-width centered, yellow, 64px, top layer.
"""
import hashlib, json, os, re, subprocess, sys, urllib.request
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)
from scenes import SCENES, BANNED, TITLE, CLIP_EN

W, H = 1920, 1080
ORIG_URL = "https://www.youtube.com/watch?v=6gNRI1kC-vw"
HOST_CANDIDATES = [
    os.path.join(HERE, "host"),
    os.path.join(HERE, "..", "erchuang-anthropic-20261224", "host"),
    os.path.expanduser("~/workspace/goals/goal/hidden_files/cat-host-animation/host_library"),
]
CAT = {"warn": "ether-meow-warn-v1.mp4", "shocked": "ether-meow-shocked-v1.mp4",
       "audit": "ether-meow-audit-v1.mp4", "serious": "ether-meow-serious-v2.mp4"}
COLORS = {"W": (255, 255, 255), "C": (90, 220, 255), "Y": (255, 215, 0),
          "R": (255, 110, 110), "G": (110, 255, 170)}
FONT_B = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FONT_R = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
if not os.path.exists(FONT_B):
    FONT_B = FONT_R = "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"

def run(cmd):
    print("+", " ".join(str(c) for c in cmd[:6]), "...", flush=True)
    subprocess.run(cmd, check=True)

def dur(path):
    return float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path]))

def font(size, bold=True):
    return ImageFont.truetype(FONT_B if bold else FONT_R, size)

def host_path(emo):
    for d in HOST_CANDIDATES:
        p = os.path.join(d, CAT[emo])
        if os.path.exists(p):
            return p
    raise FileNotFoundError(CAT[emo])

def ensure_orig():
    if os.path.exists("clip_k01.mp4") and os.path.exists("thumb_src.jpg"):
        return  # pre-extracted excerpt clips + frames committed (Actions yt-dlp bot-blocked)
    if os.path.exists("orig.mp4") and os.path.getsize("orig.mp4") > 10_000_000:
        return
    local = os.environ.get("ORIG_MP4", "")
    if local and os.path.exists(local):
        run(["cp", local, "orig.mp4"]); return
    run([sys.executable, "-m", "yt_dlp", "--no-check-certificate",
         "-f", "136+251-20/bv*[height<=720]+ba/b[height<=720]",
         "--merge-output-format", "mp4", "-o", "orig.mp4", ORIG_URL])

# ---------- TTS ----------
azure_chars = 0
def tts(name, text):
    global azure_chars
    out = f"tts_{name}.mp3"
    if os.path.exists(out) and os.path.getsize(out) > 5000:
        return dur(out)
    if os.environ.get("TTS_ENGINE") == "piper":
        model = os.path.expanduser(
            "~/workspace/goals/goal/hidden_files/piper-voices/zh_CN-huayan-medium.onnx")
        subprocess.run([os.path.expanduser("~/.venv-test/bin/piper-tts"), "-m", model,
                        "--length-scale", "0.85", "-f", f"tts_{name}.wav"],
                       input=text.encode(), check=True)
        run(["ffmpeg", "-y", "-v", "error", "-i", f"tts_{name}.wav",
             "-filter:a", "loudnorm=I=-16:TP=-1.5", out])
        return dur(out)
    key = os.environ["AZURE_SPEECH_KEY"]
    region = os.environ.get("AZURE_SPEECH_REGION", "eastasia")
    esc = (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    ssml = (f'<speak version="1.0" xml:lang="zh-TW">'
            f'<voice name="zh-TW-HsiaoChenNeural">'
            f'<prosody rate="+20%">{esc}</prosody></voice></speak>')
    req = urllib.request.Request(
        f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml.encode(), method="POST",
        headers={"Ocp-Apim-Subscription-Key": key,
                 "Content-Type": "application/ssml+xml",
                 "X-Microsoft-OutputFormat": "audio-24khz-96kbitrate-mono-mp3",
                 "User-Agent": "meowwoof-erchuang"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    assert len(data) > 5000, name
    open(out, "wb").write(data)
    azure_chars += len(text)
    return dur(out)

# ---------- subtitles ----------
def ass_time(s):
    return f"{int(s//3600)}:{int(s%3600//60):02d}:{s%60:05.2f}"

def write_ass(name, events):
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,Noto Sans CJK TC,50,&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,-1,0,0,0,100,100,0,0,1,4,1,1,90,90,64,1
Style: SubEn,Noto Sans CJK TC,30,&H00C8C8C8,&H00FFFFFF,&H00000000,&HA0000000,0,0,0,0,100,100,0,0,1,3,1,1,90,90,24,1
Style: Src,Noto Sans CJK TC,34,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,3,1,7,36,36,28,1
Style: Chap,Noto Sans CJK TC,38,&H0000D7FF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,3,1,9,36,36,28,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    body = "".join(
        f"Dialogue: {layer},{ass_time(a)},{ass_time(b)},{style},,0,0,0,,{tx}\n"
        for a, b, style, tx, layer in events)
    open(f"{name}.ass", "w", encoding="utf-8").write(head + body)

def split_subs(text, total):
    parts = [p for p in re.split(r"(?<=[。？！：，、；])", text) if p]
    chunks = []
    for p in parts:
        while len(p) > 32:
            chunks.append(p[:32]); p = p[32:]
        if p:
            chunks.append(p)
    events, t = [], 0.0
    for c in chunks:
        d = total * len(c) / len(text)
        events.append((t, t + d, "Sub", c, 10)); t += d
    return events

# ---------- cards / thumbnail ----------
def frame_at(sec, out):
    if os.path.exists(out) and os.path.getsize(out) > 1000:
        return out
    run(["ffmpeg", "-y", "-v", "error", "-ss", str(sec), "-i", "orig.mp4",
         "-frames:v", "1", out])
    return out

def make_card(name, title, lines, bg_sec, chapter):
    # Template 2 (3lH0-_NuZiY): dark bg, left gold/white title, right framed
    # muted interview window with REC header, info lines lower-left.
    frame_at(bg_sec, f"{name}_bg.jpg")
    im = Image.new("RGB", (W, H), (7, 11, 18))
    d = ImageDraw.Draw(im)
    for x in range(0, W, 120):
        d.line([(x, 0), (x, H)], fill=(13, 19, 30))
    for y in range(0, H, 120):
        d.line([(0, y), (W, y)], fill=(13, 19, 30))
    d.text((90, 150), chapter, font=font(34, False), fill=(150, 160, 175))
    # title wrapped to <=9 chars/line, last line gold
    tlines, cur = [], ""
    for ch in title:
        cur += ch
        if len(cur) >= 9:
            tlines.append(cur); cur = ""
    if cur:
        tlines.append(cur)
    y = 205
    for i, tl in enumerate(tlines):
        color = (232, 184, 110) if i == len(tlines) - 1 else (245, 247, 250)
        d.text((90, y), tl, font=font(72), fill=color)
        y += 92
    d.line([(92, y + 6), (300, y + 6)], fill=(232, 184, 110), width=4)
    y += 60
    for text, color in lines:
        d.text((96, y), text, font=font(40, False), fill=COLORS[color])
        y += 64
    # right framed window
    win = Image.open(f"{name}_bg.jpg").convert("RGB").resize((780, 439))
    im.paste(win, (1050, 130))
    d = ImageDraw.Draw(im)
    d.rectangle([1050, 130, 1830, 569], outline=(120, 130, 145), width=2)
    for cx, cy in [(1050, 130), (1830, 130), (1050, 569), (1830, 569)]:
        d.line([(cx - 14, cy), (cx + 14, cy)], fill=(200, 205, 215), width=3)
        d.line([(cx, cy - 14), (cx, cy + 14)], fill=(200, 205, 215), width=3)
    d.text((1050, 92), "REC \u00b7 BITCOIN MAGAZINE PODCAST \u00b7 2026",
           font=font(24, False), fill=(160, 170, 185))
    d.text((1620, 92), "MUTED \u00b7 \u975c\u97f3", font=font(24, False), fill=(160, 170, 185))
    # bottom chapter progress line
    d.line([(90, 1032), (1830, 1032)], fill=(45, 55, 72), width=2)
    d.text((90, 1042), chapter, font=font(22, False), fill=(232, 184, 110))
    im.save(f"{name}_card.jpg", quality=90)

def make_thumbnail():
    frame_at(125, "thumb_src.jpg")
    src = Image.open("thumb_src.jpg").convert("RGB")  # Caitlin, green jacket
    # crop person (center-right of frame), place right side with edge fade
    person = src.crop((600, 0, 1280, 720)).resize((980, 1080))
    bg = Image.new("RGB", (1920, 1080), (10, 14, 34))
    d = ImageDraw.Draw(bg)
    for yy in range(1080):
        d.line([(0, yy), (1920, yy)], fill=(10 + yy // 60, 14 + yy // 90, 34 + yy // 40))
    mask = Image.new("L", person.size, 0)
    md = ImageDraw.Draw(mask)
    for x in range(person.size[0]):
        a = int(255 * min(1.0, x / 420.0))
        md.line([(x, 0), (x, 1080)], fill=a)
    bg.paste(person, (940, 0), mask)
    d = ImageDraw.Draw(bg)
    lines = [("穩定幣 3,000 億", COLORS["C"]), ("存款 5.7 兆", COLORS["Y"]),
             ("銀行會吃掉", (255, 255, 255)), ("穩定幣嗎？", (255, 90, 90))]
    y = 170
    for text, color in lines:
        d.text((70, y), text, font=font(118), fill=color,
               stroke_width=4, stroke_fill=(0, 0, 0))
        y += 168
    d.text((74, 880), "Caitlin Long 訪談分享", font=font(54, False),
           fill=(220, 228, 245), stroke_width=2, stroke_fill=(0, 0, 0))
    bg.save("thumbnail.jpg", quality=92)

# ---------- render ----------
def main():
    for s in SCENES:
        if s[1] == "N":
            for b in BANNED:
                assert b not in s[7], (s[0], b)
        else:
            assert s[4] - s[3] <= 12.0, s[0]
    ensure_orig()
    os.makedirs("evidence", exist_ok=True)
    meta, t_cursor, seg_files = [], 0.0, []
    chapters = []
    for s in SCENES:
        sid, kind, chapter = s[0], s[1], s[2]
        if not chapters or chapters[-1][1] != chapter:
            chapters.append((t_cursor, chapter))
        seg = f"seg_{sid}.mp4"
        if kind == "N":
            _, _, _, title, lines, bg_sec, emo, text = s
            total = tts(sid, text)
            make_card(sid, title, lines, bg_sec, chapter)
            events = split_subs(text, total)
            write_ass(sid, events)
            # card bg slow zoom + cat bottom-right (whole clip, no keying) + subs top
            vf = (f"[0:v]scale={W}:{H},fps=30[bg];"
                  f"[2:v]scale=440:-2[cat];[bg][cat]overlay=W-w-90:610,ass={sid}.ass[v]")
            run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", f"{sid}_card.jpg",
                 "-i", f"tts_{sid}.mp3", "-stream_loop", "-1", "-i", host_path(emo),
                 "-filter_complex", vf, "-map", "[v]", "-map", "1:a",
                 "-c:v", "libx264", "-preset", "veryfast", "-r", "30",
                 "-c:a", "aac", "-ar", "48000", "-ac", "2", "-t", str(total), seg])
            meta.append({"id": sid, "kind": kind, "chapter": chapter,
                         "start": round(t_cursor, 2), "dur": round(total, 2),
                         "chars": len(text), "cat": emo, "claim": text[:60]})
        else:
            _, _, _, start, end, translations = s
            total = end - start
            events = [(0, total, "Src",
                       f"原音片段 · ORIGINAL AUDIO\\NCaitlin Long · Bitcoin Magazine Podcast · 2026 · {int(start//60):02d}:{int(start%60):02d}", 5)]
            for idx, (a, bb, tx) in enumerate(translations):
                events.append((a, bb, "Sub", tx, 10))
                en = CLIP_EN.get(sid, [])
                if idx < len(en):
                    events.append((a, bb, "SubEn", en[idx], 10))
            write_ass(sid, events)
            clip = f"clip_{sid}.mp4"
            src, ss = (clip, 0) if os.path.exists(clip) else ("orig.mp4", start)
            run(["ffmpeg", "-y", "-v", "error", "-ss", str(ss), "-i", src,
                 "-t", str(total),
                 "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,"
                        f"crop={W}:{H},ass={sid}.ass",
                 "-c:v", "libx264", "-preset", "veryfast", "-r", "30",
                 "-c:a", "aac", "-ar", "48000", "-ac", "2",
                 "-af", "loudnorm=I=-16:TP=-1.5", seg])
            meta.append({"id": sid, "kind": kind, "chapter": chapter,
                         "start": round(t_cursor, 2), "dur": round(total, 2),
                         "orig": [start, end],
                         "claim": " / ".join(tx for _, _, tx in translations)[:80]})
        seg_files.append(seg)
        t_cursor += dur(seg)
        print(sid, kind, chapter, round(dur(seg), 1), "cum", round(t_cursor, 1), flush=True)
    with open("list.txt", "w") as f:
        for seg in seg_files:
            f.write(f"file '{seg}'\n")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", "list.txt", "-c", "copy", "long.mp4"])
    make_thumbnail()
    # evidence frames (mid-scene) + contact sheet
    for i, m in enumerate(meta):
        run(["ffmpeg", "-y", "-v", "error", "-ss", str(m["start"] + m["dur"] * 0.55),
             "-i", "long.mp4", "-frames:v", "1", f"evidence/{i:02d}_{m['id']}.jpg"])
    thumbs = [Image.open(f"evidence/{i:02d}_{m['id']}.jpg").resize((480, 270))
              for i, m in enumerate(meta)]
    cols = 5
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 480, rows * 270), (0, 0, 0))
    for i, th in enumerate(thumbs):
        sheet.paste(th, ((i % cols) * 480, (i // cols) * 270))
    sheet.save("evidence/contact-sheet.jpg", quality=88)
    total_dur = dur("long.mp4")
    desc_lines = [
        "「穩定幣約 3,000 億美元，傳統活期存款 5.7 兆美元。」Custodia Bank 創辦人兼執行長 Caitlin Long 在 Bitcoin Magazine Podcast 的最新訪談裡指出：把代幣化帶進銀行體系，可能是比穩定幣更大的故事。本片分享這場訪談：財政主導、財政部為什麼想推代幣化美元、聯準會的態度、社區銀行與大銀行的存款爭論、代幣化存款的規模，以及比特幣作為數位黃金的理由。數字逐項查核，無法查證的說法在片中明說。",
        "", "📌 章節"]
    for t, ch in chapters:
        desc_lines.append(f"{int(t//60)}:{int(t%60):02d} {ch}")
    desc_lines += ["", "📚 原始訪談",
                   "Bitcoin Magazine Podcast — Caitlin Long: Fiscal Dominance, Stablecoins & the Macro Case for Bitcoin（主持人 Spencer Nichols，2026-12-24）",
                   ORIG_URL,
                   "原訪談時間戳：財政主導 6:30、聯準會態度 2:02、看他們做什麼 5:46、銀行不是鐵板一塊 8:03、AI 代理 14:50、歐洲美元 17:42、3,000 億 vs 5.7 兆 20:01、數位黃金 33:10、比特幣不在乎 43:28",
                   "",
                   "本片的原音與畫面片段取自上述訪談，用於評論與介紹；旁白、圖卡與整理為本頻道原創。",
                   "查證來源：美國財政部債務數據（2026-12-21 約 40.87 兆美元）；Hazel Network 開放公告（2026-12-21，Vantage Bank 與 Custodia）；穩定幣市值約 2,815 億美元（2026-12-01）；Clarity Act 參議院程序表決 49 比 50（2026-09-15）。",
                   "本片為資訊分享與評論，非投資建議。",
                   "", "#比特幣 #穩定幣 #代幣化存款 #CaitlinLong #CustodiaBank #財政主導 #GENIUSAct #幣圈報報"]
    open("description.txt", "w", encoding="utf-8").write("\n".join(desc_lines))
    json.dump({"title": TITLE, "duration_sec": round(total_dur, 1),
               "narration_chars": sum(m.get("chars", 0) for m in meta),
               "azure_chars_synthesized": azure_chars,
               "tts_engine": os.environ.get("TTS_ENGINE", "azure"),
               "scenes": meta,
               "chapters": [[round(t, 1), c] for t, c in chapters]},
              open("meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("TOTAL", round(total_dur, 1), "sec; azure_chars", azure_chars)

if __name__ == "__main__":
    main()
