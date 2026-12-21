"""Modular, parallel 1080p30 builder for 【加密貨幣深入介紹 EP02】Solana (SOL) 30-40 min full episode.

Built on the proven ETH EP01 30fps VTuber + mixed-media architecture with:
- Brain Bro human-resonant storytelling (10 rules + 6-item pre-script self-check)
- Speaker-bound 30fps AI VTuber clips (Left = 以太喵, Right = 比特汪)
- Strict zero-duplicate B-roll / photo enforcement across the entire episode
- Silky 30fps continuous eased animated charts (sol_cycle, sol_etf_flows, sol_timeline, bars, comparison, allocation, checklist)
- Dual-track Arabic-numeral subtitles + Mandarin TTS narration
- Clean outro.mp3 placement + -14.0 +/- 0.5 LUFS mastering + full automated QA
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import re as _re
import subprocess
import sys
import time
import wave
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from video_engine_v2.speaker_vtuber import (
    apply_focus_np,
    build_header_overlay,
    resolve_vtuber_clip,
)
from video_engine_v2.subtitle_bar import (
    SPEAKER_STYLE,
    blend_overlay_np,
    precompute_overlay_blend,
)
from video_engine_v2.sol_visuals import (
    render_allocation_chart_frame,
    render_bars_chart_frame,
    render_broll_kenburns_frame,
    render_checklist_chart_frame,
    render_comparison_chart_frame,
    render_sol_chapter_divider_frame,
    render_sol_cycle_chart_frame,
    render_sol_etf_flows_frame,
    render_sol_quote_card_frame,
    render_sol_timeline_frame,
)

W, H, FPS, SR = 1920, 1080, 30, 48000
ASSETS_ROOT = REPO_ROOT / "assets"
SCRIPT_PATH = REPO_ROOT / "video_engine_v2" / "sol_ep02_long_script.json"
OUTRO_MP3 = REPO_ROOT / "outro.mp3"
OUTRO_IMG = ASSETS_ROOT / "branding" / "short_outro_frame.png"

VOICES = {  # uniform pitch/rate (channel rule, adapted 2026-12-21)
    "cat": ("zh-TW-HsiaoChenNeural", "+0%", "+0Hz"),
    "dog": ("zh-TW-YunJheNeural", "+0%", "+0Hz"),
}


def find_fonts() -> tuple[str, str]:
    bold_candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    ]
    reg_candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    ]
    fb = next((p for p in bold_candidates if Path(p).exists()), None)
    fr = next((p for p in reg_candidates if Path(p).exists()), None)
    if not fb:
        out = subprocess.check_output(["fc-list", ":lang=zh-tw", "file"], text=True)
        files = [ln.split(":")[0].strip() for ln in out.splitlines() if ln.strip()]
        fb = next((f for f in files if "Bold" in f), files[0])
        fr = next((f for f in files if "Regular" in f), fb)
    return fb, fr or fb


FONT_BOLD, FONT_REG = find_fonts()


def resolve_asset_path(rel_path: str) -> Path:
    p = ASSETS_ROOT / rel_path
    if p.exists():
        return p
    p2 = ASSETS_ROOT / "sol_ep02_long" / rel_path
    if p2.exists():
        return p2
    raise FileNotFoundError(f"Missing asset: {rel_path} (checked {p} and {p2})")


def validate_unique_assets(beats: list[dict[str, Any]]) -> dict[str, int]:
    """Enforce zero duplicate B-roll videos or photos across the entire episode."""
    seen_videos: dict[str, str] = {}
    seen_images: dict[str, str] = {}
    dups: list[str] = []
    for b in beats:
        st = b["shot_type"]
        if st == "broll_video":
            p = str(resolve_asset_path(b["video"]).resolve())
            if p in seen_videos:
                dups.append(f"DUPLICATE VIDEO {b['video']} in {seen_videos[p]} and {b['id']}")
            seen_videos[p] = b["id"]
        elif st == "broll_photo":
            p = str(resolve_asset_path(b["image"]).resolve())
            if p in seen_images:
                dups.append(f"DUPLICATE IMAGE {b['image']} in {seen_images[p]} and {b['id']}")
            seen_images[p] = b["id"]
    if dups:
        raise RuntimeError("Asset uniqueness check failed:\n" + "\n".join(dups))
    return {"unique_videos": len(seen_videos), "unique_images": len(seen_images), "duplicates": 0}


def trim_silence(wav_path: Path, thresh: float = 0.012, pad_ms: int = 32) -> float:
    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    win = max(1, int(sr * 0.01))
    rms = np.sqrt(np.convolve(arr * arr, np.ones(win) / win, mode="same"))
    idx = np.where(rms > thresh)[0]
    if len(idx) > 0:
        pad = int(sr * pad_ms / 1000.0)
        s = max(0, int(idx[0]) - pad)
        e = min(len(arr), int(idx[-1]) + pad)
        arr = arr[s:e]
    out = (np.clip(arr, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(out.tobytes())
    return len(out) / sr


async def _synth_one(sem: asyncio.Semaphore, b: dict[str, Any], tts_dir: Path) -> dict[str, Any]:
    mp3 = tts_dir / f"{b['id']}.mp3"
    wav = tts_dir / f"{b['id']}.wav"
    voice, rate, pitch = VOICES[b["speaker"]]
    if not wav.exists():
        async with sem:
            last_err = None
            for attempt in range(8):
                try:
                    comm = edge_tts.Communicate(b["tts_text"], voice, rate=rate, pitch=pitch)
                    await comm.save(str(mp3))
                    await asyncio.sleep(0.20)
                    break
                except Exception as e:
                    last_err = e
                    await asyncio.sleep(1.5 * (attempt + 1))
            else:
                raise RuntimeError(f"TTS failed for {b['id']}: {last_err}")
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-ar", str(SR), "-ac", "1", str(wav)],
            check=True,
        )
        dur = trim_silence(wav)
    else:
        with wave.open(str(wav), "rb") as w:
            dur = w.getnframes() / w.getframerate()
    return {**b, "wav": str(wav), "tts_dur": dur}


async def synth_all_tts(beats: list[dict[str, Any]], tts_dir: Path) -> list[dict[str, Any]]:
    tts_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(4)
    results = await asyncio.gather(*[_synth_one(sem, b, tts_dir) for b in beats])
    out: list[dict[str, Any]] = []
    cur = 0.0
    for i, r in enumerate(results):
        gap = 0.34 if r["shot_type"] == "chapter_divider" else (0.20 if i + 1 < len(results) and results[i + 1]["speaker"] != r["speaker"] else 0.14)
        shot_dur = max(2.2, r["tts_dur"] + gap)
        out.append({**r, "start": cur, "shot_dur": shot_dur})
        cur += shot_dur
    return out


def probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        text=True,
    ).strip()
    return float(out)


def master_audio(timeline: list[dict[str, Any]], work_dir: Path, outro_dur: float) -> Path:
    spoken_dur = sum(b["shot_dur"] for b in timeline)
    total_dur = spoken_dur + outro_dur
    total_n = int(round(total_dur * SR))
    spoken_n = int(round(spoken_dur * SR))
    voice_buf = np.zeros(total_n, dtype=np.float32)

    cur = 0
    for b in timeline:
        with wave.open(b["wav"], "rb") as w:
            arr = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        n_shot = int(round(b["shot_dur"] * SR))
        i0 = cur + int(0.06 * SR)
        i1 = min(spoken_n, i0 + len(arr))
        voice_buf[i0:i1] += arr[: i1 - i0]
        cur += n_shot

    # Gentle warm podcast BGM pad under spoken section only
    chords = [(220.0, 261.63, 329.63), (174.61, 220.0, 261.63), (196.0, 246.94, 293.66), (164.81, 196.0, 246.94)]
    step = int(4.0 * SR)
    for ci, i0 in enumerate(range(0, spoken_n, step)):
        i1 = min(spoken_n, i0 + step)
        seg_t = np.arange(i0, i1, dtype=np.float32) / SR
        env = np.minimum(1.0, (seg_t - seg_t[0]) / 0.45) * np.minimum(1.0, (seg_t[-1] - seg_t) / 0.45 + 0.05)
        pad = sum(np.sin(2.0 * math.pi * f * seg_t) for f in chords[ci % len(chords)]) / 3.0
        v_seg = np.abs(voice_buf[i0:i1])
        duck = np.where(v_seg > 0.015, 0.28, 0.80)
        voice_buf[i0:i1] = np.clip(voice_buf[i0:i1] + pad * env * 0.024 * duck, -0.98, 0.98)

    # Cleanly place outro.mp3 right after the final spoken line
    if outro_dur > 0.1 and OUTRO_MP3.exists():
        outro_wav = work_dir / "outro_48k.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(OUTRO_MP3), "-ar", str(SR), "-ac", "1", str(outro_wav)],
            check=True,
        )
        with wave.open(str(outro_wav), "rb") as w:
            o_arr = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        o_len = min(len(o_arr), total_n - spoken_n)
        voice_buf[spoken_n : spoken_n + o_len] = np.clip(o_arr[:o_len] * 0.82, -0.98, 0.98)

    raw_wav = work_dir / "master_raw.wav"
    with wave.open(str(raw_wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((voice_buf * 32767.0).astype(np.int16).tobytes())

    norm_wav = work_dir / "master_norm.wav"
    meas = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(raw_wav), "-af", "loudnorm=I=-14.0:TP=-1.5:LRA=9.0:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    jm = meas.stderr[meas.stderr.rfind("{"):meas.stderr.rfind("}") + 1]
    st = json.loads(jm)
    af = (
        f"loudnorm=I=-14.0:TP=-1.5:LRA=9.0:"
        f"measured_I={st['input_i']}:measured_LRA={st['input_lra']}:"
        f"measured_TP={st['input_tp']}:measured_thresh={st['input_thresh']}:"
        f"offset={st['target_offset']}:linear=true"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(raw_wav), "-af", af, "-ar", str(SR), "-ac", "2", str(norm_wav)],
        check=True,
    )
    return norm_wav


_LATIN = r"[A-Za-z0-9$@#%&+\-]+(?:[.,:/][A-Za-z0-9]+)*%?"
_TOKEN_RE = _re.compile(_LATIN + r"(?: " + _LATIN + r")*|\s+|.", _re.S)
_NO_LINE_START = set("，。！？、；：）」』】》,.!?;:%")
_CLAUSE_END = set("，。！？；：、,!?;:")
SUB_MAX_LINES = 2


def _tokenize_sub(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


def _clause_break_index(cur: str) -> int | None:
    body = cur.rstrip()
    for i in range(len(body) - 2, 0, -1):
        if body[i] in _CLAUSE_END:
            return i + 1
    return None


def wrap_full_subtitle(text: str, font: Any, max_width: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for tok in _tokenize_sub(text):
        cand = cur + tok
        if font.getlength(cand.strip()) <= max_width or not cur.strip():
            cur = cand
            continue
        back = _clause_break_index(cur)
        if back is not None and font.getlength(cur[:back].strip()) >= 0.5 * max_width:
            lines.append(cur[:back].strip())
            cur = cur[back:].lstrip() + tok
            continue
        if tok in _NO_LINE_START and len(cur) > 1:
            prev = _tokenize_sub(cur.rstrip())
            if len(prev) > 1:
                lines.append("".join(prev[:-1]).strip())
                cur = prev[-1] + tok
                continue
        lines.append(cur.strip())
        cur = "" if tok.isspace() else tok
    if cur.strip():
        lines.append(cur.strip())
    return lines


def build_subtitle_pages(text: str, font: Any, max_width: int) -> list[list[str]]:
    lines = wrap_full_subtitle(text, font, max_width)
    if len(lines) <= SUB_MAX_LINES:
        return [lines]
    n_pages = math.ceil(len(lines) / SUB_MAX_LINES)
    base, extra = divmod(len(lines), n_pages)
    pages: list[list[str]] = []
    i = 0
    for k in range(n_pages):
        n = base + (1 if k < extra else 0)
        pages.append(lines[i : i + n])
        i += n
    return pages


def build_paged_subtitle_overlay(
    w: int, h: int, speaker: str, lines: list[str], font_bold_path: str
) -> Image.Image:
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    st = SPEAKER_STYLE[speaker]  # type: ignore[index]
    f_pill = ImageFont.truetype(font_bold_path, 28)
    f_sub = ImageFont.truetype(font_bold_path, 38)

    pill_text = st["label"]
    p_bb = d.textbbox((0, 0), pill_text, font=f_pill)
    pill_w = (p_bb[2] - p_bb[0]) + 40
    pill_h = 48

    line_heights = [d.textbbox((0, 0), ln, font=f_sub)[3] - d.textbbox((0, 0), ln, font=f_sub)[1] for ln in lines]
    line_widths = [int(f_sub.getlength(ln)) for ln in lines]
    text_block_w = max(line_widths) if line_widths else 0
    text_block_h = sum(line_heights) + 10 * max(0, len(lines) - 1)

    pad_x, pad_y, gap = 28, 18, 22
    box_w = min(w - 110, pad_x * 2 + pill_w + gap + text_block_w)
    box_h = max(pill_h + 24, text_block_h + pad_y * 2)

    bx1 = (w - box_w) // 2
    by2 = h - 34
    by1 = by2 - box_h
    bx2 = bx1 + box_w

    d.rounded_rectangle([bx1, by1, bx2, by2], radius=18, fill=(10, 14, 26, 224), outline=(*st["pill_bg"][:3], 175), width=2)
    px1 = bx1 + pad_x
    py1 = by1 + (box_h - pill_h) // 2
    d.rounded_rectangle([px1, py1, px1 + pill_w, py1 + pill_h], radius=12, fill=st["pill_bg"], outline=st["pill_border"], width=2)
    d.text((px1 + 20, py1 + 7), pill_text, font=f_pill, fill=st["pill_fg"])

    tx = px1 + pill_w + gap
    ty = by1 + (box_h - text_block_h) // 2 - 4
    for ln, lh in zip(lines, line_heights):
        d.text((tx + 2, ty + 2), ln, font=f_sub, fill=(0, 0, 0, 180))
        d.text((tx, ty), ln, font=f_sub, fill=(255, 255, 255, 255))
        ty += lh + 10
    return overlay


def subtitle_page_schedule(pages: list[list[str]], n_frames: int) -> list[int]:
    weights = [max(1, sum(len(ln) for ln in pg)) for pg in pages]
    total = sum(weights)
    starts = [0]
    acc = 0
    for wgt in weights[:-1]:
        acc += wgt
        starts.append(int(round(n_frames * acc / total)))
    return starts


def _page_for_frame(fi: int, starts: list[int]) -> int:
    idx = 0
    for k, st in enumerate(starts):
        if fi >= st:
            idx = k
    return idx


def _stream_video_clip(
    clip_path: Path, n_frames: int, speaker: str, framing: str | None,
    overlays: list[tuple[np.ndarray, np.ndarray]], page_starts: list[int], enc_stdin: Any,
) -> None:
    dec = subprocess.Popen(
        [
            "ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", str(clip_path),
            "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS}",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ],
        stdout=subprocess.PIPE,
    )
    assert dec.stdout is not None
    frame_bytes = W * H * 3
    try:
        for fi in range(n_frames):
            raw = dec.stdout.read(frame_bytes)
            if len(raw) < frame_bytes:
                break
            arr = np.frombuffer(raw, dtype=np.uint8).reshape((H, W, 3))
            if framing in ("solo", "dual"):
                arr = apply_focus_np(arr, speaker, framing)  # type: ignore[arg-type]
            fg_pre, inv_a = overlays[_page_for_frame(fi, page_starts)]
            out = blend_overlay_np(arr, fg_pre, inv_a)
            enc_stdin.write(out.tobytes())
    finally:
        dec.stdout.close()
        dec.terminate()
        dec.wait()


def render_single_beat(args: tuple[dict[str, Any], str]) -> str:
    b, shots_dir_str = args
    shots_dir = Path(shots_dir_str)
    shot_mp4 = shots_dir / f"{b['id']}.mp4"
    if shot_mp4.exists() and shot_mp4.stat().st_size > 10000:
        return str(shot_mp4)

    dur = float(b["shot_dur"])
    n_frames = max(1, int(round(dur * FPS)))
    st = b["shot_type"]
    framing = "solo" if st == "vtuber_solo" else ("dual" if st == "vtuber_dual" else None)

    hdr_ov = build_header_overlay(
        W, H, b["kicker"], b["headline"], FONT_BOLD,
        speaker=b["speaker"], framing=framing, right_badge=b.get("right_badge"),
    )
    f_sub = ImageFont.truetype(FONT_BOLD, 38)
    pages = build_subtitle_pages(b["display_sub"], f_sub, W - 340)
    shown = "".join("".join(pg) for pg in pages).replace(" ", "")
    if shown != b["display_sub"].replace(" ", ""):
        raise RuntimeError(f"Subtitle paging dropped text on {b['id']}")
    overlays = []
    for pg in pages:
        sub_ov = build_paged_subtitle_overlay(W, H, b["speaker"], pg, FONT_BOLD)
        overlays.append(precompute_overlay_blend(Image.alpha_composite(hdr_ov, sub_ov)))
    page_starts = subtitle_page_schedule(pages, n_frames)

    enc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            str(shot_mp4),
        ],
        stdin=subprocess.PIPE,
    )
    assert enc.stdin is not None

    if st in ("vtuber_solo", "vtuber_dual"):
        assert framing is not None
        clip_path = resolve_vtuber_clip(b["speaker"], framing, b["emotion"])
        _stream_video_clip(clip_path, n_frames, b["speaker"], framing, overlays, page_starts, enc.stdin)
    elif st == "broll_video":
        clip_path = resolve_asset_path(b["video"])
        _stream_video_clip(clip_path, n_frames, b["speaker"], None, overlays, page_starts, enc.stdin)
    else:
        bg_img = Image.open(resolve_asset_path(b["image"])).convert("RGB") if st == "broll_photo" else None
        spec = b.get("spec", {})
        chart_kind = b.get("chart_kind", "")

        for fi in range(n_frames):
            t = fi / FPS
            if st == "chapter_divider":
                im = render_sol_chapter_divider_frame(t, dur, FONT_BOLD, FONT_REG, spec).convert("RGB")
            elif st == "quote_card":
                im = render_sol_quote_card_frame(t, dur, FONT_BOLD, FONT_REG, spec).convert("RGB")
            elif st == "broll_photo":
                assert bg_img is not None
                im = render_broll_kenburns_frame(t, dur, bg_img, zoom_in=b.get("zoom_in", True))
            elif st == "chart_anim":
                if chart_kind == "sol_cycle":
                    im = render_sol_cycle_chart_frame(t, dur, FONT_BOLD, FONT_REG, spec).convert("RGB")
                elif chart_kind == "sol_etf_flows":
                    im = render_sol_etf_flows_frame(t, dur, FONT_BOLD, FONT_REG, spec).convert("RGB")
                elif chart_kind == "sol_timeline":
                    im = render_sol_timeline_frame(t, dur, FONT_BOLD, FONT_REG, spec).convert("RGB")
                elif chart_kind == "comparison":
                    im = render_comparison_chart_frame(t, dur, FONT_BOLD, FONT_REG, spec).convert("RGB")
                elif chart_kind == "bars":
                    im = render_bars_chart_frame(t, dur, FONT_BOLD, FONT_REG, spec).convert("RGB")
                elif chart_kind == "allocation":
                    im = render_allocation_chart_frame(t, dur, FONT_BOLD, FONT_REG, spec).convert("RGB")
                elif chart_kind == "checklist":
                    im = render_checklist_chart_frame(t, dur, FONT_BOLD, FONT_REG, spec).convert("RGB")
                else:
                    raise ValueError(f"Unknown chart_kind: {chart_kind}")
            else:
                raise ValueError(f"Unknown shot_type: {st}")
            fg_pre, inv_a = overlays[_page_for_frame(fi, page_starts)]
            out = blend_overlay_np(np.asarray(im, dtype=np.uint8), fg_pre, inv_a)
            enc.stdin.write(out.tobytes())

    enc.stdin.close()
    rc = enc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed on {b['id']} rc={rc}")
    return str(shot_mp4)


def render_outro_shot(outro_dur: float, shots_dir: Path) -> str:
    shot_mp4 = shots_dir / "z_outro.mp4"
    if shot_mp4.exists() and shot_mp4.stat().st_size > 10000:
        return str(shot_mp4)
    n_frames = max(1, int(round(outro_dur * FPS)))
    base = Image.open(ASSETS_ROOT / "sol_ep02_long" / "sol_thumb_bg.jpg").convert("RGB").resize((W, H), Image.Resampling.LANCZOS)
    d = ImageDraw.Draw(base, "RGBA")
    d.rectangle([0, 0, W, H], fill=(8, 12, 24, 150))
    f_big = ImageFont.truetype(FONT_BOLD, 64)
    f_sub = ImageFont.truetype(FONT_BOLD, 36)
    t1 = "感謝收看｜幣圈報報 以太喵 × 比特汪"
    t2 = "訂閱開啟小鈴鐺・下集深度解析我們不見不散！"
    w1 = int(f_big.getlength(t1))
    w2 = int(f_sub.getlength(t2))
    d.rounded_rectangle([(W - max(w1, w2)) // 2 - 60, 385, (W + max(w1, w2)) // 2 + 60, 620], radius=26, fill=(14, 20, 42, 232), outline=(20, 241, 149, 235), width=3)
    d.text(((W - w1) // 2, 430), t1, font=f_big, fill=(255, 255, 255, 255))
    d.text(((W - w2) // 2, 530), t2, font=f_sub, fill=(20, 241, 149, 255))

    enc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            str(shot_mp4),
        ],
        stdin=subprocess.PIPE,
    )
    assert enc.stdin is not None
    raw_bytes = np.asarray(base, dtype=np.uint8).tobytes()
    for _ in range(n_frames):
        enc.stdin.write(raw_bytes)
    enc.stdin.close()
    rc = enc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed on outro rc={rc}")
    return str(shot_mp4)


def fmt_ts(sec: float) -> str:
    s = int(round(sec))
    return f"{s // 60:02d}:{s % 60:02d}"


def run_qa_and_metadata(out_mp4: Path, timeline: list[dict[str, Any]], out_dir: Path, asset_audit: dict[str, int]) -> dict[str, Any]:
    probe = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height,r_frame_rate,codec_type", "-of", "json", str(out_mp4)],
            text=True,
        )
    )
    dur = float(probe["format"]["duration"])
    v_stream = next(s for s in probe["streams"] if s["codec_type"] == "video")

    bd = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(out_mp4), "-vf", "blackdetect=d=0.1:pix_th=0.10", "-an", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    black_hits = [ln for ln in bd.stderr.splitlines() if "black_start:" in ln]

    eb = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(out_mp4), "-af", "ebur128", "-vn", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    lufs = None
    for ln in reversed(eb.stderr.splitlines()):
        if "I:" in ln and "LUFS" in ln:
            try:
                lufs = float(ln.split("I:")[1].split("LUFS")[0].strip())
                break
            except Exception:
                pass

    chapters = []
    for b in timeline:
        if "chapter_start" in b:
            chapters.append(f"{fmt_ts(b['start'])} {b['chapter_start']}")

    meta = {
        "title": "【加密貨幣深入介紹 EP02】Solana (SOL) 35分鐘全解析：從 FTX $8 死裡逃生、Alpenglow 150ms 終局性到 2026 熊市華爾街 ETF 逆勢吸金 $6.24 億！",
        "chapters": chapters,
        "tags": [
            "Solana", "SOL", "加密貨幣深入介紹", "幣圈報報", "以太喵", "比特汪",
            "Proof of History", "Sealevel", "Firedancer", "Alpenglow",
            "Solana ETF", "SIMD-96", "SIMD-0228", "DePIN", "RWA", "公鏈解析", "2026幣圈"
        ],
    }
    (out_dir / "youtube_metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    report = {
        "video": str(out_mp4),
        "duration_sec": round(dur, 2),
        "duration_mmss": fmt_ts(dur),
        "in_30_40_min_range": 1800.0 <= dur <= 2400.0,
        "width": v_stream["width"],
        "height": v_stream["height"],
        "fps": v_stream["r_frame_rate"],
        "lufs": lufs,
        "lufs_ok": lufs is not None and abs(lufs - (-14.0)) <= 0.5,
        "black_frames": len(black_hits),
        "asset_audit": asset_audit,
        "chapters_count": len(chapters),
    }
    (out_dir / "qa_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, default=REPO_ROOT / "out_sol_ep02_long")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit-beats", type=int, default=0)
    ap.add_argument("--tts-only", action="store_true")
    args = ap.parse_args()

    t0 = time.time()
    data = json.loads(SCRIPT_PATH.read_text(encoding="utf-8"))
    beats = data["beats"]
    if args.limit_beats > 0:
        beats = beats[: args.limit_beats]

    asset_audit = validate_unique_assets(beats)
    print(f"[ASSETS VERIFIED] {asset_audit}", flush=True)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = args.out_dir / "work"
    tts_dir = work_dir / "tts"
    shots_dir = work_dir / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    timeline = asyncio.run(synth_all_tts(beats, tts_dir))
    spoken_dur = sum(b["shot_dur"] for b in timeline)
    outro_dur = probe_duration(OUTRO_MP3) if OUTRO_MP3.exists() and args.limit_beats == 0 else 0.0
    total_dur = spoken_dur + outro_dur
    print(f"[TTS DONE] {len(timeline)} beats, spoken={spoken_dur:.1f}s + outro={outro_dur:.1f}s = {total_dur:.1f}s ({fmt_ts(total_dur)}) in {time.time()-t0:.1f}s", flush=True)
    (work_dir / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.tts_only:
        return

    master_wav = master_audio(timeline, work_dir, outro_dur)
    print(f"[AUDIO MASTERED] {master_wav} in {time.time()-t0:.1f}s", flush=True)

    t1 = time.time()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        shot_paths = list(pool.map(render_single_beat, [(b, str(shots_dir)) for b in timeline]))
    if outro_dur > 0.1:
        shot_paths.append(render_outro_shot(outro_dur, shots_dir))
    print(f"[VIDEO SHOTS DONE] {len(shot_paths)} shots rendered in {time.time()-t1:.1f}s", flush=True)

    concat_txt = work_dir / "concat.txt"
    concat_txt.write_text("\n".join(f"file '{Path(p).resolve()}'" for p in shot_paths) + "\n", encoding="utf-8")

    out_mp4 = args.out_dir / "sol_ep02_deep_dive_35min.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-i", str(master_wav),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", "-shortest",
            str(out_mp4),
        ],
        check=True,
    )
    print(f"[MUXED FINAL] {out_mp4} in {time.time()-t0:.1f}s", flush=True)

    report = run_qa_and_metadata(out_mp4, timeline, args.out_dir, asset_audit)
    print("[QA REPORT]", json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    if args.limit_beats == 0:
        if not report["in_30_40_min_range"]:
            raise SystemExit(f"Duration {report['duration_sec']}s is outside required 30-40 min (1800-2400s) range!")
        if report["black_frames"] != 0:
            raise SystemExit(f"Detected {report['black_frames']} black frames!")
        if not report["lufs_ok"]:
            raise SystemExit(f"Loudness {report['lufs']} LUFS is outside -14.0 +/- 0.5 LUFS!")


if __name__ == "__main__":
    main()
