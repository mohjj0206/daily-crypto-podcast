"""Modular, parallel 1080p30 builder for 【好書深潛 EP03】30-40 min full episode.

Designed to run compute-efficiently on GitHub Actions (ubuntu-latest, 4 vCPUs)
using 100% reused speaker-bound VTuber clips & book assets (zero AI generation).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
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
from video_engine_v2.book_visuals import (
    render_allocation_chart_frame,
    render_bars_chart_frame,
    render_book_cover_frame,
    render_broll_kenburns_frame,
    render_chapter_divider_frame,
    render_checklist_chart_frame,
    render_comparison_chart_frame,
    render_quote_card_frame,
    render_wealth_wave_chart_frame,
)

W, H, FPS, SR = 1920, 1080, 30, 48000
ASSETS_DIR = REPO_ROOT / "assets" / "book_ep03_long"
SCRIPT_PATH = REPO_ROOT / "video_engine_v2" / "book_ep03_long_script.json"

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
        # Fallback search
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
                except Exception as exc:
                    last_err = exc
                    await asyncio.sleep(2.0 * (attempt + 1))
            else:
                raise RuntimeError(f"TTS failed for {b['id']}: {last_err}")
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", str(SR), str(wav)],
                check=True,
            )
            dur = trim_silence(wav)
    else:
        with wave.open(str(wav), "rb") as w:
            dur = w.getnframes() / w.getframerate()
    pause = 0.80 if b["shot_type"] == "chapter_divider" else 0.38
    return {**b, "wav": str(wav), "voice_dur": dur, "shot_dur": dur + pause}


async def synth_all_tts(beats: list[dict[str, Any]], tts_dir: Path) -> list[dict[str, Any]]:
    tts_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(2)
    tasks = [_synth_one(sem, b, tts_dir) for b in beats]
    return list(await asyncio.gather(*tasks))


def master_audio(timeline: list[dict[str, Any]], work_dir: Path) -> Path:
    total_dur = sum(b["shot_dur"] for b in timeline)
    total_n = int(round(total_dur * SR))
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

    # Gentle warm podcast BGM pad (generated chunkwise to stay ultra low RAM)
    chords = [(220.0, 261.63, 329.63), (174.61, 220.0, 261.63), (196.0, 246.94, 293.66), (164.81, 196.0, 246.94)]
    step = int(4.0 * SR)
    for ci, i0 in enumerate(range(0, total_n, step)):
        i1 = min(total_n, i0 + step)
        seg_t = np.arange(i0, i1, dtype=np.float32) / SR
        env = np.minimum(1.0, (seg_t - seg_t[0]) / 0.45) * np.minimum(1.0, (seg_t[-1] - seg_t) / 0.45 + 0.05)
        pad = sum(np.sin(2.0 * math.pi * f * seg_t) for f in chords[ci % len(chords)]) / 3.0
        # Gentle ducking where voice is active
        v_seg = np.abs(voice_buf[i0:i1])
        duck = np.where(v_seg > 0.015, 0.30, 0.85)
        voice_buf[i0:i1] = np.clip(voice_buf[i0:i1] + pad * env * 0.028 * duck, -0.98, 0.98)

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

    # Pre-render static header + speaker-pill subtitle overlay ONCE per beat!
    hdr_ov = build_header_overlay(
        W, H, b["kicker"], b["headline"], FONT_BOLD,
        speaker=b["speaker"], framing=framing, right_badge=b.get("right_badge"),
    )
    sub_ov = build_subtitle_overlay(W, H, b["speaker"], b["display_sub"], FONT_BOLD)
    full_ov = Image.alpha_composite(hdr_ov, sub_ov)
    fg_pre, inv_a = precompute_overlay_blend(full_ov)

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
        # Stream seamless ping-pong loop from ffmpeg with tiny ~6MB RAM footprint!
        dec = subprocess.Popen(
            [
                "ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", str(clip_path),
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
            ],
            stdout=subprocess.PIPE,
        )
        assert dec.stdout is not None
        frame_bytes = W * H * 3
        try:
            for _ in range(n_frames):
                raw = dec.stdout.read(frame_bytes)
                if len(raw) < frame_bytes:
                    break
                arr = np.frombuffer(raw, dtype=np.uint8).reshape((H, W, 3))
                arr = apply_focus_np(arr, b["speaker"], framing)
                out = blend_overlay_np(arr, fg_pre, inv_a)
                enc.stdin.write(out.tobytes())
        finally:
            dec.stdout.close()
            dec.terminate()
            dec.wait()
    else:
        cover_img = Image.open(ASSETS_DIR / "book_cover_real.jpg").convert("RGB")
        bg_img = Image.open(ASSETS_DIR / b["image"]).convert("RGB") if st == "broll_3d" else None
        spec = b.get("spec", {})
        chart_kind = b.get("chart_kind", "")

        for fi in range(n_frames):
            t = fi / FPS
            if st == "book_cover":
                im = render_book_cover_frame(t, dur, cover_img, FONT_BOLD, FONT_REG, spec).convert("RGB")
            elif st == "chapter_divider":
                im = render_chapter_divider_frame(t, dur, FONT_BOLD, FONT_REG, spec).convert("RGB")
            elif st == "quote_card":
                im = render_quote_card_frame(t, dur, cover_img, FONT_BOLD, FONT_REG, spec).convert("RGB")
            elif st == "broll_3d":
                assert bg_img is not None
                im = render_broll_kenburns_frame(t, dur, bg_img, zoom_in=b.get("zoom_in", True))
            elif st == "chart_anim":
                if chart_kind == "wealth_wave":
                    im = render_wealth_wave_chart_frame(t, dur, FONT_BOLD, FONT_REG).convert("RGB")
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
    # 1. ffprobe
    pr = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate", "-of", "json", str(out_mp4)],
            text=True,
        )
    )
    dur = float(pr["format"]["duration"])
    v_stream = next(s for s in pr["streams"] if s["codec_type"] == "video")

    # 2. blackdetect
    bd = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(out_mp4), "-vf", "blackdetect=d=0.15:pix_th=0.08", "-an", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    black_hits = [ln for ln in bd.stderr.splitlines() if "black_start:" in ln]

    # 3. ebur128 loudness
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

    # 4. 4x4 QA contact sheet sampling across the entire 35-min video
    tw, th = 480, 270
    sheet = Image.new("RGB", (tw * 4, th * 4), (10, 14, 26))
    for idx in range(16):
        ts_sec = dur * (idx + 0.5) / 16.0
        tmp = out_dir / f"_cs_{idx:02d}.jpg"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", f"{ts_sec:.2f}", "-i", str(out_mp4), "-frames:v", "1", "-vf", f"scale={tw}:{th}", str(tmp)],
            check=True,
        )
        sheet.paste(Image.open(tmp), ((idx % 4) * tw, (idx // 4) * th))
        tmp.unlink(missing_ok=True)
    sheet_path = out_dir / "qa_contact_sheet.jpg"
    sheet.save(sheet_path, quality=90)

    # 5. 60s multi-chapter QA highlight reel (6 x 10s slices)
    hl_segs = []
    for si, frac in enumerate([0.01, 0.16, 0.36, 0.56, 0.76, 0.91]):
        seg = out_dir / f"_hl_{si}.mp4"
        ss = max(0.0, min(dur - 11.0, dur * frac))
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-ss", f"{ss:.2f}", "-i", str(out_mp4), "-t", "10",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-c:a", "aac", "-b:a", "160k", str(seg),
            ],
            check=True,
        )
        hl_segs.append(seg)
    hl_txt = out_dir / "_hl_concat.txt"
    hl_txt.write_text("\n".join(f"file '{p.name}'" for p in hl_segs) + "\n")
    hl_mp4 = out_dir / "qa_highlight_60s.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(hl_txt), "-c", "copy", "-movflags", "+faststart", str(hl_mp4)],
        check=True,
    )
    for seg in hl_segs:
        seg.unlink(missing_ok=True)
    hl_txt.unlink(missing_ok=True)

    # 6. Compute exact chapter timestamps & write YouTube metadata
    chapters: list[tuple[str, str]] = [("00:00", "開場｜2017 的舊地圖，走得進 2026 的幣圈嗎？")]
    cur_t = 0.0
    for b in timeline:
        if b["shot_type"] == "chapter_divider":
            spec = b.get("spec", {})
            chapters.append((fmt_ts(cur_t), f"{spec.get('ch_label', '')} {spec.get('ch_title', '')}".strip()))
        cur_t += float(b["shot_dur"])

    chap_lines = "\n".join(f"{ts} {title}" for ts, title in chapters)
    meta_md = f"""# 【好書深潛 EP03】《下一輪財富浪潮：加密貨幣投資全解析》35分鐘全書深度解析

