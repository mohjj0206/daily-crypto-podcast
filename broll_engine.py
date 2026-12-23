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
    build_search_queries,
    score_editor_keyword_match,
    score_metadata_relevance,
)
from media.broll_visual_relevance import (
    score_video_relevance, is_video_score_cached, normalise_visual_evidence,
    PRESCREEN_MEAN_SIMILARITY,
)
from media.broll_constants import (
    BROLL_REJECTED_SEEDS as _BROLL_REJECTED_SEED_VALUES,
    VISUAL_ACCEPTANCE_THRESHOLD,
    load_rejected_asset_ids,
)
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

# 素材接受規則（2026-12-13 第五輪，run 49108840641）：關鍵字評分與
# OpenCLIP 視覺門檻都要過——全 pipeline 只用一套門檻 0.22（平均分，
# 另需 ≥2 幀 ≥0.20）。過去「關鍵字決定接受、CLIP 只在 0.10 以下否決」
# 的規則，讓 visual_relevance.accepted=false 的素材照樣上片（本輪
# 7 支、28 秒）；0.10 否決已廢止，僅保留常數供 book curation 腳本使用。
CLIP_EDITOR_VETO_FLOOR = 0.10
# Selection is judged at the prescreen margin (0.235), not the finished
# 0.22 gate: round 6 prescreen passed 37/37 while finished sampling
# rejected 3 borderline scenes (0.215–0.2178). See broll_visual_relevance.
CLIP_CLEAR_MATCH_SCORE = PRESCREEN_MEAN_SIMILARITY
_EDITOR_SHORTLIST_PER_QUERY = 4
# 原生動態底圖基底色：配合全頻道亮度下限（平均 40），不再用接近全黑的底色。
NATIVE_FALLBACK_BASE_COLOR = "#1a2c47"
NATIVE_FALLBACK_GRID_COLOR = "0x4a6a8a@0.5"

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
_history_rejected_ids = set()
_HISTORY_LIMIT = 500

# 被拒素材黑名單種子：唯一來源在 media/broll_constants.py（隨 repo 走的
# 耐久層），這裡只留相容別名。326s Ledger 段的喝咖啡片段在 B 輪被拒，
# 49065438435 又被同一支選上——因為只有「已用」歷史、沒有「已拒」歷史。
# 黑名單比對時同時認 Pixabay 影片 ID、來源 URL 與本地檔名，任一命中
# 就跳過；執行期 record_broll_rejected() 寫入的 assets/broll_history.json
# 只是執行期累積（Actions cache 回存，test-mode 不回存），不能只靠它。
BROLL_REJECTED_SEEDS = _BROLL_REJECTED_SEED_VALUES

# 明顯無關的素材類別（run 49093969374 VERDICT 項目 4：綠幕佔位框、
# ADVERTISING／PLA 黑板）。以 title／tags／search_query 子字串比對；
# 這類素材的標籤常含 finance／security 等話題詞，關鍵字評分會放行，
# 所以要在關鍵字評分之外再加一道類別否決。
# 取捨：blackboard／chalkboard 會擋掉黑板手寫類素材（本頻道極少需要）、
# promotion／template 會擋掉廣告與模板類素材；誤擋時以黑名單移除單一
# 資產為準，不放寬類別。
_IRRELEVANT_STOCK_TERMS = (
    "green screen", "greenscreen", "green-screen",
    "chroma key", "chroma-key", "chroma keying",
    "advertising", "advertisement", "advertisements",
    "sales promotion", "promotion", "promotional",
    "placeholder", "mockup", "mock-up",
    "template", "alpha channel",
    "blackboard", "chalkboard",
)


def _irrelevant_stock_reason(fields):
    """Return the matched irrelevant-stock term, or None.

    fields: candidate metadata (title/tags/search_query/keywords/creator).
    """
    text_parts = []
    for key in ("title", "tags", "search_query", "keywords"):
        value = (fields or {}).get(key)
        if value:
            text_parts.append(str(value))
    text = " ".join(text_parts).lower()
    if not text:
        return None
    for term in _IRRELEVANT_STOCK_TERMS:
        if term in text:
            return term
    return None

# 本地素材優先模式：設為 1／true／yes 時，渲染只用本地素材庫，不對外
# 查 Pixabay（Mo 的 standing rule：素材事前備好、渲染只組裝）。Daily
# 排程渲染應設此旗標；備料階段（另外的流程）不設，才能繼續累積素材庫。
BROLL_LOCAL_ONLY_ENV = "BROLL_LOCAL_ONLY"


def broll_local_only_enabled():
    """是否只用本地素材庫（不對外搜尋 Pixabay）。"""
    return str(os.environ.get(BROLL_LOCAL_ONLY_ENV, "")).strip().lower() in {
        "1", "true", "yes", "on",
    }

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


# 主題備料需求（第五輪，run 49108840641／49093969374 連兩輪被拒）：
# ETF 資金流與 Ledger／硬體錢包資安主題，在本地庫裡沒有能過 0.22
# 門檻的素材。這些主題不補通用備援查詢——"investment portfolio
# analysis"、"digital asset custody security" 這類泛用查詢只會再拉回
# 無關 B-roll 充數；特定查詢找不到過門檻的素材時，直接回 None、由
# code-drawn 圖表或原生投影片承擔，並在稽核摘要與報告裡列為備料需求。
TOPIC_PREP_GAP_TERMS = (
    (("etf", "fund flows", "institutional investment"),
     "ETF 資金流", "連兩輪相關性被拒（seg11／13）；本地庫無可用素材，需人工備料"),
    (("hardware wallet", "cybersecurity breach"),
     "Ledger／硬體錢包資安", "連兩輪相關性被拒（seg15／seg8）；本地庫無可用素材，需人工備料"),
)


def _is_topic_prep_gap(queries):
    """True when any query belongs to a topic with no usable local material."""
    text = " ".join(str(query or "").lower() for query in (queries or []))
    return any(
        any(term in text for term in terms)
        for terms, _, _ in TOPIC_PREP_GAP_TERMS
    )


