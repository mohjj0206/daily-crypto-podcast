"""Curated Pixabay video collector for the reusable B-roll library.

Search responses are cached for 24 hours. Raw provider videos are never committed:
FFmpeg reads only a short segment, creates a compact 4-second 1080p derivative,
and the derivative plus provenance is stored in the encrypted media asset library.
"""
import argparse
import hashlib
import json
import os
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
import sys

# Executing a file under scripts/ makes scripts/ (not the repository root) sys.path[0].
# Add the checkout root so root-level modules and the media package resolve in Actions.
_REPOSITORY_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPOSITORY_ROOT not in sys.path:
    sys.path.insert(0, _REPOSITORY_ROOT)

import broll_engine
try:
    from scripts import broll_skill
except ImportError:
    import broll_skill
import media_asset_library
from media import broll_budget

API_URL = "https://pixabay.com/api/videos/"
LICENSE_URL = "https://pixabay.com/service/license/"
CACHE_DIR = os.path.join(media_asset_library.ROOT, ".pixabay_search_cache")
CACHE_TTL_SECONDS = 24 * 60 * 60
MAX_CLIP_BYTES = media_asset_library.MAX_SINGLE_ASSET_BYTES
DEFAULT_KEYWORDS = os.path.join("assets", "pixabay_video_keywords.json")


def _load_json(path, fallback):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            value = json.load(handle)
        return value
    except (OSError, ValueError, TypeError):
        return fallback


def _write_json(path, value):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(temporary, path)


def _query_cache_path(query, orientation):
    digest = hashlib.sha256((orientation + "|" + query.lower()).encode("utf-8")).hexdigest()
    return os.path.join(CACHE_DIR, digest + ".json")


def search_pixabay(query, api_key, orientation="horizontal", now=None):
    """Return Pixabay hits, reusing the same query response for at most 24 hours."""
    now = float(now if now is not None else time.time())
    cache_path = _query_cache_path(query, orientation)
    cached = _load_json(cache_path, {})
    cached_at = float(cached.get("cached_at") or 0) if isinstance(cached, dict) else 0
    if cached_at and now - cached_at < CACHE_TTL_SECONDS and isinstance(cached.get("hits"), list):
        print("[Pixabay Collector] 使用 24 小時內的搜尋快取：" + query)
        return cached["hits"]

    if not _reserve_budget("api_requests"):
        return []

    params = {
        "key": api_key,
        "q": query,
        "video_type": "film",
        "orientation": orientation,
        "safesearch": "true",
        "per_page": 20,
        "page": 1,
    }
    url = API_URL + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": "daily-crypto-podcast/1.0"})
    with urllib.request.urlopen(request, timeout=20) as response:
        payload = json.loads(response.read().decode("utf-8"))
    hits = payload.get("hits") or []
    _write_json(cache_path, {"query": query, "orientation": orientation, "cached_at": now, "hits": hits})
    return hits


def _reserve_budget(name):
    """Reserve shared B-roll budget before network, download, or model work."""
    allowed, reason, snapshot = broll_budget.reserve(name)
    if not allowed:
        print(f"[Pixabay Collector] 已達 {name} 上限，停止後續工作：{reason}")
    return allowed


def _resolution_ok(hit, orientation):
    """解析度下限（Mo 2026-12-18 品質閘門）：橫式寬>=1280、
    直式高>=1280，低解析素材不入庫。"""
    videos = (hit or {}).get("videos") or {}
    for item in videos.values():
        w, h = int(item.get("width") or 0), int(item.get("height") or 0)
        if orientation == "vertical" and h >= 1280:
            return True
        if orientation != "vertical" and w >= 1280:
            return True
    return False


def _best_video_url(hit):
    videos = (hit or {}).get("videos") or {}
    # Large is normally 1080p; medium/small are fallback choices if absent.
    for quality in ("large", "medium", "small", "tiny"):
        item = videos.get(quality) or {}
        if item.get("url"):
            return item["url"], quality
    return "", ""


