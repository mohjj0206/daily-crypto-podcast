"""Modular, parallel 1080p30 builder for 【加密貨幣深入介紹 EP01】以太幣 (ETH) 30-40 min full episode.

Designed to run compute-efficiently on GitHub Actions (ubuntu-latest, 4 vCPUs)
using 100% reused speaker-bound VTuber clips & ETH 3D/photo assets (zero AI generation).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import subprocess
import sys
import time
import wave
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import edge_tts
import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from video_engine_v2.speaker_vtuber import (
    apply_focus_np,
    build_header_overlay,
    resolve_vtuber_clip,
)
from video_engine_v2.subtitle_bar import (
    blend_overlay_np,
    build_subtitle_overlay,
    precompute_overlay_blend,
)
from video_engine_v2.eth_visuals import (
    render_allocation_chart_frame,
    render_bars_chart_frame,
    render_broll_kenburns_frame,
    render_checklist_chart_frame,
    render_comparison_chart_frame,
    render_eth_chapter_divider_frame,
    render_eth_cycle_chart_frame,
    render_eth_quote_card_frame,
    render_eth_timeline_frame,
)

W, H, FPS, SR = 1920, 1080, 30, 48000
ASSETS_DIR = REPO_ROOT / "assets" / "eth_ep01_long"
SCRIPT_PATH = REPO_ROOT / "video_engine_v2" / "eth_ep01_long_script.json"

VOICES = {
    "cat": ("zh-TW-HsiaoChenNeural", "+0%"),
    "dog": ("zh-TW-YunJheNeural", "+0%"),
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
    voice, rate = VOICES[b["speaker"]]
    if not wav.exists():
        async with sem:
            last_err = None
            for attempt in range(8):
                try:
                    comm = edge_tts.Communicate(b["tts_text"], voice, rate=rate)
                    await comm.save(str(mp3))
                    await asyncio.sleep(0.25)
                    break
                except Exception as e:
                    last_err = e
                    wait_s = min(30.0, 2.0 * (1.6 ** attempt))
                    print(f"[TTS retry {attempt+1}/8] {b['id']}: {type(e).__name__} (wait {wait_s:.1f}s)", flush=True)
                    await asyncio.sleep(wait_s)
            else:
                raise RuntimeError(f"TTS failed on {b['id']}: {last_err}")
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-ar", str(SR), "-ac", "1", str(wav)],
                check=True,
            )
            dur = trim_silence(wav)
    else:
        with wave.open(str(wav), "rb") as w:
            dur = w.getnframes() / w.getframerate()
    gap = float(b.get("gap", 0.24))
    return {**b, "wav": str(wav), "voice_dur": dur, "shot_dur": dur + gap}


async def synth_all_tts(beats: list[dict[str, Any]], tts_dir: Path) -> list[dict[str, Any]]:
    tts_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(2)
    return list(await asyncio.gather(*(_synth_one(sem, b, tts_dir) for b in beats)))


def master_audio(timeline: list[dict[str, Any]], work_dir: Path) -> Path:
    total_sec = sum(b["shot_dur"] for b in timeline)
    total_n = int(round(total_sec * SR))
    voice_buf = np.zeros(total_n, dtype=np.float32)

    cur = 0
    for b in timeline:
        with wave.open(b["wav"], "rb") as w:
            arr = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        n_shot = int(round(b["shot_dur"] * SR))
        i0 = cur + int(0.06 * SR)
        i1 = min(total_n, i0 + len(arr))
        voice_buf[i0:i1] += arr[: i1 - i0]
        cur += n_shot

    # Gentle warm podcast BGM pad (ultra low RAM)
    chords = [(220.0, 261.63, 329.63), (174.61, 220.0, 261.63), (196.0, 246.94, 293.66), (164.81, 196.0, 246.94)]
    step = int(4.0 * SR)
    for ci, i0 in enumerate(range(0, total_n, step)):
        i1 = min(total_n, i0 + step)
        seg_t = np.arange(i0, i1, dtype=np.float32) / SR
        env = np.minimum(1.0, (seg_t - seg_t[0]) / 0.45) * np.minimum(1.0, (seg_t[-1] - seg_t) / 0.45 + 0.05)
        pad = sum(np.sin(2.0 * math.pi * f * seg_t) for f in chords[ci % len(chords)]) / 3.0
        v_seg = np.abs(voice_buf[i0:i1])
        duck = np.where(v_seg > 0.015, 0.30, 0.85)
        voice_buf[i0:i1] = np.clip(voice_buf[i0:i1] + pad * env * 0.026 * duck, -0.98, 0.98)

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



# ---------------------------------------------------------------------------
# Full-text paged subtitles.
# The shared wrap_subtitle_lines() keeps at most 2 lines and silently drops the
# rest (lines[:2]); ETH EP01 beats carry long display_sub lines, so 86/101 beats
# lost their ending. These helpers wrap the WHOLE text (never breaking a Latin
# word or number) and split it into sequential 2-line pages shown in turn.
# ---------------------------------------------------------------------------
import re as _re

_LATIN = r"[A-Za-z0-9$@#%&+\-]+(?:[.,:/][A-Za-z0-9]+)*%?"
_TOKEN_RE = _re.compile(_LATIN + r"(?: " + _LATIN + r")*|\s+|.", _re.S)
_NO_LINE_START = set("，。！？、；：）」』】》,.!?;:%")
_CLAUSE_END = set("，。！？；：、,!?;:")
SUB_MAX_LINES = 2


def _tokenize_sub(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


def _clause_break_index(cur: str) -> int | None:
    """Index just after the last clause punctuation in cur (not at the very end), else None."""
    body = cur.rstrip()
    for i in range(len(body) - 2, 0, -1):
        if body[i] in _CLAUSE_END:
            # don't break inside quotes right after opening; fine otherwise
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
            # pull the previous token down with the punctuation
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
    # balance line counts across pages (e.g. 3 lines -> 2 + 1, 5 -> 2+2+1)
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
    """Same visual style as subtitle_bar.build_subtitle_overlay, but draws the given lines verbatim."""
    from PIL import ImageDraw, ImageFont
    from video_engine_v2.subtitle_bar import SPEAKER_STYLE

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
    """Frame index at which each page starts; pages share time by character weight."""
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
    from PIL import ImageFont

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
        clip_path = ASSETS_DIR / b["video"]
        if not clip_path.exists():
            raise FileNotFoundError(f"Missing 3D ETH B-roll: {clip_path}")
        _stream_video_clip(clip_path, n_frames, b["speaker"], None, overlays, page_starts, enc.stdin)
    else:
        bg_img = Image.open(ASSETS_DIR / b["image"]).convert("RGB") if st == "broll_photo" else None
        spec = b.get("spec", {})
        chart_kind = b.get("chart_kind", "")

        for fi in range(n_frames):
            t = fi / FPS
            if st == "chapter_divider":
                im = render_eth_chapter_divider_frame(t, dur, FONT_BOLD, FONT_REG, spec).convert("RGB")
            elif st == "quote_card":
                im = render_eth_quote_card_frame(t, dur, FONT_BOLD, FONT_REG, spec).convert("RGB")
            elif st == "broll_photo":
                assert bg_img is not None
                im = render_broll_kenburns_frame(t, dur, bg_img, zoom_in=b.get("zoom_in", True))
            elif st == "chart_anim":
                if chart_kind == "eth_cycle":
                    im = render_eth_cycle_chart_frame(t, dur, FONT_BOLD, FONT_REG, spec).convert("RGB")
                elif chart_kind == "eth_timeline":
                    im = render_eth_timeline_frame(t, dur, FONT_BOLD, FONT_REG, spec).convert("RGB")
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


def fmt_ts(sec: float) -> str:
    s = int(round(sec))
    return f"{s // 60:02d}:{s % 60:02d}"


def run_qa_and_metadata(out_mp4: Path, timeline: list[dict[str, Any]], out_dir: Path) -> dict[str, Any]:
    pr = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate", "-of", "json", str(out_mp4)],
            text=True,
        )
    )
    dur = float(pr["format"]["duration"])
    v_stream = next(s for s in pr["streams"] if s["codec_type"] == "video")

    bd = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(out_mp4), "-vf", "blackdetect=d=0.15:pix_th=0.08", "-an", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    black_hits = [ln for ln in bd.stderr.splitlines() if "black_start:" in ln]

    eb = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(out_mp4), "-af", "ebur128=peak=true", "-vn", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    lufs = None
    for ln in reversed(eb.stderr.splitlines()):
        if "I:" in ln and "LUFS" in ln:
            parts = ln.strip().split()
            for idx, tok in enumerate(parts):
                if tok == "I:" and idx + 1 < len(parts):
                    try:
                        lufs = float(parts[idx + 1])
                        break
                    except ValueError:
                        pass
            if lufs is not None:
                break

    # 4x3 multi-chapter contact sheet
    cs_path = out_dir / "contact_sheet_eth_ep01_long.jpg"
    sample_ts = [dur * (i + 0.5) / 12.0 for i in range(12)]
    tmp_frames = []
    for i, ts in enumerate(sample_ts):
        fp = out_dir / f"_cs_{i:02d}.jpg"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(out_mp4), "-frames:v", "1", "-vf", "scale=480:270", str(fp)],
            check=True,
        )
        tmp_frames.append(fp)
    sheet = Image.new("RGB", (480 * 4, 270 * 3), (10, 14, 26))
    for i, fp in enumerate(tmp_frames):
        sheet.paste(Image.open(fp), ((i % 4) * 480, (i // 4) * 270))
        fp.unlink(missing_ok=True)
    sheet.save(cs_path, quality=90)

    # 60s multi-chapter QA highlight (6 x 10s)
    qa_mp4 = out_dir / "eth_ep01_long_qa_60s.mp4"
    seg_files = []
    for idx, frac in enumerate([0.01, 0.16, 0.34, 0.52, 0.72, 0.90]):
        sp = out_dir / f"_qa_{idx}.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", f"{dur * frac:.2f}", "-t", "10", "-i", str(out_mp4), "-c", "copy", str(sp)],
            check=True,
        )
        seg_files.append(sp)
    qlist = out_dir / "_qa_list.txt"
    qlist.write_text("\n".join(f"file '{p.resolve()}'" for p in seg_files) + "\n", encoding="utf-8")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(qlist), "-c", "copy", "-movflags", "+faststart", str(qa_mp4)],
        check=True,
    )
    for p in seg_files:
        p.unlink(missing_ok=True)
    qlist.unlink(missing_ok=True)

    # Chapter timestamps
    chapters = []
    cur = 0.0
    for b in timeline:
        if b.get("chapter_start"):
            chapters.append(f"{fmt_ts(cur)} {b['chapter_start']}")
        cur += b["shot_dur"]

    meta_md = out_dir / "youtube_meta_eth_ep01_long.md"
    meta_md.write_text(
        f"""# 【加密貨幣深入介紹 EP01】以太幣 (ETH) 35 分鐘完整深度版 — YouTube 上傳設定

