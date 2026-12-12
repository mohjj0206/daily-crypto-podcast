"""Pixabay 1080p 實景動態影片（B-Roll）穿插引擎。

重點原則：
- 讀取環境變數 PIXABAY_API_KEY；無金鑰、API 錯誤或逾時一律靜默回傳 None，
  由 media_engine 退回原本的動態深色底圖，不影響主流程。
- 支援主片橫式（16:9）與 Shorts 直式（9:16）1080p MP4 下載與快取。
- 同一集內輪換避免重複；查無相關素材時不使用通用金融／科技影片充數，交由呼叫端使用原生動態背景。
"""

import json
import os
import re
import random
import time
import urllib.parse
import urllib.request
import subprocess
import tempfile
from functools import wraps

import media_asset_library
from media.broll_query import (
    EDITOR_GENERIC_TERMS,
    asset_has_grocery_domain,
    asset_has_medical_domain,
    build_search_queries,
    domain_mismatch_reason,
    is_banned_pixabay_asset_id,
    query_has_grocery_domain,
    query_has_medical_domain,
    sanitize_pixabay_query,
    score_editor_keyword_match,
    score_metadata_relevance,
    single_word_fallback_queries,
    statistics_evidence_missing,
    suggested_editor_keywords,
)
from media.broll_visual_relevance import score_video_relevance, is_video_score_cached
from media import broll_budget
from media.production_telemetry import record_stage
from media.broll_learning import rank_queries as _rank_learning_queries

def _timed_broll_stage(stage):
    """Measure one B-roll stage without allowing telemetry failures to affect rendering."""
    def decorate(func):
        @wraps(func)
        def wrapped(*args, **kwargs):
            started_at = time.monotonic()
            outcome = "failed"
            try:
                result = func(*args, **kwargs)
                outcome = "passed"
                return result
            finally:
                record_stage(stage, time.monotonic() - started_at, outcome=outcome)
        return wrapped
    return decorate


# ── 常數 ──────────────────────────────────────────────
HORIZONTAL = "horizontal"
VERTICAL = "vertical"

_ORIENTATION_WH = {
    HORIZONTAL: (1920, 1080),
    VERTICAL: (1080, 1920),
}

# 只使用由口播內容產生的具體英文關鍵字；缺少有效關鍵字時不搜尋無關通用素材。
# B-roll 引擎本身已完成「影片 -> 圖片 -> 原生簡報」三級備援；
# 共用政策層不可在影片函式回傳 None 後重複查一次圖片。
IMAGE_FALLBACK_IN_REEL = True

# 每個 API 請求的逾時秒數與重試次數。
_REQUEST_TIMEOUT = 8
_MAX_RETRIES = 2
_MAX_QUERIES_PER_REEL = 8
_MAX_CANDIDATES_PER_REEL = 16

# 素材接受規則與編輯器一致：關鍵字評分決定接受，CLIP 只排序與極低否決。
# H3（run 48919217824 R2）：選片否決底線 0.10 與預檢門檻 0.22 不一致，
# CLIP 0.10–0.22 的片選得進來、預檢又否決，4/6 幕因此走原生重製。
# 兩道關卡對齊為同一條線 0.22：選片時 CLIP 已知低於 0.22 就不選，
# 不再先下載、渲染、再被預檢否決。代價是更多幕走原生圖表／文件版型
# （H2／H6 已把原生版型做成真正的視覺，而非深藍空卡）。
CLIP_EDITOR_VETO_FLOOR = 0.22
CLIP_CLEAR_MATCH_SCORE = 0.22
_EDITOR_SHORTLIST_PER_QUERY = 4
# 原生動態底圖基底色：配合全頻道亮度下限（平均 40），不再用接近全黑的底色。
# H4：#1a2c47（亮度 42）被卡片與暗化層壓到全片平均 28.8，改用更亮的海軍藍。
NATIVE_FALLBACK_BASE_COLOR = "#24466e"
NATIVE_FALLBACK_GRID_COLOR = "0x6a8ab0@0.5"

# 同集輪換狀態：記錄每個版型已用過的清單，避免重複。
_episode_used = {HORIZONTAL: [], VERTICAL: []}
_episode_used_ids = set()
_episode_manifest = []
_episode_audit = []
_episode_query_cache = {}
_episode_query_cooldown = set()
_episode_candidate_pool = []
_LAST_QUERY_SOURCE = "network"
_history_used_ids = set()
_query_feedback = {}
_HISTORY_LIMIT = 500

# 使用者關鍵字起始輪替序位（每呼叫一次順移，避免每頁都用同一組詞命中同一支底片）。
_query_rotation = {"index": 0}

# 只有主題搜尋沒有候選時才會用這些同類型備援；不再把交易畫面套到量子、
# 資安、支付等不相干主題。OpenCLIP 仍是最後一道視覺驗證。
_CONTEXTUAL_FALLBACK_RULES = (
    (("quantum", "qubit", "post quantum"), ("quantum computing laboratory", "quantum processor research lab")),
    (("cybersecurity", "security", "hacker", "phishing", "breach"), ("cybersecurity engineer at work", "secure data center infrastructure")),
    (("mining", "miner", "hashrate", "mining rig"), ("bitcoin mining facility", "industrial mining hardware")),
    (("wallet", "custody", "private key"), ("hardware wallet close up", "digital asset custody security")),
    (("blockchain", "node", "ledger", "network"), ("blockchain server infrastructure", "data center network cables")),
    (("payment", "stablecoin", "settlement", "transfer"), ("digital payment terminal", "contactless payment transaction")),
    (("central bank", "interest rate", "monetary", "federal reserve"), ("central bank building", "monetary policy meeting")),
    (("trading", "chart", "market", "price", "bull", "bear", "selloff"), ("financial market chart analysis", "trader analyzing market screens")),
    (("portfolio", "investment", "fund", "etf", "allocation"), ("investment portfolio analysis", "financial advisor portfolio meeting")),
    (("energy", "fusion", "nuclear", "electricity"), ("energy research laboratory", "power grid infrastructure")),
)


def _contextual_fallback_queries(specific_queries, limit=2):
    """Return only fallbacks that depict the same subject as the narration queries."""
    text = " ".join(str(query or "").lower() for query in (specific_queries or []))
    selected = []
    for terms, phrases in _CONTEXTUAL_FALLBACK_RULES:
        if any(term in text for term in terms):
            for phrase in phrases:
                if phrase not in selected:
                    selected.append(phrase)
                if len(selected) >= max(0, int(limit)):
                    return selected
    return selected

# 最近一次 API 查詢失敗原因（供日誌印出）。
_LAST_QUERY_ERROR = ""

# 本集 B-Roll 使用統計，區分主片橫式與 Shorts 直式。
_episode_stats = {
    HORIZONTAL: {"requested": 0, "success": 0, "failed": 0, "missing_key": 0},
    VERTICAL: {"requested": 0, "success": 0, "failed": 0, "missing_key": 0},
}

# 偵測中文字元（含 CJK 統一表意文字）。
_CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def _history_file():
    return os.path.join("assets", "broll_history.json")


def _load_history():
    global _history_used_ids, _query_feedback
    try:
        with open(_history_file(), "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        ids = payload.get("used_asset_ids", []) if isinstance(payload, dict) else []
        feedback = payload.get("query_feedback", {}) if isinstance(payload, dict) else {}
        _history_used_ids = {str(value) for value in ids if str(value).strip()}
        _query_feedback = {
            str(key): dict(value) for key, value in feedback.items()
            if str(key).strip() and isinstance(value, dict)
        } if isinstance(feedback, dict) else {}
    except (OSError, ValueError, TypeError):
        _history_used_ids = set()
        _query_feedback = {}
    return set(_history_used_ids)


def _save_history():
    path = _history_file()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    payload = {
        "version": 2,
        "used_asset_ids": sorted(_history_used_ids)[-_HISTORY_LIMIT:],
        "query_feedback": _query_feedback,
    }
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(temporary, path)


def _record_query_feedback(query, outcome):
    """Persist query outcomes so later episodes can prioritize proven searches."""
    key = re.sub(r"\s+", " ", str(query or "")).strip().lower()
    if not key or outcome not in {"hits", "no_hits", "selected", "visual_rejected"}:
        return
    row = _query_feedback.setdefault(key, {
        "attempts": 0, "hits": 0, "no_hits": 0,
        "selected": 0, "visual_rejected": 0,
    })
    if outcome in {"hits", "no_hits"}:
        row["attempts"] = int(row.get("attempts", 0)) + 1
    row[outcome] = int(row.get(outcome, 0)) + 1
    row["last_outcome"] = outcome
    row["updated_at"] = int(time.time())
    if len(_query_feedback) > 120:
        ordered = sorted(
            _query_feedback.items(),
            key=lambda pair: (int(pair[1].get("selected", 0)), int(pair[1].get("attempts", 0)), int(pair[1].get("updated_at", 0))),
            reverse=True,
        )[:120]
        _query_feedback.clear()
        _query_feedback.update(ordered)
    _save_history()


def _rank_queries_by_history(queries):
    """Keep the explicit lead topic first; use learning only to rank fallback queries.

    The first query is the strongest signal supplied by the script/storyboard.
    Cross-run performance may improve fallback discovery, but must never replace
    that explicit topic with a generic high-performing query.
    """
    ordered = list(queries or [])
    if len(ordered) < 2:
        return ordered
    primary = ordered[0]
    ranked_fallbacks = _rank_learning_queries(
        ordered[1:], local_feedback=_query_feedback
    )
    return [primary] + ranked_fallbacks


def _record_history(items):
    global _history_used_ids
    for item in items or []:
        asset_id = str(item.get("asset_id") or "").strip()
        if asset_id:
            _history_used_ids.add(asset_id)
    if len(_history_used_ids) > _HISTORY_LIMIT:
        _history_used_ids = set(sorted(_history_used_ids)[-_HISTORY_LIMIT:])
    _save_history()


def reset_episode_rotation():
    """每集重置片內狀態，但保留跨集素材使用歷史。"""
    global _LAST_QUERY_ERROR, _LAST_QUERY_SOURCE
    _LAST_QUERY_ERROR = ""
    _LAST_QUERY_SOURCE = "network"
    _load_history()
    broll_budget.reset_episode_budget()
    _episode_used[HORIZONTAL] = []
    _episode_used[VERTICAL] = []
    _episode_used_ids.clear()
    _episode_manifest.clear()
    _episode_audit.clear()
    _episode_query_cache.clear()
    _episode_query_cooldown.clear()
    _episode_candidate_pool.clear()
    _query_rotation["index"] = 0
    for stats in _episode_stats.values():
        for key in stats:
            stats[key] = 0


def _build_image_motion_filter(width, height, motion="slow_zoom_in", duration_seconds=8.0):
    """依分鏡指示產生受限的 Ken Burns 推拉／平移濾鏡。"""
    try:
        frames = max(30, int(float(duration_seconds) * 30))
    except (TypeError, ValueError):
        frames = 240
    frames = max(30, min(frames, 5400))
    progress = f"min(on/{frames},1)"
    center_x = "iw/2-(iw/zoom/2)"
    center_y = "ih/2-(ih/zoom/2)"
    expressions = {
        "slow_zoom_in": ("min(1+on*0.00035,1.08)", center_x, center_y),
        "slow_zoom_out": ("max(1.08-on*0.00035,1.0)", center_x, center_y),
        "pan_left": ("1.08", f"(iw-iw/zoom)*(1-{progress})", center_y),
        "pan_right": ("1.08", f"(iw-iw/zoom)*{progress}", center_y),
        "pan_up": ("1.08", center_x, f"(ih-ih/zoom)*(1-{progress})"),
        "pan_down": ("1.08", center_x, f"(ih-ih/zoom)*{progress}"),
        "parallax": ("min(1+on*0.00025,1.06)", f"(iw-iw/zoom)*{progress}*0.25", center_y),
        "static": ("1.0", center_x, center_y),
    }
    zoom, x_expr, y_expr = expressions.get(motion, expressions["slow_zoom_in"])
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},zoompan=z='{zoom}':x='{x_expr}':y='{y_expr}':"
        f"d=1:s={width}x{height}:fps=30,setsar=1,format=yuv420p"
    )


