"""End-to-end 1080p30 MP4 + 9:16 Companion Shorts Video Builder for all 7 幣圈報報 series.

Features:
  - Decodes real 30fps VTuber clips from assets/vtuber_speaker_bound_clips/*.mp4 via ffmpeg
  - Composites into upgraded v2.9 studio renderers with CJK-aware text wrapping
  - Splices fixed 16:9 brand intro (info.mp4 + info.mp3) right after the cold-open hook
  - Splices native 16:9 fixed brand outro (outro.mp3 + native 1920x1080 outro frame, NEVER 9:16)
  - Renders companion 1080x1920 @ 30fps 9:16 vertical traffic Shorts (immediate hook, no long intro)
  - Enforces NaN-safe SFX envelopes, slow Laomo pacing, natural subscribe CTAs & ASSET_CATALOG dedup
"""
from __future__ import annotations

import json
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from PIL import Image, ImageDraw

from .series_registry import (
    INFO_MP3,
    INFO_MP4,
    OUTRO_MP3,
    get_series,
    resolve_series_vtuber_clips,
    validate_asset_dedup,
    validate_branding_rules,
    validate_laomo_pacing,
    validate_script_rules,
)
from .series_studio_renderers import (
    draw_fitted_text_box,
    load_font,
    nan_safe_envelope,
    render_bitdog_talks_stage_frame,
    render_celebrity_interview_frame,
    render_miaodong_couplet_studio_frame,
    render_weekly_report_dashboard_frame,
    resolve_cjk_font,
)

FPS = 30
SR = 48000
MAIN_W, MAIN_H = 1920, 1080
SHORTS_W, SHORTS_H = 1080, 1920

NATURAL_SUBSCRIBE_CTAS: dict[str, str] = {
    "daily_morning": "如果你每天都想花十分鐘掌握幣圈關鍵資金動向，記得訂閱幣圈報報並開啟小鈴鐺。",
    "crypto_weekly": "每週一我們都會把上週大事與鏈上資金流一次整理給你，記得訂閱幣圈報報不錯過。",
    "miaodong_crypto": "喜歡這種把複雜幣圈機制講到秒懂的拆解，先幫我們按讚訂閱幣圈報報。",
    "book_deep_dive": "想跟著我們一本一本把經典投資框架讀透，歡迎訂閱幣圈報報並開啟小鈴鐺。",
    "bitcoin_beginner_10": "記得訂閱幣圈報報，跟著比特幣新手 10 堂課一步一步穩穩完成實作。",
    "celebrity_interview_meow": "想每天第一時間看懂華爾街與矽谷大咖訪談對幣圈的真實影響，記得訂閱幣圈報報。",
    "bitdog_talks": "喜歡這種不灌水的硬核鏈上拆解，記得訂閱幣圈報報並開啟小鈴鐺。",
}