def _render_short_clip(video_url, output_path, orientation="horizontal"):
    """Read only four seconds from the remote source; do not save the large original."""
    width, height = (1920, 1080) if orientation == "horizontal" else (1080, 1920)
    command = [
        "ffmpeg", "-y", "-v", "error", "-rw_timeout", "20000000",
        "-i", video_url, "-t", "4",
        "-vf", (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},fps=24,setsar=1,format=yuv420p"
        ),
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "27",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", output_path,
    ]
    subprocess.run(command, check=True, capture_output=True, text=True, timeout=150)
    if not os.path.isfile(output_path) or os.path.getsize(output_path) <= 0:
        return False
    if os.path.getsize(output_path) > MAX_CLIP_BYTES:
        # One quality-preserving retry with a slightly more efficient encode.
        retry = command[:]
        retry[retry.index("27")] = "30"
        subprocess.run(retry, check=True, capture_output=True, text=True, timeout=150)
    return os.path.isfile(output_path) and 0 < os.path.getsize(output_path) <= MAX_CLIP_BYTES


def _existing_pixabay_ids():
    return {
        str(item.get("source_id") or "")
        for item in media_asset_library._read_records()
        if item.get("provider") == "Pixabay" and item.get("media_type") == "video"
    }


def _select_queries_by_group(groups, query_count, state):
    """Select queries round-robin across editorial groups, then rotate within each group."""
    normalized_groups, seen_names = [], set()
    for index, group in enumerate(groups or []):
        if not isinstance(group, dict):
            continue
        name = " ".join(str(group.get("name") or "group_%d" % index).split())
        if not name or name in seen_names:
            name = "group_%d" % index
        seen_names.add(name)
        queries = []
        for raw in group.get("queries") or []:
            query = " ".join(str(raw).split())
            if query and query not in queries:
                queries.append(query)
        if queries:
            normalized_groups.append({"name": name, "queries": queries,
                "queries_zh": [str(q) for q in group.get("queries_zh") or []],
                "queries_ja": [str(q) for q in group.get("queries_ja") or []]})
    if not normalized_groups:
        return [], state
    cursors = state.get("query_cursors") if isinstance(state.get("query_cursors"), dict) else {}
    cursors = {str(key): max(0, int(value or 0)) for key, value in cursors.items()}
    if "group_cursor" in state:
        group_cursor = max(0, int(state.get("group_cursor") or 0)) % len(normalized_groups)
    else:
        # Migrate the previous flat query cursor without restarting at the first topic.
        legacy_position = max(0, int(state.get("cursor") or 0))
        legacy_position %= max(1, sum(len(group["queries"]) for group in normalized_groups))
        group_cursor = 0
        for index, group in enumerate(normalized_groups):
            if legacy_position < len(group["queries"]):
                group_cursor = index
                break
            legacy_position -= len(group["queries"])
    limit = max(1, min(int(query_count), sum(len(group["queries"]) for group in normalized_groups)))
    selected, rounds = [], 0
    while len(selected) < limit:
        progressed = False
        for offset in range(len(normalized_groups)):
            group_index = (group_cursor + offset) % len(normalized_groups)
            group = normalized_groups[group_index]
            cursor = cursors.get(group["name"], 0) % len(group["queries"])
            if rounds >= len(group["queries"]):
                continue
            selected.append({"query": group["queries"][cursor], "group": group["name"],
                    "queries_zh": group.get("queries_zh") or [],
                    "queries_ja": group.get("queries_ja") or []})
            cursors[group["name"]] = (cursor + 1) % len(group["queries"])
            progressed = True
            if len(selected) >= limit:
                group_cursor = (group_index + 1) % len(normalized_groups)
                break
        if not progressed:
            break
        rounds += 1
    return selected, {"group_cursor": group_cursor, "query_cursors": cursors}


def _theme_tokens(hit):
    """Extract descriptive tags while ignoring generic crypto/stock-footage words."""
    import re
    ignored = {
        "bitcoin", "btc", "crypto", "cryptocurrency", "finance", "financial",
        "business", "technology", "digital", "money", "market", "video",
        "background", "abstract", "blockchain",
    }
    return {
        token for token in re.findall(r"[a-z0-9]+", str((hit or {}).get("tags") or "").lower())
        if len(token) > 2 and token not in ignored
    }


