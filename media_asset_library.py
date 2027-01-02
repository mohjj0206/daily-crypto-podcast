"""Reusable, license-aware media asset library for automated video production.

Binary assets live only in the runner's working directory and are persisted by the
workflows as an encrypted GitHub Actions cache. Metadata travels with each asset.
Never commit downloaded stock-media binaries into this public repository.
"""
import hashlib
import json
import os
import random
import re
import shutil
import time
from media import broll_budget
import urllib.parse
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.join("assets", "media_library")
FILES = os.path.join(ROOT, "files")
CATALOG = os.path.join(ROOT, "catalog")
MAX_LIBRARY_BYTES = 250 * 1024 * 1024
MAX_SINGLE_ASSET_BYTES = 12 * 1024 * 1024
GENERIC = {
    "a", "an", "the", "and", "for", "with", "from", "into", "over", "under",
    "video", "image", "footage", "background", "stock", "free", "clip",
    "crypto", "cryptocurrency", "finance", "financial", "business", "technology",
    "digital",
}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _tokens(value):
    text = str(value or "").lower().replace("_", " ").replace("-", " ")
    return {
        token for token in re.findall(r"[a-z0-9]+", text)
        if len(token) >= 2 and token not in GENERIC
    }


def _ensure_dirs():
    os.makedirs(FILES, exist_ok=True)
    os.makedirs(CATALOG, exist_ok=True)


def _record_path(asset_key):
    return os.path.join(CATALOG, f"{asset_key}.json")


# The catalog is immutable between writes during one production process. Keep its
# parsed records in memory so each scene/reel does not reopen every JSON file.
_catalog_cache = {}


def _catalog_signature():
    try:
        stat = os.stat(CATALOG)
        return (stat.st_mtime_ns, stat.st_ino)
    except OSError:
        return None


def _invalidate_catalog_cache():
    _catalog_cache.pop(os.path.abspath(CATALOG), None)


def _read_records():
    _ensure_dirs()
    cache_key = os.path.abspath(CATALOG)
    signature = _catalog_signature()
    cached = _catalog_cache.get(cache_key)
    if cached and cached.get("signature") == signature:
        return cached["records"]

    records = []
    for name in os.listdir(CATALOG):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(CATALOG, name), "r", encoding="utf-8") as handle:
                record = json.load(handle)
            if isinstance(record, dict) and record.get("asset_key"):
                records.append(record)
        except (OSError, ValueError, TypeError):
            continue
    _catalog_cache[cache_key] = {
        "signature": _catalog_signature(),
        "records": records,
    }
    return records


