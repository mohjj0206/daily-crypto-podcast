"""B-roll manifest serialization, output validation and attribution.

This module consumes asset/timeline metadata. It does not search or download
media; retrieval remains in media.broll_policy.
"""
import json
import os

from media.broll_constants import (
    METADATA_RELEVANCE_METHOD, VISUAL_SCORE_METHOD,
    VISUAL_ACCEPTANCE_THRESHOLD, PIXABAY_LICENSE_URL,
)
from media.visual_timeline import (
    _unique_sources, normalize_visual_timeline,
    build_visual_timeline_summary, analyze_subtitle_timeline,
    build_narration_visual_alignment,
)

def _build_asset_lifecycle(source_assets, audit, timeline):
    """Join candidate acceptance, selected/downloaded assets, timeline allocation and final scene renders."""
    assets = {}
    for item in source_assets or []:
        asset_id = str(item.get("asset_id") or "").strip()
        if asset_id:
            row = assets.setdefault(asset_id, {"asset_id": asset_id})
            row.update({
                "provider": item.get("provider"),
                "title": item.get("title"),
                "local_file": item.get("local_file"),
                "asset_type": item.get("asset_type"),
                "query": item.get("search_query"),
            })
            # Images and library clips carry their CLIP evidence on the
            # manifest row; keep it so the gate can screen them even when
            # no separate audit event repeats it.
            if item.get("visual_relevance") is not None:
                row["visual_relevance"] = item.get("visual_relevance")
    for event in audit or []:
        asset_id = str(event.get("asset_id") or event.get("id") or "").strip()
        asset_key = str(event.get("asset_key") or "").strip()
        if not asset_id and asset_key:
            # Library screens/candidates are keyed by asset_key; the
            # manifest rows use the "library:<key>" asset_id.
            asset_id = f"library:{asset_key}"
        elif asset_id and event.get("provider") == "asset_library" and not asset_id.startswith("library:"):
            asset_id = f"library:{asset_id}"
        if not asset_id:
            continue
        row = assets.setdefault(asset_id, {"asset_id": asset_id})
        row.setdefault("provider", event.get("provider"))
        row.setdefault("title", event.get("title"))
        row.setdefault("query", event.get("query"))
        if event.get("event") in ("pixabay_visual_screen", "library_visual_screen"):
            row["visual_accepted"] = bool((event.get("visual_relevance") or {}).get("accepted"))
            row["visual_score"] = (event.get("visual_relevance") or {}).get("score")
            row["rejection_reason"] = (event.get("visual_relevance") or {}).get("reason")
        elif event.get("event") in ("selected", "image_selected"):
            row["selected"] = True
            # The selection-time editor decision is the acceptance rule
            # (keyword match, CLIP only vetoes the wholly unrelated):
            # a clip the editor accepted stays accepted even when its raw
            # CLIP mean sits below the strict 0.22 screening threshold.
            decision = event.get("relevance") or {}
            if "accepted" in decision:
                row["editor_accepted"] = bool(decision.get("accepted"))
                if decision.get("accepted"):
                    row["visual_accepted"] = True
                    row["rejection_reason"] = None
                if decision.get("score") is not None:
                    row["editor_keyword_score"] = decision.get("score")
        elif event.get("event") in ("candidate", "library_candidate"):
            relevance = event.get("relevance") or {}
            if "accepted" in relevance:
                row["editor_keyword_accepted"] = bool(relevance.get("accepted"))
            if relevance.get("score") is not None:
                row["editor_keyword_score"] = relevance.get("score")
        elif event.get("event") in ("candidate_rejected", "library_rejected", "metadata_rejected"):
            row.setdefault("rejection_reason", event.get("reason"))
        elif event.get("event") == "download_failed":
            row["download_failed"] = True

    timeline_items = timeline if isinstance(timeline, list) else []
    for item in timeline_items:
        source_seconds = item.get("source_asset_seconds") or []
        if source_seconds:
            for source in source_seconds:
                key = str(source.get("asset_id") or "").strip()
                if not key:
                    continue
                row = assets.setdefault(key, {"asset_id": key})
                try:
                    seconds = max(0.0, float(source.get("segment_seconds") or 0))
                except (TypeError, ValueError):
                    seconds = 0.0
                row["timeline_allocated_seconds"] = round(
                    float(row.get("timeline_allocated_seconds") or 0) + seconds, 3
                )
                row["timeline_segments"] = int(row.get("timeline_segments") or 0) + 1
        else:
            ids = item.get("asset_ids") or ([item.get("asset_id")] if item.get("asset_id") else [])
            seconds = item.get("playback_seconds", item.get("duration", item.get("segment_seconds", 0)))
            try:
                seconds = max(0.0, float(seconds or 0))
            except (TypeError, ValueError):
                seconds = 0.0
            for asset_id in ids:
                key = str(asset_id or "").strip()
                if key:
                    row = assets.setdefault(key, {"asset_id": key})
                    row["timeline_allocated_seconds"] = round(
                        float(row.get("timeline_allocated_seconds") or 0) + seconds, 3
                    )
                    row["timeline_segments"] = int(row.get("timeline_segments") or 0) + 1
        # Assets fetched for a scene but rejected by preflight were
        # downloaded, never allocated and never rendered. Keep the
        # download evidence and the rejection reason instead of letting
        # them evaporate from the ledger.
        rejected_ids = set()
        for source in (item.get("preflight_rejected_source_asset_seconds") or []):
            key = str((source or {}).get("asset_id") or "").strip()
            if key:
                rejected_ids.add(key)
        for asset_id in (item.get("preflight_rejected_asset_ids") or []):
            key = str(asset_id or "").strip()
            if key:
                rejected_ids.add(key)
        rejected_reasons = item.get("preflight_rejected_reasons") or []
        for key in sorted(rejected_ids):
            row = assets.setdefault(key, {"asset_id": key})
            row["preflight_rejected"] = True
            if rejected_reasons:
                row["rejection_reason"] = row.get("rejection_reason") or "; ".join(
                    str(reason) for reason in rejected_reasons
                )

    lifecycle_events = []
    render_rows = []
    allocation_events = []
    timings_path = os.environ.get("PRODUCTION_STAGE_TIMINGS", "production_stage_timings.jsonl")
    try:
        with open(timings_path, "r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                stage = event.get("stage")
                if stage == "broll_scene_asset_lifecycle":
                    lifecycle_events.append(event.get("details") or {})
                elif stage == "broll_scene_render_result":
                    render_rows.append(event.get("details") or {})
                elif stage == "broll_timeline_allocation":
                    allocation_events.append(event.get("details") or {})
    except OSError:
        pass
    # Per-slide rendered truth: the Revideo adapter records one allocation
    # event per scene (selected_source + allocated_seconds). Reel filenames
    # (reel_horizontal_<ms>_<n>.mp4) never match a source local_file, so
    # filename reconciliation can only ever yield zero rendered seconds.
    allocated_by_slide = {}
    for event in allocation_events:
        if event.get("selected_source") != "broll":
            continue
        try:
            slide = int(event.get("slide"))
        except (TypeError, ValueError):
            continue
        try:
            seconds = max(0.0, float(event.get("allocated_seconds") or 0))
        except (TypeError, ValueError):
            seconds = 0.0
        allocated_by_slide[slide] = round(allocated_by_slide.get(slide, 0.0) + seconds, 3)
    rendered_by_slide = {}
    for event in render_rows:
        if event.get("rendered_source") != "broll":
            continue
        try:
            slide = int(event.get("slide"))
        except (TypeError, ValueError):
            continue
        try:
            seconds = max(0.0, float(event.get("rendered_seconds") or 0))
        except (TypeError, ValueError):
            seconds = 0.0
        rendered_by_slide[slide] = round(rendered_by_slide.get(slide, 0.0) + seconds, 3)
    attributed_slides = set()
    for event in lifecycle_events:
        accepted_downloaded = event.get("accepted_downloaded_assets") or []
        source_by_id = {
            str(item.get("asset_id") or ""): item
            for item in accepted_downloaded if item.get("asset_id")
        }
        event_asset_ids = [
            str(asset_id or "").strip()
            for asset_id in (event.get("asset_ids") or [])
        ]
        event_asset_ids = [key for key in event_asset_ids if key]
        for key in event_asset_ids:
            row = assets.setdefault(key, {"asset_id": key})
            source = source_by_id.get(key) or {}
            if source:
                row["downloaded"] = bool(source.get("local_file"))
                row["local_file"] = row.get("local_file") or source.get("local_file")
                row["provider"] = row.get("provider") or source.get("provider")
                row["asset_type"] = row.get("asset_type") or source.get("asset_type")
                if source.get("visual_relevance") is not None:
                    row["visual_relevance"] = source.get("visual_relevance")
        rejected_ids = [
            str(asset_id or "").strip()
            for asset_id in (event.get("preflight_rejected_asset_ids") or [])
        ]
        rejected_reasons = event.get("preflight_rejected_reasons") or []
        for key in [value for value in rejected_ids if value]:
            row = assets.setdefault(key, {"asset_id": key})
            row["preflight_rejected"] = True
            if rejected_reasons:
                row["rejection_reason"] = row.get("rejection_reason") or "; ".join(
                    str(reason) for reason in rejected_reasons
                )
            source = source_by_id.get(key) or {}
            if source:
                row["downloaded"] = bool(source.get("local_file"))
                row["local_file"] = row.get("local_file") or source.get("local_file")
                row["provider"] = row.get("provider") or source.get("provider")
                row["asset_type"] = row.get("asset_type") or source.get("asset_type")
                if source.get("visual_relevance") is not None:
                    row["visual_relevance"] = source.get("visual_relevance")
        if event.get("final_rendered") and event_asset_ids:
            try:
                slide = int(event.get("slide"))
            except (TypeError, ValueError):
                slide = None
            total = None
            if slide is not None and slide not in attributed_slides:
                total = allocated_by_slide.get(slide)
                if total is None:
                    total = rendered_by_slide.get(slide)
                if total is not None:
                    attributed_slides.add(slide)
            weights = {}
            weight_total = 0.0
            for key in event_asset_ids:
                source = source_by_id.get(key) or {}
                try:
                    weight = max(0.0, float(source.get("segment_seconds") or 0))
                except (TypeError, ValueError):
                    weight = 0.0
                weights[key] = weight
                weight_total += weight
            if total is None:
                total = weight_total
            for key in event_asset_ids:
                row = assets.setdefault(key, {"asset_id": key})
                row["final_rendered"] = True
                row["rendered_scene_count"] = int(row.get("rendered_scene_count") or 0) + 1
                if weight_total > 0:
                    share = total * weights[key] / weight_total
                else:
                    share = total / len(event_asset_ids)
                row["rendered_seconds"] = round(
                    float(row.get("rendered_seconds") or 0) + share, 3
                )
    for row in assets.values():
        filename = str(row.get("local_file") or "").strip()
        rendered_seconds = float(row.get("rendered_seconds") or 0.0)
        row["downloaded"] = bool(row.get("downloaded") or (filename and not row.get("download_failed")))
        row["timeline_allocated_seconds"] = round(float(row.get("timeline_allocated_seconds") or 0), 3)
        row["rendered_seconds"] = round(rendered_seconds, 3)
        row["final_rendered"] = bool(row.get("final_rendered") or rendered_seconds > 0)
        row["accepted"] = bool(row.get("visual_accepted") or row.get("selected"))
        row["unused_after_acceptance"] = bool(
            row["accepted"] and row["downloaded"]
            and row["timeline_allocated_seconds"] <= 0 and not row["final_rendered"]
        )
        row["status"] = (
            "rendered" if row["final_rendered"] else
            "allocated_not_rendered" if row["timeline_allocated_seconds"] > 0 else
            "downloaded_not_allocated" if row["downloaded"] else
            "accepted_not_downloaded" if row["accepted"] else
            "rejected" if row.get("rejection_reason") else "observed"
        )
    rows = sorted(assets.values(), key=lambda item: item["asset_id"])
    visual_screen_events = [
        event for event in (audit or [])
        if event.get("event") in ("pixabay_visual_screen", "library_visual_screen")
    ]
    return {
        "schema_version": 1,
        "visual_screen_event_count": len(visual_screen_events),
        "visual_accepted_event_count": sum(
            bool((event.get("visual_relevance") or {}).get("accepted"))
            for event in visual_screen_events
        ),
        "visual_rejected_event_count": sum(
            not bool((event.get("visual_relevance") or {}).get("accepted"))
            for event in visual_screen_events
        ),
        "selected_event_count": sum(event.get("event") == "selected" for event in (audit or [])),
        "download_failed_event_count": sum(event.get("event") == "download_failed" for event in (audit or [])),
        "asset_count": len(rows),
        "accepted_count": sum(bool(item.get("accepted")) for item in rows),
        "downloaded_count": sum(bool(item.get("downloaded")) for item in rows),
        "timeline_allocated_count": sum(item.get("timeline_allocated_seconds", 0) > 0 for item in rows),
        "final_rendered_count": sum(bool(item.get("final_rendered")) for item in rows),
        "unused_after_acceptance_count": sum(bool(item.get("unused_after_acceptance")) for item in rows),
        "timeline_allocated_seconds": round(sum(item.get("timeline_allocated_seconds", 0) for item in rows), 3),
        "final_rendered_seconds": round(sum(item.get("rendered_seconds", 0) for item in rows), 3),
        "assets": rows,
        "render_event_count": len(render_rows),
        "broll_timeline_allocation_event_count": len(allocation_events),
        "preflight_rejected_asset_count": sum(
            bool(item.get("preflight_rejected")) for item in rows
        ),
        "scene_lifecycle_event_count": len(lifecycle_events),
        "render_event_source": timings_path,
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
    # 渲染期對外搜尋合規（run 49093969374：daily_broll_audit.json 2,116 列
    # 稽核紀錄中藏了 24 次對外搜尋，驗收得逐列翻才找得到）。把結論寫在
    # 報告頂層：本地優先是否開啟、本輪新增的對外影片搜尋幾次、黑名單與
    # 無關類別各擋下幾次。快取場景帶回來的歷史稽核列（restored_from_cache）
    # 不算本輪搜尋，否則重用場景越多、數字越虛胖。
    local_only = False
    local_only_flag = getattr(engine, "broll_local_only_enabled", None)
    if callable(local_only_flag):
        try:
            local_only = bool(local_only_flag())
        except Exception:
            local_only = False
    network_searches = [
        item for item in audit
        if item.get("event") == "search"
        and item.get("request_source", "network") == "network"
        and not item.get("restored_from_cache")
    ]
    report["render_search_compliance"] = {
        "local_only_mode": local_only,
        "network_video_searches": len(network_searches),
        "network_video_search_queries": sorted({
            str(item.get("query") or "") for item in network_searches
        }),
        "image_lookups": sum(
            1 for item in audit if item.get("event") == "image_search"
        ),
        "local_only_skips": sum(
            1 for item in audit
            if item.get("event") == "search_skipped"
            and item.get("reason") == "local_only_mode"
        ),
        "search_blocked_local_only": sum(
            1 for item in audit
            if item.get("event") == "search_blocked_local_only"
        ),
        "blacklisted_skips": sum(
            1 for item in audit
            if item.get("event") in ("candidate_skipped", "image_rejected")
            and item.get("reason") == "blacklisted_rejected_before"
        ),
        "irrelevant_category_rejections": sum(
            1 for item in audit
            if item.get("event")
            in ("metadata_rejected", "candidate_rejected", "library_rejected", "image_rejected")
            and item.get("reason") == "irrelevant_stock_category"
        ),
        # 本地優先模式下本輪對外影片搜尋必須為零；非本地優先模式（如備料）
        # 不以此判定，搜尋本身在該階段是合法的。
        "compliant": (not local_only) or len(network_searches) == 0,
    }
    # 主題備料需求（第五輪）：本集查詢被視覺門檻拒絕、無素材入選的主題，
    # 以及連兩輪被拒的已知缺口（ETF／Ledger）。摘要已帶時直接沿用，
    # 否則就地從稽核列推導，報告頂層就能看到、不用逐列翻。
    needs = (summary or {}).get("topic_prep_needs")
    if needs is None:
        try:
            from broll_engine import topic_prep_needs as _derive_topic_prep_needs

            needs = _derive_topic_prep_needs(audit, sources)
        except Exception:
            needs = []
    report["render_search_compliance"]["topic_prep_needs"] = needs
    if timeline is not None:
        report["asset_lifecycle"] = _build_asset_lifecycle(sources, audit, timeline)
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


def attach_output_validation(report_path, outputs, *, default_tolerance=1.25,
                             shorts_status=None):
    """將實際成片的 ffprobe 驗收結果回寫至共用視覺素材報告。

    outputs 格式：
      {"main": "main.mp4"}
      或 {"main": {"path": "main.mp4", "expected_duration": 120, "tolerance": 1.0}}
    視覺時間軸可能只涵蓋內容段而不含片頭／片尾，因此時間軸與成片長度
    的差值只記錄為診斷資訊，不擅自判定為錯誤。
    shorts_status：Shorts 渲染的真實結果（shorts_produced、safety_check），
    由呼叫端在 short 渲染後傳入；沒有 Shorts 成片時也要傳（shorts_produced
    False），否則 QA 報告看不到 Shorts 缺席，run 會照常報 success
    （run 49108840641：short_visual 僅 6.43s 無音軌，卻仍 success）。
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
    if shorts_status is not None:
        report["shorts"] = dict(shorts_status)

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

__all__ = ["build_broll_report","write_broll_report","format_broll_attribution","_visual_output_quality_summary","_build_visual_quality_summary","attach_output_validation"]
