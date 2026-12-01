"""Shared production lifecycle and publish-readiness coordinator."""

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


def update_production_qa_report(manifest_path, *, output_path=None, integrity_path=None):
    """Merge each programme manifest into one run-scoped, normalized QA report.

    FFprobe remains authoritative for media integrity. Frame-motion, scene relevance,
    visual-timeline and subtitle-timeline findings are retained as diagnostics.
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
            "schema_version": 1, "pipeline": pipeline, "run_id": run_id,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "technical_status": "incomplete", "publish_ready": False,
            "outputs": {}, "visual_reports": {}, "warnings": [],
        }

    report_key = os.path.basename(manifest_path)
    output_validation = manifest.get("output_validation") or {}
    previous.setdefault("outputs", {}).update(output_validation)
    previous.setdefault("visual_reports", {})[report_key] = {
        "visual_timeline_summary": manifest.get("visual_timeline_summary"),
        "subtitle_timeline_summary": manifest.get("subtitle_timeline_summary"),
        "visual_quality_summary": manifest.get("visual_quality_summary"),
        "timeline_quality": (manifest.get("visual_timeline_summary") or {}).get("quality"),
    }

    integrity = _read_json(integrity_path)
    if integrity:
        stages = integrity.get("stages") or {}
        source = integrity.get("source") or {}
        previous["content_integrity"] = {
            "schema_version": integrity.get("schema_version"),
            "pipeline": integrity.get("pipeline"),
            "source": source,
            "stages": stages,
            "slide_count": len(integrity.get("slides") or []),
            "metadata": integrity.get("metadata") or {},
        }

    main_output = previous.get("outputs", {}).get("main") or {}
    main_passed = main_output.get("status") == "passed"
    outputs = previous.get("outputs") or {}
    failed_required = any(
        label == "main" and item.get("status") != "passed"
        for label, item in outputs.items()
    )
    warning_count = 0
    for visual in previous.get("visual_reports", {}).values():
        for summary_key in ("visual_timeline_summary", "subtitle_timeline_summary"):
            summary = visual.get(summary_key) or {}
            warning_count += int(summary.get("warning_count") or 0)
        visual_quality = visual.get("visual_quality_summary") or {}
        if visual_quality.get("status") == "warning":
            warning_count += 1
    previous["technical_status"] = "passed" if main_passed and not failed_required else "incomplete"
    previous["publish_ready"] = bool(main_passed and not failed_required)
    previous["advisory_warning_count"] = warning_count
    previous["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    _atomic_json(output_path, previous)
    print(
        "[Production QA] " + str(pipeline) + "｜technical=" + previous["technical_status"]
        + "｜outputs=" + str(len(outputs)) + "｜advisory_warnings=" + str(warning_count)
        + "｜report=" + output_path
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
    return report


class ProductionOrchestrator:
    """Small shared lifecycle coordinator; programme-specific editorial work stays in its entry point."""

    def __init__(self, pipeline, *, report_path=None):
        self.pipeline = normalize_pipeline_name(pipeline)
        self.report_path = report_path or os.environ.get("PRODUCTION_QA_REPORT", "production_qa_report.json")
        self.stages = []

    def record_stage(self, name, status="passed", details=None):
        row = {"name": str(name), "status": str(status), "details": details or {}}
        self.stages.append(row)
        return row

    def ingest_manifest(self, manifest_path, *, integrity_path=None):
        report = update_production_qa_report(
            manifest_path, output_path=self.report_path, integrity_path=integrity_path
        )
        report.setdefault("stages", []).extend(self.stages)
        _atomic_json(self.report_path, report)
        return report

    def require_publish_ready(self):
        return require_publish_ready(self.report_path, pipeline=self.pipeline)