def _write_record(record):
    _ensure_dirs()
    path = _record_path(record["asset_key"])
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(record, handle, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(temporary, path)

    cached = _catalog_cache.get(os.path.abspath(CATALOG))
    if cached:
        records = cached["records"]
        for index, existing in enumerate(records):
            if existing.get("asset_key") == record["asset_key"]:
                records[index] = record
                break
        else:
            records.append(record)
        cached["signature"] = _catalog_signature()


def get_visual_screening(record, query, model_id):
    """Return a persisted visual-screening result for the same asset/model/query."""
    asset_key = str((record or {}).get("asset_key") or "")
    if not asset_key:
        return None
    query_key = re.sub(r"\s+", " ", str(query or "")).strip().lower()
    digest = hashlib.sha256((str(model_id or "") + "|" + query_key).encode("utf-8")).hexdigest()[:24]
    stored = (record or {}).get("visual_screening") or {}
    item = stored.get(digest) if isinstance(stored, dict) else None
    if not isinstance(item, dict) or item.get("model") != model_id:
        return None
    result = item.get("result")
    return dict(result) if isinstance(result, dict) else None


def set_visual_screening(record, query, result, model_id=None):
    """Persist CLIP screening so later episodes do not decode and score the same asset again."""
    asset_key = str((record or {}).get("asset_key") or "")
    if not asset_key or not isinstance(result, dict) or not result.get("available"):
        return False
    query_key = re.sub(r"\s+", " ", str(query or "")).strip().lower()
    model = str(model_id or result.get("model") or "")
    digest = hashlib.sha256((model + "|" + query_key).encode("utf-8")).hexdigest()[:24]
    # The asset key maps directly to one catalog record. Avoid scanning and
    # JSON-decoding the entire library for every candidate's CLIP evidence write.
    current = None
    try:
        with open(_record_path(asset_key), "r", encoding="utf-8") as handle:
            stored = json.load(handle)
        if isinstance(stored, dict) and stored.get("asset_key") == asset_key:
            current = stored
    except (OSError, ValueError, TypeError):
        current = None
    if not current:
        current = dict(record)
    screening = current.get("visual_screening")
    if not isinstance(screening, dict):
        screening = {}
    screening[digest] = {
        "query": query_key,
        "model": model,
        "result": dict(result),
        "updated_at": _now(),
    }
    if len(screening) > 12:
        ordered = sorted(
            screening.items(),
            key=lambda pair: str(pair[1].get("updated_at") or ""),
            reverse=True,
        )[:12]
        screening = dict(ordered)
    current["visual_screening"] = screening
    _write_record(current)
    # Keep the caller's in-memory catalog snapshot coherent for subsequent
    # queries in the same reel; otherwise it may rescore this asset needlessly.
    if isinstance(record, dict):
        record["visual_screening"] = screening
    return True


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def register_asset_file(
    source_path,
    *,
    media_type,
    provider,
    source_id="",
    title="",
    creator="",
    source_url="",
    search_query="",
    tags=None,
    orientation="",
    duration_seconds=None,
    license_name="",
    license_url="",
    license_status="review_required",
    attribution_required=None,
    auto_reuse=True,
    editorial_group="",
    hand_prepared=False,
    pinned_id="",
    broll_metadata=None,
):
    """Copy a vetted/derived asset into the library and write its license record."""
    if not source_path or not os.path.isfile(source_path):
        return None
    size = os.path.getsize(source_path)
    if size <= 0 or size > MAX_SINGLE_ASSET_BYTES:
        print(f"[Asset Library] 略過超出單檔大小限制的素材：{os.path.basename(source_path)} ({size} bytes)")
        return None
    digest = _sha256_file(source_path)
    asset_key = digest[:32]
    records = _read_records()
    for record in records:
        if record.get("asset_key") == asset_key or (
            source_id and record.get("source_id") == str(source_id)
            and record.get("media_type") == media_type
            and record.get("orientation") == orientation
        ):
            record["keywords"] = sorted(set(record.get("keywords") or []) | _tokens(search_query))
            record["tag_tokens"] = sorted(set(record.get("tag_tokens") or []) | _tokens(tags))
            if editorial_group:
                record["editorial_group"] = str(editorial_group)
            if hand_prepared:
                record["hand_prepared"] = True
            if pinned_id:
                record["pinned_id"] = str(pinned_id)
            if isinstance(broll_metadata, dict):
                record["broll"] = broll_metadata
            if search_query and search_query not in (record.get("search_query") or ""):
                record["search_query"] = ", ".join(filter(None, [record.get("search_query", ""), search_query]))
            try:
                from media.asset_tags import enrich_record
                enrich_record(record)
            except Exception:
                pass
            _write_record(record)
            return record
    extension = os.path.splitext(source_path)[1].lower() or (".mp4" if media_type == "video" else ".bin")
    relative = os.path.join("files", f"{asset_key}{extension}")
    destination = os.path.join(ROOT, relative)
    os.makedirs(os.path.dirname(destination), exist_ok=True)
    shutil.copy2(source_path, destination)
    record = {
        "schema_version": 1,
        "asset_key": asset_key,
        "sha256": digest,
        "media_type": str(media_type),
        "relative_path": relative.replace(os.sep, "/"),
        "file_size_bytes": size,
        "provider": str(provider or "unknown"),
        "source_id": str(source_id or ""),
        "title": str(title or ""),
        "creator": str(creator or ""),
        "source_url": str(source_url or ""),
        "search_query": str(search_query or ""),
        "keywords": sorted(_tokens(search_query)),
        "tags": str(tags or ""),
        "tag_tokens": sorted(_tokens(tags)),
        "editorial_group": str(editorial_group or ""),
        "orientation": str(orientation or ""),
        "duration_seconds": duration_seconds,
        "license": str(license_name or "未確認"),
        "license_url": str(license_url or ""),
        "license_status": str(license_status or "review_required"),
        "attribution_required": attribution_required,
        "auto_reuse": bool(auto_reuse),
        "hand_prepared": bool(hand_prepared),
        "pinned_id": str(pinned_id or ""),
        "first_saved_at": _now(),
        "last_used_at": "",
        "usage_count": 0,
        "broll": broll_metadata if isinstance(broll_metadata, dict) else {},
    }
    try:
        from media.asset_tags import enrich_record
        enrich_record(record)
    except Exception:
        pass
    _write_record(record)
    prune_library()
    print(f"[Asset Library] 已收錄 {media_type}：{search_query or title or asset_key} ({size // 1024} KB)")
    return record


def register_asset_bytes(data, *, extension=".png", **metadata):
    """Persist an image/icon byte string with the same provenance and license record."""
    if not data:
        return None
    _ensure_dirs()
    temporary = os.path.join(ROOT, f".incoming-{time.time_ns()}{extension}")
    try:
        with open(temporary, "wb") as handle:
            handle.write(data)
        return register_asset_file(temporary, media_type=metadata.pop("media_type", "image"), **metadata)
    finally:
        try:
            os.remove(temporary)
        except OSError:
            pass


def find_assets_many(queries, *, media_type="video", orientation="", limit=50, include_restricted=False):
    """Find matches for multiple search phrases with one catalog scan.

    This preserves the same per-query scoring and ordering as find_assets(), while
    avoiding a full metadata-directory scan once for every phrase in a B-roll reel.
    """
    query_tokens = {}
    for query in queries or []:
        key = str(query or "")
        tokens = _tokens(key)
        if key and (tokens or any("\u4e00" <= ch <= "\u9fff" for ch in key)):
            query_tokens[key] = tokens or {"zh"}
    results = {key: [] for key in query_tokens}
    if not results:
        return results

    for record in _read_records():
        if record.get("media_type") != media_type:
            continue
        if orientation and record.get("orientation") not in ("", orientation):
            continue
        if not record.get("auto_reuse", True):
            continue
        if not include_restricted and record.get("license_status") in ("blocked", "review_required"):
            continue
        path = os.path.join(ROOT, record.get("relative_path", ""))
        if not os.path.isfile(path):
            continue
        # Search provenance is deliberately excluded: only descriptive metadata
        # may prove relevance, preventing feedback loops from prior search terms.
        stored = set(record.get("tag_tokens") or []) | _tokens(record.get("tags")) | _tokens(record.get("title"))
        item_base = dict(record)
        item_base["path"] = path
        for key, tokens in query_tokens.items():
            overlap = len(tokens.intersection(stored))
            # 中文旁白直接命中 tags_zh（Mo 2026-12-18 中英文標籤）
            zh_hits = [t for t in record.get("tags_zh") or []
                       if len(str(t)) >= 2 and str(t) in key]
            if zh_hits:
                overlap += len(zh_hits)
            if not overlap:
                continue
            score = overlap / max(1, len(tokens))
            if score < 0.30:
                continue
            item = dict(item_base)
            item["match_score"] = round(score, 3)
            results[key].append(item)

    result_limit = max(1, int(limit))
    for matches in results.values():
        matches.sort(key=lambda item: (-item["match_score"], int(item.get("usage_count") or 0), item.get("last_used_at") or ""))
        del matches[result_limit:]
    return results


def find_assets(query, *, media_type="video", orientation="", limit=50, include_restricted=False):
    """Find assets by keyword/tag similarity; return strongest matches, not first-in-list."""
    return find_assets_many(
        [query], media_type=media_type, orientation=orientation,
        limit=limit, include_restricted=include_restricted,
    ).get(str(query or ""), [])


def pick_assets(query, *, media_type="video", orientation="", count=1, exclude_keys=None):
    """Randomly rotate among relevant cached assets, avoiding repeats within one episode.

    Mo 2026-12-28：14 天冷卻跨集不重用（帳本 recent 硬排除，
    池子見底才降級放行並 log）；選中即寫回帳本。
    """
    excluded = set(exclude_keys or [])
    all_candidates = [
        item for item in find_assets(query, media_type=media_type, orientation=orientation, limit=100)
        if item.get("asset_key") not in excluded
    ]
    candidates = all_candidates
    try:
        from media.material_ledger import recent_asset_ids
        recent = recent_asset_ids()
        fresh = [i for i in all_candidates
                 if str(i.get("asset_key")) not in recent
                 and str(i.get("asset_id") or "") not in recent]
        if fresh:
            candidates = fresh
        elif all_candidates:
            print("[MaterialLedger] 冷卻池見底，降級放行近期素材"
                  f"（query={query}）")
    except Exception as _e:
        print(f"[MaterialLedger] 冷卻檢查略過：{_e}")
    if not candidates:
        return []
    best_score = candidates[0]["match_score"]
    pool = [item for item in candidates if item["match_score"] >= best_score - 0.15]
    random.shuffle(pool)
    selected = pool[:max(1, int(count))]
    for item in selected:
        item["last_used_at"] = _now()
        item["usage_count"] = int(item.get("usage_count") or 0) + 1
        _write_record(item)
    try:
        from media.material_ledger import record_usage
        record_usage([i.get("asset_id") or i.get("asset_key")
                      for i in selected])
    except Exception as _e:
        print(f"[MaterialLedger] 帳本寫回失敗：{_e}")
        raise
    return selected



def mark_asset_used(record):
    """Update last-used timestamp and usage count for a just-selected asset.

    同時寫入素材使用帳本（影片ID <-> 素材ID，Mo 2026-12-18）；
    VIDEO_ID 環境變數由製片流程帶入，未設不擋片。
    """
    if not record or not record.get("asset_key"):
        return
    record["last_used_at"] = _now()
    record["usage_count"] = int(record.get("usage_count") or 0) + 1
    try:
        from media.asset_tags import enrich_record
        enrich_record(record)
        from media.video_registry import record_asset_usage
        record_asset_usage(record.get("asset_id"))
    except Exception:
        pass
    from media.material_ledger import record_usage
    record_usage([record.get("asset_id") or record.get("asset_key")])
    _write_record(record)

def prune_library(max_bytes=MAX_LIBRARY_BYTES):
    """Keep the reusable pool bounded; evict least-recently-used assets first."""
    records = _read_records()
    total = sum(
        int(record.get("file_size_bytes") or 0)
        for record in records
        if os.path.isfile(os.path.join(ROOT, record.get("relative_path", "")))
    )
    if total <= max_bytes:
        return 0
    records.sort(key=lambda item: item.get("last_used_at") or item.get("first_saved_at") or "")
    removed = 0
    for record in records:
        if total <= max_bytes:
            break
        path = os.path.join(ROOT, record.get("relative_path", ""))
        try:
            size = os.path.getsize(path)
            os.remove(path)
            os.remove(_record_path(record["asset_key"]))
            total -= size
            removed += 1
        except OSError:
            continue
    if removed:
        cached = _catalog_cache.get(os.path.abspath(CATALOG))
        if cached:
            remaining = {item.get("asset_key") for item in records if os.path.isfile(
                os.path.join(ROOT, item.get("relative_path", ""))
            )}
            cached["records"][:] = [
                item for item in cached["records"] if item.get("asset_key") in remaining
            ]
            cached["signature"] = _catalog_signature()
        print(f"[Asset Library] 容量管理：移除 {removed} 個最久未使用素材，保留上限 {max_bytes // (1024 * 1024)} MB。")
    return removed



# ── Hand-prepared (pinned) real photographs ─────────────────────────────
# Mo's standing rule: materials are prepared before the render and the
# render only assembles them. Round 6 still reported manual-prep 0.0s and
# zero real person/event photos (a stranger's face for the Saylor segment,
# a coin plate for the Senate segment) because nothing hand-prepared was
# ever pinned into the pool the renderer reads. Pinned photos live in the
# repo under assets/pinned_photos/ with a provenance manifest (source URL,
# license, author, sha256); registration copies them into the media
# library flagged hand_prepared so audit can count manual-prep seconds.
PINNED_PHOTOS_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "assets", "pinned_photos"
)
PINNED_MANIFEST = os.path.join(PINNED_PHOTOS_DIR, "manifest.json")