def topic_prep_needs(audit=None, manifest=None):
    """List topics with no usable local material, from this episode's audit.

    A topic needs manual prep when its queries were visually rejected and
    nothing was selected for them. Static known gaps (ETF／Ledger, two
    rounds rejected) are always listed when they appear in the episode;
    any other query with rejections and zero selections is listed too.
    Visual evidence is re-judged against the single 0.22 gate, so stale
    0.205 acceptances do not hide a gap.
    """
    audit_items = list(audit or [])
    rejected_by_query = {}
    selected_by_query = {}
    seen_queries = []
    for item in audit_items:
        query = str(item.get("query") or "").strip()
        if not query:
            continue
        if query not in seen_queries:
            seen_queries.append(query)
        event = str(item.get("event") or "")
        if event in ("pixabay_visual_screen", "library_visual_screen", "editor_visual_screen"):
            checked = normalise_visual_evidence(item.get("visual_relevance") or {}, prescreen=True)
            if checked.get("available") and not checked.get("accepted"):
                rejected_by_query[query] = rejected_by_query.get(query, 0) + 1
        elif event == "selected":
            selected_by_query[query] = selected_by_query.get(query, 0) + 1
    needs = []
    covered = set()
    for terms, label, note in TOPIC_PREP_GAP_TERMS:
        matched = [q for q in seen_queries if any(t in q.lower() for t in terms)]
        if not matched:
            continue
        covered.update(matched)
        needs.append({
            "topic": label,
            "queries": matched,
            "visual_rejected": sum(rejected_by_query.get(q, 0) for q in matched),
            "selected_assets": sum(selected_by_query.get(q, 0) for q in matched),
            "needs_manual_prep": True,
            "note": note,
        })
    for query in seen_queries:
        if query in covered:
            continue
        if rejected_by_query.get(query, 0) > 0 and selected_by_query.get(query, 0) == 0:
            needs.append({
                "topic": query,
                "queries": [query],
                "visual_rejected": rejected_by_query.get(query, 0),
                "selected_assets": 0,
                "needs_manual_prep": True,
                "note": "本集查詢被視覺門檻拒絕且無素材入選，需人工備料",
            })
    return needs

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
    global _history_used_ids, _query_feedback, _history_rejected_ids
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
        # 黑名單全集由 media/broll_constants.py 讀取（code 種子 ＋ 同檔的
        # rejected_asset_ids）；這裡不再自己拼一次，避免兩處來源漂移。
        # 但 _history_file() 可能被呼叫端改向（如測試用 tmp 檔），而
        # load_rejected_asset_ids() 讀的是固定路徑：該檔自己的
        # rejected_asset_ids 也要併進來，否則 record 後重載會遺失剛寫入
        # 的 key（test_daily_round3_fixes::test_item9_record_rejected_persists；
        # 第五輪 B-roll 集中化之前這裡直接讀本檔，round-trip 是通的）。
        _history_rejected_ids = set(load_rejected_asset_ids())
        rejected_here = payload.get("rejected_asset_ids", []) if isinstance(payload, dict) else []
        _history_rejected_ids.update(
            str(value) for value in rejected_here if str(value).strip()
        )
    except (OSError, ValueError, TypeError):
        _history_used_ids = set()
        _query_feedback = {}
        _history_rejected_ids = {str(value) for value in BROLL_REJECTED_SEEDS}
    return set(_history_used_ids)


def _save_history():
    path = _history_file()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    payload = {
        "version": 2,
        "used_asset_ids": sorted(_history_used_ids)[-_HISTORY_LIMIT:],
        "query_feedback": _query_feedback,
        "rejected_asset_ids": sorted(_history_rejected_ids),
    }
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(temporary, path)


def record_broll_rejected(asset_id, reason=""):
    """把一支素材加入跨集黑名單（驗收拒絕／視覺不相關），以後不再選用。"""
    global _history_rejected_ids
    key = str(asset_id or "").strip()
    if not key:
        return False
    _load_history()
    if key in _history_rejected_ids:
        return False
    _history_rejected_ids.add(key)
    _save_history()
    print(f"[B-Roll Blacklist] 已拒絕素材加入黑名單：{key}（{reason}）")
    return True


def is_broll_rejected(asset_id=None, source_url=None, local_file=None):
    """任一識別（Pixabay ID、來源 URL、本地檔名）命中黑名單即視為已拒絕。

    比對來源是 media/broll_constants.py 的全集（code 種子 ＋ 執行期
    history 檔）；本集內 record_broll_rejected() 新加、尚未落檔的 key
    也認（_history_rejected_ids 記憶體集合），以免同集內重選。
    """
    _load_history()
    from media.broll_constants import is_rejected_asset

    if is_rejected_asset(asset_id, source_url, local_file):
        return True
    candidates = []
    for value in (asset_id, source_url, local_file):
        text = str(value or "").strip()
        if text:
            candidates.append(text)
            candidates.append(os.path.basename(text))
            candidates.append(os.path.splitext(os.path.basename(text))[0])
    for candidate in candidates:
        if candidate in _history_rejected_ids:
            return True
        for rejected in _history_rejected_ids:
            if rejected and rejected in candidate:
                return True
    return False


def _is_record_rejected(record, path=None):
    """Check a library/Pixabay record against the blacklist by every identity it carries.

    asset_key covers the library copy, source_id covers the Pixabay
    ``pixabay:<id>:<orientation>`` / ``pixabay-image:photo:<id>`` form.
    """
    record = record or {}
    return bool(
        is_broll_rejected(record.get("asset_key"), record.get("source_url"), path)
        or is_broll_rejected(record.get("source_id"), record.get("source_url"), path)
    )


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


def seed_episode_used_ids(values):
    """把本集已用素材（如 manual library key）灌入片內已用清單，
    B-roll 選材時一併排除，避免 manual 與 B-roll 用到同一素材。"""
    for value in values or []:
        text = str(value or "").strip()
        if text:
            _episode_used_ids.add(text)
            if len(text) == 32 and all(ch in "0123456789abcdef" for ch in text.lower()):
                _episode_used_ids.add("library:" + text.lower())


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


def _image_record_for_path(image_path):
    """Find the library record for a resolved image path ({} when unregistered)."""
    if not image_path:
        return {}
    for item in media_asset_library._read_records():
        if os.path.join(media_asset_library.ROOT, item.get("relative_path", "")) == image_path:
            return dict(item)
    return {}


def _exclude_rejected_image(record, path, excluded_keys, excluded_sources):
    """Keep a rejected image out of the next lookup attempt."""
    record = record or {}
    if record.get("asset_key"):
        excluded_keys.add(str(record["asset_key"]))
    if record.get("source_id"):
        excluded_sources.add(str(record["source_id"]))
    if path:
        excluded_sources.add(os.path.basename(path))


