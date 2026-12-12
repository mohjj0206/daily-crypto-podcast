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
from media.broll_query import (
    domain_mismatch_reason,
    is_banned_pixabay_asset_id,
    sanitize_pixabay_query,
    score_editor_keyword_match,
)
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
            if search_query and search_query not in (record.get("search_query") or ""):
                record["search_query"] = ", ".join(filter(None, [record.get("search_query", ""), search_query]))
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
        "first_saved_at": _now(),
        "last_used_at": "",
        "usage_count": 0,
    }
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
        if key and tokens:
            query_tokens[key] = tokens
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
        # F4／共用化 E7：素材庫重用路徑以前繞過編輯器關鍵字否決（broll_engine
        # 的兩條 B-roll 路徑有逐筆否決，但 find_assets 的呼叫端——topic_art、
        # wiki_entity_assets、book curation、special_topic——完全沒過否決，
        # 醫療／超市／統計錯配素材因此能從庫裡重用進片）。在此統一套用與
        # _editor_keyword_decision 相同的否決：領域錯配（醫療／超市／統計
        # 證據缺失）直接排除，編輯器關鍵字分數未達門檻也不回傳；CLIP 否決
        # 仍由呼叫端（broll_engine）對入圍者逐筆執行，這裡沒有 CLIP 證據。
        veto_fields = {
            "title": record.get("title"),
            "tags": record.get("tags"),
            "search_query": record.get("search_query"),
            "keywords": record.get("keywords"),
            "creator": record.get("creator") or record.get("user"),
        }
        for key, tokens in query_tokens.items():
            overlap = len(tokens.intersection(stored))
            if not overlap:
                continue
            score = overlap / max(1, len(tokens))
            if score < 0.30:
                continue
            if domain_mismatch_reason(veto_fields, key):
                continue
            if not score_editor_keyword_match(veto_fields, [key]).get("accepted"):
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
    """Randomly rotate among relevant cached assets, avoiding repeats within one episode."""
    excluded = set(exclude_keys or [])
    candidates = [
        item for item in find_assets(query, media_type=media_type, orientation=orientation, limit=100)
        if item.get("asset_key") not in excluded
    ]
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
    return selected



def mark_asset_used(record):
    """Update last-used timestamp and usage count for a just-selected asset."""
    if not record or not record.get("asset_key"):
        return
    record["last_used_at"] = _now()
    record["usage_count"] = int(record.get("usage_count") or 0) + 1
    _write_record(record)

def _recently_used(record, minutes=60):
    """本輪製片剛挑用過的素材是否還在活躍使用中。

    run 48898128167：B-roll 下載觸發的容量管理在同一輪製片中清掉了
    稍後場景要用的素材。剛被挑用（last_used_at 在 60 分鐘內）的紀錄
    一律不列入清檔候選；上限是軟性約束，寧可暫時超一點也不要刪掉
    正在用的檔案。解析失敗時視為未使用（維持舊行為）。
    """
    raw = str(record.get("last_used_at") or "").strip()
    if not raw:
        return False
    try:
        used_at = datetime.fromisoformat(raw)
    except ValueError:
        return False
    if used_at.tzinfo is None:
        used_at = used_at.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - used_at).total_seconds() < minutes * 60


def prune_library(max_bytes=MAX_LIBRARY_BYTES):
    """Keep the reusable pool bounded; evict least-recently-used assets first.

    60 分鐘內剛被使用過的素材不列入清檔候選（見 _recently_used）。
    """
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
        if _recently_used(record):
            continue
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



# H2 釘選已驗證照片：查詢含這些詞時，先用 Pixabay id 直接抓，不再
# 依賴每輪搜尋前 30 名輪動（run 48919217824：Shorts 已用 434313／
# 1193537 兩張溫度計照片，CLIP 0.3267；主片 S1 卻因輪替拿到金幣照，
# 預檢再否決）。photo id 是 Pixabay 公開照片編號，不是憑證。
# H3：圖片 CLIP 否決線與預檢門檻對齊為 0.22（舊 0.10）：CLIP 0.10–0.22
# 的照片選得進來、預檢又否決，與影片同一條鏈條問題。
IMAGE_CLIP_VETO_FLOOR = 0.22

PINNED_PHOTO_IDS = {
    "thermometer": ("434313", "1193537"),
    "gauge": ("434313",),
}