@broll_budget.track_operation
def fetch_pixabay_image_reel(
    keywords, duration_seconds, orientation=HORIZONTAL, image_types=None,
    motion='slow_zoom_in', explicit_scenes=False, source_text=None,
):
    """將通過 OpenCLIP 驗證的 Pixabay 照片製成慢速推鏡影片。

    source_text: 該場景的中文口播／投影片文字；有提供時，維基實體查詢
    改用它抽人名／書名／建築（中文實體抽取），Pixabay 圖片評分也改用
    編輯器建議詞；沒有時維持以搜尋查詢為準的舊行為。
    """
    try:
        duration = max(1.0, min(float(duration_seconds), 180.0))
    except (TypeError, ValueError):
        return None
    image_queries = _clean_keywords(keywords, explicit_scenes=explicit_scenes)[:2]
    episode_image_records = [
        item for item in _episode_manifest if item.get("asset_type") == "image"
    ]
    excluded_image_keys = {
        str(item.get("asset_key") or "")
        for item in episode_image_records if item.get("asset_key")
    }
    excluded_image_keys.update(
        str(value).split(":", 1)[1]
        for value in _episode_used_ids
        if str(value).startswith("library:") and str(value).split(":", 1)[1]
    )
    excluded_image_sources = {
        str(item.get("asset_id") or "")
        for item in episode_image_records if item.get("asset_id")
    }
    image_search_keywords = image_queries if explicit_scenes else keywords
    image_path = None
    # 若關鍵字或旁白明確提及人名、書名或特定建築物，優先查詢維基百科／Wikimedia Commons 對應實景或肖像，
    # 未命中時再回退至 Pixabay 通用實景素材庫。
    try:
        from scripts.wiki_entity_assets import fetch_wiki_entity_image_for_text
        raw_text = (
            str(source_text)
            if source_text and str(source_text).strip()
            else (" ".join(keywords) if isinstance(keywords, (list, tuple)) else str(keywords or ""))
        )
        image_path = fetch_wiki_entity_image_for_text(
            raw_text,
            orientation=orientation,
            exclude_keys=excluded_image_keys,
            exclude_source_ids=excluded_image_sources,
        )
    except Exception:
        image_path = None
    if not image_path or not os.path.isfile(image_path):
        image_kwargs = {}
        if source_text:
            image_kwargs["source_text"] = source_text
        image_path = media_asset_library.fetch_pixabay_image(
            image_search_keywords, orientation=orientation, image_types=("photo",),
            exclude_keys=excluded_image_keys,
            exclude_source_ids=excluded_image_sources,
            **image_kwargs,
        )
    if not image_path or not os.path.isfile(image_path):
        for image_query in image_queries:
            _audit_broll(
                "image_search", provider="Pixabay", query=image_query,
                orientation=orientation, candidate_count=0,
            )
        return None
    image_record = next(
        (item for item in media_asset_library._read_records()
         if os.path.join(media_asset_library.ROOT, item.get("relative_path", "")) == image_path),
        {},
    )
    selected_image_query = str(image_record.get("search_query") or (
        image_queries[0] if image_queries else keywords
    )).strip()
    for image_query in image_queries:
        _audit_broll(
            "image_search", provider="Pixabay", query=image_query,
            orientation=orientation,
            candidate_count=1 if image_query.lower() == selected_image_query.lower() else 0,
        )
    image_id = str(image_record.get("source_id") or os.path.basename(image_path))
    digest = os.path.basename(image_path).split(".")[0][:16]
    motion_key = str(motion or "slow_zoom_in").lower()
    if motion_key not in {
        "slow_zoom_in", "slow_zoom_out", "pan_left", "pan_right",
        "pan_up", "pan_down", "parallax", "static",
    }:
        motion_key = "slow_zoom_in"
    orientation_key = str(orientation or "horizontal").lower().replace("/", "_")
    output = os.path.join(
        "assets", "broll_cache",
        f"pixabay_image_motion_v2_{digest}_{orientation_key}_{motion_key}_{int(duration * 1000)}ms.mp4",
    )
    os.makedirs(os.path.dirname(output), exist_ok=True)
    if not (os.path.isfile(output) and os.path.getsize(output) > 0):
        width, height = _ORIENTATION_WH.get(orientation, _ORIENTATION_WH[HORIZONTAL])
        video_filter = _build_image_motion_filter(width, height, motion, duration)
        command = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", image_path,
                   "-vf", video_filter, "-t", f"{duration:.3f}", "-r", "24",
                   "-an", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "27", "-pix_fmt", "yuv420p", output]
        try:
            subprocess.run(command, check=True, capture_output=True, timeout=max(30, min(90, duration * 0.75)))
        except Exception as error:
            print(f"[Pixabay Image] 動態圖片合成失敗：{type(error).__name__}")
            return None
    if not os.path.isfile(output) or os.path.getsize(output) <= 0:
        return None
    if not any(
        str(item.get("asset_id") or "") == image_id and item.get("asset_type") == "image"
        for item in _episode_manifest
    ):
        _episode_manifest.append({
            "provider": image_record.get("provider") or "unknown",
            "asset_id": image_id,
            "asset_key": image_record.get("asset_key", ""),
            "asset_type": "image",
            "title": image_record.get("title") or str(keywords),
            "creator": image_record.get("creator") or "",
            "source_url": image_record.get("source_url") or "",
            "license": image_record.get("license_name") or image_record.get("license") or "",
            "license_status": image_record.get("license_status") or "",
            "attribution_required": bool(image_record.get("attribution_required")),
            "license_url": image_record.get("license_url") or "",
            "search_query": selected_image_query,
            "orientation": orientation,
            "local_file": os.path.basename(image_path),
            "segment_seconds": round(duration, 3),
            "visual_relevance": {"accepted": True, "method": "OpenCLIP image screening"},
        })
        learned_query = image_record.get("search_query") or (
            keywords[0] if isinstance(keywords, (list, tuple)) and keywords else keywords
        )
        _episode_used_ids.add(image_id)
        if image_record.get("asset_key"):
            _episode_used_ids.add("library:" + str(image_record["asset_key"]))
        _record_query_feedback(learned_query, "selected")
        _audit_broll(
            "image_selected", provider=image_record.get("provider") or "unknown", query=learned_query,
            asset_id=image_id, path=os.path.basename(image_path),
        )
    return output

def get_episode_stats():
    """回傳本集 Pixabay 使用統計，供製片流程檢查實際覆蓋率。"""
    return {orientation: dict(stats) for orientation, stats in _episode_stats.items()}



def get_episode_manifest():
    """回傳本集實際採用素材的來源與授權稽核資料。"""
    return [dict(item) for item in _episode_manifest]


def get_episode_audit():
    """回傳本集每次搜尋、候選素材、淘汰原因與採用結果。"""
    return [dict(item) for item in _episode_audit]


def restore_episode_records(records):
    """Restore a previously rendered scene's B-roll ledger without repeating searches."""
    payload = records if isinstance(records, dict) else {}
    manifest = payload.get("source_assets") or []
    audit = payload.get("search_audit") or []
    stats = payload.get("stats") or {}
    if not isinstance(manifest, list) or not isinstance(audit, list):
        raise ValueError("Restored B-roll records must contain manifest and audit lists.")
    for item in manifest:
        if not isinstance(item, dict):
            continue
        _episode_manifest.append(dict(item))
        asset_id = str(item.get("asset_id") or "").strip()
        orientation = _orientation(item.get("orientation"))
        if asset_id:
            _episode_used_ids.add(asset_id)
            if asset_id not in _episode_used[orientation]:
                _episode_used[orientation].append(asset_id)
    _episode_audit.extend(dict(item) for item in audit if isinstance(item, dict))
    for orientation, values in stats.items():
        normalized = _orientation(orientation)
        if not isinstance(values, dict):
            continue
        for key in _episode_stats[normalized]:
            _episode_stats[normalized][key] += max(0, int(values.get(key) or 0))
    return len(manifest)


def get_episode_stats_delta(previous_stats=None):
    """Return only the per-orientation counters added since a prior snapshot."""
    previous = previous_stats if isinstance(previous_stats, dict) else {}
    current = get_episode_stats()
    return {
        orientation: {
            key: max(
                0,
                int(value or 0)
                - int((previous.get(orientation) or {}).get(key) or 0),
            )
            for key, value in stats.items()
        }
        for orientation, stats in current.items()
    }


def get_episode_audit_summary(audit=None, manifest=None):
    """彙總指定輸出範圍的 metadata 與 CLIP 分數；預設仍回傳整集摘要。"""
    audit_items = list(_episode_audit if audit is None else (audit or []))
    manifest_items = list(_episode_manifest if manifest is None else (manifest or []))
    screens = [
        item for item in audit_items
        if item.get("event") in ("pixabay_visual_screen", "library_visual_screen")
    ]
    scores = [
        float(item["visual_relevance"]["score"])
        for item in screens
        if item.get("visual_relevance", {}).get("available")
        and isinstance(item.get("visual_relevance", {}).get("score"), (int, float))
    ]
    selected = [
        item.get("visual_relevance", {}).get("score")
        for item in audit_items
        if item.get("event") == "selected"
        and item.get("visual_relevance", {}).get("available")
        and isinstance(item.get("visual_relevance", {}).get("score"), (int, float))
    ]
    reasons = {}
    for item in audit_items:
        if item.get("event") not in ("candidate_rejected", "library_rejected", "metadata_rejected"):
            continue
        reason = str(item.get("reason") or "unknown")
        reasons[reason] = reasons.get(reason, 0) + 1

    query_metrics = {}
    for item in audit_items:
        query = str(item.get("query") or "").strip()
        if not query:
            continue
        row = query_metrics.setdefault(query, {
            "query": query,
            "search_requests": 0,
            "search_results": 0,
            "provider_errors": 0,
            "candidates_seen": 0,
            "metadata_accepted": 0,
            "metadata_rejected": 0,
            "visual_screened": 0,
            "visual_accepted": 0,
            "visual_rejected": 0,
            "selected_assets": 0,
            "download_failures": 0,
        })
        event = item.get("event")
        if event == "search":
            row["search_requests"] += 1
            row["search_results"] += max(0, int(item.get("candidate_count") or 0))
            row["provider_errors"] += int(bool(item.get("error")))
        elif event in ("candidate", "library_candidate"):
            row["candidates_seen"] += 1
            row["metadata_accepted"] += int(bool((item.get("relevance") or {}).get("accepted")))
        elif event == "metadata_rejected":
            row["metadata_rejected"] += 1
        elif event in ("pixabay_visual_screen", "library_visual_screen"):
            row["visual_screened"] += 1
            accepted = bool((item.get("visual_relevance") or {}).get("accepted"))
            row["visual_accepted"] += int(accepted)
            row["visual_rejected"] += int(not accepted)
        elif event == "selected":
            row["selected_assets"] += 1
        elif event == "download_failed":
            row["download_failures"] += 1

    for row in query_metrics.values():
        row["metadata_acceptance_ratio"] = (
            round(row["metadata_accepted"] / row["candidates_seen"], 3)
            if row["candidates_seen"] else None
        )
        row["visual_acceptance_ratio"] = (
            round(row["visual_accepted"] / row["visual_screened"], 3)
            if row["visual_screened"] else None
        )
        row["selection_ratio"] = (
            round(row["selected_assets"] / row["visual_screened"], 3)
            if row["visual_screened"] else None
        )
    query_performance = sorted(
        query_metrics.values(),
        key=lambda row: (
            -row["selected_assets"],
            -row["visual_accepted"],
            -row["metadata_accepted"],
            row["query"].casefold(),
        ),
    )

    def average(values):
        return round(sum(values) / len(values), 4) if values else None

    return {
        "visual_model": "OpenCLIP ViT-B-32 laion2b_s34b_b79k",
        "visual_screens": len(screens),
        "visual_scores_available": len(scores),
        "visual_accepted": sum(
            bool(item.get("visual_relevance", {}).get("accepted")) for item in screens
        ),
        "visual_rejected": sum(
            not bool(item.get("visual_relevance", {}).get("accepted")) for item in screens
        ),
        "mean_visual_similarity": average(scores),
        "mean_selected_visual_similarity": average(selected),
        "min_visual_similarity": min(scores) if scores else None,
        "max_visual_similarity": max(scores) if scores else None,
        "rejection_reasons": reasons,
        "query_performance": query_performance,
        "budget": broll_budget.snapshot(),
        "pipeline_stages": {
            "planned_queries": sum(int(item.get("query_count") or 0) for item in audit_items if item.get("event") == "search_plan"),
            "search_requests": sum(1 for item in audit_items if item.get("event") == "search" and item.get("request_source", "network") == "network"),
            "provider_errors": sum(1 for item in audit_items if item.get("event") == "search" and item.get("request_source", "network") == "network" and item.get("error")),
            "query_cache_hits": sum(1 for item in audit_items if item.get("event") == "query_cache_hit"),
            "query_cooldown_skips": sum(1 for item in audit_items if item.get("event") == "query_cooldown_skip"),
            "cross_scene_pool_reuses": sum(1 for item in audit_items if item.get("event") == "cross_scene_pool_reuse"),
            "visual_cache_hits": sum(1 for item in audit_items if item.get("event") == "visual_cache_hit"),
            "candidates_seen": sum(1 for item in audit_items if item.get("event") in ("candidate", "library_candidate")),
            "metadata_accepted": sum(1 for item in audit_items if item.get("event") in ("candidate", "library_candidate") and item.get("relevance", {}).get("accepted")),
            "metadata_rejected": sum(1 for item in audit_items if item.get("event") == "metadata_rejected"),
            "visual_screened": len(screens),
            "visual_accepted": sum(bool(item.get("visual_relevance", {}).get("accepted")) for item in screens),
            "visual_rejected": sum(not bool(item.get("visual_relevance", {}).get("accepted")) for item in screens),
            "selected_assets": len(manifest_items),
            "download_failures": sum(1 for item in audit_items if item.get("event") == "download_failed"),
        },
    }


