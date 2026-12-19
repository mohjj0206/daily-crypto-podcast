#!/usr/bin/env python3
"""新手第3堂引流 Shorts：固定字級階層、全片同一字體家族，不做自動縮放。
標題 92 / 數字 120 / 內文 54 / 字幕 48 / 小字 40（1080x1920）。
奶油暖橘新手品牌色，一幕一重點，逐步揭露同步旁白。
Azure 曉晨配音（金鑰只在 GitHub Secrets）；SHORTS_TEST_SILENT=1 本機靜音預覽。
"""
import json, os, subprocess, urllib.request
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
CREAM = (255, 243, 224); INK = (62, 39, 35); ORANGE = (230, 126, 34)
DEEP = (183, 84, 16); MUTED = (141, 110, 99); CARD = (255, 255, 255)
GREEN = (46, 125, 50); RED = (198, 40, 40)
FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
]
def font(size):
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)
F_TITLE, F_NUM, F_BODY, F_SUB, F_SMALL = font(92), font(120), font(54), font(48), font(40)
OUT = os.environ.get("SHORTS_OUT", "beginner_ep03_shorts.mp4")
WORK = "shorts_work"; os.makedirs(WORK, exist_ok=True)

SCENES = [
    dict(say="在台灣開交易所帳戶，證件少準備一張，就會被退件，你知道是哪一張嗎？",
         title=["證件少一張", "就會被退件？"], kind="hook"),
    dict(say="很多人以為下載好就能買。其實實名認證，才是拿到鑰匙的那一步。",
         title=["下載只是開門", "認證才是鑰匙"], kind="key"),
    dict(say="身分證正反面要彩色照片，黑白影印，官方直接不收。",
         title=["黑白影印", "直接不收"], kind="doc"),
    dict(say="還要第二證件三選一，和一張手持身分證自拍，遮住號碼也不行。",
         title=["第二證件", "三選一"], kind="doc2"),
    dict(say="送出之後，身分驗證要等三到五個工作天，銀行審核還要再等。",
         title=["審核要等", "好幾天"], kind="wait"),
    dict(say="催你快速開戶、要你密碼和驗證碼的，幾乎都是假客服。",
         title=["快速開戶？", "先懷疑"], kind="scam"),
    dict(say="那第二證件到底哪三種？官方網址又怎麼辨真假？",
         title=["哪三種？", "網址怎麼認？"], kind="question"),
    dict(say="完整清單和全流程在第三堂。點進主片，開戶前先看完。喵。",
         title=["開戶前", "先看完"], kind="cta"),
]

def center(d, y, text, f, fill=INK):
    w = d.textlength(text, font=f)
    d.text(((W - w) / 2, y), text, font=f, fill=fill)
    return y + f.size

def wrap_sub(text, d, max_w=920):
    lines, cur = [], ""
    for ch in text:
        if d.textlength(cur + ch, font=F_SUB) > max_w and cur:
            lines.append(cur); cur = ch
        else:
            cur += ch
    if cur: lines.append(cur)
    return lines

def coin(d, cx, cy, r):
    d.ellipse([cx-r, cy-r, cx+r, cy+r], fill=(251, 192, 45), outline=DEEP, width=6)
    t = "B"; w = d.textlength(t, font=F_NUM)
    d.text((cx - w/2, cy - 72), t, font=F_NUM, fill=DEEP)
    for dx in (-26, 26):
        d.line([cx+dx, cy-78, cx+dx, cy+78], fill=DEEP, width=10)

