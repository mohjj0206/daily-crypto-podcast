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


# ── Hard-failure gates（run 49108840641 教訓） ─────────────────────────
# pipeline 自評報 passed／publish_ready=true，但警告清單比上輪更長：
# 警告只算 advisory 就會放行——同樣的成品，上輪被 QA gate 擋下，本輪
# 卻被放行。以下任一發生即 hard failure（technical_status failed、
# publish_ready False、run 失敗），不再只列警告：
#   亮度平均 <40（驗收下限；production_rules luma_average_floor 預設值）
#   相關性被拒 >2 次（rendered_scene_relevance_qa.rejected）
#   Shorts 無產出（shorts_produced=false，或 short 輸出驗收未通過）
#   人工試聽待辦未完成（audio_qa 的 manual_review_required 仍待辦）
# 測試模式不上傳是「模式」，不是「品質未達標」：這四項擋的是品質，
# 測試模式的合法產出（主片本身合格）不會因此被誤擋。
BRIGHTNESS_FLOOR = 40.0
RELEVANCE_REJECTION_LIMIT = 2

# audio_qa findings 中屬於 hard failure 的代碼。響度／靜音是第四輪已有的；
# 字幕軌相關是第五輪補的：無軌／空軌／抽不出／超長／錯位都必須擋下，
# 不能只列警告（run 49108840641：字幕偏移已修好，但檢查本身仍是假陰性）。
HARD_FAILURE_AUDIO_QA_CODES = frozenset({
    "loudness_out_of_range",
    "true_peak_out_of_range",
    "loudness_not_measured",
    "silence_gap",
    "subtitle_track_missing",
    "subtitle_track_empty",
    "embedded_subtitle_track_missing",
    "embedded_subtitle_track_empty",
    "embedded_subtitle_track_overruns",
    "embedded_subtitle_track_misaligned",
    "embedded_subtitle_track_unreadable",
})


def _manual_review_completed(manifest):
    """人工試聽完成訊號：環境變數或 manifest 欄位。預設未完成——
    測試模式的成片本來就是要給人看的，沒聽過不得自評可發佈；正式模式
    由派發者在 Mo 看過測試成片後帶入（MANUAL_AUDIO_REVIEW_COMPLETED=1
    或 manifest 的 manual_audio_review_completed=true）。"""
    env = str(os.environ.get("MANUAL_AUDIO_REVIEW_COMPLETED") or "").strip().lower()
    if env in {"1", "true", "yes", "on"}:
        return True
    manifest = manifest if isinstance(manifest, dict) else {}
    if manifest.get("manual_audio_review_completed") is True:
        return True
    review = manifest.get("manual_audio_review")
    if isinstance(review, dict) and str(review.get("status") or "").strip().lower() == "completed":
        return True
    return False


def _manual_listen_pending(audio_qa):
    """True when the pipeline's own manual-listen checklist is still open."""
    if not isinstance(audio_qa, dict) or not audio_qa:
        return False
    if audio_qa.get("manual_listen_status") == "completed":
        return False
    if audio_qa.get("manual_listen_status") == "pending":
        return True
    # 舊形狀（無 manual_listen_status 欄位）：待辦清單非空即為待辦。
    return bool(audio_qa.get("manual_review_required"))


def _shorts_status_from_manifest(manifest):
    """Normalize the Shorts outcome declared by a manifest.

    Returns None when the manifest says nothing about Shorts at all —
    absence is not evidence of failure (other pipelines may not produce
    Shorts). An explicit negative (shorts_produced=false) is.
    """
    manifest = manifest if isinstance(manifest, dict) else {}
    for key in ("shorts", "short_output", "short_render"):
        block = manifest.get(key)
        if isinstance(block, dict) and block:
            return block
    return None