def _fetch_pinned_photo(queries, api_key, orientation, cache_dir,
                        excluded_sources, score_image_relevance):
    """Try pinned photo ids for a thermometer/gauge query via Pixabay id lookup.

    Returns the registered library path on success, else None (caller falls
    back to the generic search). A pinned photo still has to pass the CLIP
    screen (0.22 floor, H3 aligned with preflight, same as other images);
    a failed id never blocks the episode.
    """
    for query in queries or []:
        words = {word for word in PINNED_PHOTO_IDS if word in str(query or "").lower()}
        if not words:
            continue
        for word in sorted(words):
            for photo_id in PINNED_PHOTO_IDS[word]:
                source_id = f"pixabay-image:photo:{photo_id}"
                if source_id in (excluded_sources or set()):
                    continue
                try:
                    params = {"key": api_key, "id": photo_id, "image_type": "photo",
                              "safesearch": "true"}
                    url = "https://pixabay.com/api/?" + urllib.parse.urlencode(params)
                    request = urllib.request.Request(
                        url, headers={"User-Agent": "daily-crypto-podcast/1.0"})
                    with urllib.request.urlopen(request, timeout=12) as response:
                        payload = json.loads(response.read().decode("utf-8"))
                    hits = list(payload.get("hits") or [])
                    if not hits:
                        continue
                    hit = hits[0]
                    image_url = hit.get("largeImageURL") or hit.get("webformatURL")
                    if not image_url:
                        continue
                    extension = os.path.splitext(
                        urllib.parse.urlparse(image_url).path)[1].lower()
                    if extension not in (".jpg", ".jpeg", ".png", ".webp"):
                        extension = ".jpg"
                    os.makedirs(cache_dir, exist_ok=True)
                    temporary = os.path.join(
                        cache_dir, f"pixabay_photo_{photo_id}{extension}")
                    request = urllib.request.Request(
                        image_url, headers={"User-Agent": "daily-crypto-podcast/1.0"})
                    with urllib.request.urlopen(request, timeout=20) as response:
                        raw = response.read()
                    if not raw:
                        continue
                    with open(temporary, "wb") as handle:
                        handle.write(raw)
                    evidence = score_image_relevance(temporary, query)
                    if evidence.get("available") and float(evidence.get("score") or 0.0) < IMAGE_CLIP_VETO_FLOOR:
                        print(f"[Asset Library] 釘選照片 CLIP 未過（{evidence.get('score')}），跳過：{photo_id}")
                        continue
                    record = register_asset_file(
                        temporary, media_type="image", provider="Pixabay",
                        source_id=source_id,
                        title="thermometer gauge temperature measurement",
                        creator=str(hit.get("user") or ""),
                        source_url=str(hit.get("pageURL") or ""), search_query=query,
                        tags="thermometer gauge temperature measurement",
                        orientation=orientation, duration_seconds=None,
                        license_name="Pixabay Content License",
                        license_url="https://pixabay.com/service/license/",
                        license_status="commercial_allowed_with_restrictions",
                        attribution_required=False, auto_reuse=True,
                    )
                    if record:
                        set_visual_screening(
                            record, query, evidence,
                            "open_clip:ViT-B-32:laion2b_s34b_b79k",
                        )
                        mark_asset_used(record)
                        print(f"[Asset Library] 命中釘選溫度計照片：{query} -> {photo_id} (CLIP {evidence.get('score')})")
                        return os.path.join(ROOT, record["relative_path"])
                except Exception as error:  # noqa: BLE001 - 釘選失敗只落回一般搜尋
                    print(f"[Asset Library] 釘選照片抓取失敗（{photo_id}）：{type(error).__name__}")
                    continue
                finally:
                    try:
                        os.remove(temporary)
                    except (OSError, NameError):
                        pass
    return None


