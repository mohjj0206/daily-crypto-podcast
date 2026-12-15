"""本機實幀量測：不看程式自報，用真實畫面量。

量測項目（對應 14 項驗收的視覺部分）：
- 平均/最低亮度（正文平均 ≥40、最低幀 ≥10；品牌片頭片尾深色底另計）
- 空框秒數（低標準差近乎純色幀）
- 近靜止比例（相鄰秒幀差極小）
- 素材占比（依幕計畫：真實影片+照片 ≥60%、圖表不連續）
- 數字一致性（幕上數字必須是該幕旁白抽到的數字子集）
- 文字不遮主體（compose metadata 幾何檢查）
"""
from __future__ import annotations

import os
import subprocess
import tempfile

from PIL import Image


def _sample_frames(video_path, fps=1, width=320):
    """以 fps 取樣縮小幀，回傳 [(t, PIL.Image)]。"""
    with tempfile.TemporaryDirectory(prefix="scene_verify_") as tmp:
        pattern = os.path.join(tmp, "f%05d.png")
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", video_path,
             "-vf", f"fps={fps},scale={width}:-1", pattern],
            check=True, capture_output=True, text=True)
        frames = []
        for i, name in enumerate(sorted(os.listdir(tmp))):
            im = Image.open(os.path.join(tmp, name)).convert("L")
            frames.append((i / fps, im.copy()))
        return frames


def _luma_stats(im):
    px = list(im.getdata())
    mean = sum(px) / len(px)
    var = sum((p - mean) ** 2 for p in px) / len(px)
    return mean, var ** 0.5


def measure_video(video_path, *, body_start=0.0, body_end=None):
    """實幀量測整支影片；body 區間外（品牌片頭片尾）分開報告。"""
    frames = _sample_frames(video_path)
    if not frames:
        return {"error": "no_frames_sampled"}
    rows = []
    prev = None
    for t, im in frames:
        mean, std = _luma_stats(im)
        diff = None
        if prev is not None and prev.size == im.size:
            a, b = list(prev.getdata()), list(im.getdata())
            diff = sum(abs(x - y) for x, y in zip(a, b)) / len(a)
        rows.append({"t": t, "luma": mean, "std": std, "diff": diff})
        prev = im
    body = [r for r in rows
            if r["t"] >= body_start and (body_end is None or r["t"] < body_end)]
    def agg(rs):
        if not rs:
            return {}
        return {
            "frames": len(rs),
            "avg_luma": round(sum(r["luma"] for r in rs) / len(rs), 2),
            "min_luma": round(min(r["luma"] for r in rs), 2),
            "empty_seconds": sum(1 for r in rs if r["std"] < 8),
            "near_static_seconds": sum(
                1 for r in rs if r["diff"] is not None and r["diff"] < 1.0),
        }
    result = {"all": agg(rows), "body": agg(body)}
    b = result["body"]
    result["checks"] = {
        "body_avg_luma_ge_40": b.get("avg_luma", 0) >= 40,
        "body_min_luma_ge_10": b.get("min_luma", 0) >= 10,
        "body_empty_seconds_zero": b.get("empty_seconds", 1) == 0,
    }
    return result


def check_scene_plan(scenes):
    """幕計畫約束檢查（占比/不連續/第一幕/文字不遮主體/數字一致）。"""
    total = sum(float(s["duration_sec"]) for s in scenes) or 1.0
    # 真實素材只算真的有素材的幕（needs_material 降級幕不算，誠實占比）
    real = sum(float(s["duration_sec"]) for s in scenes
               if s["scene_type"] in ("video", "photo") and s.get("asset_id"))
    asset_usage: dict[str, int] = {}
    for s in scenes:
        if s.get("asset_id"):
            asset_usage[s["asset_id"]] = asset_usage.get(s["asset_id"], 0) + 1
    duplicate_assets = sorted(a for a, c in asset_usage.items() if c > 1)
    chart = sum(float(s["duration_sec"]) for s in scenes
                if s["scene_type"] in ("chart", "bignum"))
    consecutive_chart = any(
        scenes[i]["scene_type"] in ("chart", "bignum")
        and scenes[i + 1]["scene_type"] in ("chart", "bignum")
        for i in range(len(scenes) - 1))
    # 版型多樣性（Mo 2026-12-15）：chart/bignum 全進呈現輪替、
    # 同集組合不重複、白底關鍵數字單一版型至多 1 次、連續卡上限。
    card_scenes = [sc for sc in scenes
                   if sc["scene_type"] in ("chart", "bignum")]
    combos = [(sc.get("presentation") or {}).get("combo")
              for sc in card_scenes]
    plain_bignum = sum(1 for c in combos if not c)
    max_card_run = run = 0
    for sc in scenes:
        run = run + 1 if sc["scene_type"] in ("chart", "bignum") else 0
        max_card_run = max(max_card_run, run)
    overlaps = [i for i, s in enumerate(scenes)
                if (s.get("compose_meta") or {}).get("text_overlaps_subject")]
    number_violations = []
    for i, s in enumerate(scenes):
        shown = {str(n.get("label_zh")) for n in s.get("shown_numbers") or []}
        spoken = {str(n.get("label_zh")) for n in s.get("numbers") or []}
        extra = shown - spoken
        if extra:
            number_violations.append({"scene": i, "extra": sorted(extra)})
    return {
        "scene_count": len(scenes),
        "body_seconds": round(total, 2),
        "real_material_ratio": round(real / total, 4),
        "chart_ratio": round(chart / total, 4),
        "asset_usage": asset_usage,
        "duplicate_assets": duplicate_assets,
        "checks": {
            "real_material_ge_60pct": real / total >= 0.60,
            "no_consecutive_charts": not consecutive_chart,
            "first_scene_real": bool(scenes)
            and scenes[0]["scene_type"] in ("video", "photo"),
            "no_text_over_subject": not overlaps,
            "numbers_subset_of_narration": not number_violations,
            # Mo 2026-12-15：同一素材一集只用一次
            "no_duplicate_assets": not duplicate_assets,
            "presentation_coverage_100pct": plain_bignum == 0,
            "presentation_combos_distinct": len(combos) == len(set(combos)),
            "plain_bignum_le_1": plain_bignum <= 1,
            "max_consecutive_card_run_le_2": max_card_run <= 2,
        },
        "presentation_combos": combos,
        "distinct_presentation_combos": len(set(c for c in combos if c)),
        "plain_bignum_count": plain_bignum,
        "max_consecutive_card_run": max_card_run,
        "text_overlap_scenes": overlaps,
        "number_violations": number_violations,
    }
