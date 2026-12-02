"""Cross-run production diagnostics and conservative self-learning recommendations.

This module learns from QA evidence, not by rewriting production source code.
It creates a standalone report and keeps a bounded, idempotent run history.
"""
import json
import os
from datetime import datetime, timezone

from media.broll_learning import update_policy as update_broll_learning_policy


SCHEMA_VERSION = 1
MAX_HISTORY_RUNS = 100


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _atomic_json(path, payload):
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temporary, path)


def _finding(code, message, *, source, severity="warning", details=None):
    return {
        "code": str(code or "unspecified"),
        "message": str(message or "需要檢查的製片品質項目"),
        "source": str(source),
        "severity": str(severity),
        "details": details or {},
    }


def collect_findings(qa_report):
    """Collect actionable evidence from the shared QA report without guessing."""
    findings = []
    seen = set()

    def add(item):
        key = (
            item["code"],
            str(item["details"].get("output") or ""),
            str(item["details"].get("segment")),
            str(item["details"].get("start_seconds")),
            item["message"],
        )
        if key not in seen:
            seen.add(key)
            findings.append(item)

    for warning in qa_report.get("warnings") or []:
        if isinstance(warning, dict):
            add(_finding(
                warning.get("code"), warning.get("message"),
                source="production_qa_report",
                details={k: warning.get(k) for k in (
                    "output", "segment", "coverage_ratio", "start_seconds", "end_seconds",
                    "visual_segment_ids", "subtitle_segment_ids"
                ) if warning.get(k) is not None},
            ))

    integrity = qa_report.get("content_integrity") or {}
    if integrity.get("status") == "warning":
        add(_finding(
            "slide_dialogue_coverage",
            integrity.get("warning") or "逐字稿與投影片口播內容覆蓋率不足",
            source="content_integrity",
            details={
                "coverage_ratio": integrity.get("slide_dialogue_coverage_ratio"),
                "unassigned_spoken_chars": integrity.get("unassigned_spoken_chars"),
            },
        ))

    for report_name, visual in (qa_report.get("visual_reports") or {}).items():
        if not isinstance(visual, dict):
            continue
        alignment = visual.get("narration_visual_alignment") or {}
        for warning in alignment.get("warnings") or []:
            if isinstance(warning, dict):
                add(_finding(
                    warning.get("code"), warning.get("message"),
                    source=report_name,
                    details={k: warning.get(k) for k in (
                        "segment", "coverage_ratio", "start_seconds", "end_seconds"
                    ) if warning.get(k) is not None},
                ))
        timeline = visual.get("timeline_quality") or {}
        for warning in timeline.get("warnings") or []:
            if isinstance(warning, dict):
                add(_finding(
                    warning.get("code"), warning.get("message"),
                    source=report_name,
                    details={k: warning.get(k) for k in (
                        "segment", "seconds", "threshold_seconds"
                    ) if warning.get(k) is not None},
                ))
        subtitle = visual.get("subtitle_timeline_summary") or {}
        for warning in subtitle.get("warnings") or []:
            if isinstance(warning, dict):
                add(_finding(
                    warning.get("code"), warning.get("message"),
                    source=report_name + ":subtitles",
                    details={k: warning.get(k) for k in (
                        "segment", "seconds", "coverage_ratio"
                    ) if warning.get(k) is not None},
                ))

    for output_name, output in (qa_report.get("outputs") or {}).items():
        if not isinstance(output, dict):
            continue
        quality_audit = output.get("production_quality_audit") or {}
        for warning in quality_audit.get("findings") or []:
            if not isinstance(warning, dict):
                continue
            details = dict(warning.get("details") or {})
            details["output"] = output_name
            add(_finding(
                warning.get("code") or "production_quality_warning",
                warning.get("message") or "成片後品質核對發現需要檢查的項目",
                source=output_name + ":post_render_quality_audit",
                details=details,
            ))
        asr_qa = quality_audit.get("dimensions", {}).get("final_audio_asr") or {}
        asr_status = str(asr_qa.get("status") or "")
        if asr_status in ("skipped", "unavailable", "not_checked"):
            add(_finding(
                "final_audio_asr_unavailable",
                "最終 MP4 音軌 ASR 抽查未完成；這代表缺少音訊交叉核對證據，不代表旁白已通過",
                source=output_name + ":final_audio_asr",
                details={
                    "output": output_name,
                    "status": asr_status,
                    "reason": asr_qa.get("reason"),
                    "requested_sample_count": asr_qa.get("requested_sample_count"),
                    "requested_sample_window_seconds": asr_qa.get("requested_sample_window_seconds"),
                },
            ))
        frame_qa = output.get("rendered_visual_qa") or {}
        frame_status = str(frame_qa.get("status") or "")
        if frame_qa and frame_status in ("skipped", "unavailable", "not_checked"):
            add(_finding(
                "rendered_visual_qa_unavailable",
                "成片影格 QA 未能完成；這代表缺少檢查證據，不代表畫面品質通過",
                source=output_name + ":rendered_visual_qa",
                details={
                    "output": output_name,
                    "status": frame_status,
                    "reason": frame_qa.get("reason"),
                    "sample_count": frame_qa.get("sample_count", 0),
                },
            ))
        for warning in frame_qa.get("warnings") or []:
            if isinstance(warning, dict):
                add(_finding(
                    warning.get("code") or "rendered_frame_warning",
                    warning.get("message") or "成片影格檢查發現異常",
                    source=output_name + ":rendered_visual_qa",
                    details={k: warning.get(k) for k in (
                        "timestamp_seconds", "start_seconds", "end_seconds",
                        "sample_index", "seconds"
                    ) if warning.get(k) is not None},
                ))

        scene_qa = output.get("rendered_scene_relevance_qa") or {}
        scene_unavailable = int(scene_qa.get("unavailable") or sum(
            1 for scene in (scene_qa.get("scenes") or [])
            if isinstance(scene, dict) and scene.get("status") == "unavailable"
        ))
        scene_status = str(scene_qa.get("status") or "")
        if scene_unavailable > 0 or scene_status in ("unavailable", "skipped"):
            add(_finding(
                "rendered_scene_relevance_incomplete",
                "成片場景語意抽查有部分或全部樣本無法判讀；不可將其視為素材相關性通過或拒絕",
                source=output_name + ":rendered_scene_relevance_qa",
                details={
                    "output": output_name,
                    "status": scene_status,
                    "attempted": int(scene_qa.get("attempted") or 0),
                    "accepted": int(scene_qa.get("accepted") or 0),
                    "rejected": int(scene_qa.get("rejected") or 0),
                    "unavailable": scene_unavailable,
                },
            ))
        for scene in scene_qa.get("scenes") or []:
            if not isinstance(scene, dict) or scene.get("status") != "rejected":
                continue
            relevance = scene.get("relevance") or {}
            add(_finding(
                "scene_relevance_rejected",
                relevance.get("reason") or scene.get("reason") or "抽樣畫面與場景主題相似度未達門檻",
                source=output_name + ":rendered_scene_relevance_qa",
                details={
                    "segment": scene.get("segment"),
                    "timestamp_seconds": scene.get("timestamp_seconds"),
                    "query": scene.get("query"),
                    "score": relevance.get("score"),
                    "threshold": relevance.get("threshold"),
                    "reason": relevance.get("reason"),
                    "model": relevance.get("model"),
                },
            ))

    if qa_report.get("technical_status") == "incomplete":
        main = (qa_report.get("outputs") or {}).get("main") or {}
        if main.get("status") != "passed":
            add(_finding(
                "main_output_not_passed",
                "主影片未通過媒體輸出驗證；不可發布",
                source="output_validation",
                severity="critical",
                details={"main_status": main.get("status", "missing")},
            ))

    return findings


