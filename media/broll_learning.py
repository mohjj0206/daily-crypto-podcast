"""Evidence-based, cross-production learning for B-roll search and render performance.

The policy is data-driven and bounded: it reorders searches using observed outcomes,
but never changes source code, visual acceptance thresholds, or publication settings.
"""
import ast
import hashlib
import json
import math
import os
import re
from collections import defaultdict
from datetime import datetime, timezone

SCHEMA_VERSION = 2
MAX_RUNS = 100
MAX_QUERIES = 240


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
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(temporary, path)


def normalize_query(value):
    text = re.sub(r"\\s+", " ", str(value or "")).strip().lower()
    return text[:240]


def _query_values(value, *, first_only=False):
    """Read scalar/list queries and safely recover legacy stringified query lists."""
    values = value if isinstance(value, (list, tuple, set)) else [value]
    if len(values) == 1 and isinstance(values[0], str):
        raw = values[0].strip()
        if raw.startswith("[") and raw.endswith("]"):
            try:
                parsed = ast.literal_eval(raw)
            except (ValueError, SyntaxError):
                parsed = None
            if isinstance(parsed, (list, tuple, set)):
                values = parsed
    normalized = []
    for item in values:
        query = normalize_query(item)
        if query and query not in normalized:
            normalized.append(query)
    return normalized[:1] if first_only else normalized


def _query_hash(query):
    return hashlib.sha1(normalize_query(query).encode("utf-8")).hexdigest()[:16]


def _read_stage_timings(path):
    rows = []
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except (TypeError, ValueError):
                    continue
                if isinstance(row, dict):
                    rows.append(row)
    except OSError:
        pass
    return rows


def _resolve_broll_audit(path=None):
    if path and os.path.isfile(path):
        return path
    candidates = (
        "daily_broll_audit.json", "daily_broll_manifest.json",
        "story_broll_manifest.json", "story_short_broll_manifest.json",
        "topic_broll_manifest.json", "tutorial_broll_manifest.json",
        "tutorial_short_broll_manifest.json", "main_broll_manifest.json",
        "short_broll_manifest.json",
    )
    return next((candidate for candidate in candidates if os.path.isfile(candidate)), "")


def _extract_run_query_metrics(audit_path, qa_report_path=None):
    report = _read_json(audit_path) if audit_path else {}
    events = report.get("search_audit") or []
    metrics = {}
    selected_queries = set()
    for event in events:
        if not isinstance(event, dict):
            continue
        name = str(event.get("event") or "")
        query_values = (
            event.get("query") or event.get("search_query")
            or event.get("queries") or ""
        )
        queries = _query_values(query_values)
        if name in {"search", "library_search", "image_search"}:
            for query in queries:
                row = metrics.setdefault(query, {
                    "attempts": 0, "candidate_count": 0, "selected_assets": 0,
                    "visual_rejections": 0, "post_render_rejections": 0, "selected": False,
                })
                row["attempts"] += 1
                row["candidate_count"] += max(0, int(event.get("candidate_count") or 0))
        if name in {"selected", "image_selected", "image_fallback_selected", "image_only_fallback_selected"}:
            for query in queries:
                row = metrics.setdefault(query, {
                    "attempts": 0, "candidate_count": 0, "selected_assets": 0,
                    "visual_rejections": 0, "post_render_rejections": 0, "selected": False,
                })
                row["selected"] = True
                row["selected_assets"] += 1
                selected_queries.add(query)
        if name in {"candidate_rejected", "library_rejected"}:
            for query in queries:
                row = metrics.setdefault(query, {
                    "attempts": 0, "candidate_count": 0, "selected_assets": 0,
                    "visual_rejections": 0, "post_render_rejections": 0, "selected": False,
                })
                row["visual_rejections"] += 1

    selected_asset_ids = {
        str(event.get("asset_id") or "").strip()
        for event in events
        if isinstance(event, dict)
        and event.get("event") in {
            "selected", "image_selected", "image_fallback_selected",
            "image_only_fallback_selected",
        }
        and str(event.get("asset_id") or "").strip()
    }
    for asset in report.get("source_assets") or []:
        if not isinstance(asset, dict):
            continue
        asset_id = str(asset.get("asset_id") or "").strip()
        if asset_id and asset_id in selected_asset_ids:
            continue
        # Legacy image manifests used str(query_list); attribute that asset only
        # to its lead query instead of manufacturing one synthetic mega-query.
        queries = _query_values(asset.get("search_query"), first_only=True)
        if not queries:
            continue
        query = queries[0]
        row = metrics.setdefault(query, {
            "attempts": 0, "candidate_count": 0, "selected_assets": 0,
            "visual_rejections": 0, "post_render_rejections": 0, "selected": False,
        })
        row["selected"] = True
        row["selected_assets"] += 1
        selected_queries.add(query)

    qa = _read_json(qa_report_path) if qa_report_path else {}
    for output in (qa.get("outputs") or {}).values():
        if not isinstance(output, dict):
            continue
        scene_qa = output.get("rendered_scene_relevance_qa") or {}
        for scene in scene_qa.get("scenes") or []:
            if not isinstance(scene, dict) or scene.get("status") != "rejected":
                continue
            query = normalize_query(scene.get("query"))
            if not query:
                continue
            row = metrics.setdefault(query, {
                "attempts": 0, "candidate_count": 0, "selected_assets": 0,
                "visual_rejections": 0, "post_render_rejections": 0, "selected": False,
            })
            # Keep post-render findings in their own bucket. Counting the same
            # rejection in both fields would overweight it in the aggregate rate.
            row["post_render_rejections"] += 1

    for query, row in metrics.items():
        row["selected"] = bool(row["selected"] or query in selected_queries)
    return metrics, report.get("search_audit_summary") or report.get("summary") or {}


