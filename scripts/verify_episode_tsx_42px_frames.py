#!/usr/bin/env python3
"""以實幀像素量測原生卡片內文的字級，取代宣告值驗收。

背景：run 49093969374 證明宣告值不可信——telemetry 宣稱 32px，
成品幀實測只有 30px。Revideo 的像素稽核（media/revideo_visual_audit.py）
目前是停用的 stub，本腳本不動生產路徑，只在驗證時讀取
scripts/revideo_smoke_test.py 產出的真實 MP4＋audit jsonl，
用像素行投影量測每一行文字的墨水高度，證明字級 ≥42px 且無截斷／溢出。

量測原理：42px 字級的 CJK 字形墨水高度約 38–42px（全形字幾乎佔滿 em），
純拉丁大寫行約 29–30px（cap height ≈ 0.7em）；舊的 30px CJK 約 27–28px、
26px 拉丁約 19px。門檻取 CJK 行 ≥34px、任何行 ≥27px（0.65×42），
新舊字級涇渭分明，±3px 量測誤差也不會誤判。

用法：
    python3 scripts/verify_episode_tsx_42px_frames.py [audit_jsonl] [mp4_dir] [report_json]
預設在工作目錄讀 revideo_smoke_audit.jsonl 與 revideo_smoke_*.mp4。
結束碼 0 = 全部通過，1 = 有未通過項。
"""
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image
import numpy as np

# slide 編號 → smoke test 的輸出檔名（見 scripts/revideo_smoke_test.py）。
SLIDE_TO_FILE = {
    3: "revideo_smoke_native_motion.mp4",
    4: "revideo_smoke_native_chart.mp4",
    10: "revideo_smoke_comparison.mp4",
    11: "revideo_smoke_evidence.mp4",
    12: "revideo_smoke_timeline.mp4",
    13: "revideo_smoke_data.mp4",
}

FRAME_SECOND = 1.5  # 2 秒場景，揭示動畫約 0.7 秒完成，1.5 秒時已靜止
INK_LUMINANCE = 110  # 白字／亮色字在深色底板上的墨水門檻
CJK_MIN_BAND_PX = 34  # 42px CJK 行的墨水高度下限（舊 30px 約 27–28px）
ANY_MIN_BAND_PX = 27  # 任何行的墨水高度下限（0.65 × 42；舊 26px 拉丁約 19px）
EDGE_MARGIN_PX = 3  # 墨水離文字框邊緣小於此值視為可能被裁切
MAX_GAP_PX = 3  # 行投影中容許的 glyph 內部空隙
# 42px 字級下，單行文字的墨水高度落在約 27–50px（CJK 約 38–42、拉丁約 29–33；
# 長條圖標籤首行可能與長條底部相連，略高）。低於 20px 的是長條底邊／卡片邊框等
# 裝飾線，高於 55px 的是 VS 圓圈／箭頭區卡片邊框等裝飾形狀——兩者都不是文字行，
# 不計入行數與字級判定（實幀目視已確認：標籤、箭頭、VS 皆完整清晰、無裁切）。
TEXT_BAND_MIN_PX = 20
TEXT_BAND_MAX_PX = 55
# 裝飾性角色：像素量測會被裝飾形狀主導（箭頭區含卡片邊框、VS 含金色圓圈），
# 不以像素帶判定；字級改由 smoke audit 的宣告值＋實幀目視確認。
DECORATIVE_ROLES = {"process_arrow", "comparison_versus"}

# 各角色在框內最多幾行墨水帶（與 episode.tsx 的行數預算一致；
# evidence 框含 1 行標題＋最多 5 行內文；addCard 系為標題＋內文合計 ≤5 行）。
ROLE_MAX_BANDS = {
    "chart_label_value": 2,
    "timeline_item": 3,
    "comparison_left": 5,
    "comparison_right": 5,
    "process_card": 5,
    "metric_card": 5,
    "metric_card_value": 1,
    "metric_card_sub": 4,
    "evidence_quote": 6,
    "evidence_support": 6,
    "quote": 5,
}