def _audit_broll(event, **details):
    record = {"timestamp": round(time.time(), 3), "event": event, **details}
    _episode_audit.append(record)
    print("[BROLL_AUDIT] " + json.dumps(record, ensure_ascii=False, sort_keys=True))


def _api_key():
    return (os.environ.get("PIXABAY_API_KEY") or "").strip()


@_timed_broll_stage("broll_episode_candidate_reuse")
def _episode_pool_candidates(query, orientation, *, limit=10, terms=None):
    """Reuse unspent episode candidates discovered by earlier scene searches."""
    selected = []
    seen = set()
    for item in _episode_candidate_pool:
        if item.get("orientation") != orientation:
            continue
        hit = item.get("hit") or {}
        asset_id = str(hit.get("id") or "")
        if not asset_id or asset_id in seen or asset_id in _episode_used_ids or asset_id in _history_used_ids:
            continue
        relevance = _editor_keyword_decision(_candidate_fields(hit), query, terms=terms)
        if not relevance.get("accepted"):
            continue
        selected.append((hit, relevance, item.get("origin_query") or ""))
        seen.add(asset_id)
        if len(selected) >= max(0, int(limit)):
            break
    return selected


@_timed_broll_stage("broll_openclip_screening")
def _score_video_relevance(path, query, asset_record=None):
    model_id = "open_clip:ViT-B-32:laion2b_s34b_b79k"
    if asset_record:
        persisted = media_asset_library.get_visual_screening(asset_record, query, model_id)
        if persisted:
            _audit_broll("visual_persistent_cache_hit", media_type="video", query=query,
                         asset_key=asset_record.get("asset_key"))
            return persisted
    if is_video_score_cached(path, query):
        _audit_broll("visual_cache_hit", media_type="video", query=query,
                     path=os.path.basename(path))
        result = score_video_relevance(path, query)
    else:
        allowed, reason, snapshot = broll_budget.reserve("video_scores")
        if not allowed:
            _audit_broll("budget_exhausted", budget="video_scores", reason=reason, snapshot=snapshot)
            return {"available": False, "accepted": False, "score": 0.0, "reason": reason, "model": "OpenCLIP budget guard"}
        result = score_video_relevance(path, query)
    if asset_record and result.get("available"):
        media_asset_library.set_visual_screening(asset_record, query, result, model_id)
    return result



def _write_concat_list(list_path, media_paths):
    """Write absolute media paths so FFmpeg resolves files outside the list directory."""
    with open(list_path, "w", encoding="utf-8") as handle:
        for media_path in media_paths:
            absolute_path = os.path.abspath(os.fspath(media_path))
            handle.write(f"file '{absolute_path}'\n")


@_timed_broll_stage("broll_ffprobe_duration")
def _probe_media_duration(media_path):
    """Use the downloaded file's real duration; API metadata can be stale or rounded."""
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", media_path,
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=20,
        )
        duration = float((result.stdout or "").strip())
        if duration <= 0 or duration != duration or duration == float("inf"):
            return None
        return duration
    except (OSError, subprocess.SubprocessError, TypeError, ValueError):
        return None


def _concat_reencode(list_path, output_path, width, height, *, timeout=90, duration=None):
    """Join mixed B-roll/photo/native clips using one normalized video profile.

    Stream-copy concat is fragile when photo-motion and native clips have
    different H.264 time bases or encoder metadata. Re-encode the mixed
    timeline to a predictable 24fps/yuv420p profile instead. duration trims
    the output to the scene length (used when looping media overshoots it).
    """
    video_filter = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps=24,setsar=1,format=yuv420p"
    )
    command = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "concat", "-safe", "0", "-i", list_path,
        "-vf", video_filter, "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "27",
        "-r", "24", "-pix_fmt", "yuv420p",
    ]
    if duration is not None:
        command += ["-t", f"{float(duration):.3f}"]
    command.append(output_path)
    return subprocess.run(command, check=True, capture_output=True, text=True, timeout=timeout)


def _cache_dir(cache_dir):
    os.makedirs(cache_dir, exist_ok=True)
    return cache_dir


def _orientation(value):
    return VERTICAL if str(value).lower() in ("vertical", "9:16", "portrait") else HORIZONTAL


def _pick_video_url(hit):
    """從 Pixabay 一筆 hit 中挑出解析度足夠的 MP4 連結，優先 large。"""
    videos = (hit or {}).get("videos") or {}
    for key in ("large", "medium", "small", "tiny"):
        node = videos.get(key) or {}
        url = node.get("url")
        if url:
            return url
    return None


@_timed_broll_stage("broll_pixabay_search")
def _query_pixabay(keyword, orientation):
    """Episode-scoped provider cache and cooldown prevent repeated identical network calls.

    P 輪：發向 Pixabay 前的最後一道關卡——毒查詢（裸字 "price"、
    "cryptocurrency price chart"）在這裡被清掉，清完為空就不發請求。
    """
    global _LAST_QUERY_ERROR, _LAST_QUERY_SOURCE
    keyword = sanitize_pixabay_query(keyword)
    if not keyword:
        _LAST_QUERY_ERROR = "poison_query_sanitized_empty"
        _LAST_QUERY_SOURCE = "blocked"
        _audit_broll("search_skipped", provider="Pixabay", query=str(keyword),
                     orientation=orientation, reason="poison_query_sanitized_empty")
        return []
    normalized_query = re.sub(r"\s+", " ", str(keyword or "")).strip().lower()
    cache_key = (orientation, normalized_query)
    if cache_key in _episode_query_cache:
        _LAST_QUERY_ERROR = ""
        _LAST_QUERY_SOURCE = "cache"
        _audit_broll("query_cache_hit", query=keyword, orientation=orientation,
                     candidate_count=len(_episode_query_cache[cache_key]))
        return [dict(item) for item in _episode_query_cache[cache_key]]
    if cache_key in _episode_query_cooldown:
        _LAST_QUERY_ERROR = "query_cooldown"
        _LAST_QUERY_SOURCE = "cooldown"
        _audit_broll("query_cooldown_skip", query=keyword, orientation=orientation)
        return []
    _LAST_QUERY_SOURCE = "network"
    width, height = _ORIENTATION_WH[orientation]
    params = {
        "key": _api_key(),
        "q": keyword,
        "video_type": "film",
        "orientation": orientation,
        # 不鎖定 business 類別；新聞事件、資安、挖礦與科技素材常被歸在其他類別。
        "safesearch": "true",
        "per_page": "20",
        "page": str(random.randint(1, 5)),
    }
    url = "https://pixabay.com/api/videos/?" + urllib.parse.urlencode(params)
    last_error = ""
    for attempt in range(_MAX_RETRIES + 1):
        allowed, reason, snapshot = broll_budget.reserve("api_requests")
        if not allowed:
            _LAST_QUERY_ERROR = reason
            _LAST_QUERY_SOURCE = "budget"
            _audit_broll("budget_exhausted", budget="api_requests", reason=reason, snapshot=snapshot)
            return []
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "daily-crypto-podcast/1.0"})
            with urllib.request.urlopen(req, timeout=_REQUEST_TIMEOUT) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            hits = payload.get("hits") or []
            _LAST_QUERY_ERROR = ""
            _LAST_QUERY_SOURCE = "network"
            if hits:
                _episode_query_cache[cache_key] = [dict(item) for item in hits]
                known_ids = {
                    str(item.get("hit", {}).get("id"))
                    for item in _episode_candidate_pool
                }
                for hit in hits:
                    asset_id = str(hit.get("id") or "")
                    if asset_id and asset_id not in known_ids:
                        _episode_candidate_pool.append({
                            "orientation": orientation, "hit": dict(hit),
                            "origin_query": str(keyword),
                        })
                        known_ids.add(asset_id)
            # H3：空結果不再進冷卻。Pixabay 每次查詢抽隨機頁（page 1–5），
            # 空結果只是「這一頁沒有」，下一幕重查同一詞可能抽到別頁；
            # 舊邏輯把空結果寫進冷卻，單詞退回因此每集只有一次真查詢機會。
            # 冷卻只保留給真正失敗的請求（下方 except 分支）。
            return [dict(item) for item in hits]
        except Exception as exc:  # noqa: BLE001 - 搜尋逾時／暫時性網路錯誤可有限重試
            last_error = str(exc) or exc.__class__.__name__
            if attempt >= _MAX_RETRIES:
                _LAST_QUERY_ERROR = last_error
                _LAST_QUERY_SOURCE = "network"
                _episode_query_cooldown.add(cache_key)
                _audit_broll(
                    "search_failed", provider="Pixabay", query=keyword,
                    attempts=attempt + 1, error=last_error,
                )
                return []
            delay = min(2.4, 0.6 * (2 ** attempt))
            _audit_broll(
                "search_retry", provider="Pixabay", query=keyword,
                attempt=attempt + 1, max_retries=_MAX_RETRIES,
                error=last_error, retry_in_seconds=delay,
            )
            time.sleep(delay)
    _LAST_QUERY_ERROR = last_error
    return []


@_timed_broll_stage("broll_download")
def _download(url, dest_path):
    """下載 MP4 到 dest_path，失敗或本集下載額度耗盡時回傳 False。"""
    allowed, reason, snapshot = broll_budget.reserve("downloads")
    if not allowed:
        _audit_broll("budget_exhausted", budget="downloads", reason=reason, snapshot=snapshot)
        return False
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "daily-crypto-podcast/1.0"})
        with urllib.request.urlopen(req, timeout=_REQUEST_TIMEOUT * 2) as resp:
            data = resp.read()
        if not data:
            return False
        with open(dest_path, "wb") as handle:
            handle.write(data)
        return True
    except Exception:
        return False


def _clean_keywords(keywords, *, explicit_scenes=False):
    """Build short Pixabay queries; editorial scene lists bypass taxonomy expansion."""
    return build_search_queries(
        keywords, max_queries=6, explicit_scenes=explicit_scenes,
    )


def _score_hit_relevance(hit, query):
    """Metadata relevance only; acceptance now follows the editor keyword rule."""
    return score_metadata_relevance(hit, query)


