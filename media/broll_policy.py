"""跨節目共用 B-Roll 搜尋政策、來源稽核與授權標註。"""

import json
import os

from media.broll_query import build_search_queries

from media.visual_timeline import (
    _unique_sources,
    _safe_nonnegative_seconds,
    normalize_visual_timeline,
    analyze_visual_timeline,
    analyze_subtitle_timeline,
    analyze_visual_asset_diversity,
    analyze_visual_motion_diversity,
    analyze_visual_effect_coverage,
    build_visual_timeline_summary,
    _interval_coverage,
    build_narration_visual_alignment,
)



METADATA_RELEVANCE_METHOD = "Narration scene-concept relevance v2; OpenCLIP visual gate"
VISUAL_SCORE_METHOD = "OpenCLIP ViT-B-32 laion2b_s34b_b79k; 3 sampled frames; expanded scene prompts"
VISUAL_ACCEPTANCE_THRESHOLD = 0.205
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
    image_types=None,
    motion="slow_zoom_in",
    explicit_scenes=False,
):
    """統一 B-Roll 取得、例外處理與檔案驗證；無素材交由版型做動態備援。

    explicit_scenes is reserved for storyboard-authored scene alternatives (Mini Story).
    Reel keyword seeds keep the legacy taxonomy expansion by default.
    """
    try:
        duration = float(duration_seconds)
    except (TypeError, ValueError):
        print(f"[{context}] 無效的 B-Roll 目標長度：{duration_seconds!r}")
        return None
    search_queries = build_search_queries(
        keywords, max_queries=6, explicit_scenes=explicit_scenes,
    )
    if duration <= 0 or not search_queries:
        print(f"[{context}] 缺少有效搜尋詞或目標長度，使用版型動態背景。")
        return None
    print(f"[{context}] B-Roll 搜尋策略：{len(search_queries)} 組短查詢 -> {', '.join(search_queries)}")

    engine_call_failed = False
    try:
        engine_kwargs = {
            "orientation": orientation,
            "clip_seconds": clip_seconds,
            "max_clips": max_clips,
        }
        if explicit_scenes:
            engine_kwargs["explicit_scenes"] = True
        path = engine.fetch_pixabay_broll_reel(
            search_queries, duration, **engine_kwargs,
        )
    except Exception as error:
        engine_call_failed = True
        print(f"[{context}] B-Roll 影片搜尋／下載失敗，改試圖片素材：{type(error).__name__}")
        path = None

    # 正式 broll_engine 在同一個呼叫內已執行影片 -> 圖片 -> 原生動態補尾。
    # 若它正常回傳 None，代表圖片也未命中，應直接回到原生簡報；
    # 再查一次同一組圖片關鍵字只會重複 API／CLIP 工作並拖長整集時間。
    engine_completed_fallback_chain = (
        bool(getattr(engine, "IMAGE_FALLBACK_IN_REEL", False))
        and not engine_call_failed
    )
    if not path and not engine_completed_fallback_chain and hasattr(engine, "fetch_pixabay_image_reel"):
        try:
            image_kwargs = {"orientation": orientation}
            if image_types or motion != "slow_zoom_in":
                image_kwargs.update(image_types=("photo",), motion=motion)
            if explicit_scenes:
                image_kwargs["explicit_scenes"] = True
            path = engine.fetch_pixabay_image_reel(
                search_queries, duration, **image_kwargs,
            )
            if path:
                print(f"[{context}] 動態影片未命中，改用通過 OpenCLIP 驗證的 Pixabay 真實照片並製作動態推鏡。")
        except Exception as error:
            print(f"[{context}] Pixabay 圖片備援失敗，保留原生動態背景：{type(error).__name__}")
            path = None
    if not path:
        return None
    if not os.path.isfile(path) or os.path.getsize(path) <= 0:
        print(f"[{context}] B-Roll 回傳路徑不存在或為空檔，拒絕使用：{path}")
        return None
    return path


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
        subtitle_events = extra.get("subtitle_timeline")
        if subtitle_events is not None:
            window = extra.get("subtitle_window") or {}
            report["subtitle_timeline_schema_version"] = 1
            report["subtitle_timeline"] = subtitle_events
            report["subtitle_timeline_summary"] = analyze_subtitle_timeline(
                subtitle_events,
                narration_start=window.get("start_seconds", 0.0),
                narration_end=window.get("end_seconds"),
            )
        narration_segments = extra.get("narration_segments")
        if narration_segments is not None:
            report["narration_visual_alignment_schema_version"] = 1
            report["narration_visual_alignment"] = build_narration_visual_alignment(
                narration_segments,
                timeline or [],
                subtitle_events or [],
                coverage_tolerance=extra.get("alignment_coverage_tolerance", 0.95),
            )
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