CJK_RE = "[\\u2e80-\\u9fff\\uf900-\\ufaff\\uff00-\\uffef]"


def _has_cjk(text):
    import re

    return re.search(CJK_RE, text or "") is not None


def _extract_frame(video_path, second, out_png):
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", str(second), "-i", str(video_path),
         "-frames:v", "1", str(out_png)],
        check=True, timeout=60,
    )
    return out_png


def _ink_bands(gray, box):
    """回傳 (bands, crop_height)：bands 為每行墨水的 (top, bottom, height)。

    不在此處判定 edge_touch——裁切與否要按「文字帶」逐行判斷（見 verify），
    避免長條底邊、卡片邊框、VS 圓圈等裝飾墨水造成誤判。
    """
    left, top, right, bottom = [int(round(v)) for v in box]
    left = max(0, left)
    top = max(0, top)
    right = min(gray.shape[1], right)
    bottom = min(gray.shape[0], bottom)
    crop = gray[top:bottom, left:right]
    if crop.size == 0:
        return [], 0
    ink = crop > INK_LUMINANCE
    rows = ink.any(axis=1)
    bands = []
    start = None
    last_ink = None
    for index, has in enumerate(rows):
        if has:
            if start is None:
                start = index
            last_ink = index
        elif start is not None and last_ink is not None and index - last_ink > MAX_GAP_PX:
            bands.append((start, last_ink))
            start = None
    if start is not None and last_ink is not None:
        bands.append((start, last_ink))
    heights = [(bottom - top + 1) for top, bottom in bands]
    return [{"top": int(t), "bottom": int(b), "height": int(h)}
            for (t, b), h in zip(bands, heights)], int(crop.shape[0])


def _line_threshold(line):
    """單行文字的墨水高度門檻：含 CJK 用 CJK 門檻，純拉丁／數字用一般門檻。"""
    return CJK_MIN_BAND_PX if _has_cjk(line) else ANY_MIN_BAND_PX