## 建議標題（Title）
以太幣暴跌68.5%還是霸主？35分鐘徹底看懂ETH：智能合約、EIP-1559燒毀、L2吸血爭議、RWA霸主與2026估值框架｜加密貨幣深入介紹 EP01

## 播放清單（Playlist）
加密貨幣深入介紹

## 可見度（Visibility）
不公開（Unlisted）

## 影片說明欄
2025年8月才創下 $4,954 歷史新高的以太幣（ETH），為何在 2026年12月回落至 $1,558.77（-68.5%）？
《幣圈報報》【加密貨幣深入介紹 EP01】35 分鐘完整深度版，由以太喵（左）× 比特汪（右）用最白話、最扎實的相聲節奏，從 19 歲 Vitalik 的白皮書一路拆解到 2026 年底最新鏈上數據與 2027 Glamsterdam 升級！

⏱ 章節時間軸（Chapters）
""" + "\n".join(chapters) + """

📊 本集核心核實數據（2026年12月）
- 價格與籌碼：ETH $1,558.77（市值 $1,907億）、恐慌指數 12、ETH 現貨 ETF 終結連 11 週流出
- 技術與升級：The Merge 耗電 -99.95% → Dencun EIP-4844 Blobs → Pectra / Fusaka → 2027/01 Glamsterdam（ePBS + BALs）
- 代幣經濟真相：主網月交易量 +111.41%，但月手續費銷毀暴跌 -96.71%（$8,820萬 → $290萬），過去一年淨通膨 +0.83%
- 真實護城河：DeFi 總鎖倉 $331.3億（市佔 54.4%）、穩定幣 $1,293.3億（市佔 46.7%）、RWA $128.72億（BlackRock BUIDL $21.86億）
- Layer 2 矛盾：L2 總鎖倉 $361億（Base / Arbitrum / Optimism）vs 渣打估算主網被抽血 $500億市值

