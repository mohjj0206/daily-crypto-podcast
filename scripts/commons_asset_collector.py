"""Collect license-vetted Wikimedia Commons photographs into the encrypted media library."""
import argparse
import json
import os
import re
import sys
import tempfile
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import media_asset_library
from media.broll_visual_relevance import score_image_relevance

API = "https://commons.wikimedia.org/w/api.php"
LICENSE_URL = "https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia"
MODEL_ID = "open_clip:ViT-B-32:laion2b_s34b_b79k"
ALLOWED_LICENSES = (
    "cc0", "cc by 1.0", "cc by 2.0", "cc by 2.5", "cc by 3.0",
    "cc by 4.0", "cc by-sa 1.0", "cc by-sa 2.0", "cc by-sa 2.5",
    "cc by-sa 3.0", "cc by-sa 4.0", "public domain",
)


def _api(params):
    query = urllib.parse.urlencode({"format": "json", "formatversion": 2, **params})
    request = urllib.request.Request(
        API + "?" + query,
        headers={"User-Agent": "DailyCryptoPodcastMediaBot/1.0 (Wikimedia Commons asset research)"},
    )
    with urllib.request.urlopen(request, timeout=25) as response:
        return json.loads(response.read().decode("utf-8"))


def _license(metadata):
    short = str((metadata or {}).get("LicenseShortName", {}).get("value") or "").strip()
    normalized = re.sub(r"\s+", " ", short.lower())
    if not any(normalized.startswith(item) for item in ALLOWED_LICENSES):
        return None
    if "noncommercial" in normalized or "no derivatives" in normalized or "nd" == normalized[-2:]:
        return None
    return short


def search_commons(query, limit=12):
    payload = _api({
        "action": "query",
        "generator": "search",
        "gsrsearch": "filetype:bitmap " + query,
        "gsrnamespace": 6,
        "gsrlimit": max(1, min(int(limit), 30)),
        "prop": "imageinfo",
        "iiprop": "url|extmetadata|size",
        "iiurlwidth": 1600,
    })
    pages = (payload.get("query") or {}).get("pages") or []
    return pages if isinstance(pages, list) else list(pages.values())