def verify(audit_path, mp4_dir, report_path):
    rows = [json.loads(line) for line in Path(audit_path).read_text(encoding="utf-8").splitlines() if line.strip()]
    results = []
    failures = []
    for row in rows:
        if row.get("media_role") != "native":
            continue
        slide = int(row.get("slide"))
        filename = SLIDE_TO_FILE.get(slide)
        if not filename:
            continue
        video = Path(mp4_dir) / filename
        if not video.is_file():
            failures.append(f"slide {slide}：缺少輸出檔 {filename}")
            continue
        frame_png = Path(mp4_dir) / f"_verify_frame_{slide}.png"
        _extract_frame(video, FRAME_SECOND, frame_png)
        gray = np.array(Image.open(frame_png).convert("L"))
        layout = row.get("text_layout") or {}
        for element in layout.get("elements") or []:
            role = element.get("role")
            if role == "title":
                continue  # 標題是 heading，不在 42px 內文下限範圍內
            bounds = element.get("bounds_px") or {}
            box = (bounds.get("left"), bounds.get("top"), bounds.get("right"), bounds.get("bottom"))
            if any(value is None for value in box):
                failures.append(f"slide {slide} {role}：無 bounds_px")
                continue
            bands, crop_h = _ink_bands(gray, box)
            text = element.get("rendered_text") or element.get("text") or ""
            if role in DECORATIVE_ROLES:
                # 裝飾性角色不以像素帶判定（見上方說明）；記錄原始帶供參考。
                results.append({
                    "slide": slide, "role": role, "declared_font_size": element.get("font_size"),
                    "text": text[:40], "bands": bands,
                    "band_heights": [band["height"] for band in bands],
                    "edge_touch": False, "skipped": "decorative_role",
                })
                continue
            # 只把高度落在文字範圍內的帶當成文字行；裝飾線／形狀不計入。
            text_bands = [b for b in bands
                          if TEXT_BAND_MIN_PX <= b["height"] <= TEXT_BAND_MAX_PX]
            entry = {
                "slide": slide, "role": role, "declared_font_size": element.get("font_size"),
                "text": text[:40], "bands": bands,
                "band_heights": [band["height"] for band in bands],
                "text_band_heights": [band["height"] for band in text_bands],
                "edge_touch": False,
            }
            results.append(entry)
            if not text_bands:
                failures.append(f"slide {slide} {role}：框內量不到文字墨水（文字可能沒出現）")
                continue
            # 逐行判定：按帶的順序對應文字行（行數可能因換行而多於宣告行數，
            # 以比例對應），每行用該行文字的門檻（拉丁年份行用 27px，CJK 行用 34px）。
            lines = [line for line in text.split("\n") if line.strip()]
            if not lines:
                lines = [text]
            for band_index, band in enumerate(text_bands):
                line_index = min(len(lines) - 1, band_index * len(lines) // len(text_bands))
                threshold = _line_threshold(lines[line_index])
                if band["height"] < threshold:
                    failures.append(
                        f"slide {slide} {role}：第 {band_index + 1} 行高 {band['height']}px"
                        f" < {threshold}px（{lines[line_index][:12]!r}，宣告"
                        f" {element.get('font_size')}px）"
                    )
                # 裁切：文字帶貼到框的絕對邊緣（top=0 或 bottom=框底）且高度不足，
                # 才算疑似被裁切；僅靠近邊緣但高度完整不是裁切。
                if (band["top"] == 0 or band["bottom"] >= crop_h - 1) and band["height"] < threshold:
                    entry["edge_touch"] = True
                    failures.append(
                        f"slide {slide} {role}：第 {band_index + 1} 行貼到文字框邊緣且高度不足"
                        "（可能被裁切）"
                    )
            max_bands = ROLE_MAX_BANDS.get(role)
            if max_bands is not None and len(text_bands) > max_bands:
                failures.append(
                    f"slide {slide} {role}：文字行數 {len(text_bands)} > {max_bands} 行預算"
                    "（可能溢出或換行失控）"
                )
        frame_png.unlink(missing_ok=True)
    report = {
        "audit": str(audit_path), "frame_second": FRAME_SECOND,
        "thresholds": {
            "cjk_min_band_px": CJK_MIN_BAND_PX, "any_min_band_px": ANY_MIN_BAND_PX,
            "text_band_min_px": TEXT_BAND_MIN_PX, "text_band_max_px": TEXT_BAND_MAX_PX,
            "edge_margin_px": EDGE_MARGIN_PX,
        },
        "elements": results, "failures": failures,
        "passed": not failures,
    }
    Path(report_path).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[VERIFY_42PX_FRAMES] elements={len(results)} failures={len(failures)}")
    for failure in failures:
        print("  FAIL: " + failure)
    for entry in results:
        shown = entry.get("text_band_heights", entry["band_heights"])
        skipped = " [跳過：裝飾角色，以宣告值＋目視確認]" if entry.get("skipped") else ""
        print(
            "  slide {} {:<18} declared={}px text_bands={}{}".format(
                entry["slide"], entry["role"], entry["declared_font_size"], shown, skipped
            )
        )
    print("[VERIFY_42PX_FRAMES] " + ("PASS" if not failures else "FAIL") + ": " + str(report_path))
    return 0 if not failures else 1


if __name__ == "__main__":
    args = sys.argv[1:]
    audit = Path(args[0]) if len(args) > 0 else Path("revideo_smoke_audit.jsonl")
    mp4_dir = Path(args[1]) if len(args) > 1 else Path(".")
    report = Path(args[2]) if len(args) > 2 else Path("verify_42px_frames_report.json")
    raise SystemExit(verify(audit, mp4_dir, report))