⚠️ 免責聲明：本集內容皆為 2026年12月公開市場數據整理與研究分享，絕不預測幣價，亦不構成任何投資建議。加密貨幣波動劇烈，請獨立思考並做好倉位與冷錢包風險控管。

#以太幣 #ETH #以太坊 #Ethereum #加密貨幣深入介紹 #幣圈報報 #Layer2 #DeFi #RWA #BlackRock #EIP1559 #以太喵 #比特汪
""",
        encoding="utf-8",
    )

    report = {
        "duration_sec": round(dur, 2),
        "duration_fmt": fmt_ts(dur),
        "size_mb": round(int(pr["format"]["size"]) / (1024 * 1024), 2),
        "resolution": f"{v_stream['width']}x{v_stream['height']}",
        "fps": v_stream["r_frame_rate"],
        "black_frames": len(black_hits),
        "lufs": lufs,
        "in_30_40_min_range": 1800.0 <= dur <= 2400.0,
        "lufs_ok": (lufs is not None) and (-15.5 <= lufs <= -12.5),
        "chapters": chapters,
        "contact_sheet": str(cs_path),
        "qa_highlight": str(qa_mp4),
        "meta_md": str(meta_md),
    }
    (out_dir / "qa_report_eth_ep01_long.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", type=Path, default=SCRIPT_PATH)
    ap.add_argument("--out-dir", type=Path, default=REPO_ROOT / "out_eth_ep01_long")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit-beats", type=int, default=0, help="For quick smoke tests only")
    args = ap.parse_args()

    t0 = time.time()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = args.out_dir / "_work"
    tts_dir = work_dir / "tts"
    shots_dir = work_dir / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    data = json.loads(args.script.read_text(encoding="utf-8"))
    beats: list[dict[str, Any]] = data["beats"]
    if args.limit_beats > 0:
        beats = beats[: args.limit_beats]

    # Pre-validate ALL speaker-bound VTuber clips & asset paths BEFORE spending a single second rendering!
    for b in beats:
        st = b["shot_type"]
        if st in ("vtuber_solo", "vtuber_dual"):
            resolve_vtuber_clip(b["speaker"], "solo" if st == "vtuber_solo" else "dual", b["emotion"])
        elif st == "broll_video":
            p = ASSETS_DIR / b["video"]
            if not p.exists():
                raise FileNotFoundError(f"Missing broll_video {p} for {b['id']}")
        elif st == "broll_photo":
            p = ASSETS_DIR / b["image"]
            if not p.exists():
                raise FileNotFoundError(f"Missing broll_photo {p} for {b['id']}")

    print(f"[VALIDATED] {len(beats)} beats, all speaker-bound VTuber clips & ETH assets verified!", flush=True)

    timeline = asyncio.run(synth_all_tts(beats, tts_dir))
    total_dur = sum(b["shot_dur"] for b in timeline)
    print(f"[TTS DONE] {len(timeline)} beats, total duration = {total_dur:.1f}s ({fmt_ts(total_dur)}) in {time.time()-t0:.1f}s", flush=True)
    (work_dir / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2), encoding="utf-8")

    master_wav = master_audio(timeline, work_dir)
    print(f"[AUDIO MASTERED] {master_wav} in {time.time()-t0:.1f}s", flush=True)

    t1 = time.time()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        shot_paths = list(pool.map(render_single_beat, [(b, str(shots_dir)) for b in timeline]))
    print(f"[VIDEO SHOTS DONE] {len(shot_paths)} shots rendered in {time.time()-t1:.1f}s", flush=True)

    concat_txt = work_dir / "concat.txt"
    concat_txt.write_text("\n".join(f"file '{Path(p).resolve()}'" for p in shot_paths) + "\n", encoding="utf-8")

    out_mp4 = args.out_dir / "eth_ep01_deep_dive_35min.mp4"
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

    report = run_qa_and_metadata(out_mp4, timeline, args.out_dir)
    print("[QA REPORT]", json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    if args.limit_beats == 0:
        if not report["in_30_40_min_range"]:
            raise SystemExit(f"Duration {report['duration_sec']}s is outside required 30-40 min (1800-2400s) range!")
        if report["black_frames"] != 0:
            raise SystemExit(f"Detected {report['black_frames']} black frames!")
        if not report["lufs_ok"]:
            raise SystemExit(f"Loudness {report['lufs']} LUFS is outside -14.0 +/- 1.5 LUFS!")


if __name__ == "__main__":
    main()