_RECOMMENDATIONS = {
    "narration_without_visual_coverage": (
        "檢查該口播區間的場景切換與視覺時間軸；必要時補足對應畫面，勿只延長上一張靜態圖。"
    ),
    "narration_without_subtitle_coverage": (
        "檢查該段 TTS 與字幕事件是否使用同一 NarrationTimeline 時間基準。"
    ),
    "scene_relevance_rejected": (
        "檢查 storyboard 的 visual_query、素材搜尋詞與實際素材；先改善查詢與素材選擇，不要直接降低相似度門檻。"
    ),
    "dark_frames_detected": "檢查對應時間的 FFmpeg 合成、轉場輸入與素材解碼，確認黑畫面是否只是預期轉場。",
    "visual_stall_suspected": "檢查素材是否為靜態影格、重複影格或動畫濾鏡未生效。",
    "long_still_run_suspected": "檢查連續靜止區間，評估替換動態素材、拆分場景或加上有效的鏡頭運動。",
    "long_visual_segment": "檢查場景節奏，評估拆分場景、加入動態素材或更換視覺焦點。",
    "slide_dialogue_coverage": "回查逐字稿分配流程，找出未進入投影片的口播內容，避免摘要過度濃縮。",
    "main_output_not_passed": "先修復主 MP4 的編碼、音訊或時長驗證；在通過前保持禁止發布。",
    "subtitle_text_mismatch": "逐段比對 TTS 實際文字與字幕事件，確認沒有漏句、錯字、重複或字幕時間配置錯誤。",
    "visual_timeline_outside_video": "檢查簡報場景起訖時間與成片實際時長，確認沒有超出影片或錯誤負起點。",
    "slide_content_low_overlap": "回查該頁投影片文字與口播內容，確認沒有錯頁、套用錯誤簡報或摘要遺漏核心名詞。",
    "rendered_visual_qa_unavailable": "檢查 FFmpeg 影格抽取、輸入 MP4 可讀性與抽樣執行錯誤；檢查缺席不能視為通過。",
    "visual_motion_repetition": "檢查同集簡報的 motion 分布與分鏡設定；在不犧牲資訊可讀性的前提下輪替縮放、平移與視差，避免全片只用單一鏡頭動作。",
    "visual_transition_repetition": "檢查同集 transition 分布；在保留 cut 作為中性剪接的前提下，適度輪替 fade、dissolve、wipe，避免每頁使用相同入場效果。",
    "visual_effect_metadata_incomplete": "檢查每日簡報是否將解析後的 camera motion 與 transition 傳入渲染器，並確認主視覺時間軸保留同一組實際效果資料。",
    "rendered_scene_relevance_incomplete": "檢查 OpenCLIP 模型載入、影格擷取及執行環境；先恢復 QA 可用性，不要把無法判讀的素材當成相關或不相關。",
    "rendered_visual_integrity_warning": "依報告時間點抽查成片畫面，修正黑畫面、停格、解碼或合成問題。",
    "rendered_scene_relevance_warning": "依抽樣時間點檢查實際畫面與該頁主題，修正 visual_query 或素材選擇。",
    "github_release_publish_failed": "影片與 YouTube 上傳可能已完成；先檢查 GitHub Releases 資產上傳錯誤並採有限次 5xx 重試，不要重跑會上傳 YouTube 的 production workflow。",
    "production_quality_audit_unavailable": "先修復成片後品質稽核模組，避免品質核對缺席卻被誤認為通過。",
    "final_audio_asr_mismatch": "依 ASR 抽樣時間點聽取最終 MP4 音軌，確認旁白、剪接與字幕是否一致；不要只修改逐字稿來掩蓋實際音軌問題。",
    "final_audio_asr_unavailable": "檢查本機 faster-whisper、FFmpeg 音訊抽取與 ASR_AUDIT_ENABLED 設定；先恢復音軌抽查證據，不要將未檢查當成旁白通過。",
}


