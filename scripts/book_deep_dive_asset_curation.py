"""Automatically curate paragraph-level Book Deep Dive visuals.

The workflow preserves human-edited entries, fills missing narration anchors from the
shared encrypted media library, and writes a renderer-compatible per-episode manifest.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import media_asset_library
from scripts.book_deep_dive_catalog import load_catalog
from scripts.book_deep_dive import configure_episode, _parse_script
from scripts.wiki_entity_assets import collect_wiki_entity_assets, extract_named_entities
from media.broll_visual_relevance import score_image_relevance

LICENSE_OK = {"commercial_allowed_with_restrictions", "original"}

# 自動補齊素材預設開啟：編輯器載入本集後自動補齊、Workflow 在腳本更新時
# 自動執行；預設模式 missing_only 只補缺少段落，不動人工素材。
AUTO_CURATE_DEFAULT = True
AUTO_CURATE_DEFAULT_MODE = "missing_only"
KEYWORDS = [
    (("比特幣", "bitcoin", "btc"), "Bitcoin BTC cryptocurrency"),
    (("以太坊", "ethereum", "eth"), "Ethereum smart contracts"),
    (("區塊鏈", "blockchain"), "blockchain distributed ledger"),
    (("交易所", "coinbase", "交易平台"), "cryptocurrency exchange trading platform"),
    (("創業", "新創", "矽谷", "startup"), "Silicon Valley technology startup founders"),
    (("投資人", "創投", "募資", "venture"), "venture capital investors startup funding"),
    (("銀行", "貨幣", "美元", "央行", "金融"), "banking global finance monetary system"),
    (("黃金", "gold"), "gold bullion monetary history"),
    (("監管", "法規", "sec", "政府"), "cryptocurrency regulation government oversight"),
    (("駭客", "資安", "安全", "私鑰"), "cybersecurity data security server"),
    (("錢包", "保管", "託管"), "cryptocurrency wallet digital asset custody"),
    (("量子", "密碼學", "quantum"), "quantum computing cryptography cybersecurity research"),
    (("穩定幣", "stablecoin"), "stablecoin digital dollar payment"),
    (("etf", "期貨"), "bitcoin ETF futures financial market"),
    (("市場", "價格", "波動", "暴跌"), "financial market price volatility trading"),
    (("支付", "跨境", "匯款"), "cross border digital payment remittance"),
    (("礦工", "挖礦", "mining"), "bitcoin mining data center"),
]
LAYOUTS = ("evidence", "timeline", "process", "comparison", "risk_matrix", "stakeholder_map")


def _json(path: Path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return fallback



def _find_episode_meta(episode_id: str) -> dict:
    """Resolve episode metadata from the canonical catalog schema."""
    catalog = load_catalog()
    entries = catalog.get("episodes", []) if isinstance(catalog, dict) else catalog
    if not isinstance(entries, list):
        raise ValueError("episodes/catalog.json 缺少 episodes 清單")
    return next(
        (
            entry for entry in entries
            if isinstance(entry, dict)
            and str(entry.get("episode_id") or entry.get("id") or "") == str(episode_id)
        ),
        {},
    )


def _query(text: str, chapter_title: str = "") -> str:
    haystack = (text + " " + chapter_title).lower()
    terms = []
    for needles, phrase in KEYWORDS:
        if any(str(needle).lower() in haystack for needle in needles):
            terms.append(phrase)
    if not terms:
        terms = ["cryptocurrency finance technology industry"]
    return " ".join(terms[:3])


def _generate_plan(episode_id: str, script_text: str, digest: str, *, episode_meta: dict | None = None) -> dict:
    opening, intro, closing, acts, _topic = _parse_script(script_text)
    chapters = [("開場", opening), ("書本簡介", intro)] + [(act["title"], act["dialogue"]) for act in acts] + [("結尾", closing)]
    meta = episode_meta if isinstance(episode_meta, dict) else {}
    records = []
    for chapter_index, (chapter_title, dialogue) in enumerate(chapters):
        for paragraph_index, item in enumerate(dialogue, 1):
            narration = str(item.get("text") or "").strip()
            query = _query(narration, chapter_title)
            entities = extract_named_entities(
                f"{chapter_title}\n{narration}",
                title=str(meta.get("title_zh") or "") if chapter_index == 1 and paragraph_index == 1 else "",
                title_original=str(meta.get("title_original") or "") if chapter_index == 1 and paragraph_index == 1 else "",
                author=str(meta.get("author") or "") if chapter_index == 1 and paragraph_index == 1 else "",
                max_entities=4,
            )
            entity_queries = [str(ent.get("query") or ent.get("name") or "").strip() for ent in entities if ent.get("query") or ent.get("name")]
            primary_query = entity_queries[0] if entity_queries else query
            terms = [phrase.split()[0] for needles, phrase in KEYWORDS
                     if any(str(needle).lower() in (narration + " " + chapter_title).lower() for needle in needles)]
            records.append({
                "id": f"{episode_id}_c{chapter_index}_p{paragraph_index:02d}",
                "episode_id": episode_id,
                "chapter": chapter_index,
                "chapter_title": chapter_title,
                "paragraph_index": paragraph_index,
                "host": "A" if item.get("role") == "男" else "B",
                "anchor_text": narration,
                "narration_text": narration,
                "visual_category": "crypto_finance",
                "layout": LAYOUTS[(chapter_index + paragraph_index - 1) % len(LAYOUTS)],
                "visual_title": chapter_title[:48],
                "slide_content": {
                    "headline": narration[:72],
                    "points": terms[:4] or ["核心概念", "制度背景", "影響", "風險"],
                    "key_terms": terms[:6],
                    "visual_prompt": primary_query,
                    "source_note": "人物、事件與數據必須以本集研究來源核實；概念素材不得冒充史實照片。"
                },
                "named_entities": [
                    {"entity_type": ent["entity_type"], "name": ent["name"], "zh_name": ent.get("zh_name", ""), "query": ent["query"]}
                    for ent in entities
                ],
                "entity_queries": entity_queries,
                "broll_query": primary_query,
                "visual_treatment": "original_slide_plus_broll",
                "existing_asset_ids": [],
                "asset_status": "visual_plan_only",
                "production_note": "自動建立逐段視覺規劃；素材採集完成後更新狀態。"
            })
    return {
        "schema_version": 1,
        "episode_id": episode_id,
        "source_sha256": digest,
        "generated_by": "book_deep_dive_asset_curation",
        "records": records,
    }


def _collect_episode_pixabay(plan: dict) -> dict:
    """Collect a targeted batch of short Pixabay video derivatives for this episode."""
    queries = list(dict.fromkeys(
        str(item.get("broll_query") or "").strip()
        for item in plan.get("records") or []
        if str(item.get("broll_query") or "").strip()
    ))
    if not queries or not (os.environ.get("PIXABAY_API_KEY") or "").strip():
        return {"collected": [], "status": "no_queries_or_api_key"}
    payload = {"groups": [{"name": "book_deep_dive_episode", "queries": queries[:32]}]}
    try:
        from scripts.pixabay_asset_collector import collect as collect_pixabay
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as handle:
            json.dump(payload, handle, ensure_ascii=False)
            keywords_path = handle.name
        try:
            return collect_pixabay(keywords_path, query_limit=min(8, len(queries)), max_assets=12, orientation="horizontal")
        finally:
            Path(keywords_path).unlink(missing_ok=True)
    except Exception as error:
        print(f"[Asset Curation] Pixabay 本集影片採集暫時失敗：{type(error).__name__}: {error}")
        return {"collected": [], "error": type(error).__name__}


def _collect_episode_commons(plan: dict) -> dict:
    """Collect a small, episode-targeted batch of license-vetted Commons photos."""
    queries = list(dict.fromkeys(
        str(item.get("broll_query") or "").strip()
        for item in plan.get("records") or []
        if str(item.get("broll_query") or "").strip()
    ))
    if not queries:
        return {"collected": []}
    payload = {"groups": [{"name": "book_deep_dive_episode", "queries": queries[:48]}]}
    try:
        from scripts.commons_asset_collector import collect as collect_commons
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as handle:
            json.dump(payload, handle, ensure_ascii=False)
            keywords_path = handle.name
        try:
            return collect_commons(keywords_path, max_assets=12)
        finally:
            Path(keywords_path).unlink(missing_ok=True)
    except Exception as error:
        print(f"[Asset Curation] Wikimedia Commons 本集採集暫時失敗：{type(error).__name__}: {error}")
        return {"collected": [], "error": type(error).__name__}


def _collect_episode_wiki_entities(plan: dict, episode_meta: dict | None = None) -> dict:
    """從本集書目中繼資料與逐段旁白抽取人物、書籍、特定建築物，自維基百科／公開資料集採集授權圖片。"""
    meta = episode_meta if isinstance(episode_meta, dict) else {}
    combined_text = "\n".join(
        str(item.get("narration_text") or item.get("anchor_text") or "")
        for item in plan.get("records") or []
    )
    entities = extract_named_entities(
        combined_text,
        title=str(meta.get("title_zh") or ""),
        title_original=str(meta.get("title_original") or ""),
        author=str(meta.get("author") or ""),
        max_entities=16,
    )
    if not entities:
        return {"collected": [], "entity_count": 0}
    try:
        return collect_wiki_entity_assets(entities, max_assets=12, score_visual=True)
    except Exception as error:
        print(f"[Asset Curation] 維基百科實體素材採集暫時失敗：{type(error).__name__}: {error}")
        return {"collected": [], "error": type(error).__name__}


def _normalize_anchor(value: str) -> str:
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"[\s\W_]+", "", value, flags=re.UNICODE)


def _paragraph_is_assigned(entry: dict, plan: dict) -> bool:
    # Chapter numbers are presentation coordinates and may change when an
    # opening/closing section is added. The narration anchor is the stable key.
    anchor = _normalize_anchor(entry.get("anchor_text") or "")
    narration = _normalize_anchor(plan.get("narration_text") or plan.get("anchor_text") or "")
    return bool(anchor and narration and anchor in narration)

def _screen(record: dict, query: str) -> dict | None:
    """Accept like the asset editor: keyword score decides, CLIP only vetoes.

    License must be in LICENSE_OK (same set as the editor). The editor keyword
    score (term +4, word +1, accept >= 2) decides acceptance; CLIP evidence is
    then only a ranking signal and an unrelatedness veto below 0.10. The old
    CLIP >= 0.22 hard gate rejected most library footage (mean ~0.18), which
    is why curation kept finding nothing to fill.
    """
    from broll_engine import CLIP_EDITOR_VETO_FLOOR
    from media.broll_query import score_editor_keyword_match

    if not isinstance(record, dict) or record.get("license_status") not in LICENSE_OK:
        return None
    keyword = score_editor_keyword_match(record, [query])
    if not keyword.get("accepted"):
        return None
    path = str(record.get("path") or "")
    if not path or not os.path.isfile(path):
        return None
    try:
        if record.get("media_type") == "video":
            import broll_engine
            evidence = broll_engine._score_video_relevance(path, query, record)
        elif record.get("media_type") == "image":
            evidence = media_asset_library.get_visual_screening(
                record, query, "open_clip:ViT-B-32:laion2b_s34b_b79k"
            )
            if evidence is None:
                evidence = score_image_relevance(path, query)
                if evidence.get("available"):
                    media_asset_library.set_visual_screening(
                        record, query, evidence, "open_clip:ViT-B-32:laion2b_s34b_b79k"
                    )
        else:
            return None
    except Exception as error:
        print(f"[Asset Curation] 視覺驗證失敗 {record.get('asset_key')}: {type(error).__name__}")
        return None
    if not evidence.get("available"):
        # No CLIP evidence: the editor accepts on keywords alone.
        return {**evidence, "editor_keyword": keyword}
    try:
        clip_score = float(evidence.get("score") or 0.0)
    except (TypeError, ValueError):
        clip_score = 0.0
    if clip_score < CLIP_EDITOR_VETO_FLOOR:
        return None
    return {**evidence, "editor_keyword": keyword}


def _find_candidate(
    query: str,
    used_keys: set[str],
    fallback_query: str = "",
    entity_queries: list[str] | None = None,
) -> tuple[dict, dict] | None:
    raw_queries = list(entity_queries or []) + [query, fallback_query]
    queries = list(dict.fromkeys(str(value or "").strip() for value in raw_queries if value and str(value).strip()))
    from media.broll_query import score_editor_keyword_match
    for search_query in queries:
        candidates = []
        for media_type in ("video", "image"):
            candidates.extend(media_asset_library.find_assets(
                search_query, media_type=media_type, orientation="horizontal", limit=60
            ))
        # Rank by the editor keyword score first (CLIP only vetoes later in
        # _screen), then by the library's own metadata match score; usage
        # count breaks ties so the same asset is not reused everywhere.
        for record in candidates:
            record["_editor_keyword_score"] = score_editor_keyword_match(
                record, [search_query]
            ).get("score", 0)
        candidates.sort(key=lambda item: (
            item.get("asset_key") in used_keys,
            -int(item.get("_editor_keyword_score") or 0),
            -float(item.get("match_score") or 0),
            int(item.get("usage_count") or 0),
        ))
        # 同片素材不重複（Mo 2026-12-23）：本集已用 key 硬排除，
        # 全部候選都用過就退圖卡，絕不降級重用同一素材。
        fresh = [r for r in candidates if r.get("asset_key") not in used_keys]
        for record in fresh:
            evidence = _screen(record, search_query)
            if evidence:
                return record, evidence
    # If the shared library has no suitable media, search Pixabay and register
    # only an image that passes the same visual relevance gate.
    image_path = media_asset_library.fetch_pixabay_image(queries, orientation="horizontal", exclude_keys=used_keys)
    if image_path:
        for record in media_asset_library._read_records():
            if os.path.abspath(os.path.join(media_asset_library.ROOT, record.get("relative_path", ""))) == os.path.abspath(image_path):
                record_with_path = {**record, "path": image_path}
                evidence = _screen(record_with_path, queries[0] if queries else query)
                if evidence:
                    return record_with_path, evidence
    return None


def curate_episode(episode_id: str, mode: str = AUTO_CURATE_DEFAULT_MODE, max_new: int = 120) -> dict:
    """自動補齊本集缺少的段落素材；預設開啟（AUTO_CURATE_DEFAULT=True）。

    預設 missing_only 只補缺少段落，人工素材永不被移除或取代。
    """
    if mode not in {"missing_only", "refresh_auto"}:
        raise ValueError("mode 必須是 missing_only 或 refresh_auto")
    configure_episode(episode_id)
    episode_dir = ROOT / "episodes" / episode_id
    script_path = episode_dir / "BOOK_DEEP_DIVE_SCRIPT.TXT"
    script_text = script_path.read_text(encoding="utf-8-sig")
    digest = hashlib.sha256(script_text.encode("utf-8")).hexdigest()
    asset_dir = ROOT / "assets" / "book_deep_dive" / episode_id
    asset_dir.mkdir(parents=True, exist_ok=True)
    plan_path = asset_dir / "paragraph_visual_plan.json"
    existing_plan = _json(plan_path, {})
    episode_meta = _find_episode_meta(episode_id)
    try:
        generated_plan = _generate_plan(episode_id, script_text, digest, episode_meta=episode_meta)
    except ValueError as error:
        # Registering a new book may first push a blank script template. Do not
        # fail the creation workflow; wait for the completed six-act narration.
        if len(script_text.strip()) < 5000 or "【結尾】" not in script_text:
            summary = {
                "episode_id": episode_id, "status": "script_not_ready",
                "message": str(error), "paragraph_count": 0,
                "assigned_count": 0, "new_count": 0, "missing_count": 0,
                "missing_paragraph_ids": [],
            }
            (asset_dir / "asset_curation_report.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print("[Asset Curation] 腳本尚未完成，等待完整六幕逐字稿再次觸發：" + str(error))
            return summary
        raise
    old_records = existing_plan.get("records") or [] if isinstance(existing_plan, dict) else []
    old_by_anchor = {
        _normalize_anchor(item.get("anchor_text") or ""): item
        for item in old_records if isinstance(item, dict) and _normalize_anchor(item.get("anchor_text") or "")
    }
    merged_records = []
    for generated in generated_plan["records"]:
        old = old_by_anchor.get(_normalize_anchor(generated["anchor_text"]), {})
        merged = {**generated, **old}
        # The narration and chapter coordinates always follow the current script;
        # hand-curated visual direction remains intact when its anchor still exists.
        # The id must follow the current script too: without it, a paragraph that
        # shifted by one position keeps its old id and collides with the paragraph
        # now sitting at that position (run 48839999332: c0_p05/c8_p03/c8_p09
        # each appeared twice in assets.json and the render hard-failed).
        for field in ("id", "episode_id", "chapter", "chapter_title", "paragraph_index", "host", "anchor_text", "narration_text"):
            merged[field] = generated[field]
        merged_records.append(merged)
    plan = {
        **(existing_plan if isinstance(existing_plan, dict) else {}),
        **generated_plan,
        "records": merged_records,
    }
    manifest_path = asset_dir / "assets.json"
    manifest = _json(manifest_path, {})
    if not isinstance(manifest, dict) or manifest.get("episode_id") != episode_id:
        manifest = {"schema_version": 1, "pipeline": "book_deep_dive", "episode_id": episode_id, "assets": []}
    entries = list(manifest.get("assets") or [])
    # Human-authored entries are never removed or replaced by automated reruns.
    if mode == "refresh_auto":
        entries = [item for item in entries if not item.get("auto_generated")]
    available_library_keys = {
        str(record.get("asset_key") or "")
        for record in media_asset_library._read_records()
        if record.get("asset_key") and os.path.isfile(os.path.join(media_asset_library.ROOT, record.get("relative_path", "")))
    }
    # If a previously auto-generated cache reference has expired, remove only that
    # generated entry so the missing-only pass can replace it; keep human entries.
    entries = [
        item for item in entries
        if not (item.get("auto_generated") and item.get("library_asset_key")
                and str(item.get("library_asset_key")) not in available_library_keys)
    ]
    # 清過期殘留與同 key 重複指派（Mo 2026-12-23）：anchor 已不在
    # 現行 plan 的自動素材刪掉；同一 library key 只保留第一筆。
    plan_anchors = {_normalize_anchor(item.get("anchor_text") or "") for item in plan["records"]}
    # 開場（chapter 0）與結尾（最後一章）是 story_pages 額外頁，沒有
    # slide 可掛 manual 素材；策展給它們只會浪費素材池、渲染時被跳過。
    max_plan_chapter = max((int(item.get("chapter") or 0) for item in plan["records"]), default=0)
    chapters_present = {int(item.get("chapter") or 0) for item in plan["records"]}
    # 只有完整 plan（開場＋簡介＋幕＋結尾）才排除開場/結尾；
    # 部分 plan（測試或未完成腳本）維持原行為。
    exclude_opening_closing = (
        max_plan_chapter >= 3 and 1 in chapters_present and (max_plan_chapter - 1) in chapters_present
    )
    out_of_scope_anchors = {
        _normalize_anchor(item.get("anchor_text") or "")
        for item in plan["records"]
        if exclude_opening_closing and int(item.get("chapter") or 0) in (0, max_plan_chapter)
    }
    seen_entry_keys = set()
    pruned_entries = []
    for item in entries:
        key = str(item.get("library_asset_key") or "")
        if item.get("auto_generated") and _normalize_anchor(item.get("anchor_text") or "") not in plan_anchors:
            continue
        if item.get("auto_generated") and _normalize_anchor(item.get("anchor_text") or "") in out_of_scope_anchors:
            continue
        if key and key in seen_entry_keys:
            continue
        if key:
            seen_entry_keys.add(key)
        pruned_entries.append(item)
    entries = pruned_entries
    has_gaps = any(
        not any(_paragraph_is_assigned(existing, item) for existing in entries)
        for item in plan["records"]
    )
    wiki_summary = _collect_episode_wiki_entities(plan, episode_meta=episode_meta) if has_gaps else {"collected": []}
    pixabay_summary = _collect_episode_pixabay(plan) if has_gaps else {"collected": []}
    commons_summary = _collect_episode_commons(plan) if has_gaps else {"collected": []}
    used_keys = {str(item.get("library_asset_key") or "") for item in entries if item.get("library_asset_key")}
    # 跨集只作軟性參考（Mo 2026-12-23 同片不重複）：其他集用過
    # 不再硬排除，否則可用池被壓小、反而逼出同集重複。
    other_episode_keys = set()
    for other_manifest in sorted((ROOT / "assets" / "book_deep_dive").glob("*/assets.json")):
        if other_manifest.parent.name == episode_id:
            continue
        other = _json(other_manifest, {})
        for item in (other.get("assets") or []) if isinstance(other, dict) else []:
            if isinstance(item, dict) and item.get("library_asset_key"):
                other_episode_keys.add(str(item["library_asset_key"]))
    chapter_positions = {}
    for existing in entries:
        if existing.get("chapter") is not None:
            chapter_positions.setdefault(int(existing["chapter"]), existing.get("position") or "right")
    assigned = 0
    approved = 0
    missing = []
    added = []
    for item in plan["records"]:
        if exclude_opening_closing and int(item.get("chapter") or 0) in (0, max_plan_chapter):
            item["asset_status"] = "visual_plan_only"
            item["production_note"] = "開場／結尾頁不掛 manual 素材，使用頁面本身視覺。"
            continue
        matched_entry = next((existing for existing in entries if _paragraph_is_assigned(existing, item)), None)
        if matched_entry:
            # plan chapter 0=開場、1=簡介、2-7=六幕、8=結尾；
            # slide index = plan-1（開場/結尾無 slide，保留原值由渲染跳過）。
            matched_entry["chapter"] = int(item["chapter"]) - 1
            matched_entry["paragraph_index"] = int(item["paragraph_index"])
            assigned += 1
            if matched_entry.get("library_asset_key") and str(matched_entry.get("library_asset_key")) in available_library_keys:
                item["asset_status"] = "acquired_and_approved"
                approved += 1
            elif matched_entry.get("file") and (ROOT / str(matched_entry.get("file"))).is_file():
                item["asset_status"] = "acquired_and_approved"
                approved += 1
            elif matched_entry.get("source_url"):
                item["asset_status"] = "asset_candidate_pending_download"
                item["production_note"] = "已有來源網址候選；正式製片仍須下載並通過畫面驗收。"
            continue
        if len(added) >= max(1, int(max_new)):
            missing.append(item["id"])
            continue
        query = str(item.get("broll_query") or _query(item.get("narration_text", ""), item.get("chapter_title", "")))
        fallback_query = _query(item.get("narration_text", ""), item.get("chapter_title", ""))
        entity_queries = [str(q).strip() for q in (item.get("entity_queries") or []) if str(q).strip()]
        candidate = _find_candidate(query, used_keys, fallback_query, entity_queries=entity_queries)
        if not candidate:
            missing.append(item["id"])
            item["asset_status"] = "visual_plan_only"
            item["production_note"] = "未找到通過授權與視覺相關性檢查的媒體；保留原創圖卡，不以無關素材填補。"
            continue
        record, evidence = candidate
        key = str(record.get("asset_key") or "")
        if key and key in used_keys:
            # 硬守門：任何來源（庫/Pixabay fallback）回傳已用 key 都退圖卡。
            missing.append(item["id"])
            item["asset_status"] = "visual_plan_only"
            continue
        if not re.fullmatch(r"[a-f0-9]{32}", key):
            missing.append(item["id"])
            continue
        media_type = str(record.get("media_type") or "")
        # 素材停滿該段口播（約 4.92 字/秒），交界由 schedule 截斷；
        # 每素材只出現一次，不靠 loop 補空檔。
        narration_chars = len(str(item.get("narration_text") or item.get("anchor_text") or ""))
        duration = max(8.0, min(24.0, narration_chars / 4.92))
        asset_id = re.sub(r"[^a-zA-Z0-9_-]", "_", str(item.get("id") or "auto_asset"))[:56]
        # A re-curation after a script edit can reuse an id that an older auto
        # entry still holds (paragraph shifted, anchor changed). Never append a
        # second entry with the same id: the render hard-fails on duplicate ids
        # (run 48839999332). Keep the older auto entry under its current
        # positional id so its media binding survives; a manual entry's id is
        # never touched, so the new auto entry takes a suffixed id instead.
        existing_same_id = next(
            (existing for existing in entries if str(existing.get("id") or "") == asset_id),
            None,
        )
        if existing_same_id is not None:
            if existing_same_id.get("auto_generated"):
                old_chapter = existing_same_id.get("chapter")
                old_paragraph = existing_same_id.get("paragraph_index")
                if isinstance(old_chapter, int) and isinstance(old_paragraph, int):
                    renamed = f"{episode_id}_c{old_chapter}_p{old_paragraph:02d}"
                else:
                    renamed = asset_id
                taken_ids = {str(existing.get("id") or "") for existing in entries}
                candidate = renamed
                suffix = 2
                while candidate in taken_ids:
                    candidate = f"{renamed}-{suffix}"
                    suffix += 1
                existing_same_id["id"] = candidate
                print(f"[Asset Curation] 自動素材 {asset_id} 已由新錨點取代，舊筆改名為 {candidate}（段落位移）")
            else:
                taken_ids = {str(existing.get("id") or "") for existing in entries}
                candidate = asset_id
                suffix = 2
                while candidate in taken_ids:
                    candidate = f"{asset_id}-{suffix}"
                    suffix += 1
                asset_id = candidate
        entry = {
            "id": asset_id,
            "type": "other",
            "media_type": media_type,
            "media_source": "library",
            "library_asset_key": key,
            "library_metadata": {field: record.get(field) for field in (
                "provider", "source_id", "title", "creator", "source_url",
                "license", "license_url", "license_status", "search_query", "tags"
            )},
            "chapter": int(item["chapter"]) - 1,
            "paragraph_index": int(item["paragraph_index"]),
            "anchor_text": str(item["anchor_text"]),
            "duration_seconds": duration,
            "source_duration_seconds": record.get("duration_seconds"),
            "play_full_source": False,
            "start_seconds": None,
            "source_start_seconds": 0,
            "source_end_seconds": None,
            "position": chapter_positions.setdefault(int(item["chapter"]), "right"),
            "fit": "contain",
            "motion": "evidence",
            "auto_generated": True,
            "asset_origin": "ai_auto",
            "human_edited": False,
            "search_query": query,
            "match_score": round(float(record.get("match_score") or evidence.get("score") or 0), 4),
            "match_reason": "素材庫 metadata + OpenCLIP 視覺相關性通過",
        }
        entries.append(entry)
        added.append(asset_id)
        used_keys.add(key)
        item["existing_asset_ids"] = [asset_id]
        item["asset_status"] = "acquired_and_approved"
        item["production_note"] = f"已自動取得 {record.get('provider')} 素材並通過視覺相關性檢查。"
        media_asset_library.mark_asset_used(record)
        assigned += 1
        approved += 1
        print(f"[Asset Curation] {item.get('id')} <- {record.get('provider')} {record.get('title')} ({key})")
    manifest["assets"] = entries
    manifest["schema_version"] = 1
    manifest["pipeline"] = "book_deep_dive"
    manifest["episode_id"] = episode_id
    manifest["curation"] = {
        "mode": mode,
        "source_sha256": digest,
        "paragraph_count": len(plan["records"]),
        "assigned_count": assigned,
        "approved_count": approved,
        "new_count": len(added),
        "missing_count": len(missing),
        "missing_paragraph_ids": missing,
    }
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {
        "episode_id": episode_id, "mode": mode,
        "paragraph_count": len(plan["records"]),
        "assigned_count": assigned, "approved_count": approved, "new_count": len(added),
        "missing_count": len(missing), "missing_paragraph_ids": missing,
        "manifest": str(manifest_path.relative_to(ROOT)),
        "visual_plan": str(plan_path.relative_to(ROOT)),
        "library": media_asset_library.library_stats(),
        "pixabay_videos_collected": len(pixabay_summary.get("collected") or []),
        "wikimedia_commons_collected": len(commons_summary.get("collected") or []),
        "wiki_entities_collected": len(wiki_summary.get("collected") or []),
    }
    report_path = asset_dir / "asset_curation_report.json"
    report_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[Asset Curation] " + json.dumps(summary, ensure_ascii=False))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-curate Book Deep Dive paragraph visuals")
    parser.add_argument("--episode-id", required=True)
    parser.add_argument("--mode", choices=("missing_only", "refresh_auto"), default=AUTO_CURATE_DEFAULT_MODE)
    parser.add_argument("--max-new", type=int, default=120)
    args = parser.parse_args()
    result = curate_episode(args.episode_id, args.mode, args.max_new)
    # Incomplete coverage is a visible report, not a lost run: commit valid matches
    # and let the editor expose the remaining paragraphs for another backfill pass.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
