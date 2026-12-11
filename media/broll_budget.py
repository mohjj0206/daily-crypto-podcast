"""Episode-scoped B-roll budgets that measure B-roll work only.

The wall-clock budget is accumulated inside decorated B-roll operations. Time spent
fetching RSS, generating scripts/TTS, recording slides, or uploading is never charged
to the optional-media budget.
"""
from __future__ import annotations

import functools
import os
import threading
import time
from contextlib import contextmanager

_DEFAULT_LIMITS = {
    # 編輯器建議詞會讓每幕多 1-3 組 Pixabay 搜尋（主題詞優先），一集 9 幕
    # 的搜尋次數從約 12 次上升到約 30 次；舊上限 24 會讓後段場景搜不到。
    "api_requests": 48,
    # 每幕最多 10 支來源、多偏移取段，CLIP 排序的篩選次數隨之上升；
    # 單一來源多偏移不重複計分，額度只算不同候選的首次篩選。
    "video_scores": 320,
    "image_scores": 56,
    "downloads": 240,
    "image_api_requests": 12,
    "elapsed_seconds": 18 * 60,
}
_ENV_NAMES = {
    "api_requests": "BROLL_MAX_API_REQUESTS",
    "video_scores": "BROLL_MAX_VIDEO_SCORES",
    "image_scores": "BROLL_MAX_IMAGE_SCORES",
    "downloads": "BROLL_MAX_DOWNLOADS",
    "image_api_requests": "BROLL_MAX_IMAGE_API_REQUESTS",
    "elapsed_seconds": "BROLL_MAX_SECONDS",
}
_lock = threading.RLock()
_elapsed_seconds = 0.0
_active_started_at = None
_operation_depth = 0
_active_operation_name = "broll_operation"
_used = {key: 0 for key in _DEFAULT_LIMITS}


def _limit(name):
    raw = os.environ.get(_ENV_NAMES[name], "")
    try:
        if raw.strip() and name == "elapsed_seconds":
            value = float(raw)
        else:
            value = int(raw) if raw.strip() else _DEFAULT_LIMITS[name]
    except (TypeError, ValueError):
        value = _DEFAULT_LIMITS[name]
    return max(0, value)


def _elapsed_locked(now=None):
    elapsed = _elapsed_seconds
    if _operation_depth and _active_started_at is not None:
        elapsed += max(0.0, (time.monotonic() if now is None else now) - _active_started_at)
    return elapsed


@contextmanager
def operation(name="broll_operation"):
    """Accumulate elapsed time only while one or more B-roll operations are active."""
    global _active_started_at, _operation_depth, _elapsed_seconds, _active_operation_name
    with _lock:
        if _operation_depth == 0:
            _active_started_at = time.monotonic()
            _active_operation_name = str(name or "broll_operation")
        _operation_depth += 1
    try:
        yield
    finally:
        with _lock:
            _operation_depth = max(0, _operation_depth - 1)
            if _operation_depth == 0 and _active_started_at is not None:
                duration = max(0.0, time.monotonic() - _active_started_at)
                _elapsed_seconds += duration
                operation_name = _active_operation_name
                _active_started_at = None
                try:
                    from media.production_telemetry import record_stage
                    record_stage("broll_engine_operation", duration, operation=operation_name)
                except Exception:
                    pass


def track_operation(function):
    """Decorator for public B-roll entry points; nested calls count once."""
    @functools.wraps(function)
    def wrapped(*args, **kwargs):
        with operation(function.__name__):
            return function(*args, **kwargs)
    return wrapped


def reset_episode_budget():
    """Reset counters and B-roll active time at the start of a new episode."""
    global _elapsed_seconds, _active_started_at, _operation_depth, _active_operation_name, _used
    with _lock:
        _elapsed_seconds = 0.0
        _active_started_at = None
        _operation_depth = 0
        _active_operation_name = "broll_operation"
        _used = {key: 0 for key in _DEFAULT_LIMITS}


def reserve(name, amount=1):
    """Atomically reserve a count budget; returns (allowed, reason, snapshot)."""
    if name not in _DEFAULT_LIMITS:
        raise KeyError(name)
    amount = max(0, int(amount))
    with _lock:
        elapsed = _elapsed_locked()
        if elapsed >= _limit("elapsed_seconds"):
            return False, "broll_active_time_budget_exhausted", _snapshot_locked(elapsed)
        limit = _limit(name)
        if _used[name] + amount > limit:
            return False, name + "_budget_exhausted", _snapshot_locked(elapsed)
        _used[name] += amount
        return True, "", _snapshot_locked(elapsed)


def exhausted(name):
    """Check count/time budgets without consuming them."""
    if name not in _DEFAULT_LIMITS:
        raise KeyError(name)
    with _lock:
        elapsed = _elapsed_locked()
        if elapsed >= _limit("elapsed_seconds"):
            return True
        return _used[name] >= _limit(name)


def _snapshot_locked(elapsed=None):
    if elapsed is None:
        elapsed = _elapsed_locked()
    return {
        "elapsed_seconds": round(elapsed, 2),
        "elapsed_scope": "active_broll_operations_only",
        "operation_depth": _operation_depth,
        "limits": {key: _limit(key) for key in _DEFAULT_LIMITS},
        "used": dict(_used),
        "remaining": {key: max(0, _limit(key) - _used[key]) for key in _DEFAULT_LIMITS},
    }


def snapshot():
    with _lock:
        return _snapshot_locked()