def _visual_output_quality_summary(frame_qa, scene_qa):
    """Summarize independent visual diagnostics without converting warnings into render failures."""
    frame_qa = frame_qa if isinstance(frame_qa, dict) else {}
    scene_qa = scene_qa if isinstance(scene_qa, dict) else {}
    frame_warnings = frame_qa.get("warnings") or []
    scene_rejected = int(scene_qa.get("rejected") or sum(
        1 for item in (scene_qa.get("scenes") or [])
        if item.get("status") == "rejected"
    ))
    scene_unavailable = int(scene_qa.get("unavailable") or sum(
        1 for item in (scene_qa.get("scenes") or [])
        if item.get("status") == "unavailable"
    ))
    frame_warning_count = int(frame_qa.get("warning_count") or len(frame_warnings))
    frame_status = str(frame_qa.get("status") or "skipped")
    scene_status = str(scene_qa.get("status") or "skipped")

    if frame_warning_count or scene_rejected or frame_status == "warning" or scene_status == "warning":
        status = "warning"
    elif frame_status == "ok" and scene_status in ("ok", "not_applicable"):
        status = "ok"
    elif frame_status in ("skipped", "unavailable") and scene_status in ("skipped", "unavailable"):
        status = "unavailable"
    else:
        status = "partial"

    return {
        "status": status,
        "frame_status": frame_status,
        "frame_warning_count": frame_warning_count,
        "scene_status": scene_status,
        "scene_rejected_count": scene_rejected,
        "scene_unavailable_count": scene_unavailable,
    }


def _build_visual_quality_summary(validated):
    """Aggregate per-output diagnostics; visual warnings remain advisory, not upload blockers."""
    outputs = {
        label: item.get("visual_quality_summary") or {}
        for label, item in (validated or {}).items()
    }
    statuses = [str(item.get("status") or "unavailable") for item in outputs.values()]
    if any(status == "warning" for status in statuses):
        status = "warning"
    elif statuses and all(value == "ok" for value in statuses):
        status = "ok"
    elif statuses and all(value == "unavailable" for value in statuses):
        status = "unavailable"
    elif statuses:
        status = "partial"
    else:
        status = "not_applicable"
    return {
        "status": status,
        "output_count": len(outputs),
        "warning_output_count": sum(value == "warning" for value in statuses),
        "frame_warning_count": sum(
            int(item.get("frame_warning_count") or 0) for item in outputs.values()
        ),
        "scene_rejected_count": sum(
            int(item.get("scene_rejected_count") or 0) for item in outputs.values()
        ),
        "scene_unavailable_count": sum(
            int(item.get("scene_unavailable_count") or 0) for item in outputs.values()
        ),
        "outputs": outputs,
        "enforcement": "advisory_only; ffprobe output validation remains authoritative",
    }