def _shorts_produced(block):
    """True/False when the Shorts block states an outcome, else None."""
    if not isinstance(block, dict):
        return None
    for key in ("shorts_produced", "produced", "has_output", "publishable"):
        if key in block:
            return bool(block.get(key))
    status = str(block.get("status") or "").strip().lower()
    if status in ("passed", "ok", "completed"):
        return True
    if status in ("failed", "failed_or_no_output", "no_output"):
        return False
    return None


def _shorts_safety_failed(block):
    """True when the Shorts safety check explicitly failed, else None."""
    safety = block.get("safety_check") if isinstance(block, dict) else None
    if not isinstance(safety, dict) or not safety:
        return None
    if "passed" in safety:
        return not bool(safety.get("passed"))
    status = str(safety.get("status") or "").strip().lower()
    if status in ("passed", "ok"):
        return False
    if status in ("failed", "rejected", "blocked"):
        return True
    return None


def _collect_hard_failures(*, main_output, outputs, shorts, audio_qa,
                           mastering_summary, quality_audits=None,
                           post_render_status=None, strict_review=None,
                           scene_claims=None):
    """Collect every hard failure from already-normalized QA evidence.

    update_production_qa_report（建報告時）與 require_publish_ready
    （讀舊報告把關時）共用同一份判定：舊報告就算寫著 publish_ready=true，
    只要內容本身有硬傷，gate 也必須擋下。
    """
    main_output = main_output if isinstance(main_output, dict) else {}
    outputs = outputs if isinstance(outputs, dict) else {}
    hard_failures = []

    # 成片母帶（第四輪既有）：母帶失敗時響度與字幕軌一定是壞的。
    if isinstance(mastering_summary, dict) and mastering_summary.get("status") not in (None, "ok"):
        hard_failures.append({
            "code": "final_audio_mastering_failed",
            "message": "成片母帶失敗：" + str(mastering_summary.get("reason") or mastering_summary.get("status")),
            "details": mastering_summary,
        })

    # 音訊 QA findings：響度／靜音（第四輪既有）＋字幕軌（第五輪補）。
    audio_qa = audio_qa if isinstance(audio_qa, dict) else {}
    for finding in audio_qa.get("findings") or []:
        if not isinstance(finding, dict):
            continue
        if finding.get("code") in HARD_FAILURE_AUDIO_QA_CODES:
            hard_failures.append({
                "code": finding.get("code"),
                "message": finding.get("message"),
                "start_seconds": finding.get("start_seconds"),
            })

    # 無內嵌字幕軌（audio_qa 未跑或量不到時的獨立防線；第四輪既有）。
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

    # 亮度平均 <40（run 49108840641：36.98，卻只列警告就放行）。
    # visual QA 自己的 low_average_luma 警告為準（它已套用設定的下限）；
    # 沒有該警告但數字仍在時，以驗收下限 40.0 再擋一次。
    frame_qa = main_output.get("rendered_visual_qa") or {}
    average_luma = frame_qa.get("average_luma")
    low_luma_warnings = [
        item for item in (frame_qa.get("warnings") or [])
        if isinstance(item, dict) and str(item.get("code") or "") == "low_average_luma"
    ]
    if low_luma_warnings:
        warning = low_luma_warnings[0]
        hard_failures.append({
            "code": "low_average_luma",
            "message": (
                "成片平均亮度 "
                f"{warning.get('average_luma')} 低於下限 "
                f"{warning.get('floor', BRIGHTNESS_FLOOR)}，畫面偏暗"
            ),
            "details": {
                "average_luma": warning.get("average_luma"),
                "floor": warning.get("floor", BRIGHTNESS_FLOOR),
            },
        })
    elif isinstance(average_luma, (int, float)) and average_luma < BRIGHTNESS_FLOOR:
        hard_failures.append({
            "code": "low_average_luma",
            "message": f"成片平均亮度 {average_luma} 低於下限 {BRIGHTNESS_FLOOR}，畫面偏暗",
            "details": {"average_luma": average_luma, "floor": BRIGHTNESS_FLOOR},
        })

    # 相關性被拒 >2 次（run 49108840641：5 拒，被拒素材照樣上片）。
    # 2 次（含）以下仍是 advisory，與既有 Mini Story 測試一致。
    scene_qa = main_output.get("rendered_scene_relevance_qa") or {}
    rejected = scene_qa.get("rejected")
    if rejected is None:
        rejected = (main_output.get("visual_quality_summary") or {}).get("scene_rejected_count")
    try:
        rejected_count = int(rejected) if rejected is not None else 0
    except (TypeError, ValueError):
        rejected_count = 0
    if rejected_count > RELEVANCE_REJECTION_LIMIT:
        hard_failures.append({
            "code": "scene_relevance_rejected",
            "message": (
                "成片抽樣相關性被拒 "
                f"{rejected_count} 處（上限 {RELEVANCE_REJECTION_LIMIT}），"
                "被拒素材不得上片"
            ),
            "details": {
                "rejected": rejected_count,
                "accepted": scene_qa.get("accepted"),
                "unavailable": scene_qa.get("unavailable"),
                "limit": RELEVANCE_REJECTION_LIMIT,
            },
        })

    # Shorts 無產出（run 49108840641：short_visual 僅 6.43s 無音軌，
    # publishable_short_file=false，但 run 結論仍是 success）。
    shorts_block = shorts if isinstance(shorts, dict) else None
    # 時長閘門擋下（>45s 不上傳 Shorts、主片照常公開，2026-12-19
    # 定版）不是製作失敗，不列 hard failure；其餘無產出照擋。
    _shorts_gate_skipped = "SHORTS_DURATION_GATE_SKIPPED" in str(
        (shorts_block or {}).get("reason") or "")
    if _shorts_produced(shorts_block) is False and not _shorts_gate_skipped:
        hard_failures.append({
            "code": "shorts_not_produced",
            "message": "Shorts 無產出（short 渲染未交出成片），run 不可報 success",
            "details": {
                "render_status": (shorts_block or {}).get("status"),
                "reason": (shorts_block or {}).get("reason"),
            },
        })
    if _shorts_safety_failed(shorts_block):
        hard_failures.append({
            "code": "shorts_safety_check_failed",
            "message": "Shorts 安全區驗收未通過，拒絕出片",
            "details": (shorts_block or {}).get("safety_check"),
        })
    short_output = outputs.get("short")
    if isinstance(short_output, dict) and short_output.get("status") not in (None, "passed"):
        hard_failures.append({
            "code": "short_output_failed",
            "message": "Shorts 輸出驗收未通過：" + str(short_output.get("status")),
            "details": {"status": short_output.get("status")},
        })

    # QA not_checked 不得 publish（Mo 2026-12-22 12:28 嚴格審查鐵則；
    # 前身 2026-12-22 整片審計：18 維度只過 4 個、12 個 not_checked，
    # 仍 publish_ready=true）。
    # 核心證據維度（字幕／旁白對齊／結尾 CTA／ASR／素材多樣性）
    # not_checked 永遠硬擋，逐幕證據清單也不能替代。
    # 非核心量測維度（motion/effect/design/occupancy 等 renderer
    # 未記錄或樣本不足）not_checked 時，沒有合格的整片逐幕證據
    # 清單同樣硬擋——未查不得裸 publish；有整片親眼看完聽完的
    # 證據清單時，由人眼審查覆蓋這些量測缺口（抽幀量測本來就
    # 不算驗證，人眼才是），但仍列在報告 not_checked_dimensions
    # 追蹤，不得宣稱量測通過。依設計不查的項目必須在審計端標
    # not_applicable（如 Shorts ASR 停用），不得用 not_checked 混過去。
    # 完全沒有審計的舊夾具不由此擋（由嚴格審查證據閘門判定）。
    _CORE_QA_DIMENSIONS = {
        "subtitle_timeline_integrity", "narration_timing_alignment",
        "narration_subtitle_content", "narration_slide_content",
        "ending_cta", "final_audio_asr", "visual_asset_diversity",
    }
    try:
        from media.strict_review_gate import evidence_reasons as _ev_reasons
        _evidence_ok = not _ev_reasons(strict_review)
    except Exception:
        _evidence_ok = False
    audits = quality_audits if isinstance(quality_audits, dict) else {}
    main_audit = audits.get("main") if isinstance(audits.get("main"), dict) else {}
    not_checked = [
        f"main:{d}" for d in (main_audit.get("not_checked_dimensions") or [])
        if d in _CORE_QA_DIMENSIONS or not _evidence_ok
    ]
    if main_audit and not_checked:
        hard_failures.append({
            "code": "qa_dimensions_not_checked",
            "message": ("成片 QA 維度未檢查（not_checked），不得 publish_ready："
                        + ", ".join(not_checked[:12])),
            "details": {"post_render_quality_status": post_render_status,
                        "not_checked_dimensions": not_checked},
        })

    # 嚴格審查鐵則（Mo 2026-12-22 12:28，media/strict_review_gate.py）：
    # 宣稱真實／官方截圖的幕素材非 official_screenshot＝宣稱與畫面
    # 不符，說謊等級，一律硬擋（含 test_mode 預覽）。逐幕證據清單
    # 缺失／不完整／有幕未通過／不是整片看完聽完，擋 publish_ready；
    # 只在主片已產出（status=passed）時判定，Shorts 先到的合併報告
    # 不提前判死。test_mode 預覽豁免證據缺失類理由在
    # require_publish_ready 處理（預覽是做審查用的片）。
    try:
        from media.strict_review_gate import strict_review_reasons
        _strict_reasons = strict_review_reasons(
            scenes=scene_claims, evidence=strict_review)
    except Exception as error:  # 閘門本身壞掉＝fail-closed，不得放行
        _strict_reasons = [
            "strict_review_evidence_missing:嚴格審查閘門執行失敗 "
            + type(error).__name__]
    for reason in _strict_reasons:
        code = reason.split(":", 1)[0]
        if code == "claim_vs_visual_mismatch":
            hard_failures.append({
                "code": code,
                "message": "宣稱與畫面不符（嚴格審查鐵則）："
                           + reason.split(":", 1)[1],
                "details": {"reason": reason},
            })
        elif main_output.get("status") == "passed":
            hard_failures.append({
                "code": code,
                "message": "嚴格審查證據未齊，不得 publish_ready："
                           + reason.split(":", 1)[1],
                "details": {"reason": reason},
            })

    # 人工試聽待辦未完成（run 49108840641：警告清單列著待辦，照樣放行）。
    # 只在 audio_qa 真的跑過時判定；主片無路徑、audio_qa 沒跑的舊夾具不擋。
    if _manual_listen_pending(audio_qa):
        hard_failures.append({
            "code": "manual_audio_review_pending",
            "message": "人工試聽待辦未完成（開頭／靜止段／結尾試聽），不得自評 publish_ready",
            "details": {
                "manual_review_required": audio_qa.get("manual_review_required") or [],
            },
        })
    return hard_failures


