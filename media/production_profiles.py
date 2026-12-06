"""Explicit per-programme post-render QA policy profiles.

The first profile version preserves the thresholds currently used by both Daily
and Mini Story. Named profiles allow future tuning from measured evidence without
forking the audit engine or silently changing publish gates.
"""
from copy import deepcopy

_DEFAULT_THRESHOLDS = {
    "subtitle_text_threshold": 0.80,
    "slide_relevance_threshold": 0.05,
    "timing_tolerance": 0.50,
    "broll_min_coverage_ratio": 0.30,
}

_PROFILES = {
    "daily": {
        "name": "daily", "pipeline": "daily",
        "thresholds": dict(_DEFAULT_THRESHOLDS),
        "warning_policy": "advisory",
        "missing_evidence_policy": "report_as_partial",
    },
    "minimal_story": {
        "name": "minimal_story", "pipeline": "minimal_story",
        "thresholds": dict(_DEFAULT_THRESHOLDS),
        "warning_policy": "advisory",
        "missing_evidence_policy": "report_as_partial",
    },
    "default": {
        "name": "default", "pipeline": "unknown",
        "thresholds": dict(_DEFAULT_THRESHOLDS),
        "warning_policy": "advisory",
        "missing_evidence_policy": "report_as_partial",
    },
}


def normalize_pipeline_name(pipeline):
    """Map manifest aliases to the canonical QA profile key."""
    value = str(pipeline or "").strip().lower().replace("-", "_")
    if "minimal_story" in value or "mini_story" in value or value == "story":
        return "minimal_story"
    if "daily" in value:
        return "daily"
    return "default"


def resolve_production_qa_profile(pipeline):
    """Return a defensive copy of the named programme QA policy."""
    return deepcopy(_PROFILES[normalize_pipeline_name(pipeline)])
