"""Deterministic quality diagnostics for NotebookLM/Gemini research reports.

Scores measure report structure and traceability, not whether a claim is true.
"""
from typing import Any


REQUIRED_ARRAYS = (
    "source_inventory",
    "event_timeline",
    "evidence_facts",
    "analysis",
    "claims_to_verify",
    "source_conflicts",
    "editorial_recommendations",
    "do_not_state_as_fact",
    "alternative_scenarios",
    "watchlist",
)


def evaluate_research_quality(
    research: Any,
    references: list | None = None,
) -> dict:
    """Return auditable structural/citation coverage without generative scoring."""
    data = research if isinstance(research, dict) else {}
    refs = [item for item in (references or []) if isinstance(item, dict)]
    checks = {}
    missing = []
    for key in REQUIRED_ARRAYS:
        valid = isinstance(data.get(key), list)
        checks["array_" + key] = valid
        if not valid:
            missing.append(key)

    has_question = bool(str(data.get("core_question") or "").strip())
    checks["core_question_present"] = has_question
    facts = data.get("evidence_facts") if isinstance(data.get("evidence_facts"), list) else []
    facts = [item for item in facts if isinstance(item, dict)]
    sourced = [
        item for item in facts
        if str(item.get("source") or item.get("url") or "").strip()
    ]
    source_ratio = (len(sourced) / len(facts)) if facts else 0.0
    checks["evidence_fact_count"] = len(facts)
    checks["evidence_facts_with_source"] = len(sourced)
    checks["evidence_source_ratio"] = round(source_ratio, 3)
    checks["citation_reference_count"] = len(refs)
    checks["references_present"] = bool(refs)

    # The score is a diagnostic checklist, not an assessment of factual truth.
    score = 25 if not missing else round(25 * (len(REQUIRED_ARRAYS) - len(missing)) / len(REQUIRED_ARRAYS))
    score += 10 if has_question else 0
    score += 25 if refs else 0
    score += round(25 * source_ratio)
    score += 15 if "do_not_state_as_fact" in data and "claims_to_verify" in data else 0

    issues = []
    if missing:
        issues.append("缺少或格式錯誤的欄位：" + "、".join(missing))
    if not has_question:
        issues.append("缺少核心研究問題")
    if not facts:
        issues.append("沒有可供核對的 evidence_facts")
    elif len(sourced) != len(facts):
        issues.append("部分 evidence_facts 未標示來源")
    if not refs:
        issues.append("沒有 NotebookLM 可回查的引用物件")

    passed = not missing and has_question and bool(facts) and bool(refs) and source_ratio >= 0.8
    return {
        "score": min(100, score),
        "status": "pass" if passed else "review",
        "score_meaning": "結構與可追溯性診斷，不代表事實已被證實",
        "checks": checks,
        "issues": issues,
    }
