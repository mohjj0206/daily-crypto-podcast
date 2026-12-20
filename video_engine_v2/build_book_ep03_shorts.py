"""Reusable 9:16 YouTube Shorts builder for 【好書深潛 EP03】《下一輪財富浪潮》.

Zero AI generation: reuses the 16 verified speaker-bound 30fps VTuber clips
(assets/vtuber_speaker_bound_clips), the real official book cover, and the
EP03 book visual language (dark studio grid, speaker pills, 2026 badge).

Layout (1080x1920): blurred studio backdrop -> top title banner -> content
zone (kinetic headline / wealth-wave stats / book cover + 60-25-15 allocation)
-> speaker-bound host stage (solo host or dual stage with speaker focus) ->
speaker-pill subtitle, kept inside the Shorts safe zone (above y=1560,
left of x=930 where the right-side action buttons sit).

Usage:
  python video_engine_v2/build_book_ep03_shorts.py \
      --out /workspace/ep03_long_qa/shorts_book_ep03_9x16.mp4 \
      --contact-sheet /workspace/ep03_long_qa/shorts_ep03_contact_sheet.jpg
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from video_engine_v2.speaker_vtuber import apply_focus_np, resolve_vtuber_clip  # noqa: E402
from video_engine_v2.book_visuals import ease_out_cubic, ease_out_quart  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
CLIP_DIR = REPO_ROOT / "assets" / "vtuber_speaker_bound_clips"
COVER_PATH = REPO_ROOT / "assets" / "book_ep03_long" / "book_cover_real.jpg"
FONT_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FONT_REG = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"

CAT = (135, 128, 255)
DOG = (255, 195, 75)
SPEAKER_STYLE = {
    "cat": {"label": "以太喵", "bg": (91, 82, 229, 245), "border": (170, 165, 255, 255), "fg": (255, 255, 255, 255)},
    "dog": {"label": "比特汪", "bg": (245, 166, 35, 245), "border": (255, 214, 130, 255), "fg": (20, 18, 12, 255)},
}
VOICES = {"cat": ("zh-TW-HsiaoChenNeural", "+0%"), "dog": ("zh-TW-YunJheNeural", "+0%")}

# Safe zone for YouTube Shorts UI: right action rail ~x>930 below y~1000,
# bottom caption/channel block ~y>1560.
SAFE_RIGHT = 900
SAFE_BOTTOM = 1540
SUB_CENTER_X = 520

BEATS: list[dict[str, Any]] = [
    {
        "id": "s1", "speaker": "cat", "framing": "solo", "emotion": "shocked", "visual": "hook",
        "display": "拿 2017 年的舊地圖，走得進 2026 年的幣圈嗎？",
        "tts": "拿兩千零一十七年的舊地圖，走得進兩千零二十六年的幣圈嗎？",
    },
    {
        "id": "s2a", "speaker": "dog", "framing": "solo", "emotion": "excited", "visual": "stats",
        "display": "現在全球穩定幣衝破 $3,000 億、\n86% 機構進場！",
        "tts": "現在全球穩定幣衝破三千億美元，百分之八十六的機構進場！",
    },
    {
        "id": "s2b", "speaker": "dog", "framing": "dual", "emotion": "warn", "visual": "stats",
        "display": "靠聽明牌早就落伍了，\n幣圈的地圖早就該換新的了！",
        "tts": "靠聽明牌早就落伍了，幣圈的地圖，早就該換新的了！",
    },
    {
        "id": "s3", "speaker": "cat", "framing": "solo", "emotion": "emphasize", "visual": "quote",
        "display": "最扎心的一句：不懂收益從哪裡來，\n你就是那個收益來源！",
        "tts": "最扎心的一句：不懂收益從哪裡來，你就是那個收益來源！",
    },
    {
        "id": "s4a", "speaker": "dog", "framing": "solo", "emotion": "analyze", "visual": "book",
        "display": "這本《下一輪財富浪潮》，作者 Zac W、Dave C",
        "tts": "這本下一輪財富浪潮，作者札克 W、戴夫 C，",
    },
    {
        "id": "s4b", "speaker": "dog", "framing": "solo", "emotion": "summarize", "visual": "alloc",
        "display": "教你用 60%、25%、15%，\n打造反脆弱配置！",
        "tts": "教你用百分之六十、百分之二十五、百分之十五，打造反脆弱配置！",
    },
    {
        "id": "s5", "speaker": "cat", "framing": "dual", "emotion": "explain", "visual": "cta",
        "display": "想知道下一輪財富浪潮，到底該怎麼接住？",
        "tts": "想知道下一輪財富浪潮，到底該怎麼接住？",
    },
    {
        "id": "s6", "speaker": "dog", "framing": "dual", "emotion": "excited", "visual": "cta",
        "display": "點左下角相關影片，\n一次聽完 33 分鐘完整深度拆解！",
        "tts": "點左下角相關影片，一次聽完三十三分鐘完整深度拆解！",
    },
]

PAUSE = 0.26
LEAD = 0.06


def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


# ---------------------------------------------------------------- audio
def trim_silence(wav_path: Path, thresh: float = 0.012, pad_ms: int = 30) -> float:
    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        arr = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    win = max(1, int(sr * 0.01))
    rms = np.sqrt(np.convolve(arr * arr, np.ones(win) / win, mode="same"))
    idx = np.where(rms > thresh)[0]
    if len(idx):
        pad = int(sr * pad_ms / 1000)
        arr = arr[max(0, int(idx[0]) - pad): min(len(arr), int(idx[-1]) + pad)]
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((np.clip(arr, -1, 1) * 32767).astype(np.int16).tobytes())
    return len(arr) / sr


async def synth_tts(tts_dir: Path) -> None:
    import edge_tts

    tts_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(2)

    async def one(b: dict[str, Any]) -> None:
        wav = tts_dir / f"{b['id']}.wav"
        if wav.exists():
            return
        mp3 = tts_dir / f"{b['id']}.mp3"
        voice, rate = VOICES[b["speaker"]]
        async with sem:
            for attempt in range(8):
                try:
                    await edge_tts.Communicate(b["tts"], voice, rate=rate).save(str(mp3))
                    break
                except Exception:
                    await asyncio.sleep(2.0 * (attempt + 1))
            else:
                raise RuntimeError(f"TTS failed: {b['id']}")
        run(["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", str(SR), str(wav)])
        trim_silence(wav)

    await asyncio.gather(*[one(b) for b in BEATS])


def build_timeline(tts_dir: Path) -> list[dict[str, Any]]:
    tl, cur = [], 0.0
    for b in BEATS:
        wav = tts_dir / f"{b['id']}.wav"
        with wave.open(str(wav), "rb") as w:
            vd = w.getnframes() / w.getframerate()
        shot = vd + LEAD + PAUSE
        tl.append({**b, "wav": str(wav), "voice_dur": vd, "start": cur, "shot_dur": shot})
        cur += shot
    return tl


def master_audio(tl: list[dict[str, Any]], work: Path) -> Path:
    total = sum(b["shot_dur"] for b in tl)
    n = int(round(total * SR))
    buf = np.zeros(n, dtype=np.float32)
    for b in tl:
        with wave.open(b["wav"], "rb") as w:
            a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        i0 = int(round((b["start"] + LEAD) * SR))
        i1 = min(n, i0 + len(a))
        buf[i0:i1] += a[: i1 - i0]
    # gentle warm pad, ducked under voice (same palette as the EP03 long builder)
    chords = [(220.0, 261.63, 329.63), (174.61, 220.0, 261.63), (196.0, 246.94, 293.66), (164.81, 196.0, 246.94)]
    t = np.arange(n, dtype=np.float32) / SR
    pad = np.zeros(n, dtype=np.float32)
    step = 4.0
    for ci in range(int(math.ceil(total / step))):
        m = (t >= ci * step) & (t < (ci + 1) * step)
        pad[m] = sum(np.sin(2 * math.pi * f * t[m]) for f in chords[ci % 4]) / 3.0
    fade = np.minimum(1.0, t / 0.4) * np.minimum(1.0, (total - t) / 0.6)
    env = np.convolve(np.abs(buf), np.ones(int(0.05 * SR)) / int(0.05 * SR), mode="same")
    duck = np.where(env > 0.015, 0.30, 0.85)
    buf = np.clip(buf + pad * fade * duck * 0.028, -0.98, 0.98)
    raw = work / "master_raw.wav"
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((buf * 32767).astype(np.int16).tobytes())
    meas = subprocess.run(["ffmpeg", "-v", "info", "-i", str(raw), "-af", "loudnorm=I=-14.0:TP=-1.5:LRA=9.0:print_format=json", "-f", "null", "-"], capture_output=True, text=True, check=True)
    st = json.loads(meas.stderr[meas.stderr.rfind("{"): meas.stderr.rfind("}") + 1])
    af = (f"loudnorm=I=-14.0:TP=-1.5:LRA=9.0:measured_I={st['input_i']}:measured_LRA={st['input_lra']}:"
          f"measured_TP={st['input_tp']}:measured_thresh={st['input_thresh']}:offset={st['target_offset']}:linear=true")
    out = work / "master_norm.wav"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-af", af, "-ar", str(SR), "-ac", "2", str(out)])
    return out


# ---------------------------------------------------------------- drawing helpers
def text_shadow(d: ImageDraw.ImageDraw, xy, s, f, fill, anchor=None, shadow=(0, 0, 0, 170)) -> None:
    x, y = xy
    d.text((x + 3, y + 3), s, font=f, fill=shadow, anchor=anchor)
    d.text((x, y), s, font=f, fill=fill, anchor=anchor)


def fit_font(s: str, size: int, max_w: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    f = font(size, bold)
    while f.getlength(s) > max_w and size > 20:
        size -= 2
        f = font(size, bold)
    return f


def wrap(s: str, f: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    """Wrap on character boundaries but never inside a number token like $3,000 / 86% / 33."""
    import re

    tokens = re.findall(r"\$?\d[\d,.]*%?|[A-Za-z]+|.", s)
    lines: list[str] = []
    cur = ""
    for tk in tokens:
        if f.getlength(cur + tk) > max_w and cur:
            if tk in "，。！？、：；」』）%":
                cur += tk
                lines.append(cur); cur = ""
                continue
            lines.append(cur); cur = tk.lstrip()
        else:
            cur += tk
    if cur:
        lines.append(cur)
    # balance two-line subtitles: prefer a break right after punctuation near the middle
    if len(lines) == 2:
        for k, ch in enumerate(s):
            if ch in "，、：！？" and k < len(s) - 1:
                a, b = s[: k + 1], s[k + 1:].lstrip()
                if f.getlength(a) <= max_w and f.getlength(b) <= max_w and abs(f.getlength(a) - f.getlength(b)) < abs(f.getlength(lines[0]) - f.getlength(lines[1])):
                    lines = [a, b]
    return lines


def rounded_panel(base: Image.Image, box, radius, fill, outline=None, width=2) -> None:
    ov = Image.new("RGBA", base.size, (0, 0, 0, 0))
    ImageDraw.Draw(ov).rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)
    base.alpha_composite(ov)


_BG: Image.Image | None = None


def studio_bg() -> Image.Image:
    global _BG
    if _BG is None:
        im = Image.new("RGB", (W, H), (10, 14, 26))
        d = ImageDraw.Draw(im)
        for x in range(0, W, 72):
            d.line([(x, 0), (x, H)], fill=(22, 32, 56), width=1)
        for y in range(0, H, 72):
            d.line([(0, y), (W, y)], fill=(22, 32, 56), width=1)
        _BG = im
    return _BG.copy()


def decode_clip(path: Path) -> list[np.ndarray]:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    fb = 1920 * 1080 * 3
    return [np.frombuffer(raw[i:i + fb], dtype=np.uint8).reshape(1080, 1920, 3) for i in range(0, len(raw) - fb + 1, fb)]


def pingpong_index(i: int, n: int) -> int:
    if n <= 1:
        return 0
    p = i % (2 * n - 2)
    return p if p < n else 2 * n - 2 - p


# ---------------------------------------------------------------- static overlays
def top_banner() -> Image.Image:
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for y in range(300):
        d.line([(0, y), (W, y)], fill=(6, 9, 20, int(215 * (1 - y / 300) ** 1.2)))
    d.rectangle([0, 0, W, 10], fill=(255, 195, 75, 255))
    # series pill
    f = font(40)
    label = "好書深潛 EP03"
    lw = f.getlength(label)
    d.rounded_rectangle([54, 64, 54 + lw + 56, 132], radius=16, fill=(91, 82, 229, 245), outline=(175, 170, 255, 255), width=2)
    d.text((82, 72), label, font=f, fill=(255, 255, 255, 255))
    f2 = font(38)
    d.text((54 + lw + 80, 76), "幣圈報報｜以太喵 × 比特汪", font=f2, fill=(225, 230, 245, 255))
    f3 = fit_font("《下一輪財富浪潮》加密貨幣投資全解析", 58, 960)
    text_shadow(d, (54, 156), "《下一輪財富浪潮》加密貨幣投資全解析", f3, (255, 214, 120, 255))
    return ov


def subtitle_overlay(speaker: str, text: str) -> Image.Image:
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    st = SPEAKER_STYLE[speaker]
    fp = font(40)
    pill_w = int(fp.getlength(st["label"])) + 48
    pill_h = 64
    fs = font(54)
    max_text_w = SAFE_RIGHT - 60 - 36 - pill_w - 24 - 36
    lines = text.split("\n") if "\n" in text else wrap(text, fs, max_text_w)
    while (len(lines) > 2 or max(fs.getlength(ln) for ln in lines) > max_text_w) and fs.size > 34:
        fs = font(fs.size - 2)
        if "\n" not in text:
            lines = wrap(text, fs, max_text_w)
    lh = fs.size + 14
    text_w = max(fs.getlength(ln) for ln in lines)
    box_w = 36 + pill_w + 24 + int(text_w) + 36
    box_h = max(pill_h + 36, lh * len(lines) + 30)
    x1 = SUB_CENTER_X - box_w // 2
    x1 = max(36, min(x1, SAFE_RIGHT - box_w))
    y2 = SAFE_BOTTOM - 8
    y1 = y2 - box_h
    d.rounded_rectangle([x1, y1, x1 + box_w, y2], radius=26, fill=(8, 12, 24, 232), outline=st["border"][:3] + (190,), width=3)
    px = x1 + 36
    py = y1 + (box_h - pill_h) // 2
    d.rounded_rectangle([px, py, px + pill_w, py + pill_h], radius=16, fill=st["bg"], outline=st["border"], width=2)
    d.text((px + pill_w / 2, py + pill_h / 2 - 2), st["label"], font=fp, fill=st["fg"], anchor="mm")
    tx = px + pill_w + 24
    ty = y1 + (box_h - lh * len(lines)) // 2
    for ln in lines:
        d.text((tx + 2, ty + 2), ln, font=fs, fill=(0, 0, 0, 180))
        d.text((tx, ty), ln, font=fs, fill=(255, 255, 255, 255))
        ty += lh
    return ov


def badge_2026(d: ImageDraw.ImageDraw, x_right: int, y: int) -> None:
    f = font(32)
    s = "2026 時事補充｜非書中原意"
    bw = int(f.getlength(s)) + 40
    d.rounded_rectangle([x_right - bw, y, x_right, y + 56], radius=12, fill=(217, 70, 50, 245), outline=(255, 209, 102, 255), width=2)
    d.text((x_right - bw + 20, y + 8), s, font=f, fill=(255, 255, 255, 255))


# ---------------------------------------------------------------- content panels
def draw_hook(img: Image.Image, t: float, dur: float) -> None:
    d = ImageDraw.Draw(img)
    p = ease_out_quart(min(1.0, t / 0.45))
    dy = int((1 - p) * 40)
    a = int(255 * p)
    f1 = font(92)
    f2 = fit_font("走得進 2026 年的幣圈嗎？", 96, 980)
    text_shadow(d, (W // 2, 372 + dy), "拿 2017 年的舊地圖", f1, (255, 255, 255, a), anchor="mm")
    text_shadow(d, (W // 2, 500 + dy), "走得進 2026 年的幣圈嗎？", f2, (255, 209, 102, a), anchor="mm")
    # old-map vs new-map chips
    p2 = ease_out_cubic(max(0.0, min(1.0, (t - 0.6) / 0.5)))
    if p2 > 0.01:
        fc = font(44)
        for cx, s, col in [(290, "2017 舊地圖", (255, 130, 130)), (790, "2026 新幣圈", (96, 228, 255))]:
            ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
            od = ImageDraw.Draw(ov)
            od.rounded_rectangle([cx - 190, 580, cx + 190, 660], radius=18, fill=(20, 28, 52, int(235 * p2)), outline=col + (int(240 * p2),), width=3)
            od.text((cx, 620), s, font=fc, fill=col + (int(255 * p2),), anchor="mm")
            img.alpha_composite(ov)
        od = ImageDraw.Draw(img)
        od.text((W // 2, 620), "？", font=font(70), fill=(255, 255, 255, int(255 * p2)), anchor="mm")


def draw_stats(img: Image.Image, t: float, tg: float) -> None:
    d = ImageDraw.Draw(img)
    badge_2026(d, SAFE_RIGHT + 60, 318)
    # card 1 stablecoins
    k1 = ease_out_quart(min(1.0, tg / 1.6))
    rounded_panel(img, [54, 396, 1026, 612], 24, (20, 30, 58, 238), (96, 228, 255, 200), 3)
    d = ImageDraw.Draw(img)
    d.text((90, 418), "全球穩定幣總市值", font=font(40), fill=(175, 218, 246, 255))
    d.text((90, 470), "$" + f"{int(3000 * k1):,} 億+", font=font(104), fill=(96, 228, 255, 255))
    bw = int(560 * k1)
    d.rounded_rectangle([90, 590, 90 + max(8, bw), 600], radius=5, fill=(96, 228, 255, 230))
    # card 2 institutions
    k2 = ease_out_quart(max(0.0, min(1.0, (tg - 1.2) / 1.6)))
    rounded_panel(img, [54, 632, 1026, 846], 24, (20, 30, 58, 238), (255, 209, 102, 210), 3)
    d = ImageDraw.Draw(img)
    d.text((90, 652), "機構投資人已進場或規劃配置", font=font(40), fill=(255, 222, 150, 255))
    d.text((90, 704), f"{int(86 * k2)}%", font=font(104), fill=(255, 209, 102, 255))
    # gauge arc on right of card 2
    cx, cy, r = 850, 740, 78
    d.arc([cx - r, cy - r, cx + r, cy + r], 0, 360, fill=(60, 72, 110, 255), width=18)
    d.arc([cx - r, cy - r, cx + r, cy + r], -90, -90 + 360 * 0.86 * k2, fill=(255, 209, 102, 255), width=18)


def draw_quote(img: Image.Image, t: float) -> None:
    p = ease_out_quart(min(1.0, t / 0.5))
    rounded_panel(img, [54, 330, 1026, 820], 28, (22, 26, 50, int(240 * p)), (135, 128, 255, int(220 * p)), 3)
    d = ImageDraw.Draw(img)
    a = int(255 * p)
    d.text((92, 346), "“", font=font(120), fill=(135, 128, 255, a))
    text_shadow(d, (W // 2, 470), "不懂收益從哪裡來，", font(76), (255, 255, 255, a), anchor="mm")
    p2 = ease_out_cubic(max(0.0, min(1.0, (t - 0.9) / 0.5)))
    text_shadow(d, (W // 2, 590), "你就是那個收益來源！", font(84), (255, 120, 120, int(255 * p2)), anchor="mm")
    d.text((W // 2, 730), "──《下一輪財富浪潮》核心提醒", font=font(38, False), fill=(200, 208, 235, a), anchor="mm")


_COVER: Image.Image | None = None


def cover() -> Image.Image:
    global _COVER
    if _COVER is None:
        _COVER = Image.open(COVER_PATH).convert("RGB")
    return _COVER


def paste_cover(img: Image.Image, cx: int, top: int, hgt: int, t: float) -> None:
    c = cover()
    scale = 1.0 + 0.03 * ease_out_cubic(min(1.0, t / 3.0))
    h = int(hgt * scale)
    w = int(h * c.width / c.height)
    cc = c.resize((w, h), Image.Resampling.LANCZOS)
    x = cx - w // 2
    y = top - (h - hgt) // 2
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rectangle([x + 10, y + 14, x + w + 10, y + h + 14], fill=(0, 0, 0, 170))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(14)))
    img.paste(cc, (x, y))
    ImageDraw.Draw(img).rectangle([x - 3, y - 3, x + w + 3, y + h + 3], outline=(255, 214, 120, 255), width=4)


def draw_book(img: Image.Image, t: float) -> None:
    paste_cover(img, W // 2, 318, 520, t)
    d = ImageDraw.Draw(img)
    p = ease_out_cubic(max(0.0, min(1.0, (t - 0.3) / 0.5)))
    if p > 0.01:
        s = "Zac W、Dave C 著"
        f = font(40)
        bw = int(f.getlength(s)) + 48
        ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        od.rounded_rectangle([W // 2 - bw // 2, 300 - int((1 - p) * 20) + 0, W // 2 + bw // 2, 0], radius=1)
        img.alpha_composite(ov)


ALLOC = [
    ("60%", "核心基石", "BTC / ETH 長期核心", (255, 209, 102), 60),
    ("25%", "主題衛星", "RWA / AI / DePIN", (150, 140, 255), 25),
    ("15%", "穩定幣緩衝", "保留子彈、大跌低吸", (96, 228, 255), 15),
]


def draw_book_with_alloc(img: Image.Image, t: float, tg: float, show_alloc: bool) -> None:
    if not show_alloc:
        paste_cover(img, W // 2, 312, 540, t)
        d = ImageDraw.Draw(img)
        d.text((W // 2, 296), "", font=font(10), fill=(255, 255, 255, 255))
        return
    # cover on left, allocation on right
    paste_cover(img, 250, 330, 500, t + 3)
    d = ImageDraw.Draw(img)
    d.text((690, 318), "反脆弱配置範例", font=font(44), fill=(255, 214, 120, 255), anchor="mm")
    for i, (pct, name, desc, col, v) in enumerate(ALLOC):
        p = ease_out_quart(max(0.0, min(1.0, (tg - i * 0.35) / 1.0)))
        if p <= 0.01:
            continue
        y = 370 + i * 160
        a = int(255 * min(1.0, p * 1.5))
        ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        od.rounded_rectangle([440, y, 1010, y + 142], radius=20, fill=(20, 30, 58, int(238 * min(1, p * 1.5))), outline=col + (int(220 * min(1, p * 1.5)),), width=3)
        od.text((466, y + 14), pct, font=font(66), fill=col + (a,))
        od.text((640, y + 26), name, font=font(44), fill=(255, 255, 255, a))
        od.text((466, y + 96), desc, font=font(32, False), fill=(200, 214, 240, a))
        img.alpha_composite(ov)


def draw_cta(img: Image.Image, t: float, tg: float) -> None:
    paste_cover(img, 215, 330, 420, t)
    p = ease_out_quart(min(1.0, tg / 0.6))
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    a = int(255 * p)
    d.rounded_rectangle([420, 330, 1026, 750], radius=26, fill=(20, 28, 54, int(238 * p)), outline=(255, 195, 75, int(230 * p)), width=3)
    d.text((723, 372), "完整版 33 分鐘", font=font(52), fill=(255, 214, 120, a), anchor="mm")
    d.text((723, 452), "深度拆解全書", font=font(58), fill=(255, 255, 255, a), anchor="mm")
    # bouncing down-left arrow hint
    bob = int(8 * math.sin(tg * 2 * math.pi * 0.9))
    d.text((723, 560 + bob), "▼ 點左下角相關影片", font=font(46), fill=(96, 228, 255, a), anchor="mm")
    d.text((723, 670), "【好書深潛 EP03】", font=font(44), fill=(200, 208, 235, a), anchor="mm")
    img.alpha_composite(ov)


# ---------------------------------------------------------------- stage placement
def stage_geometry(b: dict[str, Any]) -> tuple[str, tuple[int, int, int, int]]:
    """Return (mode, box). mode 'solo' crops a square on the single host; 'dual' shows full 16:9."""
    content = b["visual"] != "hook"
    if b["framing"] == "dual":
        if content:
            return "dual", (20, 866, 1040, 585)
        return "dual", (20, 800, 1040, 585)
    if content:
        return "solo", (230, 856, 620, 620)
    return "solo", (40, 690, 1000, 800)  # hook: large square-ish crop


def compose_stage(canvas: Image.Image, frame: np.ndarray, b: dict[str, Any]) -> None:
    mode, (x, y, w, h) = stage_geometry(b)
    fr = apply_focus_np(frame, b["speaker"], b["framing"])
    im = Image.fromarray(fr)
    if mode == "solo":
        # crop a centered region with aspect w:h
        cw = int(1080 * w / h)
        cw = min(cw, 1920)
        x0 = 420 + (1080 - cw) // 2 if cw <= 1080 else (1920 - cw) // 2
        im = im.crop((x0, 0, x0 + cw, 1080))
    im = im.resize((w, h), Image.Resampling.LANCZOS)
    accent = CAT if b["speaker"] == "cat" else DOG
    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([x + 8, y + 12, x + w + 8, y + h + 12], radius=28, fill=(0, 0, 0, 170))
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(16)))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=26, fill=255)
    canvas.paste(im, (x, y), mask)
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=26, outline=accent + (255,), width=6)
    if b["framing"] == "dual":
        # speaker name tag on the speaking host's side of the dual stage
        st = SPEAKER_STYLE[b["speaker"]]
        f = font(34)
        tw = int(f.getlength(st["label"])) + 36
        tx = x + 24 if b["speaker"] == "cat" else x + w - 24 - tw
        d.rounded_rectangle([tx, y + 20, tx + tw, y + 72], radius=14, fill=st["bg"], outline=st["border"], width=2)
        d.text((tx + tw / 2, y + 45), st["label"], font=f, fill=st["fg"], anchor="mm")


def render(tl: list[dict[str, Any]], audio: Path, out: Path, work: Path) -> None:
    clips: dict[str, list[np.ndarray]] = {}
    banner = top_banner()
    silent = work / "video_only.mp4"
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    assert enc.stdin is not None
    total_frames = int(round(sum(b["shot_dur"] for b in tl) * FPS))
    fi_global = 0
    for b in tl:
        clip_path = resolve_vtuber_clip(b["speaker"], b["framing"], b["emotion"])
        if clip_path.name not in clips:
            clips[clip_path.name] = decode_clip(clip_path)
        frames = clips[clip_path.name]
        n = max(1, int(round((b["start"] + b["shot_dur"]) * FPS)) - fi_global)
        sub = subtitle_overlay(b["speaker"], b["display"])
        for i in range(n):
            t = i / FPS
            tg = (fi_global + i) / FPS - b.get("group_start", b["start"])
            canvas = studio_bg().convert("RGBA")
            compose_stage(canvas, frames[pingpong_index(i, len(frames))], b)
            v = b["visual"]
            if v == "hook":
                draw_hook(canvas, t, b["shot_dur"])
            elif v == "stats":
                draw_stats(canvas, t, tg)
            elif v == "quote":
                draw_quote(canvas, t)
            elif v == "book":
                draw_book_with_alloc(canvas, t, tg, False)
            elif v == "alloc":
                draw_book_with_alloc(canvas, t, tg, True)
            elif v == "cta":
                draw_cta(canvas, t, tg)
            canvas.alpha_composite(banner)
            canvas.alpha_composite(sub)
            enc.stdin.write(canvas.convert("RGB").tobytes())
        fi_global += n
    enc.stdin.close()
    if enc.wait() != 0:
        raise RuntimeError("encode failed")
    audio_fixed = work / "master_gain.wav"
    cur = measure_lufs(audio)
    run(["ffmpeg", "-y", "-v", "error", "-i", str(audio), "-af",
         f"volume={-14.0 - cur:.2f}dB,alimiter=limit=0.84:level=disabled", "-ar", str(SR), str(audio_fixed)])
    audio = audio_fixed
    run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-movflags", "+faststart", "-shortest", str(out)])


def measure_lufs(path: Path) -> float:
    eb = subprocess.run(["ffmpeg", "-v", "info", "-i", str(path), "-af", "ebur128", "-vn", "-f", "null", "-"], capture_output=True, text=True)
    for ln in reversed(eb.stderr.splitlines()):
        if "I:" in ln and "LUFS" in ln:
            return float(ln.split("I:")[1].split("LUFS")[0])
    raise RuntimeError("LUFS not measured")


def qa(out: Path, sheet: Path | None) -> dict[str, Any]:
    pr = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height,r_frame_rate", "-of", "json", str(out)], text=True))
    vs = next(s for s in pr["streams"] if s["codec_type"] == "video")
    dur = float(pr["format"]["duration"])
    bd = subprocess.run(["ffmpeg", "-v", "info", "-i", str(out), "-vf", "blackdetect=d=0.05:pix_th=0.10", "-an", "-f", "null", "-"], capture_output=True, text=True)
    blacks = [ln for ln in bd.stderr.splitlines() if "black_start" in ln]
    eb = subprocess.run(["ffmpeg", "-v", "info", "-i", str(out), "-af", "ebur128=peak=true", "-vn", "-f", "null", "-"], capture_output=True, text=True)
    lufs = None
    for ln in reversed(eb.stderr.splitlines()):
        if "I:" in ln and "LUFS" in ln:
            lufs = float(ln.split("I:")[1].split("LUFS")[0])
            break
    if sheet:
        tw, th = 360, 640
        cs = Image.new("RGB", (tw * 3, th * 3), (10, 14, 26))
        for k in range(9):
            ts = dur * (k + 0.5) / 9
            tmp = out.parent / f"_scs_{k}.png"
            run(["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(out), "-frames:v", "1", "-vf", f"scale={tw}:{th}", str(tmp)])
            im = Image.open(tmp).convert("RGB")
            dd = ImageDraw.Draw(im)
            dd.text((8, 6), f"{ts:.1f}s", font=font(22), fill=(255, 255, 0))
            cs.paste(im, ((k % 3) * tw, (k // 3) * th))
            tmp.unlink(missing_ok=True)
        cs.save(sheet, quality=90)
    head = out.read_bytes()[:4096]
    return {
        "path": str(out), "duration_sec": round(dur, 2), "width": vs["width"], "height": vs["height"],
        "fps": vs["r_frame_rate"], "black_segments": len(blacks), "lufs": lufs,
        "faststart": b"moov" in head,
        "duration_ok": 35.0 <= dur <= 45.0,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--contact-sheet", default=None)
    ap.add_argument("--work", default=None)
    args = ap.parse_args()
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(args.work) if args.work else out.parent / "_shorts_ep03_work"
    work.mkdir(parents=True, exist_ok=True)
    asyncio.run(synth_tts(work / "tts"))
    tl = build_timeline(work / "tts")
    # group starts so stat counters continue across consecutive same-visual beats
    for i, b in enumerate(tl):
        b["group_start"] = tl[i - 1]["group_start"] if i and tl[i - 1]["visual"] == b["visual"] else b["start"]
    (work / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False, indent=2), encoding="utf-8")
    audio = master_audio(tl, work)
    render(tl, audio, out, work)
    rep = qa(out, Path(args.contact_sheet) if args.contact_sheet else None)
    print(json.dumps({"timeline": [(b["id"], b["speaker"], b["framing"], round(b["start"], 2), round(b["shot_dur"], 2)) for b in tl], "qa": rep}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
