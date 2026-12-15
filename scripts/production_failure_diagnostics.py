"""Capture workflow failures as structured, redacted production-learning evidence."""
import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from scripts.production_learning import (
    MAX_HISTORY_RUNS,
    _atomic_json,
    _read_json,
    _recommendations,
    collect_findings,
    update_broll_learning_policy,
)

SECRET_PATTERNS = [
    (re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[^\s,;]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{12,}"), r"\1[REDACTED]"),
    (re.compile(r"(?i)((?:api[_-]?key|token|secret|password|client_secret)\s*[=:]\s*)[^\s,;]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)([?&](?:key|token|access_token|api_key)=)[^&\s]+"), r"\1[REDACTED]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b(?:ghp_|gho_|github_pat_)[A-Za-z0-9_]{20,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"), "[REDACTED_API_KEY]"),
]

ERROR_LINE = re.compile(
    r"(?i)(traceback|exception|\berror\b|\bfailed\b|\bfatal\b|timed?\s*out|"
    r"no such file|killed|http\s*50[0-9]|http\s*429|quota|permission denied|"
    r"out of memory|cannot allocate|[\w.]*error:|超出\s*\d+px\s*預算)"
)


def _redact(line):
    value = str(line)
    for pattern, replacement in SECRET_PATTERNS:
        value = pattern.sub(replacement, value)
    return value[:1200]


# GitHub Actions log 行前綴：時間戳與 ##[error] 標記會讓 start-of-line 的
# 例外比對（_terminal_exception_from_log）失效（run 49124385830：
# "2026-12-13T14:56:50Z media.card_text_budget.CardTextBudgetError: ..."
# 沒被抓到，error_lines 全空）。比對與分類前先剝掉。
_ACTIONS_LOG_PREFIX_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z\s+"
)
_ACTIONS_MARKER_RE = re.compile(r"^##\[(error|warning|notice|debug|group|endgroup)\]\s*")


def _strip_actions_log_prefix(line):
    value = str(line or "")
    value = _ACTIONS_LOG_PREFIX_RE.sub("", value)
    value = _ACTIONS_MARKER_RE.sub("", value)
    return value


def _log_evidence(paths, max_lines=120, max_chars=12000):
    """合併多份 log 的證據（例如 production_render.log＋revideo_smoke_test.log）。

    單一路徑仍可用（字串）；每份檔案各自記錄 available／excerpt／
    matched_error_lines，頂層再合併 excerpt 與 matched_error_lines。
    不存在的檔案記為 available=False（smoke 未跑到時 production_render.log
    本就不存在，run 49124385830 的診斷因此全空）。
    """
    if isinstance(paths, (str, os.PathLike)):
        paths = [paths]
    files = []
    merged_excerpt = []
    merged_matched = []
    total_lines = 0
    for path in paths or []:
        path = str(path or "")
        if not path or not os.path.isfile(path):
            files.append({"available": False, "path": path, "excerpt": [], "matched_error_lines": []})
            continue
        try:
            lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            files.append({"available": False, "path": path, "excerpt": [], "matched_error_lines": []})
            continue
        stripped = [_strip_actions_log_prefix(line) for line in lines]
        tail = [_redact(line) for line in stripped[-max_lines:]]
        matched = [_redact(line) for line in stripped if ERROR_LINE.search(line)][-40:]
        files.append({
            "available": True,
            "path": path,
            "total_lines": len(lines),
            "excerpt": tail,
            "matched_error_lines": matched,
        })
        total_lines += len(lines)
        merged_excerpt.extend(tail)
        merged_matched.extend(matched)
    excerpt = "\n".join(merged_excerpt)
    if len(excerpt) > max_chars:
        excerpt = excerpt[-max_chars:]
    return {
        "available": any(item["available"] for item in files),
        "path": files[0]["path"] if files else "",
        "total_lines": total_lines,
        "excerpt": excerpt.splitlines(),
        "matched_error_lines": merged_matched[-40:],
        "logs": files,
    }


