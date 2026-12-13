"""Shared production lifecycle, content-integrity and publish-readiness coordinator."""

import json
import os
from datetime import datetime, timezone


def normalize_pipeline_name(value):
    name = str(value or "unknown").strip().lower()
    aliases = {
        "daily_main": "daily", "daily_shorts": "daily", "daily_short": "daily",
        "minimal_story": "story", "minimal_story_main": "story",
        "special_topic": "coin_special", "coin_special": "coin_special",
        "tutorial_main": "tutorial", "tutorial_short": "tutorial",
    }
    return aliases.get(name, name)


def _read_json(path):
    if not path or not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, json.JSONDecodeError):
        return {}


def _atomic_json(path, payload):
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temporary, path)


def _upsert_stage(stages, name, status, details=None):
    """Keep one current row per lifecycle stage; repeated manifest ingestion is idempotent."""
    row = {
        "name": str(name),
        "status": str(status),
        "details": details or {},
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    rows = list(stages or [])
    for index, previous in enumerate(rows):
        if isinstance(previous, dict) and previous.get("name") == row["name"]:
            rows[index] = row
            break
    else:
        rows.append(row)
    return rows


def _content_integrity_summary(integrity):
    """Compare script-level spoken characters with the dialogue actually assigned to slides."""
    integrity = integrity if isinstance(integrity, dict) else {}
    source = integrity.get("source") or {}
    stages = integrity.get("stages") or {}
    slides = integrity.get("slides") or []
    try:
        script_chars = max(0, int(stages.get("spoken_chars") or 0))
    except (TypeError, ValueError):
        script_chars = 0
    slide_chars = 0
    for slide in slides:
        if not isinstance(slide, dict):
            continue
        try:
            slide_chars += max(0, int(slide.get("spoken_chars") or 0))
        except (TypeError, ValueError):
            continue

    result = {
        "schema_version": integrity.get("schema_version"),
        "pipeline": integrity.get("pipeline"),
        "source": source,
        "stages": stages,
        "slide_count": len(slides),
        "script_spoken_chars": script_chars,
        "slide_spoken_chars": slide_chars,
        "metadata": integrity.get("metadata") or {},
    }
    # 成片母帶是硬性指標：mastering 失敗（例如 NameError）時，響度與字幕軌
    # 一定是壞的，絕不能只看口播字數就放行。把它的狀態帶進摘要，讓自評
    # 與 publish_ready 讀到它（2026-12-13 重測：mastering failed 卻自評 passed）。
    mastering = stages.get("final_audio_mastering") if isinstance(stages, dict) else None
    if isinstance(mastering, dict):
        result["final_audio_mastering"] = {
            "status": mastering.get("status"),
            "reason": mastering.get("reason"),
            "subtitle_track": mastering.get("subtitle_track"),
            "integrated_loudness_lufs": mastering.get("integrated_loudness_lufs"),
        }
    if script_chars > 0 and slide_chars > 0:
        ratio = slide_chars / float(script_chars)
        result["slide_dialogue_coverage_ratio"] = round(ratio, 4)
        result["unassigned_spoken_chars"] = max(0, script_chars - slide_chars)
        result["status"] = "ok" if 0.90 <= ratio <= 1.10 else "warning"
        result["warning"] = (
            None if result["status"] == "ok"
            else "逐字稿口播字數與投影片分配字數差距超過 10%，請檢查內容是否漏頁或重複。"
        )
    else:
        result["status"] = "unmeasured"
        result["warning"] = "缺少可比較的逐字稿／投影片口播字數，未執行內容覆蓋率判定。"
    return result


def _derive_manifest_stages(manifest, integrity_summary):
    stages = []
    output_validation = manifest.get("output_validation") or {}
    if output_validation:
        main = output_validation.get("main") or {}
        status = "passed" if main.get("status") == "passed" else "failed"
        stages.append(("media_output_validation", status, {
            "outputs": sorted(output_validation),
            "main_status": main.get("status", "missing"),
        }))

    visual = manifest.get("visual_timeline_summary")
    if visual is not None:
        quality = (visual.get("quality") or {}).get("status", "ok")
        stages.append(("visual_timeline", "warning" if quality == "warning" else "passed", {
            "segment_count": visual.get("segment_count", 0),
            "total_visual_seconds": visual.get("total_visual_seconds", 0),
            "warning_count": (visual.get("quality") or {}).get("warning_count", 0),
        }))

    subtitles = manifest.get("subtitle_timeline_summary")
    if subtitles is not None:
        stages.append(("subtitle_timeline", "warning" if subtitles.get("status") == "warning" else "passed", {
            "event_count": subtitles.get("event_count", 0),
            "coverage_ratio": subtitles.get("coverage_ratio", 0),
            "warning_count": subtitles.get("warning_count", 0),
        }))

    visual_quality = manifest.get("visual_quality_summary") or {}
    if visual_quality:
        stages.append(("visual_diagnostics", "warning" if visual_quality.get("status") == "warning" else "passed", {
            "status": visual_quality.get("status"),
            "frame_warning_count": visual_quality.get("frame_warning_count", 0),
            "scene_rejected_count": visual_quality.get("scene_rejected_count", 0),
        }))

    alignment = manifest.get("narration_visual_alignment") or {}
    if alignment:
        stages.append(("narration_visual_subtitle_alignment",
                       "warning" if alignment.get("status") == "warning" else "passed", {
            "narration_segment_count": alignment.get("narration_segment_count", 0),
            "mapped_segment_count": alignment.get("mapped_segment_count", 0),
            "visual_coverage_ratio": alignment.get("visual_coverage_ratio", 0),
            "subtitle_coverage_ratio": alignment.get("subtitle_coverage_ratio", 0),
            "warning_count": alignment.get("warning_count", 0),
        }))

    audits = [
        item.get("production_quality_audit") or {}
        for item in output_validation.values() if isinstance(item, dict)
    ]
    if audits:
        audit_statuses = [item.get("status", "not_checked") for item in audits]
        audit_status = "warning" if "warning" in audit_statuses else (
            "partial" if "partial" in audit_statuses or "not_checked" in audit_statuses
            else "passed"
        )
        stages.append(("post_render_editorial_quality", audit_status, {
            "output_count": len(audits),
            "warning_count": sum(int(item.get("warning_count") or 0) for item in audits),
            "not_checked_dimension_count": sum(
                len(item.get("not_checked_dimensions") or []) for item in audits
            ),
        }))

    if integrity_summary:
        stages.append(("content_integrity", integrity_summary.get("status", "unmeasured"), {
            "script_spoken_chars": integrity_summary.get("script_spoken_chars", 0),
            "slide_spoken_chars": integrity_summary.get("slide_spoken_chars", 0),
            "slide_dialogue_coverage_ratio": integrity_summary.get("slide_dialogue_coverage_ratio"),
        }))
    return stages


def _main_visual_publish_blockers(main_output, *, pipeline=None):
    """Block only objective integrity failures; keep editorial warnings visible for every pipeline."""
    main_output = main_output if isinstance(main_output, dict) else {}
    blockers = []

    # A visual warning (e.g. a long still, low CLIP score, or limited layout sample)
    # is diagnostic evidence, not proof that the encoded programme is unplayable.
    # Keep it in production_qa_report.json and the learning history, but do not
    # reject an otherwise valid main MP4 for advisory-only findings.
    frame_qa = main_output.get("rendered_visual_qa") or {}
    hard_frame_codes = {"dark_frames_detected", "no_frames_sampled"}
    hard_frame_warnings = [
        item for item in (frame_qa.get("warnings") or [])
        if str(item.get("code") or "") in hard_frame_codes
    ]
    if hard_frame_warnings:
        blockers.append({
            "code": "rendered_visual_integrity",
            "message": "成片存在持續黑畫面或無法取得影格，必須修正",
            "details": {
                "frame_status": frame_qa.get("status"),
                "warnings": hard_frame_warnings,
            },
        })

    audit = main_output.get("production_quality_audit") or {}
    dimensions = audit.get("dimensions") or {}
    # Layout repetition is a core editorial defect in both Daily and Mini Story:
    # once enough scenes exist to measure variety, a deck with too few distinct
    # visual grammars or excessive adjacent repeats must not be published.
    # Other diversity, camera-motion and CLIP findings remain advisory.
    critical_dimensions = ["narration_timing_alignment", "visual_layout_diversity"]
    for name in critical_dimensions:
        dimension = dimensions.get(name) or {}
        if dimension.get("status") == "warning":
            blockers.append({
                "code": "visual_dimension_" + name,
                "message": "主影片視覺品質維度未通過：" + name,
                "details": dimension,
            })
    return blockers


def update_production_qa_report(manifest_path, *, output_path=None, integrity_path=None):
    """Merge programme manifests into one run-scoped report with an idempotent stage ledger.

    FFprobe remains authoritative for media integrity. Content coverage and visual
    diagnostics are surfaced as explicit advisory findings, not silently discarded.
    """
    manifest = _read_json(manifest_path)
    if not manifest:
        raise FileNotFoundError("Production QA manifest is missing or invalid: " + str(manifest_path))
    pipeline = normalize_pipeline_name(manifest.get("pipeline"))
    output_path = output_path or os.environ.get("PRODUCTION_QA_REPORT", "production_qa_report.json")
    integrity_path = integrity_path or os.environ.get("CONTENT_INTEGRITY_REPORT", "content_integrity_report.json")
    run_id = str(os.environ.get("GITHUB_RUN_ID") or ("local-" + str(os.getpid())))
    previous = _read_json(output_path)
    if previous.get("run_id") != run_id or previous.get("pipeline") != pipeline:
        previous = {
            "schema_version": 2, "pipeline": pipeline, "run_id": run_id,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "technical_status": "incomplete", "publish_ready": False,
            "outputs": {}, "visual_reports": {}, "stages": [], "warnings": [],
        }
    previous["schema_version"] = 2

    report_key = os.path.basename(manifest_path)
    output_validation = manifest.get("output_validation") or {}
    previous.setdefault("outputs", {}).update(output_validation)
    previous.setdefault("visual_reports", {})[report_key] = {
        "visual_timeline_summary": manifest.get("visual_timeline_summary"),
        "subtitle_timeline_summary": manifest.get("subtitle_timeline_summary"),
        "visual_quality_summary": manifest.get("visual_quality_summary"),
        "narration_visual_alignment": manifest.get("narration_visual_alignment"),
        "timeline_quality": (manifest.get("visual_timeline_summary") or {}).get("quality"),
    }

    integrity = _read_json(integrity_path)
    integrity_summary = _content_integrity_summary(integrity) if integrity else {}
    if integrity_summary:
        previous["content_integrity"] = integrity_summary

    stages = previous.setdefault("stages", [])
    for name, status, details in _derive_manifest_stages(manifest, integrity_summary):
        stages = _upsert_stage(stages, name, status, details)
    previous["stages"] = stages

    outputs = previous.get("outputs") or {}
    main_output = outputs.get("main") or {}
    main_passed = main_output.get("status") == "passed"
    failed_required = any(
        label == "main" and item.get("status") != "passed"
        for label, item in outputs.items()
    )
    warning_count = 0
    warnings = []
    for visual in previous.get("visual_reports", {}).values():
        for summary_key in ("visual_timeline_summary", "subtitle_timeline_summary"):
            summary = visual.get(summary_key) or {}
            warning_count += int(summary.get("warning_count") or 0)
        visual_quality = visual.get("visual_quality_summary") or {}
        if visual_quality.get("status") == "warning":
            warning_count += 1
        alignment = visual.get("narration_visual_alignment") or {}
        warning_count += int(alignment.get("warning_count") or 0)
        for warning in alignment.get("warnings") or []:
            warnings.append({
                "code": warning.get("code", "narration_alignment"),
                "message": warning.get("message", "旁白、畫面或字幕對應需檢查"),
                "segment": warning.get("segment"),
                "coverage_ratio": warning.get("coverage_ratio"),
            })
    if integrity_summary.get("status") == "warning":
        warning_count += 1
        warnings.append({
            "code": "slide_dialogue_coverage",
            "message": integrity_summary.get("warning"),
            "coverage_ratio": integrity_summary.get("slide_dialogue_coverage_ratio"),
        })

    quality_audits = {}
    for output_name, output in outputs.items():
        if not isinstance(output, dict):
            continue
        audit = output.get("production_quality_audit") or {}
        if not audit:
            continue
        quality_audits[output_name] = audit
        for finding in audit.get("findings") or []:
            if not isinstance(finding, dict):
                continue
            detail = finding.get("details") or {}
            warnings.append({
                "code": finding.get("code", "production_quality_warning"),
                "message": finding.get("message", "成片後品質核對需要檢查"),
                "output": output_name,
                "segment": detail.get("segment"),
                "start_seconds": detail.get("start_seconds"),
                "coverage_ratio": detail.get("ratio", detail.get("relevance_ratio")),
            })
            warning_count += 1
    previous["post_render_quality_audits"] = quality_audits
    previous["post_render_quality_status"] = (
        "warning" if any(item.get("status") == "warning" for item in quality_audits.values())
        else "partial" if any(item.get("status") in ("partial", "not_checked") for item in quality_audits.values())
        else "passed" if quality_audits else "not_checked"
    )

    # P2 item 12: loudness / silence / fps / subtitle QA for the main output.
    # Advisory only: it never flips publish_ready, but its findings join the
    # warnings and the manual listening list is recorded on the report.
    # When the manifest carries no media path (offline fixtures), skip it.
    main_media_path = main_output.get("path")
    if main_media_path:
        try:
            from media.audio import audit_audio_qa
            audio_qa = audit_audio_qa(
                main_media_path,
                duration_seconds=main_output.get("duration_seconds"),
            )
        except Exception as error:
            audio_qa = {
                "status": "not_checked",
                "reason": f"audio_qa_error:{type(error).__name__}",
                "findings": [],
                "manual_review_required": [],
            }
        previous["audio_qa"] = audio_qa
        previous["manual_review_required"] = audio_qa.get("manual_review_required") or []
        for item in audio_qa.get("findings") or []:
            warnings.append({
                "code": item.get("code", "audio_qa"),
                "message": item.get("message", "音訊檢查需要人工核對"),
                "output": "main",
                "start_seconds": item.get("start_seconds"),
            })
            warning_count += 1
        stages = _upsert_stage(
            stages,
            "manual_audio_review",
            "pending_manual_review" if audio_qa.get("status") in ("passed", "warning") else "not_checked",
            {
                "status": audio_qa.get("status"),
                "loudness_lufs": (audio_qa.get("loudness") or {}).get("integrated_loudness_lufs"),
                "silence_gap_count": len((audio_qa.get("silence") or {}).get("unexpected_gaps") or []),
                "manual_review_required": audio_qa.get("manual_review_required") or [],
            },
        )
        previous["stages"] = stages

    # 硬性指標：任一失敗即 technical_status failed、publish_ready False。
    # 過去只看主輸出驗證狀態，母帶失敗／響度超標／無字幕軌都被當成 advisory
    # 放行（2026-12-13 重測：mastering NameError 卻自評 passed）。publish_ready
    # 的最終決定權仍在獨立驗收（14 項），這裡只是不再把壞掉的成片報成 passed。
    hard_failures = []
    mastering_summary = (integrity_summary or {}).get("final_audio_mastering") or {}
    if isinstance(mastering_summary, dict) and mastering_summary.get("status") not in (None, "ok"):
        hard_failures.append({
            "code": "final_audio_mastering_failed",
            "message": "成片母帶失敗：" + str(mastering_summary.get("reason") or mastering_summary.get("status")),
            "details": mastering_summary,
        })
    audio_qa_summary = previous.get("audio_qa") or {}
    for finding in audio_qa_summary.get("findings") or []:
        if not isinstance(finding, dict):
            continue
        if finding.get("code") in ("loudness_out_of_range", "loudness_not_measured", "silence_gap"):
            hard_failures.append({
                "code": finding.get("code"),
                "message": finding.get("message"),
                "start_seconds": finding.get("start_seconds"),
            })
    main_media_path = main_output.get("path")
    if main_media_path:
        try:
            from media.audio import has_embedded_subtitle_track
            if not has_embedded_subtitle_track(main_media_path):
                hard_failures.append({
                    "code": "subtitle_track_missing",
                    "message": "成片 mp4 內沒有內嵌字幕軌（mov_text）",
                })
        except Exception:
            pass
    previous["hard_failures"] = hard_failures

    main_visual_blockers = _main_visual_publish_blockers(main_output, pipeline=pipeline)
    previous["main_visual_publish_blockers"] = main_visual_blockers
    previous["technical_status"] = (
        "failed" if hard_failures
        else "passed" if main_passed and not failed_required else "incomplete"
    )
    previous["publish_ready"] = bool(
        main_passed and not failed_required and not main_visual_blockers and not hard_failures
    )
    previous["advisory_warning_count"] = warning_count
    previous["warnings"] = warnings
    previous["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    _atomic_json(output_path, previous)

    # Build the cross-run learning report from the same normalized QA evidence.
    # Learning is advisory and must never make an otherwise valid render fail.
    try:
        from scripts.production_learning import generate_learning_report
        report_dir = os.path.dirname(os.path.abspath(output_path))
        learning = generate_learning_report(
            output_path,
            history_path=os.environ.get(
                "PRODUCTION_LEARNING_HISTORY",
                os.path.join(report_dir, "assets", "production_learning_history.json"),
            ),
            report_path=os.environ.get(
                "PRODUCTION_LEARNING_REPORT",
                os.path.join(report_dir, "production_learning_report.json"),
            ),
            policy_path=os.environ.get(
                "BROLL_LEARNING_POLICY",
                os.path.join(report_dir, "assets", "broll_learning_policy.json"),
            ),
            stage_timings_path=os.environ.get(
                "PRODUCTION_STAGE_TIMINGS",
                os.path.join(report_dir, "production_stage_timings.jsonl"),
            ),
        )
        previous = _read_json(output_path)
        stages = _upsert_stage(
            previous.get("stages") or [],
            "production_learning",
            "passed",
            {
                "finding_count": learning.get("finding_count", 0),
                "recurring_issue_count": len(
                    (learning.get("history") or {}).get("recurring_issues") or []
                ),
                "automatic_source_changes": False,
            },
        )
        previous["stages"] = stages
        _atomic_json(output_path, previous)
    except Exception as error:
        print(
            "[Production Learning] report generation skipped: "
            + type(error).__name__
        )

    print(
        "[Production QA] " + str(pipeline) + "｜technical=" + previous["technical_status"]
        + "｜outputs=" + str(len(outputs)) + "｜stages=" + str(len(previous.get("stages") or []))
        + "｜advisory_warnings=" + str(warning_count) + "｜report=" + output_path
    )
    return previous


def require_publish_ready(report_path="production_qa_report.json", *, pipeline=None):
    """Fail closed unless the current programme has a verified main MP4."""
    report = _read_json(report_path)
    expected = normalize_pipeline_name(pipeline) if pipeline else None
    actual = normalize_pipeline_name(report.get("pipeline"))
    if not report or (expected and actual != expected):
        raise RuntimeError("Production QA report is missing or belongs to another programme.")
    main = (report.get("outputs") or {}).get("main") or {}
    if report.get("technical_status") != "passed" or main.get("status") != "passed":
        raise RuntimeError(
            "Publishing blocked: the main video has not passed the shared production QA gate. "
            + str(report_path)
        )
    visual_blockers = _main_visual_publish_blockers(main, pipeline=actual)
    if visual_blockers:
        codes = ", ".join(item["code"] for item in visual_blockers)
        raise RuntimeError(
            "Publishing blocked: the main video failed the editorial visual-quality gate "
            + "(" + codes + "). " + str(report_path)
        )
    return report


class ProductionOrchestrator:
    """Shared coordinator for lifecycle events; editorial choices stay programme-specific."""

    def __init__(self, pipeline, *, report_path=None):
        self.pipeline = normalize_pipeline_name(pipeline)
        self.report_path = report_path or os.environ.get("PRODUCTION_QA_REPORT", "production_qa_report.json")
        self.stages = []

    def record_stage(self, name, status="passed", details=None):
        self.stages = _upsert_stage(self.stages, name, status, details)
        return next(row for row in self.stages if row["name"] == str(name))

    def ingest_manifest(self, manifest_path, *, integrity_path=None):
        report = update_production_qa_report(
            manifest_path, output_path=self.report_path, integrity_path=integrity_path
        )
        stages = report.get("stages") or []
        for stage in self.stages:
            stages = _upsert_stage(stages, stage["name"], stage["status"], stage.get("details"))
        report["stages"] = stages
        _atomic_json(self.report_path, report)
        return report

    def require_publish_ready(self):
        return require_publish_ready(self.report_path, pipeline=self.pipeline)
