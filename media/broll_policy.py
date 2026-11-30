"""跨節目共用 B-Roll 搜尋政策、來源稽核與授權標註。"""

import json
import os


METADATA_RELEVANCE_METHOD = "Pixabay title/tag keyword relevance v1"
VISUAL_SCORE_METHOD = "OpenCLIP ViT-B-32 laion2b_s34b_b79k; 3 sampled frames"
VISUAL_ACCEPTANCE_THRESHOLD = 0.22
PIXABAY_LICENSE_URL = "https://pixabay.com/service/license/"


def fetch_broll_reel(
    engine,
    keywords,
    duration_seconds,
    orientation,
    *,
    clip_seconds=4.0,
    max_clips=6,
    context="B-Roll",
):
    """統一 B-Roll 取得、例外處理與檔案驗證；無素材交由版型做動態備援。"""
    try:
        duration = float(duration_seconds)
    except (TypeError, ValueError):
        print(f"[{context}] 無效的 B-Roll 目標長度：{duration_seconds!r}")
        return None
    if duration <= 0 or not keywords:
        print(f"[{context}] 缺少有效搜尋詞或目標長度，使用版型動態背景。")
        return None

    try:
        path = engine.fetch_pixabay_broll_reel(
            keywords,
            duration,
            orientation=orientation,
            clip_seconds=clip_seconds,
            max_clips=max_clips,
        )
    except Exception as error:
        print(f"[{context}] B-Roll 搜尋／下載失敗，交由版型動態備援：{error}")
        return None

    if not path:
        return None
    if not os.path.isfile(path) or os.path.getsize(path) <= 0:
        print(f"[{context}] B-Roll 回傳路徑不存在或為空檔，拒絕使用：{path}")
        return None
    return path


def _unique_sources(source_assets):
    unique = []
    seen = set()
    for item in source_assets or []:
        source_url = str(item.get("source_url") or "").strip()
        asset_id = str(item.get("asset_id") or "").strip()
        key = source_url or (str(item.get("provider") or ""), asset_id)
        if key == ("", "") or key in seen:
            continue
        seen.add(key)
        unique.append(dict(item))
    return unique


def normalize_visual_timeline(timeline):
    """將各節目既有時間軸轉成可跨節目比較的共同欄位。"""
    normalized = []
    cursor = 0.0
    for index, item in enumerate(timeline or [], 1):
        if not isinstance(item, dict):
            continue
        duration_value = (
            item.get("duration_seconds")
            or item.get("duration")
            or item.get("playback_seconds")
            or 0
        )
        try:
            duration = max(0.0, float(duration_value))
        except (TypeError, ValueError):
            duration = 0.0
        start_value = item.get("start_seconds", item.get("start"))
        try:
            start = max(0.0, float(start_value)) if start_value is not None else cursor
        except (TypeError, ValueError):
            start = cursor
        end_value = item.get("end_seconds", item.get("end"))
        try:
            end = float(end_value) if end_value is not None else start + duration
        except (TypeError, ValueError):
            end = start + duration
        if duration <= 0 and end >= start:
            duration = end - start
        source = str(item.get("source") or "unknown")
        if source in ("native_motion_fallback", "native_fallback"):
            source = "native_fallback"
        normalized.append({
            "segment": item.get("segment", item.get("slide", index)),
            "start_seconds": round(start, 3),
            "end_seconds": round(max(start, end), 3),
            "duration_seconds": round(duration, 3),
            "orientation": item.get("orientation") or "unknown",
            "source": source,
            "query": item.get("query") or "",
            "title": item.get("title") or "",
            "layout": item.get("layout") or "",
        })
        cursor = max(cursor, start + duration, end)
    return normalized


def build_visual_timeline_summary(visual_timeline):
    """以共同時間軸欄位計算跨節目一致的視覺節奏指標。"""
    total_seconds = sum(item["duration_seconds"] for item in visual_timeline)
    pixabay_seconds = sum(
        item["duration_seconds"] for item in visual_timeline
        if item["source"].lower() == "pixabay"
    )
    durations = [item["duration_seconds"] for item in visual_timeline]
    return {
        "segment_count": len(visual_timeline),
        "total_visual_seconds": round(total_seconds, 3),
        "pixabay_segment_seconds": round(pixabay_seconds, 3),
        "pixabay_segment_time_coverage": round(
            pixabay_seconds / total_seconds, 4
        ) if total_seconds else 0.0,
        "longest_segment_seconds": round(max(durations, default=0.0), 3),
        "timeline_complete": bool(visual_timeline) and all(
            item["duration_seconds"] > 0 for item in visual_timeline
        ),
    }


def build_broll_report(
    engine,
    pipeline,
    *,
    timeline=None,
    source_assets=None,
    search_audit=None,
    search_audit_summary=None,
    stats=None,
    extra=None,
):
    """產生跨節目一致的 B-Roll manifest 與品質稽核結構。"""
    sources = _unique_sources(
        engine.get_episode_manifest() if source_assets is None else source_assets
    )
    audit = (
        engine.get_episode_audit()
        if search_audit is None else list(search_audit or [])
    )
    summary = (
        engine.get_episode_audit_summary()
        if search_audit_summary is None else search_audit_summary
    )
    report = {
        "schema_version": 1,
        "pipeline": str(pipeline),
        "source_assets": sources,
        "search_audit": audit,
        "search_audit_summary": summary,
        "stats": engine.get_episode_stats() if stats is None else stats,
        "unique_assets": len({
            (item.get("provider"), item.get("asset_id")) for item in sources
        }),
        "metadata_relevance_method": METADATA_RELEVANCE_METHOD,
        "visual_frame_analysis": True,
        "visual_score_method": VISUAL_SCORE_METHOD,
        "visual_acceptance_threshold": VISUAL_ACCEPTANCE_THRESHOLD,
        "note": (
            "Metadata relevance 與 CLIP frame similarity 分開記錄；"
            "視覺分數為抽樣影格語意相似度，不代表人工逐格審片。"
        ),
    }
    if timeline is not None:
        report["timeline"] = timeline
        visual_timeline = normalize_visual_timeline(timeline)
        report["visual_timeline_schema_version"] = 1
        report["visual_timeline"] = visual_timeline
        report["visual_timeline_summary"] = build_visual_timeline_summary(visual_timeline)
    if extra:
        report["extra"] = dict(extra)
    return report


def write_broll_report(path, engine, pipeline, **kwargs):
    """以 UTF-8 JSON 寫出統一格式的 B-Roll manifest。"""
    report = build_broll_report(engine, pipeline, **kwargs)
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return report


def format_broll_attribution(source_assets, *, heading="🎬 動態影像素材來源與授權"):
    """跨節目共用來源去重與授權標註，避免每條製片線各自維護文案。"""
    rows = []
    for item in _unique_sources(source_assets):
        title = str(item.get("title") or "Pixabay video").strip()
        creator = str(item.get("creator") or "Pixabay contributor").strip()
        source_url = str(item.get("source_url") or "").strip()
        asset_id = str(item.get("asset_id") or "").strip()
        source = source_url or f"Pixabay asset ID: {asset_id}"
        license_url = str(item.get("license_url") or PIXABAY_LICENSE_URL).strip()
        rows.append(f"- {title}｜{creator}｜{source}｜授權：{license_url}")
    if not rows:
        return ""
    return (
        "\n\n" + heading + "\n" + "\n".join(rows)
        + "\nPixabay 原則上不強制署名，此處列出來源供觀眾查核；"
        "個別素材仍須遵守肖像、商標及第三方權利限制。\n"
    )
