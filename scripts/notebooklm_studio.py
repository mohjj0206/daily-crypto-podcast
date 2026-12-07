"""Optional NotebookLM Studio slide-deck generation and scene-level asset matching.

NotebookLM pages are auxiliary visual assets. They never replace narration,
the channel slide renderer, subtitles, mascots, or the existing B-roll pipeline.
"""
import asyncio
import hashlib
import json
import os
import re
from pathlib import Path


def _normalise_text(value):
    return re.sub(r"\s+", "", str(value or "")).casefold()


def _ngrams(value, size=2):
    text = _normalise_text(value)
    if len(text) < size:
        return {text} if text else set()
    return {text[index:index + size] for index in range(len(text) - size + 1)}


def _scene_text(slide):
    slide = slide if isinstance(slide, dict) else {}
    parts = [
        slide.get("big"), slide.get("title"), slide.get("chapter_title"),
        slide.get("visual_prompt"), slide.get("visual_query"), slide.get("body"), slide.get("content"),
    ]
    parts.extend(slide.get("lines") or slide.get("insights") or [])
    dialogue = slide.get("dialogue") or slide.get("narration") or []
    if isinstance(dialogue, str):
        parts.append(dialogue)
    else:
        for item in dialogue:
            if isinstance(item, dict):
                parts.append(item.get("text"))
            elif isinstance(item, (list, tuple)) and item:
                parts.append(item[-1])
            else:
                parts.append(item)
    return " ".join(str(part or "") for part in parts if part)


def _score_page_for_scene(slide, page):
    """Score a Studio page against a scene using title + evidence coverage.

    Page coverage rewards a page whose meaningful text is represented by the
    scene; title coverage prevents long narration from matching on generic
    incidental words alone. Scene coverage is retained as a precision signal.
    """
    scene_text = _scene_text(slide)
    page_text = str(page.get("text") or "")
    scene_grams = _ngrams(scene_text)
    page_grams = _ngrams(page_text)
    if len(scene_grams) < 8 or len(page_grams) < 8:
        return 0.0, {}
    overlap = scene_grams & page_grams
    page_coverage = len(overlap) / max(1, len(page_grams))
    scene_coverage = len(overlap) / max(1, len(scene_grams))
    title = str(slide.get("big") or slide.get("title") or slide.get("chapter_title") or "")
    title_grams = _ngrams(title)
    title_coverage = (
        len(title_grams & page_grams) / max(1, len(title_grams))
        if len(title_grams) >= 2 else page_coverage
    )
    # A page must describe the scene, not merely share a generic keyword.
    score = 0.50 * page_coverage + 0.35 * title_coverage + 0.15 * min(1.0, scene_coverage * 4)
    return score, {
        "page_coverage": round(page_coverage, 4),
        "title_coverage": round(title_coverage, 4),
        "scene_coverage": round(scene_coverage, 4),
        "shared_bigram_count": len(overlap),
    }


