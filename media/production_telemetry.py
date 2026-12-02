"""Low-overhead, append-only timing telemetry for production stages."""
import json
import os
import threading
import time
from datetime import datetime, timezone

_lock = threading.Lock()


def record_stage(stage, duration_seconds, **details):
    """Append one measured stage; telemetry failures must never fail a render."""
    try:
        duration = max(0.0, float(duration_seconds))
    except (TypeError, ValueError):
        return None
    path = os.environ.get("PRODUCTION_STAGE_TIMINGS", "production_stage_timings.jsonl")
    row = {
        "stage": str(stage),
        "duration_seconds": round(duration, 3),
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "run_id": str(os.environ.get("GITHUB_RUN_ID") or "local"),
        "pipeline": str(os.environ.get("PRODUCTION_PIPELINE") or "unknown"),
        "details": details,
    }
    try:
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with _lock:
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        return row
    except OSError:
        return None


class StageTimer:
    def __init__(self, stage, **details):
        self.stage = str(stage)
        self.details = details
        self.started_at = None

    def __enter__(self):
        self.started_at = time.monotonic()
        return self

    def __exit__(self, exc_type, exc, traceback):
        if self.started_at is not None:
            self.details["outcome"] = "failed" if exc_type else "passed"
            record_stage(self.stage, time.monotonic() - self.started_at, **self.details)
        return False