def attach_output_validation(report_path, outputs, *, default_tolerance=1.25):
    """將實際成片的 ffprobe 驗收結果回寫至共用視覺素材報告。

    outputs 格式：
      {"main": "main.mp4"}
      或 {"main": {"path": "main.mp4", "expected_duration": 120, "tolerance": 1.0}}
    視覺時間軸可能只涵蓋內容段而不含片頭／片尾，因此時間軸與成片長度
    的差值只記錄為診斷資訊，不擅自判定為錯誤。
    """
    from media.ffmpeg_utils import verify_media_output

    if not os.path.isfile(report_path):
        raise FileNotFoundError(f"Visual QA manifest not found: {report_path}")
    with open(report_path, "r", encoding="utf-8") as handle:
        report = json.load(handle)

    validated = {}
    for label, specification in (outputs or {}).items():
        config = {"path": specification} if isinstance(specification, str) else dict(specification or {})
        media_path = config.get("path")
        if not media_path:
            raise ValueError(f"Missing media path for output validation: {label}")
        tolerance = config.get("tolerance", default_tolerance)
        expected_duration = config.get("expected_duration")
        require_audio = bool(config.get("require_audio", True))
        duration = verify_media_output(
            media_path,
            expected_duration=expected_duration,
            tolerance=tolerance,
            require_audio=require_audio,
        )
        size_bytes = os.path.getsize(media_path)
        entry = {
            "path": os.path.basename(media_path),
            "duration_seconds": round(duration, 3),
            "size_bytes": size_bytes,
            "has_video": True,
            "has_audio": require_audio,
            "expected_duration_seconds": (
                round(float(expected_duration), 3)
                if expected_duration is not None else None
            ),
            "duration_difference_seconds": (
                round(duration - float(expected_duration), 3)
                if expected_duration is not None else None
            ),
            "tolerance_seconds": round(float(tolerance), 3),
            "status": "passed",
        }
        # Frame-motion QA and semantic scene QA are independent diagnostics.
        # A CLIP/model failure must never erase already-computed black/stall findings.
        try:
            from media.visual_qa import analyze_rendered_video
            entry["rendered_visual_qa"] = analyze_rendered_video(
                media_path, duration, pipeline=report.get("pipeline", "unknown"),
                label=str(label),
                sample_interval_seconds=config.get("visual_sample_interval_seconds"),
                max_samples=config.get("visual_max_samples"),
            )
        except Exception as error:
            entry["rendered_visual_qa"] = {
                "status": "skipped", "reason": f"analysis_error:{type(error).__name__}",
                "sample_count": 0, "warning_count": 0, "warnings": [],
            }
        try:
            from media.visual_qa import audit_rendered_scene_relevance
            entry["rendered_scene_relevance_qa"] = audit_rendered_scene_relevance(
                media_path, report.get("visual_timeline") or [],
                max_scenes=config.get("visual_relevance_max_scenes", 12),
            )
        except Exception as error:
            entry["rendered_scene_relevance_qa"] = {
                "status": "skipped", "reason": f"analysis_error:{type(error).__name__}",
                "attempted": 0, "accepted": 0, "rejected": 0, "unavailable": 0,
                "scenes": [],
            }
        entry["visual_quality_summary"] = _visual_output_quality_summary(
            entry["rendered_visual_qa"], entry["rendered_scene_relevance_qa"]
        )
        entry["visual_quality_status"] = entry["visual_quality_summary"]["status"]
        # This is a separate post-render editorial audit; a valid MP4 can still
        # have subtitle, narration, slide-content or timeline discrepancies.
        try:
            from media.production_quality_audit import audit_production_quality
            enable_asr = str(os.environ.get("ASR_AUDIT_SHORTS", "false")).strip().lower() in {"1", "true", "yes", "on"}
            entry["production_quality_audit"] = audit_production_quality(
                report, entry, media_path=media_path,
                enable_asr=(str(label).lower() != "short" or enable_asr),
            )
        except Exception as error:
            entry["production_quality_audit"] = {
                "schema_version": 1, "status": "not_checked",
                "checked_at_stage": "after_render_and_ffprobe",
                "warning_count": 1, "not_checked_dimensions": ["audit_engine"],
                "dimensions": {},
                "findings": [{
                    "code": "production_quality_audit_unavailable",
                    "message": "成片後品質稽核未能執行：" + type(error).__name__,
                    "details": {},
                }],
            }
        validated[str(label)] = entry

    report["rendered_visual_qa_schema_version"] = 2
    report["output_validation_schema_version"] = 1
    report["output_validation"] = validated
    report["visual_quality_summary_schema_version"] = 1
    report["visual_quality_summary"] = _build_visual_quality_summary(validated)

    visual_timeline = report.get("visual_timeline") or []
    if visual_timeline:
        first_start = min(float(item.get("start_seconds") or 0.0) for item in visual_timeline)
        last_end = max(float(item.get("end_seconds") or 0.0) for item in visual_timeline)
        report["visual_timeline_output_alignment"] = {
            label: {
                "visual_start_seconds": round(first_start, 3),
                "visual_end_seconds": round(last_end, 3),
                "output_duration_seconds": item["duration_seconds"],
                "leading_offset_seconds": round(first_start, 3),
                "trailing_offset_seconds": round(item["duration_seconds"] - last_end, 3),
                "interpretation": (
                    "diagnostic_only; timeline may intentionally exclude intro or outro"
                ),
            }
            for label, item in validated.items()
        }

    with open(report_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    from scripts.orchestrator import ProductionOrchestrator
    coordinator = ProductionOrchestrator(report.get("pipeline", "unknown"))
    coordinator.record_stage(
        "media_output_validation",
        "passed",
        {"outputs": sorted(validated), "manifest": os.path.basename(report_path)},
    )
    coordinator.ingest_manifest(report_path)
    return report