def match_studio_pages_to_scenes(slides, pages, *, threshold=0.24, min_overlap=8):
    """Attach relevant Studio pages once each; preserve narration and scene order."""
    scenes = slides if isinstance(slides, list) else []
    page_rows = pages if isinstance(pages, list) else []
    used_pages = set()
    matches = []
    for scene_index, slide in enumerate(scenes):
        if not isinstance(slide, dict):
            continue
        candidates = []
        for page_index, page in enumerate(page_rows):
            if page_index in used_pages or not isinstance(page, dict):
                continue
            score, components = _score_page_for_scene(slide, page)
            if components.get("shared_bigram_count", 0) < min_overlap:
                continue
            candidates.append((score, page_index, page, components))
        if not candidates:
            continue
        score, page_index, page, components = max(
            candidates, key=lambda item: (item[0], -item[1])
        )
        if score < threshold or not page.get("image_path"):
            continue
        image_path = str(page["image_path"])
        if not os.path.isfile(image_path) or os.path.getsize(image_path) <= 0:
            continue
        slide["notebooklm_slide_path"] = image_path
        slide["notebooklm_slide_sha256"] = hashlib.sha256(
            Path(image_path).read_bytes()
        ).hexdigest()
        slide["notebooklm_slide_page"] = int(page.get("page") or page_index + 1)
        slide["notebooklm_slide_score"] = round(score, 4)
        slide["notebooklm_slide_score_components"] = components
        slide["notebooklm_slide_title"] = str(page.get("title") or "")[:120]
        # B-roll remains first priority. Studio pages are a secondary reference
        # and are shown only in layouts with safe room for an editorial side panel.
        layout = str(slide.get("layout") or slide.get("layout_type") or "").lower()
        if layout not in {
            "chart_spotlight", "versus_clash", "process_flow",
            "timeline_visual", "timeline_steps", "bar_comparison",
            "metric_spotlight", "data", "metrics",
        }:
            if slide.get("composition") not in {"split_panel", "side_panel"}:
                slide["composition"] = "split_panel"
        used_pages.add(page_index)
        matches.append({
            "scene": scene_index + 1,
            "scene_title": str(slide.get("big") or slide.get("title") or "")[:120],
            "page": slide["notebooklm_slide_page"],
            "score": slide["notebooklm_slide_score"],
            "sha256": slide["notebooklm_slide_sha256"],
            "score_components": components,
            "title": slide["notebooklm_slide_title"],
            "visual_role": (slide.get("visual_direction") or {}).get("narrative_role", ""),
        })
    return matches

async def _generate_and_download(notebook_id, source_ids, output_dir, pipeline, topic):
    from notebooklm import NotebookLMClient

    timeout = max(90, min(900, int(os.getenv("NOTEBOOKLM_STUDIO_SLIDES_TIMEOUT", "480"))))
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = output_dir / "notebooklm_studio_slides.pdf"
    instructions = (
        "請以繁體中文製作 Presenter Slides 風格的加密資產視覺敘事簡報。"
        "只使用本集指定來源，不可補造數據、事件、因果或預測。"
        "先建立故事弧線：問題／衝突、關鍵證據、機制解釋、轉折、影響與結論；"
        "每頁只呈現一個可被口播解釋的核心論點，不要把旁白整段貼上投影片。"
        "依內容交替使用時間線、證據主張、數據圖解、因果流程、正反比較、情境隱喻；"
        "不同頁面要有不同構圖與視覺重心，禁止整份簡報重複同一版型。"
        "優先使用可理解的視覺隱喻與清楚的圖表關係，避免無意義裝飾、泛用圖示、"
        "空泛標題、堆疊條列、通用封面及沒有來源的預測。"
        "數據必須保留日期、單位、統計口徑及來源限制；比較必須使用可比較的數據。"
        "這份簡報供《幣看深潛》編輯逐幕挑選視覺參考，不是最終影片，也不取代原有旁白。"
        "最終影片會由既有引擎重新套用頻道版型、字幕、雙主持人、動畫與時間軸。"
    )
    async with NotebookLMClient.from_storage(timeout=180) as client:
        task = await client.artifacts.generate_slide_deck(
            notebook_id,
            source_ids=source_ids or None,
            language="zh-TW",
            instructions=instructions,
        )
        completed = await client.artifacts.wait_for_completion(
            notebook_id, task.task_id, timeout=timeout,
            initial_interval=3.0, max_interval=15.0,
        )
        status = str(getattr(completed, "status", "") or "").lower()
        if status not in {"completed", "complete", "success", "succeeded"}:
            raise RuntimeError("NotebookLM Studio slide deck did not complete")
        await client.artifacts.download_slide_deck(
            notebook_id, str(pdf_path), artifact_id=task.task_id,
            output_format="pdf",
        )
    if not pdf_path.is_file() or pdf_path.stat().st_size <= 0:
        raise RuntimeError("NotebookLM Studio returned an empty PDF")
    return str(pdf_path)