## 建議標題
【好書深潛 EP03】35分鐘徹底拆解《下一輪財富浪潮》！從華爾街ETF、穩定幣支付、台灣VASP合規到反脆弱配置｜Zac W、Dave C｜幣圈報報

## 影片說明欄
2017 年的舊地圖，還走得進 2026 年的幣圈嗎？
本集《好書深潛 EP03》由以太喵 × 比特汪用 35 分鐘深度拆解 Zac W、Dave C 著作《下一輪財富浪潮：加密貨幣投資全解析》（經緯文化，ISBN 9786269791491）全書 9 大章節，並在最後獨立標註「2026 時事補充｜非書中原意」，帶你一次看懂華爾街制度化浪潮與實戰防詐配置！

📚 本集深潛書目
書名：《下一輪財富浪潮：加密貨幣投資全解析》
作者：Zac W、Dave C
出版：經緯文化

⏱️ 章節時間軸
{chap_lines}

⚠️ 免責聲明：本影片為書籍閱讀與教育分享，不構成任何投資建議；加密資產波動劇烈，請務必自行研究（DYOR）並做好風險控管。

#好書深潛 #下一輪財富浪潮 #加密貨幣投資全解析 #比特幣ETF #RWA #穩定幣 #台灣VASP #Web3錢包 #反脆弱配置 #幣圈報報
"""
    (out_dir / "youtube_meta_ep03_long.md").write_text(meta_md, encoding="utf-8")

    report = {
        "video_path": str(out_mp4),
        "duration_sec": round(dur, 2),
        "duration_mmss": fmt_ts(dur),
        "in_30_40_min_range": 1800.0 <= dur <= 2400.0,
        "width": v_stream["width"],
        "height": v_stream["height"],
        "fps": v_stream["r_frame_rate"],
        "size_mb": round(int(pr["format"]["size"]) / (1024 * 1024), 2),
        "black_frames": len(black_hits),
        "lufs": lufs,
        "lufs_ok": (lufs is not None and -15.5 <= lufs <= -12.5),
        "chapters": chapters,
    }
    (out_dir / "qa_report_ep03_long.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--script", type=Path, default=SCRIPT_PATH)
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "out_book_ep03_long")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 4)
    args = parser.parse_args()

    t0 = time.time()
    data = json.loads(args.script.read_text(encoding="utf-8"))
    beats: list[dict[str, Any]] = data["beats"]

    # Strict pre-validation of EVERY VTuber shot before doing any work
    vt_count = 0
    for b in beats:
        if b["shot_type"] in ("vtuber_solo", "vtuber_dual"):
            framing = "solo" if b["shot_type"] == "vtuber_solo" else "dual"
            resolve_vtuber_clip(b["speaker"], framing, b["emotion"])
            vt_count += 1
    print(f"[PRE-VALIDATED] {len(beats)} beats ({vt_count} speaker-bound VTuber shots = {vt_count*100/len(beats):.1f}%)")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = args.out_dir / "_work"
    shots_dir = work_dir / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    timeline = asyncio.run(synth_all_tts(beats, work_dir / "tts"))
    total_dur = sum(b["shot_dur"] for b in timeline)
    print(f"[TTS DONE] {len(timeline)} beats, total duration = {total_dur:.1f}s ({fmt_ts(total_dur)}) in {time.time()-t0:.1f}s")
    (work_dir / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2), encoding="utf-8")

    master_wav = master_audio(timeline, work_dir)
    print(f"[AUDIO MASTERED] {master_wav} in {time.time()-t0:.1f}s")

    t1 = time.time()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        shot_paths = list(pool.map(render_single_beat, [(b, str(shots_dir)) for b in timeline]))
    print(f"[VIDEO SHOTS DONE] {len(shot_paths)} shots rendered in {time.time()-t1:.1f}s")

    concat_txt = work_dir / "concat.txt"
    concat_txt.write_text("\n".join(f"file '{Path(p).resolve()}'" for p in shot_paths) + "\n", encoding="utf-8")

    out_mp4 = args.out_dir / "book_ep03_next_wealth_wave_35min.mp4"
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
    print(f"[MUXED FINAL] {out_mp4} in {time.time()-t0:.1f}s")

    report = run_qa_and_metadata(out_mp4, timeline, args.out_dir)
    print("[QA REPORT]", json.dumps(report, ensure_ascii=False, indent=2))
    if not report["in_30_40_min_range"]:
        raise SystemExit(f"Duration {report['duration_sec']}s is outside required 30-40 min (1800-2400s) range!")
    if report["black_frames"] != 0:
        raise SystemExit(f"Detected {report['black_frames']} black frames!")
    if not report["lufs_ok"]:
        raise SystemExit(f"Loudness {report['lufs']} LUFS is outside -14.0 +/- 1.5 LUFS!")


if __name__ == "__main__":
    main()
