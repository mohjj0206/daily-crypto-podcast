"""Optional user-configured RSS and research-page sources."""

import html
import json
import os
import re
import urllib.error
from urllib.parse import urlsplit
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import feedparser

from scripts.production_rules import daily_rules

from data.news import (
    fetch_bytes,
    is_pure_ai_news,
    published_datetime,
)


CUSTOM_SOURCES_PATH = "knowledge_base/custom_sources.json"
SOURCE_HEALTH_PATH = os.path.join("cache", "research_source_health.json")
HTTP_403_COOLDOWN = timedelta(hours=24)


def _load_source_health():
    try:
        with open(SOURCE_HEALTH_PATH, encoding="utf-8") as handle:
            payload = json.load(handle)
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError, json.JSONDecodeError):
        return {}


def _save_source_health(health):
    os.makedirs(os.path.dirname(SOURCE_HEALTH_PATH), exist_ok=True)
    temporary_path = SOURCE_HEALTH_PATH + ".tmp"
    with open(temporary_path, "w", encoding="utf-8") as handle:
        json.dump(health, handle, ensure_ascii=False, indent=2)
    os.replace(temporary_path, SOURCE_HEALTH_PATH)


def _source_is_cooling_down(source_id, now=None):
    now = now or datetime.now(timezone.utc)
    state = _load_source_health().get(str(source_id), {})
    until = state.get("cooldown_until")
    if not until:
        return False
    try:
        cooldown_until = datetime.fromisoformat(str(until).replace("Z", "+00:00"))
        if cooldown_until.tzinfo is None:
            cooldown_until = cooldown_until.replace(tzinfo=timezone.utc)
        return now.astimezone(timezone.utc) < cooldown_until.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return False


def _record_source_result(health, source_id, *, status, error=None, now=None):
    now = now or datetime.now(timezone.utc)
    key = str(source_id)
    previous = health.get(key, {})
    state = {
        "last_checked_at": now.astimezone(timezone.utc).isoformat(),
        "last_status": int(status) if isinstance(status, int) else str(status),
        "consecutive_failures": int(previous.get("consecutive_failures") or 0),
    }
    if status == 200:
        state["consecutive_failures"] = 0
        state["last_success_at"] = state["last_checked_at"]
        state["cooldown_until"] = None
        state["last_error"] = None
    else:
        state["consecutive_failures"] += 1
        state["last_error"] = str(error or "")[:300]
        if status == 403:
            state["cooldown_until"] = (now.astimezone(timezone.utc) + HTTP_403_COOLDOWN).isoformat()
    health[key] = state


def _html_to_text(raw):
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw or "")
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _load_enabled_custom_sources():
    try:
        with open(CUSTOM_SOURCES_PATH, encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"custom_sources.json 未讀入，外部參考留空：{error}")
        return []
    items = payload if isinstance(payload, list) else []
    if isinstance(payload, dict):
        items = payload.get("sources") or []
    enabled = []
    for item in items:
        if (
            not isinstance(item, dict)
            or item.get("enabled") is not True
            or item.get("research_context") is not True
        ):
            continue
        if not str(item.get("url") or "").strip():
            continue
        enabled.append(item)
    enabled.sort(key=lambda item: int(item.get("priority") or 100))
    return enabled


def _custom_rss_items(source, tw_tz, now_utc):
    url = str(source["url"])
    feed = feedparser.parse(fetch_bytes(url, timeout=20, cache_bust_param=None))
    if not feed.entries:
        detail = f": {feed.bozo_exception}" if feed.bozo else ""
        raise ValueError(f"RSS feed returned no entries{detail}")
    if feed.bozo:
        print(f"custom RSS feed warning for {source.get('id')}: {feed.bozo_exception}")
    research_window_days = daily_rules()["rss_research_window_days"]
    cutoff = now_utc - timedelta(days=research_window_days)
    found = []
    eligible_count = 0
    for entry in feed.entries:
        published_at = published_datetime(entry, tw_tz)
        if published_at is None:
            continue
        published_utc = published_at.astimezone(timezone.utc)
        if published_utc > now_utc or published_utc < cutoff:
            continue
        # 這些來源已經由編輯挑選為鏈上／協議／加密研究來源；
        # 不再用通用新聞關鍵字二次誤殺，例如 Optech 的技術文章或 Coin Metrics 研究。
        if is_pure_ai_news(entry):
            continue
        title = _html_to_text(str(entry.get("title") or ""))
        summary_raw = entry.get("summary") or entry.get("description") or ""
        if not summary_raw:
            content_items = entry.get("content") or []
            summary_raw = " ".join(
                str(item.get("value") or "")
                for item in content_items
                if isinstance(item, dict)
            )
        summary = _html_to_text(str(summary_raw))
        name = str(source.get("name") or "")
        if name:
            title = re.sub(re.escape(name), "", title, flags=re.I).strip()
            summary = re.sub(re.escape(name), "", summary, flags=re.I).strip()
        excerpt = summary[:2500].strip()
        if len(excerpt) < 80:
            print(f"[RSS Research] {source.get('id')}: skipped a title-only/short-summary item; no research depth counted.")
            continue
        eligible_count += 1
        found.append({
            "title": title[:120],
            "excerpt": excerpt or title,
            "source_name": str(source.get("name") or source.get("id") or ""),
            "source_type": "rss",
            "source_url": url,
            "article_url": str(entry.get("link") or ""),
            "published_at": published_at.isoformat(),
        })
        if len(found) >= 3:
            break
    print(
        f"[RSS Research] {source.get('id')}: feed_entries={len(feed.entries)}, "
        f"fresh_research_items={eligible_count}, selected={len(found)}, window=7d"
    )
    return found