def generate_notebooklm_studio_deck(notebook_id, source_ids, pipeline, topic):
    """Generate and rasterize one optional deck; all errors degrade gracefully."""
    if os.getenv("NOTEBOOKLM_STUDIO_SLIDES_ENABLED", "true").strip().lower() in {
        "0", "false", "no", "off",
    }:
        return {"status": "disabled", "pipeline": pipeline, "pages": []}
    if not os.getenv("NOTEBOOKLM_AUTH_JSON", "").strip():
        return {"status": "skipped", "reason": "NotebookLM web authentication is not configured",
                "pipeline": pipeline, "pages": []}
    if not notebook_id or not source_ids:
        return {"status": "skipped", "reason": "NotebookLM notebook/source IDs are missing",
                "pipeline": pipeline, "pages": []}
    try:
        import fitz
        pdf_path = asyncio.run(_generate_and_download(
            notebook_id, source_ids, "notebooklm_studio/" + pipeline, pipeline, topic
        ))
        document = fitz.open(pdf_path)
        pages = []
        for index, page in enumerate(document):
            if index >= 30:
                break
            text = (page.get_text("text") or "").strip()
            if not text:
                continue
            image_path = Path(pdf_path).with_name("page_{:02d}.png".format(index + 1))
            pixmap = page.get_pixmap(matrix=fitz.Matrix(1.35, 1.35), alpha=False)
            pixmap.save(str(image_path))
            pages.append({
                "page": index + 1,
                "title": next((line.strip() for line in text.splitlines() if line.strip()), ""),
                "text": text[:5000],
                "image_path": str(image_path),
            })
        document.close()
        return {
            "status": "success" if pages else "empty",
            "pipeline": pipeline,
            "topic": str(topic or "")[:160],
            "pdf_path": pdf_path,
            "page_count": len(pages),
            "pages": pages,
            "provider": "notebooklm_py_unofficial_studio",
        }
    except Exception as error:
        return {
            "status": "unavailable",
            "pipeline": pipeline,
            "pages": [],
            "reason": "{}: Studio slide generation/download failed; production will use existing visuals".format(
                type(error).__name__
            ),
        }


def attach_notebooklm_studio_pages(slides, studio_report):
    """Match and attach only relevant page images; preserve all existing slide fields."""
    if not isinstance(studio_report, dict) or studio_report.get("status") != "success":
        return []
    matches = match_studio_pages_to_scenes(
        slides, studio_report.get("pages") or []
    )
    studio_report["scene_matches"] = matches
    studio_report["matched_scene_count"] = len(matches)
    return matches


def write_visual_usage_report(pipeline, scene_rows, status="completed"):
    """Persist actual scene-level Studio usage, including partial render progress."""
    pipeline = str(pipeline or "unknown").strip().lower()
    rows = [row for row in (scene_rows or []) if isinstance(row, dict)]
    attached = [row for row in rows if row.get("notebooklm_slide_attached")]
    selected = [row for row in attached if row.get("notebooklm_visual_selected")]

    def scene_id(row):
        return row.get("segment", row.get("slide"))

    def not_used_reason(row):
        reason = str(row.get("notebooklm_not_used_reason") or "").strip()
        if reason:
            return reason
        source = str(row.get("visual_asset_source") or "").lower()
        if source in {"pixabay", "pixabay b-roll"} or row.get("source") == "Pixabay":
            return "Pixabay B-roll priority"
        if source in {"native", "native_fallback"}:
            return "Native/chart visual priority"
        return "Studio page was attached but not selected by the final renderer"

    payload = {
        "schema_version": 1,
        "pipeline": pipeline,
        "status": str(status or "completed"),
        "scene_count": len(rows),
        "attached_scene_count": len(attached),
        "selected_scene_count": len(selected),
        "selected_scenes": [
            {"scene": scene_id(row), "page": row.get("notebooklm_slide_page"),
             "score": row.get("notebooklm_slide_score")}
            for row in selected
        ],
        "not_selected_scenes": [
            {"scene": scene_id(row), "page": row.get("notebooklm_slide_page"),
             "reason": not_used_reason(row)}
            for row in attached if not row.get("notebooklm_visual_selected")
        ],
        "visual_priority": [
            "validated_pixabay_broll", "matched_notebooklm_studio", "native_visual"
        ],
    }
    output_path = Path("notebooklm_visual_usage_{}.json".format(pipeline))
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\\n",
        encoding="utf-8",
    )
    return payload


def write_studio_report(report, pipeline):
    path = Path("notebooklm_studio_{}_report.json".format(pipeline))
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return str(path)
