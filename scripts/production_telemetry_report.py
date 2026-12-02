"""Build privacy-conscious, machine-readable production timing summaries from JSONL telemetry."""
import argparse
import json
import math
import os
from collections import defaultdict
from datetime import datetime, timezone


def _read_jsonl(path):
    rows, malformed = [], 0
    if not path or not os.path.isfile(path):
        return rows, malformed, False
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    value = json.loads(line)
                except (TypeError, ValueError):
                    malformed += 1
                    continue
                if isinstance(value, dict):
                    rows.append(value)
                else:
                    malformed += 1
    except OSError:
        return rows, malformed, False
    return rows, malformed, True


def _percentile(values, percentile):
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(percentile * len(ordered)) - 1))
    return round(ordered[index], 3)


def summarize_stage_timings(path):
    rows, malformed, available = _read_jsonl(path)
    grouped = defaultdict(list)
    pipeline_grouped = defaultdict(list)
    outcome_counts = defaultdict(lambda: {"passed": 0, "failed": 0, "unknown": 0})
    for row in rows:
        try:
            duration = float(row.get("duration_seconds"))
        except (TypeError, ValueError):
            malformed += 1
            continue
        if not math.isfinite(duration) or duration < 0:
            malformed += 1
            continue
        stage = str(row.get("stage") or "unknown")
        pipeline = str(row.get("pipeline") or "unknown")
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        outcome = str(details.get("outcome") or "unknown").lower()
        if outcome not in ("passed", "failed"):
            outcome = "unknown"
        grouped[stage].append(duration)
        pipeline_grouped[(pipeline, stage)].append(duration)
        outcome_counts[stage][outcome] += 1

    def summarize(name, durations):
        return {
            "stage": name,
            "count": len(durations),
            "total_seconds": round(sum(durations), 3),
            "mean_seconds": round(sum(durations) / len(durations), 3),
            "p50_seconds": _percentile(durations, 0.50),
            "p95_seconds": _percentile(durations, 0.95),
            "max_seconds": round(max(durations), 3),
        }

    stages = [summarize(name, durations) for name, durations in sorted(grouped.items())]
    by_pipeline = [
        {"pipeline": pipeline, **summarize(stage, durations)}
        for (pipeline, stage), durations in sorted(pipeline_grouped.items())
    ]
    slowest_stages = sorted(
        (dict(item) for item in stages),
        key=lambda item: (item["p95_seconds"] or 0, item["total_seconds"]),
        reverse=True,
    )[:10]
    return {
        "available": available,
        "record_count": len(rows),
        "malformed_record_count": malformed,
        "stage_count": len(stages),
        "stages": stages,
        "by_pipeline": by_pipeline,
        "outcomes": [
            {"stage": name, **counts}
            for name, counts in sorted(outcome_counts.items())
        ],
        "slowest_stages": slowest_stages,
    }


def summarize_ai_usage(path):
    rows, malformed, available = _read_jsonl(path)
    grouped = defaultdict(lambda: {"attempts": 0, "successes": 0, "failures": 0, "durations": []})
    for row in rows:
        provider = str(row.get("provider") or "unknown")
        outcome = str(row.get("outcome") or "unknown")
        bucket = grouped[provider]
        bucket["attempts"] += 1
        if outcome == "success":
            bucket["successes"] += 1
        else:
            bucket["failures"] += 1
        try:
            duration = float(row.get("duration_seconds"))
            if math.isfinite(duration) and duration >= 0:
                bucket["durations"].append(duration)
        except (TypeError, ValueError):
            pass
    providers = []
    for name, bucket in sorted(grouped.items()):
        durations = bucket["durations"]
        providers.append({
            "provider": name,
            "attempts": bucket["attempts"],
            "successes": bucket["successes"],
            "failures": bucket["failures"],
            "mean_duration_seconds": round(sum(durations) / len(durations), 3) if durations else None,
        })
    return {
        "available": available,
        "record_count": len(rows),
        "malformed_record_count": malformed,
        "provider_count": len(providers),
        "providers": providers,
    }


def build_report(stage_path, ai_path):
    return {
        "schema_version": 2,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "stage_timings": summarize_stage_timings(stage_path),
        "ai_provider_usage": summarize_ai_usage(ai_path),
        "interpretation": (
            "僅彙整實際記錄到的階段耗時與 AI 供應商結果；"
            "沒有足夠樣本時不推論效能改善，也不估算費用。"
        ),
    }


def main():
    parser = argparse.ArgumentParser(description="Summarize production timing and AI provider JSONL.")
    parser.add_argument("--stage-input", default="production_stage_timings.jsonl")
    parser.add_argument("--ai-input", default="ai_provider_usage.jsonl")
    parser.add_argument("--output", default="production_telemetry_summary.json")
    args = parser.parse_args()
    report = build_report(args.stage_input, args.ai_input)
    temporary = args.output + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(temporary, args.output)
    stage = report["stage_timings"]
    ai = report["ai_provider_usage"]
    print(
        "[Production Telemetry] "
        f"stages={stage['stage_count']} records={stage['record_count']} "
        f"malformed={stage['malformed_record_count']} "
        f"AI providers={ai['provider_count']} records={ai['record_count']} "
        f"malformed={ai['malformed_record_count']}"
    )


if __name__ == "__main__":
    main()