def _candidate_fields(candidate):
    """The editor's match surface for one library/Pixabay candidate."""
    candidate = candidate or {}
    return {
        "title": candidate.get("title"),
        "tags": candidate.get("tags"),
        "search_query": candidate.get("search_query"),
        "keywords": candidate.get("keywords"),
        "creator": candidate.get("creator") or candidate.get("user"),
    }


def _terms_for_query(query, editor_terms, fallback_words):
    """Scoring terms for one query, honouring the single-word fallback.

    Composite queries are scored against the editor terms derived from the
    narration. A fallback word must instead be its own scoring term
    (terms=None): with crypto editor terms, a thermometer-tagged hit scores
    0 and is rejected no matter how the query is worded (run 48917004431);
    scored on the word itself it gets term +4 / word +1 = 5. Domain vetoes
    (medical/grocery/statistics) still apply inside the decision.
    """
    if editor_terms is None:
        return None
    if str(query or "").lower() in {str(word).lower() for word in (fallback_words or [])}:
        return None
    return editor_terms


def _editor_keyword_decision(fields, query, visual=None, terms=None):
    """Accept exactly like the asset editor, with CLIP only as a veto.

    fields: candidate metadata (title/tags/search_query/keywords/creator).
    visual: CLIP evidence dict, or None when not screened yet.
    terms: the scene's editor suggested keywords (from the Chinese narration
    via suggested_editor_keywords); when None, the single search query is
    the only term, exactly as the first keyword-rule implementation did.
    Accepted when the editor keyword score is >= 2, the bull/bear direction
    does not mismatch, and no CLIP veto applies (available mean similarity
    below CLIP_EDITOR_VETO_FLOOR). A missing CLIP result cannot veto: the
    editor accepts on keywords alone. Returns {"accepted", "score" (editor
    keyword points), "keyword", "clip_score", "direction_mismatch", "reason"}.
    """
    fields = fields or {}
    metadata = score_metadata_relevance(fields, query)
    direction_mismatch = metadata.get("reason") == "direction_mismatch"
    keyword = score_editor_keyword_match(fields, list(terms) if terms else [query])
    clip_score = None
    if isinstance(visual, dict) and visual.get("available"):
        try:
            clip_score = float(visual.get("score") or 0.0)
        except (TypeError, ValueError):
            clip_score = 0.0
    # 醫療領域錯配否決：心電圖、手術、住院等畫面出現在非醫療場景永遠是錯的
    #（MVRV Z-Score 一幕的心電圖影片就是這樣混進來的：query 的 curve/monitor
    # 兩詞剛好都命中醫療監測儀）。只有場景本身不含醫療詞時才否決；醫療主題
    # 的書／節目（查詢含醫療詞）不受影響。
    medical_mismatch = (
        asset_has_medical_domain(fields)
        and not query_has_medical_domain(query, terms)
    )
    # 超市領域錯配否決：supermarket 購物車畫面是 market 一詞多義誤配
    #（Pixabay 47600、47601），同樣只在場景本身不含超市詞時否決。
    grocery_mismatch = (
        asset_has_grocery_domain(fields)
        and not query_has_grocery_domain(query, terms)
    )
    # 統計證據缺失否決：場景明確要求鐘形曲線／統計圖表時，藍色抽象背景
    #（Pixabay 45902、45903）只有 data 一詞、沒有任何統計證據，不得入選。
    statistics_mismatch = statistics_evidence_missing(fields, query, terms)
    # 量表領域錯配否決（J-R1，run 48935236439）：車諾比控制室、軍車儀表
    # 板、咖啡機都是對 "gauge" 的真高分，CLIP 攔不住；標題／標籤命中
    # gauge 否決清單（chernobyl／nuclear／military／espresso 等）時直接
    # 否決，不看 CLIP 分數。與 medical／grocery 共用同一 domain_mismatch_reason
    #（含核電／咖啡／軍武主題例外與 dashboard 汽車主題例外），不另寫分支。
    gauge_mismatch = (
        domain_mismatch_reason(fields, query, terms) == "gauge_domain_mismatch"
    )
    if medical_mismatch:
        reason = "medical_domain_mismatch"
    elif grocery_mismatch:
        reason = "grocery_domain_mismatch"
    elif statistics_mismatch:
        reason = "statistics_evidence_missing"
    elif gauge_mismatch:
        reason = "gauge_domain_mismatch"
    elif direction_mismatch:
        reason = "direction_mismatch"
    elif not keyword.get("accepted"):
        reason = keyword.get("reason") or "editor_keyword_below_threshold"
    elif clip_score is not None and clip_score < CLIP_EDITOR_VETO_FLOOR:
        reason = "clip_unrelated_below_floor"
    else:
        reason = "editor_keyword_match"
    return {
        "accepted": reason == "editor_keyword_match",
        "score": int(keyword.get("score") or 0),
        "keyword": keyword,
        "clip_score": clip_score,
        "direction_mismatch": direction_mismatch,
        "medical_mismatch": medical_mismatch,
        "grocery_mismatch": grocery_mismatch,
        "statistics_mismatch": statistics_mismatch,
        "gauge_mismatch": gauge_mismatch,
        "reason": reason,
    }


def _pick_best_editor_clip(shortlist, query, screen, terms=None):
    """Rank keyword-accepted candidates by CLIP score and return the best.

    shortlist: [(key, fields, screen_arg)] already filtered by the keyword
    rule. screen(screen_arg, query) returns the CLIP evidence dict. Stops
    early once a clearly related clip (CLIP >= CLIP_CLEAR_MATCH_SCORE) is
    found, so ranking never costs more than _EDITOR_SHORTLIST_PER_QUERY
    screenings per query. Returns (key, visual, decision) or (None, None, None).
    """
    best = None
    for key, fields, arg in shortlist:
        if broll_budget.exhausted("video_scores"):
            _audit_broll("candidate_processing_stopped", reason="episode_budget_exhausted", budget=broll_budget.snapshot())
            break
        visual = screen(arg, query)
        decision = _editor_keyword_decision(fields, query, visual, terms=terms)
        _audit_broll(
            "editor_visual_screen", query=query,
            asset_key=str(key), visual_relevance=visual,
            keyword_score=decision.get("score"), decision=decision.get("reason"),
        )
        if not decision.get("accepted"):
            continue
        clip_score = decision.get("clip_score")
        if best is None or (
            clip_score is not None
            and (best[2].get("clip_score") is None or clip_score > best[2]["clip_score"])
        ):
            best = (key, visual, decision)
        if clip_score is not None and clip_score >= CLIP_CLEAR_MATCH_SCORE:
            break
    if best is None:
        return None, None, None
    return best


def _hit_matches_query(hit, query):
    """素材標籤必須同時命中幣種（若有）與至少一至兩個具體場景詞。"""
    return bool(_score_hit_relevance(hit, query)["accepted"])



def _library_manifest(record, query, orient):
    item = {
        "provider": record.get("provider", "unknown"),
        "asset_id": f"library:{record.get('asset_key', '')}",
        "source_asset_id": record.get("source_id", ""),
        "title": record.get("title") or record.get("tags") or query,
        "creator": record.get("creator", ""),
        "source_url": record.get("source_url", ""),
        "search_query": query,
        "orientation": orient,
        "duration_seconds": record.get("duration_seconds"),
        "tags": record.get("tags", ""),
        "local_file": os.path.basename(record.get("path", "")),
        "license": record.get("license", "未確認"),
        "license_url": record.get("license_url", ""),
        "attribution_required_by_provider": record.get("attribution_required"),
        "library_asset_key": record.get("asset_key", ""),
        "reused_from_library": True,
    }
    return item


@_timed_broll_stage("broll_library_clip_encode_and_register")
def _save_short_library_clip(source_path, metadata, orient, query, visual_relevance=None):
    """Store a compact 4-second derivative for future reuse; never store the raw stock file."""
    width, height = _ORIENTATION_WH[orient]
    with tempfile.TemporaryDirectory(prefix="asset_library_clip_") as work:
        clip_path = os.path.join(work, "library_clip.mp4")
        command = [
            "ffmpeg", "-y", "-i", source_path, "-t", "4",
            "-vf",
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},fps=24,setsar=1,format=yuv420p",
            "-an", "-c:v", "libx264", "-preset", "ultrafast",
            "-crf", "29", "-pix_fmt", "yuv420p", clip_path,
        ]
        try:
            subprocess.run(
                command, check=True, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, timeout=45,
            )
            if not os.path.isfile(clip_path):
                return None
            record = media_asset_library.register_asset_file(
                clip_path,
                media_type="video",
                provider="Pixabay",
                source_id=f"pixabay:{metadata.get('id')}:{orient}",
                title=str(metadata.get("tags") or query),
                creator=str(metadata.get("user") or ""),
                source_url=str(metadata.get("pageURL") or ""),
                search_query=query,
                tags=str(metadata.get("tags") or ""),
                orientation=orient,
                duration_seconds=4.0,
                license_name="Pixabay Content License",
                license_url="https://pixabay.com/service/license/",
                license_status="commercial_allowed_with_restrictions",
                attribution_required=False,
                auto_reuse=True,
            )
            if record and visual_relevance and visual_relevance.get("available"):
                media_asset_library.set_visual_screening(
                    record, query, visual_relevance,
                    "open_clip:ViT-B-32:laion2b_s34b_b79k",
                )
            return record
        except (OSError, subprocess.SubprocessError) as error:
            print(f"[Asset Library] 無法建立 4 秒素材副本：{error}")
            return None