def ensure_natural_subscribe_cta(beats: list[dict[str, Any]], series_id: str) -> list[dict[str, Any]]:
    """Ensure at least one natural in-narration subscribe CTA exists in the beat list."""
    full = " ".join(str(b.get("subtitle") or b.get("text") or "") for b in beats)
    if "訂閱" in full or "小鈴鐺" in full:
        return beats
    cta = NATURAL_SUBSCRIBE_CTAS.get(series_id, "記得訂閱幣圈報報並開啟小鈴鐺。")
    out = [dict(b) for b in beats]
    if out:
        idx = min(len(out) - 1, max(0, len(out) // 2))
        prev = str(out[idx].get("subtitle") or out[idx].get("text") or "").strip()
        out[idx]["subtitle"] = f"{prev} {cta}".strip()
    return out


def decode_vtuber_frames(clip_path: Path, n_frames: int, target_w: int, target_h: int) -> list[Image.Image]:
    """Decode n_frames real 30fps RGB frames from a speaker-bound VTuber MP4 clip."""
    vf = f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h},fps={FPS}"
    cmd = [
        "ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", str(clip_path),
        "-vf", vf, "-frames:v", str(max(1, n_frames)),
        "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
    ]
    res = subprocess.run(cmd, check=True, capture_output=True)
    frame_bytes = target_w * target_h * 3
    raw = res.stdout
    frames: list[Image.Image] = []
    for i in range(n_frames):
        start = i * frame_bytes
        chunk = raw[start:start + frame_bytes]
        if len(chunk) < frame_bytes:
            break
        frames.append(Image.frombytes("RGB", (target_w, target_h), chunk))
    if not frames:
        raise RuntimeError(f"Decoded 0 frames from VTuber clip {clip_path}")
    while len(frames) < n_frames:
        frames.append(frames[-1])
    return frames


def _write_stereo_wav(wav_path: Path, dur_s: float, cue_hz: float = 220.0) -> None:
    """Generate clean NaN-safe subtle stereo cue/room-tone WAV for smoke/offline builds."""
    n = max(1, int(round(dur_s * SR)))
    t = np.arange(n, dtype=np.float32) / float(SR)
    # Very gentle -36 dB warm tone + soft opening chime so audio stream is genuinely active
    tone = 0.015 * np.sin(2.0 * np.pi * cue_hz * t) * np.exp(-t * 3.5)
    mono = nan_safe_envelope(tone, attack_s=0.02, release_s=0.08, sr=SR)
    pcm = np.clip(mono * 32767.0, -32767.0, 32767.0).astype(np.int16)
    stereo = np.stack([pcm, pcm], axis=1).tobytes()
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(stereo)


def _encode_frames_to_mp4(frames_np: Sequence[np.ndarray], audio_wav: Path, out_mp4: Path, w: int, h: int) -> None:
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "pipe:0",
        "-i", str(audio_wav),
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
        "-shortest", "-movflags", "+faststart", str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for fr in frames_np:
            proc.stdin.write(np.ascontiguousarray(fr, dtype=np.uint8).tobytes())
    except BrokenPipeError:
        pass
    finally:
        proc.stdin.close()
    err = proc.stderr.read() if proc.stderr else b""
    if proc.stderr:
        proc.stderr.close()
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg encode failed: {err.decode(errors='replace')}")


def _build_fixed_intro_segment(out_mp4: Path, dur_s: float) -> None:
    """Build native 16:9 fixed channel intro segment from info.mp4 + info.mp3."""
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-i", str(INFO_MP4), "-i", str(INFO_MP3),
        "-t", f"{dur_s:.2f}",
        "-vf", f"scale={MAIN_W}:{MAIN_H}:force_original_aspect_ratio=decrease,pad={MAIN_W}:{MAIN_H}:(ow-iw)/2:(oh-ih)/2,fps={FPS},format=yuv420p",
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
        "-shortest", str(out_mp4),
    ]
    subprocess.run(cmd, check=True)


def _build_native_16x9_outro_segment(series_title_zh: str, out_mp4: Path, dur_s: float, font_path: str) -> None:
    """Build native 1920x1080 16:9 brand outro paired with signature outro.mp3 (NEVER 9:16)."""
    img = Image.new("RGB", (MAIN_W, MAIN_H), (10, 15, 26))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, MAIN_W, 8), fill=(242, 153, 74))
    d.rounded_rectangle((120, 140, 1800, 940), radius=30, fill=(18, 27, 45), outline=(242, 153, 74), width=4)
    d.text((960, 290), "幣圈報報｜以太喵 × 比特汪", font=load_font(font_path, 72), fill=(254, 240, 138), anchor="mm")
    draw_fitted_text_box(d, (240, 380, 1680, 500), f"{series_title_zh} · 感謝收看！請訂閱、按讚、分享、開啟小鈴鐺", font_path, fill=(248, 250, 252), start_size=42, min_size=24, max_lines=2)
    # End-screen safe placeholders (16:9 YouTube End Screen geometry)
    d.rounded_rectangle((220, 560, 860, 860), radius=20, fill=(12, 19, 34), outline=(56, 189, 248), width=3)
    d.text((540, 710), "推薦下一集", font=load_font(font_path, 34), fill=(148, 163, 184), anchor="mm")
    d.rounded_rectangle((1060, 560, 1700, 860), radius=20, fill=(12, 19, 34), outline=(245, 158, 11), width=3)
    d.text((1380, 710), "完整播放清單", font=load_font(font_path, 34), fill=(148, 163, 184), anchor="mm")

    outro_png = out_mp4.with_suffix(".png")
    img.save(outro_png)
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-loop", "1", "-t", f"{dur_s:.2f}", "-i", str(outro_png),
        "-i", str(OUTRO_MP3), "-t", f"{dur_s:.2f}",
        "-map", "0:v:0", "-map", "1:a:0",
        "-vf", f"fps={FPS},format=yuv420p",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
        "-shortest", str(out_mp4),
    ]
    subprocess.run(cmd, check=True)