def _recommendations(findings, recurring):
    recommendations = []
    seen = set()
    for finding in findings:
        code = finding.get("code")
        text = _RECOMMENDATIONS.get(
            code, "依報告中的來源檔、時間位置與證據檢查對應製片階段。"
        )
        if text not in seen:
            seen.add(text)
            recommendations.append({
                "issue_code": code,
                "action": text,
                "priority": "high" if finding.get("severity") == "critical" else "normal",
            })
    for item in recurring:
        if item.get("run_count", 0) >= 3:
            text = "此問題已跨多次製片重複發生，應列入共用核心修正，而非只對單一節目加例外處理。"
            if text not in seen:
                seen.add(text)
                recommendations.append({
                    "issue_code": item["code"],
                    "action": text,
                    "priority": "high",
                })
    return recommendations



def _audience_learning_summary(path=None):
    """Attach read-only YouTube audience evidence when the analytics workflow has run."""
    path = path or os.environ.get("YOUTUBE_ANALYTICS_REPORT", "assets/youtube_analytics_report.json")
    analytics = _read_json(path)
    if analytics.get("status") != "ok":
        return {"status": analytics.get("status", "not_available"),
                "reason": analytics.get("reason", "尚未取得 YouTube Analytics 資料"),
                "video_count": 0, "format_benchmarks": {}, "recommendations": []}
    return {"status": "available", "period": analytics.get("period") or {},
            "video_count": len(analytics.get("videos") or []),
            "format_benchmarks": analytics.get("format_benchmarks") or {},
            "recommendations": analytics.get("recommendations") or [],
            "retention_curves_requested": analytics.get("retention_curves_requested", 0)}


