"""Hard, episode-wide budgets for optional external B-roll discovery.

B-roll is decorative enrichment. When a budget is exhausted, callers must
fall back to the native animated scene rather than keep querying providers.
"""
from __future__ import annotations

import os
import threading
import time

_DEFAULT_LIMITS = {
    "api_requests": 48,
    "video_scores": 180,
    "image_scores": 36,
    "downloads": 60,
    "image_api_requests": 12,
    "elapsed_seconds": 25 * 60,
}

_ENV_NAMES = {
    "api_requests": "BROLL_MAX_API_REQUESTS",
    "video_scores": "BROLL_MAX_VIDEO_SCORES",
    "image_scores": "BROLL_MAX_IMAGE_SCORES",
    "downloads": "BROLL_MAX_DOWNLOADS",
    "image_api_requests": "BROLL_MAX_IMAGE_API_REQUESTS",
    "elapsed_seconds": "BROLL_MAX_SECONDS",
}

_lock = threading.Lock()
_started_at = time.monotonic()
_used = {key: 0 for key in _DEFAULT_LIMITS}


def _limit(name):
    raw = os.environ.get(_ENV_NAMES[name], "")
    try:
        value = int(raw) if raw.strip() else _DEFAULT_LIMITS[name]
    except (TypeError, ValueError):
        value = _DEFAULT_LIMITS[name]
    return max(0, value)


def reset_episode_budget():
    """Start a fresh per-episode budget. Safe when called before rendering."""
    global _started_at, _used
    with _lock:
        _started_at = time.monotonic()
        _used = {key: 0 for key in _DEFAULT_LIMITS}


def reserve(name, amount=1):
    """Atomically reserve budget; returns (allowed, reason, snapshot)."""
    if name not in _DEFAULT_LIMITS:
        raise KeyError(name)
    amount = max(0, int(amount))
    with _lock:
        elapsed = max(0.0, time.monotonic() - _started_at)
        time_limit = _limit("elapsed_seconds")
        if elapsed >= time_limit:
            return False, "episode_time_budget_exhausted", _snapshot_locked(elapsed)
        limit = _limit(name)
        if _used[name] + amount > limit:
            return False, name + "_budget_exhausted", _snapshot_locked(elapsed)
        _used[name] += amount
        return True, "", _snapshot_locked(elapsed)


def exhausted(name):
    """Check whether a budget is exhausted without consuming it."""
    if name not in _DEFAULT_LIMITS:
        raise KeyError(name)
    with _lock:
        elapsed = max(0.0, time.monotonic() - _started_at)
        return elapsed >= _limit("elapsed_seconds") or _used[name] >= _limit(name)


def _snapshot_locked(elapsed=None):
    if elapsed is None:
        elapsed = max(0.0, time.monotonic() - _started_at)
    return {
        "elapsed_seconds": round(elapsed, 2),
        "limits": {key: _limit(key) for key in _DEFAULT_LIMITS},
        "used": dict(_used),
        "remaining": {
            key: max(0, _limit(key) - _used[key]) for key in _DEFAULT_LIMITS
        },
    }


def snapshot():
    with _lock:
        return _snapshot_locked()
