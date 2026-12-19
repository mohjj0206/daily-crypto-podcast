#!/usr/bin/env python3
"""新手第2堂引流 Shorts 重做（2026-12-19 Mo：字型怪、忽大忽小）。
固定字級階層、全片同一字體家族，不做任何自動縮放：
標題 92 / 數字 120 / 內文 54 / 字幕 48 / 小字 40（1080x1920）。
奶油暖橘新手品牌色，一幕一重點，逐步揭露同步旁白。
Azure 曉晨配音（金鑰只在 GitHub Secrets）；SHORTS_TEST_SILENT=1 本機靜音預覽。
"""
import json, os, subprocess, sys, urllib.request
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
OUT = os.environ.get("SHORTS_OUT", "beginner_ep02_shorts_v2.mp4")
WORK = "shorts_work"; os.makedirs(WORK, exist_ok=True)

SCENES = [
    dict(say="十萬塊買比特幣，跌到剩兩萬三，你還睡得著嗎？",
         title=["十萬塊買比特幣"], kind="money"),
    dict(say="這不是嚇你。比特幣歷史上，真的跌過七成以上，而且不只一次。",
         title=["真的跌過七成"], kind="drop"),
    dict(say="問題不是比特幣好不好，是這筆錢，你多久要用？",
         title=["先問這筆錢", "多久要用？"], kind="buckets"),
    dict(say="生活費和緊急預備金，碰都不要碰。只有閒錢，才有資格談持有。",
         title=["只有閒錢", "才談持有"], kind="buckets2"),
    dict(say="更殘酷的是，跌五成，要漲一倍才回本；跌七成多，要漲超過三倍。",
         title=["跌五成", "要漲一倍才回本"], kind="math"),
    dict(say="所以買之前，先過五題檢核：這筆錢三年不用、跌七成不賣，你做得到嗎？",
         title=["先過五題檢核"], kind="check"),
    dict(say="那閒錢到底怎麼分？跌多少，又算正常？",
         title=["閒錢怎麼分？", "跌多少算正常？"], kind="question"),
    dict(say="完整檢核表在第二堂。點進主片，買之前，先想清楚。喵。",
         title=["買之前", "先想清楚"], kind="cta"),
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

def frame(scene, idx):
    img = Image.new("RGB", (W, H), CREAM); d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 150], fill=ORANGE)
    center(d, 42, "比特幣新手10堂課 · 第2堂", F_SMALL, (255, 255, 255))
    y = 250
    for line in scene["title"]:
        y = center(d, y, line, F_TITLE) + 24
    kind, mid = scene["kind"], 760
    if kind == "money":
        center(d, mid, "100,000", F_NUM, GREEN)
        center(d, mid + 190, "↓ 跌七成多 ↓", F_BODY, RED)
        center(d, mid + 300, "23,000", F_NUM, RED)
        center(d, mid + 500, "你還睡得著嗎？", F_BODY)
    elif kind == "drop":
        center(d, mid, "-76.7%", F_NUM, RED)
        center(d, mid + 210, "歷史最大跌幅之一", F_BODY)
        center(d, mid + 310, "而且不只發生一次", F_BODY, MUTED)
        coin(d, W//2, mid + 560, 90)
    elif kind in ("buckets", "buckets2"):
        labels = [("生活費", RED, "不能碰"), ("預備金", RED, "不能碰"),
                  ("閒錢", GREEN, "才談持有")]
        for i, (name, color, note) in enumerate(labels):
            x0 = 90 + i * 310
            d.rounded_rectangle([x0, mid, x0+280, mid+420], 28, fill=CARD, outline=color, width=6)
            w = d.textlength(name, font=F_BODY)
            d.text((x0 + (280-w)/2, mid+70), name, font=F_BODY, fill=INK)
            if kind == "buckets2":
                w = d.textlength(note, font=F_BODY)
                d.text((x0 + (280-w)/2, mid+230), note, font=F_BODY, fill=color)
        if kind == "buckets":
            center(d, mid + 540, "這筆錢，你多久要用？", F_BODY)
    elif kind == "math":
        center(d, mid, "-50% → +100%", F_NUM, RED)
        center(d, mid + 210, "跌七成多，要漲超過三倍", F_BODY)
        center(d, mid + 310, "回本，比想像中難", F_BODY, MUTED)
    elif kind == "check":
        for i, t in enumerate(["這筆錢三年不用", "跌七成不賣", "不借錢、不開槓桿"]):
            center(d, mid + i * 150, "□ " + t, F_BODY)
        center(d, mid + 520, "有一題答不出來，先停", F_BODY, DEEP)
    elif kind == "question":
        coin(d, W//2, mid + 130, 110)
        center(d, mid + 330, "答案不在價格裡", F_BODY)
        center(d, mid + 430, "在你的錢包裡", F_BODY, DEEP)
    elif kind == "cta":
        coin(d, W//2, mid + 90, 100)
        center(d, mid + 280, "完整檢核表在主片", F_BODY)
        center(d, mid + 390, "點進去看第2堂", F_BODY, DEEP)
        center(d, mid + 560, "幣圈報報 · 以太喵陪你慢慢學", F_SMALL, MUTED)
    # 字幕保留區（固定字級 48，底部安全區）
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
