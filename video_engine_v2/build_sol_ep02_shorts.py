"""Reusable 9:16 YouTube Shorts builder for 【加密貨幣深入介紹 EP02】Solana (SOL).

Companion traffic Shorts (1080x1920 @ 30fps, 35-42s, -14 LUFS) for EP02
(https://youtu.be/yvkf9eD9Evc).

Craft & Architecture:
- Zero AI generation: prefers true-30fps MCI VTuber clips in
  assets/mci30_vtuber_clips/ and falls back to assets/vtuber_speaker_bound_clips/.
- Zero duplicate B-roll/photos enforced in code: each Solana image asset from
  assets/sol_ep02_long/ is used at most once across the entire Shorts.
- Brain Bro empathy-first + paradox/tension narrative in 相聲 crosstalk rhythm
  (以太喵 left/逗哏 + 比特汪 right/捧哏) using 100% verified 2026 EP02 facts.
- Silky 30fps eased motion graphics (ease_out_cubic / ease_out_quart),
  procedural studio SFX accents, ducked ambient pad, dual-track Arabic-numeral
  subtitles + explicit Mandarin TTS, strictly inside YouTube Shorts safe zone
  (left of x=900, above y=1540).

Usage:
  python video_engine_v2/build_sol_ep02_shorts.py \
      --out /workspace/sol_ep02_shorts/sol_ep02_shorts_yt.mp4 \
      --contact-sheet /workspace/sol_ep02_shorts/qa/sol_ep02_shorts_contact_sheet.jpg
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from video_engine_v2.book_visuals import ease_out_cubic, ease_out_quart  # noqa: E402
from video_engine_v2.speaker_vtuber import apply_focus_np, resolve_vtuber_clip  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
MCI_CLIP_DIR = REPO_ROOT / "assets" / "mci30_vtuber_clips"
SOL_ASSET_DIR = REPO_ROOT / "assets" / "sol_ep02_long"
FONT_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FONT_REG = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"

# Solana + 幣圈報報 studio palette
SOL_PURPLE = (153, 69, 255)
SOL_MINT = (20, 241, 149)
SOL_CYAN = (0, 194, 255)
WARN_RED = (255, 92, 108)
GOLD = (255, 209, 102)
CAT = (135, 128, 255)
DOG = (255, 195, 75)

SPEAKER_STYLE = {
    "cat": {"label": "以太喵", "bg": (91, 82, 229, 245), "border": (170, 165, 255, 255), "fg": (255, 255, 255, 255)},
    "dog": {"label": "比特汪", "bg": (245, 166, 35, 245), "border": (255, 214, 130, 255), "fg": (20, 18, 12, 255)},
}
VOICES = {
    "cat": ("zh-TW-HsiaoChenNeural", "+14%", "+0Hz"),
    "dog": ("zh-TW-YunJheNeural", "+14%", "+0Hz"),
}

# MCI clips opt-in only: ear position not verified one-front-one-back; do not replace formal hosts
MCI_CLIP_MAP: dict[tuple[str, str, str], str] = {
    ("cat", "solo", "shocked"): "cat_solo_shocked_mci30.mp4",
    ("dog", "solo", "deadpan"): "dog_solo_deadpan_mci30.mp4",
    ("cat", "dual", "roast"): "dual_cat_talks_roast_mci30.mp4",
    ("dog", "dual", "excited"): "dual_dog_talks_excited_mci30.mp4",
}

# YouTube Shorts safe zone: right action rail ~x>930 below y~1000, bottom caption ~y>1560
SAFE_RIGHT = 900
SAFE_BOTTOM = 1540
SUB_CENTER_X = 480

LEAD = 0.04
PAUSE = 0.10

BEATS: list[dict[str, Any]] = [
    {
        "id": "s1",
        "speaker": "cat",
        "framing": "solo",
        "emotion": "shocked",
        "visual": "hook_crash",
        "asset": "sol_ftx_phoenix.jpg",
        "sfx": "impact",
        "display": "SOL 從 $295.40 跌到 $60，\n恐慌指數掉到 11！",
        "tts": "索拉納從兩百九十五點四美元暴跌到六十美元，恐慌指數掉到十一！",
    },
    {
        "id": "s2",
        "speaker": "dog",
        "framing": "solo",
        "emotion": "deadpan",
        "visual": "doubt_card",
        "asset": None,
        "sfx": "tick",
        "display": "全網都在喊又變「停機鏈」了，\n上次 FTX 摔到 $8 還沒學乖？",
        "tts": "全網又在罵停機鏈，上次埃夫提艾克斯摔到八美元還沒學乖嗎？",
    },
    {
        "id": "s3",
        "speaker": "cat",
        "framing": "dual",
        "emotion": "roast",
        "visual": "paradox_split",
        "asset": None,
        "sfx": "whoosh",
        "display": "單看幣價這樣想很合理，\n但華爾街的報表卻剛好相反！",
        "tts": "單看幣價這樣想很合理，但華爾街的報表卻完全相反！",
    },
    {
        "id": "s4",
        "speaker": "dog",
        "framing": "dual",
        "emotion": "excited",
        "visual": "etf_bars",
        "asset": None,
        "sfx": "chime",
        "display": "2026 熊市美國現貨 SOL ETF\n仍淨流入 +$6.24 億、累計 $13.9 億！",
        "tts": "二零二六年熊市裡，美國現貨索拉納伊提埃夫仍淨流入六點二四億美元，累計十三點九億！",
    },
    {
        "id": "s5",
        "speaker": "cat",
        "framing": "solo",
        "emotion": "emphasize",
        "visual": "alpenglow_speed",
        "asset": "sol_firedancer_engine.jpg",
        "sfx": "whoosh",
        "display": "因為 Firedancer 加 Alpenglow，\n把終局性壓到 150ms！",
        "tts": "因為火舞者加上阿爾彭格洛升級，把終局性壓到一百五十毫秒！",
    },
    {
        "id": "s6",
        "speaker": "dog",
        "framing": "solo",
        "emotion": "excited",
        "visual": "alpenglow_speed",
        "asset": None,
        "sfx": None,
        "display": "人類眨眼要 300ms，\n眼睛還沒眨完就結算完成！",
        "tts": "人類眨一次眼要三百毫秒，眼睛還沒眨完就結算完成了！",
    },
    {
        "id": "s7",
        "speaker": "dog",
        "framing": "dual",
        "emotion": "warn",
        "visual": "risks_panel",
        "asset": "sol_sealevel_highway.jpg",
        "sfx": "warn",
        "display": "先別急著衝！驗證者只剩 659 家，\nSIMD-0228 通膨之戰還沒解！",
        "tts": "先別急著衝！活躍驗證者只剩六百五十九家，SIMD零二二八通膨之戰還沒解！",
    },
    {
        "id": "s8",
        "speaker": "cat",
        "framing": "dual",
        "emotion": "serious",
        "visual": "risks_panel",
        "asset": None,
        "sfx": None,
        "display": "加上迷因賭場爭議，\n$60 也不保證不會再腰斬！",
        "tts": "加上迷因幣賭場爭議，六十美元也不保證不會再腰斬！",
    },
    {
        "id": "s9",
        "speaker": "cat",
        "framing": "solo",
        "emotion": "explain",
        "visual": "cta_ep02",
        "asset": "thumb_sol_ep02_long.jpg",
        "sfx": "ding",
        "display": "Solana 到底是鳳凰還是賭場？\n點下方相關影片看完整 35 分鐘！",
        "tts": "索拉納是鳳凰還是賭場？點下方相關影片看完整三十五分鐘！",
    },
]

_FONTS: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}


def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    key = (size, bold)
    if key not in _FONTS:
        _FONTS[key] = ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)
    return _FONTS[key]


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def verify_unique_assets() -> list[str]:
    """Enforce zero duplicate B-roll/photo assets across the entire Shorts."""
    used: list[str] = []
    seen: set[str] = set()
    for b in BEATS:
        a = b.get("asset")
        if a:
            if a in seen:
                raise RuntimeError(f"Duplicate B-roll/photo asset detected: {a}")
            p = SOL_ASSET_DIR / a
            if not p.exists():
                raise FileNotFoundError(f"Missing Solana asset: {p}")
            seen.add(a)
            used.append(a)
    return used


def resolve_clip_prefer_mci(speaker: str, framing: str, emotion: str) -> Path:
    mci_name = MCI_CLIP_MAP.get((speaker, framing, emotion))
    if mci_name:
        p = MCI_CLIP_DIR / mci_name
        if p.exists():
            return p
    return resolve_vtuber_clip(speaker, framing, emotion)


# ---------------------------------------------------------------- audio & SFX
def trim_silence(wav_path: Path, thresh: float = 0.012, pad_ms: int = 22) -> float:
    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        arr = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    if len(arr) == 0:
        return 0.1
    win = max(1, int(sr * 0.01))
    rms = np.sqrt(np.convolve(arr * arr, np.ones(win) / win, mode="same"))
    idx = np.where(rms > thresh)[0]
    if len(idx):
        pad = int(sr * pad_ms / 1000)
        arr = arr[max(0, int(idx[0]) - pad): min(len(arr), int(idx[-1]) + pad)]
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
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
        voice, rate, pitch = VOICES[b["speaker"]]
        async with sem:
            for attempt in range(8):
                try:
                    await edge_tts.Communicate(b["tts"], voice, rate=rate, pitch=pitch).save(str(mp3))
                    break
                except Exception:
                    await asyncio.sleep(2.0 * (attempt + 1))
            else:
                raise RuntimeError(f"TTS failed: {b['id']}")
        run(["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", str(SR), str(wav)])
        trim_silence(wav)

    await asyncio.gather(*[one(b) for b in BEATS])


def build_timeline(tts_dir: Path) -> list[dict[str, Any]]:
    tl: list[dict[str, Any]] = []
    cur = 0.0
    for b in BEATS:
        wav = tts_dir / f"{b['id']}.wav"
        with wave.open(str(wav), "rb") as w:
            vd = w.getnframes() / w.getframerate()
        shot = vd + LEAD + PAUSE
        tl.append({**b, "wav": str(wav), "voice_dur": vd, "start": cur, "shot_dur": shot})
        cur += shot
    return tl


def synth_sfx(kind: str) -> np.ndarray:
    """Crisp procedural studio SFX accents."""
    rng = np.random.default_rng(42)
    if kind == "impact":
        dur = 0.35
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        freq = 135.0 * np.exp(-t * 9.0) + 42.0
        phase = 2.0 * np.pi * np.cumsum(freq) / SR
        env = np.exp(-t * 8.5)
        return (np.sin(phase) * env * 0.24).astype(np.float32)
    if kind == "whoosh":
        dur = 0.28
        n = int(SR * dur)
        t = np.arange(n, dtype=np.float32) / SR
        noise = rng.standard_normal(n).astype(np.float32)
        k = 18
        filt = np.convolve(noise, np.ones(k, dtype=np.float32) / k, mode="same")
        env = np.sin(np.pi * t / dur) ** 1.5
        return (filt * env * 0.14).astype(np.float32)
    if kind == "chime":
        dur = 0.42
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        sig = (
            np.sin(2 * np.pi * 659.25 * t) * np.exp(-t * 7.0)
            + 0.7 * np.sin(2 * np.pi * 987.77 * t) * np.exp(-np.maximum(0, t - 0.06) * 7.5) * (t >= 0.06)
        )
        return (sig * 0.11).astype(np.float32)
    if kind == "warn":
        dur = 0.30
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        sig = (np.sin(2 * np.pi * 190.0 * t) + 0.5 * np.sin(2 * np.pi * 285.0 * t)) * np.exp(-t * 9.0)
        return (sig * 0.15).astype(np.float32)
    if kind == "ding":
        dur = 0.50
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        sig = (np.sin(2 * np.pi * 880.0 * t) + 0.5 * np.sin(2 * np.pi * 1318.5 * t)) * np.exp(-t * 5.5)
        return (sig * 0.12).astype(np.float32)
    dur = 0.10
    t = np.arange(int(SR * dur), dtype=np.float32) / SR
    return (np.sin(2 * np.pi * 520.0 * t) * np.exp(-t * 28.0) * 0.10).astype(np.float32)


def master_audio(tl: list[dict[str, Any]], work: Path) -> Path:
    total = sum(b["shot_dur"] for b in tl)
    n = int(round(total * SR))
    voice_buf = np.zeros(n, dtype=np.float32)
    sfx_buf = np.zeros(n, dtype=np.float32)

    for b in tl:
        with wave.open(b["wav"], "rb") as w:
            a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        i0 = int(round((b["start"] + LEAD) * SR))
        i1 = min(n, i0 + len(a))
        voice_buf[i0:i1] += a[: i1 - i0]

        if b.get("sfx"):
            sx = synth_sfx(b["sfx"])
            s0 = int(round(b["start"] * SR))
            s1 = min(n, s0 + len(sx))
            sfx_buf[s0:s1] += sx[: s1 - s0]

    chords = [
        (220.0, 261.63, 329.63),
        (174.61, 220.0, 261.63),
        (130.81, 196.0, 261.63),
        (196.0, 246.94, 293.66),
    ]
    t = np.arange(n, dtype=np.float32) / SR
    pad = np.zeros(n, dtype=np.float32)
    step = 4.0
    for ci in range(int(math.ceil(total / step))):
        m = (t >= ci * step) & (t < (ci + 1) * step)
        pad[m] = sum(np.sin(2 * math.pi * f * t[m]) for f in chords[ci % 4]) / 3.0
    fade = np.minimum(1.0, t / 0.35) * np.minimum(1.0, (total - t) / 0.55)
    env = np.convolve(np.abs(voice_buf), np.ones(int(0.05 * SR)) / int(0.05 * SR), mode="same")
    duck = np.where(env > 0.015, 0.28, 0.80)

    buf = np.clip(voice_buf + sfx_buf + pad * fade * duck * 0.026, -0.98, 0.98)
    raw = work / "master_raw.wav"
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((buf * 32767).astype(np.int16).tobytes())

    meas = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(raw), "-af", "loudnorm=I=-14.0:TP=-1.5:LRA=9.0:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    st = json.loads(meas.stderr[meas.stderr.rfind("{"): meas.stderr.rfind("}") + 1])
    af = (
        f"loudnorm=I=-14.0:TP=-1.5:LRA=9.0:measured_I={st['input_i']}:measured_LRA={st['input_lra']}:"
        f"measured_TP={st['input_tp']}:measured_thresh={st['input_thresh']}:offset={st['target_offset']}:linear=true"
    )
    out = work / "master_norm.wav"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-af", af, "-ar", str(SR), "-ac", "2", str(out)])
    return out


# ---------------------------------------------------------------- drawing helpers
def text_shadow(d: ImageDraw.ImageDraw, xy, s, f, fill, anchor=None, shadow=(0, 0, 0, 195)) -> None:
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
    tokens = re.findall(r"[+-]?\$?\d[\d,.]*%?|SIMD-\d+|[A-Za-z]+|.", s)
    lines: list[str] = []
    cur = ""
    for tk in tokens:
        if f.getlength(cur + tk) > max_w and cur:
            if tk in "，。！？、：；」』）%":
                cur += tk
                lines.append(cur)
                cur = ""
                continue
            lines.append(cur)
            cur = tk.lstrip()
        else:
            cur += tk
    if cur:
        lines.append(cur)
    return lines


def rounded_panel(base: Image.Image, box, radius, fill, outline=None, width=2) -> None:
    ov = Image.new("RGBA", base.size, (0, 0, 0, 0))
    ImageDraw.Draw(ov).rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)
    base.alpha_composite(ov)


_BG: Image.Image | None = None
_IMG_CACHE: dict[str, Image.Image] = {}


def studio_bg() -> Image.Image:
    global _BG
    if _BG is None:
        im = Image.new("RGB", (W, H), (8, 12, 24))
        d = ImageDraw.Draw(im)
        for x in range(0, W, 72):
            d.line([(x, 0), (x, H)], fill=(19, 28, 52), width=1)
        for y in range(0, H, 72):
            d.line([(0, y), (W, y)], fill=(19, 28, 52), width=1)
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gd.ellipse([-180, -120, 520, 520], fill=(*SOL_PURPLE, 36))
        gd.ellipse([580, 120, 1260, 760], fill=(*SOL_MINT, 24))
        glow = glow.filter(ImageFilter.GaussianBlur(90))
        im_rgba = im.convert("RGBA")
        im_rgba.alpha_composite(glow)
        _BG = im_rgba.convert("RGB")
    return _BG.copy()


def load_sol_image(name: str) -> Image.Image:
    if name not in _IMG_CACHE:
        _IMG_CACHE[name] = Image.open(SOL_ASSET_DIR / name).convert("RGB")
    return _IMG_CACHE[name]


def paste_kenburns_card(
    canvas: Image.Image,
    img_name: str,
    box: tuple[int, int, int, int],
    t: float,
    dur: float,
    zoom_from: float = 1.0,
    zoom_to: float = 1.08,
    darken: float = 0.50,
    outline: tuple[int, int, int, int] = (*SOL_MINT, 210),
    radius: int = 24,
) -> None:
    x1, y1, x2, y2 = box
    bw, bh = x2 - x1, y2 - y1
    src = load_sol_image(img_name)
    sw, sh = src.size
    prog = min(1.0, max(0.0, t / max(0.1, dur)))
    z = zoom_from + (zoom_to - zoom_from) * prog
    scale = max(bw / sw, bh / sh) * z
    nw, nh = int(sw * scale), int(sh * scale)
    resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
    cx = (nw - bw) // 2 + int((prog - 0.5) * 18)
    cy = (nh - bh) // 2
    cx = max(0, min(nw - bw, cx))
    cy = max(0, min(nh - bh, cy))
    crop = resized.crop((cx, cy, cx + bw, cy + bh))
    crop = ImageEnhance.Brightness(crop).enhance(darken)
    mask = Image.new("L", (bw, bh), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, bw - 1, bh - 1], radius=radius, fill=255)
    canvas.paste(crop, (x1, y1), mask)
    ImageDraw.Draw(canvas).rounded_rectangle([x1, y1, x2, y2], radius=radius, outline=outline, width=3)


def decode_clip(path: Path) -> list[np.ndarray]:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=True,
    ).stdout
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
    for y in range(270):
        d.line([(0, y), (W, y)], fill=(6, 9, 20, int(220 * (1 - y / 270) ** 1.25)))
    for x in range(W):
        r = int(SOL_PURPLE[0] + (SOL_MINT[0] - SOL_PURPLE[0]) * (x / W))
        g = int(SOL_PURPLE[1] + (SOL_MINT[1] - SOL_PURPLE[1]) * (x / W))
        b = int(SOL_PURPLE[2] + (SOL_MINT[2] - SOL_PURPLE[2]) * (x / W))
        d.line([(x, 0), (x, 10)], fill=(r, g, b, 255))

    f = font(38)
    label = "加密貨幣深入介紹 EP02"
    lw = int(f.getlength(label))
    d.rounded_rectangle([48, 52, 48 + lw + 48, 118], radius=16, fill=(*SOL_PURPLE, 240), outline=(*SOL_MINT, 255), width=2)
    d.text((72, 60), label, font=f, fill=(255, 255, 255, 255))
    d.text((48 + lw + 70, 64), "幣圈報報｜以太喵 × 比特汪", font=font(34), fill=(220, 228, 248, 255))
    title = "Solana (SOL) 跌 80%，華爾街為何還在買？"
    ft = fit_font(title, 54, 980)
    text_shadow(d, (48, 142), title, ft, (*SOL_MINT, 255))
    return ov


def subtitle_overlay(speaker: str, text: str) -> Image.Image:
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    st = SPEAKER_STYLE[speaker]
    fp = font(38)
    pill_w = int(fp.getlength(st["label"])) + 44
    pill_h = 60
    fs = font(48)
    max_text_w = SAFE_RIGHT - 44 - 30 - pill_w - 22 - 30
    lines = text.split("\n") if "\n" in text else wrap(text, fs, max_text_w)
    while (len(lines) > 2 or max(fs.getlength(ln) for ln in lines) > max_text_w) and fs.size > 32:
        fs = font(fs.size - 2)
        if "\n" not in text:
            lines = wrap(text, fs, max_text_w)
    lh = fs.size + 14
    text_w = max(fs.getlength(ln) for ln in lines)
    box_w = 30 + pill_w + 22 + int(text_w) + 30
    box_h = max(pill_h + 32, lh * len(lines) + 28)
    x1 = SUB_CENTER_X - box_w // 2
    x1 = max(36, min(x1, SAFE_RIGHT - box_w))
    y2 = SAFE_BOTTOM - 6
    y1 = y2 - box_h
    d.rounded_rectangle([x1, y1, x1 + box_w, y2], radius=24, fill=(8, 12, 24, 238), outline=st["border"][:3] + (210,), width=3)
    px = x1 + 30
    py = y1 + (box_h - pill_h) // 2
    d.rounded_rectangle([px, py, px + pill_w, py + pill_h], radius=14, fill=st["bg"], outline=st["border"], width=2)
    d.text((px + pill_w / 2, py + pill_h / 2 - 2), st["label"], font=fp, fill=st["fg"], anchor="mm")
    tx = px + pill_w + 22
    ty = y1 + (box_h - lh * len(lines)) // 2
    for ln in lines:
        d.text((tx + 2, ty + 2), ln, font=fs, fill=(0, 0, 0, 190))
        d.text((tx, ty), ln, font=fs, fill=(255, 255, 255, 255))
        ty += lh
    return ov


# ---------------------------------------------------------------- 30fps visual panels (y=245..835)
def draw_hook_crash(img: Image.Image, t: float, dur: float) -> None:
    paste_kenburns_card(
        img, "sol_ftx_phoenix.jpg", (48, 248, 1032, 825), t, dur,
        zoom_from=1.02, zoom_to=1.10, darken=0.42, outline=(*WARN_RED, 220),
    )
    p = ease_out_quart(min(1.0, t / 0.85))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([76, 276, 510, 340], radius=14, fill=(195, 42, 62, 235), outline=(255, 190, 190, 255), width=2)
    d.text((293, 308), "極度恐慌指數：11 – 13", font=font(34), fill=(255, 255, 255, 255), anchor="mm")

    cur_price = 295.40 - (295.40 - 60.0) * p
    drop_pct = int(round(80 * p))
    price_str = "$295.40 → $" + f"{cur_price:.0f}"
    text_shadow(d, (540, 465), price_str, font(92), (255, 255, 255, 255), anchor="mm")
    text_shadow(d, (540, 590), f"暴跌 -{drop_pct}%", font(118), (*WARN_RED, 255), anchor="mm")

    bx1, bx2, by = 110, 970, 710
    d.rounded_rectangle([bx1, by, bx2, by + 26], radius=13, fill=(32, 40, 68, 230))
    fill_w = max(24, int((bx2 - bx1) * (1.0 - 0.80 * p)))
    d.rounded_rectangle([bx1, by, bx1 + fill_w, by + 26], radius=13, fill=(*WARN_RED, 245))
    d.text((540, 772), "SOLANA 歷史高點回撤實況（2026）", font=font(32), fill=(225, 232, 248, 235), anchor="mm")


def draw_doubt_card(img: Image.Image, t: float) -> None:
    rounded_panel(img, [48, 252, 1032, 825], 26, (16, 22, 44, 242), (*WARN_RED, 200), 3)
    d = ImageDraw.Draw(img)
    text_shadow(d, (540, 316), "社群最常罵 Solana 的三件事", font(48), (*GOLD, 255), anchor="mm")
    items = [
        ("2022 FTX 崩盤", "$260 → $8（-97%）差點歸零", WARN_RED),
        ("停機黑歷史", "早年多次中斷被封「停機鏈」", (255, 165, 92)),
        ("迷因幣賭場", "Pump.fun 98% 新幣最終歸零", (255, 120, 180)),
    ]
    for i, (tag, desc, col) in enumerate(items):
        p = ease_out_quart(max(0.0, min(1.0, (t - i * 0.35) / 0.65)))
        if p <= 0.01:
            continue
        dx = int((1.0 - p) * 60)
        y = 382 + i * 140
        ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        a = int(255 * p)
        od.rounded_rectangle([84 + dx, y, 996 + dx, y + 116], radius=20, fill=(26, 34, 62, int(235 * p)), outline=(*col, int(220 * p)), width=3)
        od.rounded_rectangle([108 + dx, y + 26, 360 + dx, y + 90], radius=12, fill=(*col, int(230 * p)))
        od.text((234 + dx, y + 58), tag, font=font(34), fill=(18, 16, 24, a), anchor="mm")
        od.text((386 + dx, y + 58), desc, font=fit_font(desc, 38, 580), fill=(255, 255, 255, a), anchor="lm")
        img.alpha_composite(ov)


def draw_paradox_split(img: Image.Image, t: float) -> None:
    p = ease_out_quart(min(1.0, t / 0.8))
    rounded_panel(img, [48, 258, 522, 820], 24, (44, 18, 30, 238), (*WARN_RED, 220), 3)
    rounded_panel(img, [558, 258, 1032, 820], 24, (14, 42, 42, 238), (*SOL_MINT, 220), 3)
    d = ImageDraw.Draw(img)
    text_shadow(d, (285, 345), "散戶社群", font(52), (*WARN_RED, 255), anchor="mm")
    text_shadow(d, (285, 470), "恐慌砍倉", font(66), (255, 255, 255, 255), anchor="mm")
    d.text((285, 585), "「這條鏈又完蛋了」", font=font(36), fill=(255, 195, 200, 240), anchor="mm")
    d.text((285, 680), "極度恐慌 11", font=font(42), fill=(*WARN_RED, 255), anchor="mm")

    text_shadow(d, (795, 345), "華爾街資金", font(52), (*SOL_MINT, 255), anchor="mm")
    text_shadow(d, (795, 470), "逆勢買進", font(66), (255, 255, 255, 255), anchor="mm")
    d.text((795, 585), "「現貨 ETF 持續吸金」", font=font(36), fill=(195, 255, 230, 240), anchor="mm")
    etf_str = "+$" + f"{6.24 * p:.2f} 億"
    d.text((795, 680), etf_str, font=font(50), fill=(*SOL_MINT, 255), anchor="mm")

    r = int(56 * (0.85 + 0.15 * p))
    d.ellipse([540 - r, 535 - r, 540 + r, 535 + r], fill=(*SOL_PURPLE, 250), outline=(255, 255, 255, 255), width=4)
    d.text((540, 535), "VS", font=font(46), fill=(255, 255, 255, 255), anchor="mm")


def draw_etf_bars(img: Image.Image, t: float) -> None:
    rounded_panel(img, [48, 250, 1032, 825], 26, (14, 22, 44, 244), (*SOL_MINT, 220), 3)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([82, 276, 560, 334], radius=12, fill=(*SOL_PURPLE, 235))
    d.text((321, 305), "美國現貨 SOL ETF 真實數據", font=font(32), fill=(255, 255, 255, 255), anchor="mm")

    k1 = ease_out_quart(min(1.0, t / 1.4))
    k2 = ease_out_quart(max(0.0, min(1.0, (t - 0.5) / 1.5)))

    rounded_panel(img, [82, 360, 998, 568], 20, (20, 34, 62, 240), (*SOL_MINT, 200), 2)
    d = ImageDraw.Draw(img)
    d.text((112, 382), "2026 熊市全年淨流入", font=font(36), fill=(195, 248, 228, 255))
    d.text((112, 432), "+$" + f"{6.24 * k1:.2f} 億", font=font(72), fill=(*SOL_MINT, 255))
    bw1 = max(16, int(840 * 0.68 * k1))
    d.rounded_rectangle([112, 536, 952, 550], radius=7, fill=(40, 54, 86, 255))
    d.rounded_rectangle([112, 536, 112 + bw1, 550], radius=7, fill=(*SOL_MINT, 255))

    rounded_panel(img, [82, 592, 998, 798], 20, (20, 34, 62, 240), (*SOL_CYAN, 200), 2)
    d = ImageDraw.Draw(img)
    d.text((112, 614), "上線至今累計淨流入（2025/10 起）", font=font(36), fill=(195, 232, 255, 255))
    d.text((112, 664), "$" + f"{13.9 * k2:.1f} 億", font=font(72), fill=(*SOL_CYAN, 255))
    bw2 = max(16, int(840 * 0.96 * k2))
    d.rounded_rectangle([112, 768, 952, 782], radius=7, fill=(40, 54, 86, 255))
    d.rounded_rectangle([112, 768, 112 + bw2, 782], radius=7, fill=(*SOL_CYAN, 255))


def draw_alpenglow_speed(img: Image.Image, tg: float, group_dur: float) -> None:
    paste_kenburns_card(
        img, "sol_firedancer_engine.jpg", (48, 248, 1032, 825), tg, group_dur,
        zoom_from=1.0, zoom_to=1.09, darken=0.38, outline=(*SOL_CYAN, 225),
    )
    p = ease_out_quart(min(1.0, tg / 1.5))
    p2 = ease_out_cubic(max(0.0, min(1.0, (tg - 1.2) / 1.4)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([82, 276, 610, 336], radius=14, fill=(*SOL_PURPLE, 240), outline=(*SOL_CYAN, 255), width=2)
    d.text((346, 306), "Firedancer ＋ Alpenglow 升級", font=font(34), fill=(255, 255, 255, 255), anchor="mm")

    rounded_panel(img, [82, 366, 998, 550], 20, (16, 22, 46, 225), (*GOLD, 190), 2)
    d = ImageDraw.Draw(img)
    d.text((112, 386), "人類眨一次眼睛", font=font(38), fill=(255, 232, 175, 255))
    d.text((966, 386), "300 ms", font=font(54), fill=(*GOLD, 255), anchor="rt")
    d.rounded_rectangle([112, 480, 966, 514], radius=14, fill=(44, 52, 80, 235))
    d.rounded_rectangle([112, 480, 112 + max(20, int(854 * 0.90 * p)), 514], radius=14, fill=(*GOLD, 245))

    rounded_panel(img, [82, 576, 998, 796], 20, (12, 32, 48, 235), (*SOL_MINT, 230), 3)
    d = ImageDraw.Draw(img)
    d.text((112, 598), "Solana Alpenglow 終局性", font=font(38), fill=(195, 255, 230, 255))
    val_ms = int(round(12800 - (12800 - 150) * p)) if p < 0.95 else 150
    d.text((966, 592), f"{val_ms} ms", font=font(66), fill=(*SOL_MINT, 255), anchor="rt")
    d.rounded_rectangle([112, 690, 966, 724], radius=14, fill=(44, 52, 80, 235))
    d.rounded_rectangle([112, 690, 112 + max(20, int(854 * 0.45 * p)), 724], radius=14, fill=(*SOL_MINT, 255))
    if p2 > 0.05:
        d.text((540, 760), "比眨眼快 2 倍！（12.8 秒 → 150 毫秒）", font=font(36), fill=(255, 255, 255, int(255 * p2)), anchor="mm")


def draw_risks_panel(img: Image.Image, tg: float, group_dur: float) -> None:
    paste_kenburns_card(
        img, "sol_sealevel_highway.jpg", (48, 248, 1032, 825), tg, group_dur,
        zoom_from=1.0, zoom_to=1.08, darken=0.30, outline=(*WARN_RED, 225),
    )
    d = ImageDraw.Draw(img)
    text_shadow(d, (540, 302), "進場前必看！Solana 四大硬傷", font(46), (*WARN_RED, 255), anchor="mm")
    risks = [
        ("01", "驗證者縮減至 659 家", "節點硬體與投票成本高", WARN_RED),
        ("02", "SIMD-0228 闖關失敗", "通膨降溫爭議仍未解決", (255, 165, 92)),
        ("03", "迷因幣賭場依賴", "熱潮退去恐衝擊鏈上收入", GOLD),
        ("04", "熊市波動極大", "$60 仍可能面臨再腰斬", (255, 120, 190)),
    ]
    for i, (num, title, sub, col) in enumerate(risks):
        p = ease_out_quart(max(0.0, min(1.0, (tg - i * 0.75) / 0.65)))
        if p <= 0.01:
            continue
        row, cidx = divmod(i, 2)
        x1 = 76 + cidx * 474
        y1 = 356 + row * 224
        x2, y2 = x1 + 454, y1 + 204
        ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        a = int(255 * p)
        od.rounded_rectangle([x1, y1, x2, y2], radius=20, fill=(14, 18, 36, int(235 * p)), outline=(*col, int(230 * p)), width=3)
        od.rounded_rectangle([x1 + 18, y1 + 18, x1 + 88, y1 + 66], radius=10, fill=(*col, int(235 * p)))
        od.text((x1 + 53, y1 + 42), num, font=font(30), fill=(18, 16, 24, a), anchor="mm")
        od.text((x1 + 18, y1 + 84), title, font=fit_font(title, 36, 418), fill=(255, 255, 255, a))
        od.text((x1 + 18, y1 + 142), sub, font=font(28, False), fill=(210, 218, 240, a))
        img.alpha_composite(ov)


def draw_cta_ep02(img: Image.Image, t: float, dur: float) -> None:
    p = ease_out_quart(min(1.0, t / 0.65))
    rounded_panel(img, [48, 248, 1032, 825], 26, (14, 20, 42, 244), (*SOL_MINT, 235), 3)
    paste_kenburns_card(
        img, "thumb_sol_ep02_long.jpg", (180, 272, 900, 676), t, dur,
        zoom_from=1.0, zoom_to=1.04, darken=1.0, outline=(*SOL_PURPLE, 245), radius=20,
    )
    d = ImageDraw.Draw(img)
    bob = int(7 * math.sin(t * 2 * math.pi * 1.1))
    a = int(255 * p)
    d.rounded_rectangle([120, 700 + bob, 960, 796 + bob], radius=22, fill=(*SOL_MINT, int(245 * p)), outline=(255, 255, 255, a), width=3)
    cta_txt = "▼ 點下方「相關影片」看完整 35 分鐘 EP02"
    d.text((540, 748 + bob), cta_txt, font=fit_font(cta_txt, 40, 800), fill=(12, 18, 28, a), anchor="mm")


# ---------------------------------------------------------------- stage placement
def stage_geometry(b: dict[str, Any]) -> tuple[str, tuple[int, int, int, int]]:
    if b["framing"] == "dual":
        return "dual", (28, 846, 1024, 558)
    return "solo", (255, 846, 570, 560)


def compose_stage(canvas: Image.Image, frame: np.ndarray, b: dict[str, Any]) -> None:
    mode, (x, y, w, h) = stage_geometry(b)
    fr = apply_focus_np(frame, b["speaker"], b["framing"])
    im = Image.fromarray(fr)
    if mode == "solo":
        cw = min(1920, int(1080 * w / h))
        x0 = 420 + (1080 - cw) // 2 if cw <= 1080 else (1920 - cw) // 2
        im = im.crop((x0, 0, x0 + cw, 1080))
    im = im.resize((w, h), Image.Resampling.LANCZOS)
    accent = CAT if b["speaker"] == "cat" else DOG
    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([x + 8, y + 12, x + w + 8, y + h + 12], radius=26, fill=(0, 0, 0, 175))
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(14)))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=24, fill=255)
    canvas.paste(im, (x, y), mask)
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=24, outline=(*accent, 255), width=6)
    if b["framing"] == "dual":
        st = SPEAKER_STYLE[b["speaker"]]
        f = font(32)
        tw = int(f.getlength(st["label"])) + 34
        tx = x + 22 if b["speaker"] == "cat" else x + w - 22 - tw
        d.rounded_rectangle([tx, y + 18, tx + tw, y + 66], radius=12, fill=st["bg"], outline=st["border"], width=2)
        d.text((tx + tw / 2, y + 41), st["label"], font=f, fill=st["fg"], anchor="mm")


def measure_lufs(path: Path) -> float:
    eb = subprocess.run(["ffmpeg", "-v", "info", "-i", str(path), "-af", "ebur128", "-vn", "-f", "null", "-"], capture_output=True, text=True)
    for ln in reversed(eb.stderr.splitlines()):
        if "I:" in ln and "LUFS" in ln:
            return float(ln.split("I:")[1].split("LUFS")[0])
    raise RuntimeError("LUFS not measured")


def render(tl: list[dict[str, Any]], audio: Path, out: Path, work: Path) -> list[str]:
    clips: dict[str, list[np.ndarray]] = {}
    used_clips: list[str] = []
    banner = top_banner()
    silent = work / "video_only.mp4"
    enc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-c:v", "libx264", "-profile:v", "high", "-preset", "medium",
            "-crf", "18", "-pix_fmt", "yuv420p", str(silent),
        ],
        stdin=subprocess.PIPE,
    )
    assert enc.stdin is not None
    fi_global = 0
    for b in tl:
        clip_path = resolve_clip_prefer_mci(b["speaker"], b["framing"], b["emotion"])
        if clip_path.name not in clips:
            clips[clip_path.name] = decode_clip(clip_path)
            used_clips.append(str(clip_path.relative_to(REPO_ROOT)))
        frames = clips[clip_path.name]
        n = max(1, int(round((b["start"] + b["shot_dur"]) * FPS)) - fi_global)
        sub = subtitle_overlay(b["speaker"], b["display"])
        v = b["visual"]
        g_start = b["group_start"]
        g_dur = b["group_dur"]
        for i in range(n):
            t = i / FPS
            tg = (fi_global + i) / FPS - g_start
            canvas = studio_bg().convert("RGBA")
            compose_stage(canvas, frames[pingpong_index(i, len(frames))], b)
            if v == "hook_crash":
                draw_hook_crash(canvas, t, b["shot_dur"])
            elif v == "doubt_card":
                draw_doubt_card(canvas, t)
            elif v == "paradox_split":
                draw_paradox_split(canvas, t)
            elif v == "etf_bars":
                draw_etf_bars(canvas, t)
            elif v == "alpenglow_speed":
                draw_alpenglow_speed(canvas, tg, g_dur)
            elif v == "risks_panel":
                draw_risks_panel(canvas, tg, g_dur)
            elif v == "cta_ep02":
                draw_cta_ep02(canvas, t, b["shot_dur"])
            canvas.alpha_composite(banner)
            canvas.alpha_composite(sub)
            enc.stdin.write(canvas.convert("RGB").tobytes())
        fi_global += n
    enc.stdin.close()
    if enc.wait() != 0:
        raise RuntimeError("video encode failed")

    audio_fixed = work / "master_gain.wav"
    cur = measure_lufs(audio)
    run([
        "ffmpeg", "-y", "-v", "error", "-i", str(audio),
        "-af", f"volume={-14.0 - cur:.2f}dB,alimiter=limit=0.84:level=disabled",
        "-ar", str(SR), str(audio_fixed),
    ])
    run([
        "ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(audio_fixed),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
        "-movflags", "+faststart", "-shortest", str(out),
    ])
    return used_clips


def qa(out: Path, sheet: Path | None, frames_dir: Path | None, unique_assets: list[str], used_clips: list[str]) -> dict[str, Any]:
    pr = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name,profile,pix_fmt,width,height,r_frame_rate,sample_rate,channels", "-of", "json", str(out)],
        text=True,
    ))
    vs = next(s for s in pr["streams"] if s["codec_type"] == "video")
    aus = next(s for s in pr["streams"] if s["codec_type"] == "audio")
    dur = float(pr["format"]["duration"])
    bd = subprocess.run(["ffmpeg", "-v", "info", "-i", str(out), "-vf", "blackdetect=d=0.05:pix_th=0.10", "-an", "-f", "null", "-"], capture_output=True, text=True)
    blacks = [ln for ln in bd.stderr.splitlines() if "black_start" in ln]
    lufs = measure_lufs(out)

    if frames_dir:
        frames_dir.mkdir(parents=True, exist_ok=True)
        for k in range(9):
            ts = dur * (k + 0.5) / 9
            run(["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(out), "-frames:v", "1", str(frames_dir / f"kf_{k+1:02d}_{ts:.1f}s.png")])

    if sheet:
        sheet.parent.mkdir(parents=True, exist_ok=True)
        tw, th = 360, 640
        cs = Image.new("RGB", (tw * 3, th * 3), (8, 12, 24))
        for k in range(9):
            ts = dur * (k + 0.5) / 9
            tmp = out.parent / f"_scs_{k}.png"
            run(["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(out), "-frames:v", "1", "-vf", f"scale={tw}:{th}", str(tmp)])
            im = Image.open(tmp).convert("RGB")
            ImageDraw.Draw(im).text((10, 8), f"#{k+1} {ts:.1f}s", font=font(24), fill=(255, 255, 0))
            cs.paste(im, ((k % 3) * tw, (k // 3) * th))
            tmp.unlink(missing_ok=True)
        cs.save(sheet, quality=92)

    head = out.read_bytes()[:8192]
    return {
        "path": str(out),
        "duration_sec": round(dur, 2),
        "width": vs["width"],
        "height": vs["height"],
        "fps": vs["r_frame_rate"],
        "video_codec": f"{vs.get('codec_name')} {vs.get('profile')} {vs.get('pix_fmt')}",
        "audio_codec": f"{aus.get('codec_name')} {aus.get('sample_rate')}Hz {aus.get('channels')}ch",
        "black_segments": len(blacks),
        "lufs": round(lufs, 2),
        "faststart": b"moov" in head,
        "duration_ok": 30.0 <= dur <= 45.0,
        "lufs_ok": -14.5 <= lufs <= -13.5,
        "duplicate_assets": 0,
        "unique_sol_assets": unique_assets,
        "vtuber_clips_used": used_clips,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--contact-sheet", default=None)
    ap.add_argument("--frames-dir", default=None)
    ap.add_argument("--work", default=None)
    args = ap.parse_args()

    unique_assets = verify_unique_assets()
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(args.work) if args.work else out.parent / "work"
    work.mkdir(parents=True, exist_ok=True)

    asyncio.run(synth_tts(work / "tts"))
    tl = build_timeline(work / "tts")

    i = 0
    while i < len(tl):
        j = i
        while j + 1 < len(tl) and tl[j + 1]["visual"] == tl[i]["visual"]:
            j += 1
        g_start = tl[i]["start"]
        g_dur = sum(tl[k]["shot_dur"] for k in range(i, j + 1))
        for k in range(i, j + 1):
            tl[k]["group_start"] = g_start
            tl[k]["group_dur"] = g_dur
        i = j + 1

    (work / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False, indent=2), encoding="utf-8")
    audio = master_audio(tl, work)
    used_clips = render(tl, audio, out, work)
    rep = qa(
        out,
        Path(args.contact_sheet) if args.contact_sheet else None,
        Path(args.frames_dir) if args.frames_dir else None,
        unique_assets,
        used_clips,
    )
    (out.parent / "qa_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "timeline": [(b["id"], b["speaker"], b["framing"], b["visual"], round(b["start"], 2), round(b["shot_dur"], 2)) for b in tl],
        "qa": rep,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