def _custom_webpage(source):
    raw = fetch_bytes(str(source["url"]), timeout=20, cache_bust_param=None)
    text = _html_to_text(raw.decode("utf-8", errors="ignore"))
    name = str(source.get("name") or "")
    if name:
        text = re.sub(re.escape(name), "", text, flags=re.I).strip()
    excerpt = text[:2500].strip()
    if len(excerpt) < 80:
        return None
    if len(excerpt) > 2500:
        excerpt = excerpt[:2500]
    title = str(source.get("note") or "研究頁正文").strip()
    title = re.sub(re.escape(name), "", title, flags=re.I).strip() if name else title
    return {"title": title[:80] or "研究頁正文", "excerpt": excerpt}


def fetch_custom_sources(tw_tz=None):
    """讀取明確標記 research_context 的 RSS 與網頁，整理成背景參考；逐來源記錄失敗原因。"""
    if tw_tz is None:
        tw_tz = ZoneInfo("Asia/Taipei")
    now_utc = datetime.now(timezone.utc)
    references = []
    health = _load_source_health()
    for source in _load_enabled_custom_sources():
        kind = str(source.get("type") or "").strip().lower()
        source_id = source.get("id") or source.get("url")
        if _source_is_cooling_down(source_id, now_utc):
            state = health.get(str(source_id), {})
            print(
                f"[RSS Research Health] {source_id}: skipped during HTTP 403 cooldown "
                f"until {state.get('cooldown_until')}; other research sources remain active."
            )
            continue
        try:
            if kind == "rss":
                references.extend(_custom_rss_items(source, tw_tz, now_utc))
            elif kind == "webpage":
                page = _custom_webpage(source)
                if page:
                    page["source_name"] = str(source.get("name") or source_id)
                    page["source_type"] = "webpage"
                    page["source_url"] = str(source.get("url") or "")
                    references.append(page)
            else:
                print(f"custom source {source_id} 類型不支援，已跳過。")
                continue
            _record_source_result(health, source_id, status=200, now=now_utc)
        except urllib.error.HTTPError as error:
            _record_source_result(
                health, source_id, status=error.code, error=error, now=now_utc
            )
            host = urlsplit(str(source.get("url") or "")).netloc or "unknown-host"
            if error.code == 403:
                print(
                    f"[RSS Research Health] {source_id} ({host}) HTTP 403: "
                    "provider denied this runner; no retry. Cooldown 24h to avoid repeated requests. "
                    "This is a provider access restriction, not an RSS parser failure."
                )
            else:
                print(f"[RSS Research Health] {source_id} ({host}) HTTP {error.code}: {error}")
        except Exception as error:
            _record_source_result(
                health, source_id, status="error", error=error, now=now_utc
            )
            host = urlsplit(str(source.get("url") or "")).netloc or "unknown-host"
            print(f"[RSS Research Health] {source_id} ({host}) fetch failed: {error}")
    try:
        _save_source_health(health)
    except OSError as error:
        print(f"[RSS Research Health] health cache could not be saved: {error}")
    enabled_count = len(_load_enabled_custom_sources())
    rss_reference_count = sum(1 for item in references if item.get("source_type") == "rss")
    print(
        f"[RSS Research] total={len(references)} references "
        f"from {rss_reference_count} source items; enabled research sources={enabled_count}."
    )
    return references[:12]


# ── 主流程：彙總所有市場數據 ──────────────────────────────────────────
