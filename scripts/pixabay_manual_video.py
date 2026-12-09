"""Resolve user-selected Pixabay video pages into temporary production assets.

Only Pixabay page URLs are accepted. API metadata is cached for 24 hours as required
by Pixabay; video bytes are downloaded to the ephemeral render workspace and never
written to the Git repository.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

API_URL = "https://pixabay.com/api/videos/"
CACHE_TTL_SECONDS = 24 * 60 * 60
MAX_DOWNLOAD_BYTES = 300 * 1024 * 1024
USER_AGENT = "daily-crypto-podcast/1.0"


def parse_pixabay_video_url(value: str) -> str:
    """Return the numeric video ID from a canonical Pixabay video page URL."""
    try:
        parsed = urllib.parse.urlparse(str(value or "").strip())
    except ValueError as exc:
        raise ValueError("Pixabay 網址格式不正確") from exc
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in {"pixabay.com", "www.pixabay.com"}:
        raise ValueError("只接受 https://pixabay.com/videos/ 的影片頁面網址")
    match = re.fullmatch(r"/videos/(?:[^/]+-)?(\d+)/?", parsed.path)
    if not match:
        raise ValueError("Pixabay 影片網址必須包含有效的影片 ID，例如 /videos/reading-library-122230/")
    return match.group(1)


def _read_cached_hit(cache_file: Path, video_id: str, now: float):
    try:
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
        if cached.get("video_id") == video_id and now - float(cached.get("cached_at") or 0) < CACHE_TTL_SECONDS:
            hit = cached.get("hit")
            if isinstance(hit, dict) and str(hit.get("id")) == video_id:
                return hit
    except (OSError, ValueError, TypeError):
        pass
    return None


def fetch_pixabay_video(video_id: str, api_key: str, cache_dir: Path, *, now=None, opener=None) -> dict:
    """Fetch one exact video by ID, with a mandatory 24-hour metadata cache."""
    video_id = str(video_id)
    if not re.fullmatch(r"\d{1,20}", video_id):
        raise ValueError("Pixabay 影片 ID 必須是數字")
    if not api_key:
        raise RuntimeError("使用 Pixabay 網址影片必須設定 PIXABAY_API_KEY")
    now = float(time.time() if now is None else now)
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / (video_id + ".json")
    cached = _read_cached_hit(cache_file, video_id, now)
    if cached:
        return cached

    params = urllib.parse.urlencode({
        "key": api_key, "id": video_id, "safesearch": "true", "per_page": 3,
    })
    request = urllib.request.Request(
        API_URL + "?" + params,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    open_url = opener or urllib.request.urlopen
    with open_url(request, timeout=25) as response:
        payload = json.loads(response.read().decode("utf-8"))
    hits = payload.get("hits") or []
    hit = next((item for item in hits if str(item.get("id")) == video_id), None)
    if not isinstance(hit, dict):
        raise ValueError(f"Pixabay API 找不到影片 ID：{video_id}")
    canonical_id = parse_pixabay_video_url(hit.get("pageURL") or "")
    if canonical_id != video_id:
        raise ValueError("Pixabay API 回傳的影片頁面 ID 不一致")
    videos = hit.get("videos") or {}
    if not any((videos.get(size) or {}).get("url") for size in ("medium", "small", "large", "tiny")):
        raise ValueError("Pixabay 影片沒有可用的 MP4 串流")
    temporary = cache_file.with_suffix(".tmp")
    temporary.write_text(json.dumps({
        "video_id": video_id, "cached_at": now, "hit": hit,
    }, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, cache_file)
    return hit


def download_pixabay_video(hit: dict, output_path: Path, *, opener=None) -> dict:
    """Download a medium-resolution MP4 into a temporary workspace, never the repo."""
    videos = hit.get("videos") or {}
    selected = next(
        ((videos.get(size) or {}).get("url"), size)
        for size in ("medium", "small", "large", "tiny")
        if (videos.get(size) or {}).get("url")
    )
    video_url, quality = selected
    parsed = urllib.parse.urlparse(video_url)
    if parsed.scheme != "https" or (parsed.hostname or "").lower() != "cdn.pixabay.com" or not parsed.path.endswith(".mp4"):
        raise ValueError("Pixabay API 回傳非預期的影片 CDN 網址")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(video_url, headers={"User-Agent": USER_AGENT})
    open_url = opener or urllib.request.urlopen
    total = 0
    temporary = output_path.with_suffix(output_path.suffix + ".part")
    try:
        with open_url(request, timeout=60) as response, temporary.open("wb") as handle:
            declared = response.headers.get("Content-Length")
            if declared and int(declared) > MAX_DOWNLOAD_BYTES:
                raise ValueError("Pixabay 原始影片超過 300 MB 暫存下載上限")
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise ValueError("Pixabay 原始影片超過 300 MB 暫存下載上限")
                handle.write(chunk)
        if total <= 0:
            raise ValueError("Pixabay 影片下載結果為空")
        os.replace(temporary, output_path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return {
        "path": str(output_path),
        "quality": quality,
        "size_bytes": total,
        "pixabay_id": str(hit.get("id")),
        "source_url": str(hit.get("pageURL") or ""),
        "title": str(hit.get("tags") or ""),
        "creator": str(hit.get("user") or ""),
        "duration_seconds": hit.get("duration"),
        "license_name": "Pixabay Content License",
        "license_url": "https://pixabay.com/service/license/",
    }


def materialize_pixabay_video(source_url: str, output_path: Path, api_key: str, cache_dir: Path) -> dict:
    video_id = parse_pixabay_video_url(source_url)
    hit = fetch_pixabay_video(video_id, api_key, cache_dir)
    return download_pixabay_video(hit, output_path)