def _terminal_exception_from_log(log_text):
    """Return only the exception at the end of the final traceback, not caught warnings."""
    lines = [line.strip() for line in str(log_text or "").splitlines() if line.strip()]
    traceback_indexes = [
        index for index, line in enumerate(lines)
        if "Traceback (most recent call last):" in line
    ]
    if not traceback_indexes:
        return ""
    tail_start = traceback_indexes[-1]
    exception_pattern = re.compile(
        r"^(?:[A-Za-z_][\w.]*Error|RuntimeError|CalledProcessError):"
    )
    exception_indexes = [
        index for index in range(tail_start + 1, len(lines))
        if exception_pattern.match(lines[index])
    ]
    if not exception_indexes:
        return ""
    exception_index = exception_indexes[-1]
    api_markers = ("503", "429", "quota", "rate limit", "resource_exhausted")
    if any(
        marker in line.lower()
        for line in lines[exception_index + 1:]
        for marker in api_markers
    ):
        return ""
    return lines[exception_index]


def _classify_failure(build_outcome, job_status, log_text, failed_steps=None):
    text = str(log_text or "").lower()
    failed_step_ids = {
        str(item.get("id") or "").lower()
        for item in (failed_steps or [])
        if isinstance(item, dict)
    }
    # A preview-release failure happens after the render/upload step. Identify it
    # from the named Actions step before considering earlier Gemini/API warnings.
    if "publish_preview" in failed_step_ids:
        return (
            "github_release_publish_failed",
            "影片製作階段已完成，但 GitHub Release 預覽資產發布失敗",
        )
    # Plan 層文案預算攔截（run 49124385830：smoke test 死在
    # CardTextBudgetError，第 14 張低對比、0/14 零產出）。過去被誤判為
    # workflow_stage_failed 且 error_lines 全空——優先分類，讓學習報告
    # 指向真正的根因。
    if "cardtextbudgeterror" in text or "超出 42px 預算" in text:
        return "slide_text_budget_failed", "投影片文案超出 42px 預算（plan-time 攔截），單張修復失敗或 smoke test 攔截"
    # Revideo pixel audits are hard publish gates; classify them as layout failures,
    # not generic Python render errors or unrelated provider/API incidents.
    if "revideo production pixel audit failed" in text or "revideo production pixel audit is unavailable" in text:
        return "slide_layout_validation_failed", "Revideo 實際影格未通過版面／字幕安全區驗收，已阻止發布"
    # Prefer the terminal slide-layout failure so production learning points to
    # the stage that actually stopped the render.
    if "failed final layout verification" in text or "slide layout verification" in text:
        return "slide_layout_validation_failed", "投影片版面驗證未通過，為避免文字裁切而中止渲染"
    # Audit failure must be on the audit line itself ("passed": false).
    # Whole-log substring conjunction misfired on runs 49471405741/49472709237:
    # audit JSON contains "truncated": false and the smoke line says
    # "checks passed", so every successful render looked like a layout failure.
    audit_failed = any(
        "story_slide_layout_audit" in line
        and re.search(r'"passed"\s*:\s*false', line)
        for line in text.splitlines()
    )
    if "簡報內容超出下方 20% 安全區" in text or audit_failed:
        return "slide_layout_validation_failed", "投影片內容超出安全區，版面驗收中止渲染"
    # Test-mode renders intentionally stop at the manual audio review gate;
    # that is an expected publish hold, not a render/layout failure.
    if "manual_audio_review_pending" in text or "人工試聽待辦未完成" in text:
        return "manual_audio_review_pending", "成片已產出，停在人工試聽審核閘門（test mode 預期），未發布"
    if "rendered media duration mismatch" in text:
        return "media_duration_mismatch", "主影片影格時間軸與旁白目標時長不一致"
    if "jsondecodeerror" in text or "extra data" in text:
        return "production_report_json_invalid", "製片品質／素材報告不是有效 JSON，後續驗收無法讀取"
    # The build step also exits non-zero when a technically valid MP4 is
    # blocked by the editorial publish gate; this is not an external API outage.
    if "failed the editorial visual-quality gate" in text or "publishing blocked" in text:
        return "editorial_visual_quality_gate_failed", "主影片已完成技術渲染，但未通過編輯視覺品質發布門檻"
    terminal_error = _terminal_exception_from_log(log_text).lower()
    if terminal_error and any(marker in terminal_error for marker in ("503", "429", "quota", "rate limit")):
        return "external_ai_or_api_unavailable", "外部 AI/API 服務回應失敗、限流或額度不足"
    if terminal_error and str(build_outcome).lower() == "failure":
        if "timed out" in terminal_error or "timeout" in terminal_error:
            return "stage_timeout", "製片階段逾時（依終端例外判定）"
        return "render_code_error", "Python 製片程式發生未處理的終端例外"
    if "503" in text or "429" in text or "quota" in text or "rate limit" in text:
        return "external_ai_or_api_unavailable", "外部 AI/API 服務回應失敗、限流或額度不足"
    if "ffmpeg" in text or "avcodec" in text or "ffprobe" in text:
        return "media_render_failed", "FFmpeg/FFprobe 媒體合成或驗證失敗"
    if str(build_outcome).lower() == "timed_out":
        return "stage_timeout", "製片階段逾時（依工作階段結果判定）"
    if "no such file" in text or "filenotfounderror" in text or "file not found" in text:
        return "required_file_missing", "製片流程找不到必要檔案"
    if "out of memory" in text or "cannot allocate memory" in text or "killed" in text:
        return "runner_resource_exhausted", "GitHub Runner 記憶體或系統資源不足"
    if str(build_outcome).lower() in ("failure", "cancelled", "timed_out"):
        return "render_stage_failed", "影片製作主程式未成功完成"
    if str(job_status).lower() != "success":
        return "workflow_stage_failed", "影片工作流程在其他步驟失敗或中斷"
    return "workflow_incomplete", "影片工作流程未能正常完成"



