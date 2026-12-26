"""Modular, parallel 1080p30 builder for 比特幣新手10堂課 第4堂 (MAX 綁銀行・台幣入金・買 USDT).

Architecture:
- Cold-open hook (b01) -> EXACT Lessons 1-3 Fixed Brand Intro (media/beginner_course_branding + info.mp3, 10s, 1920x1080) -> Main Lesson -> EXACT Lessons 1-3 Fixed Brand Outro (media/beginner_course_branding + outro.mp3, 12s, native 1920x1080, NEVER short_outro_frame.png!)
- Speaker-bound true-30fps MCI & stabilized VTuber clips (Left=以太喵, Right=比特汪)
- Genuine 老莫分析 (explain-grey_mci30.mp4) with SLOWER, CALMER speech rate (-10% TTS rate)
- 8 REAL MAX App/Web UI screenshots + silky 30fps animated timelines/calculators/network fee charts
- Strict 0 duplicate photo assets enforced at startup
- Dual-track Arabic-numeral paged subtitles + explicit Mandarin Edge-TTS narration
- Two-pass -14.0 LUFS mastering + full automated QA + intro/outro frame PNGs + 16-frame contact sheet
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

import media.beginner_course_branding as _bcb
from media.beginner_course_branding import _make_intro_frame, _make_outro_frame
from video_engine_v2.speaker_vtuber import apply_focus_np, build_header_overlay, resolve_vtuber_clip
from video_engine_v2.subtitle_bar import SPEAKER_STYLE, blend_overlay_np, precompute_overlay_blend
from video_engine_v2.beginner_ep04_visuals import (
    render_bep04_bank_timeline_frame,
    render_bep04_broll_kenburns_frame,
    render_bep04_chapter_divider_frame,
    render_bep04_deposit_limits_frame,
    render_bep04_fee_calculator_frame,
    render_bep04_four_checkpoints_frame,
    render_bep04_laomo_desk_frame,
    render_bep04_max_ui_callout_frame,
    render_bep04_usdt_network_fees_frame,
)

W, H, FPS, SR = 1920, 1080, 30, 48000
INTRO_SECONDS = 10.0
OUTRO_SECONDS = 12.0
ASSETS_ROOT = REPO_ROOT / "assets"
SCRIPT_PATH = REPO_ROOT / "video_engine_v2" / "beginner_ep04_script.json"
INFO_MP3 = REPO_ROOT / "info.mp3"
OUTRO_MP3 = REPO_ROOT / "outro.mp3"

# Calm, clear beginner teaching pace + SLOWER, CALMER 老莫分析 speech rate (-10%)
VOICES = {
    "cat": ("zh-TW-HsiaoChenNeural", "+1%", "+0Hz"),
    "dog": ("zh-TW-YunJheNeural", "+1%", "+0Hz"),
    "laomo": ("zh-TW-YunJheNeural", "-10%", "+0Hz"),
}

EXT_SPEAKER_STYLE = dict(SPEAKER_STYLE)
EXT_SPEAKER_STYLE["laomo"] = {
    "label": "老莫分析",
    "pill_bg": (212, 162, 34, 250),
    "pill_border": (255, 228, 130, 255),
    "pill_fg": (14, 18, 28, 255),
}

PREFERRED_CLIPS = {
    ("cat", "solo", "shocked"): ASSETS_ROOT / "mci30_vtuber_clips" / "cat_solo_shocked_mci30.mp4",
    ("dog", "solo", "deadpan"): ASSETS_ROOT / "mci30_vtuber_clips" / "dog_solo_deadpan_mci30.mp4",
    ("cat", "dual", "roast"): ASSETS_ROOT / "mci30_vtuber_clips" / "dual_cat_talks_roast_mci30.mp4",
    ("dog", "dual", "excited"): ASSETS_ROOT / "mci30_vtuber_clips" / "dual_dog_talks_excited_mci30.mp4",
    ("cat", "solo", "emphasize"): ASSETS_ROOT / "vtuber_speaker_bound_clips" / "stabilized" / "cat_solo_emphasize_stab.mp4",
    ("dog", "solo", "analyze"): ASSETS_ROOT / "vtuber_speaker_bound_clips" / "stabilized" / "dog_solo_analyze_stab.mp4",
    ("cat", "dual", "explain"): ASSETS_ROOT / "vtuber_speaker_bound_clips" / "stabilized" / "dual_cat_talks_explain_stab.mp4",
    ("dog", "dual", "explain"): ASSETS_ROOT / "vtuber_speaker_bound_clips" / "stabilized" / "dual_dog_talks_explain_stab.mp4",
}

LAOMO_CLIP = ASSETS_ROOT / "mci30_vtuber_clips" / "explain-grey_mci30.mp4"


def _find_font_bold() -> str:
    try:
        out = subprocess.check_output(["fc-match", "-f", "%{file}", "Noto Sans CJK TC:bold"], text=True).strip()
        if out and Path(out).is_file():
            return out
    except Exception:
        pass
    for p in (
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    ):
        if Path(p).is_file():
            return p
    raise RuntimeError("Noto Sans CJK Bold font not found")


FONT_BOLD = _find_font_bold()
_bcb._font = lambda _root, size: ImageFont.truetype(FONT_BOLD, size)


def _resolve_clip(speaker: str, framing: str, emotion: str) -> Path:
    p = PREFERRED_CLIPS.get((speaker, framing, emotion))
    if p and p.is_file():
        return p
    try:
        return Path(resolve_vtuber_clip(speaker=speaker, framing=framing, emotion=emotion))
    except ValueError:
        fb_emo = "analyze" if (speaker == "dog" and framing == "solo") else "explain"
        p_fb = PREFERRED_CLIPS.get((speaker, framing, fb_emo))
        if p_fb and p_fb.is_file():
            return p_fb
        return Path(resolve_vtuber_clip(speaker=speaker, framing=framing, emotion=fb_emo))


def _iter_clip_frames(clip_path: Path, n_needed: int):
    """Stream 1920x1080 RGB24 frames one at a time (~6 MB RAM instead of multi-GB buffering)."""
    cmd = [
        "ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", str(clip_path),
        "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS}",
        "-frames:v", str(n_needed),
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    assert proc.stdout is not None
    frame_bytes = W * H * 3
    last_frame: np.ndarray | None = None
    try:
        for _ in range(n_needed):
            buf = proc.stdout.read(frame_bytes)
            if len(buf) == frame_bytes:
                last_frame = np.frombuffer(buf, dtype=np.uint8).reshape((H, W, 3)).copy()
            elif last_frame is None:
                last_frame = np.zeros((H, W, 3), dtype=np.uint8)
            yield last_frame
    finally:
        proc.stdout.close()
        proc.wait()


def _iter_laomo_frames(n_needed: int):
    """Stream scaled Laomo RGB24 frames one at a time (~1.5 MB RAM)."""
    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(LAOMO_CLIP)],
        text=True,
    ).strip()
    sw, sh = [int(x) for x in probe.split(",")]
    nw = 960
    nh = int(round(sh * (nw / sw) / 2.0)) * 2
    cmd = [
        "ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", str(LAOMO_CLIP),
        "-vf", f"fps={FPS},scale=960:-2",
        "-frames:v", str(n_needed),
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    assert proc.stdout is not None
    fb = nw * nh * 3
    last_frame: np.ndarray | None = None
    try:
        for _ in range(n_needed):
            buf = proc.stdout.read(fb)
            if len(buf) == fb:
                last_frame = np.frombuffer(buf, dtype=np.uint8).reshape((nh, nw, 3)).copy()
            elif last_frame is None:
                last_frame = np.zeros((nh, nw, 3), dtype=np.uint8)
            yield last_frame
    finally:
        proc.stdout.close()
        proc.wait()


FALLBACK_VOICES = {
    "cat": ["zh-TW-HsiaoYuNeural", "zh-CN-XiaoxiaoNeural"],
    "dog": ["zh-CN-YunxiNeural", "zh-CN-YunjianNeural"],
    "laomo": ["zh-CN-YunyangNeural", "zh-CN-YunxiNeural"],
}
_DEAD_VOICES: set[str] = set()


async def _synth_one(text: str, speaker: str, out_mp3: Path) -> None:
    primary_voice, rate, pitch = VOICES[speaker]
    candidate_voices = [v for v in ([primary_voice] + FALLBACK_VOICES.get(speaker, [])) if v not in _DEAD_VOICES] or ([primary_voice] + FALLBACK_VOICES.get(speaker, []))
    last_err: Exception | None = None
    for v_idx, voice in enumerate(candidate_voices):
        max_tries = 3 if voice == primary_voice else 4
        voice_failed = True
        for attempt in range(max_tries):
            try:
                if out_mp3.exists():
                    out_mp3.unlink()
                use_pitch = pitch if (v_idx == 0 and attempt < 2) else "+0Hz"
                comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=use_pitch)
                await comm.save(str(out_mp3))
                if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                    if v_idx > 0:
                        print(f"[TTS fallback OK] {out_mp3.stem} -> {voice}", flush=True)
                    await asyncio.sleep(0.30)
                    return
            except Exception as e:
                last_err = e
                wait_s = min(12.0, 1.5 * (1.6 ** attempt))
                print(f"[TTS retry {voice} {attempt+1}/{max_tries}] {out_mp3.stem}: {type(e).__name__} (wait {wait_s:.1f}s)", flush=True)
                await asyncio.sleep(wait_s)
        if voice_failed:
            _DEAD_VOICES.add(voice)
    raise RuntimeError(f"TTS failed on {out_mp3.stem}: {last_err}")


async def synth_all_tts(beats: list[dict[str, Any]], audio_dir: Path) -> dict[str, dict[str, Any]]:
    audio_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(2)

    async def _run(b: dict[str, Any]) -> None:
        mp3 = audio_dir / (b["id"] + ".mp3")
        wav = audio_dir / (b["id"] + ".wav")
        if not wav.exists():
            async with sem:
                await _synth_one(b["tts"], b["speaker"], mp3)
            # Clean leading silence + 0.30s breathing pad; calm warm pitch-shift for Laomo (keeps slower pace!)
            af = "silenceremove=start_periods=1:start_threshold=-45dB:detection=peak,apad=pad_dur=0.30"
            if b["speaker"] == "laomo":
                af = "asetrate=48000*0.92,aresample=48000,atempo=1.04," + af
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-af", af, "-ar", str(SR), "-ac", "2", str(wav)],
                check=True,
            )

    await asyncio.gather(*[_run(b) for b in beats])
    info: dict[str, dict[str, Any]] = {}
    for b in beats:
        wav = audio_dir / (b["id"] + ".wav")
        with wave.open(str(wav), "rb") as wf:
            dur = wf.getnframes() / float(wf.getframerate())
        info[b["id"]] = {"wav": wav, "dur": dur, "n_frames": max(1, int(round(dur * FPS)))}
    return info


def _load_wav_stereo_f32(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if wf.getnchannels() == 1:
        data = np.stack([data, data], axis=1)
    else:
        data = data.reshape(-1, 2)
    return data


def _decode_mp3_f32(mp3_path: Path, dur_sec: float, fade_in: float = 0.25, fade_out: float = 0.8) -> np.ndarray:
    n_samples = int(round(dur_sec * SR))
    cmd = [
        "ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", str(mp3_path),
        "-t", f"{dur_sec:.3f}", "-ar", str(SR), "-ac", "2", "-f", "f32le", "-",
    ]
    raw = subprocess.check_output(cmd)
    arr = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()
    if len(arr) < n_samples:
        arr = np.pad(arr, ((0, n_samples - len(arr)), (0, 0)))
    else:
        arr = arr[:n_samples]
    fi = min(n_samples, int(fade_in * SR))
    fo = min(n_samples, int(fade_out * SR))
    if fi > 0:
        arr[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    if fo > 0:
        arr[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
    return arr


def _make_sfx_pulse(kind: str) -> np.ndarray:
    if kind == "whoosh":
        dur = 0.38
        n = int(dur * SR)
        t = np.linspace(0.0, dur, n, dtype=np.float32)
        env = np.maximum(0.0, np.sin(np.pi * t / dur)) ** 1.6
        tone = np.sin(2 * np.pi * (150 + 240 * (t / dur)) * t) * 0.20
        noise = np.random.default_rng(42).normal(0, 0.06, n).astype(np.float32)
        sig = (tone + noise) * env * 0.12
    else:
        dur = 0.22
        n = int(dur * SR)
        t = np.linspace(0.0, dur, n, dtype=np.float32)
        env = np.exp(-t * 14.0)
        sig = (np.sin(2 * np.pi * 660 * t) * 0.6 + np.sin(2 * np.pi * 990 * t) * 0.4) * env * 0.08
    return np.stack([sig, sig], axis=1)


def build_master_audio(
    beats: list[dict[str, Any]],
    audio_info: dict[str, dict[str, Any]],
    work_dir: Path,
) -> tuple[Path, list[dict[str, Any]], float]:
    """Assemble exact frame-locked timeline: b01 (cold open) -> 10s FIXED INTRO (info.mp3) -> b02..end -> 12s FIXED OUTRO (outro.mp3)."""
    intro_frames = int(round(INTRO_SECONDS * FPS))
    outro_frames = int(round(OUTRO_SECONDS * FPS))
    intro_samples = int(round(intro_frames * SR / FPS))
    outro_samples = int(round(outro_frames * SR / FPS))

    chunks: list[np.ndarray] = []
    chapters: list[dict[str, Any]] = []
    cur_frames = 0

    for idx, b in enumerate(beats):
        if b.get("chapter"):
            sec = cur_frames / float(FPS)
            mm, ss = divmod(int(round(sec)), 60)
            chapters.append({"time": f"{mm:02d}:{ss:02d}", "seconds": round(sec, 2), "label": b["chapter"]})

        nf = audio_info[b["id"]]["n_frames"]
        ns = int(round(nf * SR / FPS))
        v = _load_wav_stereo_f32(audio_info[b["id"]]["wav"])
        if len(v) < ns:
            v = np.pad(v, ((0, ns - len(v)), (0, 0)))
        else:
            v = v[:ns]

        # Subtle SFX on chapter dividers & max_ui transitions
        if b["shot_type"] == "chapter_divider":
            sfx = _make_sfx_pulse("whoosh")
            m = min(len(v), len(sfx))
            v[:m] += sfx[:m]
        elif b["shot_type"] in ("max_ui", "fee_calculator", "usdt_network_fees"):
            sfx = _make_sfx_pulse("chime")
            m = min(len(v), len(sfx))
            v[:m] += sfx[:m]

        chunks.append(v)
        cur_frames += nf

        # Insert EXACT Lessons 1-3 FIXED INTRO right after Cold Open Hook b01!
        if idx == 0 and b.get("is_cold_open"):
            sec = cur_frames / float(FPS)
            mm, ss = divmod(int(round(sec)), 60)
            chapters.append({"time": f"{mm:02d}:{ss:02d}", "seconds": round(sec, 2), "label": "固定品牌片頭"})
            intro_music = _decode_mp3_f32(INFO_MP3, INTRO_SECONDS, fade_in=0.15, fade_out=0.65) * 0.62
            if len(intro_music) < intro_samples:
                intro_music = np.pad(intro_music, ((0, intro_samples - len(intro_music)), (0, 0)))
            else:
                intro_music = intro_music[:intro_samples]
            chunks.append(intro_music)
            cur_frames += intro_frames

    # Append EXACT Lessons 1-3 FIXED OUTRO (outro.mp3, 12.0s)
    outro_music = _decode_mp3_f32(OUTRO_MP3, OUTRO_SECONDS, fade_in=0.35, fade_out=1.2) * 0.58
    if len(outro_music) < outro_samples:
        outro_music = np.pad(outro_music, ((0, outro_samples - len(outro_music)), (0, 0)))
    else:
        outro_music = outro_music[:outro_samples]
    chunks.append(outro_music)
    cur_frames += outro_frames

    full = np.concatenate(chunks, axis=0)
    full = np.clip(full, -0.98, 0.98)
    raw_wav = work_dir / "master_raw.wav"
    pcm = (full * 32767.0).astype(np.int16)
    with wave.open(str(raw_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())

    # Two-pass EBU R128 loudness normalization to -14.0 LUFS
    p1 = subprocess.run(
        ["ffmpeg", "-y", "-i", str(raw_wav), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    m = _re.search(r"\{[\s\S]*?\}", p1.stderr)
    stats = json.loads(m.group(0)) if m else {}
    master_wav = work_dir / "master_loudnorm.wav"
    if stats.get("input_i"):
        af = (
            f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={stats['input_i']}:"
            f"measured_LRA={stats['input_lra']}:measured_TP={stats['input_tp']}:"
            f"measured_thresh={stats['input_thresh']}:offset={stats['target_offset']}:linear=true"
        )
    else:
        af = "loudnorm=I=-14:TP=-1.5:LRA=11"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(raw_wav), "-af", af, "-ar", str(SR), "-ac", "2", str(master_wav)],
        check=True,
    )
    return master_wav, chapters, cur_frames / float(FPS)


# === Subtitle Paging ===
SUB_MAX_LINES = 2
_NO_LINE_START = set("，。！？、；：」』）】》,.!?;:)]}")


def _tokenize_sub(text: str) -> list[str]:
    return _re.findall(r"[A-Za-z0-9$%./:+-]+|\s+|.", text)


def _clause_break_index(s: str) -> int | None:
    for i in range(len(s) - 1, -1, -1):
        if s[i] in "，。！？、；：,.!?;:":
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


def build_paged_subtitle_overlay(speaker: str, lines: list[str]) -> Image.Image:
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    st = EXT_SPEAKER_STYLE[speaker]
    f_pill = ImageFont.truetype(FONT_BOLD, 28)
    f_sub = ImageFont.truetype(FONT_BOLD, 38)

    pill_text = st["label"]
    p_bb = d.textbbox((0, 0), pill_text, font=f_pill)
    pill_w = (p_bb[2] - p_bb[0]) + 40
    pill_h = 48

    line_heights = [d.textbbox((0, 0), ln, font=f_sub)[3] - d.textbbox((0, 0), ln, font=f_sub)[1] for ln in lines]
    line_widths = [int(f_sub.getlength(ln)) for ln in lines]
    text_block_w = max(line_widths) if line_widths else 0
    text_block_h = sum(line_heights) + 10 * max(0, len(lines) - 1)

    pad_x, pad_y, gap = 28, 18, 22
    box_w = min(W - 110, pad_x * 2 + pill_w + gap + text_block_w)
    box_h = max(pill_h + 24, text_block_h + pad_y * 2)

    bx1 = (W - box_w) // 2
    by2 = H - 32
    by1 = by2 - box_h
    bx2 = bx1 + box_w

    d.rounded_rectangle([bx1, by1, bx2, by2], radius=18, fill=(10, 14, 26, 230), outline=(*st["pill_bg"][:3], 190), width=2)
    px1 = bx1 + pad_x
    py1 = by1 + (box_h - pill_h) // 2
    d.rounded_rectangle([px1, py1, px1 + pill_w, py1 + pill_h], radius=12, fill=st["pill_bg"], outline=st["pill_border"], width=2)
    d.text((px1 + 20, py1 + 7), pill_text, font=f_pill, fill=st["pill_fg"])

    tx = px1 + pill_w + gap
    ty = by1 + (box_h - text_block_h) // 2 - 4
    for ln, lh in zip(lines, line_heights):
        d.text((tx + 2, ty + 2), ln, font=f_sub, fill=(0, 0, 0, 190))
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


def _render_brand_bookend(img_path: Path, seg_out: Path, duration: float) -> str:
    """Render native 1920x1080 @ 30fps bookend segment from beginner_course_branding PNG with subtle silky zoom."""
    if seg_out.exists() and seg_out.stat().st_size > 10000:
        return str(seg_out)
    n_frames = int(round(duration * FPS))
    src = Image.open(img_path).convert("RGB")
    if src.size != (W, H):
        src = src.resize((W, H), Image.Resampling.LANCZOS)
    proc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(seg_out),
        ],
        stdin=subprocess.PIPE,
    )
    assert proc.stdin is not None
    for fi in range(n_frames):
        frac = fi / float(max(1, n_frames - 1))
        zoom = 1.0 + 0.03 * frac
        nw, nh = int(W / zoom), int(H / zoom)
        x0, y0 = (W - nw) // 2, (H - nh) // 2
        frame = src.crop((x0, y0, x0 + nw, y0 + nh)).resize((W, H), Image.Resampling.BILINEAR)
        proc.stdin.write(np.asarray(frame, dtype=np.uint8).tobytes())
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"FFmpeg bookend encode failed: {seg_out}")
    return str(seg_out)


def _render_beat_worker(args: tuple[dict[str, Any], int, str]) -> str:
    b, n_frames, seg_out_str = args
    seg_out = Path(seg_out_str)
    if seg_out.exists() and seg_out.stat().st_size > 10000:
        return str(seg_out)

    dur = n_frames / float(FPS)
    st = b["shot_type"]
    speaker = b["speaker"]
    f_sub = ImageFont.truetype(FONT_BOLD, 38)
    pages = build_subtitle_pages(b["display_sub"], f_sub, 1420)
    page_starts = subtitle_page_schedule(pages, n_frames)
    sub_blends = [precompute_overlay_blend(build_paged_subtitle_overlay(speaker, pg)) for pg in pages]

    header_blend = None
    vt_iter = None
    laomo_iter = None
    if st == "vtuber":
        clip = _resolve_clip(speaker, b.get("framing", "dual"), b.get("emotion", "explain"))
        vt_iter = _iter_clip_frames(clip, n_frames)
        header_blend = precompute_overlay_blend(build_header_overlay(W, H, kicker="比特幣新手10堂課 · 第 4 堂", headline=b.get("headline") or "MAX 綁銀行・台幣入金・買 USDT", font_bold_path=FONT_BOLD, speaker=speaker, framing=b.get("framing", "dual"), right_badge="2026 實戰教學"))
    elif st == "laomo_desk":
        laomo_iter = _iter_laomo_frames(n_frames)

    proc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", str(seg_out),
        ],
        stdin=subprocess.PIPE,
    )
    assert proc.stdin is not None

    for fi in range(n_frames):
        t = fi / float(FPS)
        if st == "vtuber":
            frame = next(vt_iter)
            if b.get("framing") == "dual":
                frame = apply_focus_np(frame, speaker, "dual")
            if header_blend is not None:
                frame = blend_overlay_np(frame, *header_blend)
        elif st == "chapter_divider":
            frame = render_bep04_chapter_divider_frame(
                b["ch_num"], b["ch_title"], b["ch_subtitle"], b.get("progress_frac", 0.5), t, dur, FONT_BOLD
            )
        elif st == "max_ui":
            img_p = str(ASSETS_ROOT / b["photo"])
            cb = tuple(b["callout_box"]) if b.get("callout_box") else None
            frame = render_bep04_max_ui_callout_frame(
                img_p, b["step_badge"], b["title"], b["points"], cb, t, dur, FONT_BOLD
            )
        elif st == "bank_timeline":
            frame = render_bep04_bank_timeline_frame(t, dur, FONT_BOLD)
        elif st == "deposit_limits":
            frame = render_bep04_deposit_limits_frame(t, dur, FONT_BOLD)
        elif st == "fee_calculator":
            frame = render_bep04_fee_calculator_frame(t, dur, FONT_BOLD)
        elif st == "usdt_network_fees":
            frame = render_bep04_usdt_network_fees_frame(t, dur, FONT_BOLD)
        elif st == "four_checkpoints":
            frame = render_bep04_four_checkpoints_frame(t, dur, FONT_BOLD)
        elif st == "broll":
            img_p = str(ASSETS_ROOT / b["photo"])
            frame = render_bep04_broll_kenburns_frame(img_p, b["badge"], b["headline"], t, dur, FONT_BOLD)
        elif st == "laomo_desk":
            frame = render_bep04_laomo_desk_frame(next(laomo_iter), b["card_title"], b["bullets"], t, dur, FONT_BOLD)
        else:
            raise ValueError(f"Unknown shot_type: {st}")

        pg_i = _page_for_frame(fi, page_starts)
        frame = blend_overlay_np(frame, *sub_blends[pg_i])
        proc.stdin.write(frame.tobytes())

    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"FFmpeg encode failed for {b['id']}")
    return str(seg_out)


def run_qa(mp4_path: Path, out_dir: Path, intro_sec: float, total_dur: float, dupes: int) -> dict[str, Any]:
    probe = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(mp4_path)], text=True
    ))
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    width, height = int(v["width"]), int(v["height"])
    fps_parts = v["r_frame_rate"].split("/")
    fps = round(float(fps_parts[0]) / float(fps_parts[1]), 2)
    dur = float(probe["format"]["duration"])

    # Loudness check
    ld = subprocess.run(
        ["ffmpeg", "-i", str(mp4_path), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    m = _re.search(r"\{[\s\S]*?\}", ld.stderr)
    lufs = float(json.loads(m.group(0))["input_i"]) if m else -99.0

    # Black frames check
    bd = subprocess.run(
        ["ffmpeg", "-i", str(mp4_path), "-vf", "blackdetect=d=0.1:pix_th=0.10", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    black_frames = len(_re.findall(r"black_start:", bd.stderr))

    # Extract dedicated rendered INTRO & OUTRO verification frames!
    intro_png = out_dir / "qa_intro_frame.png"
    outro_png = out_dir / "qa_outro_frame.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{intro_sec + 3.0:.2f}", "-i", str(mp4_path), "-frames:v", "1", str(intro_png)], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(1.0, dur - 5.0):.2f}", "-i", str(mp4_path), "-frames:v", "1", str(outro_png)], check=True)

    # 16-frame contact sheet
    sheet = Image.new("RGB", (1920, 1080), (14, 16, 22))
    draw = ImageDraw.Draw(sheet)
    for i in range(16):
        ts = dur * (i + 0.5) / 16.0
        tmp = out_dir / f"_cs_{i}.jpg"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(mp4_path), "-frames:v", "1", "-vf", "scale=480:270", str(tmp)], check=True)
        im = Image.open(tmp)
        r, c = divmod(i, 4)
        sheet.paste(im, (c * 480, r * 270))
        mm, ss = divmod(int(ts), 60)
        draw.rectangle((c * 480 + 6, r * 270 + 6, c * 480 + 96, r * 270 + 32), fill=(0, 0, 0))
        draw.text((c * 480 + 14, r * 270 + 10), f"{mm:02d}:{ss:02d}", fill=(255, 220, 120))
        tmp.unlink(missing_ok=True)
    sheet_path = out_dir / "contact_sheet_beginner_ep04.jpg"
    sheet.save(sheet_path, quality=88)

    score = 100
    issues = []
    if (width, height) != (1920, 1080):
        score -= 20; issues.append(f"bad res {width}x{height}")
    if abs(fps - 30.0) > 0.2:
        score -= 10; issues.append(f"bad fps {fps}")
    if not (-15.5 <= lufs <= -12.5):
        score -= 10; issues.append(f"bad lufs {lufs}")
    if black_frames > 0:
        score -= 15; issues.append(f"black_frames={black_frames}")
    if dupes > 0:
        score -= 15; issues.append(f"duplicate_assets={dupes}")

    report = {
        "video": str(mp4_path),
        "width": width, "height": height, "fps": fps,
        "duration_sec": round(dur, 2),
        "lufs": round(lufs, 2),
        "black_frames": black_frames,
        "duplicate_assets": dupes,
        "qa_score": score,
        "issues": issues,
        "intro_frame": str(intro_png),
        "outro_frame": str(outro_png),
        "contact_sheet": str(sheet_path),
    }
    (out_dir / "qa_report_beginner_ep04.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out-dir", type=str, default="out_beginner_ep04")
    args = ap.parse_args()

    t0 = time.time()
    out_dir = Path(args.out_dir).resolve()
    work_dir = out_dir / "work"
    seg_dir = work_dir / "segs"
    audio_dir = work_dir / "audio"
    brand_dir = work_dir / "brand"
    for d in (out_dir, work_dir, seg_dir, audio_dir, brand_dir):
        d.mkdir(parents=True, exist_ok=True)

    data = json.loads(SCRIPT_PATH.read_text(encoding="utf-8"))
    beats: list[dict[str, Any]] = data["beats"]

    # Strict 0 duplicate photo check
    photos = [b["photo"] for b in beats if b.get("photo")]
    dupes = len(photos) - len(set(photos))
    if dupes > 0:
        raise RuntimeError(f"Duplicate photo assets detected: {dupes}")
    for p in photos:
        if not (ASSETS_ROOT / p).is_file():
            raise FileNotFoundError(f"Missing asset: {ASSETS_ROOT / p}")

    # Generate EXACT Lessons 1-3 fixed intro & outro PNGs (native 1920x1080)
    intro_png = brand_dir / "beginner_intro_1080p.png"
    outro_png = brand_dir / "beginner_outro_1080p.png"
    _make_intro_frame(REPO_ROOT, intro_png)
    _make_outro_frame(REPO_ROOT, outro_png)

    print(f"[1/4] Synthesizing TTS for {len(beats)} beats (Laomo calmer -10% rate)...", flush=True)
    audio_info = asyncio.run(synth_all_tts(beats, audio_dir))

    print("[2/4] Building master audio (-14.0 LUFS + info.mp3 + outro.mp3)...", flush=True)
    master_wav, chapters, total_dur = build_master_audio(beats, audio_info, work_dir)
    (out_dir / "chapters_beginner_ep04.json").write_text(json.dumps(chapters, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[3/4] Rendering {len(beats)} beats + Lessons 1-3 fixed intro/outro ({args.workers} workers)...", flush=True)
    intro_seg = seg_dir / "00_fixed_intro.mp4"
    outro_seg = seg_dir / "99_fixed_outro.mp4"
    _render_brand_bookend(intro_png, intro_seg, INTRO_SECONDS)
    _render_brand_bookend(outro_png, outro_seg, OUTRO_SECONDS)

    tasks = [(b, audio_info[b["id"]]["n_frames"], str(seg_dir / f"{i+1:03d}_{b['id']}.mp4")) for i, b in enumerate(beats)]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        beat_segs = list(pool.map(_render_beat_worker, tasks))

    # Concatenate: b01 (cold open) -> FIXED INTRO -> b02..end -> FIXED OUTRO
    ordered_segs = [beat_segs[0], str(intro_seg)] + beat_segs[1:] + [str(outro_seg)]
    concat_txt = work_dir / "concat.txt"
    concat_txt.write_text("\n".join(f"file '{p}'" for p in ordered_segs), encoding="utf-8")

    final_mp4 = out_dir / "beginner_btc_ep04_main.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-i", str(master_wav),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", "-shortest",
            str(final_mp4),
        ],
        check=True,
    )

    print("[4/4] Running automated QA...", flush=True)
    b01_dur = audio_info[beats[0]["id"]]["n_frames"] / float(FPS)
    qa = run_qa(final_mp4, out_dir, b01_dur, total_dur, dupes)
    print(json.dumps(qa, ensure_ascii=False, indent=2), flush=True)
    print(f"Done in {time.time() - t0:.1f}s!", flush=True)
    if qa["qa_score"] < 85:
        sys.exit(1)


if __name__ == "__main__":
    main()