@broll_budget.track_operation
@_timed_broll_stage("broll_reel_total")
def fetch_pixabay_broll(keywords, orientation=HORIZONTAL, cache_dir="assets/broll_cache", source_text=None):
    """取得一支 1080p 實景動態影片的本地快取路徑。

    參數：
        keywords: 英文關鍵字，可為字串（以逗號分隔）或字串清單。空白或含中文的項目會被排除；
                  若沒有剩餘的有效主題詞，直接回傳 None，不使用無關通用素材。
        orientation: "horizontal"（16:9）或 "vertical"（9:16）。
        cache_dir: 快取資料夾。
        source_text: 該場景的中文口播／投影片文字；有提供時評分詞彙改用
            編輯器的 suggested_editor_keywords(source_text)，沒有時維持
            以搜尋查詢本身為唯一詞彙的舊行為。

    回傳：
        成功時回傳本地 MP4 檔案路徑並印出成功日誌；無金鑰、查無結果、API 錯誤
        或逾時一律印出對應日誌後回傳 None。
    """
    orient = _orientation(orientation)
    _episode_stats[orient]["requested"] += 1
    cache_path = _cache_dir(cache_dir)
    used = _episode_used[orient]
    editor_terms = None
    if source_text and str(source_text).strip():
        editor_terms = suggested_editor_keywords(source_text)
        if not [term for term in editor_terms if term not in EDITOR_GENERIC_TERMS]:
            editor_terms = None

    # 先查本地素材庫；只要有足夠相關素材，就不必呼叫 Pixabay API。
    queries = _rank_queries_by_history(_clean_keywords(keywords))
    # G3 單詞退回：複合查詢 0 接受時（run 48917004431 的 S1：8 候選全因
    # 關鍵字分數 0-1 被拒），用查詢裡的前兩個單詞再試一次。單詞查詢排在
    # 複合查詢之後，只在複合查詢沒填滿時才會被用到；評分時單詞本身就是
    # 計分詞彙（見 _terms_for_query），否則溫度計素材對加密詞彙仍是 0 分。
    fallback_words = single_word_fallback_queries(queries)
    if fallback_words:
        known = {str(item).lower() for item in queries}
        queries = list(queries) + [word for word in fallback_words if word.lower() not in known]
    _audit_broll("search_plan", orientation=orient, query_count=len(queries), queries=queries)
    if not queries:
        _episode_stats[orient]["failed"] += 1
        _audit_broll("search_skipped", orientation=orient, reason="no_specific_keywords")
        print("[Pixabay B-Roll] 本段沒有可驗證的主題關鍵字，改用原生動態背景。")
        return None

    library_lookup_started_at = time.monotonic()
    try:
        library_matches = media_asset_library.find_assets_many(
            queries, media_type="video", orientation=orient, limit=50,
        )
    finally:
        record_stage(
            "broll_asset_library_lookup",
            time.monotonic() - library_lookup_started_at,
            orientation=orient,
            query_count=len(queries),
            candidate_count=sum(len(items) for items in (library_matches.values() if "library_matches" in locals() else [])),
        )
    for query in queries:
        if broll_budget.exhausted("video_scores"):
            _audit_broll("candidate_processing_stopped", reason="episode_budget_exhausted", budget=broll_budget.snapshot())
            break
        cached = library_matches.get(query, [])
        _audit_broll("library_search", provider="asset_library", query=query,
                     orientation=orient, candidate_count=len(cached))
        excluded_library = {
            value.split(":", 1)[-1]
            for value in _episode_used_ids
            if str(value).startswith("library:")
        }
        record = None
        relevance = None
        visual = None
        shortlist = []
        for candidate in cached:
            if broll_budget.exhausted("video_scores"):
                _audit_broll("candidate_processing_stopped", reason="episode_budget_exhausted", budget=broll_budget.snapshot())
                break
            if candidate.get("asset_key") in excluded_library:
                continue
            candidate_relevance = _editor_keyword_decision(
                _candidate_fields(candidate), query,
                terms=_terms_for_query(query, editor_terms, fallback_words),
            )
            _audit_broll("library_candidate", query=query, asset_key=candidate.get("asset_key"), title=candidate.get("title", ""), tags=candidate.get("tags", ""), relevance=candidate_relevance)
            if candidate_relevance["accepted"]:
                shortlist.append((candidate, candidate_relevance))
                if len(shortlist) >= _EDITOR_SHORTLIST_PER_QUERY:
                    break
                continue
            _audit_broll(
                "metadata_rejected", provider="asset_library", query=query,
                asset_id=str(candidate.get("asset_key") or ""),
                reason=candidate_relevance.get("reason"), relevance=candidate_relevance,
            )
        if shortlist:
            best_key, best_visual, best_decision = _pick_best_editor_clip(
                [(candidate.get("asset_key"), _candidate_fields(candidate), candidate) for candidate, _ in shortlist],
                query,
                lambda candidate, query: _score_video_relevance(candidate["path"], query, candidate),
                terms=_terms_for_query(query, editor_terms, fallback_words),
            )
            if best_key is not None:
                record = next(
                    candidate for candidate, _ in shortlist
                    if str(candidate.get("asset_key")) == str(best_key)
                )
                relevance, visual = best_decision, best_visual
            else:
                for candidate, _ in shortlist:
                    _audit_broll(
                        "library_rejected", query=query,
                        asset_key=candidate.get("asset_key"),
                        reason="clip_unrelated_below_floor",
                    )
                continue
        if record:
            local = record["path"]
            _audit_broll(
                "library_visual_screen", query=query,
                asset_key=record.get("asset_key"), title=record.get("title", ""),
                visual_relevance=visual,
            )
            media_asset_library.mark_asset_used(record)
            library_id = f"library:{record['asset_key']}"
            _episode_used_ids.add(library_id)
            used.append(library_id)
            _episode_stats[orient]["success"] += 1
            library_item = _library_manifest(record, query, orient)
            library_item["relevance_score"] = relevance["score"]
            library_item["relevance_reason"] = relevance["reason"]
            library_item["visual_relevance"] = visual
            _episode_manifest.append(library_item)
            _audit_broll("selected", query=query, provider="asset_library", asset_id=library_id, title=record.get("title", ""), relevance=relevance, visual_relevance=visual)
            print(f"[Asset Library] 命中既有素材：{query} -> {os.path.basename(local)}")
            return local

    if not _api_key():
        _episode_stats[orient]["missing_key"] += 1
        for query in queries:
            _audit_broll("search_skipped", provider="Pixabay", query=query, orientation=orient, reason="missing_api_key")
        print("[Pixabay B-Roll] 本地素材庫沒有命中，且未偵測到 PIXABAY_API_KEY")
        return None

    last_reason = "查無結果"
    for query in queries[:_MAX_QUERIES_PER_REEL]:
        if broll_budget.exhausted("api_requests") or broll_budget.exhausted("video_scores"):
            _audit_broll("search_stopped", reason="episode_budget_exhausted", budget=broll_budget.snapshot())
            break
        hits = _query_pixabay(query, orient)
        _audit_broll("search", provider="Pixabay", query=query, orientation=orient, candidate_count=len(hits), error=_LAST_QUERY_ERROR or None)
        if not hits:
            if _LAST_QUERY_ERROR:
                last_reason = _LAST_QUERY_ERROR
            continue
        # 嚴格禁止同一支 Pixabay 影片在同一集重複使用（橫式／直式共用 ID 集合）。
        for hit in hits:
            if broll_budget.exhausted("video_scores") or broll_budget.exhausted("downloads"):
                _audit_broll("candidate_processing_stopped", reason="episode_budget_exhausted", budget=broll_budget.snapshot())
                break
            video_id = hit.get("id")
            if video_id is None:
                _audit_broll("candidate_skipped", provider="Pixabay", query=query, title=str(hit.get("title") or hit.get("tags") or ""), tags=str(hit.get("tags") or ""), reason="missing_asset_id")
                continue
            if video_id in _episode_used_ids or str(video_id) in _history_used_ids:
                _audit_broll("candidate_skipped", provider="Pixabay", query=query, asset_id=str(video_id), title=str(hit.get("title") or hit.get("tags") or ""), tags=str(hit.get("tags") or ""), reason="already_used")
                continue
            relevance = _editor_keyword_decision(
                _candidate_fields(hit), query,
                terms=_terms_for_query(query, editor_terms, fallback_words),
            )
            _audit_broll("candidate", provider="Pixabay", query=query, asset_id=str(video_id), title=str(hit.get("title") or hit.get("tags") or ""), tags=str(hit.get("tags") or ""), source_url=str(hit.get("pageURL") or ""), relevance=relevance)
            if not relevance["accepted"]:
                _audit_broll("metadata_rejected", provider="Pixabay", query=query,
                             asset_id=str(video_id), reason=relevance.get("reason"), relevance=relevance)
                continue
            video_url = _pick_video_url(hit)
            if not video_url:
                continue
            ext = os.path.splitext(video_url.split("?")[0])[1] or ".mp4"
            dest = os.path.join(cache_path, f"{orient}_{video_id}{ext}")
            if os.path.exists(dest):
                local = dest
            else:
                if not _download(video_url, dest):
                    last_reason = "下載失敗"
                    _audit_broll("download_failed", provider="Pixabay", query=query,
                                 asset_id=str(video_id), reason=last_reason)
                    continue
                local = dest
            visual = _score_video_relevance(local, query)
            _audit_broll(
                "pixabay_visual_screen", query=query, asset_id=str(video_id),
                title=str(hit.get("title") or ""), source_url=str(hit.get("pageURL") or ""),
                visual_relevance=visual,
            )
            relevance = _editor_keyword_decision(
                _candidate_fields(hit), query, visual,
                terms=_terms_for_query(query, editor_terms, fallback_words),
            )
            if not relevance.get("accepted"):
                last_reason = relevance.get("reason", "視覺關聯性未達門檻")
                _audit_broll(
                    "candidate_rejected", query=query, asset_id=str(video_id),
                    reason=last_reason, visual_relevance=visual,
                )
                continue
            used.append(video_id)
            _episode_used_ids.add(video_id)
            _episode_stats[orient]["success"] += 1
            # 保留 Pixabay API 回傳的原始來源資訊，供 YouTube 說明欄與稽核檔使用。
            _episode_manifest.append({
                "provider": "Pixabay",
                "asset_id": str(video_id),
                "title": str(hit.get("tags") or query).strip(),
                "creator": str(hit.get("user") or "").strip(),
                "source_url": str(hit.get("pageURL") or "").strip(),
                "search_query": query,
                "orientation": orient,
                "duration_seconds": hit.get("duration"),
                "tags": str(hit.get("tags") or "").strip(),
                "local_file": os.path.basename(local),
                "license": "Pixabay Content License",
                "license_url": "https://pixabay.com/service/license/",
                "attribution_required_by_provider": False,
                "reused_from_library": False,
                "relevance_score": relevance["score"],
                "relevance_reason": relevance["reason"],
                "visual_relevance": visual,
            })
            _audit_broll("selected", query=query, provider="Pixabay", asset_id=str(video_id), title=str(hit.get("tags") or query), relevance=relevance, visual_relevance=visual)
            library_record = _save_short_library_clip(local, hit, orient, query, visual)
            if library_record:
                media_asset_library.mark_asset_used(library_record)
                _episode_manifest[-1]["library_asset_key"] = library_record.get("asset_key", "")
            _record_history(_episode_manifest[-1:])
            _audit_broll("selected", query=query, provider="Pixabay", asset_id=str(video_id), title=str(hit.get("title") or hit.get("tags") or ""), relevance=relevance)
            print(
                f"[Pixabay B-Roll] 成功套用實景動態影片：{query} -> "
                f"{os.path.basename(local)}"
            )
            return local

    _episode_stats[orient]["failed"] += 1
    print(f"[Pixabay B-Roll] 查詢失敗 ({last_reason})，不重複使用舊素材，回傳無素材")
    return None

def _candidate_search_plan(remaining_needed, query_count):
    """Oversample candidates so the editor keyword rule has a real pool to pick from."""
    remaining = max(1, int(remaining_needed or 1))
    available_queries = max(1, int(query_count or 1))
    candidate_target = min(_MAX_CANDIDATES_PER_REEL, max(4, min(8, remaining * 2)))
    query_diversity_target = min(3, available_queries)
    per_query_target = max(
        1, (candidate_target + query_diversity_target - 1) // query_diversity_target
    )
    return {
        "candidate_target": candidate_target,
        "query_diversity_target": query_diversity_target,
        "per_query_target": per_query_target,
    }


# I2：釘選照片（溫度計／氣壓計）是已驗證的橫式開場候選（CLIP 0.3267）。
# 主片走 video-first，影片夠用時照片永遠沒機會進 reel（H 輪 S1 只有
# Shorts 用到釘選照）。橫式 reel 在溫度計／氣壓計查詢時先取一支
# 8 秒釘選照片慢推鏡放在最前面，再接影片串接。
PINNED_LEAD_SECONDS = 8.0

# L-R4：單張照片最多承擔 _PHOTO_HOLD_SECONDS 秒；無影片候選時以不同
# 照片輪替補滿，而不是同一張照片循環重播（K 輪 run 48947872004 的
# 歷史段 118 秒只剩一張 CD 光碟照循環，同一張照片撐了約 100 秒）。
# 每幕最多取 _MAX_DISTINCT_PHOTOS_PER_REEL 張不同照片；取完仍不足時
# 才循環這組不同照片（每張連續持有仍 ≤7 秒、重現間隔拉長到整組長度）。
_PHOTO_HOLD_SECONDS = 7.0
_MAX_DISTINCT_PHOTOS_PER_REEL = 6
_PHOTO_MOTION_ROTATION = ("slow_zoom_in", "pan_left", "slow_zoom_out", "pan_right")