def fetch_pixabay_image(
    keywords, *, orientation="", image_types=("photo",),
    cache_dir="assets/image_cache", exclude_keys=None, exclude_source_ids=None,
    source_text=None,
):
    """優先重用已審核的 Pixabay／Wikimedia 真實照片，再補抓 Pixabay。

    source_text: 該場景的中文口播／投影片文字；有提供時評分詞彙改用
    編輯器的 suggested_editor_keywords(source_text)，沒有時維持以搜尋
    查詢本身為唯一詞彙的舊行為。
    """
    queries = [str(keywords)] if isinstance(keywords, str) else list(keywords or [])
    queries = [str(value).strip() for value in queries if str(value).strip()]
    valid_types = ("photo",)
    if not queries or not valid_types:
        return None
    from media.broll_visual_relevance import score_image_relevance, is_image_score_cached
    from media.broll_query import (
        EDITOR_GENERIC_TERMS,
        domain_mismatch_reason,
        score_editor_keyword_match,
        single_word_fallback_queries,
        suggested_editor_keywords,
    )

    editor_terms = None
    if source_text and str(source_text).strip():
        editor_terms = suggested_editor_keywords(source_text)
        if not [term for term in editor_terms if term not in EDITOR_GENERIC_TERMS]:
            editor_terms = None

    # G3 單詞退回：複合查詢 0 接受時，用查詢裡的前兩個單詞再試一次。
    # 單詞查詢評分時單詞本身就是計分詞彙（terms=[query]），否則溫度計
    # 素材對加密詞彙仍是 0 分（run 48917004431）。
    fallback_words = single_word_fallback_queries(queries)
    search_queries = list(queries[:2])
    for word in fallback_words:
        if word.lower() not in {item.lower() for item in search_queries}:
            search_queries.append(word)
    # P 輪：毒查詢在查本地庫／發搜尋之前先清掉——裸字 "price"（加油站
    # 油槍照 asset 175）、"cryptocurrency price chart"（GME 報價照、旅遊
    # 訂房網站）不得出現在任何一組查詢裡；清完為空的查詢直接丟棄。
    # （單詞退回已不再產出 "price"，見 media/broll_query。）
    search_queries = list(dict.fromkeys(
        cleaned for cleaned in (sanitize_pixabay_query(query) for query in search_queries)
        if cleaned
    ))

    excluded_keys = {str(value) for value in (exclude_keys or []) if str(value)}
    excluded_sources = {str(value) for value in (exclude_source_ids or []) if str(value)}
    fallback_set = {word.lower() for word in fallback_words}
    for query in search_queries:
        # 單詞退回查詢用單詞本身計分；複合查詢用編輯器詞彙。
        query_terms = [query] if query.lower() in fallback_set else (
            list(editor_terms) if editor_terms else [query])
        query_terms_or_none = None if query.lower() in fallback_set else (
            list(editor_terms) if editor_terms else None)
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
            # Editor rule first: keyword score decides acceptance; CLIP only
            # vetoes a clearly unrelated image (mean similarity < 0.22, H3 aligned with preflight).
            keyword = score_editor_keyword_match(item, query_terms)
            if not keyword.get("accepted"):
                continue
            # Same domain vetoes as the video path: a sick-child temperature
            # photo must not illustrate a thermometer scene just because its
            # tags contain "temperature".
            if domain_mismatch_reason(item, query, query_terms_or_none):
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
                if evidence.get("available"):
                    set_visual_screening(item, query, evidence, model_id)
            if evidence.get("available") and float(evidence.get("score") or 0.0) < IMAGE_CLIP_VETO_FLOOR:
                print(f"[Asset Library] 圖片與主題完全無關（CLIP {evidence.get('score')}），跳過：{query} -> {os.path.basename(item['path'])}")
                continue
            print(f"[Asset Library] 命中語意驗證圖片：{query} -> {os.path.basename(item['path'])}")
            return item["path"]

    api_key = (os.environ.get("PIXABAY_API_KEY") or "").strip()
    if api_key:
        pinned_path = _fetch_pinned_photo(
            search_queries, api_key, orientation, cache_dir,
            excluded_sources, score_image_relevance,
        )
        if pinned_path:
            return pinned_path
    if not api_key:
        print("[Asset Library] 圖片素材庫沒有命中，且未設定 PIXABAY_API_KEY。")
        return None
    os.makedirs(cache_dir, exist_ok=True)
    for query in search_queries:
        # 單詞退回查詢用單詞本身計分；複合查詢用編輯器詞彙。
        query_terms = [query] if query.lower() in fallback_set else (
            list(editor_terms) if editor_terms else [query])
        query_terms_or_none = None if query.lower() in fallback_set else (
            list(editor_terms) if editor_terms else None)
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
                # P 輪：黑名單 asset id（加油站 175、旅遊網站 29840、
                # GME 報價照 5986888／6882754／6982336）即使被搜回來也
                # 直接跳過，不得進入候選。
                if is_banned_pixabay_asset_id(hit.get("id")):
                    print(f"[Asset Library] 跳過黑名單素材：{candidate_source_id}")
                    continue
                hit_tags = str(hit.get("tags") or "")
                keyword = score_editor_keyword_match(
                    {"title": hit_tags, "tags": hit_tags, "creator": hit.get("user")},
                    query_terms,
                )
                if not keyword.get("accepted"):
                    continue
                if domain_mismatch_reason(
                    {"title": hit_tags, "tags": hit_tags},
                    query,
                    query_terms_or_none,
                ):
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
                    if evidence.get("available") and float(evidence.get("score") or 0.0) < IMAGE_CLIP_VETO_FLOOR:
                        print(f"[Asset Library] 拒絕不相關的 {image_type}：{hit.get('tags', '')}")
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
                            record, query, evidence,
                            "open_clip:ViT-B-32:laion2b_s34b_b79k",
                        )
                        mark_asset_used(record)
                        print(f"[Asset Library] 已採用 Pixabay {image_type}：{query} (CLIP {evidence.get('score')})")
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