def _is_duplicate_visual_theme(hit, accepted_hits, threshold=0.72):
    """Reject near-identical tag profiles, but allow genuinely different scenes."""
    tokens = _theme_tokens(hit)
    if not tokens:
        return False
    for accepted in accepted_hits:
        other = _theme_tokens(accepted)
        if not other:
            continue
        union = tokens | other
        similarity = len(tokens & other) / float(len(union)) if union else 0.0
        if similarity >= threshold:
            return True
    return False


@broll_budget.track_operation
def collect(keywords_path=DEFAULT_KEYWORDS, query_limit=4, max_assets=4, orientation="horizontal"):
    api_key = (os.environ.get("PIXABAY_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("缺少 PIXABAY_API_KEY；請確認 GitHub Secret 已傳入工作流程。")
    if orientation not in ("horizontal", "vertical"):
        raise ValueError("orientation 必須是 horizontal 或 vertical")
    payload = _load_json(keywords_path, {})
    groups = payload.get("groups") if isinstance(payload, dict) else None
    state_path = os.path.join(media_asset_library.ROOT, ".pixabay_collector_state.json")
    selected, rotation = _select_queries_by_group(groups, query_limit, _load_json(state_path, {}))
    if not selected:
        raise RuntimeError("關鍵字目錄沒有有效的主題群組與 queries。")
    _write_json(state_path, {
        **rotation,
        "last_queries": [item["query"] for item in selected],
        "last_groups": [item["group"] for item in selected],
        "updated_at": int(time.time()),
    })
    existing = _existing_pixabay_ids()
    collected, accepted_hits, variants_searched = [], [], []
    searched = rejected = 0
    max_assets = max(1, int(max_assets))
    per_query_quota = max(1, (max_assets + len(selected) - 1) // len(selected))
    group_counts = {}
    os.makedirs(CACHE_DIR, exist_ok=True)
    for selection in selected:
        query, group_name = selection["query"], selection["group"]
        if len(collected) >= max_assets:
            break
        if group_counts.get(group_name, 0) >= per_query_quota:
            continue
        # Hub §30-108：多語補搜——英文主搜無合格候選才依序補zh/ja/skill查詢
        extra = (selection.get("queries_zh") or [])[:1] + (selection.get("queries_ja") or [])[:1]
        variants = broll_skill.multilingual_variants(query, extra)
        candidates, seen_hit_ids = [], set()
        for variant in variants:
            try:
                hits = search_pixabay(variant, api_key, orientation=orientation)
                searched += 1; variants_searched.append(variant)
            except Exception as error:
                print(f"[Pixabay Collector] 搜尋失敗 {variant}: {type(error).__name__}")
                continue
            for hit in hits:
                video_id = str(hit.get("id") or "")
                source_id = f"pixabay:{video_id}:{orientation}"
                if not video_id or source_id in existing or video_id in seen_hit_ids:
                    continue
                seen_hit_ids.add(video_id)
                if not _resolution_ok(hit, orientation):
                    continue
                relevance = broll_engine._score_hit_relevance(hit, query)
                if relevance.get("accepted"):
                    meta = broll_skill.collector_metadata(query, hit.get("tags"), group_name)
                    candidates.append((float(relevance.get("score") or 0) + meta["score"], hit, source_id, meta))
            if candidates:
                break
        candidates.sort(key=lambda row: row[0], reverse=True)
        accepted_for_query = 0
        for relevance_score, hit, source_id, broll_meta in candidates[:6]:
            if len(collected) >= max_assets or accepted_for_query >= per_query_quota:
                break
            video_url, quality = _best_video_url(hit)
            if not video_url:
                rejected += 1
                continue
            if _is_duplicate_visual_theme(hit, accepted_hits):
                rejected += 1
                print(f"[Pixabay Collector] 略過近似畫面主題：{query} / {hit.get('id')}")
                continue
            if broll_budget.exhausted("video_scores") or broll_budget.exhausted("downloads"):
                print("[Pixabay Collector] 下載或視覺評分預算已用完，停止採集。")
                break
            if not _reserve_budget("downloads"):
                break
            try:
                with tempfile.TemporaryDirectory(prefix="pixabay_collector_") as work:
                    clip_path = os.path.join(work, "pixabay_clip.mp4")
                    if not _render_short_clip(video_url, clip_path, orientation):
                        rejected += 1
                        continue
                    if not _reserve_budget("video_scores"):
                        rejected += 1
                        break
                    visual = broll_engine._score_video_relevance(clip_path, query)
                    if not visual.get("accepted"):
                        rejected += 1
                        print(f"[Pixabay Collector] OpenCLIP 未通過：{query} / {hit.get('id')}")
                        continue
                    record = media_asset_library.register_asset_file(
                        clip_path, media_type="video", provider="Pixabay",
                        source_id=source_id, title=str(hit.get("tags") or query),
                        creator=str(hit.get("user") or ""),
                        source_url=str(hit.get("pageURL") or ""),
                        search_query=query,
                        tags=", ".join(broll_meta["broad_tags"]),
                        broll_metadata=broll_meta,
                        orientation=orientation, duration_seconds=4.0,
                        license_name="Pixabay Content License", license_url=LICENSE_URL,
                        license_status="commercial_allowed_with_restrictions",
                        attribution_required=False, auto_reuse=True,
                        editorial_group=group_name,
                    )
                    if record:
                        media_asset_library.set_visual_screening(
                            record, query, visual, "open_clip:ViT-B-32:laion2b_s34b_b79k"
                        )
                        collected.append({
                            "id": hit.get("id"), "query": query, "group": group_name,
                            "quality_source": quality, "size_bytes": record.get("file_size_bytes"),
                            "visual_score": visual.get("score"),
                            "broll_score": broll_meta["score"],
                            "subjects": broll_meta["subjects"],
                            "search_keywords": broll_meta["search_keywords"],
                        })
                        accepted_hits.append(hit)
                        group_counts[group_name] = group_counts.get(group_name, 0) + 1
                        existing.add(source_id)
                        accepted_for_query += 1
                        print(f"[Pixabay Collector] 收錄成功：{group_name} / {query} / {hit.get('id')} / {record.get('file_size_bytes', 0) // 1024} KB")
            except Exception as error:
                rejected += 1
                print(f"[Pixabay Collector] 素材處理失敗 {hit.get('id')}: {type(error).__name__}")
    media_asset_library.prune_library()
    summary = {
        "queries": [item["query"] for item in selected],
        "query_groups": [item["group"] for item in selected],
        "searches": searched, "collected": collected, "rejected": rejected,
        "group_counts": group_counts,
        "broll_skill": {"variants_searched": variants_searched,
            "avg_score": round(sum(c["broll_score"] for c in collected)/len(collected),3) if collected else None,
            "subjects_covered": sorted({s for c in collected for s in c["subjects"]})},
        "library_video_count": sum(1 for item in media_asset_library._read_records() if item.get("media_type") == "video"),
    }
    _write_json(os.path.join(media_asset_library.ROOT, "pixabay_collector_last_run.json"), summary)
    print("[Pixabay Collector] 本次結果：" + json.dumps(summary, ensure_ascii=False))
    return summary

def main():
    parser = argparse.ArgumentParser(description="Pixabay B-roll asset collector")
    parser.add_argument("--keywords", default=DEFAULT_KEYWORDS)
    parser.add_argument("--query-limit", type=int, default=4)
    parser.add_argument("--max-assets", type=int, default=4)
    parser.add_argument("--orientation", choices=("horizontal", "vertical", "auto"), default="horizontal")
    args = parser.parse_args()
    orientation = args.orientation
    if orientation == "auto":
        # 排程每天多次：UTC 小時決定橫/直，確保 9:16 直式素材
        # 持續累積（Shorts 用），不靠人工派送。
        import datetime
        orientation = ("vertical" if datetime.datetime.now(
            datetime.timezone.utc).hour % 12 >= 6 else "horizontal")
    collect(args.keywords, args.query_limit, args.max_assets, orientation)


if __name__ == "__main__":
    main()
