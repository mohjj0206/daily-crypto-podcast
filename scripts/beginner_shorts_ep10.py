#!/usr/bin/env python3
"""新手第10堂引流 Shorts：固定字級階層、全片同一字體家族，不做自動縮放。
標題 92 / 數字 120 / 內文 54 / 字幕 48 / 小字 40（1080x1920）。
奶油暖橘新手品牌色，一幕一重點，逐步揭露同步旁白。
Azure HsiaoChen 配音 1.2 倍語速（金鑰只在 GitHub Secrets）；雙聲道平衡 loudnorm -14 LUFS 閘門；
[[笑話梗]] 標記 TTS/字幕前剝除；SHORTS_TEST_SILENT=1 本機靜音預覽。
"""
import json, os, subprocess, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audio_channel_gate import MONO_TO_STEREO_AF, check_stereo_balance, prosody_rate_percent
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
OUT = os.environ.get("SHORTS_OUT", "beginner_ep10_shorts.mp4")
WORK = "shorts_work"; os.makedirs(WORK, exist_ok=True)

SCENES = [
    dict(say="冷錢包裡按了賺幣，幣還在自己手上嗎？私鑰在手，就等於幣沒離開嗎？",
         title=["冷錢包賺幣", "幣還在嗎？"], kind="hook"),
    dict(say="以太幣質押像押保證金：驗證者認真記帳領獎勵，作弊就扣保證金，不是押去買罐頭。[[笑話梗]]",
         title=["質押像", "保證金"], kind="claim"),
    dict(say="但冷錢包質押，要簽一筆交易，把幣送進質押池合約鎖起來，期間不能轉、不能賣。",
         title=["幣送進", "質押池合約"], kind="wallets"),
    dict(say="所以私鑰還在卡片裡，資產卻離開了你能隨時動用的狀態，這一點最容易誤會。",
         title=["私鑰在手", "不等於沒離開"], kind="seed"),
    dict(say="比特幣不一樣：它沒有原生質押，賺幣頁的百分比，一定是別的機制包裝出來的。",
         title=["BTC沒有", "原生質押"], kind="earn"),
    dict(say="比特幣負責挖礦，不負責生利息。看到收益先問：幣去哪、多久回、最壞怎樣？[[笑話梗]]",
         title=["先問清楚", "再按賺幣"], kind="question"),
    dict(say="判斷方法都在第十堂，點進主片看完再按，順手訂閱陪你走完最後一堂。喵。",
         title=["按之前", "先看完"], kind="cta"),
]

JOKE_MARKER = "[[笑話梗]]"
BANNED_TERMS = ["hook", "鉤子", "衝突開場", "好奇缺口", "引流", "CTA", "cta"]

def clean_say(scene):
    return scene["say"].replace(JOKE_MARKER, "")