def _pick_local_library_image(queries, orientation="", *, exclude_keys=None, exclude_source_ids=None):
    """本地圖片庫查詢（本地優先模式專用）：只讀已收錄的圖片，絕不對外搜尋。

    與 media_asset_library.fetch_pixabay_image 的本地分支相同的接受規則
    （編輯器關鍵字＋CLIP 否決），但不走其後的 Pixabay API 搜尋——
    該函式不在本次檔案範圍內、無法在內部加關卡，所以本地優先模式下
    由這裡取代它。回傳整筆 library record（含 path），無命中回傳 None。
    """
    from media.broll_query import score_editor_keyword_match
    from media.broll_visual_relevance import score_image_relevance, is_image_score_cached

    excluded_keys = {str(value) for value in (exclude_keys or []) if str(value)}
    excluded_sources = {str(value) for value in (exclude_source_ids or []) if str(value)}
    queries = [str(queries)] if isinstance(queries, str) else list(queries or [])
    for query in queries[:2]:
        cached = [
            item for item in media_asset_library.pick_assets(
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
            if _is_record_rejected(item, item.get("path")):
                _audit_broll(
                    "image_rejected", provider="asset_library", query=query,
                    asset_id=str(item.get("source_id") or ""),
                    reason="blacklisted_rejected_before",
                )
                continue
            if _irrelevant_stock_reason(_candidate_fields(item)):
                _audit_broll(
                    "image_rejected", provider="asset_library", query=query,
                    asset_id=str(item.get("source_id") or ""),
                    reason="irrelevant_stock_category",
                )
                continue
            keyword = score_editor_keyword_match(item, [query])
            if not keyword.get("accepted"):
                continue
            model_id = "open_clip:ViT-B-32:laion2b_s34b_b79k"
            evidence = media_asset_library.get_visual_screening(item, query, model_id)
            if evidence is None:
                if not is_image_score_cached(item["path"], query):
                    allowed, reason, snapshot = broll_budget.reserve("image_scores")
                    if not allowed:
                        print(f"[Asset Library] 圖片視覺驗證額度已用完：{reason}")
                        return None
                evidence = score_image_relevance(item["path"], query)
                if evidence.get("available"):
                    media_asset_library.set_visual_screening(item, query, evidence, model_id)
            # 圖片與影片同一把尺：預篩安全邊際 0.235（成片門檻 0.22 不變；
            # 舊 0.10 只是「完全無關」否決，會放行弱相關圖片）。
            checked = normalise_visual_evidence(evidence, prescreen=True)
            _audit_broll(
                "image_visual_screen", provider="asset_library", query=query,
                asset_id=str(item.get("source_id") or ""),
                visual_relevance=checked,
            )
            if not checked.get("available") or not checked.get("accepted"):
                continue
            print(f"[Asset Library] 命中語意驗證圖片（本地優先）：{query} -> {os.path.basename(item['path'])}")
            record = dict(item)
            record["_visual_evidence"] = checked
            return record
    return None


def _score_image_candidate(image_path, query, record=None):
    """CLIP-score one image candidate at the prescreen gate (same ruler as video).

    Persisted evidence is re-judged, never trusted; budget is reserved only
    for a fresh scoring. Returns the normalised evidence dict.
    """
    from media.broll_visual_relevance import score_image_relevance, is_image_score_cached

    model_id = "open_clip:ViT-B-32:laion2b_s34b_b79k"
    evidence = None
    if record:
        evidence = media_asset_library.get_visual_screening(record, query, model_id)
    if evidence is None:
        if not is_image_score_cached(image_path, query):
            allowed, reason, _snapshot = broll_budget.reserve("image_scores")
            if not allowed:
                evidence = {"available": False, "accepted": False, "score": 0.0,
                            "reason": reason, "model": model_id}
        if evidence is None:
            evidence = score_image_relevance(image_path, query)
            if record and evidence.get("available"):
                media_asset_library.set_visual_screening(record, query, evidence, model_id)
    checked = normalise_visual_evidence(evidence, prescreen=True)
    _audit_broll(
        "image_visual_screen", provider=(record or {}).get("provider") or "unknown",
        query=query, asset_id=str((record or {}).get("source_id") or os.path.basename(image_path)),
        visual_relevance=checked,
    )
    return checked


def pinned_entity_query_for_text(text):
    """Entity search phrase for a hand-prepared photo named in the text, or ''.

    Daily scene queries are generic English phrases that lose the named
    entity (塞勒/參議院/聯準會/高盛); the renderer prepends this phrase so
    the pinned real photo can be matched and CLIP-scored for that scene.
    """
    entry = media_asset_library.match_pinned_photo(text)
    return str(entry.get("entity_query") or "") if entry else ""


def manual_seconds_from_manifest(slide_assets, slide_duration):
    """Hand-prepared seconds among one slide's selected assets (audit accounting)."""
    try:
        cap = max(0.0, float(slide_duration or 0.0))
    except (TypeError, ValueError):
        cap = 0.0
    total = 0.0
    for item in slide_assets or []:
        if isinstance(item, dict) and item.get("hand_prepared"):
            try:
                total += max(0.0, float(item.get("segment_seconds") or 0.0))
            except (TypeError, ValueError):
                continue
    return round(min(cap, total), 3)


@broll_budget.track_operation
def fetch_pixabay_image_reel(
    keywords, duration_seconds, orientation=HORIZONTAL, image_types=None,
    motion='slow_zoom_in', explicit_scenes=False, pinned_only=False,
):
    """將通過 OpenCLIP 預篩的照片（手動備料真實照片優先）製成慢速推鏡影片。

    圖片與影片同一把 CLIP 尺：手動備料 pinned 照片、維基實體圖、本地庫與
    Pixabay 圖片全部以預篩安全邊際 0.235 計分，未計分或未過門檻的圖片
    不上片（第六輪 13 張圖片以 entity match 免計分上片、73.31s）。每張
    上片圖片的 manifest 都帶實際分數，audit 可逐張核對。
    """
    try:
        duration = max(1.0, min(float(duration_seconds), 8.0))  # Mo 2026-12-23: no long single-image segment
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
    local_only = broll_local_only_enabled()
    raw_text = " ".join(keywords) if isinstance(keywords, (list, tuple)) else str(keywords or "")
    image_path = None
    image_record = {}
    image_evidence = None
    image_source = ""
    tried_sources = set()
    # 圖片也要過黑名單與無關類別：上一輪圖片路徑完全不查黑名單，
    # 園藝 staking 照片（2448146）就是這樣進了 slide 11。
    # 本地優先模式下，維基 live 抓取與 Pixabay 圖片搜尋都會對外連線，
    # 一律改走本地庫（allow_live_fetch=False、_pick_local_library_image）。
    for _attempt in range(4):
        candidate_path = None
        candidate_record = {}
        candidate_source = ""
        if "pinned" not in tried_sources:
            tried_sources.add("pinned")
            # 手動備料真實照片優先：場景點名的人物／建築先用事前備好的
            # 真實照片，不用通用素材冒充（塞勒段陌生男子臉的根因）。
            pinned = media_asset_library.find_pinned_photo(
                [raw_text] + list(image_queries),
                exclude_keys=excluded_image_keys,
                exclude_source_ids=excluded_image_sources,
            )
            if pinned:
                candidate_record = pinned
                candidate_path = pinned.get("path")
                candidate_source = "pinned_hand_prepared"
        if not candidate_path and pinned_only:
            break
        if not candidate_path and "wiki" not in tried_sources:
            tried_sources.add("wiki")
            # 若關鍵字或旁白明確提及人名、書名或特定建築物，查詢維基百科／
            # Wikimedia Commons 對應實景或肖像；未命中再回退通用素材庫。
            # 實體圖不再免計分：下方與所有圖片同一把 CLIP 尺。
            try:
                from scripts.wiki_entity_assets import fetch_wiki_entity_image_for_text
                candidate_path = fetch_wiki_entity_image_for_text(
                    raw_text,
                    orientation=orientation,
                    exclude_keys=excluded_image_keys,
                    exclude_source_ids=excluded_image_sources,
                    allow_live_fetch=not local_only,
                )
                if candidate_path:
                    candidate_source = "wikimedia_entity"
            except Exception:
                candidate_path = None
        if not candidate_path:
            if local_only:
                candidate_record = _pick_local_library_image(
                    image_search_keywords, orientation=orientation,
                    exclude_keys=excluded_image_keys,
                    exclude_source_ids=excluded_image_sources,
                ) or {}
                candidate_path = candidate_record.get("path") if candidate_record else None
                candidate_source = "asset_library"
            else:
                candidate_path = media_asset_library.fetch_pixabay_image(
                    image_search_keywords, orientation=orientation, image_types=("photo",),
                    exclude_keys=excluded_image_keys,
                    exclude_source_ids=excluded_image_sources,
                )
                candidate_source = "pixabay_image"
        if not candidate_path or not os.path.isfile(candidate_path):
            if candidate_source in ("asset_library", "pixabay_image"):
                break
            continue
        if not candidate_record:
            candidate_record = _image_record_for_path(candidate_path)
        if _is_record_rejected(candidate_record, candidate_path):
            _audit_broll(
                "image_rejected", provider=candidate_record.get("provider") or "unknown",
                query=image_queries[0] if image_queries else "",
                asset_id=str(candidate_record.get("source_id") or os.path.basename(candidate_path)),
                reason="blacklisted_rejected_before",
            )
            _exclude_rejected_image(
                candidate_record, candidate_path,
                excluded_image_keys, excluded_image_sources,
            )
            if pinned_only:
                break
            continue
        irrelevant_term = (
            _irrelevant_stock_reason(_candidate_fields(candidate_record))
            if candidate_record else None
        )
        if irrelevant_term:
            _audit_broll(
                "image_rejected", provider=candidate_record.get("provider") or "unknown",
                query=image_queries[0] if image_queries else "",
                asset_id=str(candidate_record.get("source_id") or os.path.basename(candidate_path)),
                reason="irrelevant_stock_category", irrelevant_term=irrelevant_term,
            )
            _exclude_rejected_image(
                candidate_record, candidate_path,
                excluded_image_keys, excluded_image_sources,
            )
            if pinned_only:
                break
            continue
        # 同一把 CLIP 尺：pinned／維基實體圖也不免計分。pinned 照片以
        # manifest 的描述性 clip_queries 計分（CLIP 認不得人臉身分，
        # 「businessman speaking at a conference podium」才是可量測的
        # 畫面內容；身分由事前人工核對 manifest 保證）。
        evidence = candidate_record.get("_visual_evidence")
        if evidence is None:
            pinned_entry = candidate_record.get("_pinned_entry") or {}
            clip_queries = [
                str(q) for q in pinned_entry.get("clip_queries") or [] if str(q).strip()
            ]
            score_query = (
                " ; ".join(clip_queries) if clip_queries
                else (image_queries[0] if image_queries else raw_text)
            )
            evidence = _score_image_candidate(candidate_path, score_query, candidate_record)
        checked = normalise_visual_evidence(evidence, prescreen=True)
        if not checked.get("available") or not checked.get("accepted"):
            _audit_broll(
                "image_rejected", provider=candidate_record.get("provider") or "unknown",
                query=image_queries[0] if image_queries else "",
                asset_id=str(candidate_record.get("source_id") or os.path.basename(candidate_path)),
                reason=str(checked.get("reason") or "visual_unavailable"),
                visual_relevance=checked,
            )
            _exclude_rejected_image(
                candidate_record, candidate_path,
                excluded_image_keys, excluded_image_sources,
            )
            if pinned_only:
                break
            continue
        image_path = candidate_path
        image_record = candidate_record
        image_evidence = checked
        image_source = candidate_source
        break
    if not image_path:
        for image_query in image_queries:
            _audit_broll(
                "image_search", provider="Pixabay", query=image_query,
                orientation=orientation, candidate_count=0,
            )
        return None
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
        hand_prepared = bool(
            image_record.get("hand_prepared") or image_source == "pinned_hand_prepared"
        )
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
            "hand_prepared": hand_prepared,
            "pinned_id": str(image_record.get("pinned_id") or ""),
            "image_source": image_source,
            # 每張上片圖片都帶實際 CLIP 分數（同一把尺、預篩邊際），
            # audit 可逐張核對，不再有 entity match 免計分列。
            "visual_relevance": {
                **(image_evidence or {}),
                "method": "OpenCLIP image screening",
                "clip_screened": True,
            },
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
            hand_prepared=hand_prepared,
            pinned_id=str(image_record.get("pinned_id") or ""),
            visual_relevance=image_evidence,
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
    # 快取場景帶回來的稽核列是「上一輪」的紀錄，不是本輪的搜尋；標記起來，
    # 渲染期搜尋合規統計才不會把歷史搜尋算成本輪又對外搜了一次。
    for item in audit:
        if not isinstance(item, dict):
            continue
        row = dict(item)
        row["restored_from_cache"] = True
        _episode_audit.append(row)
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

    def _screen_accepted(item):
        # Stored "accepted" may come from the old 0.205 bar; re-judge the
        # recorded scores at the prescreen gate (0.235 margin) so the
        # summary can never report a stale or borderline pass as accepted.
        return bool(
            normalise_visual_evidence(
                item.get("visual_relevance") or {}, prescreen=True
            ).get("accepted")
        )

    # Every CLIP screening counts — editor shortlist screens and image
    # screens included. Counting only selected-asset screens is how round
    # 6 reported prescreen 37/37 while 128 visual rejections sat in the
    # same audit under editor_visual_screen.
    screen_events = (
        "pixabay_visual_screen", "library_visual_screen",
        "editor_visual_screen", "image_visual_screen",
    )
    screens = [
        item for item in audit_items
        if item.get("event") in screen_events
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
        elif event in screen_events:
            row["visual_screened"] += 1
            accepted = _screen_accepted(item)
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

    hand_prepared_items = [
        item for item in manifest_items if item.get("hand_prepared")
    ]
    image_score_rows = [
        {
            "asset_id": str(item.get("asset_id") or ""),
            "pinned_id": str(item.get("pinned_id") or ""),
            "hand_prepared": bool(item.get("hand_prepared")),
            "segment_seconds": item.get("segment_seconds"),
            "score": (item.get("visual_relevance") or {}).get("score"),
            "clip_screened": bool(
                (item.get("visual_relevance") or {}).get("clip_screened")
            ),
        }
        for item in manifest_items if item.get("asset_type") == "image"
    ]
    return {
        "visual_model": "OpenCLIP ViT-B-32 laion2b_s34b_b79k",
        "finished_threshold": VISUAL_ACCEPTANCE_THRESHOLD,
        "prescreen_threshold": PRESCREEN_MEAN_SIMILARITY,
        "hand_prepared_seconds": round(sum(
            max(0.0, float(item.get("segment_seconds") or 0.0))
            for item in hand_prepared_items
        ), 3),
        "hand_prepared_assets": len(hand_prepared_items),
        "selected_image_visual_scores": image_score_rows,
        "visual_screens": len(screens),
        "visual_scores_available": len(scores),
        "visual_accepted": sum(_screen_accepted(item) for item in screens),
        "visual_rejected": sum(not _screen_accepted(item) for item in screens),
        "topic_prep_needs": topic_prep_needs(audit_items, manifest_items),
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
            "visual_accepted": sum(_screen_accepted(item) for item in screens),
            "visual_rejected": sum(not _screen_accepted(item) for item in screens),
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
def _episode_pool_candidates(query, orientation, *, limit=10):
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
        if is_broll_rejected(asset_id, hit.get("pageURL")):
            continue
        relevance = _editor_keyword_decision(_candidate_fields(hit), query)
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
            # Persisted evidence may carry the old 0.205 bar: re-judge its
            # stored scores against the single 0.22 gate before anyone acts
            # on its "accepted" flag (run 49108840641: 0.2061 passed).
            return normalise_visual_evidence(persisted, prescreen=True)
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
    result = normalise_visual_evidence(result, prescreen=True)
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


def _concat_reencode(list_path, output_path, width, height, *, timeout=90):
    """Join mixed B-roll/photo/native clips using one normalized video profile.

    Stream-copy concat is fragile when photo-motion and native clips have
    different H.264 time bases or encoder metadata. Re-encode the mixed
    timeline to a predictable 24fps/yuv420p profile instead.
    """
    video_filter = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps=24,setsar=1,format=yuv420p"
    )
    return subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "concat", "-safe", "0", "-i", list_path,
            "-vf", video_filter, "-an",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "27",
            "-r", "24", "-pix_fmt", "yuv420p", output_path,
        ],
        check=True, capture_output=True, text=True, timeout=timeout,
    )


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

    硬性關卡（2026-12-13，run 49093969374）：本地優先模式下任何呼叫點
    都不得對外搜尋。上一輪只在 fetch_pixabay_broll（單支路徑）設了
    關卡，Daily 實際走的 fetch_pixabay_broll_reel 完全沒檢查，導致
    BROLL_LOCAL_ONLY=1 形同虛設、渲染時仍有 24 次對外搜尋。備料流程
    不設此旗標，不受影響。
    """
    global _LAST_QUERY_ERROR, _LAST_QUERY_SOURCE
    if broll_local_only_enabled():
        _LAST_QUERY_ERROR = "local_only_mode"
        _LAST_QUERY_SOURCE = "local_only"
        _audit_broll("search_blocked_local_only", provider="Pixabay", query=keyword, orientation=orientation)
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
            else:
                _episode_query_cooldown.add(cache_key)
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


def _editor_keyword_decision(fields, query, visual=None):
    """Accept only when the editor keyword rule AND the CLIP gate both pass.

    fields: candidate metadata (title/tags/search_query/keywords/creator).
    visual: CLIP evidence dict, or None when not screened yet.
    The visual gate is the single pipeline threshold 0.22 (mean, with
    >=2 frames >= 0.20), re-judged from stored scores by
    normalise_visual_evidence() — a persisted "accepted" from the old
    0.205 bar does not pass. visual=None means "not screened yet" (metadata
    pre-screen only); a present-but-unavailable result (model missing,
    budget exhausted, analysis error) fails closed: an unverified clip
    must not reach the timeline. Returns {"accepted", "score" (editor
    keyword points), "keyword", "clip_score", "direction_mismatch", "reason"}.
    """
    fields = fields or {}
    metadata = score_metadata_relevance(fields, query)
    direction_mismatch = metadata.get("reason") == "direction_mismatch"
    keyword = score_editor_keyword_match(fields, [query])
    irrelevant_term = _irrelevant_stock_reason(fields)
    clip_score = None
    visual_gate = None
    visual_reason = None
    if isinstance(visual, dict):
        checked = normalise_visual_evidence(visual, prescreen=True)
        visual_gate = bool(checked.get("accepted"))
        visual_reason = str(checked.get("reason") or "visual_unavailable")
        try:
            clip_score = float(checked.get("score") or 0.0)
        except (TypeError, ValueError):
            clip_score = 0.0
    if irrelevant_term:
        reason = "irrelevant_stock_category"
    elif direction_mismatch:
        reason = "direction_mismatch"
    elif not keyword.get("accepted"):
        reason = keyword.get("reason") or "editor_keyword_below_threshold"
    elif visual_gate is False:
        # visual_reason is "visual_similarity_below_threshold" for a scored
        # miss, or the underlying failure (model/budget/analysis) otherwise.
        reason = visual_reason
    else:
        reason = "editor_keyword_match"
    return {
        "accepted": reason == "editor_keyword_match",
        "score": int(keyword.get("score") or 0),
        "keyword": keyword,
        "clip_score": clip_score,
        "direction_mismatch": direction_mismatch,
        "reason": reason,
        "irrelevant_term": irrelevant_term,
    }


def _pick_best_editor_clip(shortlist, query, screen):
    """Rank keyword-accepted candidates by CLIP score and return the best.

    shortlist: [(key, fields, screen_arg)] already filtered by the keyword
    rule. screen(screen_arg, query) returns the CLIP evidence dict. Stops
    early once a clearly related clip (CLIP >= CLIP_CLEAR_MATCH_SCORE) is
    found, so ranking never costs more than _EDITOR_SHORTLIST_PER_QUERY
    screenings per query. Returns (key, visual, decision, last_reject_reason);
    the last element is None on success, otherwise the decision reason the
    shortlist failed on (usually the 0.22 visual gate).
    """
    best = None
    last_reject_reason = None
    for key, fields, arg in shortlist:
        if broll_budget.exhausted("video_scores"):
            _audit_broll("candidate_processing_stopped", reason="episode_budget_exhausted", budget=broll_budget.snapshot())
            break
        visual = screen(arg, query)
        decision = _editor_keyword_decision(fields, query, visual)
        _audit_broll(
            "editor_visual_screen", query=query,
            asset_key=str(key), visual_relevance=visual,
            keyword_score=decision.get("score"), decision=decision.get("reason"),
        )
        if not decision.get("accepted"):
            last_reject_reason = str(decision.get("reason") or "visual_similarity_below_threshold")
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
        return None, None, None, last_reject_reason
    return best[0], best[1], best[2], None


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
def _history_library_keys():
    """近集用過的收集庫素材 key/source_id 集合（跨集硬排除）。"""
    _load_history()
    keys = set()
    for value in _history_used_ids:
        text = str(value)
        keys.add(text)
        if text.startswith("library:"):
            keys.add(text.split(":", 1)[1])
    return keys


def fetch_pixabay_broll(keywords, orientation=HORIZONTAL, cache_dir="assets/broll_cache"):
    """取得一支 1080p 實景動態影片的本地快取路徑。

    參數：
        keywords: 英文關鍵字，可為字串（以逗號分隔）或字串清單。空白或含中文的項目會被排除；
                  若沒有剩餘的有效主題詞，直接回傳 None，不使用無關通用素材。
        orientation: "horizontal"（16:9）或 "vertical"（9:16）。
        cache_dir: 快取資料夾。

    回傳：
        成功時回傳本地 MP4 檔案路徑並印出成功日誌；無金鑰、查無結果、API 錯誤
        或逾時一律印出對應日誌後回傳 None。
    """
    orient = _orientation(orientation)
    _episode_stats[orient]["requested"] += 1
    cache_path = _cache_dir(cache_dir)
    used = _episode_used[orient]

    # 先查本地素材庫；只要有足夠相關素材，就不必呼叫 Pixabay API。
    queries = _rank_queries_by_history(_clean_keywords(keywords))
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
        } | _history_library_keys()
        record = None
        relevance = None
        visual = None
        shortlist = []
        for candidate in cached:
            if broll_budget.exhausted("video_scores"):
                _audit_broll("candidate_processing_stopped", reason="episode_budget_exhausted", budget=broll_budget.snapshot())
                break
            if candidate.get("asset_key") in excluded_library or \
                    str(candidate.get("source_id") or "") in excluded_library:
                continue
            if is_broll_rejected(
                candidate.get("asset_key"), candidate.get("source_url"), candidate.get("path"),
            ):
                _audit_broll(
                    "candidate_skipped", provider="asset_library", query=query,
                    asset_key=str(candidate.get("asset_key") or ""),
                    reason="blacklisted_rejected_before",
                )
                continue
            candidate_relevance = _editor_keyword_decision(
                _candidate_fields(candidate), query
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
            best_key, best_visual, best_decision, reject_reason = _pick_best_editor_clip(
                [(candidate.get("asset_key"), _candidate_fields(candidate), candidate) for candidate, _ in shortlist],
                query,
                lambda candidate, query: _score_video_relevance(candidate["path"], query, candidate),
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
                        reason=reject_reason or "visual_similarity_below_threshold",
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

    # 本地素材優先模式（BROLL_LOCAL_ONLY=1）：本地庫沒命中就直接回 None，
    # 渲染時不對外查 Pixabay（Mo 的 standing rule：素材事前備好、渲染只組裝）。
    if broll_local_only_enabled():
        _episode_stats[orient]["failed"] += 1
        for query in queries:
            _audit_broll("search_skipped", provider="Pixabay", query=query, orientation=orient, reason="local_only_mode")
        print("[Pixabay B-Roll] 本地優先模式：本地素材庫沒有命中，不對外搜尋，改用原生動態簡報。")
        return None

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
            if is_broll_rejected(video_id, hit.get("pageURL")):
                _audit_broll("candidate_skipped", provider="Pixabay", query=query, asset_id=str(video_id), title=str(hit.get("title") or hit.get("tags") or ""), tags=str(hit.get("tags") or ""), reason="blacklisted_rejected_before")
                continue
            relevance = _editor_keyword_decision(_candidate_fields(hit), query)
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
            relevance = _editor_keyword_decision(_candidate_fields(hit), query, visual)
            if not relevance.get("accepted"):
                last_reason = relevance.get("reason", "視覺關聯性未達門檻")
                _audit_broll(
                    "candidate_rejected", query=query, asset_id=str(video_id),
                    reason=last_reason, visual_relevance=visual,
                )
                # 只有「明顯無關」（CLIP < 0.10 或無關類別）才進全域黑名單：
                # 0.10–0.22 的弱相關素材換個查詢可能合用（例如主機板／CPU
                # 是合法的電腦硬體素材），全域黑名單會誤殺；它們靠統一
                # 0.22 門檻在每次選材時擋下即可。
                clip_score = relevance.get("clip_score")
                clearly_unrelated = (
                    last_reason == "irrelevant_stock_category"
                    or (
                        last_reason == "visual_similarity_below_threshold"
                        and clip_score is not None
                        and clip_score < CLIP_EDITOR_VETO_FLOOR
                    )
                )
                if clearly_unrelated:
                    record_broll_rejected(video_id, last_reason)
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


# Shorts 取景一致性（2026-12-13 修復投影片突然變大）：同一支 Shorts 的連續段
# 優先取同一來源的連續片段；換來源時以前一段的主體尺度 gate，尺度差過大拒用。
# 主體尺度 = 畫面中最大高對比區塊佔畫面的比例（緊湊特寫高、遠景低）。
_REEL_FRAMING_RATIO_LIMIT = 1.3
_REEL_MIN_TAIL_SECONDS = 1.0


def _estimate_subject_scale(image):
    """估算一幀的主體尺度（0..1）：最大高對比連通區塊佔畫面比例。

    image 可為 PIL.Image 或圖片路徑。緊湊特寫（人臉佔滿畫面）尺度大、
    遠景（主體只佔一小塊）尺度小；用於 Shorts 串接時判斷前後段取景是否跳變。
    """
    try:
        from PIL import Image
        import numpy as np
    except Exception:
        return None
    try:
        if isinstance(image, (str, os.PathLike)):
            frame = Image.open(image).convert("L")
        else:
            frame = image.convert("L")
    except Exception:
        return None
    frame = frame.resize((160, 90))
    pixels = np.asarray(frame, dtype=np.float32)
    gx = np.abs(np.diff(pixels, axis=1))
    gy = np.abs(np.diff(pixels, axis=0))
    grad = np.zeros_like(pixels)
    grad[:, :-1] += gx
    grad[:-1, :] += gy
    # 強邊緣門檻取最大梯度的 30%：以全圖百分位取門檻時，平坦畫面（如大面積
    # 純色背景）會讓 70% 的像素梯度為 0，門檻變 0、全部判成 0.0。
    peak = float(grad.max()) if grad.size else 0.0
    if peak <= 0:
        return 0.0
    mask = grad > 0.3 * peak
    visited = np.zeros(mask.shape, dtype=bool)
    height, width = mask.shape
    largest = 0
    for y in range(height):
        for x in range(width):
            if not mask[y, x] or visited[y, x]:
                continue
            stack = [(y, x)]
            visited[y, x] = True
            size = 0
            while stack:
                cy, cx = stack.pop()
                size += 1
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < height and 0 <= nx < width and mask[ny, nx] and not visited[ny, nx]:
                        visited[ny, nx] = True
                        stack.append((ny, nx))
            largest = max(largest, size)
    return largest / float(height * width)


def _reel_framing_compatible(prev_scale, next_scale, ratio_limit=_REEL_FRAMING_RATIO_LIMIT):
    """判斷兩段取景是否一致：主體尺度比超過 ratio_limit 視為跳變（拒用）。

    兩幀都近乎空白（最大尺度 <0.02）時無法判斷，視為相容；只有一幀近乎
    空白、另一幀有明確主體時，視為取景跳變（遠景→特寫正是要擋的情況）。
    """
    if prev_scale is None or next_scale is None:
        return True
    largest = max(prev_scale, next_scale)
    if largest < 0.02:
        return True
    smallest = max(min(prev_scale, next_scale), 0.001)
    return largest / smallest <= ratio_limit


def _segment_subject_scale(segment_path):
    """抽取一段影片的中間幀，估算其主體尺度；抽不到幀時回傳 None（不 gate）。"""
    try:
        duration = _probe_media_duration(segment_path)
        mid = max(0.0, (duration or 0.0) / 2.0)
        with tempfile.TemporaryDirectory(prefix="broll_scale_") as work:
            frame_path = os.path.join(work, "mid.jpg")
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{mid:.3f}", "-i", segment_path,
                 "-frames:v", "1", "-q:v", "5", frame_path],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30,
            )
            if not os.path.isfile(frame_path):
                return None
            return _estimate_subject_scale(frame_path)
    except Exception:
        return None


@broll_budget.track_operation
def fetch_pixabay_broll_reel(
    keywords,
    duration_seconds,
    orientation=HORIZONTAL,
    cache_dir="assets/broll_cache",
    clip_seconds=4.0,
    max_clips=4,
    explicit_scenes=False,
):
    """建立不循環的動態背景串接：每個來源只取約 4 秒；素材不夠時回傳部分成品，
    剩餘時間由投影片停留承擔（2026-12-13 起不再以格子動態底片補尾）。"""
    orient = _orientation(orientation)
    target_duration = max(0.1, float(duration_seconds or 0.1))
    clip_seconds = max(3.0, min(5.0, float(clip_seconds)))
    max_clips = max(1, min(24, int(max_clips)))
    required = min(max_clips, max(1, int((target_duration + clip_seconds - 0.001) // clip_seconds)))

    # 先用最多 6 組口播主題查詢；只有辨識出相同場景類型時，
    # 才補最多 2 組同題材備援，避免每頁都搜尋交易螢幕／行情圖。
    specific_queries = _clean_keywords(
        keywords, explicit_scenes=explicit_scenes,
    )
    if not explicit_scenes:
        specific_queries = _rank_queries_by_history(specific_queries)
    queries = list(specific_queries[:6])
    if not explicit_scenes:
        if _is_topic_prep_gap(specific_queries):
            # 備料缺口主題（ETF／Ledger）：不補通用備援查詢；特定查詢
            # 找不到過門檻的素材就回 None、由原生圖表／投影片承擔，
            # 不拿無關 B-roll 充數。
            _audit_broll(
                "topic_prep_gap_no_generic_fallback", orientation=orient,
                queries=list(specific_queries),
                reason="topic_needs_manual_prep",
            )
        else:
            for fallback_query in _contextual_fallback_queries(specific_queries, limit=2):
                if fallback_query.lower() not in {item.lower() for item in queries}:
                    queries.append(fallback_query)
    queries = queries[:_MAX_QUERIES_PER_REEL]
    _audit_broll("search_plan", orientation=orient, query_count=len(queries), queries=queries, required_clips=required)
    if not queries:
        _episode_stats[orient]["requested"] += required
        _episode_stats[orient]["failed"] += required
        _audit_broll("search_skipped", orientation=orient, reason="no_specific_keywords", required_clips=required)
        print("[Pixabay B-Roll] 沒有足夠具體的主題關鍵字，不使用無關素材。")
        return None
    # 手動備料真實照片優先：場景點名已備料的人物／建築（塞勒、參議院、
    # 聯準會、高盛）時，先用 pinned 真實照片承擔最多 8 秒，不讓通用
    # 交易 B-roll 把實體場景吃掉（第六輪真實照片 0 張、手動備料 0 秒）。
    # pinned 照片仍走同一把 CLIP 預篩尺；未過門檻就落回一般流程。
    pinned_entry = media_asset_library.match_pinned_photo(queries)
    if pinned_entry and not any(
        str(item.get("pinned_id") or "") == str(pinned_entry.get("pinned_id") or "")
        for item in _episode_manifest
    ):
        pinned_duration = min(target_duration, 8.0)
        try:
            pinned_reel = fetch_pixabay_image_reel(
                queries, pinned_duration, orientation=orient,
                explicit_scenes=explicit_scenes, pinned_only=True,
            )
        except Exception as error:
            pinned_reel = None
            _audit_broll("pinned_photo_error", error=type(error).__name__,
                         pinned_id=str(pinned_entry.get("pinned_id") or ""))
        if pinned_reel and os.path.isfile(pinned_reel) and os.path.getsize(pinned_reel) > 0:
            _episode_stats[orient]["requested"] += required
            _episode_stats[orient]["success"] += 1
            _audit_broll(
                "pinned_photo_selected", query=queries[0] if queries else "",
                pinned_id=str(pinned_entry.get("pinned_id") or ""),
                duration_seconds=round(pinned_duration, 3),
                uncovered_seconds=round(max(0.0, target_duration - pinned_duration), 3),
                path=os.path.basename(pinned_reel),
            )
            print(
                f"[Pinned] 手動備料真實照片上片：{pinned_entry.get('entity')} "
                f"({pinned_duration:.1f}s / 目標 {target_duration:.1f}s，剩餘由投影片承擔）。"
            )
            return pinned_reel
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
        } | _history_library_keys()
        shortlist = []
        for record in cached_items:
            if broll_budget.exhausted("video_scores"):
                _audit_broll("candidate_processing_stopped", reason="episode_budget_exhausted", budget=broll_budget.snapshot())
                break
            key = str(record.get("asset_key") or "")
            if key in selected_library_keys or key in previously_used_library \
                    or str(record.get("source_id") or "") in previously_used_library:
                continue
            if _is_record_rejected(record, record.get("path")):
                _audit_broll(
                    "candidate_skipped", provider="asset_library", query=query,
                    asset_key=key, reason="blacklisted_rejected_before",
                )
                continue
            relevance = _editor_keyword_decision(_candidate_fields(record), query)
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
        best_key, best_visual, best_decision, reject_reason = _pick_best_editor_clip(
            [(record.get("asset_key"), _candidate_fields(record), record) for record, _ in shortlist],
            query,
            lambda record, query: _score_video_relevance(record["path"], query, record),
        )
        if best_key is None:
            for record, _ in shortlist:
                _audit_broll(
                    "library_rejected", query=query,
                    asset_key=str(record.get("asset_key") or ""),
                    reason=reject_reason or "visual_similarity_below_threshold",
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
    # 關鍵字規則與 CLIP 0.22 門檻都要過（下載後以視覺證據再判一次）；
    # 只取「每個缺口一個候選」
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
    # 本地優先模式（BROLL_LOCAL_ONLY=1）：本地庫沒命中就直接停在這裡，
    # 渲染時不對外查 Pixabay（Mo 的 standing rule：素材事前備好、渲染只組裝）。
    # 上一輪只在 fetch_pixabay_broll（單支路徑）設了這道關卡，Daily 實際
    # 走的 reel 路徑完全沒檢查——run 49093969374 在旗標已設的情況下仍有
    # 24 次對外搜尋，就是從這裡漏出去的。_query_pixabay 另有硬性關卡兜底。
    if len(selected) < required and broll_local_only_enabled():
        for query in queries:
            _audit_broll("search_skipped", provider="Pixabay", query=query, orientation=orient, reason="local_only_mode")
        print("[Pixabay B-Roll] 本地優先模式：本地素材庫沒有命中，不對外搜尋，改用原生動態簡報。")
    if len(selected) < required and _api_key() and not broll_local_only_enabled():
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
            pool_hits = _episode_pool_candidates(query, orient, limit=query_goal)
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
                    if video_id in _episode_used_ids or str(video_id) in _history_used_ids or video_id in query_by_id:
                        _audit_broll("candidate_skipped", provider="Pixabay", query=query, query_index=query_index + 1,
                                     asset_id=str(video_id), title=str(hit.get("title") or hit.get("tags") or ""),
                                     tags=str(hit.get("tags") or ""), reason="already_used_or_duplicate")
                        continue
                    if is_broll_rejected(video_id, hit.get("pageURL")):
                        _audit_broll("candidate_skipped", provider="Pixabay", query=query, query_index=query_index + 1,
                                     asset_id=str(video_id), title=str(hit.get("title") or hit.get("tags") or ""),
                                     tags=str(hit.get("tags") or ""), reason="blacklisted_rejected_before")
                        continue
                    relevance = _editor_keyword_decision(_candidate_fields(hit), query)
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
        decision = _editor_keyword_decision(_candidate_fields(hit), source_query, visual)
        if not decision.get("accepted"):
            if decision.get("reason") == "visual_similarity_below_threshold":
                _record_query_feedback(source_query, "visual_rejected")
            _audit_broll(
                "candidate_rejected", query=source_query, asset_id=str(video_id),
                reason=decision.get("reason"), visual_relevance=visual,
            )
            # 只有「明顯無關」（CLIP < 0.10 或無關類別）才進全域黑名單：
            # 0.10–0.22 的弱相關素材換個查詢可能合用，全域黑名單會誤殺；
            # 它們靠統一 0.22 門檻在每次選材時擋下即可，不必記進黑名單。
            # 關鍵字未達標也不記——那支素材換個查詢可能合用。
            clip_score = decision.get("clip_score")
            clearly_unrelated = (
                decision.get("reason") == "irrelevant_stock_category"
                or (
                    decision.get("reason") == "visual_similarity_below_threshold"
                    and clip_score is not None
                    and clip_score < CLIP_EDITOR_VETO_FLOOR
                )
            )
            if clearly_unrelated:
                record_broll_rejected(video_id, decision.get("reason") or "")
            continue
        _episode_used[orient].append(video_id)
        _episode_used_ids.add(video_id)
        _record_query_feedback(source_query, "selected")
        selected.append((source_path, hit, str(video_id), source_query, False, visual))

    if not selected:
        # 完全沒有影片候選時，仍必須先嘗試圖片；超過 7 秒的長段以原生動態底片補尾。
        image_reel = None
        # 一張照片最多承擔 7 秒；長口播剩餘時間交給原生動態圖表／簡報，
        # 避免同一張照片被緩慢推鏡十幾至數十秒。
        image_target_duration = min(target_duration, 7.0)
        image_motions = ("slow_zoom_in", "pan_left", "slow_zoom_out", "pan_right")
        image_motion = image_motions[
            sum(1 for item in _episode_manifest if item.get("asset_type") == "image")
            % len(image_motions)
        ]
        if not broll_budget.exhausted("elapsed_seconds"):
            try:
                image_kwargs = {"orientation": orient, "motion": image_motion}
                if explicit_scenes:
                    image_kwargs["explicit_scenes"] = True
                image_reel = fetch_pixabay_image_reel(
                    queries, image_target_duration, **image_kwargs,
                )
            except Exception as error:
                _audit_broll("image_fallback_error", error=type(error).__name__)
        if image_reel and os.path.isfile(image_reel) and os.path.getsize(image_reel) > 0:
            image_duration = _probe_media_duration(image_reel)
            if image_duration is not None and image_duration + 0.15 >= image_target_duration:
                if image_duration + 0.15 >= target_duration:
                    _episode_stats[orient]["success"] += 1
                    _audit_broll(
                        "image_only_fallback_selected",
                        query=(queries[0] if queries else ""),
                        duration_seconds=round(image_duration, 3),
                        query_count=len(queries),
                        path=os.path.basename(image_reel),
                    )
                    print("[Pixabay B-Roll] 沒有合格影片，已改用通過 OpenCLIP 驗證的動態照片。")
                    return image_reel

                # 照片未覆蓋完整段長時不再以格子動態底片補尾（2026-12-13 修復
                # 111 秒裸格子）：直接回傳部分真實素材，剩餘時間由投影片
                # 停留承擔；素材少於 3 秒則視為無素材。
                remainder = max(0.0, target_duration - image_duration)
                if image_duration >= 3.0:
                    _episode_stats[orient]["success"] += 1
                    _audit_broll(
                        "image_only_fallback_selected",
                        query=(queries[0] if queries else ""),
                        duration_seconds=round(image_duration, 3),
                        uncovered_seconds=round(remainder, 3),
                        query_count=len(queries),
                        path=os.path.basename(image_reel),
                    )
                    print(
                        "[Pixabay B-Roll] 沒有合格影片，已改用通過 OpenCLIP 驗證的動態照片"
                        f"（{image_duration:.1f}s / 目標 {target_duration:.1f}s，剩餘由投影片承擔）。"
                    )
                    return image_reel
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
    with tempfile.TemporaryDirectory(prefix="broll_reel_") as work:
        segment_paths = []
        elapsed = 0.0
        # 串接規則（2026-12-13 修復 Shorts 取景跳變＋尾段遺失）：
        # 1) 連續段優先取同一來源的連續片段（-ss 切分），避免換來源跳變；
        # 2) 換來源時以主體尺度 gate，尺度比 >1.3× 拒用該候選；
        # 3) 尾段不足 3 秒不再丟棄，≥1 秒就保留（B 輪 1.7 秒尾段被丟棄）。
        candidate_queue = list(selected)
        source_offsets = {}
        prev_source_path = None
        prev_scale = None
        slot = 0
        while elapsed < target_duration and candidate_queue:
            if broll_budget.exhausted("elapsed_seconds"):
                _audit_broll("render_stopped", reason="episode_time_budget_exhausted", budget=broll_budget.snapshot())
                break
            # 優先：上一段同一來源還有剩餘長度時，取它的下一段連續片段。
            chosen_index = None
            if prev_source_path is not None:
                for candidate_index, candidate in enumerate(candidate_queue):
                    if candidate[0] != prev_source_path:
                        continue
                    offset = source_offsets.get(candidate[0], 0.0)
                    duration = _probe_media_duration(candidate[0])
                    if duration is not None and duration - offset >= _REEL_MIN_TAIL_SECONDS:
                        chosen_index = candidate_index
                        break
            if chosen_index is None:
                chosen_index = 0
            source_path, hit, video_id, source_query, from_library, visual = candidate_queue.pop(chosen_index)
            offset = source_offsets.get(source_path, 0.0)
            # Pixabay API 的 duration 可能是舊資料或四捨五入值；以下載檔案實測長度為準。
            source_duration = _probe_media_duration(source_path)
            if source_duration is None:
                print(f"[Pixabay B-Roll] 無法確認素材實際長度，略過：{os.path.basename(source_path)}")
                continue
            remaining_in_source = source_duration - offset
            if remaining_in_source < _REEL_MIN_TAIL_SECONDS:
                continue
            remaining = target_duration - elapsed
            segment_duration = min(clip_seconds, remaining, remaining_in_source)
            if segment_duration < _REEL_MIN_TAIL_SECONDS:
                continue
            segment_path = os.path.join(work, f"segment_{slot:02d}.mp4")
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
                continue
            if not (os.path.isfile(segment_path) and os.path.getsize(segment_path) > 0):
                continue
            # 換來源時取景 gate：主體尺度跳變 >1.3× 就拒用本段（不接、不記帳）。
            segment_scale = _segment_subject_scale(segment_path)
            if prev_source_path is not None and source_path != prev_source_path:
                if not _reel_framing_compatible(prev_scale, segment_scale):
                    _audit_broll(
                        "reel_framing_rejected", query=source_query,
                        asset_id=str(video_id), reason="subject_scale_jump",
                        prev_scale=prev_scale, next_scale=segment_scale,
                    )
                    try:
                        os.remove(segment_path)
                    except OSError:
                        pass
                    continue
            segment_paths.append(segment_path)
            elapsed += segment_duration
            successful_segments += 1
            prev_source_path = source_path
            prev_scale = segment_scale
            source_offsets[source_path] = offset + segment_duration
            slot += 1
            # 同片素材不重複（Mo 2026-12-23）：同一來源只取一段，
            # 不再放回佇列續切成多段。
            if not from_library:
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
            else:
                library_key = str(hit.get("library_asset_key") or "")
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
                "library_asset_key": library_key,
                "reused_from_library": bool(from_library),
                "relevance_score": relevance["score"],
                "relevance_reason": relevance["reason"],
                "visual_relevance": visual,
            })
            _audit_broll("selected", query=source_query, provider=hit.get("provider", "Pixabay"), asset_id=str(video_id), title=str(hit.get("title") or hit.get("tags") or ""), relevance=relevance, visual_relevance=visual)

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
        timeline_paths = [concat_path]
        remainder = max(0.0, target_duration - elapsed)
        if remainder > 0.5 and not broll_budget.exhausted("elapsed_seconds"):
            image_duration = min(remainder, 8.0)
            try:
                image_kwargs = {"orientation": orient, "motion": "slow_zoom_in"}
                if explicit_scenes:
                    image_kwargs["explicit_scenes"] = True
                image_reel = fetch_pixabay_image_reel(
                    queries, image_duration, **image_kwargs,
                )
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
        # 剩餘時間不再以格子動態底片補尾（2026-12-13 修復 111 秒裸格子）：
        # 真實素材到哪就停在哪，剩餘由投影片停留承擔；回傳部分成品。
        if remainder > 0.5:
            _audit_broll(
                "reel_partial_no_grid_fallback",
                query=(queries[0] if queries else ""),
                uncovered_seconds=round(remainder, 3),
                covered_seconds=round(elapsed, 3),
            )
        if len(timeline_paths) == 1:
            os.replace(concat_path, reel_path)
        else:
            _write_concat_list(list_path, timeline_paths)
            try:
                _concat_reencode(
                    list_path, reel_path, width, height, timeout=120,
                )
            except (OSError, subprocess.SubprocessError) as error:
                _episode_stats[orient]["failed"] += required
                print(f"[Pixabay B-Roll] 影片／圖片／簡報串接失敗，退回原生動態背景：{error}")
                return None

    # 最後再次量測成品。部分成品可以接受（2026-12-13 修復：不再為了湊滿
    # 目標長度而生格子底片）：只要有 ≥3 秒真實素材就回傳，剩餘由投影片
    # 停留承擔；少於 3 秒才視為無素材。
    final_duration = _probe_media_duration(reel_path)
    min_acceptable = min(3.0, target_duration)
    if final_duration is None or final_duration + 0.15 < min_acceptable:
        _episode_stats[orient]["failed"] += required
        try:
            if os.path.isfile(reel_path):
                os.remove(reel_path)
        except OSError:
            pass
        print(
            f"[Pixabay B-Roll] 成品長度不足或無法驗證 "
            f"({final_duration!r}s / 目標 {target_duration:.2f}s，至少需要 {min_acceptable:.1f}s 真實素材)，"
            "退回原生動態背景。"
        )
        return None

    _episode_stats[orient]["success"] += successful_segments
    _episode_manifest.extend(segment_manifest)
    _record_history(segment_manifest)
    print(
        f"[Pixabay B-Roll] 已建立 {len(segment_paths)} 段不重複素材串接，"
        f"實測 {final_duration:.1f}s / 目標 {target_duration:.1f}s。"
    )
    return reel_path