def probe_video_info(mp4_path: Path) -> dict[str, Any]:
    """Inspect rendered MP4 streams with ffprobe."""
    cmd = [
        "ffprobe", "-v", "error", "-show_entries",
        "stream=codec_type,width,height,r_frame_rate:format=duration",
        "-of", "json", str(mp4_path),
    ]
    out = subprocess.check_output(cmd, text=True)
    data = json.loads(out)
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
    fps_s = str(v.get("r_frame_rate", "0/1"))
    num, den = (int(x) for x in fps_s.split("/")) if "/" in fps_s else (int(float(fps_s)), 1)
    return {
        "width": int(v.get("width", 0)),
        "height": int(v.get("height", 0)),
        "fps": round(num / max(1, den), 2),
        "has_audio": bool(a),
        "duration_s": round(float(data.get("format", {}).get("duration", 0.0)), 2),
    }


def _render_series_studio_frame(series_id: str, vtuber_img: Image.Image, beat: dict[str, Any], font_path: str) -> np.ndarray:
    spec = get_series(series_id)
    title = str(beat.get("title") or f"{spec.title_zh}｜30fps 雙主播＋v2.9 視覺引擎")
    sub = str(beat.get("subtitle") or NATURAL_SUBSCRIBE_CTAS[series_id])
    if series_id == "miaodong_crypto":
        couplets = beat.get("couplets") or {"top": "穩住別慌", "right": "散戶割肉心發涼", "left": "巨鯨冷錢包滿倉"}
        return render_miaodong_couplet_studio_frame(title, sub, couplets, vtuber_img=vtuber_img, font_path=font_path)
    if series_id == "celebrity_interview_meow":
        return render_celebrity_interview_frame(
            headline=title,
            guest_credit=str(beat.get("guest_credit") or "Caitlin Long · Custodia Bank · 2026"),
            impact_summary=str(beat.get("impact_summary") or "• 好處：機構託管合規推進\n• 壞處：短期仍受美元流動性牽制\n• 因果標示：時間重合，尚未證實單一因果"),
            bilingual_zh=sub,
            bilingual_en=str(beat.get("bilingual_en") or "Real liquidity shifts happen while most investors are still waiting."),
            vtuber_img=vtuber_img,
            font_path=font_path,
        )
    if series_id == "bitdog_talks":
        return render_bitdog_talks_stage_frame(
            headline=title,
            kpi_pill=str(beat.get("kpi_pill") or "核心結論：單日雜訊不代表趨勢，18 天淨流向才是真相"),
            subtitle=sub,
            credit=str(beat.get("credit") or "Source: On-Chain & ETF Flow Data"),
            vtuber_img=vtuber_img,
            font_path=font_path,
        )
    return render_weekly_report_dashboard_frame(
        week_label=str(beat.get("week_label") or "2026 W52"),
        chapter_title=title,
        metrics=(
            ("BTC 核心價位", "$87,420", "量縮築底，長線籌碼鎖定"),
            ("現貨 ETF 淨流", "-$17.0 億", "18 日結構性換手觀察"),
            ("恐懼貪婪指數", "24（恐懼）", "紀律分批，拒絕追高殺低"),
        ),
        subtitle=sub,
        dual_vtuber_img=vtuber_img,
        font_path=font_path,
    )