def check_script():
    jokes = sum(sc["say"].count(JOKE_MARKER) for sc in SCENES)
    assert jokes >= 2, f"笑話梗不足: {jokes}"
    for sc in SCENES:
        text = clean_say(sc) + "".join(sc["title"])
        for term in BANNED_TERMS:
            assert term not in text, f"內部術語外露: {term}"
    return jokes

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
    center(d, 42, "比特幣新手10堂課 · 第10堂", F_SMALL, (255, 255, 255))
    y = 250
    for line in scene["title"]:
        y = center(d, y, line, F_TITLE) + 24
    kind, mid = scene["kind"], 760
    if kind == "hook":
        card(d, 140, mid, 360, 300, "私鑰在手", "在手上", DEEP)
        card(d, 580, mid, 360, 300, "幣沒離開", "真的嗎？", RED)
        center(d, mid + 400, "按之前先停三秒", F_BODY, RED)
    elif kind == "claim":
        card(d, 140, mid, 360, 300, "認真記帳", "領獎勵", GREEN)
        card(d, 580, mid, 360, 300, "作弊", "扣保證金", RED)
        center(d, mid + 400, "獎勵不是免費午餐", F_BODY, RED)
    elif kind == "wallets":
        for i, t in enumerate(["簽交易", "進合約", "鎖起來"]):
            card(d, 90 + i*310, mid, 280, 280, t, "", DEEP)
        center(d, mid + 380, "期間不能轉、不能賣", F_BODY, RED)
    elif kind == "seed":
        card(d, 140, mid, 360, 300, "私鑰", "還在卡片", GREEN)
        card(d, 580, mid, 360, 300, "資產", "已鎖進合約", RED)
        center(d, mid + 400, "兩件事不一樣", F_BODY, DEEP)
    elif kind == "earn":
        center(d, mid, "BTC", F_NUM, RED)
        center(d, mid + 210, "沒有原生質押", F_BODY)
        center(d, mid + 330, "百分比是別的機制", F_BODY, RED)
    elif kind == "question":
        coin(d, W//2, mid + 130, 110)
        center(d, mid + 330, "幣去哪？多久回？", F_BODY)
        center(d, mid + 430, "最壞會怎樣？", F_BODY, DEEP)
    elif kind == "cta":
        coin(d, W//2, mid + 90, 100)
        center(d, mid + 280, "判斷方法在主片", F_BODY)
        center(d, mid + 390, "點進去看第10堂", F_BODY, DEEP)
        center(d, mid + 560, "幣圈報報 · 以太喵陪你慢慢學", F_SMALL, MUTED)
    lines = wrap_sub(clean_say(scene), d)
    sy = H - 130 - len(lines) * 68
    d.rounded_rectangle([50, sy - 26, W - 50, H - 70], 24, fill=(62, 39, 35))
    for ln in lines:
        center(d, sy, ln, F_SUB, (255, 255, 255)); sy += 68
    path = f"{WORK}/frame_{idx}.png"; img.save(path); return path

def azure_tts(text, path):
    key, region = os.environ["AZURE_SPEECH_KEY"], os.environ.get("AZURE_SPEECH_REGION", "eastasia")
    ssml = (f'<speak version="1.0" xml:lang="zh-TW"><voice name="zh-TW-HsiaoChenNeural">'
            f'<prosody rate="{prosody_rate_percent()}">{text}</prosody></voice></speak>')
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
    jokes = check_script()
    silent = os.environ.get("SHORTS_TEST_SILENT") == "1"
    segments, total_chars = [], 0
    for i, scene in enumerate(SCENES):
        img = frame(scene, i)
        aud = f"{WORK}/seg_{i}.mp3"
        if silent:
            est = max(3.0, len(clean_say(scene)) / 5.5)
            subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i",
                            "anullsrc=r=24000:cl=mono", "-t", str(est), aud],
                           check=True, capture_output=True)
        else:
            azure_tts(clean_say(scene), aud); total_chars += len(clean_say(scene))
        dur = duration(aud) + 0.35
        seg = f"{WORK}/seg_{i}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loop", "1", "-i", img, "-i", aud,
                        "-t", str(dur), "-vf", "scale=1080:1920,fps=30",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-ar", "48000", "-ac", "2", "-af", MONO_TO_STEREO_AF + ",apad", seg],
                       check=True, capture_output=True)
        segments.append(seg); print(f"scene {i} dur {dur:.2f}")
    lst = f"{WORK}/list.txt"
    open(lst, "w").write("\n".join(f"file '{os.path.abspath(s)}'" for s in segments))
    bgm = "assets/audio/custom_bgm.mp3"
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst]
    if os.path.exists(bgm) and not silent:
        cmd += ["-stream_loop", "-1", "-i", bgm, "-filter_complex",
                "[1:a]volume=0.08[bg];[0:a][bg]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5[a]",
                "-map", "0:v", "-map", "[a]"]
    else:
        cmd += ["-filter_complex", "[0:a]loudnorm=I=-14:TP=-1.5[a]",
                "-map", "0:v", "-map", "[a]"]
    cmd += ["-c:v", "copy", "-c:a", "aac", "-ac", "2", "-ar", "48000", "-shortest", OUT]
    subprocess.run(cmd, check=True, capture_output=True)
    evidence = None
    if not silent:
        evidence = check_stereo_balance(OUT)
    print(json.dumps({"out": OUT, "duration": duration(OUT),
                      "azure_chars": total_chars, "joke_markers": jokes,
                      "voice": "zh-TW-HsiaoChenNeural" if not silent else "silent-test",
                      "prosody_rate": prosody_rate_percent(),
                      "audio_evidence": evidence}, ensure_ascii=False))

if __name__ == "__main__":
    main()
