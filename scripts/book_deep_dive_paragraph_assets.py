"""Auto-curate one visually screened media asset for every Book Deep Dive narration paragraph.

Assets are selected from the encrypted reusable library first, then Pixabay. Every
selected clip/image is checked against the paragraph with OpenCLIP; weak matches
are rejected rather than padded with unrelated stock footage.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
MODEL_ID = "open_clip:ViT-B-32:laion2b_s34b_b79k"
LICENSE_URL = "https://pixabay.com/service/license/"


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"[\s\W_]+", "", value, flags=re.UNICODE)


def _paragraphs(package: dict) -> list[dict]:
    story = package.get("story") if isinstance(package.get("story"), dict) else package
    result = []
    for chapter, slide in enumerate(story.get("slides") or []):
        for paragraph_index, item in enumerate(slide.get("dialogue") or []):
            if isinstance(item, dict):
                text = str(item.get("text") or "").strip()
                speaker = str(item.get("speaker") or "")
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                speaker, text = str(item[0] or ""), str(item[1] or "").strip()
            else:
                continue
            if text:
                result.append({
                    "chapter": chapter,
                    "paragraph_index": paragraph_index,
                    "speaker": speaker,
                    "text": text,
                    "visual_query": str(slide.get("visual_query") or ""),
                })
    return result


def _covered(entry_list: list[dict], paragraph: dict) -> bool:
    text = _normalize(paragraph["text"])
    for entry in entry_list:
        if int(entry.get("chapter", -1)) != paragraph["chapter"]:
            continue
        anchor = _normalize(entry.get("anchor_text") or "")
        if anchor and (anchor in text or text in anchor):
            return True
    return False


def _queries(paragraph: dict) -> list[str]:
    from media.broll_query import build_search_queries

    values = [paragraph["text"], paragraph.get("visual_query", "")]
    queries = build_search_queries(values, max_queries=6)
    output = []
    for query in queries:
        query = re.sub(r"\s+", " ", str(query or "")).strip()
        if query and query.lower() not in {item.lower() for item in output}:
            output.append(query)
    return output[:6]


def _screen_cached_asset(record: dict, query: str, media_type: str) -> dict:
    import media_asset_library
    if media_asset_library.get_visual_screening(record, query, MODEL_ID):
        return media_asset_library.get_visual_screening(record, query, MODEL_ID)
    from media.broll_visual_relevance import score_image_relevance, score_video_relevance
    if media_type == "image":
        result = score_image_relevance(record["path"], query)
    else:
        result = score_video_relevance(record["path"], query)
    if result.get("available"):
        media_asset_library.set_visual_screening(record, query, result, MODEL_ID)
    return result


def _pick_cached(queries: list[str], video_matches: dict, image_matches: dict,
                 used_keys: set[str]) -> tuple[dict, str, dict] | None:
    import media_asset_library

    for media_type, matches in (("video", video_matches), ("image", image_matches)):
        for query in queries:
            candidates = sorted(
                matches.get(query, []),
                key=lambda item: float(item.get("match_score") or 0),
                reverse=True,
            )
            for record in candidates:
                key = str(record.get("asset_key") or "")
                if not key or key in used_keys:
                    continue
                screening = _screen_cached_asset(record, query, media_type)
                if screening.get("accepted"):
                    media_asset_library.mark_asset_used(record)
                    return record, query, screening
    return None


def _pick_pixabay(queries: list[str], api_key: str, used_source_ids: set[str]) -> tuple[dict, str, dict] | None:
    if not api_key:
        return None

    import media_asset_library
    from media import broll_budget
    from media.broll_query import score_metadata_relevance
    from media.broll_visual_relevance import score_video_relevance
    from scripts.pixabay_asset_collector import search_pixabay, _best_video_url, _render_short_clip

    for query in queries[:4]:
        try:
            hits = search_pixabay(query, api_key, orientation="horizontal")
            time.sleep(0.65)  # Stay below Pixabay's per-minute request limit.
        except Exception as error:
            print(f"[Paragraph Asset Curator] Pixabay 搜尋失敗：{query} ({type(error).__name__})")
            continue
        ranked = []
        for hit in hits or []:
            video_id = str(hit.get("id") or "")
            source_id = f"pixabay:{video_id}:horizontal"
            if not video_id or source_id in used_source_ids:
                continue
            relevance = score_metadata_relevance(hit, query)
            if relevance.get("accepted"):
                ranked.append((float(relevance.get("score") or 0), hit, source_id))
        ranked.sort(key=lambda row: row[0], reverse=True)

        for _, hit, source_id in ranked[:3]:
            video_url, quality = _best_video_url(hit)
            if not video_url:
                continue
            allowed, reason, _ = broll_budget.reserve("downloads")
            if not allowed:
                print(f"[Paragraph Asset Curator] 下載預算用盡：{reason}")
                return None
            try:
                with tempfile.TemporaryDirectory(prefix="book_deep_dive_paragraph_") as temp:
                    clip_path = Path(temp) / "paragraph_visual.mp4"
                    if not _render_short_clip(video_url, str(clip_path), "horizontal"):
                        continue
                    allowed, reason, _ = broll_budget.reserve("video_scores")
                    if not allowed:
                        print(f"[Paragraph Asset Curator] 視覺評分預算用盡：{reason}")
                        return None
                    screening = score_video_relevance(str(clip_path), query)
                    if not screening.get("accepted"):
                        continue
                    record = media_asset_library.register_asset_file(
                        str(clip_path),
                        media_type="video",
                        provider="Pixabay",
                        source_id=source_id,
                        title=str(hit.get("tags") or query),
                        creator=str(hit.get("user") or ""),
                        source_url=str(hit.get("pageURL") or ""),
                        search_query=query,
                        tags=str(hit.get("tags") or ""),
                        orientation="horizontal",
                        duration_seconds=4.0,
                        license_name="Pixabay Content License",
                        license_url=LICENSE_URL,
                        license_status="commercial_allowed_with_restrictions",
                        attribution_required=False,
                        auto_reuse=True,
                        editorial_group="book_deep_dive_paragraphs",
                    )
                    if not record:
                        continue
                    media_asset_library.set_visual_screening(record, query, screening, MODEL_ID)
                    used_source_ids.add(source_id)
                    return record, query, screening
            except Exception as error:
                print(f"[Paragraph Asset Curator] 素材處理失敗：{source_id} ({type(error).__name__})")
    return None


def _migrate_existing_pixabay_entries(entries: list[dict], api_key: str, used_keys: set[str]) -> list[dict]:
    """Move previously hand-picked Pixabay links into the encrypted library for editor previews."""
    if not api_key:
        return []
    import media_asset_library
    from scripts.pixabay_manual_video import fetch_pixabay_video, parse_pixabay_video_url
    from scripts.pixabay_asset_collector import _best_video_url, _render_short_clip

    migrated = []
    cache_dir = ROOT / ".cache" / "pixabay_manual_video"
    for entry in entries:
        source_url = str(entry.get("source_url") or "").strip()
        if not source_url or entry.get("library_asset_key"):
            continue
        try:
            video_id = parse_pixabay_video_url(source_url)
            source_id = f"pixabay:{video_id}:horizontal"
            hit = fetch_pixabay_video(video_id, api_key, cache_dir)
            video_url, _ = _best_video_url(hit)
            if not video_url:
                continue
            with tempfile.TemporaryDirectory(prefix="book_deep_dive_migrate_") as temp:
                clip_path = Path(temp) / "manual_asset_preview.mp4"
                if not _render_short_clip(video_url, str(clip_path), "horizontal"):
                    continue
                record = media_asset_library.register_asset_file(
                    str(clip_path), media_type="video", provider="Pixabay",
                    source_id=source_id, title=str(hit.get("tags") or entry.get("id") or video_id),
                    creator=str(hit.get("user") or ""), source_url=str(hit.get("pageURL") or source_url),
                    search_query=str(entry.get("research_notes") or entry.get("anchor_text") or hit.get("tags") or ""),
                    tags=str(hit.get("tags") or ""), orientation="horizontal", duration_seconds=4.0,
                    license_name="Pixabay Content License", license_url=LICENSE_URL,
                    license_status="commercial_allowed_with_restrictions",
                    attribution_required=False, auto_reuse=True,
                    editorial_group="book_deep_dive_paragraphs",
                )
                if not record:
                    continue
                media_asset_library.mark_asset_used(record)
                key = str(record.get("asset_key") or "")
                if not key:
                    continue
                entry["media_source"] = "library"
                entry["library_asset_key"] = key
                entry["media_type"] = "video"
                entry["duration_seconds"] = 4.0
                entry["title"] = str(record.get("title") or entry.get("id") or video_id)
                entry["license_name"] = "Pixabay Content License"
                entry["license_url"] = LICENSE_URL
                entry.pop("source_url", None)
                entry.pop("file", None)
                used_keys.add(key)
                migrated.append({"id": entry.get("id"), "asset_key": key, "source_id": source_id})
                print(f"[Paragraph Asset Curator] 已將人工挑選素材匯入預覽庫：{entry.get('id')}")
        except Exception as error:
            print(f"[Paragraph Asset Curator] 舊素材預覽匯入失敗：{entry.get('id')} ({type(error).__name__})")
    return migrated


def curate_paragraph_assets(package: dict, episode_id: str, *, root: Path = ROOT,
                            require_complete: bool = False) -> dict:
    """Fill missing paragraph anchors with unique, licensed, CLIP-screened media."""
    import media_asset_library
    from media import broll_budget
    from media.broll_query import build_search_queries

    episode_id = str(episode_id or "").strip()
    if not episode_id or not re.fullmatch(r"[A-Za-z0-9_-]+", episode_id):
        raise ValueError("episode_id 格式不合法")
    paragraphs = _paragraphs(package)
    if not paragraphs:
        raise ValueError("本集沒有可供逐段策展的主持人口播段落")

    # The curation run has its own explicit budget; ordinary Daily/Mini Story
    # budgets remain unchanged in their separate workflows.
    os.environ.setdefault("BROLL_MAX_API_REQUESTS", str(max(24, len(paragraphs) * 3)))
    os.environ.setdefault("BROLL_MAX_DOWNLOADS", str(max(180, len(paragraphs) * 3)))
    os.environ.setdefault("BROLL_MAX_VIDEO_SCORES", str(max(220, len(paragraphs) * 5)))
    os.environ.setdefault("BROLL_MAX_SECONDS", "21600")
    broll_budget.reset_episode_budget()

    manifest_path = root / "assets" / "book_deep_dive" / episode_id / "assets.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        manifest = {"schema_version": 1, "episode_id": episode_id, "assets": []}
    if manifest.get("schema_version") != 1 or manifest.get("episode_id") != episode_id:
        raise ValueError("既有 Book Deep Dive 素材 manifest 的 schema 或 episode_id 不符")
    entries = list(manifest.get("assets") or [])
    if not isinstance(entries, list):
        raise ValueError("素材 manifest 的 assets 必須是陣列")

    covered_before = sum(1 for paragraph in paragraphs if _covered(entries, paragraph))
    used_keys = {
        str(item.get("library_asset_key") or "")
        for item in entries if item.get("library_asset_key")
    }
    records = media_asset_library._read_records()
    used_source_ids = {
        str(item.get("source_id") or "")
        for item in records if str(item.get("asset_key") or "") in used_keys
    }
    for entry in entries:
        source_path = urlparse(str(entry.get("source_url") or "")).path
        video_id = source_path.rsplit("-", 1)[-1].rstrip("/")
        if video_id.isdigit():
            used_source_ids.add(f"pixabay:{video_id}:horizontal")

    paragraph_queries = [_queries(paragraph) for paragraph in paragraphs]
    all_queries = list(dict.fromkeys(query for group in paragraph_queries for query in group))
    video_matches = media_asset_library.find_assets_many(
        all_queries, media_type="video", orientation="horizontal", limit=4
    )
    image_matches = media_asset_library.find_assets_many(
        all_queries, media_type="image", orientation="", limit=20
    )
    api_key = (os.environ.get("PIXABAY_API_KEY") or "").strip()
    added, missing = [], []

    for paragraph, queries in zip(paragraphs, paragraph_queries):
        if _covered(entries, paragraph):
            continue
        selected = _pick_cached(queries, video_matches, image_matches, used_keys)
        if selected is None:
            selected = _pick_pixabay(queries, api_key, used_source_ids)
        if selected is None:
            missing.append({
                "chapter": paragraph["chapter"],
                "paragraph_index": paragraph["paragraph_index"],
                "speaker": paragraph["speaker"],
                "text": paragraph["text"][:240],
                "queries": queries,
            })
            continue

        record, query, screening = selected
        key = str(record.get("asset_key") or "")
        media_type = str(record.get("media_type") or "video")
        if not key or key in used_keys:
            missing.append({
                "chapter": paragraph["chapter"],
                "paragraph_index": paragraph["paragraph_index"],
                "text": paragraph["text"][:240],
                "queries": queries,
                "reason": "duplicate_or_invalid_asset_key",
            })
            continue
        used_keys.add(key)
        if record.get("source_id"):
            used_source_ids.add(str(record["source_id"]))
        asset_id = f"auto_c{paragraph['chapter']:02d}_p{paragraph['paragraph_index']:03d}"
        entry = {
            "id": asset_id,
            "chapter": paragraph["chapter"],
            "anchor_text": paragraph["text"],
            "media_source": "library",
            "library_asset_key": key,
            "media_type": media_type,
            "duration_seconds": (min(4.0, max(1.0, len(_normalize(paragraph['text'])) / 5.85 * 0.75)) if media_type == "video" else 4.0),
            "position": "right_wide",
            "fit": "cover" if media_type == "video" else "contain",
            "motion": "evidence",
            "type": "evidence",
            "title": str(record.get("title") or query),
            "search_query": query,
            "visual_score": screening.get("score"),
            "license_name": str(record.get("license") or record.get("license_name") or ""),
            "license_url": str(record.get("license_url") or ""),
        }
        entries.append(entry)
        added.append({
            "id": asset_id,
            "chapter": paragraph["chapter"],
            "paragraph_index": paragraph["paragraph_index"],
            "asset_key": key,
            "media_type": media_type,
            "query": query,
            "visual_score": screening.get("score"),
        })
        print(f"[Paragraph Asset Curator] 配置完成：{episode_id} / {asset_id} / {query}")

    manifest["assets"] = entries
    manifest["paragraph_coverage"] = {
        "total_paragraphs": len(paragraphs),
        "covered_paragraphs": sum(1 for paragraph in paragraphs if _covered(entries, paragraph)),
        "missing_paragraphs": len(missing),
        "curated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    temporary = manifest_path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, manifest_path)

    report = {
        "episode_id": episode_id,
        "total_paragraphs": len(paragraphs),
        "covered_before": covered_before,
        "added": added,
        "covered_after": manifest["paragraph_coverage"]["covered_paragraphs"],
        "missing_count": len(missing),
        "missing": missing,
        "manifest_path": str(manifest_path.relative_to(root)),
    }
    report_path = root / f"book_deep_dive_asset_curation_report_{episode_id}.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[Paragraph Asset Curator] " + json.dumps({
        key: report[key] for key in ("episode_id", "total_paragraphs", "covered_before", "covered_after", "missing_count")
    }, ensure_ascii=False))
    if require_complete and missing:
        raise RuntimeError(
            f"{episode_id} 仍有 {len(missing)}/{len(paragraphs)} 個口播段落沒有通過視覺素材驗收；"
            f"缺口報告：{report_path.name}"
        )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Curate one screened visual asset for every Book Deep Dive paragraph")
    parser.add_argument("--episode-id", required=True)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()

    os.environ["BOOK_DEEP_DIVE_EPISODE_ID"] = args.episode_id
    from scripts import book_deep_dive

    script_path = ROOT / "episodes" / args.episode_id / "BOOK_DEEP_DIVE_SCRIPT.TXT"
    research_path = ROOT / "episodes" / args.episode_id / "BOOK_DEEP_DIVE_RESEARCH.json"
    if not script_path.is_file() or not research_path.is_file():
        raise FileNotFoundError(f"找不到 {args.episode_id} 的 Book Deep Dive 腳本或研究檔")
    script_text = script_path.read_text(encoding="utf-8-sig")
    research = json.loads(research_path.read_text(encoding="utf-8-sig"))
    package, _ = book_deep_dive._build_package(script_text, research)
    curate_paragraph_assets(package, args.episode_id, require_complete=args.require_complete)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
