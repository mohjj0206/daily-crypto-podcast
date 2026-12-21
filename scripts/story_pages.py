"""Pure Mini Story page construction and layout-audit serialization.

Dependencies are injected so this module does not import the video pipeline,
browser renderer, NotebookLM client, or global presentation state.
"""
import json
import re


def split_summary_lines(summary, sanitize_text):
    summary = sanitize_text(summary or "")
    if not summary:
        return ["今日最關鍵的一件事"]
    parts = [part for part in re.split(r"[，。；、,;\n]+", summary) if part.strip()]
    lines = []
    for part in parts:
        piece = part.strip()
        if piece:
            lines.append(piece)
    return lines or [summary]


def build_pages(
    story,
    *,
    sanitize_text,
    assign_story_layouts,
    audit_path="story_layout_audit.json",
    logger=print,
):
    """Convert approved story JSON into render pages without altering narration."""
    if not isinstance(story, dict):
        story = {}
    topic_title = (
        story.get("topic_title") or story.get("title") or "今日市場深度聚焦"
    ).strip()
    opening_lines = [
        str(line).strip() for line in (story.get("opening_lines") or [])
        if str(line).strip()
    ]
    pages = [{
        "big": str(story.get("opening_title") or "").strip() or topic_title,
        "lines": opening_lines or split_summary_lines(story.get("topic_summary") or "", sanitize_text),
        "layout": str(story.get("opening_layout") or "").strip().lower(),
        "dialogue": story.get("opening") or [],
    }]
    for slide in story.get("slides") or []:
        visual_type = slide.get("visual_type") or "broll"
        composition = str(slide.get("composition") or "").strip().lower()
        if composition not in {"full_bleed", "split_panel", "chart_support", "none"}:
            composition = (
                "none" if visual_type in {"chart", "native"} or slide.get("chart")
                else "full_bleed"
            )
        pages.append({
            "big": (slide.get("big") or "").strip(),
            "lines": slide.get("flow_steps") or slide.get("lines") or [],
            "layout": slide.get("layout") or "",
            "flow_steps": slide.get("flow_steps") or [],
            "motion": slide.get("motion") or "auto",
            "metrics": slide.get("metrics") or [],
            "chart": slide.get("chart"),
            "visual_type": visual_type,
            "composition": composition,
            "visual_query": slide.get("visual_query") or slide.get("broll_query") or "",
            "visual_prompt": slide.get("visual_prompt") or "",
            "overlay_text": slide.get("overlay_text") or "",
            "emphasis_words": slide.get("emphasis_words") or [],
            "transition": slide.get("transition") or "",
            "dialogue": slide.get("dialogue") or [],
        })
        # Preserve the complete authored visual brief. Revideo consumes these
        # fields to build data cards, timelines, process flows, evidence panels
        # and two-sided comparisons. Dropping them here collapsed rich source
        # scenes into generic title/body slides.
        for content_key in (
            "title", "body", "summary", "takeaway", "headline", "quote",
            "source", "source_name", "source_sections", "supporting_points",
            "highlights", "cards", "ticker_items", "steps", "events",
            "timeline_events", "left_points", "right_points",
            "compare_positive", "compare_risk", "compare_positive_label",
            "compare_risk_label", "chart_spec", "chart_path",
            "visual_elements", "evidence_facts", "source_citations",
            "counterpoint", "alternative_scenarios", "watchlist",
        ):
            if content_key in slide:
                pages[-1][content_key] = slide[content_key]
        # Preserve NotebookLM Studio identity, score and provenance across
        # the story -> render-page boundary.
        for metadata_key in (
            "notebooklm_slide_path", "notebooklm_slide_sha256",
            "notebooklm_slide_page", "notebooklm_slide_score",
            "notebooklm_slide_score_components", "notebooklm_slide_title",
            "notebooklm_motion", "visual_direction", "narrative_role", "visual_beat",
            "book_manual_image", "manual_visual_assets",
        ):
            if metadata_key in slide:
                pages[-1][metadata_key] = slide[metadata_key]
        if not pages[-1].get("manual_visual_assets") and isinstance(slide.get("book_manual_image"), dict):
            pages[-1]["manual_visual_assets"] = [dict(slide["book_manual_image"])]

    closing = story.get("closing") or []
    if closing:
        closing_summary = story.get("closing_summary") or ""
        closing_lines = [
            str(line).strip() for line in (story.get("closing_lines") or [])
            if str(line).strip()
        ]
        pages.append({
            "big": story.get("closing_title") or "本集最後判斷",
            "lines": closing_lines or (
                split_summary_lines(closing_summary, sanitize_text) if closing_summary else []
            ),
            "layout": "evidence" if closing_lines else "",
            "metrics": [],
            "chart": None,
            "dialogue": closing,
        })

    layout_counts = assign_story_layouts(pages)
    # 供 build_minimal_story 把非圖表 slide 版型一併寫入該線
    # 版型歷史（Mo 2026-12-18），跨集重疊才量測得到。
    if isinstance(story, dict):
        story["_slide_layout_counts"] = dict(layout_counts)
    distinct_layouts = len(layout_counts)
    logger(
        "[Minimal Layout QA] 本集版型分布："
        + json.dumps(layout_counts, ensure_ascii=False)
        + f"｜共 {distinct_layouts} 種版型"
    )
    warning = len(pages) >= 5 and distinct_layouts < 3
    if warning:
        logger(
            "[Minimal Layout QA] 品質提醒：本集可用頁數已達 5 頁，"
            "但可辨識版型少於 3 種；請檢查 AI 是否忽略場景與內容版型指示。"
        )
    with open(audit_path, "w", encoding="utf-8") as handle:
        json.dump({
            "slide_count": len(pages),
            "distinct_layout_count": distinct_layouts,
            "layout_distribution": layout_counts,
            "slides": [
                {
                    "slide": index,
                    "title": page.get("big", ""),
                    "layout": page.get("layout", "quote"),
                }
                for index, page in enumerate(pages, 1)
            ],
            "warning": bool(warning),
        }, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return pages



def prepare_native_fallback_page(page):
    """Remove stale selected B-roll media before rendering a native recovery scene."""
    fallback_page = dict(page or {})
    fallback_page["composition"] = "full_bleed"
    # Revideo gives an explicitly selected asset precedence over its broll_path
    # argument. Leaving the previous B-roll selection here silently reuses the
    # rejected clip even when render_slide_video(..., broll_path=None) is called.
    fallback_page["_visual_asset_path"] = None
    fallback_page["_visual_asset_source"] = "native"
    fallback_page.pop("_broll_composition_assigned", None)
    return fallback_page