def load_pinned_photos(manifest_path=None, *, check_files=True):
    """Return pinned-photo manifest entries (file present unless check_files=False)."""
    path = manifest_path or PINNED_MANIFEST
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return []
    base = os.path.dirname(os.path.abspath(path))
    entries = []
    for entry in payload.get("photos") or []:
        if not isinstance(entry, dict) or not entry.get("pinned_id"):
            continue
        file_path = os.path.join(base, str(entry.get("file") or ""))
        if check_files and not os.path.isfile(file_path):
            continue
        item = dict(entry)
        item["path"] = file_path
        entries.append(item)
    return entries


def register_pinned_photos(manifest_path=None):
    """Register every pinned photo into the library (idempotent).

    Returns the library records. Registration is local file copying only —
    no network — so it is safe inside the local-only render.
    """
    records = []
    for entry in load_pinned_photos(manifest_path):
        clip_queries = [str(q) for q in entry.get("clip_queries") or [] if str(q).strip()]
        tags = " ".join(
            [str(entry.get("entity") or ""), str(entry.get("entity_zh") or "")]
            + [str(a) for a in entry.get("aliases") or []]
            + clip_queries
        )
        record = register_asset_file(
            entry["path"],
            media_type="image",
            provider=str(entry.get("provider") or "Wikimedia Commons"),
            source_id=str(entry.get("source_id") or f"pinned:{entry['pinned_id']}"),
            title=str(entry.get("entity") or entry["pinned_id"]),
            creator=str(entry.get("creator") or ""),
            source_url=str(entry.get("source_url") or ""),
            search_query=clip_queries[0] if clip_queries else str(entry.get("entity") or ""),
            tags=tags,
            orientation="horizontal",
            license_name=str(entry.get("license") or ""),
            license_url=str(entry.get("license_url") or ""),
            license_status="commercial_allowed_with_restrictions",
            attribution_required=bool(entry.get("attribution_required")),
            auto_reuse=True,
            editorial_group="pinned_hand_prepared",
            hand_prepared=True,
            pinned_id=str(entry["pinned_id"]),
        )
        if record:
            records.append(record)
    return records