def _dedupe_findings(findings):
    """Remove duplicate evidence rows while retaining distinct scenes/outputs."""
    unique = []
    seen = set()
    for item in findings:
        details = item.get("details") or {}
        key = (
            str(item.get("code") or ""),
            str(item.get("message") or ""),
            str(item.get("source") or ""),
            str(details.get("output") or ""),
            str(details.get("segment") or ""),
            str(details.get("timestamp_seconds") or ""),
            str(details.get("run_url") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique

def capture_failure_diagnostics(
    *,
    pipeline,
    log_path="production_render.log",
    log_paths=None,
    report_path="production_failure_report.json",
    qa_path="production_qa_report.json",
    learning_path="production_learning_report.json",
    history_path=None,
    env=None,
):
    env = dict(os.environ if env is None else env)
    job_status = env.get("JOB_STATUS", "unknown")
    build_outcome = env.get("BUILD_OUTCOME", "unknown")
    if job_status.lower() == "success" and build_outcome.lower() == "success":
        return None

    run_id = str(env.get("GITHUB_RUN_ID") or ("local-" + str(os.getpid())))
    if str(env.get("TEST_MODE", "false")).lower() != "true":
        try:
            update_broll_learning_policy(
                run_id=run_id,
                pipeline=pipeline,
                qa_report_path=qa_path,
                stage_timings_path=env.get("PRODUCTION_STAGE_TIMINGS", "production_stage_timings.jsonl"),
                policy_path=env.get("BROLL_LEARNING_POLICY", "assets/broll_learning_policy.json"),
            )
        except Exception as error:
            print("[Production Learning] B-roll evidence update skipped: " + type(error).__name__)
    attempt = str(env.get("GITHUB_RUN_ATTEMPT") or "1")
    # 多份 log：render log 只在 build 步驟跑到時才存在；smoke test 失敗時
    # 只有 revideo_smoke_test.log 有根因（run 49124385830 的教訓）。
    evidence = _log_evidence(log_paths if log_paths is not None else log_path)
    try:
        step_outcomes = json.loads(env.get("STEP_OUTCOMES_JSON") or "{}")
        if not isinstance(step_outcomes, dict):
            step_outcomes = {}
    except (ValueError, TypeError):
        step_outcomes = {}
    failed_steps = [
        {"id": str(name), "outcome": str(item.get("outcome"))}
        for name, item in step_outcomes.items()
        if isinstance(item, dict) and str(item.get("outcome", "")).lower() in
        ("failure", "cancelled", "timed_out")
    ]
    # Use the complete tail traceback; matched warnings may be recoverable B-roll failures.
    log_text = "\n".join(evidence.get("excerpt") or evidence.get("matched_error_lines") or [])
    # Structured evidence beats log guessing: the publish-gate traceback goes
    # to job stdout, not production_render.log, so a test-mode render that
    # only stopped at the manual audio gate looked like an FFmpeg failure
    # (run 49475456239). Feed this run's QA hard-failure codes to the
    # classifier; ignore a stale QA report from another run.
    qa_existing = _read_json(qa_path)
    if isinstance(qa_existing, dict) and str(qa_existing.get("run_id")) == run_id:
        hard_codes = [
            str(item.get("code"))
            for item in (qa_existing.get("hard_failures") or [])
            if isinstance(item, dict) and item.get("code")
        ]
        if hard_codes:
            log_text += "\n" + "\n".join(hard_codes)
    code, message = _classify_failure(
        build_outcome, job_status, log_text, failed_steps=failed_steps
    )

    snapshot = {
        "schema_version": 1,
        "pipeline": str(pipeline),
        "run_id": run_id,
        "run_attempt": attempt,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "workflow": env.get("GITHUB_WORKFLOW"),
        "event": env.get("GITHUB_EVENT_NAME"),
        "ref": env.get("GITHUB_REF"),
        "commit_sha": env.get("GITHUB_SHA"),
        "run_url": (
            env.get("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
            + "/" + str(env.get("GITHUB_REPOSITORY", "")).strip("/")
            + "/actions/runs/" + run_id
        ) if env.get("GITHUB_REPOSITORY") else None,
        "job_status": job_status,
        "build_step_outcome": build_outcome,
        "failed_steps": failed_steps,
        "failure_code": code,
        "failure_message": message,
        "log_evidence": evidence,
        "log_safety": "僅保存遮蔽敏感字串後的錯誤摘要，不保存完整原始 LOG 或 Secrets。",
        "test_mode": str(env.get("TEST_MODE", "false")).lower() == "true",
    }
    _atomic_json(report_path, snapshot)

    qa = _read_json(qa_path)
    if not qa:
        qa = {
            "schema_version": 2,
            "pipeline": str(pipeline),
            "run_id": run_id,
            "technical_status": "incomplete",
            "publish_ready": False,
            "outputs": {"main": {"status": "failed", "reason": message}},
            "visual_reports": {},
            "stages": [],
            "warnings": [],
        }
    qa["workflow_failure_diagnostics"] = {
        "report_path": report_path,
        "failure_code": code,
        "failure_message": message,
        "failed_steps": failed_steps,
        "run_url": snapshot.get("run_url"),
    }
    findings = collect_findings(qa)
    previous_learning = qa.get("learning_report") or _read_json(learning_path)
    previous_findings = previous_learning.get("findings") or []
    for item in previous_findings:
        if isinstance(item, dict) and item not in findings:
            findings.append(item)
    findings.append({
        "code": code,
        "message": message,
        "source": "github_actions_workflow",
        "severity": "critical" if code in (
            "render_stage_failed", "media_render_failed", "required_file_missing",
            "slide_layout_validation_failed", "slide_text_budget_failed"
        ) else "warning",
        "details": {
            "failed_steps": failed_steps,
            "build_step_outcome": build_outcome,
            "job_status": job_status,
            "run_url": snapshot.get("run_url"),
            "error_lines": evidence.get("matched_error_lines", [])[-12:],
        },
    })

    findings = _dedupe_findings(findings)

    history_path = history_path or env.get(
        "PRODUCTION_LEARNING_HISTORY", "assets/production_learning_history.json"
    )
    history = _read_json(history_path)
    runs = [row for row in (history.get("runs") or []) if isinstance(row, dict)]
    previous_codes = set()
    for row in runs:
        if str(row.get("run_id")) == run_id and row.get("pipeline") == pipeline:
            previous_codes.update(row.get("finding_codes") or [])
    codes = sorted(previous_codes | {item["code"] for item in findings})
    current = {
        "run_id": run_id,
        "pipeline": str(pipeline),
        "generated_at_utc": snapshot["captured_at_utc"],
        "finding_codes": codes,
        "finding_count": len(set(codes)),
        "technical_status": qa.get("technical_status", "incomplete"),
        "run_outcome": "failed",
        "failure_code": code,
        "test_mode": snapshot["test_mode"],
    }
    runs = [
        row for row in runs
        if not (str(row.get("run_id")) == run_id and row.get("pipeline") == pipeline)
    ]
    runs.append(current)
    runs = runs[-MAX_HISTORY_RUNS:]
    recent = runs[-30:]
    counts = {}
    for row in recent:
        for issue_code in set(row.get("finding_codes") or []):
            counts[issue_code] = counts.get(issue_code, 0) + 1
    recurring = [
        {"code": issue_code, "run_count": count, "window_runs": len(recent)}
        for issue_code, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
        if count >= 2
    ]
    learning = {
        "schema_version": 1,
        "pipeline": str(pipeline),
        "run_id": run_id,
        "generated_at_utc": snapshot["captured_at_utc"],
        "technical_status": qa.get("technical_status", "incomplete"),
        "workflow_status": "failed",
        "publish_ready": bool(qa.get("publish_ready")),
        "finding_count": len(findings),
        "findings": findings,
        "history": {
            "stored_run_count": len(runs),
            "analysis_window_runs": len(recent),
            "recurring_issues": recurring,
            "history_path": history_path,
        },
        "recommended_actions": _recommendations(findings, recurring),
        "failure_report_path": report_path,
        "automatic_source_changes": False,
        "safety_policy": "失敗診斷僅產生遮蔽後證據與修正建議，不自動修改程式或發布設定。",
    }
    _atomic_json(history_path, {"schema_version": 1, "runs": runs})
    _atomic_json(learning_path, learning)
    qa["learning_report"] = learning
    qa["learning_report_path"] = learning_path
    _atomic_json(qa_path, qa)
    return snapshot


def main():
    parser = argparse.ArgumentParser(description="Capture a safe production workflow failure snapshot.")
    parser.add_argument("--pipeline", required=True)
    parser.add_argument("--log", dest="log", action="append", default=None,
                        help="Failure log to include; repeatable "
                             "(e.g. --log production_render.log --log revideo_smoke_test.log).")
    parser.add_argument("--output", default="production_failure_report.json")
    parser.add_argument("--qa-report", default="production_qa_report.json")
    parser.add_argument("--learning-report", default="production_learning_report.json")
    args = parser.parse_args()
    result = capture_failure_diagnostics(
        pipeline=args.pipeline,
        log_paths=args.log if args.log else ["production_render.log"],
        report_path=args.output,
        qa_path=args.qa_report,
        learning_path=args.learning_report,
    )
    if result is None:
        print("[Production Failure Diagnostics] workflow succeeded; no failure snapshot needed.")
    else:
        print(
            "[Production Failure Diagnostics] captured "
            + result["failure_code"] + "｜failed_steps="
            + str(len(result["failed_steps"])) + "｜report=" + args.output
        )


if __name__ == "__main__":
    main()
