"""Bounded, valid JSON handoff from NotebookLM research into Daily script writing."""
import json


_LIST_LIMITS = {
    "source_inventory": 8,
    "event_timeline": 8,
    "evidence_facts": 12,
    "analysis": 7,
    "source_conflicts": 6,
    "claims_to_verify": 8,
    "editorial_recommendations": 6,
    "alternative_scenarios": 5,
    "do_not_state_as_fact": 8,
    "watchlist": 8,
}
_REDUCTION_ORDER = (
    "source_inventory", "event_timeline", "analysis", "watchlist",
    "do_not_state_as_fact", "claims_to_verify", "source_conflicts",
    "alternative_scenarios", "editorial_recommendations", "evidence_facts",
)


def _compact_value(value, *, text_limit=420):
    if isinstance(value, str):
        value = value.strip()
        if len(value) <= text_limit:
            return value
        return value[: max(0, text_limit - 1)].rstrip() + "…"
    if isinstance(value, list):
        return [_compact_value(item, text_limit=text_limit) for item in value]
    if isinstance(value, dict):
        compact = {}
        for key, item in value.items():
            limit = 1000 if str(key).lower() in {"url", "uri", "source_url"} else text_limit
            compact[str(key)] = _compact_value(item, text_limit=limit)
        return compact
    return value


def build_research_context(report, max_chars=18000):
    """Return complete JSON; compact whole fields/items instead of slicing JSON text."""
    report = report if isinstance(report, dict) else {}
    try:
        budget = max(2000, int(max_chars))
    except (TypeError, ValueError):
        budget = 18000

    research = report.get("research")
    research = research if isinstance(research, dict) else {}
    packet = {
        "research_provider": report.get("research_provider", "none"),
        "research_status": report.get("status", "degraded"),
        "research_quality": report.get("research_quality") or {},
        "notebooklm_citations": report.get("notebooklm_citations") or [],
        "research": research,
    }

    def encode(value):
        return json.dumps(value, ensure_ascii=False, indent=2, default=str)

    encoded = encode(packet)
    if len(encoded) <= budget:
        return encoded

    packet = dict(packet)
    packet["context_truncated"] = True
    packet["research_quality"] = _compact_value(packet["research_quality"], text_limit=320)
    packet["notebooklm_citations"] = [
        _compact_value(item, text_limit=280)
        for item in (packet.get("notebooklm_citations") or [])[:10]
    ]
    compact_research = {}
    for key, value in research.items():
        if isinstance(value, list):
            compact_research[key] = [
                _compact_value(item)
                for item in value[:_LIST_LIMITS.get(key, 5)]
            ]
        else:
            compact_research[key] = _compact_value(value, text_limit=900)
    packet["research"] = compact_research
    encoded = encode(packet)
    if len(encoded) <= budget:
        return encoded

    # Remove only whole low-priority list entries. The result always remains valid JSON.
    for key in _REDUCTION_ORDER:
        values = packet["research"].get(key)
        while isinstance(values, list) and values and len(encoded) > budget:
            values.pop()
            encoded = encode(packet)
        if len(encoded) <= budget:
            return encoded

    # Last-resort compact core: retain the question, evidence, analysis and editorial use.
    compact_core = {
        "core_question": _compact_value(research.get("core_question") or "", text_limit=900),
        "evidence_facts": [
            _compact_value(item, text_limit=300)
            for item in (research.get("evidence_facts") or [])[:4]
        ],
        "analysis": [
            _compact_value(item, text_limit=300)
            for item in (research.get("analysis") or [])[:3]
        ],
        "editorial_recommendations": [
            _compact_value(item, text_limit=300)
            for item in (research.get("editorial_recommendations") or [])[:3]
        ],
    }
    packet["research"] = compact_core
    packet["notebooklm_citations"] = [
        _compact_value(item, text_limit=220)
        for item in (report.get("notebooklm_citations") or [])[:4]
    ]
    encoded = encode(packet)
    if len(encoded) <= budget:
        return encoded

    packet["research"] = {
        "core_question": _compact_value(research.get("core_question") or "", text_limit=240),
        "evidence_facts": [],
    }
    packet["notebooklm_citations"] = []
    return encode(packet)