def _aggregate_queries(runs):
    totals = defaultdict(lambda: {
        "attempts": 0, "successful_runs": 0, "selected_assets": 0,
        "candidate_count": 0, "visual_rejections": 0, "post_render_rejections": 0, "last_seen": "",
    })
    for run in runs:
        for query, metric in (run.get("queries") or {}).items():
            normalized_keys = _query_values(query, first_only=True)
            if not normalized_keys:
                continue
            row = totals[normalized_keys[0]]
            row["attempts"] += max(0, int(metric.get("attempts") or 0))
            row["successful_runs"] += 1 if metric.get("selected") else 0
            row["selected_assets"] += max(0, int(metric.get("selected_assets") or 0))
            row["candidate_count"] += max(0, int(metric.get("candidate_count") or 0))
            row["visual_rejections"] += max(0, int(metric.get("visual_rejections") or 0))
            row["post_render_rejections"] += max(0, int(metric.get("post_render_rejections") or 0))
            row["last_seen"] = max(row["last_seen"], str(run.get("recorded_at_utc") or ""))
    result = {}
    for query, row in totals.items():
        attempts = max(row["attempts"], row["successful_runs"])
        successes = min(row["successful_runs"], attempts)
        posterior = (successes + 1.0) / (attempts + 2.0)
        confidence = attempts / float(attempts + 4.0)
        exploration = 0.05 / math.sqrt(attempts + 1.0)
        rejection_count = max(0, int(row["visual_rejections"])) + max(
            0, int(row["post_render_rejections"])
        )
        # Search candidate_count already includes candidates later rejected by
        # screening. Use it as the denominator instead of adding rejected
        # candidates a second time; guard inconsistent/legacy records as well.
        rejection_denominator = max(
            1, int(row["candidate_count"]), rejection_count
        )
        rejection_rate = min(1.0, rejection_count / float(rejection_denominator))
        row["bayesian_success_rate"] = round(posterior, 4)
        row["confidence"] = round(confidence, 4)
        row["visual_rejection_rate"] = round(rejection_rate, 4)
        row["rank_score"] = round(
            confidence * posterior + (1.0 - confidence) * 0.5
            + exploration - min(0.15, rejection_rate * 0.15), 5
        )
        result[query] = row
    ordered = sorted(result.items(), key=lambda item: (item[1]["rank_score"], item[1]["last_seen"]), reverse=True)
    return dict(ordered[:MAX_QUERIES])


