"""Shared content-integrity reporting for video pipelines."""
import json
import os
import re
from datetime import datetime, timezone


def spoken_char_count(text):
    value = re.sub(r"\[SLIDE_\d+\]", "", str(text or ""))
    value = re.sub(r"\[[a-z_]+\]", "", value, flags=re.IGNORECASE)
    value = re.sub(r"(?m)^\s*(?:男|女|比特汪|以太喵)\s*[:：]", "", value)
    return len(re.sub(r"\s+", "", value))


def dialogue_char_count(dialogue):
    total = 0
    for item in dialogue or []:
        value = item.get("text", "") if isinstance(item, dict) else (
            item[1] if isinstance(item, (tuple, list)) and len(item) > 1 else item
        )
        total += spoken_char_count(value)
    return total


def build_integrity_report(pipeline, source, stages, slides=None, metadata=None):
    rows = []
    for index, slide in enumerate(slides or [], 1):
        rows.append({
            "index": index,
            "title": str(slide.get("big") or slide.get("title") or ""),
            "spoken_chars": dialogue_char_count(slide.get("dialogue") or []),
            "source_sections": list(slide.get("source_sections") or []),
        })
    return {
        "schema_version": 1,
        "pipeline": str(pipeline),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": source or {},
        "stages": stages or {},
        "slides": rows,
        "metadata": metadata or {},
    }


def write_integrity_report(report, path=None):
    path = path or os.environ.get("CONTENT_INTEGRITY_REPORT", "content_integrity_report.json")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temporary, path)
    print(f"[Content Integrity] 報告已輸出：{path}｜pipeline={report.get('pipeline')}｜slides={len(report.get('slides') or [])}")
    return path


def update_integrity_report(stages=None, metadata=None, path=None):
    """Merge post-generation measurements into the existing episode report."""
    path = path or os.environ.get("CONTENT_INTEGRITY_REPORT", "content_integrity_report.json")
    if not os.path.exists(path):
        print(f"[Content Integrity] 找不到前置報告，略過後製階段更新：{path}")
        return None
    with open(path, "r", encoding="utf-8") as handle:
        report = json.load(handle)
    report.setdefault("stages", {}).update(stages or {})
    report.setdefault("metadata", {}).update(metadata or {})
    return write_integrity_report(report, path)
