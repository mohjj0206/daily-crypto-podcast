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


# 照片幕佔比上限（Mo 2026-12-16 18:39 正式產出斷言）：照片幕依設計
# 靜態全幅（真實照片不推近），佔比過高整片靜態感。真實素材目標
# >=60% 中，照片至多 45%（其餘由影片幕與技巧簡報幕承擔動態），
# 超限正式模式擋公開、test mode 警告。
PHOTO_MAX_RATIO = 0.45


def presentation_gate_reasons(scenes, violations=None, asset_history=None,
                              presentation_history=None, today_str=None):
    """正式產出三斷言（Mo 2026-12-16）：回傳擋公開理由 list，空=通過。

    1. presentation 覆蓋率 100%：chart/bignum 幕全用技巧，
       無技巧的圖卡縮放不准進正式版。
    2. photo 幕時長佔比 <= PHOTO_MAX_RATIO。
    3. planner violations 非空即擋（不再只印 log）。
    """
    reasons = []
    card = [s for s in scenes if s["scene_type"] in ("chart", "bignum")]
    missing = [i for i, s in enumerate(scenes)
               if s["scene_type"] in ("chart", "bignum")
               and not (s.get("presentation") or {}).get("combo")]
    if missing:
        reasons.append(
            f"presentation_coverage_below_100pct:scenes={missing}"
            f"({len(card) - len(missing)}/{len(card)})")
    # 可見技巧覆蓋率閘門（2026-12-22 整片審計：57 場僅 2 場
    # presentation、55 場 None，技巧輪替沒發生卻 publish_ready）：
    # 數據幕（有數字）必有可見技巧（presentation 或 overlay），
    # 全片可見技巧覆蓋率至少 80%，不足擋公開。
    def _visible(sc):
        return bool((sc.get("presentation") or {}).get("combo")
                    or sc.get("overlay_techniques"))
    data_missing = [i for i, sc in enumerate(scenes)
                    if sc.get("numbers") and not _visible(sc)]
    if data_missing:
        reasons.append(
            f"data_scene_without_visible_technique:scenes={data_missing}")
    if scenes:
        coverage = sum(1 for sc in scenes if _visible(sc)) / len(scenes)
        if coverage < 0.8:
            reasons.append(
                f"visible_technique_coverage_below_80pct:"
                f"{coverage:.2f}({sum(1 for sc in scenes if _visible(sc))}"
                f"/{len(scenes)})")
    # 標題截斷/重複檢查：text_spec 標題是 slide_title 的截斷
    # 前綴且切在數字中間（「入4,783萬」→「入4,78」），或標題
    # 相鄰重複詞（「選擇權選擇權」），擋公開。
    import re as _re
    for i, sc in enumerate(scenes):
        slide_title = str(sc.get("slide_title") or "")
        shown_title = str((sc.get("text_spec") or {}).get("title") or "")
        if slide_title and shown_title and shown_title != slide_title \
                and slide_title.startswith(shown_title) \
                and _re.search(r"\d$", shown_title):
            reasons.append(f"title_truncated_mid_number:scene={i}")
        for title in (slide_title, shown_title):
            if any(title[j:j + n] == title[j + n:j + 2 * n]
                   for n in range(2, 7)
                   for j in range(max(0, len(title) - 2 * n + 1))):
                reasons.append(f"repeated_phrase_title:scene={i}")
                break
    total = sum(float(s["duration_sec"]) for s in scenes) or 1.0
    photo = sum(float(s["duration_sec"]) for s in scenes
                if s["scene_type"] == "photo")
    if photo / total > PHOTO_MAX_RATIO:
        reasons.append(
            f"photo_ratio_above_max:{photo / total:.2f}>{PHOTO_MAX_RATIO}")
    # 4. 意義標籤（Mo 2026-12-18）：圖卡/overlay 每行數字必須有
    # 意義標籤，裸數字行（BTC 2.816億、1.379億、數量 45,931顆）
    # 擋公開。text_spec 行格式「意義 數字」，以行首是否為數字/
    # 資產代號判定；presentation series label 不得為泛用詞。
    # 共用閘門（media/meaning_gate.py）：所有 GitHub 產線同一套判定。
    from media.meaning_gate import card_reasons
    bad = [i for i, sc in enumerate(scenes) if card_reasons(sc)]
    if bad:
        reasons.append(
            f"meaningless_number_lines:scenes={sorted(set(bad))}")
    for v in violations or []:
        reasons.append(f"planner_violation:{v}")
    # 5. 素材/版型跨集重疊率（Mo 2026-12-18）：跟近 3 集太像
    # （素材天天同一批、版型固定）擋公開，test 只警告由上層裁決。
    from media.material_system import overlap_gate_reasons
    reasons.extend(overlap_gate_reasons(
        [s["asset_id"] for s in scenes if s.get("asset_id")],
        [(s.get("presentation") or {}).get("combo") for s in scenes
         if (s.get("presentation") or {}).get("combo")],
        asset_history, presentation_history, today_str=today_str))
    return reasons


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
    photo = sum(float(s["duration_sec"]) for s in scenes
                if s["scene_type"] == "photo")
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
        "photo_ratio": round(photo / total, 4),
        "photo_max_ratio": PHOTO_MAX_RATIO,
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
            "visible_technique_coverage_ge_80pct": (
                sum(1 for sc in scenes
                    if sc.get("presentation")
                    or sc.get("overlay_techniques"))
                / len(scenes) >= 0.8 if scenes else True),
            "data_scenes_have_visible_technique": all(
                sc.get("presentation") or sc.get("overlay_techniques")
                for sc in scenes if sc.get("numbers")),
            "photo_ratio_le_max": photo / total <= PHOTO_MAX_RATIO,
            "presentation_combos_distinct": len(combos) == len(set(combos)),
            "plain_bignum_le_1": plain_bignum <= 1,
            "max_consecutive_card_run_le_2": max_card_run <= 2,
        },
        "visible_technique_scenes": sum(
            1 for sc in scenes
            if sc.get("presentation") or sc.get("overlay_techniques")),
        "presentation_combos": combos,
        "distinct_presentation_combos": len(set(c for c in combos if c)),
        "plain_bignum_count": plain_bignum,
        "max_consecutive_card_run": max_card_run,
        "text_overlap_scenes": overlaps,
        "number_violations": number_violations,
    }