def generate_learning_report(
    qa_report_path="production_qa_report.json",
    *,
    history_path=None,
    report_path=None,
    broll_audit_path=None,
    stage_timings_path="production_stage_timings.jsonl",
    policy_path=None,
):
    """Generate one run report and update a bounded, idempotent cross-run history."""
    qa = _read_json(qa_report_path)
    if not qa:
        raise FileNotFoundError("Production QA report is missing or invalid: " + str(qa_report_path))

    history_path = history_path or os.environ.get(
        "PRODUCTION_LEARNING_HISTORY", "assets/production_learning_history.json"
    )
    report_path = report_path or os.environ.get(
        "PRODUCTION_LEARNING_REPORT", "production_learning_report.json"
    )
    run_id = str(qa.get("run_id") or os.environ.get("GITHUB_RUN_ID") or ("local-" + str(os.getpid())))
    pipeline = str(qa.get("pipeline") or "unknown")
    findings = collect_findings(qa)
    if str(os.environ.get("TEST_MODE", "false")).lower() == "true":
        report = {
            "schema_version": SCHEMA_VERSION,
            "run_id": run_id,
            "pipeline": pipeline,
            "test_mode": True,
            "findings": findings,
            "finding_count": len(findings),
            "recommended_actions": _recommendations(findings, []),
            "broll_learning": {"query_count": 0, "broll_audit_available": False},
            "stage_performance": {"slowest_stages": [], "stage_timings": {}},
        }
        _atomic_json(report_path, report)
        qa["learning_report"] = report
        qa["learning_report_path"] = report_path
        _atomic_json(qa_report_path, qa)
        return report

    policy_path = policy_path or os.environ.get("BROLL_LEARNING_POLICY") or os.path.join(
        os.path.dirname(history_path) or ".", "broll_learning_policy.json"
    )
    broll_learning = update_broll_learning_policy(
        run_id=run_id,
        pipeline=pipeline,
        broll_audit_path=broll_audit_path,
        qa_report_path=qa_report_path,
        stage_timings_path=stage_timings_path,
        policy_path=policy_path,
    )

    history = _read_json(history_path)
    runs = [row for row in (history.get("runs") or []) if isinstance(row, dict)]
    current = {
        "run_id": run_id,
        "pipeline": pipeline,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "finding_codes": sorted({item["code"] for item in findings}),
        "finding_count": len(findings),
        "technical_status": qa.get("technical_status", "unknown"),
        "broll_learning": {
            "query_count": broll_learning.get("query_count", 0),
            "broll_audit_available": broll_learning.get("broll_audit_available", False),
        },
        "stage_timings": broll_learning.get("stage_timings") or {},
        "test_mode": str(os.environ.get("TEST_MODE", "false")).lower() == "true",
    }
    # A manifest may be ingested more than once in one workflow. Replace its row.
    runs = [
        row for row in runs
        if not (str(row.get("run_id")) == run_id and row.get("pipeline") == pipeline)
    ]
    runs.append(current)
    runs = runs[-MAX_HISTORY_RUNS:]

    recent = runs[-30:]
    counts = {}
    for row in recent:
        for code in set(row.get("finding_codes") or []):
            counts[code] = counts.get(code, 0) + 1
    recurring = [
        {"code": code, "run_count": count, "window_runs": len(recent)}
        for code, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
        if count >= 2
    ]

    audience_learning = _audience_learning_summary()
    recommended_actions = _recommendations(findings, recurring)
    recommended_actions.extend(audience_learning.get("recommendations") or [])

    report = {
        "schema_version": SCHEMA_VERSION,
        "pipeline": pipeline,
        "run_id": run_id,
        "generated_at_utc": current["generated_at_utc"],
        "technical_status": qa.get("technical_status", "unknown"),
        "publish_ready": bool(qa.get("publish_ready")),
        "finding_count": len(findings),
        "findings": findings,
        "history": {
            "stored_run_count": len(runs),
            "analysis_window_runs": len(recent),
            "recurring_issues": recurring,
            "history_path": history_path,
        },
        "recommended_actions": recommended_actions,
        "broll_learning": broll_learning,
        "stage_performance": {
            "slowest_stages": broll_learning.get("slowest_stages") or [],
            "stage_timings": broll_learning.get("stage_timings") or {},
        },
        "audience_learning": audience_learning,
        "automatic_source_changes": False,
        "safety_policy": (
            "本報告只歸納診斷與提出建議，不自動修改正式程式、腳本、發布設定或 API/Secrets。"
        ),
    }

    _atomic_json(history_path, {"schema_version": SCHEMA_VERSION, "runs": runs})
    _atomic_json(report_path, report)

    # Also embed the report in the existing QA artifact, which is already uploaded
    # by all programme workflows and attached to preview Releases.
    qa["learning_report"] = report
    qa["learning_report_path"] = report_path
    _atomic_json(qa_report_path, qa)
    return report


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Generate a production self-learning report.")
    parser.add_argument("--qa-report", default="production_qa_report.json")
    parser.add_argument("--history", default=None)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    result = generate_learning_report(
        args.qa_report, history_path=args.history, report_path=args.output
    )
    print(
        "[Production Learning] pipeline=" + result["pipeline"]
        + "｜findings=" + str(result["finding_count"])
        + "｜recurring=" + str(len(result["history"]["recurring_issues"]))
        + "｜report=" + (args.output or os.environ.get("PRODUCTION_LEARNING_REPORT", "production_learning_report.json"))
    )