def _report_hard_failures(report):
    """Re-derive hard failures from a stored QA report's own contents."""
    report = report if isinstance(report, dict) else {}
    outputs = report.get("outputs") or {}
    return _collect_hard_failures(
        main_output=outputs.get("main") or {},
        outputs=outputs,
        shorts=report.get("shorts"),
        audio_qa=report.get("audio_qa"),
        mastering_summary=(report.get("content_integrity") or {}).get("final_audio_mastering"),
        quality_audits=report.get("post_render_quality_audits"),
        post_render_status=report.get("post_render_quality_status"),
        strict_review=report.get("strict_review_evidence"),
        scene_claims=report.get("scene_claims"),
    )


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
    # advisory 計數單一來源（第七輪小修）：過去 warning_count 從各 summary
    # 的 warning_count 累加、warnings 清單卻只收部分來源，出現
    # advisory_warning_count=7 但清單只有 5 條。現在每個計數都必須有
    # 對應 warnings 條目（彙總條目帶 count），總數由清單加總得出。
    warnings = []

    def add_warning(entry, count=1):
        count = int(count or 0)
        if count <= 0:
            return
        entry = dict(entry)
        entry["count"] = count
        warnings.append(entry)

    for visual in previous.get("visual_reports", {}).values():
        for summary_key in ("visual_timeline_summary", "subtitle_timeline_summary"):
            summary = visual.get(summary_key) or {}
            add_warning({
                "code": summary_key + "_warning",
                "message": summary_key + " 有 advisory 警告（詳見 visual_reports）",
            }, summary.get("warning_count") or 0)
        visual_quality = visual.get("visual_quality_summary") or {}
        if visual_quality.get("status") == "warning":
            add_warning({
                "code": "visual_quality_warning",
                "message": "visual_quality_summary 狀態為 warning",
            })
        alignment = visual.get("narration_visual_alignment") or {}
        alignment_warnings = alignment.get("warnings") or []
        for warning in alignment_warnings:
            add_warning({
                "code": warning.get("code", "narration_alignment"),
                "message": warning.get("message", "旁白、畫面或字幕對應需檢查"),
                "segment": warning.get("segment"),
                "coverage_ratio": warning.get("coverage_ratio"),
            })
        add_warning({
            "code": "narration_alignment_warning",
            "message": "narration_visual_alignment 另有未逐條列出的警告",
        }, int(alignment.get("warning_count") or 0) - len(alignment_warnings))
    if integrity_summary.get("status") == "warning":
        add_warning({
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
            add_warning({
                "code": finding.get("code", "production_quality_warning"),
                "message": finding.get("message", "成片後品質核對需要檢查"),
                "output": output_name,
                "segment": detail.get("segment"),
                "start_seconds": detail.get("start_seconds"),
                "coverage_ratio": detail.get("ratio", detail.get("relevance_ratio")),
            })
    previous["post_render_quality_audits"] = quality_audits
    previous["post_render_quality_status"] = (
        "warning" if any(item.get("status") == "warning" for item in quality_audits.values())
        else "partial" if any(item.get("status") in ("partial", "not_checked") for item in quality_audits.values())
        else "passed" if quality_audits else "not_checked"
    )

    # P2 item 12: loudness / silence / fps / subtitle QA for the main output.
    # 音訊 QA 屬於主片：只有含 main 輸出的 manifest 才（重）算它。
    # Shorts manifest 沒有 main 的字幕時間軸，拿它的時間軸去比主片會誤判
    # 錯位；且重算會蓋掉主 manifest 那次較嚴格的對位檢查。
    # 字幕對位用 manifest 自己的 subtitle_timeline（預期事件）比首／末事件；
    # 沒有預期事件時退回口播窗口起點。人工試聽完成訊號見 _manual_review_completed。
    manifest_has_main = "main" in (manifest.get("output_validation") or {})
    main_media_path = main_output.get("path")
    manual_completed = _manual_review_completed(manifest)
    # 完成訊號在一次 run 內只會從 False 變 True（主 manifest 帶入後，
    # Shorts manifest 沒帶也不應把它清掉）；audio_qa 內的狀態為準。
    previous["manual_audio_review_completed"] = bool(
        previous.get("manual_audio_review_completed") or manual_completed
    )
    if main_media_path and manifest_has_main:
        try:
            from media.audio import audit_audio_qa
            subtitle_summary = manifest.get("subtitle_timeline_summary") or {}
            audio_qa = audit_audio_qa(
                main_media_path,
                duration_seconds=main_output.get("duration_seconds"),
                expected_subtitle_events=manifest.get("subtitle_timeline"),
                narration_start_seconds=subtitle_summary.get("narration_start_seconds"),
                manual_review_completed=manual_completed,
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
            add_warning({
                "code": item.get("code", "audio_qa"),
                "message": item.get("message", "音訊檢查需要人工核對"),
                "output": "main",
                "start_seconds": item.get("start_seconds"),
            })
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

    # Shorts 產出狀態：manifest 明確宣告時才記（沒有宣告＝不判定）。
    manifest_shorts = _shorts_status_from_manifest(manifest)
    if manifest_shorts is not None:
        previous["shorts"] = manifest_shorts

    # 硬性指標：任一失敗即 technical_status failed、publish_ready False。
    # 過去只看主輸出驗證狀態，母帶失敗／響度超標／無字幕軌都被當成 advisory
    # 放行（2026-12-13 重測：mastering NameError 卻自評 passed）。publish_ready
    # 的最終決定權仍在獨立驗收（14 項），這裡只是不再把壞掉的成片報成 passed。
    # 第五輪（run 49108840641）：亮度、相關性被拒、Shorts 無產出、人工試聽
    # 待辦四項同樣列為 hard failure——見 _collect_hard_failures。
    # 嚴格審查鐵則證據（Mo 2026-12-22 12:28）：manifest 帶入逐幕
    # 證據清單（dict 或 JSON 檔路徑）與逐幕宣稱／素材清單
    # （scene_claims／scenes／assets），存進報告供 require_publish_ready
    # 從舊報告重算；後到 manifest 沒帶不清除先前證據（同 manual review）。
    try:
        from media.strict_review_gate import resolve_evidence
        _manifest_evidence = resolve_evidence(
            os.environ.get("STRICT_REVIEW_EVIDENCE_PATH")
            or manifest.get("strict_review_evidence")
            or manifest.get("scene_evidence_checklist")
            or manifest.get("strict_review"),
            base_dir=os.path.dirname(os.path.abspath(manifest_path)))
    except Exception:
        _manifest_evidence = None
    if _manifest_evidence is not None:
        previous["strict_review_evidence"] = _manifest_evidence
    for _claims_key in ("scene_claims", "scenes", "assets"):
        if isinstance(manifest.get(_claims_key), list) and manifest[_claims_key]:
            previous["scene_claims"] = manifest[_claims_key]
            break

    hard_failures = _collect_hard_failures(
        main_output=main_output,
        outputs=outputs,
        shorts=previous.get("shorts"),
        audio_qa=previous.get("audio_qa"),
        mastering_summary=(integrity_summary or {}).get("final_audio_mastering"),
        quality_audits=previous.get("post_render_quality_audits"),
        post_render_status=previous.get("post_render_quality_status"),
        strict_review=previous.get("strict_review_evidence"),
        scene_claims=previous.get("scene_claims"),
    )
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
    previous["advisory_warning_count"] = sum(
        int(item.get("count") or 1) for item in warnings
    )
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
        + "｜advisory_warnings=" + str(previous.get("advisory_warning_count", 0))
        + "｜report=" + output_path
    )
    return previous


# 不公開驗收上傳（unlisted/private）與 test_mode 預覽同理：成品是
# 拿來做整片逐幕審查的，逐幕證據清單是審查「之後」才產生的，要求
# 上傳前先有證據＝死結（2026-12-25 日報 run 51666107192：主片
# 621.3s 渲染完成、唯一 hard failure 是
# strict_review_evidence_missing，unlisted 驗收上傳被擋、Mo 無片
# 可看）。證據缺失類理由只擋 public；宣稱與畫面不符
# （claim_vs_visual_mismatch）、逐幕未通過
# （strict_review_scene_failed）與其他 hard failure 不公開也照擋，
# 不合格成品不得交付。privacy 未指定時讀 YT_PRIVACY_STATUS，未設
# 或非法值一律當 public（fail-closed，呼叫端必須明傳實際隱私）。
_REVIEW_UPLOAD_EXEMPT_CODES = frozenset({
    "manual_audio_review_pending",
    "strict_review_evidence_missing",
    "strict_review_not_full_watch_listen",
    "strict_review_scene_incomplete",
})


def _resolve_privacy_status(privacy_status):
    value = privacy_status
    if value is None:
        value = os.environ.get("YT_PRIVACY_STATUS")
    value = str(value or "").strip().lower()
    return value if value in {"public", "unlisted", "private"} else "public"


def require_publish_ready(report_path="production_qa_report.json", *, pipeline=None,
                          privacy_status=None):
    """Fail closed unless the current programme has a verified main MP4.

    privacy_status=unlisted/private 是不公開驗收上傳：逐幕證據缺失
    類理由與人工試聽待辦不擋（審查在驗收片上做，公開前再複核），
    其餘 hard failure 照擋。public／未指定一律全擋。
    """
    report = _read_json(report_path)
    expected = normalize_pipeline_name(pipeline) if pipeline else None
    actual = normalize_pipeline_name(report.get("pipeline"))
    if not report or (expected and actual != expected):
        raise RuntimeError("Production QA report is missing or belongs to another programme.")
    main = (report.get("outputs") or {}).get("main") or {}
    # 舊報告也可能寫著 technical_status passed／publish_ready true（run
    # 49108840641 的自評就是這樣放行的）。只信當下狀態不夠：按同一套硬性
    # 指標從報告內容重算一次，有硬傷就擋下，不讓舊版自評背書。
    # 錯誤訊息帶上 hard failure 代碼，否則 job log 只看到「沒通過」，
    # 查不到是哪一項擋下的。
    stored_failures = _report_hard_failures(report)
    # test_mode 成片本來就是給人試聽的預覽：人工試聽待辦不擋預覽完成，
    # 只擋正式發布（run 50228515782：test 渲染完成卻被此閘門判失敗，
    # Mo 看不到預覽、正式版也無從帶入試聽完成訊號）。其他硬傷照擋。
    # 嚴格審查鐵則（Mo 2026-12-22 12:28）同理：預覽是整片逐幕審查
    # 用的片，證據清單缺失類理由不擋預覽；但宣稱與畫面不符
    # （claim_vs_visual_mismatch）與逐幕未通過（strict_review_scene_failed）
    # 是不合格成品，預覽也照擋，不得交付。
    _is_test = str(os.environ.get("TEST_MODE") or "").strip().lower() in {
        "1", "true", "yes", "on"}
    _privacy = _resolve_privacy_status(privacy_status)
    _review_upload = _is_test or _privacy != "public"
    if _review_upload:
        _exempted = [item["code"] for item in stored_failures
                     if item["code"] in _REVIEW_UPLOAD_EXEMPT_CODES]
        if _exempted:
            print("[Production QA] 不公開驗收上傳（privacy=" + _privacy
                  + "）：逐幕證據／試聽待辦公開前複核，本次不擋："
                  + ", ".join(_exempted))
        stored_failures = [
            item for item in stored_failures
            if item["code"] not in _REVIEW_UPLOAD_EXEMPT_CODES
        ]
    failure_codes = ", ".join(item["code"] for item in stored_failures)
    _review_upload_ok = (
        _review_upload
        and not stored_failures
        and main.get("status") == "passed"
    )
    if not _review_upload_ok and (
        report.get("technical_status") != "passed" or main.get("status") != "passed"
    ):
        raise RuntimeError(
            "Publishing blocked: the main video has not passed the shared production QA gate"
            + (" (" + failure_codes + "). " if failure_codes else ". ")
            + str(report_path)
        )
    if stored_failures:
        raise RuntimeError(
            "Publishing blocked: the main video failed the shared production QA gate "
            + "(" + failure_codes + "). " + str(report_path)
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

    def require_publish_ready(self, privacy_status=None):
        return require_publish_ready(
            self.report_path, pipeline=self.pipeline,
            privacy_status=privacy_status)