def _distinct_photo_reels(queries, orient, target_seconds, *, explicit_scenes=False,
                           source_text=None, max_photos=_MAX_DISTINCT_PHOTOS_PER_REEL,
                           already_covered=0.0):
    """Fetch up to ``max_photos`` DISTINCT photo-motion reels, each <= 7s.

    Successive calls exclude already-used images (the episode manifest),
    so each fetch returns a different photo while Pixabay keeps supplying
    new ones. Stops early when the target is covered, the episode budget
    is exhausted, the fetch fails, or a fetch returns no NEW image (the
    same photo again — looping it here would defeat the rotation).
    Returns a list of (reel_path, duration_seconds).
    """
    reels = []
    seen_ids = set()
    covered = float(already_covered or 0.0)
    while covered + 0.15 < float(target_seconds) and len(reels) < max_photos:
        if broll_budget.exhausted("elapsed_seconds"):
            break
        before = len(_episode_manifest)
        try:
            kwargs = {
                "orientation": orient,
                "motion": _PHOTO_MOTION_ROTATION[len(reels) % len(_PHOTO_MOTION_ROTATION)],
            }
            if explicit_scenes:
                kwargs["explicit_scenes"] = True
            if source_text:
                kwargs["source_text"] = source_text
            reel = fetch_pixabay_image_reel(queries, _PHOTO_HOLD_SECONDS, **kwargs)
        except Exception as error:
            _audit_broll("image_fallback_error", error=type(error).__name__)
            reel = None
        if not reel or not os.path.isfile(reel):
            break
        duration = _probe_media_duration(reel) or _PHOTO_HOLD_SECONDS
        reels.append((reel, duration))
        covered += duration
        if len(_episode_manifest) <= before:
            # 未新增照片：取回的是已用過的同一張，下一輪只會重複，停止。
            break
        new_entry = _episode_manifest[-1] if _episode_manifest else {}
        asset_id = str((new_entry or {}).get("asset_id") or "")
        if asset_id:
            if asset_id in seen_ids:
                break
            seen_ids.add(asset_id)
    return reels


def _patch_image_manifest_offset(offset_seconds, *, pinned_only=False):
    """Set segment_offset_seconds on the latest image manifest entry.

    fetch_pixabay_image_reel appends its entry without a reel offset
    (it does not know where the clip lands in the final reel); the
    caller patches it once the position is known. Manifest slices are
    by index and already-serialized records are unaffected, so patching
    the shared dict cannot corrupt another scene's record.
    """
    pinned_ids = {
        f"pixabay-image:photo:{photo_id}"
        for ids in (media_asset_library.PINNED_PHOTO_IDS or {}).values()
        for photo_id in ids
    }
    for entry in reversed(_episode_manifest):
        if not isinstance(entry, dict) or entry.get("asset_type") != "image":
            continue
        if pinned_only and str(entry.get("asset_id") or "") not in pinned_ids:
            continue
        entry["segment_offset_seconds"] = round(float(offset_seconds), 3)
        return True
    return False


def _pinned_photo_lead_reel(queries, orientation, *, explicit_scenes=False, source_text=None):
    """Return a short motion clip of a pinned photo for the reel lead, or None.

    Only for horizontal reels whose queries mention a pinned term
    (thermometer/gauge). The photo goes through the same image path as
    Shorts (fetch_pixabay_image_reel -> _fetch_pinned_photo), so it is
    CLIP-screened and library-registered, not a blind pick. Any failure
    returns None: the reel continues without a lead.
    """
    if str(orientation or "").lower() != HORIZONTAL:
        return None
    pinned_words = set(media_asset_library.PINNED_PHOTO_IDS or {})
    if not any(
        word in str(query or "").lower()
        for query in (queries or [])
        for word in pinned_words
    ):
        return None
    try:
        reel = fetch_pixabay_image_reel(
            list(queries or []), PINNED_LEAD_SECONDS,
            orientation=HORIZONTAL, image_types=("photo",),
            motion="slow_zoom_in", explicit_scenes=explicit_scenes,
            source_text=source_text,
        )
    except Exception as error:  # noqa: BLE001 - 釘選失敗只落回無開場照片
        print(f"[Pixabay B-Roll] 釘選開場照片失敗：{type(error).__name__}")
        return None
    if not reel or not os.path.isfile(reel):
        return None
    return reel