def validate_broll_declaration(payload):
    """Hub §30-107/§31：builder 引用 B-roll skill，episode 帶
    broll_evidence{cuts,line} 或 broll_cuts 時即時複驗，壞切當場擋。
    無宣告回傳 None（預製片不回溯；新製作必附，quality_gate 兜底）。"""
    if not isinstance(payload, dict):
        return None
    ev = payload.get("broll_evidence") or {}
    cuts = ev.get("cuts") if isinstance(ev, dict) else None
    cuts = cuts or payload.get("broll_cuts")
    if not cuts:
        return None
    line = (ev.get("line") if isinstance(ev, dict) else "") or payload.get("broll_line", "")
    from scripts.broll_skill import declare_broll
    result = declare_broll({}, cuts, line)
    if payload.get("layout_evidence"):
        from scripts.layout_occlusion_gate import declare_layout
        declare_layout(payload["layout_evidence"])
    return result


def build_series_main_mp4(
    series_id: str,
    out_mp4: Path,
    episode_data: dict[str, Any] | None = None,
    fast_smoke: bool = False,
) -> dict[str, Any]:
    """Render a real 1920x1080 @ 30fps branded MP4 with real 30fps VTuber clips & fixed 16:9 intro/outro."""
    spec = get_series(series_id)
    clips = resolve_series_vtuber_clips(series_id)
    font_path = resolve_cjk_font()

    # Pre-build guardrails
    errs = validate_branding_rules(MAIN_W, MAIN_H, "media/branding.py::main_outro.mp4", intro_after_hook_s=8.0)
    if spec.uses_laomo:
        errs.extend(validate_laomo_pacing(spec.laomo_rate))

    ep = episode_data or {}
    validate_broll_declaration(ep)  # Hub §31
    couplets = ep.get("couplets") or ({"top": "穩住別慌", "right": "散戶割肉心發涼", "left": "巨鯨冷錢包滿倉"} if spec.uses_couplets else None)
    beats = list(ep.get("beats") or [
        {"title": f"{spec.title_zh}｜關鍵訊號與鏈上真相", "subtitle": NATURAL_SUBSCRIBE_CTAS[series_id], "couplets": couplets},
    ])
    beats = ensure_natural_subscribe_cta(beats, series_id)
    full_text = "\n".join(str(b.get("subtitle") or b.get("text") or "") for b in beats)
    errs.extend(validate_script_rules(series_id, full_text, couplets=couplets))
    dedup = validate_asset_dedup([str(b["asset"]) for b in beats if b.get("asset")])
    if not dedup["ok"]:
        errs.append(f"Asset dedup/safety failed: {dedup}")
    if errs:
        raise ValueError(f"[{series_id}] Pre-build QA failed: {errs}")

    # Pick primary real 30fps VTuber clip for this series
    primary_clip = next(iter(clips.values()))
    hook_s = 1.0 if fast_smoke else 6.0
    intro_s = 1.0 if fast_smoke else 10.0
    body_s = 1.0 if fast_smoke else 6.0
    outro_s = 1.0 if fast_smoke else 12.0

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"series_{series_id}_") as td:
        td_p = Path(td)
        hook_frames_n = max(1, int(round(hook_s * FPS)))
        body_frames_n = max(1, int(round(body_s * FPS)))
        vtuber_frames = decode_vtuber_frames(primary_clip, hook_frames_n + body_frames_n, 820, 760)

        # 1. Cold-open hook segment (real 30fps VTuber composited)
        hook_seg = td_p / "01_hook.mp4"
        hook_wav = td_p / "01_hook.wav"
        _write_stereo_wav(hook_wav, hook_s, cue_hz=260.0)
        hook_imgs = [_render_series_studio_frame(series_id, vtuber_frames[i], beats[0], font_path) for i in range(hook_frames_n)]
        _encode_frames_to_mp4(hook_imgs, hook_wav, hook_seg, MAIN_W, MAIN_H)

        # 2. Fixed 16:9 channel intro (info.mp4 + info.mp3) placed right after cold-open hook
        intro_seg = td_p / "02_fixed_intro.mp4"
        _build_fixed_intro_segment(intro_seg, intro_s)

        # 3. Main body segment (real 30fps VTuber composited)
        body_seg = td_p / "03_body.mp4"
        body_wav = td_p / "03_body.wav"
        _write_stereo_wav(body_wav, body_s, cue_hz=220.0)
        body_beat = beats[-1]
        body_imgs = [_render_series_studio_frame(series_id, vtuber_frames[hook_frames_n + i], body_beat, font_path) for i in range(body_frames_n)]
        _encode_frames_to_mp4(body_imgs, body_wav, body_seg, MAIN_W, MAIN_H)

        # 4. Native 16:9 fixed channel outro (outro.mp3 + 1920x1080 outro frame)
        outro_seg = td_p / "04_fixed_outro.mp4"
        _build_native_16x9_outro_segment(spec.title_zh, outro_seg, outro_s, font_path)

        # 5. Concat seamlessly into final 1080p30 MP4
        concat_txt = td_p / "concat.txt"
        concat_txt.write_text(
            "\n".join(f"file '{p}'" for p in (hook_seg, intro_seg, body_seg, outro_seg)) + "\n",
            encoding="utf-8",
        )
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt),
             "-c", "copy", "-movflags", "+faststart", str(out_mp4)],
            check=True,
        )

    info = probe_video_info(out_mp4)
    if info["width"] != MAIN_W or info["height"] != MAIN_H or not info["has_audio"]:
        raise RuntimeError(f"[{series_id}] Post-build MP4 verification failed: {info}")
    return {
        "series_id": series_id,
        "out_mp4": str(out_mp4),
        "vtuber_clip": primary_clip.name,
        "branding": {"intro": "info.mp4+info.mp3", "outro": "native_16x9+outro.mp3"},
        "probe": info,
    }


