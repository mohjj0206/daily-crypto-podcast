#!/usr/bin/env python3
"""Live, read-only RSS audit. Never renders or uploads videos."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
import sys

# Executing a script by path sets sys.path[0] to scripts/, so add repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data.news import (
    _fetch_one_rss_source, _html_to_text, _load_rss_source_configs,
    _rss_embedded_full_text, filter_recent_entries, is_pure_ai_news,
    published_datetime,
)

TZ = ZoneInfo("Asia/Taipei")
NOW = datetime.now(timezone.utc)


def body_text(entry):
    summary = entry.get("summary") or entry.get("description") or ""
    content = entry.get("content") or []
    embedded = " ".join(str(x.get("value") or "") for x in content if isinstance(x, dict))
    full_text = _rss_embedded_full_text(entry)
    if isinstance(full_text, (list, tuple)):
        full_text = " ".join(str(part) for part in full_text)
    elif not isinstance(full_text, str):
        full_text = str(full_text or "")
    return _html_to_text(" ".join((str(summary), embedded, full_text)))


def audit(source):
    row = {
        "id": source.get("id", ""), "name": source.get("name", ""),
        "kind": "研究" if source.get("research_context") else "新聞",
        "url": source.get("url", ""), "raw": 0, "fresh": 0,
        "long": 0, "latest": "-", "status": "", "error": "", "titles": [],
    }
    _, entries, error = _fetch_one_rss_source(source)
    if error:
        row.update(status="抓取失敗", error=str(error)[:160])
        return row
    row["raw"] = len(entries)
    dated = []
    for entry in entries:
        dt = published_datetime(entry, TZ)
        if dt:
            dated.append((dt.astimezone(timezone.utc), entry))
    if dated:
        row["latest"] = max(x[0] for x in dated).astimezone(TZ).strftime("%m-%d %H:%M")

    if row["kind"] == "新聞":
        accepted, _ = filter_recent_entries([entries], NOW, TZ)
        accepted.sort(key=lambda x: x[0], reverse=True)
        selected = [(dt.astimezone(timezone.utc), e) for dt, e in accepted]
    else:
        cutoff = NOW - timedelta(days=7)
        selected = []
        for dt, entry in dated:
            if dt > NOW or dt < cutoff or is_pure_ai_news(entry):
                continue
            if len(body_text(entry)) < 80:
                continue
            selected.append((dt, entry))
        selected.sort(key=lambda x: x[0], reverse=True)

    row["fresh"] = len(selected)
    row["long"] = sum(len(body_text(e)) >= (80 if row["kind"] == "研究" else 120) for _, e in selected)
    row["titles"] = [_html_to_text(str(e.get("title") or ""))[:100] for _, e in selected[:2]]
    row["status"] = "有有效內容" if selected else "可讀取但無有效新內容"
    return row


def main():
    sources = _load_rss_source_configs()
    print("=== RSS LIVE AUDIT ===")
    print("台灣時間:", datetime.now(TZ).isoformat(timespec="seconds"))
    print("啟用來源:", len(sources), "| 新聞窗口: 36小時 | 研究窗口: 7天")
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(sources)))) as pool:
        rows = list(pool.map(audit, sources))
    for r in rows:
        print("RSS_ROW|{kind}|{id}|{status}|raw={raw}|fresh={fresh}|substantive={long}|latest={latest}|error={error}".format(**r))
        for title in r["titles"]:
            print(f"RSS_TITLE|{r['id']}|{title}")
    news = [r for r in rows if r["kind"] == "新聞"]
    research = [r for r in rows if r["kind"] == "研究"]
    print("RSS_TOTAL|sources={}|with_content={}|failed={}|empty={}|news_fresh={}|research_fresh={}".format(
        len(rows), sum(r["status"] == "有有效內容" for r in rows),
        sum(r["status"] == "抓取失敗" for r in rows),
        sum(r["status"] == "可讀取但無有效新內容" for r in rows),
        sum(r["fresh"] for r in news), sum(r["fresh"] for r in research)))
    print("=== RSS LIVE AUDIT END ===")


if __name__ == "__main__":
    main()