@broll_budget.track_operation
def fetch_pixabay_broll_reel(
    keywords,
    duration_seconds,
    orientation=HORIZONTAL,
    cache_dir="assets/broll_cache",
    clip_seconds=4.0,
    max_clips=4,
    explicit_scenes=False,
    source_text=None,
):
    """建立動態背景串接：每個來源取約 4-5 秒；同一來源可取多段不同偏移
    （開頭、5 秒處、10 秒處…），素材不足時才以圖片、原生動態底片補尾。

    source_text: 該場景的中文口播／投影片文字；有提供時，評分詞彙改用
    編輯器的 suggested_editor_keywords(source_text)（與素材編輯器同一套
    查表規則），且前三個非 generic 建議詞也會加入 Pixabay 搜尋查詢，
    讓搜尋本身就找得到編輯器會接受的素材。沒有 source_text 時維持
    以搜尋查詢本身為唯一詞彙的舊行為。
    """
    orient = _orientation(orientation)
    target_duration = max(0.1, float(duration_seconds or 0.1))
    clip_seconds = max(3.0, min(5.0, float(clip_seconds)))
    max_clips = max(1, min(24, int(max_clips)))
    required = min(max_clips, max(1, int((target_duration + clip_seconds - 0.001) // clip_seconds)))
    editor_terms = None
    if source_text and str(source_text).strip():
        editor_terms = suggested_editor_keywords(source_text)
        if not [term for term in editor_terms if term not in EDITOR_GENERIC_TERMS]:
            editor_terms = None

    # 先用最多 6 組口播主題查詢；只有辨識出相同場景類型時，
    # 才補最多 2 組同題材備援，避免每頁都搜尋交易螢幕／行情圖。
    specific_queries = _clean_keywords(
        keywords, explicit_scenes=explicit_scenes,
    )
    if not explicit_scenes:
        specific_queries = _rank_queries_by_history(specific_queries)
    queries = list(specific_queries[:6])
    if not explicit_scenes:
        for fallback_query in _contextual_fallback_queries(specific_queries, limit=2):
            if fallback_query.lower() not in {item.lower() for item in queries}:
                queries.append(fallback_query)
    if editor_terms:
        # 編輯器建議詞是 Pixabay 友善的短詞（Bitcoin、market data），放前面
        # 讓主題素材優先被搜到與選上；描述性查詢仍保留在後面補充畫面概念。
        lead_terms = [
            term for term in editor_terms
            if term not in EDITOR_GENERIC_TERMS
        ][:3]
        lowered = {item.lower() for item in queries}
        queries = [term for term in lead_terms if term.lower() not in lowered] + queries
    queries = queries[:_MAX_QUERIES_PER_REEL]
    # G3 單詞退回（與 fetch_pixabay_broll 相同機制）：複合查詢 0 接受時，
    # 用場景自己的查詢裡的前兩個單詞再試一次。必須從 specific_queries
    # 衍生：lead terms 是編輯器通用詞（cryptocurrency price chart），
    # 從它們衍生只會得到 price/chart 這類通用詞，蓋掉真正的場景詞。
    # 評分時單詞本身就是計分詞彙（見 _terms_for_query）。
    fallback_words = single_word_fallback_queries(specific_queries)
    if fallback_words:
        known = {str(item).lower() for item in queries}
        queries = list(queries) + [word for word in fallback_words if word.lower() not in known]
    # P 輪：毒查詢在發搜尋／查本地庫之前先清掉——裸字 "price"（加油站油槍
    # 照 asset 175）、"cryptocurrency price chart"（GME 報價照、旅遊訂房
    # 網站）不得出現在任何一組查詢裡；清完為空的查詢直接丟棄。
    queries = list(dict.fromkeys(
        cleaned for cleaned in (sanitize_pixabay_query(query) for query in queries)
        if cleaned
    ))
    _audit_broll("search_plan", orientation=orient, query_count=len(queries), queries=queries, required_clips=required)
    if not queries:
        _episode_stats[orient]["requested"] += required
        _episode_stats[orient]["failed"] += required
        _audit_broll("search_skipped", orientation=orient, reason="no_specific_keywords", required_clips=required)
        print("[Pixabay B-Roll] 沒有足夠具體的主題關鍵字，不使用無關素材。")
        return None
    # I2：橫式＋釘選詞查詢時，先取釘選照片當 reel 開場（8 秒慢推鏡）。
    # 放在影片搜尋之前：照片是開場畫面，不是影片不夠時的補尾。
    pinned_lead_reel = _pinned_photo_lead_reel(
        queries, orient, explicit_scenes=explicit_scenes, source_text=source_text,
    )
    pinned_lead_duration = 0.0
    if pinned_lead_reel:
        pinned_lead_duration = (
            _probe_media_duration(pinned_lead_reel) or PINNED_LEAD_SECONDS
        )
        _patch_image_manifest_offset(0.0, pinned_only=True)
        _audit_broll("pinned_lead_selected", query=(queries[0] if queries else ""),
                     duration_seconds=round(pinned_lead_duration, 3),
                     path=os.path.basename(pinned_lead_reel))
    # 優先從本地素材庫補片；不足的段數才查詢 Pixabay。
    selected = []
    selected_library_keys = set()
    library_matches = media_asset_library.find_assets_many(
        queries, media_type="video", orientation=orient, limit=100,
    )
    for query in queries:
        if broll_budget.exhausted("video_scores") or broll_budget.exhausted("elapsed_seconds"):
            _audit_broll("candidate_processing_stopped", reason="episode_budget_exhausted", budget=broll_budget.snapshot())
            break
        remaining = required - len(selected)
        if remaining <= 0:
            break
        cached_items = library_matches.get(query, [])
        _audit_broll("library_search", provider="asset_library", query=query,
                     orientation=orient, candidate_count=len(cached_items))
        previously_used_library = {
            str(value).split(":", 1)[-1]
            for value in _episode_used_ids
            if str(value).startswith("library:")
        }
        shortlist = []
        for record in cached_items:
            if broll_budget.exhausted("video_scores"):
                _audit_broll("candidate_processing_stopped", reason="episode_budget_exhausted", budget=broll_budget.snapshot())
                break
            key = str(record.get("asset_key") or "")
            if key in selected_library_keys or key in previously_used_library:
                continue
            relevance = _editor_keyword_decision(
                _candidate_fields(record), query,
                terms=_terms_for_query(query, editor_terms, fallback_words),
            )
            _audit_broll("library_candidate", query=query, asset_key=key, title=record.get("title", ""), tags=record.get("tags", ""), relevance=relevance)
            if not relevance["accepted"]:
                _audit_broll("metadata_rejected", provider="asset_library", query=query,
                             asset_id=key, reason=relevance.get("reason"), relevance=relevance)
                continue
            shortlist.append((record, relevance))
            if len(shortlist) >= _EDITOR_SHORTLIST_PER_QUERY:
                break
        if not shortlist:
            continue
        best_key, best_visual, best_decision = _pick_best_editor_clip(
            [(record.get("asset_key"), _candidate_fields(record), record) for record, _ in shortlist],
            query,
            lambda record, query: _score_video_relevance(record["path"], query, record),
            terms=_terms_for_query(query, editor_terms, fallback_words),
        )
        if best_key is None:
            for record, _ in shortlist:
                _audit_broll(
                    "library_rejected", query=query,
                    asset_key=str(record.get("asset_key") or ""),
                    reason="clip_unrelated_below_floor",
                )
            continue
        record = next(
            item for item, _ in shortlist
            if str(item.get("asset_key")) == str(best_key)
        )
        visual = best_visual
        relevance = best_decision
        _audit_broll(
            "library_visual_screen", query=query, asset_key=str(record.get("asset_key") or ""),
            title=record.get("title", ""), visual_relevance=visual,
        )
        media_asset_library.mark_asset_used(record)
        selected_library_keys.add(str(record.get("asset_key") or ""))
        _episode_used_ids.add(f"library:{record.get('asset_key')}")
        _episode_used[orient].append(f"library:{record.get('asset_key')}")
        selected.append((
            record["path"],
            {
                "id": record.get("source_id") or str(record.get("asset_key") or ""),
                "tags": record.get("tags", ""),
                "user": record.get("creator", ""),
                "pageURL": record.get("source_url", ""),
                "duration": record.get("duration_seconds"),
                "provider": record.get("provider", "unknown"),
                "license": record.get("license", ""),
                "license_url": record.get("license_url", ""),
                "library_asset_key": str(record.get("asset_key") or ""),
                "reused_from_library": True,
            },
            f"library:{record.get('asset_key')}",
            query,
            True,
            visual,
        ))
        if len(selected) >= required:
            break
    if selected:
        print(f"[Asset Library] 已從本地素材庫先取得 {len(selected)}/{required} 段。")

    candidate_hits = []
    query_by_id = {}
    # 關鍵字規則決定接受、CLIP 只否決完全無關者；只取「每個缺口一個候選」
    # 會讓第一組搜尋命中的影片耗盡候選池。最多保留 24 個候選，跨至少兩組
    # 場景查詢分散來源，同時維持既有全片預算。
    remaining_needed = max(0, required - len(selected))
    search_plan = _candidate_search_plan(remaining_needed, len(queries))
    candidate_target = search_plan["candidate_target"]
    query_diversity_target = search_plan["query_diversity_target"]
    per_query_target = search_plan["per_query_target"]
    _audit_broll(
        "candidate_pool_plan",
        orientation=orient,
        required_clips=required,
        already_selected=len(selected),
        candidate_target=candidate_target,
        query_diversity_target=query_diversity_target,
        per_query_target=per_query_target,
        strategy="clip_rejection_oversampling_across_scene_queries",
    )
    if len(selected) < required and not _api_key():
        _episode_stats[orient]["missing_key"] += required - len(selected)
        for query in queries:
            _audit_broll("search_skipped", provider="Pixabay", query=query, orientation=orient, reason="missing_api_key")
    if len(selected) < required and _api_key():
        for query_index, query in enumerate(queries[:_MAX_QUERIES_PER_REEL]):
            if (
                len(candidate_hits) >= candidate_target
                and query_index + 1 >= query_diversity_target
            ):
                break
            query_start_count = len(candidate_hits)
            # Keep at least one probe on each diversity query, even if an earlier
            # broad query already filled the nominal candidate target.
            query_goal = max(1, min(
                per_query_target, max(0, candidate_target - len(candidate_hits))
            ))
            # Reuse already fetched, still-unused episode candidates before making another provider request.
            pool_hits = _episode_pool_candidates(query, orient, limit=query_goal, terms=editor_terms)
            for hit, relevance, origin_query in pool_hits:
                asset_id = hit.get("id")
                if asset_id is None or str(asset_id) in query_by_id:
                    continue
                candidate_hits.append(hit)
                query_by_id[asset_id] = query
                _audit_broll("cross_scene_pool_reuse", query=query, query_index=query_index + 1,
                             origin_query=origin_query, asset_id=str(asset_id), relevance=relevance)
                if len(candidate_hits) - query_start_count >= query_goal:
                    break
            if len(candidate_hits) - query_start_count < query_goal:
                if broll_budget.exhausted("api_requests") or broll_budget.exhausted("video_scores"):
                    _audit_broll("search_stopped", reason="episode_budget_exhausted",
                                 query_index=query_index + 1, budget=broll_budget.snapshot())
                    break
                hits = _query_pixabay(query, orient)
                if _LAST_QUERY_SOURCE == "network" and not _LAST_QUERY_ERROR:
                    _record_query_feedback(query, "hits" if hits else "no_hits")
                _audit_broll("search", provider="Pixabay", query=query,
                             query_index=query_index + 1,
                             candidate_count=len(hits), candidate_goal=query_goal,
                             error=_LAST_QUERY_ERROR or None,
                             request_source=_LAST_QUERY_SOURCE)
                random.shuffle(hits)
                for hit in hits:
                    video_id = hit.get("id")
                    if video_id is None:
                        _audit_broll("candidate_skipped", provider="Pixabay", query=query, query_index=query_index + 1,
                                     title=str(hit.get("title") or hit.get("tags") or ""),
                                     tags=str(hit.get("tags") or ""), reason="missing_asset_id")
                        continue
                    # P 輪：黑名單 asset id（加油站 175、旅遊網站 29840、
                    # GME 報價照 5986888／6882754／6982336）即使被搜回來也
                    # 直接跳過，不得進入候選。
                    if is_banned_pixabay_asset_id(video_id):
                        _audit_broll("candidate_skipped", provider="Pixabay", query=query, query_index=query_index + 1,
                                     asset_id=str(video_id), title=str(hit.get("title") or hit.get("tags") or ""),
                                     tags=str(hit.get("tags") or ""), reason="banned_pixabay_asset_id")
                        continue
                    if video_id in _episode_used_ids or str(video_id) in _history_used_ids or video_id in query_by_id:
                        _audit_broll("candidate_skipped", provider="Pixabay", query=query, query_index=query_index + 1,
                                     asset_id=str(video_id), title=str(hit.get("title") or hit.get("tags") or ""),
                                     tags=str(hit.get("tags") or ""), reason="already_used_or_duplicate")
                        continue
                    relevance = _editor_keyword_decision(
                        _candidate_fields(hit), query,
                        terms=_terms_for_query(query, editor_terms, fallback_words),
                    )
                    _audit_broll("candidate", provider="Pixabay", query=query, query_index=query_index + 1,
                                 asset_id=str(video_id), title=str(hit.get("title") or hit.get("tags") or ""),
                                 tags=str(hit.get("tags") or ""), source_url=str(hit.get("pageURL") or ""),
                                 relevance=relevance)
                    if not relevance["accepted"]:
                        _audit_broll("metadata_rejected", provider="Pixabay", query=query,
                                     query_index=query_index + 1, asset_id=str(video_id),
                                     reason=relevance.get("reason"), relevance=relevance)
                        continue
                    candidate_hits.append(hit)
                    query_by_id[video_id] = query
                    if len(candidate_hits) - query_start_count >= query_goal:
                        break
            # Even if the first query fills its quota, sample a second independent
            # query before stopping. If CLIP later rejects the first batch, this
            # diversity is what prevents the whole scene from falling back early.
            if (
                len(candidate_hits) >= candidate_target
                and query_index + 1 >= query_diversity_target
            ):
                break

    cache_path = _cache_dir(cache_dir)
    _episode_stats[orient]["requested"] += required
    for hit in candidate_hits:
        if len(selected) >= required:
            break
        if broll_budget.exhausted("video_scores") or broll_budget.exhausted("downloads"):
            _audit_broll("candidate_processing_stopped", reason="episode_budget_exhausted", budget=broll_budget.snapshot())
            break
        video_id = hit.get("id")
        if video_id is None or video_id in _episode_used_ids:
            continue
        video_url = _pick_video_url(hit)
        if not video_url:
            continue
        ext = os.path.splitext(video_url.split("?")[0])[1] or ".mp4"
        source_path = os.path.join(cache_path, f"{orient}_{video_id}{ext}")
        if not os.path.exists(source_path) and not _download(video_url, source_path):
            _audit_broll("download_failed", provider="Pixabay", query=query_by_id.get(video_id, ""),
                         asset_id=str(video_id), reason="下載失敗")
            continue
        source_query = query_by_id.get(video_id, queries[0] if queries else "")
        visual = _score_video_relevance(source_path, source_query)
        _audit_broll(
            "pixabay_visual_screen", query=source_query, asset_id=str(video_id),
            title=str(hit.get("title") or hit.get("tags") or ""),
            source_url=str(hit.get("pageURL") or ""), visual_relevance=visual,
        )
        decision = _editor_keyword_decision(
            _candidate_fields(hit), source_query, visual,
            terms=_terms_for_query(source_query, editor_terms, fallback_words),
        )
        if not decision.get("accepted"):
            if decision.get("reason") == "clip_unrelated_below_floor":
                _record_query_feedback(source_query, "visual_rejected")
            _audit_broll(
                "candidate_rejected", query=source_query, asset_id=str(video_id),
                reason=decision.get("reason"), visual_relevance=visual,
            )
            continue
        _episode_used[orient].append(video_id)
        _episode_used_ids.add(video_id)
        _record_query_feedback(source_query, "selected")
        selected.append((source_path, hit, str(video_id), source_query, False, visual))

    if not selected:
        # L-R4：完全沒有影片候選時，以不同照片輪替填滿場景；一張照片
        # 最多承擔 7 秒，不再把同一張照片循環重播十幾至數十秒（K 輪
        # 歷史段 118 秒只剩一張 CD 光碟照循環）。釘選開場照片（若有）
        # 算第一張不同照片；取不到新照片時才循環既有照片組填滿，仍不
        # 用 lavfi 格子補尾（格子是空畫面的主因）。
        photo_reels = []
        if pinned_lead_reel:
            photo_reels.append((pinned_lead_reel, pinned_lead_duration))
        photo_reels.extend(_distinct_photo_reels(
            queries, orient, target_duration,
            explicit_scenes=explicit_scenes, source_text=source_text,
            already_covered=sum(duration for _path, duration in photo_reels),
        ))
        if not photo_reels:
            _episode_stats[orient]["failed"] += required
            print("[Pixabay B-Roll] 本地影片、線上影片與圖片都沒有找到合適素材，改用原生動態簡報。")
            return None
        base_seconds = sum(duration for _path, duration in photo_reels)
        width, height = _ORIENTATION_WH[orient]
        reel_path = os.path.join(
            cache_path, f"reel_{orient}_image_fallback_{int(time.time() * 1000)}.mp4"
        )
        if base_seconds + 0.15 >= target_duration:
            # 不同照片已覆蓋全場：只有一張時沿用舊 fast path 直接回傳，
            # 多張時串接後裁到場景長度。
            if len(photo_reels) == 1:
                _episode_stats[orient]["success"] += 1
                _audit_broll(
                    "image_only_fallback_selected",
                    query=(queries[0] if queries else ""),
                    duration_seconds=round(base_seconds, 3),
                    distinct_photos=1,
                    query_count=len(queries),
                    path=os.path.basename(photo_reels[0][0]),
                )
                print("[Pixabay B-Roll] 沒有合格影片，已改用通過 OpenCLIP 驗證的動態照片。")
                return photo_reels[0][0]
            try:
                with tempfile.TemporaryDirectory(prefix="broll_image_fallback_") as work:
                    concat_path = os.path.join(work, "concat.txt")
                    _write_concat_list(concat_path, [path for path, _duration in photo_reels])
                    _concat_reencode(
                        concat_path, reel_path, width, height,
                        timeout=90, duration=target_duration,
                    )
                final_duration = _probe_media_duration(reel_path)
                if final_duration is not None and final_duration + 0.15 >= target_duration:
                    _episode_stats[orient]["success"] += 1
                    _audit_broll(
                        "image_only_fallback_selected",
                        query=(queries[0] if queries else ""),
                        duration_seconds=round(base_seconds, 3),
                        distinct_photos=len(photo_reels),
                        query_count=len(queries),
                        path=os.path.basename(reel_path),
                    )
                    return reel_path
            except (OSError, subprocess.SubprocessError) as error:
                _audit_broll(
                    "image_fallback_concat_error", error=type(error).__name__,
                    detail=str(getattr(error, "stderr", ""))[:500],
                )
            _episode_stats[orient]["failed"] += required
            print("[Pixabay B-Roll] 本地影片、線上影片與圖片都沒有找到合適素材，改用原生動態簡報。")
            return None
        # 不同照片不夠覆蓋全場：循環這組照片填滿（每張連續持有仍 ≤7 秒，
        # 重現間隔是整組長度，不再是同一張照片每 7 秒重現一次）。
        loop_paths = [path for path, _duration in photo_reels]
        loop_seconds = base_seconds
        cycle = 0
        while loop_seconds + 0.15 < target_duration and len(loop_paths) < 64:
            path, duration = photo_reels[cycle % len(photo_reels)]
            loop_paths.append(path)
            loop_seconds += duration
            cycle += 1
        try:
            with tempfile.TemporaryDirectory(prefix="broll_image_fallback_") as work:
                concat_path = os.path.join(work, "concat.txt")
                _write_concat_list(concat_path, loop_paths)
                _concat_reencode(
                    concat_path, reel_path, width, height,
                    timeout=90, duration=target_duration,
                )
            final_duration = _probe_media_duration(reel_path)
            if final_duration is not None and final_duration + 0.15 >= target_duration:
                _episode_stats[orient]["success"] += 1
                _audit_broll(
                    "image_only_fallback_selected",
                    query=(queries[0] if queries else ""),
                    duration_seconds=round(base_seconds, 3),
                    distinct_photos=len(photo_reels),
                    looped_media_seconds=round(loop_seconds - base_seconds, 3),
                    query_count=len(queries),
                    path=os.path.basename(reel_path),
                )
                return reel_path
        except (OSError, subprocess.SubprocessError) as error:
            _audit_broll(
                "image_fallback_concat_error", error=type(error).__name__,
                detail=str(getattr(error, "stderr", ""))[:500],
            )
        _episode_stats[orient]["failed"] += required
        print("[Pixabay B-Roll] 本地影片、線上影片與圖片都沒有找到合適素材，改用原生動態簡報。")
        return None

    width, height = _ORIENTATION_WH[orient]
    reel_path = os.path.join(
        cache_path,
        f"reel_{orient}_{int(time.time() * 1000)}_{len(selected)}.mp4",
    )
    successful_segments = 0
    segment_manifest = []
    # 同一來源只取開頭 4-5 秒會讓一集 9 幕、每幕 80-120 秒的背景幾乎全是
    # 循環重播：每幕最多 3-4 支片 x 5 秒只有約 15 秒實景。Pixabay 來源多半
    # 10-30 秒，改以多偏移取段：第一輪取開頭，第二輪起取 [n*clip_seconds,
    # (n+1)*clip_seconds) 的不同片段，同一支來源最多貢獻 4 段、整段最多
    # 24 段；同一來源的不同偏移是不同畫面，不算重複使用。額度／耗時上限
    # 仍由 broll_budget 把關，耗盡時直接停在循環補滿。
    max_reel_segments = 24
    max_offsets_per_source = 4
    with tempfile.TemporaryDirectory(prefix="broll_reel_") as work:
        segment_paths = []
        segment_counter = 0
        elapsed = 0.0

        def cut_segment(source_path, hit, video_id, source_query, from_library, visual, offset):
            """Trim one clip_seconds window at `offset` from one source.

            Returns the seconds actually appended (0 when skipped). Library
            registration and visual screening are recorded only for the
            first window (offset == 0); later windows reuse the same asset.
            """
            nonlocal elapsed, successful_segments, segment_counter
            if broll_budget.exhausted("elapsed_seconds"):
                _audit_broll("render_stopped", reason="episode_time_budget_exhausted", budget=broll_budget.snapshot())
                return 0.0
            remaining = target_duration - elapsed
            if remaining <= 0 or len(segment_paths) >= max_reel_segments:
                return 0.0
            # Pixabay API 的 duration 可能是舊資料或四捨五入值；以下載檔案實測長度為準。
            source_duration = _probe_media_duration(source_path)
            if source_duration is None:
                print(f"[Pixabay B-Roll] 無法確認素材實際長度，略過：{os.path.basename(source_path)}")
                return 0.0
            segment_duration = min(clip_seconds, remaining, source_duration - offset)
            # 只採用至少 3 秒的完整片段；尾端不足 3 秒改由原生動態背景補齊。
            if segment_duration < 3.0:
                return 0.0
            segment_path = os.path.join(work, f"segment_{segment_counter:02d}.mp4")
            segment_counter += 1
            command = [
                "ffmpeg", "-y", "-ss", f"{offset:.3f}", "-i", source_path,
                "-t", f"{segment_duration:.3f}",
                "-vf",
                f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},fps=24,setsar=1,format=yuv420p",
                "-an", "-c:v", "libx264", "-preset", "ultrafast",
                "-crf", "27", "-pix_fmt", "yuv420p", segment_path,
            ]
            try:
                subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=25)
            except (OSError, subprocess.SubprocessError):
                return 0.0
            if not (os.path.isfile(segment_path) and os.path.getsize(segment_path) > 0):
                return 0.0
            segment_paths.append(segment_path)
            elapsed += segment_duration
            successful_segments += 1
            if offset == 0 and not from_library:
                library_record = media_asset_library.register_asset_file(
                    segment_path,
                    media_type="video",
                    provider="Pixabay",
                    source_id=f"pixabay:{video_id}:{orient}",
                    title=str(hit.get("tags") or source_query or ""),
                    creator=str(hit.get("user") or ""),
                    source_url=str(hit.get("pageURL") or ""),
                    search_query=str(source_query or ""),
                    tags=str(hit.get("tags") or ""),
                    orientation=orient,
                    duration_seconds=round(segment_duration, 3),
                    license_name="Pixabay Content License",
                    license_url="https://pixabay.com/service/license/",
                    license_status="commercial_allowed_with_restrictions",
                    attribution_required=False,
                    auto_reuse=True,
                )
                library_key = (library_record or {}).get("asset_key", "")
                if library_record:
                    media_asset_library.set_visual_screening(
                        library_record, source_query, visual,
                        "open_clip:ViT-B-32:laion2b_s34b_b79k",
                    )
                    media_asset_library.mark_asset_used(library_record)
            elif from_library:
                library_key = str(hit.get("library_asset_key") or "")
            else:
                library_key = ""
            relevance = _score_hit_relevance(hit, source_query)
            segment_manifest.append({
                "provider": hit.get("provider", "Pixabay"),
                "asset_id": str(video_id),
                "title": str(hit.get("tags") or source_query or "").strip(),
                "creator": str(hit.get("user") or "").strip(),
                "source_url": str(hit.get("pageURL") or "").strip(),
                "search_query": str(source_query or ""),
                "orientation": orient,
                "duration_seconds": hit.get("duration"),
                "tags": str(hit.get("tags") or "").strip(),
                "local_file": os.path.basename(source_path),
                "license": hit.get("license") or "Pixabay Content License",
                "license_url": hit.get("license_url") or "https://pixabay.com/service/license/",
                "attribution_required_by_provider": False,
                "segment_seconds": round(segment_duration, 3),
                # I1/I2：reel 內位置（釘選開場照片之後、之前各段累加），
                # 不是來源片內偏移。舊值一律是來源偏移（首段皆 0.0），
                # preflight 無法用它定位各素材第一次出現的窗口。
                "segment_offset_seconds": round(
                    pinned_lead_duration + (elapsed - segment_duration), 3),
                "library_asset_key": library_key,
                "reused_from_library": bool(from_library),
                "relevance_score": relevance["score"],
                "relevance_reason": relevance["reason"],
                "visual_relevance": visual,
            })
            _audit_broll("selected", query=source_query, provider=hit.get("provider", "Pixabay"), asset_id=str(video_id), title=str(hit.get("title") or hit.get("tags") or ""), relevance=relevance, visual_relevance=visual)
            return segment_duration

        for offset_pass in range(max_offsets_per_source):
            if elapsed >= target_duration or len(segment_paths) >= max_reel_segments:
                break
            offset = offset_pass * clip_seconds
            for source_path, hit, video_id, source_query, from_library, visual in selected:
                if elapsed >= target_duration or len(segment_paths) >= max_reel_segments:
                    break
                if broll_budget.exhausted("elapsed_seconds"):
                    break
                cut_segment(source_path, hit, video_id, source_query, from_library, visual, offset)

        if not segment_paths:
            _episode_stats[orient]["failed"] += required
            return None

        list_path = os.path.join(work, "concat.txt")
        concat_path = os.path.join(work, "pixabay_reel.mp4")
        _write_concat_list(list_path, segment_paths)
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_path,
                 "-c:v", "copy", concat_path],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45,
            )
        except (OSError, subprocess.SubprocessError) as error:
            _episode_stats[orient]["failed"] += required
            print(f"[Pixabay B-Roll] 串接素材失敗，退回既有動態背景：{error}")
            return None

        # 影片不足的部分最多以 8 秒通過 OpenCLIP 的照片補充；剩餘時間使用原生動態簡報，避免單張照片停留過久。
        # I2：釘選開場照片在最前面，影片串接在其後、補尾照片在最後。
        timeline_paths = (
            ([pinned_lead_reel] if pinned_lead_reel else []) + [concat_path]
        )
        remainder = max(0.0, target_duration - elapsed)
        if remainder > 0.5 and not broll_budget.exhausted("elapsed_seconds"):
            image_duration = min(remainder, 8.0)
            try:
                image_kwargs = {"orientation": orient, "motion": "slow_zoom_in"}
                if explicit_scenes:
                    image_kwargs["explicit_scenes"] = True
                if source_text:
                    image_kwargs["source_text"] = source_text
                manifest_before_image = len(_episode_manifest)
                image_reel = fetch_pixabay_image_reel(
                    queries, image_duration, **image_kwargs,
                )
                if len(_episode_manifest) > manifest_before_image:
                    # 補尾照片在 reel 裡的位置：開場照片＋影片串接之後。
                    _episode_manifest[-1]["segment_offset_seconds"] = round(
                        pinned_lead_duration + elapsed, 3)
            except Exception as error:
                image_reel = None
                _audit_broll("image_fallback_error", error=type(error).__name__)
            if image_reel and os.path.isfile(image_reel) and os.path.getsize(image_reel) > 0:
                timeline_paths.append(image_reel)
                remainder = max(0.0, remainder - image_duration)
                _audit_broll(
                    "image_fallback_selected",
                    query=(queries[0] if queries else ""),
                    duration_seconds=round(image_duration, 3),
                    query_count=len(queries),
                    path=os.path.basename(image_reel),
                )
        # 剩餘時間以循環既有媒體填滿（影片 loop、照片 zoompan 重播），不再
        # 用 lavfi 格子補尾：格子是空畫面的主因，且 concat 逾時曾拖垮整幕。
        # timeline_paths 目前是 [影片串接, (照片)]；量測實際長度後依序重播
        # 直到填滿場景，最後裁到場景長度。
        media_seconds = [
            _probe_media_duration(media_path) or 0.0
            for media_path in timeline_paths
        ]
        base_seconds = sum(media_seconds)
        base_paths = list(timeline_paths)
        base_durations = list(media_seconds)
        loop_rounds = 0
        while (
            sum(media_seconds) + 0.15 < target_duration
            and loop_rounds < 64
            and any(seconds > 0 for seconds in base_durations)
        ):
            for media_path, seconds in zip(base_paths, base_durations):
                if sum(media_seconds) + 0.15 >= target_duration or loop_rounds >= 64:
                    break
                timeline_paths.append(media_path)
                media_seconds.append(seconds)
                loop_rounds += 1
        looped_seconds = round(max(0.0, sum(media_seconds) - base_seconds), 3)
        if loop_rounds:
            _audit_broll(
                "media_looped_to_fill_scene",
                query=(queries[0] if queries else ""),
                looped_seconds=looped_seconds,
                loop_rounds=loop_rounds,
                query_count=len(queries),
            )
        if len(timeline_paths) == 1 and not loop_rounds:
            os.replace(concat_path, reel_path)
        else:
            _write_concat_list(list_path, timeline_paths)
            try:
                _concat_reencode(
                    list_path, reel_path, width, height,
                    timeout=120, duration=target_duration,
                )
            except (OSError, subprocess.SubprocessError) as error:
                _episode_stats[orient]["failed"] += required
                print(f"[Pixabay B-Roll] 影片／圖片串接失敗，退回原生動態背景：{error}")
                return None

    # 最後再次量測成品，避免 FFmpeg 編碼、concat 或補尾異常造成畫面早於旁白結束。
    final_duration = _probe_media_duration(reel_path)
    if final_duration is None or final_duration + 0.15 < target_duration:
        _episode_stats[orient]["failed"] += required
        try:
            if os.path.isfile(reel_path):
                os.remove(reel_path)
        except OSError:
            pass
        print(
            f"[Pixabay B-Roll] 成品長度不足或無法驗證 "
            f"({final_duration!r}s / 目標 {target_duration:.2f}s)，退回原生動態背景。"
        )
        return None

    _episode_stats[orient]["success"] += successful_segments
    _episode_manifest.extend(segment_manifest)
    _record_history(segment_manifest)
    print(
        f"[Pixabay B-Roll] 已建立 {len(segment_paths)} 段素材串接（同一來源多偏移取段），"
        f"實測 {final_duration:.1f}s / 目標 {target_duration:.1f}s。"
    )
    return reel_path