def card(d, x, y, w, h, label, note, color):
    d.rounded_rectangle([x, y, x+w, y+h], 28, fill=CARD, outline=color, width=6)
    center_at(d, x+w//2, y+60, label, F_BODY, INK)
    if note: center_at(d, x+w//2, y+170, note, F_BODY, color)

def center_at(d, cx, y, text, f, fill=INK):
    w = d.textlength(text, font=f)
    d.text((cx - w/2, y), text, font=f, fill=fill)

def frame(scene, idx):
    img = Image.new("RGB", (W, H), CREAM); d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 150], fill=ORANGE)
    center(d, 42, "比特幣新手10堂課 · 第3堂", F_SMALL, (255, 255, 255))
    y = 250
    for line in scene["title"]:
        y = center(d, y, line, F_TITLE) + 24
    kind, mid = scene["kind"], 760
    if kind == "hook":
        card(d, 140, mid, 360, 300, "身分證", "正反面", GREEN)
        card(d, 580, mid, 360, 300, "第二證件", "？？？", RED)
        center(d, mid + 400, "少了它，就退件", F_BODY, RED)
    elif kind == "key":
        coin(d, W//2, mid + 140, 110)
        center(d, mid + 330, "先證明你是你", F_BODY)
        center(d, mid + 440, "才讓你把錢放進來", F_BODY, MUTED)
    elif kind == "doc":
        card(d, 140, mid, 360, 300, "彩色照片", "可以", GREEN)
        card(d, 580, mid, 360, 300, "黑白影印", "不收", RED)
        center(d, mid + 400, "最新版本・四角入鏡", F_BODY)
    elif kind == "doc2":
        for i, t in enumerate(["護照", "健保卡", "駕照"]):
            card(d, 90 + i*310, mid, 280, 280, t, "", DEEP)
        center(d, mid + 380, "還要手持身分證自拍", F_BODY)
    elif kind == "wait":
        center(d, mid, "3–5 天", F_NUM, DEEP)
        center(d, mid + 210, "身分驗證（工作天）", F_BODY)
        center(d, mid + 330, "銀行審核・再等 2 天啟用入金", F_BODY, MUTED)
    elif kind == "scam":
        center(d, mid, "密碼・驗證碼", F_BODY, RED)
        center(d, mid + 130, "官方絕不索取", F_BODY)
        center(d, mid + 300, "不確定打 165", F_NUM, RED)
    elif kind == "question":
        coin(d, W//2, mid + 130, 110)
        center(d, mid + 330, "答案在官方規定裡", F_BODY)
        center(d, mid + 430, "主片一步一步帶你查", F_BODY, DEEP)
    elif kind == "cta":
        coin(d, W//2, mid + 90, 100)
        center(d, mid + 280, "完整清單在主片", F_BODY)
        center(d, mid + 390, "點進去看第3堂", F_BODY, DEEP)
        center(d, mid + 560, "幣圈報報 · 以太喵陪你慢慢學", F_SMALL, MUTED)
    lines = wrap_sub(scene["say"], d)
    sy = H - 130 - len(lines) * 68
    d.rounded_rectangle([50, sy - 26, W - 50, H - 70], 24, fill=(62, 39, 35))
    for ln in lines:
        center(d, sy, ln, F_SUB, (255, 255, 255)); sy += 68
    path = f"{WORK}/frame_{idx}.png"; img.save(path); return path

def azure_tts(text, path):
    key, region = os.environ["AZURE_SPEECH_KEY"], os.environ.get("AZURE_SPEECH_REGION", "eastasia")
    ssml = (f'<speak version="1.0" xml:lang="zh-TW"><voice name="zh-TW-HsiaoChenNeural">'
            f'<prosody rate="+8%">{text}</prosody></voice></speak>')
    req = urllib.request.Request(
        f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml.encode(), method="POST",
        headers={"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/ssml+xml",
                 "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3"})
    with urllib.request.urlopen(req, timeout=60) as r:
        open(path, "wb").write(r.read())

def duration(path):
    out = subprocess.run(["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True)
    return float(out.stdout.strip())

def main():
    silent = os.environ.get("SHORTS_TEST_SILENT") == "1"
    segments, total_chars = [], 0
    for i, scene in enumerate(SCENES):
        img = frame(scene, i)
        aud = f"{WORK}/seg_{i}.mp3"
        if silent:
            est = max(3.0, len(scene["say"]) / 4.6)
            subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i",
                            "anullsrc=r=24000:cl=mono", "-t", str(est), aud],
                           check=True, capture_output=True)
        else:
            azure_tts(scene["say"], aud); total_chars += len(scene["say"])
        dur = duration(aud) + 0.35
        seg = f"{WORK}/seg_{i}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loop", "1", "-i", img, "-i", aud,
                        "-t", str(dur), "-vf", "scale=1080:1920,fps=30",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-ar", "48000", "-af", "apad", seg],
                       check=True, capture_output=True)
        segments.append(seg); print(f"scene {i} dur {dur:.2f}")
    lst = f"{WORK}/list.txt"
    open(lst, "w").write("\n".join(f"file '{os.path.abspath(s)}'" for s in segments))
    bgm = "assets/audio/custom_bgm.mp3"
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst]
    if os.path.exists(bgm) and not silent:
        cmd += ["-stream_loop", "-1", "-i", bgm, "-filter_complex",
                "[1:a]volume=0.08[bg];[0:a][bg]amix=inputs=2:duration=first,loudnorm=I=-14:TP=-1.5[a]",
                "-map", "0:v", "-map", "[a]"]
    cmd += ["-c:v", "copy", "-c:a", "aac", "-shortest", OUT]
    subprocess.run(cmd, check=True, capture_output=True)
    print(json.dumps({"out": OUT, "duration": duration(OUT),
                      "azure_chars": total_chars, "voice": "Azure HsiaoChen" if not silent else "silent-test"}))

if __name__ == "__main__":
    main()