def update_policy(
    *,
    run_id,
    pipeline,
    broll_audit_path=None,
    qa_report_path=None,
    stage_timings_path="production_stage_timings.jsonl",
    policy_path=None,
):
    """Upsert one run's evidence and rebuild the bounded adaptive policy."""
    policy_path = policy_path or os.environ.get("BROLL_LEARNING_POLICY", "assets/broll_learning_policy.json")
    audit_path = _resolve_broll_audit(broll_audit_path)
    query_metrics, audit_summary = _extract_run_query_metrics(audit_path, qa_report_path)
    stage_rows = _read_stage_timings(stage_timings_path)
    current_run_id = str(run_id or os.environ.get("GITHUB_RUN_ID") or "local")
    current_pipeline = str(pipeline or "unknown")
    stage_totals = defaultdict(lambda: {"count": 0, "total_seconds": 0.0, "max_seconds": 0.0})
    for row in stage_rows:
        row_run_id = str(row.get("run_id") or "")
        if row_run_id not in (current_run_id, "local") and current_run_id != "local":
            continue
        stage = str(row.get("stage") or "unknown")
        try:
            duration = max(0.0, float(row.get("duration_seconds") or 0))
        except (TypeError, ValueError):
            continue
        item = stage_totals[stage]
        item["count"] += 1
        item["total_seconds"] += duration
        item["max_seconds"] = max(item["max_seconds"], duration)
    stage_summary = {
        name: {
            "count": item["count"],
            "total_seconds": round(item["total_seconds"], 3),
            "average_seconds": round(item["total_seconds"] / max(1, item["count"]), 3),
            "max_seconds": round(item["max_seconds"], 3),
        }
        for name, item in stage_totals.items()
    }

    payload = _read_json(policy_path)
    runs = [row for row in payload.get("runs", []) if isinstance(row, dict)]
    try:
        stored_schema_version = int(payload.get("schema_version") or 1)
    except (TypeError, ValueError):
        stored_schema_version = 1
    if stored_schema_version < 2:
        # Schema v1 stored post-render rejections in both counters. Migrate
        # only the duplicated portion so historical evidence remains usable.
        for run in runs:
            for metric in (run.get("queries") or {}).values():
                if not isinstance(metric, dict):
                    continue
                try:
                    visual = max(0, int(metric.get("visual_rejections") or 0))
                except (TypeError, ValueError):
                    visual = 0
                try:
                    post_render = max(0, int(metric.get("post_render_rejections") or 0))
                except (TypeError, ValueError):
                    post_render = 0
                metric["visual_rejections"] = max(0, visual - post_render)
    current = {
        "run_id": current_run_id,
        "pipeline": current_pipeline,
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "broll_audit_path": audit_path or None,
        "broll_summary": audit_summary,
        "queries": query_metrics,
        "stage_timings": stage_summary,
    }
    runs = [
        row for row in runs
        if not (str(row.get("run_id")) == current_run_id and str(row.get("pipeline")) == current_pipeline)
    ]
    runs.append(current)
    runs = runs[-MAX_RUNS:]
    query_performance = _aggregate_queries(runs)
    _atomic_json(policy_path, {
        "schema_version": SCHEMA_VERSION,
        "updated_at_utc": current["recorded_at_utc"],
        "run_count": len(runs),
        "runs": runs,
        "query_performance": query_performance,
        "policy": {
            "ranking": "bounded_beta_posterior_with_exploration",
            "automatic_source_changes": False,
            "visual_acceptance_threshold_changes": False,
        },
    })
    slowest = sorted(
        ({"stage": key, **value} for key, value in stage_summary.items()),
        key=lambda item: item["total_seconds"], reverse=True,
    )
    return {
        "run_count": len(runs),
        "query_count": len(query_performance),
        "top_queries": [
            {"query": query, **value}
            for query, value in list(query_performance.items())[:8]
        ],
        "stage_timings": stage_summary,
        "slowest_stages": slowest[:8],
        "broll_audit_available": bool(audit_path),
    }


def rank_queries(queries, *, local_feedback=None, policy_path=None):
    """Rank known high-yield queries while keeping unseen queries eligible to explore."""
    policy_path = policy_path or os.environ.get("BROLL_LEARNING_POLICY", "assets/broll_learning_policy.json")
    performance = _read_json(policy_path).get("query_performance") or {}
    local_feedback = local_feedback or {}
    indexed = list(enumerate(queries or []))

    def score(item):
        index, query = item
        key = normalize_query(query)
        row = performance.get(key, {})
        attempts = max(0, int(row.get("attempts") or 0))
        successful_runs = max(0, int(row.get("successful_runs") or 0))
        score_value = float(row.get("rank_score") or 0.0)
        local = local_feedback.get(key, {})
        local_attempts = max(0, int(local.get("attempts") or 0))
        local_selected = max(0, int(local.get("selected") or 0))
        local_no_hits = max(0, int(local.get("no_hits") or 0))
        if local_attempts or local_selected:
            local_rate = (1.0 + (1.0 if local_selected else 0.0)) / (local_attempts + 2.0)
            local_confidence = min(1.0, (local_attempts + (1 if local_selected else 0)) / float(local_attempts + 3.0))
            score_value = max(
                score_value,
                local_confidence * local_rate + (1.0 - local_confidence) * 0.5
                - min(0.2, local_no_hits * 0.025),
            )
        post_render_rejections = max(0, int(row.get("post_render_rejections") or 0))
        if attempts == 0 and not local_attempts and not local_selected and not post_render_rejections:
            return (0.5, -index)
        return (score_value, -index)

    return [query for _, query in sorted(indexed, key=score, reverse=True)]