def _download(url, path):
    request = urllib.request.Request(url, headers={"User-Agent": "DailyCryptoPodcastMediaBot/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response, open(path, "wb") as target:
        target.write(response.read())
    return os.path.isfile(path) and 0 < os.path.getsize(path) <= media_asset_library.MAX_SINGLE_ASSET_BYTES


def register_pinned_photos():
    """Register hand-prepared pinned real photos into the media library.

    Local files only (assets/pinned_photos/manifest.json) — no network —
    so the manual-prep pool is present in the library before any render.
    """
    records = media_asset_library.register_pinned_photos()
    summary = {
        "provider": "Wikimedia Commons (pinned hand-prepared)",
        "registered": [
            {
                "pinned_id": record.get("pinned_id"),
                "title": record.get("title"),
                "license": record.get("license"),
                "creator": record.get("creator"),
                "source_url": record.get("source_url"),
            }
            for record in records
        ],
    }
    print("[Commons] pinned 手動備料照片已註冊：" + json.dumps(summary, ensure_ascii=False))
    return summary


def collect(keywords_path, max_assets=8):
    with open(keywords_path, "r", encoding="utf-8") as handle:
        groups = json.load(handle).get("groups", [])
    existing = {
        str(item.get("source_id") or "")
        for item in media_asset_library._read_records()
        if item.get("provider") == "Wikimedia Commons"
    }
    pinned = register_pinned_photos()
    # 群組輪替：依日期+小時偏移起點，每天多次收集覆蓋不同主題，
    # 不重複收同一組（Mo 2026-12-18）。
    import datetime as _dt
    _now = _dt.datetime.now(_dt.timezone.utc)
    if groups:
        _start = (_now.timetuple().tm_yday * 4 + _now.hour // 6) % len(groups)
        groups = groups[_start:] + groups[:_start]
    collected, rejected, queries = [], 0, []
    total_limit = max(1, int(max_assets))
    per_group_limit = max(1, (total_limit + max(1, len(groups)) - 1) // max(1, len(groups)))
    for group in groups:
        group_name = str(group.get("name") or "general")
        group_collected = 0
        for query in group.get("queries") or []:
            if len(collected) >= total_limit or group_collected >= per_group_limit:
                break
            queries.append(query)
            try:
                pages = search_commons(query)
            except Exception as error:
                print(f"[Commons] 搜尋失敗 {query}: {type(error).__name__}")
                continue
            for page in pages:
                if len(collected) >= total_limit or group_collected >= per_group_limit:
                    break
                info = ((page.get("imageinfo") or [{}])[0])
                meta = info.get("extmetadata") or {}
                license_name = _license(meta)
                source_id = "commons:" + str(page.get("pageid") or "")
                if not license_name or source_id in existing:
                    rejected += 1
                    continue
                # 解析度下限（Mo 2026-12-18）：寬<1280 不入庫
                if int(info.get("width") or 0) < 1280:
                    rejected += 1
                    continue
                image_url = info.get("thumburl") or info.get("url") or ""
                source_url = "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(str(page.get("title") or "").replace(" ", "_"))
                creator = str(meta.get("Artist", {}).get("value") or "")
                creator = re.sub(r"<[^>]+>", "", creator).strip()
                try:
                    with tempfile.TemporaryDirectory(prefix="commons_asset_") as temp:
                        image_path = os.path.join(temp, "commons.jpg")
                        if not _download(image_url, image_path):
                            rejected += 1
                            continue
                        visual = score_image_relevance(image_path, query)
                        if not visual.get("accepted"):
                            rejected += 1
                            print(f"[Commons] 視覺關聯未通過：{query} / {page.get('title')}")
                            continue
                        record = media_asset_library.register_asset_file(
                            image_path, media_type="image", provider="Wikimedia Commons",
                            source_id=source_id, title=str(page.get("title") or query),
                            creator=creator, source_url=source_url, search_query=query,
                            tags=str(page.get("title") or query), orientation="horizontal",
                            license_name=license_name, license_url=LICENSE_URL,
                            license_status="commercial_allowed_with_restrictions",
                            attribution_required=not license_name.lower().startswith("cc0"),
                            auto_reuse=True, editorial_group=group_name,
                        )
                        if record:
                            media_asset_library.set_visual_screening(record, query, visual, MODEL_ID)
                            collected.append({
                                "title": page.get("title"), "query": query,
                                "creator": creator, "license": license_name,
                                "source_url": source_url, "visual_score": visual.get("score"),
                            })
                            existing.add(source_id)
                            group_collected += 1
                            print(f"[Commons] 已收錄：{page.get('title')} / {license_name}")
                except Exception as error:
                    rejected += 1
                    print(f"[Commons] 素材處理失敗：{type(error).__name__}: {error}")
        if len(collected) >= total_limit:
            break
    media_asset_library.prune_library()
    summary = {"provider": "Wikimedia Commons", "queries": queries,
               "collected": collected, "rejected": rejected,
               "pinned_hand_prepared": pinned.get("registered", [])}
    output = os.path.join(media_asset_library.ROOT, "commons_collector_last_run.json")
    os.makedirs(os.path.dirname(output), exist_ok=True)
    with open(output, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
    print("[Commons] 採集摘要：" + json.dumps(summary, ensure_ascii=False))
    return summary


def collect_for_entities(text="", *, title="", author="", title_original="", max_assets=12):
    """從文字／書目資料抽取人物、書籍、特定建築物，並透過維基百科與 Wikimedia Commons 採集授權素材。"""
    from scripts.wiki_entity_assets import collect_wiki_entity_assets, extract_named_entities
    entities = extract_named_entities(
        text, title=title, author=author, title_original=title_original, max_entities=max(12, int(max_assets) * 2)
    )
    if not entities:
        return {"provider": "Wikipedia/Wikimedia Commons", "entity_count": 0, "collected": [], "rejected": 0}
    return collect_wiki_entity_assets(entities, max_assets=max_assets, score_visual=True)


def main():
    parser = argparse.ArgumentParser(description="License-vetted Wikimedia Commons photo collector")
    parser.add_argument("--keywords", default="assets/commons_photo_keywords.json")
    parser.add_argument("--max-assets", type=int, default=8)
    parser.add_argument("--text-file", default="", help="從指定文字／腳本抽取人名、書名與特定建築並自維基百科採集")
    parser.add_argument("--scan-catalog", action="store_true", help="掃描 episodes/catalog.json 書籍與作者並自維基百科採集")
    args = parser.parse_args()
    if args.text_file:
        with open(args.text_file, "r", encoding="utf-8-sig") as handle:
            collect_for_entities(handle.read(), max_assets=args.max_assets)
    elif args.scan_catalog:
        from scripts.book_deep_dive_catalog import load_catalog
        from scripts.wiki_entity_assets import collect_wiki_entity_assets, extract_named_entities
        all_entities = []
        for ep in load_catalog():
            all_entities.extend(extract_named_entities(
                "",
                title=str(ep.get("title_zh") or ""),
                title_original=str(ep.get("title_original") or ""),
                author=str(ep.get("author") or ""),
                max_entities=6,
            ))
        collect_wiki_entity_assets(all_entities, max_assets=args.max_assets, score_visual=True)
    else:
        collect(args.keywords, args.max_assets)


if __name__ == "__main__":
    main()