def _pinned_alias_matches(text, alias):
    alias = str(alias or "").strip().lower()
    if not alias:
        return False
    if alias.isascii():
        return bool(re.search(
            rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", text
        ))
    return alias in text


def match_pinned_photo(text_or_queries, manifest_path=None):
    """Return the pinned manifest entry named by the text/queries, or None.

    Longest alias wins so 「紐約聯準會」 beats a shorter generic alias and
    「digital asset legislation」 (Senate scene query) maps to the Capitol
    photo instead of generic stock.
    """
    if isinstance(text_or_queries, (list, tuple)):
        text = " ; ".join(str(value or "") for value in text_or_queries)
    else:
        text = str(text_or_queries or "")
    text = text.lower()
    if not text.strip():
        return None
    best = None
    best_len = -1
    # Alias matching must not touch the filesystem: it runs for every scene.
    for entry in load_pinned_photos(manifest_path, check_files=False):
        for alias in entry.get("aliases") or []:
            if _pinned_alias_matches(text, alias) and len(str(alias)) > best_len:
                best = entry
                best_len = len(str(alias))
    return best


def find_pinned_photo(text_or_queries, *, exclude_keys=None, exclude_source_ids=None):
    """Library record (+ pinned entry) for the named entity, or None.

    Registers the pinned pool on first use. The returned record carries
    hand_prepared/pinned_id and the manifest entry under "_pinned_entry"
    (aliases, CLIP queries, provenance) for the caller's scoring/audit.
    """
    entry = match_pinned_photo(text_or_queries)
    if not entry:
        return None
    excluded_keys = {str(v) for v in (exclude_keys or []) if str(v)}
    excluded_sources = {str(v) for v in (exclude_source_ids or []) if str(v)}
    if str(entry.get("source_id") or "") in excluded_sources:
        return None
    register_pinned_photos()
    for record in _read_records():
        if str(record.get("pinned_id") or "") != str(entry["pinned_id"]):
            continue
        if str(record.get("asset_key") or "") in excluded_keys:
            return None
        path = os.path.join(ROOT, record.get("relative_path", ""))
        if not os.path.isfile(path):
            return None
        item = dict(record)
        item["path"] = path
        item["_pinned_entry"] = entry
        return item
    return None


