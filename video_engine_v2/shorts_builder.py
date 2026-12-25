"""Programmatic 9:16 Vertical YouTube Shorts Companion Generator (1080x1920, 30fps, -14 LUFS).

Zero extra AI compute: automatically extracts the day's strongest hook / data conflict /
相聲 punchline window (30-45s) from the rendered main episode + timeline.json, reframes the
FULL 16:9 frame cleanly (1080x608, zero horizontal clipping!) over a blurred vertical ambient
canvas with bold top hook banner & bottom full-episode CTA, normalizes audio to -14 LUFS,
and produces a QA report + portrait contact sheet.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from .pipeline import audit_video
from .text_tracks import normalize_display_text


def _escape_drawtext(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "")
        .replace("%", "\\%")
    )


def select_best_shorts_window(
    timeline: dict[str, Any],
    target_min_s: float = 32.0,
    target_max_s: float = 44.0,
    preferred_shots: list[str] | None = None,
) -> tuple[float, float, list[str]]:
    """Select a continuous 32-44s high-energy window from timeline.json."""
    shots = timeline.get("shots", [])
    if not shots:
        return 0.0, target_min_s, []

    if preferred_shots:
        picked = [s for s in shots if s["id"] in preferred_shots]
        if picked:
            t0 = float(picked[0]["start"])
            t1 = min(float(picked[-1]["end"]), t0 + target_max_s)
            return round(t0, 3), round(t1, 3), [s["id"] for s in picked]

    start_idx = 0
    for i, s in enumerate(shots):
        if s.get("kind") == "brand_intro":
            start_idx = min(i + 1, len(shots) - 1)
            break

    t0 = float(shots[start_idx]["start"])
    t1 = t0
    used_ids: list[str] = []
    for s in shots[start_idx:]:
        if s.get("kind") in ("brand_intro", "channel_outro"):
            break
        cand_end = float(s["end"])
        if cand_end - t0 <= target_max_s:
            t1 = cand_end
            used_ids.append(s["id"])
        else:
            if t1 - t0 < target_min_s:
                t1 = t0 + min(target_max_s, max(target_min_s, 38.0))
                used_ids.append(s["id"])
            break

    if t1 - t0 < 15.0:
        t0 = 0.0
        t1 = min(float(timeline.get("total_dur", 36.0)), target_max_s)
    return round(t0, 3), round(t1, 3), used_ids


def make_portrait_contact_sheet(mp4_path: Path, out_jpg: Path, cols: int = 4, rows: int = 2) -> Path:
    probe = json.loads(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(mp4_path)]).decode("utf-8")
    )
    dur = float(probe["format"]["duration"])
    fps_val = max(0.05, (cols * rows) / max(dur, 1.0))
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(mp4_path),
            "-vf", f"fps={fps_val:.5f},scale=270:480,tile={cols}x{rows}",
            "-frames:v", "1", "-q:v", "3", str(out_jpg),
        ],
        check=True,
    )
    return out_jpg


def build_companion_short(
    main_mp4: str | Path,
    timeline_json: str | Path,
    out_mp4: str | Path,
    hook_title: str = "幣圈報報｜今日最強數據反差",
    hook_sub: str = "今日關鍵數據一次看懂",
    cta_text: str = "完整 5 分鐘深度解析請點左下角正片 ▶",
    contact_sheet_path: str | Path | None = None,
    preferred_shots: list[str] | None = None,
) -> dict[str, Any]:
    """Render a 1080x1920 @ 30fps (-14 LUFS) vertical YouTube Shorts traffic-driver with zero clipping."""
    main_path = Path(main_mp4)
    tl = json.loads(Path(timeline_json).read_text(encoding="utf-8"))
    out_path = Path(out_mp4)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    t0, t1, used_ids = select_best_shorts_window(tl, preferred_shots=preferred_shots)
    dur = max(15.0, round(t1 - t0, 3))

    font = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
    if not os.path.exists(font):
        font = "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"

    esc_title = _escape_drawtext(hook_title)
    esc_sub = _escape_drawtext(hook_sub)
    esc_cta = _escape_drawtext(cta_text)

    # Zero-clipping 9:16 composition:
    # - Blurred ambient background from the source video (1080x1920)
    # - Full 16:9 action frame scaled cleanly to 1080x608 centered at y=640 (preserves 100% of hosts, tickers & subtitles!)
    # - Bold top hook header + glowing cyan/gold divider rails + bottom full-episode CTA
    filter_complex = (
        "[0:v]split=2[bg_in][fg_in];"
        "[bg_in]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=28:8,eq=brightness=-0.30:saturation=1.15[bg];"
        "[fg_in]scale=1080:608:flags=lanczos[fg];"
        "[bg][fg]overlay=0:640[comp];"
        f"[comp]drawbox=x=0:y=634:w=1080:h=6:color=0x38bdf8@0.95:t=fill,"
        f"drawbox=x=0:y=1248:w=1080:h=6:color=0xfacc15@0.95:t=fill,"
        f"drawtext=fontfile={font}:text='{esc_title}':fontcolor=0x38bdf8:fontsize=54:x=(w-text_w)/2:y=265:shadowcolor=black@0.95:shadowx=4:shadowy=4,"
        f"drawtext=fontfile={font}:text='{esc_sub}':fontcolor=white:fontsize=60:x=(w-text_w)/2:y=385:shadowcolor=black@0.95:shadowx=5:shadowy=5,"
        f"drawtext=fontfile={font}:text='以太喵 × 比特汪 ｜ 相聲級每日快報':fontcolor=0xfacc15:fontsize=40:x=(w-text_w)/2:y=510:shadowcolor=black@0.9:shadowx=3:shadowy=3,"
        f"drawtext=fontfile={font}:text='{esc_cta}':fontcolor=0xfacc15:fontsize=46:x=(w-text_w)/2:y=1380:shadowcolor=black@0.95:shadowx=4:shadowy=4,"
        f"drawtext=fontfile={font}:text='幣圈報報  比特幣  加密貨幣':fontcolor=0x94a3b8:fontsize=36:x=(w-text_w)/2:y=1475:shadowcolor=black@0.9:shadowx=2:shadowy=2,"
        f"fps=30,format=yuv420p[vout]"
    )

    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{t0:.3f}",
            "-i", str(main_path),
            "-t", f"{dur:.3f}",
            "-filter_complex", filter_complex,
            "-map", "[vout]",
            "-map", "0:a:0",
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=8",
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart",
            str(out_path),
        ],
        check=True,
    )

    qa = audit_video(out_path)
    qa["source_window"] = {"start_s": t0, "end_s": round(t0 + dur, 3), "shots": used_ids}
    # 字幕證據生產端（Mo 2026-12-25）：引流 Shorts 字幕是主片
    # 燒入字幕隨 1080x608 框縮放（y640 起），逐 shot 文字取
    # timeline；無文字欄位時證據 scenes 空、閘門誠實擋公開，
    # 不編造。frame_checks 未逐張填寫前 reasons 非空。
    import sys as _sys
    _sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from media.subtitle_evidence import write_subtitle_evidence
    _sub_scenes = []
    for _shot in tl.get("shots", []):
        _text = (_shot.get("subtitle_text") or _shot.get("subtitle")
                 or _shot.get("narration_text")
                 or _shot.get("narration") or _shot.get("text") or "")
        _start = max(float(_shot.get("start", 0)) - t0, 0.0)
        _end = min(float(_shot.get("end", 0)) - t0, dur)
        if _end <= 0 or _start >= dur or not str(_text).strip():
            continue
        _sub_scenes.append({
            "scene": _shot.get("id"),
            "start_seconds": round(_start, 3),
            "end_seconds": round(_end, 3),
            "narration_text": str(_text),
            "subtitle_text": str(_text),
            "subtitle_source": "main_burned_scaled",
            "subtitle_bbox": [120/1920, (640+608*0.88)/1920,
                              1800/1920, 1248/1920],
            "font_size_px": round(54 * 1080 / 1920),
            "line_count": 1,
        })
    _evidence_path = out_path.parent / "subtitle_evidence.json"
    _ev, _reasons = write_subtitle_evidence(
        str(_evidence_path), _sub_scenes, duration_seconds=dur,
        frame_width=1080, frame_height=1920,
        layout={"reserved_zone": [0.02, (640+608*0.80)/1920,
                                  0.98, 1248/1920]},
        pipeline="shorts_funnel")
    qa["subtitle_evidence_path"] = str(_evidence_path)
    qa["subtitle_gate_reasons"] = _reasons
    if contact_sheet_path:
        make_portrait_contact_sheet(out_path, Path(contact_sheet_path), cols=4, rows=2)
        qa["contact_sheet"] = str(contact_sheet_path)
    return qa


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser(description="Build 9:16 companion YouTube Shorts from a rendered episode")
    ap.add_argument("--main-mp4", required=True)
    ap.add_argument("--timeline", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--episode", default=None, help="Optional episode JSON for hook title/sub/CTA")
    ap.add_argument("--contact-sheet", default=None)
    args = ap.parse_args()

    hook_title = "幣圈報報｜今日最強數據反差"
    hook_sub = "今日關鍵數據一次看懂"
    cta = "完整日報解析請點左下角正片 ▶"
    preferred = None
    if args.episode:
        ep = json.loads(Path(args.episode).read_text(encoding="utf-8"))
        hook_title = normalize_display_text(ep.get("shorts_hook_title", hook_title))
        hook_sub = normalize_display_text(ep.get("shorts_hook_sub", hook_sub))
        cta = normalize_display_text(ep.get("shorts_cta", cta))
        preferred = ep.get("shorts_preferred_shots")

    qa = build_companion_short(
        main_mp4=args.main_mp4,
        timeline_json=args.timeline,
        out_mp4=args.out,
        hook_title=hook_title,
        hook_sub=hook_sub,
        cta_text=cta,
        contact_sheet_path=args.contact_sheet,
        preferred_shots=preferred,
    )
    print(json.dumps(qa, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