def build_series_companion_shorts_mp4(
    series_id: str,
    out_mp4: Path,
    headline: str | None = None,
    fast_smoke: bool = False,
) -> dict[str, Any]:
    """Render a real 1080x1920 @ 30fps 9:16 Companion Traffic Shorts MP4 with real 30fps VTuber."""
    spec = get_series(series_id)
    clips = resolve_series_vtuber_clips(series_id)
    primary_clip = next(iter(clips.values()))
    font_path = resolve_cjk_font()
    dur_s = 1.5 if fast_smoke else 35.0
    n_frames = max(1, int(round(dur_s * FPS)))
    vtuber_frames = decode_vtuber_frames(primary_clip, n_frames, 960, 960)
    hook_text = headline or f"{spec.title_zh}｜為什麼市場總是反著走？30 秒看懂關鍵數據"
    cta_text = "點擊下方相關影片看完整長片 · 訂閱幣圈報報"

    rendered: list[np.ndarray] = []
    for vf in vtuber_frames:
        canvas = Image.new("RGB", (SHORTS_W, SHORTS_H), (10, 15, 26))
        d = ImageDraw.Draw(canvas)
        d.rectangle((0, 0, SHORTS_W, 10), fill=(242, 153, 74))
        d.rounded_rectangle((60, 80, 480, 146), radius=16, fill=(242, 153, 74))
        d.text((270, 113), f"幣圈報報 · {spec.title_zh}", font=load_font(font_path, 28), fill=(15, 23, 42), anchor="mm")
        draw_fitted_text_box(d, (60, 180, 1020, 450), hook_text, font_path, fill=(254, 240, 138), start_size=56, min_size=30, max_lines=4)
        canvas.paste(vf, (60, 480))
        d.rounded_rectangle((60, 480, 1020, 1440), radius=24, outline=(56, 189, 248), width=5)
        d.rounded_rectangle((60, 1490, 1020, 1650), radius=20, fill=(20, 30, 50), outline=(250, 204, 21), width=3)
        draw_fitted_text_box(d, (90, 1510, 990, 1630), cta_text, font_path, fill=(255, 255, 255), start_size=34, min_size=20, max_lines=2)
        rendered.append(np.asarray(canvas))

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"shorts_{series_id}_") as td:
        wav = Path(td) / "shorts.wav"
        _write_stereo_wav(wav, dur_s, cue_hz=310.0)
        _encode_frames_to_mp4(rendered, wav, out_mp4, SHORTS_W, SHORTS_H)

    info = probe_video_info(out_mp4)
    if info["width"] != SHORTS_W or info["height"] != SHORTS_H or not info["has_audio"]:
        raise RuntimeError(f"[{series_id}] Shorts verification failed: {info}")
    return {
        "series_id": series_id,
        "shorts_mp4": str(out_mp4),
        "vtuber_clip": primary_clip.name,
        "probe": info,
    }