def fetch_pixabay_image(
    keywords, *, orientation="", image_types=("photo",),
    cache_dir="assets/image_cache", exclude_keys=None, exclude_source_ids=None,
):
    """優先重用已審核的 Pixabay／Wikimedia 真實照片，再補抓 Pixabay。"""
    queries = [str(keywords)] if isinstance(keywords, str) else list(keywords or [])
    queries = [str(value).strip() for value in queries if str(value).strip()]
    valid_types = ("photo",)
    if not queries or not valid_types:
        return None
    from media.broll_visual_relevance import (
        score_image_relevance, is_image_score_cached, normalise_visual_evidence,
    )
    from media.broll_query import score_editor_keyword_match
    from media.broll_constants import is_rejected_asset

    excluded_keys = {str(value) for value in (exclude_keys or []) if str(value)}
    excluded_sources = {str(value) for value in (exclude_source_ids or []) if str(value)}
    for query in queries[:2]:
        # Reuse vetted cached photos, but never reuse one already assigned in this episode.
        cached = [
            item for item in pick_assets(
                query, media_type="image", orientation=orientation, count=12,
                exclude_keys=excluded_keys,
            )
            if (
                str(item.get("media_type") or "") == "image"
                and str(item.get("source_id") or "") not in excluded_sources
                and (
                    (
                        str(item.get("provider") or "").lower() == "pixabay"
                        and str(item.get("source_id") or "").startswith("pixabay-image:photo:")
                    )
                    or (
                        str(item.get("provider") or "").lower() == "wikimedia commons"
                        and str(item.get("source_id") or "").startswith("commons:")
                    )
                )
            )
        ]
        for item in cached:
            # 黑名單優先：驗收已拒的圖片不得再進片（第五輪：本函式是
            # Special Topic／topic-art 路徑的直接入口，不經 broll_engine
            # 的攔截，所以這裡自己查；本地優先的 Daily 路徑不走這裡）。
            if is_rejected_asset(
                item.get("source_id"), item.get("source_url"), item.get("path")
            ):
                print(f"[Asset Library] 圖片已在黑名單，跳過：{os.path.basename(item['path'])}")
                continue
            # Editor rule first, then the single 0.22 CLIP gate (persisted
            # evidence is re-judged; the old 0.10 "wholly unrelated" veto
            # admitted 0.10–0.22 weak matches).
            keyword = score_editor_keyword_match(item, [query])
            if not keyword.get("accepted"):
                continue
            model_id = "open_clip:ViT-B-32:laion2b_s34b_b79k"
            evidence = get_visual_screening(item, query, model_id)
            if evidence is None:
                if not is_image_score_cached(item["path"], query):
                    allowed, reason, snapshot = broll_budget.reserve("image_scores")
                    if not allowed:
                        print(f"[Asset Library] 圖片視覺驗證額度已用完：{reason}")
                        return None
                evidence = score_image_relevance(item["path"], query)
            checked = normalise_visual_evidence(evidence, prescreen=True)
            if evidence is not None and evidence.get("available"):
                # 存正規化後的證據（0.22 門檻），不讓舊門檻分數繼續流傳。
                set_visual_screening(item, query, checked, model_id)
            if not checked.get("available") or not checked.get("accepted"):
                print(f"[Asset Library] 圖片未過預篩視覺門檻 0.235（CLIP {checked.get('score')}），跳過：{query} -> {os.path.basename(item['path'])}")
                continue
            print(f"[Asset Library] 命中語意驗證圖片：{query} -> {os.path.basename(item['path'])}")
            return item["path"]

    api_key = (os.environ.get("PIXABAY_API_KEY") or "").strip()
    if not api_key:
        print("[Asset Library] 圖片素材庫沒有命中，且未設定 PIXABAY_API_KEY。")
        return None
    os.makedirs(cache_dir, exist_ok=True)
    for query in queries[:2]:
        if broll_budget.exhausted("image_api_requests"):
            print("[Asset Library] 本集 Pixabay 圖片搜尋額度已用完，改用原生動態背景。")
            return None
        query_tokens = _tokens(query)
        for image_type in valid_types:
            if broll_budget.exhausted("image_api_requests"):
                return None
            params = {"key": api_key, "q": query, "image_type": image_type,
                      "safesearch": "true", "per_page": 30, "page": random.randint(1, 5)}
            if orientation in ("horizontal", "vertical"):
                params["orientation"] = orientation
            url = "https://pixabay.com/api/?" + urllib.parse.urlencode(params)
            try:
                allowed_image, image_reason, image_snapshot = broll_budget.reserve("image_api_requests")
                if not allowed_image:
                    print(f"[Asset Library] Pixabay 圖片搜尋停止：{image_reason}")
                    return None
                request = urllib.request.Request(url, headers={"User-Agent": "daily-crypto-podcast/1.0"})
                with urllib.request.urlopen(request, timeout=12) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                hits = list(payload.get("hits") or [])
                random.shuffle(hits)
            except Exception as error:
                print(f"[Asset Library] Pixabay {image_type} 搜尋失敗：{type(error).__name__}")
                continue
            for hit in hits:
                candidate_source_id = f"pixabay-image:{image_type}:{hit.get('id')}"
                if candidate_source_id in excluded_sources:
                    continue
                if is_rejected_asset(
                    candidate_source_id, hit.get("pageURL"), None
                ):
                    print(f"[Asset Library] Pixabay 圖片已在黑名單，跳過：{candidate_source_id}")
                    continue
                hit_tags = str(hit.get("tags") or "")
                keyword = score_editor_keyword_match(
                    {"title": hit_tags, "tags": hit_tags, "creator": hit.get("user")},
                    [query],
                )
                if not keyword.get("accepted"):
                    continue
                image_url = hit.get("largeImageURL") or hit.get("webformatURL")
                if not image_url:
                    continue
                extension = os.path.splitext(urllib.parse.urlparse(image_url).path)[1].lower()
                if extension not in (".jpg", ".jpeg", ".png", ".webp"):
                    extension = ".jpg"
                temporary = os.path.join(cache_dir, f"pixabay_{image_type}_{hit.get('id', time.time_ns())}{extension}")
                try:
                    allowed, reason, snapshot = broll_budget.reserve("downloads")
                    if not allowed:
                        print(f"[Asset Library] Pixabay 圖片下載停止：{reason}")
                        return None
                    request = urllib.request.Request(image_url, headers={"User-Agent": "daily-crypto-podcast/1.0"})
                    with urllib.request.urlopen(request, timeout=20) as response:
                        raw = response.read()
                    if not raw:
                        continue
                    with open(temporary, "wb") as handle:
                        handle.write(raw)
                    allowed, reason, snapshot = broll_budget.reserve("image_scores")
                    if not allowed:
                        print(f"[Asset Library] 圖片視覺驗證額度已用完：{reason}")
                        return None
                    evidence = score_image_relevance(temporary, query)
                    checked = normalise_visual_evidence(evidence, prescreen=True)
                    if not checked.get("available") or not checked.get("accepted"):
                        print(f"[Asset Library] 拒絕未過預篩視覺門檻 0.235 的 {image_type}（CLIP {checked.get('score')}）：{hit.get('tags', '')}")
                        continue
                    record = register_asset_file(
                        temporary, media_type="image", provider="Pixabay",
                        source_id=f"pixabay-image:{image_type}:{hit.get('id')}",
                        title=str(hit.get("tags") or query), creator=str(hit.get("user") or ""),
                        source_url=str(hit.get("pageURL") or ""), search_query=query,
                        tags=str(hit.get("tags") or ""), orientation=orientation,
                        duration_seconds=None, license_name="Pixabay Content License",
                        license_url="https://pixabay.com/service/license/",
                        license_status="commercial_allowed_with_restrictions",
                        attribution_required=False, auto_reuse=True,
                    )
                    if record:
                        set_visual_screening(
                            record, query, checked,
                            "open_clip:ViT-B-32:laion2b_s34b_b79k",
                        )
                        mark_asset_used(record)
                        print(f"[Asset Library] 已採用 Pixabay {image_type}：{query} (CLIP {checked.get('score')})")
                        return os.path.join(ROOT, record["relative_path"])
                except Exception as error:
                    print(f"[Asset Library] Pixabay 圖片下載／驗證失敗：{type(error).__name__}")
                finally:
                    try:
                        os.remove(temporary)
                    except OSError:
                        pass
    return None


def library_stats():
    records = _read_records()
    return {
        "assets": len(records),
        "videos": sum(1 for item in records if item.get("media_type") == "video"),
        "images": sum(1 for item in records if item.get("media_type") == "image"),
        "bytes": sum(int(item.get("file_size_bytes") or 0) for item in records),
    }
