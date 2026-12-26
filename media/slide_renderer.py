"""動態投影片 HTML、揭示動畫與 Playwright／FFmpeg 渲染。"""

import base64
import html
import json
import os

from media.slide_capture import capture_slide_video
from media.slide_motion import MOTION_CSS, build_motion_script, build_scene_motion_attributes, infer_transition_relation
from media.visual_composition import VISUAL_PANEL_CSS, build_visual_panel_markup
from media.slide_design import (
    SLIDE_DESIGN_CSS,
    build_metric_cards_markup,
    build_process_flow_markup,
    build_timeline_markup,
    build_bar_comparison_markup,
    build_metric_spotlight_markup,
    build_news_highlight_markup,
    build_versus_split_markup,
    normalize_slide_design,
)


def build_reveal_end_timestamps(reveal_timestamps, window_sec, hold_seconds=3.2):
    """Give each spoken overlay a finite lifetime; the final point must also leave."""
    window = max(0.0, float(window_sec))
    starts = []
    for value in reveal_timestamps or []:
        try:
            starts.append(min(window, max(0.0, float(value))))
        except (TypeError, ValueError):
            continue
    ends = []
    for index, start in enumerate(starts):
        if index + 1 < len(starts):
            end = starts[index + 1]
        else:
            end = min(window, start + max(0.0, float(hold_seconds)))
        ends.append(round(max(start, end), 3))
    return ends


def render_animated_slide(idx, slide_data, dur_sec, out_mp4, browser, reveal_timestamps=None, *, script_writer, presentation, main_design_width, main_design_height, main_output_scale, main_video_width, main_video_height, video_fps, video_crf, highlight_key_numbers, resolve_reveal_timestamps):
    if browser is None:
        raise RuntimeError("Playwright Chromium must be started before rendering slides.")
    if dur_sec <= 0:
        raise ValueError(f"Slide {idx} duration must be positive.")

    slide_data = dict(slide_data or {})
    slide_data.update(normalize_slide_design(slide_data, idx))
    scene_motion_attributes = build_scene_motion_attributes(slide_data)
    design = slide_data.get("visual_elements") or {}
    layout_type = slide_data.get("layout_type")
    highlights = slide_data.get("highlights", [])
    if isinstance(highlights, str):
        highlights = highlights.splitlines()
    # 強制保底：任何原因導致重點為空時，從標題／內文切出至少 3 張卡，
    # 確保畫面永不出現「只有箭頭／VS 章、卡片全隱形」的空白頁。
    highlights = [str(item).strip() for item in (highlights or []) if str(item).strip()]
    if not highlights:
        fallback_title = script_writer.clean_slide_title(slide_data.get("title", "")).strip()
        fallback_body = script_writer.clean_slide_text(slide_data.get("body", "")).strip()
        for source in (fallback_title, fallback_body):
            for line in str(source).splitlines():
                line = line.strip()
                if line and line not in highlights:
                    highlights.append(line)
        highlights = highlights[:3] or [fallback_title or "先看結構再談價格"]
    reveal_count = 0
    highlight_state = {"remaining": 3}
    # scene 背景變體偏移依本幕標題雜湊（2026-12-23 下午審計）：
    # 原本 (idx-1)%4 每集第一幕永遠 scene-0，跨集起點寫死。
    import hashlib as _hashlib
    _scene_offset = int(_hashlib.sha256(
        str(slide_data.get("title") or slide_data.get("big")
            or "").encode("utf-8")).hexdigest()[:8], 16) % 4
    title_markup = highlight_key_numbers(
        script_writer.clean_slide_title(slide_data.get("title", "")), highlight_state
    )
    overlay_text = html.escape(str(slide_data.get("overlay_text") or "").strip())
    emphasis_words = [
        html.escape(str(word).strip())
        for word in (slide_data.get("emphasis_words") or [])
        if str(word).strip()
    ][:4]
    visual_overlay_markup = (
        f'<div class="scene-overlay"><span>{overlay_text}</span>'
        + "".join(f'<b>{word}</b>' for word in emphasis_words)
        + '</div>'
        if overlay_text or emphasis_words else ""
    )
    chart_markup = ""
    chart_path = slide_data.get("chart_path")
    if chart_path:
        with open(chart_path, "rb") as chart_file:
            chart_data = base64.b64encode(chart_file.read()).decode("ascii")
        chart_markup = (
            '<div class="visual chart"><img alt="" '
            f'src="data:image/png;base64,{chart_data}"></div>'
        )
    elif slide_data.get("chart_type") == "gauge":
        raw_gauge_value = slide_data.get("gauge_value")
        if raw_gauge_value is None:
            chart_markup = (
                '<div class="visual gauge">'
                '<div class="gauge-title">市場情緒指數</div>'
                '</div>'
            )
        else:
            gauge_value = min(100, max(0, int(raw_gauge_value)))
            chart_markup = (
                '<div class="visual gauge">'
                '<div class="gauge-title">市場情緒指數</div>'
                '<div class="gauge-track">'
                '<span class="fear"></span><span class="caution"></span>'
                '<span class="neutral"></span><span class="greed"></span>'
                '<span class="extreme-greed"></span></div>'
                f'<div class="gauge-marker" style="left:{gauge_value}%"></div>'
                f'<div class="gauge-value">{gauge_value}<small> / 100</small></div>'
                '</div>'
            )

    raw_layout = slide_data.get("layout")
    if layout_type == "quote_impact":
        quote = design.get("quote")
        if quote:
            highlights = [quote] + list(design.get("supporting_points") or [])
    elif layout_type == "versus_split":
        left_points = list(design.get("left_points") or [])
        right_points = list(design.get("right_points") or [])
        # Existing renderer places the risk panel on the left and support panel on the right.
        if left_points:
            slide_data["compare_risk"] = "；".join(left_points)
            slide_data["compare_risk_label"] = design.get("left_title") or "左側觀點"
        if right_points:
            slide_data["compare_positive"] = "；".join(right_points)
            slide_data["compare_positive_label"] = design.get("right_title") or "右側觀點"
    raw_layout = slide_data.get("layout")
    layout_alias = {
        "compare": "versus_clash",
        "chart": "chart_spotlight",
        "hero": "impact_quote",
        "summary": "impact_quote",
    }
    layout = layout_alias.get(raw_layout, raw_layout)
    if layout not in {"impact_quote", "versus_clash", "chart_spotlight", "timeline_steps", "news_highlight", "metric_cards", "process_flow", "timeline_visual", "bar_comparison", "metric_spotlight"}:
        layout = "chart_spotlight" if chart_markup else "impact_quote"
    if layout == "chart_spotlight" and not chart_markup:
        layout = "impact_quote"
    compare_positive = str(
        slide_data.get("compare_positive") or (highlights[0] if highlights else "")
    ).strip()
    compare_risk = str(
        slide_data.get("compare_risk") or (highlights[1] if len(highlights) > 1 else "")
    ).strip()
    if layout == "versus_clash" and (not compare_positive or not compare_risk):
        # 比較證據不完整時不硬湊多空對決版，改用有資料的重點呈現。
        layout = "impact_quote"
        highlights = [item for item in (compare_positive, compare_risk) if item] or highlights
    if layout == "chart_spotlight":
        highlights = highlights[:5]

    list_markup = ""
    if layout == "chart_spotlight":
        spotlight_items = [item for item in highlights if str(item).strip()]
        reveal_count = len(spotlight_items)
        list_markup = "".join(
            f'<li class="reveal-node">{highlight_key_numbers(script_writer.clean_slide_text(item), highlight_state)}</li>'
            for item in spotlight_items
        )
    chart_badge = html.escape(str(slide_data.get("chart_badge") or "").strip())
    chart_badge_markup = (
        f'<div class="spotlight-badge"><i class="pulse-dot"></i>{chart_badge}</div>'
        if chart_badge else ""
    )
    slide_caption = script_writer.clean_slide_text(str(slide_data.get("caption", ""))).strip()
    chart_caption_markup = (
        f'<li class="chart-caption">{html.escape(slide_caption)}</li>'
        if slide_caption and layout == "chart_spotlight"
        else ""
    )

    if layout == "versus_clash" and layout_type == "versus_split":
        content_markup, reveal_count = build_versus_split_markup(design, slide_data.get("highlight_keywords") or [])
        if not content_markup:
            layout = "impact_quote"
            fallback_quote = highlights[0] if highlights else str(slide_data.get("title") or "")
            content_markup = '<section class="content impact-quote-layout"><div class="impact-quote-box"><blockquote class="impact-quote-text reveal-node">' + highlight_key_numbers(script_writer.clean_slide_text(fallback_quote), highlight_state) + '</blockquote></div></section>'
            reveal_count = 1
    elif layout == "timeline_visual":
        content_markup, reveal_count = build_timeline_markup(
            design, slide_data.get("highlight_keywords") or []
        )
        if not content_markup:
            layout = "impact_quote"
            fallback_quote = highlights[0] if highlights else str(slide_data.get("title") or "")
            content_markup = '<section class="content impact-quote-layout"><div class="impact-quote-box"><blockquote class="impact-quote-text reveal-node">' + highlight_key_numbers(script_writer.clean_slide_text(fallback_quote), highlight_state) + '</blockquote></div></section>'
            reveal_count = 1
    elif layout == "bar_comparison":
        content_markup, reveal_count = build_bar_comparison_markup(
            design, slide_data.get("highlight_keywords") or []
        )
        if not content_markup:
            layout = "impact_quote"
            fallback_quote = highlights[0] if highlights else str(slide_data.get("title") or "")
            content_markup = '<section class="content impact-quote-layout"><div class="impact-quote-box"><blockquote class="impact-quote-text reveal-node">' + highlight_key_numbers(script_writer.clean_slide_text(fallback_quote), highlight_state) + '</blockquote></div></section>'
            reveal_count = 1
    elif layout == "metric_spotlight":
        content_markup, reveal_count = build_metric_spotlight_markup(
            design, slide_data.get("highlight_keywords") or []
        )
        if not content_markup:
            layout = "impact_quote"
            fallback_quote = highlights[0] if highlights else str(slide_data.get("title") or "")
            content_markup = '<section class="content impact-quote-layout"><div class="impact-quote-box"><blockquote class="impact-quote-text reveal-node">' + highlight_key_numbers(script_writer.clean_slide_text(fallback_quote), highlight_state) + '</blockquote></div></section>'
            reveal_count = 1
    elif layout == "news_highlight":
        content_markup, reveal_count = build_news_highlight_markup(design, slide_data.get("highlight_keywords") or [])
        if not content_markup:
            layout = "impact_quote"
            fallback_items = [item for item in highlights if str(item).strip()]
            core_quote = fallback_items[0] if fallback_items else str(slide_data.get("title") or "")
            quote_markup = highlight_key_numbers(script_writer.clean_slide_text(core_quote), highlight_state)
            content_markup = '<section class="content impact-quote-layout"><div class="impact-quote-box"><blockquote class="impact-quote-text reveal-node">' + quote_markup + '</blockquote></div></section>'
            reveal_count = 1
    elif layout == "process_flow":
        content_markup, reveal_count = build_process_flow_markup(
            design, slide_data.get("highlight_keywords") or []
        )
        if not content_markup:
            layout = "impact_quote"
            fallback_quote = highlights[0] if highlights else str(slide_data.get("title") or "")
            content_markup = '<section class="content impact-quote-layout"><div class="impact-quote-box"><blockquote class="impact-quote-text reveal-node">' + highlight_key_numbers(script_writer.clean_slide_text(fallback_quote), highlight_state) + '</blockquote></div></section>'
            reveal_count = 1
    elif layout == "metric_cards":
        content_markup, reveal_count = build_metric_cards_markup(design, slide_data.get("highlight_keywords") or [])
        if not content_markup:
            layout = "impact_quote"
            fallback_items = [item for item in highlights if str(item).strip()]
            core_quote = fallback_items[0] if fallback_items else str(slide_data.get("title") or "")
            quote_markup = highlight_key_numbers(script_writer.clean_slide_text(core_quote), highlight_state)
            content_markup = '<section class="content impact-quote-layout"><div class="impact-quote-box"><blockquote class="impact-quote-text reveal-node">' + quote_markup + '</blockquote></div></section>'
            reveal_count = 1
    elif layout == "versus_clash":
        positive_markup = highlight_key_numbers(
            script_writer.clean_slide_text(compare_positive), highlight_state
        )
        risk_markup = highlight_key_numbers(
            script_writer.clean_slide_text(compare_risk), highlight_state
        )
        positive_label = html.escape(str(slide_data.get("compare_positive_label") or "").strip())
        risk_label = html.escape(str(slide_data.get("compare_risk_label") or "").strip())
        positive_header = (
            f'<header class="versus-badge bull-badge">{positive_label}</header>'
            if positive_label else ""
        )
        risk_header = (
            f'<header class="versus-badge bear-badge">{risk_label}</header>'
            if risk_label else ""
        )
        content_markup = (
            '<section class="content versus-clash-layout">'
            '<article class="versus-panel bear reveal-node">'
            f'{risk_header}'
            f'<div class="versus-body"><ul><li>{risk_markup}</li></ul></div></article>'
            '<div class="vs-emblem" aria-hidden="true"><span>VS</span></div>'
            '<article class="versus-panel bull reveal-node">'
            f'{positive_header}'
            f'<div class="versus-body"><ul><li>{positive_markup}</li></ul></div></article>'
            '</section>'
        )
        reveal_count = 2
    elif layout == "chart_spotlight":
        content_markup = (
            '<section class="content chart-spotlight-layout">'
            f'<div class="spotlight-visual">{chart_markup}</div>'
            '<aside class="spotlight-card">'
            f'{chart_badge_markup}'
            f'<ul>{list_markup}{chart_caption_markup}</ul>'
            '</aside></section>'
        )
    elif layout == "timeline_steps":
        step_tones = ["step-bull", "step-neutral", "step-bear"]
        cards_html = []
        step_items = [str(item).strip() for item in highlights if str(item).strip()][:3]
        if not step_items:
            step_items = [str(slide_data.get("title") or "")]
        for s_idx, raw_step in enumerate(step_items):
            tag_label = ""
            body_text = raw_step
            for sep in ("｜", "："):
                if sep in raw_step:
                    parts = raw_step.split(sep, 1)
                    if 2 <= len(parts[0].strip()) <= 16 and parts[1].strip():
                        tag_label = parts[0].strip()
                        body_text = parts[1].strip()
                        break
            tone_cls = step_tones[s_idx % len(step_tones)]
            body_markup = highlight_key_numbers(script_writer.clean_slide_text(body_text), highlight_state)
            tag_markup = (
                f'<div class="step-pill">{html.escape(tag_label)}</div>'
                if tag_label else ""
            )
            if s_idx > 0:
                cards_html.append('<div class="timeline-arrow" aria-hidden="true">➔</div>')
            cards_html.append(
                f'<article class="timeline-card {tone_cls} reveal-node" style="--step-idx:{s_idx}">'
                f'{tag_markup}'
                f'<p class="step-text">{body_markup}</p>'
                '</article>'
            )
        reveal_count = len(step_items)
        content_markup = (
            '<section class="content timeline-steps-layout">'
            + "".join(cards_html)
            + '</section>'
        )
    else:
        clean_items = [str(item).strip() for item in highlights if str(item).strip()]
        core_quote = clean_items[0] if clean_items else str(slide_data.get("title") or "")
        sub_lines = clean_items[1:3] if len(clean_items) > 1 else []
        quote_markup = highlight_key_numbers(script_writer.clean_slide_text(core_quote), highlight_state)
        sub_markup = "".join(
            f'<p class="impact-sub reveal-node">{highlight_key_numbers(script_writer.clean_slide_text(sub), highlight_state)}</p>'
            for sub in sub_lines
        )
        reveal_count = 1 + len(sub_lines)
        impact_tags = [
            html.escape(str(value).strip())
            for value in (design.get("asset_tag"), design.get("speaker_tag"), slide_data.get("eyebrow"))
            if str(value or "").strip()
        ][:3]
        impact_tag_markup = "".join(
            f'<span class="impact-tag">{tag}</span>' for tag in impact_tags
        )
        content_markup = (
            '<section class="content impact-quote-layout">'
            '<div class="impact-quote-box">'
            f'{impact_tag_markup}'
            f'<blockquote class="impact-quote-text reveal-node">{quote_markup}</blockquote>'
            '<div class="impact-divider"></div>'
            f'{sub_markup}'
            '</div></section>'
        )

    # Editorial charts may accompany any selected layout. Previously chart_path was
    # only displayed by chart_spotlight, silently dropping charts on news/timeline pages.
    if chart_path and layout != "chart_spotlight":
        content_markup = (
            '<section class="content editorial-chart-layout">'
            f'<div class="editorial-chart-panel">{chart_markup}</div>'
            f'<div class="editorial-chart-notes">{content_markup}</div>'
            '</section>'
        )

    # Persist the final renderer-resolved layout, not merely the upstream hint/alias.
    slide_data["_rendered_layout"] = layout
    frame_class = f"frame layout-{layout}" + (" compact" if slide_data.get("compact") else "")
    label_markup = html.escape(str(slide_data.get("label", "")))
    accent = html.escape(str(slide_data.get("accent", "#fbbf24")))
    ticker_markup = "".join(
        '<div class="ticker-item">'
        f'<span class="ticker-label">{html.escape(str(item.get("label", "")))}</span>'
        f'<strong class="{html.escape(str(item.get("tone", "neutral")))}">'
        f'{html.escape(str(item.get("value", "")))}</strong>'
        f'<span class="ticker-detail {html.escape(str(item.get("tone", "neutral")))}">'
        f'{html.escape(str(item.get("detail", "")))}</span></div>'
        for item in slide_data.get("ticker_items", [])
    )
    # 讓瀏覽器動畫與 TTS 使用同一段真實時間軸。
    # 舊版只錄 6 秒再以 tpad 凍結最後一格，造成長頁面大部分時間完全靜止。
    # 海報前導後多錄 0.25 秒緩衝，並以 clone padding 保證投影片不短於口播時間軸。
    capture_preroll = 0.75
    tail_record_seconds = max(0.1, float(dur_sec) - capture_preroll + 0.25)
    pace = max(0.22, min(0.55, float(dur_sec) / 16.0))
    if reveal_timestamps is None:
        reveal_timestamps = slide_data.get("reveal_timestamps")
    # 錄影最初 0.75 秒由已載入的海報畫面補上；揭示時間同步加上錄影預熱偏移，
    # 讓輸出影片的 0 秒仍對應口播時間軸的 0 秒。
    reveal_list = [
        round(value + capture_preroll, 3)
        for value in resolve_reveal_timestamps(reveal_timestamps, reveal_count, float(dur_sec))
    ]
    reveal_ts_json = json.dumps(reveal_list)
    reveal_end_ts_json = json.dumps(
        build_reveal_end_timestamps(reveal_list, float(dur_sec))
    )

    # B-Roll 實景動態底圖：有 broll_path 時於 slide-stage 底層循環播放，
    # 並疊加 55% 半透明深色暗角遮罩，確保前景字卡高對比可讀。
    broll_path = slide_data.get("broll_path")
    notebooklm_slide_path = slide_data.get("notebooklm_slide_path")
    selected_visual_path = broll_path or notebooklm_slide_path
    visual_type = "infographic" if (not broll_path and notebooklm_slide_path) else str(slide_data.get("visual_type") or "broll")
    composition = str(slide_data.get("composition") or "full_bleed")
    panel_layout_allowed = (
        slide_data.get("layout") not in {"chart_spotlight", "bar_comparison", "metric_spotlight"}
        or bool(not broll_path and notebooklm_slide_path)
    )
    use_visual_panel = (
        bool(selected_visual_path) and composition in {"side_panel", "split_panel"}
        and panel_layout_allowed
    )
    visual_panel_markup = (
        build_visual_panel_markup(
            selected_visual_path,
            title=slide_data.get("visual_prompt") or slide_data.get("visual_query") or slide_data.get("title"),
            visual_type=visual_type,
            motion=(
                slide_data.get("notebooklm_motion")
                if notebooklm_slide_path and not broll_path else ""
            ),
        )
        if use_visual_panel else ""
    )
    broll_markup = ""
    if broll_path and os.path.exists(broll_path) and not visual_panel_markup:
        try:
            with open(broll_path, "rb") as broll_file:
                broll_data = base64.b64encode(broll_file.read()).decode("ascii")
            broll_markup = (
                '<video class="broll-bg" autoplay muted loop playsinline preload="auto" '
                f'src="data:video/mp4;base64,{broll_data}"></video>'
                '<div class="broll-veil"></div>'
            )
        except OSError:
            broll_markup = ""

    insights = slide_data.get("insights") or {}
    insight_labels = slide_data.get("insight_labels") or {}
    mvrv_pct = int(insights.get("mvrv_pct") or 40)
    mvrv_markup = ""
    if insights.get("mvrv_available"):
        mvrv_markup = (
            f"<article><small>{html.escape(str(insight_labels.get('mvrv', 'MVRV Z-Score')))}</small>"
            f"<strong>{html.escape(str(insights.get('mvrv', '')))}</strong>"
            f"<em>{html.escape(str(insights.get('zone', '')))}</em>"
            "<div class=\"mvrv-bar\"><i></i></div></article>"
        )
    insight_markup = (
        mvrv_markup
        + f"<article><small>{html.escape(str(insight_labels.get('level', '支撐 / 壓力')))}</small>"
        f"<strong class=\"pulse\">{html.escape(str(insights.get('support', '—')))}</strong>"
        f"<em>{html.escape(str(insights.get('resistance', '—')))}</em></article>"
        f"<article><small>{html.escape(str(insight_labels.get('indicator', 'RSI / 均線')))}</small>"
        f"<strong>{html.escape(str(insights.get('rsi', '—')))}</strong>"
        f"<em>{html.escape(str(insights.get('sma', '')))}</em></article>"
        f"<article><small>{html.escape(str(insight_labels.get('conclusion', '今日結論')))}</small>"
        f"<strong>{html.escape(str(insights.get('headline', '紀律觀察')))}</strong>"
        f"<em>{html.escape(str(insights.get('detail', '')))}</em></article>"
    )
    html_doc = f"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width={main_video_width}, initial-scale=1">
<style>
{presentation.dark_css(bool(broll_markup))}
{VISUAL_PANEL_CSS}
{SLIDE_DESIGN_CSS}
.slide-stage .metric-cards-layout .reveal-node.is-dimmed{{display:flex!important;opacity:.72!important;visibility:visible!important;transform:scale(.985)!important;}}
.slide-stage .metric-cards-layout .reveal-node.is-active{{display:flex!important;opacity:1!important;visibility:visible!important;transform:none!important;box-shadow:0 16px 42px rgba(56,189,248,.22),0 12px 34px rgba(0,0,0,.28)!important;}}
.slide-stage .news-highlight-layout .reveal-node.is-dimmed{{display:block!important;opacity:.78!important;visibility:visible!important;transform:none!important;}}
.slide-stage .news-highlight-layout .reveal-node.is-active{{display:block!important;opacity:1!important;visibility:visible!important;transform:none!important;}}
.visual-composition {{ display:grid; grid-template-columns:minmax(0,1.28fr) minmax(300px,.72fr); gap:22px; flex:1 1 auto; min-height:0; }}
.editorial-chart-layout {{ display:grid; grid-template-columns:minmax(0,1.18fr) minmax(300px,.82fr); gap:22px; flex:1 1 auto; min-height:0; overflow:hidden; }}
.editorial-chart-panel {{ min-width:0; min-height:0; display:flex; align-items:center; justify-content:center; overflow:hidden; border:1px solid rgba(148,163,184,.22); border-radius:16px; background:rgba(15,23,42,.88); padding:12px; }}
.editorial-chart-panel .visual.chart {{ width:100%; height:100%; display:flex; align-items:center; justify-content:center; }}
.editorial-chart-panel img {{ display:block; width:100%; height:100%; max-width:100%; max-height:100%; object-fit:contain; }}
.editorial-chart-notes {{ min-width:0; min-height:0; overflow:hidden; }}
.visual-composition__content {{ min-width:0; min-height:0; overflow:hidden; }}
.visual-composition__content > .content {{ height:100%; }}
.visual-composition--wide {{ grid-template-columns:minmax(0,1fr) minmax(360px,.86fr); }}
* {{ box-sizing: border-box; }}
html, body {{ width: {main_video_width}px; height: {main_video_height}px; margin: 0; overflow: hidden; }}
body {{
  position: relative; width: {main_video_width}px; height: {main_video_height}px;
  color: #f8fafc; background: #1a2c47;
  font-family: 'Noto Sans CJK TC', sans-serif;
}}
.slide-stage {{
  position: relative; width: {main_design_width}px; height: {main_design_height}px;
  overflow: hidden; background: #1a2c47;
  transform: scale({main_output_scale}); transform-origin: top left;
}}
.slide-stage::before {{
  position: absolute; inset: -20%; content: ""; opacity: .46;
  background:
    radial-gradient(ellipse at 18% 22%, rgba(56,189,248,.18), transparent 34%),
    radial-gradient(ellipse at 82% 55%, rgba(167,139,250,.15), transparent 38%),
    linear-gradient(rgba(56,189,248,.045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(56,189,248,.045) 1px, transparent 1px);
  background-size: auto, auto, 48px 48px, 48px 48px;
  animation: gridFlow 18s linear infinite;
}}
@keyframes gridFlow {{
  from {{ transform: translate3d(0, 0, 0); }}
  to {{ transform: translate3d(48px, 24px, 0); }}
}}
/* 四組場景光色輪替，避免每頁都是相同的深藍網格背景。 */
.slide-stage.scene-1::before {{
  background:
    radial-gradient(ellipse at 12% 78%, rgba(244,63,94,.20), transparent 36%),
    radial-gradient(ellipse at 88% 18%, rgba(245,158,11,.17), transparent 38%),
    linear-gradient(rgba(251,191,36,.045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(251,191,36,.045) 1px, transparent 1px);
  background-size: auto, auto, 54px 54px, 54px 54px;
  animation: gridFlow 13s linear infinite;
}}
.slide-stage.scene-2::before {{
  background:
    radial-gradient(ellipse at 18% 18%, rgba(167,139,250,.22), transparent 36%),
    radial-gradient(ellipse at 82% 78%, rgba(52,211,153,.16), transparent 40%),
    linear-gradient(rgba(167,139,250,.045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(52,211,153,.045) 1px, transparent 1px);
  background-size: auto, auto, 44px 44px, 44px 44px;
  animation: gridFlow 21s linear infinite reverse;
}}
.slide-stage.scene-3::before {{
  background:
    radial-gradient(ellipse at 50% 8%, rgba(56,189,248,.22), transparent 38%),
    radial-gradient(ellipse at 50% 92%, rgba(244,114,182,.14), transparent 42%),
    linear-gradient(rgba(56,189,248,.045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(56,189,248,.045) 1px, transparent 1px);
  background-size: auto, auto, 62px 62px, 62px 62px;
  animation: gridFlow 16s linear infinite;
}}
.broll-bg {{
  /* Pixabay 影片全畫面作為持續播放的底片。 */
  position: absolute; inset: 0; z-index: 1; width: 100%; height: 100%;
  object-fit: cover; opacity: 1; background: #050914;
  animation: none;
}}
/* B-Roll stays as the continuous base; overlays never disappear into alternating full-screen slides. */
.slide-stage.has-broll .ticker,
.slide-stage.has-broll .frame,
.slide-stage.has-broll .metric-rail {{
  animation: none !important;
}}
.slide-stage.has-broll .ticker {{
  background: rgba(15, 23, 42, .42);
  backdrop-filter: blur(6px);
}}
.ticker {{
  position: absolute; inset: 0 0 auto; z-index: 2; height: 84px;
  display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
  align-items: center; padding: 0 26px;
  background: rgba(15, 23, 42, .92);
  border-bottom: 1px solid rgba(251, 191, 36, .72);
  box-shadow: 0 2px 14px rgba(251, 191, 36, .12);
  backdrop-filter: blur(12px);
}}
.ticker-item {{
  min-width: 0; display: flex; justify-content: center; align-items: baseline;
  gap: 8px; padding: 0 10px; white-space: nowrap; overflow: hidden;
}}
.ticker-item + .ticker-item {{ border-left: 1px solid rgba(148, 163, 184, .22); }}
.ticker-label {{ color: #cbd5e1; font-size: 18px; font-weight: 700; }}
.ticker-item strong {{ color: #f8fafc; font-size: 28px; font-weight: 800; font-variant-numeric: tabular-nums; }}
.ticker-item strong.positive {{ color: #4ade80; }}
.ticker-item strong.negative {{ color: #fb7185; }}
.ticker-item strong.neutral {{ color: #f8fafc; }}
.ticker-detail {{ font-size: 16px; overflow: hidden; text-overflow: ellipsis; }}
.ticker-detail.positive {{ color: #4ade80; }}
.ticker-detail.negative {{ color: #fb7185; }}
.ticker-detail.neutral {{ color: #cbd5e1; }}
.sr-only {{
  position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
  overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0;
}}
.frame {{
  position: absolute; left: 6%; right: 6%; top: 110px; bottom: 230px;
  z-index: 3;
  padding: 24px 36px; border: 2px solid rgba(251,191,36,.72);
  border-radius: 18px; background: rgba(11,17,32,.9);
  box-shadow: 0 0 36px rgba(56,189,248,.14), inset 0 0 36px rgba(251,191,36,.04);
  display: flex; flex-direction: column; overflow: hidden;
}}
.frame.layout-impact_quote {{
  border-color: rgba(245,158,11,.85);
  background:
    radial-gradient(circle at 50% 45%, rgba(245,158,11,.10), transparent 60%),
    radial-gradient(circle at 80% 20%, rgba(244,63,94,.08), transparent 45%),
    rgba(9,13,24,.94);
  box-shadow: 0 0 46px rgba(245,158,11,.18), inset 0 0 48px rgba(244,63,94,.08);
}}
h1 {{
  position: relative; flex: 0 0 auto; max-width: 100%; margin: 0 0 18px;
  color: #fff7d6; font-size: 42px; line-height: 1.18; font-weight: 800;
  text-shadow: 0 2px 0 #111827, 0 0 18px rgba(245, 158, 11, .45);
  animation: titleIn .8s cubic-bezier(.2,.8,.2,1) both;
}}
@keyframes titleIn {{
  from {{ opacity: 0; transform: translateX(-58px); }}
  to {{ opacity: 1; transform: translateX(0); }}
}}
.content {{
  min-height: 0; flex: 1 1 auto; display: grid;
  grid-template-columns: minmax(0, 1fr); align-items: stretch;
}}
ul {{ list-style: none; margin: 0; padding: 0; min-width: 0; }}
li {{
  position: relative; margin: 0 0 12px; padding-left: 24px;
  color: #e2e8f0; font-size: 29px; line-height: 1.38; overflow-wrap: anywhere;
  animation: fadeInUp calc(var(--pace) * 1.4) ease-out both;
}}
li::before {{
  position: absolute; top: .56em; left: 0; width: 9px; height: 9px;
  border-radius: 50%; background: var(--accent); content: "";
  box-shadow: 0 0 12px var(--accent);
}}
li:nth-child(1) {{ animation-delay: calc(var(--pace) * 0.35); }}
li:nth-child(2) {{ animation-delay: calc(var(--pace) * 1.0); }}
li:nth-child(3) {{ animation-delay: calc(var(--pace) * 1.65); }}
li:nth-child(4) {{ animation-delay: calc(var(--pace) * 2.3); }}
li:nth-child(5) {{ animation-delay: calc(var(--pace) * 2.95); }}
li:nth-child(n+6) {{ animation-delay: calc(var(--pace) * 3.6); }}
.frame.compact h1,
.frame.fit-compact h1,
.frame.fit-tight h1,
.frame.fit-min h1 {{ font-size: 38px; margin-bottom: 10px; }}
.frame.compact li {{ margin-bottom: 6px; padding-left: 20px; font-size: 30px; line-height: 1.24; }}
.frame.compact li::before {{ width: 7px; height: 7px; }}
.frame.fit-compact {{ padding: 16px 24px; }}
.frame.fit-tight {{ padding: 12px 16px; }}
.frame.fit-tight .versus-clash-layout {{ gap: 20px; }}
.frame.fit-tight .versus-panel {{ padding: 14px; }}
.frame.fit-tight .timeline-steps-layout {{ gap: 14px; }}
.frame.fit-tight .timeline-card {{ padding: 14px; }}
.frame.fit-min {{ padding: 8px 12px; }}
.frame.fit-min h1 {{ margin-bottom: 6px; font-size: 34px; }}
.frame.fit-min li {{ margin-bottom: 3px; font-size: 27px; line-height: 1.15; }}
/* Long quote cards progressively reclaim padding before reducing type size. */
.frame.fit-compact .impact-quote-box {{ padding: 24px 32px; }}
.frame.fit-tight .impact-quote-box {{ padding: 16px 24px; }}
.frame.fit-min .impact-quote-box {{ padding: 10px 16px; }}
.frame.fit-ultra {{ padding: 4px 8px; }}
.frame.fit-ultra h1 {{ margin-bottom: 4px; font-size: 30px; }}
.frame.fit-ultra .content {{ gap: 8px; }}
.frame.fit-ultra li {{ margin-bottom: 2px; line-height: 1.08; }}
.frame.fit-ultra .impact-quote-box {{ padding: 6px 10px; }}
.frame.fit-ultra .versus-panel,
.frame.fit-ultra .timeline-card,
.frame.fit-ultra .metric-card,
.frame.fit-ultra .process-flow-node {{ padding: 8px; }}
.frame.fit-tight .impact-quote-layout {{ padding: 6px 12px; }}
.frame.fit-min .impact-quote-layout {{ padding: 2px 8px; }}
@keyframes fadeInUp {{
  from {{ opacity: 0; transform: translateY(24px); }}
  to {{ opacity: 1; transform: translateY(0); }}
}}
.hl {{ position: relative; z-index: 0; color: #fff7cc; white-space: nowrap; animation: levelPulse calc(var(--pace) * 2) ease-in-out 2; }}
.hl::after {{
  position: absolute; left: 0; bottom: -.08em; z-index: -1; width: 100%; height: .34em;
  background: linear-gradient(90deg, rgba(251,191,36,.82), rgba(251,191,36,.18));
  content: ""; transform: scaleX(0); transform-origin: left center;
  animation: highlightIn .65s ease-out .45s forwards;
}}
@keyframes highlightIn {{ to {{ transform: scaleX(1); }} }}

/* ── 版型一：impact_quote（巨幅新聞頭條金句幕） ── */
.impact-quote-layout {{
  display: flex; align-items: center; justify-content: center;
  padding: 10px 24px;
}}
.impact-quote-box {{
  position: relative; width: 100%; max-width: 1520px;
  padding: 34px 48px; border-radius: 20px; text-align: center;
  border: 1px solid rgba(251, 191, 36, .42);
  background: linear-gradient(160deg, rgba(15, 23, 42, .85), rgba(10, 15, 28, .92));
  box-shadow: 0 0 40px rgba(251, 191, 36, .12), inset 0 0 28px rgba(244, 63, 94, .06);
  animation: heroPop calc(var(--pace) * 1.8) cubic-bezier(.16,1,.3,1) both;
}}
.impact-quote-box::before, .impact-quote-box::after {{
  content: ""; position: absolute; width: 32px; height: 32px;
  border-color: #fbbf24; border-style: solid; opacity: .85;
}}
.impact-quote-box::before {{ top: -2px; left: -2px; border-width: 4px 0 0 4px; border-radius: 12px 0 0 0; }}
.impact-quote-box::after {{ bottom: -2px; right: -2px; border-width: 0 4px 4px 0; border-radius: 0 0 12px 0; }}
.impact-tag {{
  display: inline-block; margin-bottom: 16px; padding: 6px 18px;
  border-radius: 999px; font-size: 16px; font-weight: 800; letter-spacing: 2px;
  color: #fde68a; background: rgba(245, 158, 11, .16);
  border: 1px solid rgba(251, 191, 36, .45);
}}
.impact-quote-text {{
  margin: 0; color: #ffffff; font-size: clamp(38px, 3vw, 48px); font-weight: 900; line-height: 1.3;
  text-shadow: 0 4px 24px rgba(251, 191, 36, .35), 0 0 42px rgba(244, 63, 94, .22);
  animation: quoteGlow 4s ease-in-out infinite;
}}
@keyframes quoteGlow {{
  0%, 100% {{ text-shadow: 0 4px 20px rgba(251, 191, 36, .28), 0 0 32px rgba(244, 63, 94, .18); }}
  50% {{ text-shadow: 0 4px 32px rgba(251, 191, 36, .52), 0 0 48px rgba(244, 63, 94, .34); }}
}}
.impact-divider {{
  width: 140px; height: 4px; margin: 22px auto 18px; border-radius: 99px;
  background: linear-gradient(90deg, #f43f5e, #fbbf24, #38bdf8);
}}
.impact-sub {{
  margin: 6px auto 0; max-width: 88%; color: #cbd5e1;
  font-size: 27px; font-weight: 600; line-height: 1.42;
  animation: fadeInUp calc(var(--pace) * 1.6) ease-out calc(var(--pace) * 0.7) both;
}}

/* ── 版型二：versus_clash（多空硬核對決 VS 分割幕） ── */
.versus-clash-layout {{
  position: relative; grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 34px; align-items: stretch;
}}
.versus-panel {{
  min-width: 0; padding: 26px 28px; border-radius: 18px; border: 2px solid;
  display: flex; flex-direction: column; overflow: hidden;
}}
.versus-panel.bear {{
  border-color: rgba(244, 63, 94, .82);
  background: linear-gradient(150deg, rgba(69, 10, 26, .84), rgba(15, 23, 42, .92));
  box-shadow: 0 0 30px rgba(244, 63, 94, .18), inset 0 0 24px rgba(244, 63, 94, .08);
  animation: compareLeft calc(var(--pace) * 1.6) cubic-bezier(.2,.8,.2,1) .15s both;
}}
.versus-panel.bull {{
  border-color: rgba(52, 211, 153, .82);
  background: linear-gradient(150deg, rgba(6, 78, 59, .76), rgba(15, 23, 42, .92));
  box-shadow: 0 0 30px rgba(52, 211, 153, .18), inset 0 0 24px rgba(52, 211, 153, .08);
  animation: compareRight calc(var(--pace) * 1.6) cubic-bezier(.2,.8,.2,1) .45s both;
}}
.versus-badge {{
  display: inline-block; align-self: flex-start; margin-bottom: 18px; padding: 7px 18px;
  border-radius: 999px; font-size: 21px; font-weight: 800; letter-spacing: 1px;
}}
.bear-badge {{ color: #fecdd3; background: rgba(244, 63, 94, .24); border: 1px solid rgba(244, 63, 94, .65); }}
.bull-badge {{ color: #a7f3d0; background: rgba(16, 185, 129, .24); border: 1px solid rgba(52, 211, 153, .65); }}
.versus-body {{ flex: 1 1 auto; display: flex; align-items: center; }}
.versus-panel li {{ margin: 0; padding-left: 22px; font-size: 27px; line-height: 1.48; color: #f1f5f9; }}
.versus-panel.bear li::before {{ background: #fb7185; box-shadow: 0 0 12px #fb7185; }}
.versus-panel.bull li::before {{ background: #34d399; box-shadow: 0 0 12px #34d399; }}
.vs-emblem {{
  position: absolute; left: 50%; top: 50%; z-index: 8;
  width: 78px; height: 78px; transform: translate(-50%, -50%);
  border-radius: 50%; display: flex; align-items: center; justify-content: center;
  background: radial-gradient(circle, #fde047, #f59e0b 65%, #ea580c);
  color: #090d16; font-size: 32px; font-weight: 900; font-style: italic;
  box-shadow: 0 0 28px rgba(251, 191, 36, .85), 0 0 0 8px rgba(9, 13, 22, .94);
  animation: vsPulse 2.4s ease-in-out infinite;
}}
@keyframes vsPulse {{
  0%, 100% {{ transform: translate(-50%, -50%) scale(1); box-shadow: 0 0 24px rgba(251, 191, 36, .75), 0 0 0 8px rgba(9, 13, 22, .94); }}
  50% {{ transform: translate(-50%, -50%) scale(1.08); box-shadow: 0 0 40px rgba(251, 191, 36, 1), 0 0 0 8px rgba(9, 13, 22, .94); }}
}}
@keyframes compareLeft {{ from {{ opacity: 0; transform: translateX(-36px); }} to {{ opacity: 1; transform: translateX(0); }} }}
@keyframes compareRight {{ from {{ opacity: 0; transform: translateX(36px); }} to {{ opacity: 1; transform: translateX(0); }} }}

/* ── 版型三：chart_spotlight（全屏數據圖表焦點幕 72% / 28%） ── */
.chart-spotlight-layout {{
  grid-template-columns: minmax(0, 72fr) minmax(0, 28fr);
  gap: 24px; align-items: stretch;
}}
.spotlight-visual {{
  min-width: 0; height: 100%; display: flex; align-items: center; justify-content: center;
  padding: 12px; border-radius: 16px;
  border: 1px solid rgba(56, 189, 248, .35);
  background: rgba(8, 13, 24, .78);
  animation: chartIn .8s cubic-bezier(.2,.8,.2,1) .25s both;
}}
.spotlight-visual .visual {{ max-height: 550px; height: 100%; }}
.spotlight-visual .chart img {{ max-height: 520px; width: 100%; height: 100%; object-fit: contain; }}
.spotlight-card {{
  min-width: 0; padding: 20px 22px; border-radius: 16px;
  border: 1px solid rgba(251, 191, 36, .52);
  background: linear-gradient(170deg, rgba(15, 23, 42, .92), rgba(9, 14, 26, .95));
  box-shadow: 0 0 26px rgba(251, 191, 36, .12);
  display: flex; flex-direction: column; justify-content: center; gap: 14px;
}}
.spotlight-badge {{
  display: inline-flex; align-items: center; gap: 8px; align-self: flex-start;
  padding: 6px 14px; border-radius: 999px; font-size: 16px; font-weight: 800;
  color: #fde68a; background: rgba(245, 158, 11, .18);
  border: 1px solid rgba(251, 191, 36, .55);
  box-shadow: 0 0 16px rgba(245, 158, 11, .28);
}}
.pulse-dot {{
  width: 9px; height: 9px; border-radius: 50%; background: #fbbf24;
  box-shadow: 0 0 10px #fbbf24; animation: dotPulse 1.5s ease-in-out infinite;
}}
@keyframes dotPulse {{
  0%, 100% {{ opacity: 1; transform: scale(1); }}
  50% {{ opacity: .45; transform: scale(1.35); }}
}}
.spotlight-card ul {{ display: grid; grid-template-columns: 1fr; gap: 10px; }}
.spotlight-card li {{ margin: 0; padding-left: 18px; font-size: 21px; line-height: 1.4; }}
.spotlight-card li::before {{ top: .52em; width: 7px; height: 7px; }}
.spotlight-card li.chart-caption {{
  margin-top: 4px; padding: 10px 12px; border: 1px solid rgba(251,191,36,.42);
  border-radius: 10px; color: #fde68a; background: rgba(120,83,9,.18);
  font-size: 16px; line-height: 1.35;
}}
.spotlight-card li.chart-caption::before {{ display: none; }}

/* ── 版型四：timeline_steps（因果推演／24小時驗證劇本幕） ── */
.timeline-steps-layout {{
  display: flex; align-items: stretch; justify-content: space-between; gap: 16px;
  padding: 10px 4px;
}}
.timeline-card {{
  flex: 1 1 0; min-width: 0; padding: 24px 22px; border-radius: 18px;
  border: 2px solid; background: rgba(11, 18, 34, .88);
  display: flex; flex-direction: column; gap: 16px;
  animation: heroPop calc(var(--pace) * 1.5) cubic-bezier(.16,1,.3,1) both;
  animation-delay: calc(var(--step-idx) * var(--pace) * 0.9);
}}
.timeline-card.step-bull {{ border-color: rgba(52, 211, 153, .75); box-shadow: 0 0 24px rgba(52, 211, 153, .14); }}
.timeline-card.step-neutral {{ border-color: rgba(251, 191, 36, .75); box-shadow: 0 0 24px rgba(251, 191, 36, .14); }}
.timeline-card.step-bear {{ border-color: rgba(244, 63, 94, .75); box-shadow: 0 0 24px rgba(244, 63, 94, .14); }}
.step-pill {{
  display: inline-block; align-self: flex-start; padding: 7px 16px;
  border-radius: 999px; font-size: 19px; font-weight: 800;
}}
.step-bull .step-pill {{ color: #a7f3d0; background: rgba(16, 185, 129, .24); border: 1px solid rgba(52, 211, 153, .65); }}
.step-neutral .step-pill {{ color: #fde68a; background: rgba(245, 158, 11, .24); border: 1px solid rgba(251, 191, 36, .65); }}
.step-bear .step-pill {{ color: #fecdd3; background: rgba(244, 63, 94, .24); border: 1px solid rgba(244, 63, 94, .65); }}
.step-text {{
  margin: 0; color: #f1f5f9; font-size: 24px; font-weight: 600; line-height: 1.48;
  overflow-wrap: anywhere;
}}
.timeline-arrow {{
  flex: 0 0 auto; align-self: center; font-size: 32px; font-weight: 900;
  color: #fbbf24; text-shadow: 0 0 14px rgba(251, 191, 36, .65);
  animation: fadeInUp calc(var(--pace) * 1.2) ease both;
}}

.visual {{
  position: relative; width: 100%; min-width: 0; height: 100%;
  display: flex; align-items: center; justify-content: center;
  animation: chartIn .9s cubic-bezier(.2,.8,.2,1) .45s both, breathe 5s ease-in-out 1.4s infinite;
}}
.chart img {{
  display: block; width: 100%; height: 100%; object-fit: contain;
  animation: revealRight calc(var(--pace) * 5) ease-out both;
}}
@keyframes revealRight {{
  from {{ clip-path: inset(0 100% 0 0); }}
  to {{ clip-path: inset(0 0 0 0); }}
}}
.metric-rail {{
  position: absolute; left: 290px; right: 290px; bottom: 225px; z-index: 6;
  overflow: visible;
}}
.disclaimer-line {{
  margin: 0 0 4px; text-align: center; color: #94a3b8;
  font-size: 13px; line-height: 1.2; font-weight: 600;
}}
.insight-dock {{
  display: grid; grid-template-columns: 1.15fr 1fr 1.15fr 1.2fr; gap: 12px;
}}
.insight-dock article {{
  border: 1px solid rgba(245, 158, 11, .45); border-radius: 12px; padding: 8px 12px;
  background: rgba(8, 12, 22, .78); animation: fadeInUp calc(var(--pace) * 2) ease both;
}}
.insight-dock article:nth-child(2) {{ animation-delay: calc(var(--pace)); }}
.insight-dock article:nth-child(3) {{ animation-delay: calc(var(--pace) * 2); }}
.insight-dock article:nth-child(4) {{ animation-delay: calc(var(--pace) * 3); }}
.insight-dock small {{ display: block; color: #94a3b8; font-size: 12px; margin-bottom: 2px; }}
.insight-dock strong {{ display: block; color: #f59e0b; font-size: 21px; line-height: 1.2; }}
.insight-dock strong.pulse {{ animation: levelPulse 1.6s ease-in-out infinite; }}
.insight-dock em {{ display: block; margin-top: 2px; color: #e2e8f0; font-style: normal; font-size: 13px; }}
.mvrv-bar {{ height: 12px; margin-top: 8px; border-radius: 99px; background: #1e293b; overflow: hidden; }}
.mvrv-bar i {{
  display: block; height: 100%; width: 0;
  background: linear-gradient(90deg, #34d399, #f59e0b, #f87171);
  animation: barGrow 1.5s ease forwards;
}}
@keyframes barGrow {{ to {{ width: var(--mvrv-pct); }} }}
@keyframes levelPulse {{
  50% {{ text-shadow: 0 0 14px rgba(245, 158, 11, .95); }}
}}
@keyframes chartIn {{
  from {{ opacity: 0; transform: scale(.88); }}
  to {{ opacity: 1; transform: scale(1); }}
}}
@keyframes breathe {{ 0%, 100% {{ filter: drop-shadow(0 0 8px rgba(56,189,248,.16)); }} 50% {{ filter: drop-shadow(0 0 18px rgba(56,189,248,.34)); }} }}
.gauge {{ flex-direction: column; gap: 22px; }}
.gauge-title {{ color: #cbd5e1; font-size: 30px; font-weight: 700; }}
.gauge-track {{ width: 90%; height: 28px; display: flex; overflow: hidden; border-radius: 16px; }}
.gauge-track span {{ flex: 1; }}
.fear {{ background: #ef4444; }} .caution {{ background: #f97316; }}
.neutral {{ background: #eab308; }} .greed {{ background: #84cc16; }}
.extreme-greed {{ background: #22c55e; }}
.gauge-marker {{ position: absolute; top: 43%; width: 5px; height: 42px; background: white; box-shadow: 0 0 12px white; }}
.gauge-value {{ color: #fbbf24; font-size: 64px; font-weight: 800; }}
.gauge-value small {{ color: #94a3b8; font-size: 24px; font-weight: 700; }}
@keyframes heroPop {{ from {{ opacity: 0; transform: scale(.88) translateY(18px); }} to {{ opacity: 1; transform: scale(1) translateY(0); }} }}

/* ── Progressive Kinetic Focus：卡片保留各版型自己的進場動畫，
   語音講到哪張就加上金色發光邊框高亮，絕不隱形。 ── */
.reveal-node {{
  opacity: 1 !important; visibility: visible !important;
  transform: translateY(0) scale(1);
  transition:
    transform 0.35s cubic-bezier(0.22, 1, 0.36, 1),
    box-shadow 0.35s ease, border-color 0.35s ease,
    background 0.35s ease, filter 0.35s ease, color 0.35s ease;
}}
.reveal-node.is-hidden {{ opacity: 0.05 !important; visibility: visible !important; transform: translateY(0) scale(1); }}
.reveal-node.is-active {{
  opacity: 1 !important; visibility: visible !important; transform: translateY(0) scale(1.02);
  border-color: rgba(251, 191, 36, .9) !important;
  box-shadow: 0 0 24px rgba(251, 191, 36, .35), 0 0 0 1px rgba(251, 191, 36, .55) inset;
  animation: activeNodePulse 2.8s ease-in-out infinite !important;
}}
@keyframes activeNodePulse {{
  0%, 100% {{ filter: drop-shadow(0 0 0 rgba(251,191,36,0)); }}
  50% {{ filter: drop-shadow(0 0 10px rgba(251,191,36,.34)); }}
}}
.timeline-card.is-active {{
  animation: timelineFocus 2.8s ease-in-out infinite !important;
}}
@keyframes timelineFocus {{
  0%, 100% {{ box-shadow: 0 0 18px rgba(251,191,36,.12); }}
  50% {{ box-shadow: 0 0 34px rgba(251,191,36,.36); }}
}}
.reveal-node.is-active,
.reveal-node.is-active .step-text,
.reveal-node.is-active li,
.reveal-node.is-active strong {{ color: #FBBF24 !important; }}
.reveal-node.is-dimmed {{
  opacity: 0.55 !important; visibility: visible !important; transform: translateY(0) scale(1);
  border-color: rgba(148, 163, 184, .32) !important;
  box-shadow: none !important; filter: saturate(0.85);
}}
/* ── Episode-level visual systems: distinct composition per show format ── */
.slide-stage.style-debate .ticker {{ background: linear-gradient(90deg, rgba(127,29,29,.96), rgba(15,23,42,.96) 48%, rgba(8,47,73,.96)); border-bottom: 3px solid #fb7185; }}
.slide-stage.style-debate .frame {{ left: 70px; right: 70px; top: 118px; bottom: 330px; border: 3px solid rgba(251,113,133,.72); border-radius: 8px; background: linear-gradient(135deg, rgba(39,12,25,.94), rgba(8,24,42,.94)); }}
.slide-stage.style-debate .versus-clash-layout {{ gap: 30px; }}
.slide-stage.style-debate .versus-panel {{ border-radius: 8px; }}

.slide-stage.style-archive::before {{ background: radial-gradient(ellipse at 15% 20%, rgba(180,133,75,.24), transparent 38%), radial-gradient(ellipse at 85% 82%, rgba(120,82,45,.18), transparent 40%), linear-gradient(rgba(180,133,75,.055) 1px, transparent 1px), linear-gradient(90deg, rgba(180,133,75,.055) 1px, transparent 1px); background-size: auto, auto, 58px 58px, 58px 58px; }}
.slide-stage.style-archive .ticker {{ height: 68px; background: rgba(38,29,21,.96); border-bottom: 2px solid #c49a62; }}
.slide-stage.style-archive .frame {{ left: 105px; right: 105px; top: 95px; bottom: 325px; border: 1px solid rgba(196,154,98,.8); border-radius: 3px; background: rgba(25,22,19,.94); box-shadow: 12px 12px 0 rgba(90,65,39,.22); }}
.slide-stage.style-archive h1 {{ color: #f4dfb8; font-family: Georgia, "Noto Sans CJK TC", serif; }}
.slide-stage.style-archive .insight-dock article {{ border-color: rgba(196,154,98,.55); border-radius: 3px; background: rgba(38,29,21,.9); }}

.slide-stage.style-editorial .ticker {{ height: 70px; background: rgba(8,19,35,.97); border-bottom: 4px solid #38bdf8; }}
.slide-stage.style-editorial .frame {{ left: 92px; right: 92px; top: 108px; bottom: 330px; border: 0; border-left: 10px solid #38bdf8; border-radius: 0 18px 18px 0; background: linear-gradient(105deg, rgba(8,19,35,.97), rgba(13,28,48,.88)); box-shadow: 18px 0 42px rgba(56,189,248,.10); }}
.slide-stage.style-editorial h1 {{ color: #e0f2fe; text-shadow: none; }}

.slide-stage.style-psychology::before {{ background: radial-gradient(ellipse at 10% 80%, rgba(244,63,94,.25), transparent 40%), radial-gradient(ellipse at 90% 15%, rgba(168,85,247,.22), transparent 40%), linear-gradient(rgba(244,63,94,.035) 1px, transparent 1px), linear-gradient(90deg, rgba(168,85,247,.035) 1px, transparent 1px); background-size: auto, auto, 42px 42px, 42px 42px; }}
.slide-stage.style-psychology .ticker {{ background: rgba(35,13,35,.96); border-bottom: 2px solid #e879f9; }}
.slide-stage.style-psychology .frame {{ left: 45px; right: 45px; top: 122px; bottom: 350px; border: 2px solid rgba(232,121,249,.65); border-radius: 30px 8px 30px 8px; background: rgba(27,13,35,.88); }}
.slide-stage.style-psychology .impact-quote-box {{ border-radius: 28px 8px 28px 8px; }}

.slide-stage.style-investigation .ticker {{ height: 62px; background: rgba(24,29,39,.98); border-bottom: 3px solid #f59e0b; }}
.slide-stage.style-investigation .frame {{ left: 135px; right: 135px; top: 92px; bottom: 318px; border: 1px solid rgba(245,158,11,.8); border-radius: 2px; background: rgba(14,19,28,.96); }}
.slide-stage.style-investigation h1::before {{ content: none !important; display:none !important; }}
.slide-stage.style-investigation .metric-rail {{ left: 210px; right: 210px; }}

.slide-stage.style-terminal::before {{ background: radial-gradient(ellipse at 50% 50%, rgba(16,185,129,.12), transparent 60%), linear-gradient(rgba(16,185,129,.07) 1px, transparent 1px), linear-gradient(90deg, rgba(16,185,129,.07) 1px, transparent 1px); background-size: auto, 32px 32px, 32px 32px; }}
.slide-stage.style-terminal .ticker {{ background: rgba(2,24,22,.97); border-bottom: 2px solid #10b981; }}
.slide-stage.style-terminal .frame {{ left: 34px; right: 34px; top: 108px; bottom: 345px; border: 1px solid rgba(16,185,129,.62); border-radius: 4px; background: rgba(2,18,17,.91); }}
.slide-stage.style-terminal h1 {{ color: #a7f3d0; text-shadow: 0 0 18px rgba(16,185,129,.25); }}
.slide-stage.style-terminal .insight-dock article {{ border-color: rgba(16,185,129,.5); border-radius: 4px; background: rgba(2,24,22,.94); }}

.slide-stage.style-scenario .ticker {{ height: 92px; grid-template-columns: repeat(2, minmax(0, 1fr)); background: linear-gradient(90deg, rgba(23,37,84,.98), rgba(49,46,129,.94)); border-bottom: 3px solid #818cf8; }}
.slide-stage.style-scenario .ticker-item {{ justify-content: flex-start; padding-left: 28px; }}
.slide-stage.style-scenario .frame {{ left: 76px; right: 76px; top: 132px; bottom: 342px; border: 2px solid rgba(129,140,248,.72); border-radius: 26px; background: linear-gradient(145deg, rgba(15,23,58,.95), rgba(24,24,62,.91)); }}
.slide-stage.style-scenario .timeline-steps-layout {{ gap: 26px; }}

.slide-stage.style-data .ticker {{ height: 76px; background: rgba(7,25,39,.97); border-bottom: 3px solid #22d3ee; }}
.slide-stage.style-data .frame {{ left: 55px; right: 55px; top: 112px; bottom: 336px; border: 2px solid rgba(34,211,238,.58); border-radius: 14px; background: rgba(5,21,34,.92); }}
.slide-stage.style-data .chart-spotlight-layout {{ grid-template-columns: minmax(0, 68fr) minmax(0, 32fr); }}
.slide-stage.style-data .insight-dock article {{ border-color: rgba(34,211,238,.52); background: rgba(5,21,34,.92); }}

/* 主片採影片底層＋口播資訊浮層；Pixabay 不再與簡報輪播或被整塊深色面板蓋住。 */
 .broll-bg {{
   opacity: 1 !important;
   animation: none !important;
 }}
 .slide-stage.has-broll .ticker,
 .slide-stage.has-broll .frame,
 .slide-stage.has-broll .metric-rail,
 .slide-stage:not(.has-broll) .ticker,
 .slide-stage:not(.has-broll) .frame,
 .slide-stage:not(.has-broll) .metric-rail {{
   animation: dataOverlayLifetime var(--slide-duration, 12s) linear both !important;
   will-change: opacity;
 }}
 @keyframes dataOverlayLifetime {{
   0% {{ opacity: 0; }}
   1.5%, 98% {{ opacity: 1; }}
   100% {{ opacity: 0; }}
 }}
 /* 不顯示固定行情跑馬燈與底部儀表，避免與當前口播資訊競爭。 */
 .ticker,
 .metric-rail {{ display: none !important; }}
 .slide-stage .frame {{
   left: 48px !important;
   right: 48px !important;
   bottom: 190px !important;
 }}
 /* 關鍵修正：原本 frame 的 90% 不透明底色會把整片 Pixabay 蓋掉。 */
 /* 強制覆寫各主題版型自己的高不透明底色，避免主題 CSS 再次蓋住底片。 */
 .slide-stage.has-broll .ticker {{
   background: rgba(15, 23, 42, .40) !important;
   backdrop-filter: blur(5px);
 }}
 .slide-stage.has-broll .insight-dock article,
 .slide-stage.has-broll .metric-card,
 .slide-stage.has-broll .chart-card,
 .slide-stage.has-broll .chart-panel {{
   background: rgba(7, 13, 26, .48) !important;
 }}
 .slide-stage.has-broll .frame {{
   background: rgba(7, 13, 26, .22) !important;
   border-color: rgba(251, 191, 36, .68);
   box-shadow: 0 0 24px rgba(56,189,248,.10);
   backdrop-filter: blur(3px);
 }}
 .slide-stage.has-broll .frame.layout-impact_quote {{
   background: rgba(7, 13, 26, .18) !important;
 }}
 /* 各種版型的內層卡片也改成半透明，避免近乎不透光的底色遮蔽影片。 */
 .slide-stage.has-broll .impact-quote-box {{
   background: linear-gradient(160deg, rgba(15,23,42,.54), rgba(10,15,28,.60));
 }}
 .slide-stage.has-broll .versus-panel.bear {{
   background: linear-gradient(150deg, rgba(69,10,26,.52), rgba(15,23,42,.58));
 }}
 .slide-stage.has-broll .versus-panel.bull {{
   background: linear-gradient(150deg, rgba(6,78,59,.48), rgba(15,23,42,.58));
 }}
 .slide-stage.has-broll .spotlight-visual {{
   background: rgba(8,13,24,.38);
 }}
 .slide-stage.has-broll .spotlight-card {{
   background: linear-gradient(170deg, rgba(15,23,42,.58), rgba(9,14,26,.64));
 }}
 .slide-stage.has-broll .timeline-card {{
   background: rgba(11,18,34,.52);
 }}
 /* 圖表本身保留清晰度；只降低包覆圖表的底板遮蔽程度。 */
 /* 每一項資料只在對應口播段落高亮，播報完即退場，不把舊數據堆滿畫面。 */
.reveal-node.is-hidden,
.reveal-node.is-dimmed {{
  opacity: 0 !important;
  visibility: hidden !important;
  box-shadow: none !important;
}}


/* 取消舊式簡報大框與固定欄位；影片是主體，文字才是短暫浮層。 */
.slide-stage .ticker,.slide-stage .metric-rail,.slide-stage .topline,
.slide-stage .page-footer,.slide-stage .impact-tag,.slide-stage .spotlight-badge,
.slide-stage .versus-badge,.slide-stage .step-pill,.slide-stage .insight-index,
.slide-stage .chart-placeholder {{ display:none !important; }}
.slide-stage .frame {{
  left: 6% !important; right: 6% !important; top: 16% !important; bottom: auto !important;
  width: 88% !important; height: auto !important; max-height: 72% !important;
  min-height: 0 !important; padding: 0 !important; overflow: visible !important;
  border: 0 !important; border-radius: 0 !important; background: transparent !important;
  box-shadow: none !important; backdrop-filter: none !important;
}}
.slide-stage .frame.layout-impact_quote {{ border:0 !important; background:transparent !important; box-shadow:none !important; }}
.slide-stage .frame h1 {{
  display:inline-block; max-width:100%; margin:0 0 20px !important; padding:0 !important;
  border:0 !important; background:transparent !important; box-shadow:none !important;
  animation: none !important; opacity: 1 !important; transform: none !important;
}}
.slide-stage .content {{ display:flex !important; flex-direction:column !important;
  gap:20px !important; min-height:0 !important; height:auto !important;
  padding:0 !important; margin:0 !important; background:transparent !important; }}
.slide-stage .impact-quote-box,.slide-stage .versus-panel,.slide-stage .spotlight-card,
.slide-stage .spotlight-visual,.slide-stage .timeline-card,.slide-stage .panel {{
  border:0 !important; border-radius:0 !important; padding:0 !important;
  background:transparent !important; box-shadow:none !important; backdrop-filter:none !important;
}}
.slide-stage .impact-quote-box::before,.slide-stage .impact-quote-box::after,
.slide-stage .impact-divider,.slide-stage .vs-emblem,.slide-stage .timeline-arrow {{ display:none !important; }}
.slide-stage .reveal-node {{ border:0 !important; border-radius:0 !important;
  background:transparent !important; box-shadow:none !important; padding:0 !important; }}
.slide-stage .reveal-node.is-hidden,.slide-stage .reveal-node.is-dimmed {{
  opacity:0 !important; visibility:hidden !important; box-shadow:none !important;
}}
.slide-stage .reveal-node.is-active {{
  opacity:1 !important; visibility:visible !important; transform:none !important;
  border:0 !important; background:transparent !important; box-shadow:none !important;
  animation:none !important; color:#fff !important;
}}
.slide-stage .reveal-node.is-active .step-text,
.slide-stage .reveal-node.is-active li,
.slide-stage .reveal-node.is-active strong {{ color:#fff !important; }}
.slide-stage .insight-dock,.slide-stage .disclaimer-line {{ display:none !important; }}
.slide-stage .chart-row {{ margin:10px 0 !important; }}
.slide-stage .chart-track {{ background:rgba(255,255,255,.14) !important; }}

/* 《幣看深潛》新版視覺：保留底層影片，只讓當下資訊以無框文字彈出。 */
.slide-stage .ticker,
.slide-stage .metric-rail,
.slide-stage .disclaimer-line,
.slide-stage .insight-dock,
.slide-stage .impact-tag,
.slide-stage .spotlight-badge,
.slide-stage .versus-badge,
.slide-stage .step-pill,
.slide-stage .vs-emblem,
.slide-stage .timeline-arrow {{ display:none !important; }}
.slide-stage .frame {{
  position:absolute !important; left:6% !important; right:6% !important;
  top:13% !important; bottom:auto !important; width:auto !important; height:auto !important;
  max-height:74% !important; padding:0 !important; overflow:visible !important;
  border:0 !important; border-radius:0 !important; background:transparent !important;
  box-shadow:none !important; transform:none !important;
}}
.slide-stage .frame h1 {{
  margin:0 0 22px !important; padding:0 !important; border:0 !important;
  background:transparent !important; box-shadow:none !important;
  font-size:clamp(24px,2.8vw,46px) !important; line-height:1.18 !important;
  text-shadow:0 3px 18px rgba(0,0,0,.82) !important;
  animation:none !important; opacity:1 !important; transform:none !important;
}}
.slide-stage .content {{
  position:relative !important; inset:auto !important; width:100% !important;
  height:auto !important; max-height:62vh !important; min-height:0 !important;
  padding:0 !important; margin:0 !important; overflow:visible !important;
  display:flex !important; flex-direction:column !important; gap:18px !important;
  background:transparent !important;
}}
.slide-stage .impact-quote-box,
.slide-stage .versus-panel,
.slide-stage .spotlight-card,
.slide-stage .spotlight-visual,
.slide-stage .timeline-card,
.slide-stage .visual,
.slide-stage .chart,
.slide-stage .gauge {{
  border:0 !important; border-radius:0 !important; padding:0 !important;
  background:transparent !important; box-shadow:none !important; backdrop-filter:none !important;
}}
.slide-stage .reveal-node.is-hidden,
.slide-stage .reveal-node.is-dimmed {{
  opacity:0 !important; visibility:hidden !important; transform:translateY(10px) !important;
}}
.slide-stage .reveal-node.is-active {{
  opacity:1 !important; visibility:visible !important; transform:translateY(0) !important;
  border:0 !important; background:transparent !important; box-shadow:none !important;
  animation:none !important; opacity:1 !important; transform:none !important; color:#fff !important;
}}
.slide-stage .reveal-node.is-active .step-text,
.slide-stage .reveal-node.is-active li,
.slide-stage .reveal-node.is-active strong {{ color:#fff !important; }}
.slide-stage .reveal-node {{ transition:opacity .28s ease, transform .28s ease !important; }}
.slide-stage .impact-quote-text,
.slide-stage .impact-sub,
.slide-stage .step-text,
.slide-stage .versus-body,
.slide-stage .versus-body li,
.slide-stage .spotlight-card li {{
  color:#fff !important; text-shadow:0 3px 18px rgba(0,0,0,.9) !important;
}}
/* 高可讀度資訊浮層：放大文字、增加色彩層次，但保留 B-roll 作為主畫面。 */
.slide-stage .frame h1 {{
  display: inline-block !important;
  max-width: 100% !important;
  padding: 18px 26px 18px 30px !important;
  margin: 0 0 26px !important;
  border-left: 9px solid #fbbf24 !important;
  border-radius: 0 18px 18px 0 !important;
  background: linear-gradient(100deg, rgba(8, 15, 30, .88), rgba(8, 15, 30, .28) 82%, transparent) !important;
  box-shadow: 0 12px 34px rgba(0,0,0,.22) !important;
  color: #fff !important;
  font-size: clamp(44px, 3.6vw, 66px) !important;
  font-weight: 900 !important;
  line-height: 1.14 !important;
  letter-spacing: .01em !important;
  text-shadow: 0 3px 20px rgba(0,0,0,.95), 0 0 22px rgba(56,189,248,.24) !important;
}}
.slide-stage .content {{ gap: 24px !important; }}
.slide-stage .impact-quote-text,
.slide-stage .impact-sub,
.slide-stage .step-text,
.slide-stage .versus-body,
.slide-stage .spotlight-card li {{
  color: #fff !important;
  font-size: clamp(32px, 2.65vw, 48px) !important;
  font-weight: 800 !important;
  line-height: 1.38 !important;
  letter-spacing: .015em !important;
  text-shadow: 0 3px 18px rgba(0,0,0,.98), 0 1px 3px rgba(0,0,0,.9) !important;
}}
.slide-stage .reveal-node.is-active {{
  padding: 18px 26px !important;
  border: 1px solid rgba(125,211,252,.58) !important;
  border-left: 8px solid #38bdf8 !important;
  border-radius: 16px !important;
  background: linear-gradient(110deg, rgba(7,18,38,.90), rgba(15,23,42,.70)) !important;
  box-shadow: 0 12px 34px rgba(0,0,0,.34), 0 0 24px rgba(56,189,248,.12) !important;
  backdrop-filter: blur(8px) !important;
}}
.slide-stage .impact-quote-text.reveal-node.is-active {{
  border-left-color: #fbbf24 !important;
  border-color: rgba(251,191,36,.62) !important;
  background: linear-gradient(110deg, rgba(69,39,8,.88), rgba(15,23,42,.74)) !important;
}}
.slide-stage .impact-sub.reveal-node.is-active {{
  border-left-color: #a78bfa !important;
  border-color: rgba(167,139,250,.55) !important;
  background: linear-gradient(110deg, rgba(46,28,82,.86), rgba(15,23,42,.72)) !important;
}}
.slide-stage .versus-panel.bear .reveal-node.is-active {{
  border-left-color: #fb7185 !important;
  border-color: rgba(251,113,133,.62) !important;
  background: linear-gradient(110deg, rgba(76,18,36,.91), rgba(15,23,42,.76)) !important;
}}
.slide-stage .versus-panel.bull .reveal-node.is-active {{
  border-left-color: #34d399 !important;
  border-color: rgba(52,211,153,.62) !important;
  background: linear-gradient(110deg, rgba(6,70,54,.90), rgba(15,23,42,.76)) !important;
}}
.slide-stage .spotlight-card li.reveal-node.is-active {{
  border-left-color: #38bdf8 !important;
}}
.slide-stage .timeline-card.reveal-node.is-active {{
  border-left-color: #fbbf24 !important;
  border-color: rgba(251,191,36,.62) !important;
  background: linear-gradient(110deg, rgba(65,45,9,.88), rgba(15,23,42,.76)) !important;
}}
.slide-stage .reveal-node.is-active strong {{
  color: #fde68a !important;
  font-weight: 900 !important;
}}
/* Only the currently narrated overlay participates in layout and remains visible. */
.slide-stage .reveal-node.is-hidden {{ display: none !important; }}
.slide-stage .frame.is-overlay-hidden {{
  opacity: 0 !important; visibility: hidden !important; pointer-events: none !important;
}}
.slide-stage .frame {{ transition: opacity .22s ease; }}

/* Centered, complete narration overlay; preserve readable full sentences. */
.slide-stage .frame {{ left:5% !important; right:5% !important; top:12% !important; width:90% !important; height:76% !important; max-height:76% !important; display:flex !important; flex-direction:column !important; overflow:visible !important; }}
.slide-stage .frame h1 {{ display:block !important; width:100% !important; max-width:100% !important; margin:0 0 2.2vh !important; padding:12px 24px !important; text-align:center !important; text-wrap:balance; font-size:clamp(62px,5.1vw,92px) !important; line-height:1.12 !important; overflow:visible !important; }}
.slide-stage .content {{ flex:1 1 auto !important; width:100% !important; min-height:0 !important; max-height:none !important; height:auto !important; display:flex !important; flex-direction:column !important; justify-content:center !important; align-items:stretch !important; gap:2vh !important; overflow:visible !important; }}
.slide-stage .reveal-node,.slide-stage .reveal-node.is-active {{ display:block !important; width:min(88%,1600px) !important; max-width:88% !important; height:auto !important; max-height:none !important; margin:0 auto !important; padding:20px 34px !important; text-align:center !important; white-space:normal !important; overflow:visible !important; text-overflow:clip !important; overflow-wrap:anywhere !important; word-break:normal !important; -webkit-line-clamp:unset !important; -webkit-box-orient:initial !important; }}
.slide-stage .impact-quote-text,.slide-stage .step-text,.slide-stage .versus-body,.slide-stage .versus-body li,.slide-stage .spotlight-card li {{ width:100% !important; max-width:100% !important; height:auto !important; max-height:none !important; overflow:visible !important; white-space:normal !important; text-overflow:clip !important; overflow-wrap:anywhere !important; -webkit-line-clamp:unset !important; text-align:center !important; line-height:1.34 !important; }}
.slide-stage .impact-sub {{ display:block !important; width:min(84%,1480px) !important; max-width:84% !important; margin:1.2vh auto 0 !important; font-size:clamp(30px,2.45vw,42px) !important; line-height:1.42 !important; font-weight:700 !important; text-align:center !important; white-space:normal !important; overflow:visible !important; text-overflow:clip !important; overflow-wrap:anywhere !important; -webkit-line-clamp:unset !important; }}
.slide-stage .impact-quote-box {{ width:100% !important; max-width:100% !important; }}
.slide-stage .versus-clash-layout,.slide-stage .chart-spotlight-layout,.slide-stage .timeline-steps-layout {{ width:100% !important; }}
.slide-stage .scene-overlay {{ display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin:12px 0 18px; min-height:0; }}
.slide-stage .scene-overlay span {{ padding:7px 14px; border-radius:999px; background:rgba(2,8,23,.88); border:1px solid rgba(125,211,252,.7); color:#e0f2fe; font-size:22px; font-weight:900; }}
.slide-stage .scene-overlay b {{ padding:6px 11px; border-radius:10px; background:#f59e0b; color:#111827; font-size:19px; font-weight:900; }}
.slide-stage .reveal-node.is-active {{ border-radius:18px !important; }}

/* Unified 80/20 composition: slides occupy the upper 80%; hosts and captions stay in the lower 20%. */
.slide-stage .frame,
.slide-stage.style-investigation .frame,
.slide-stage.style-debate .frame,
.slide-stage.style-archive .frame,
.slide-stage.style-editorial .frame,
.slide-stage.style-psychology .frame,
.slide-stage.style-terminal .frame,
.slide-stage.style-scenario .frame,
.slide-stage.style-data .frame {{
  left:5% !important; right:5% !important; top:4% !important; bottom:auto !important;
  width:90% !important; height:76% !important; max-height:76% !important;
  padding:0 !important; border:0 !important; border-radius:0 !important;
  background:transparent !important; background-image:none !important;
  box-shadow:none !important; backdrop-filter:none !important;
}}
.slide-stage.style-investigation h1::before {{ content:none !important; display:none !important; }}
.slide-stage .frame li {{ font-size:36px !important; line-height:1.32 !important; }}
.slide-stage .frame.compact li {{ font-size:30px !important; line-height:1.24 !important; }}
.slide-stage .frame.fit-min li {{ font-size:27px !important; line-height:1.15 !important; }}
.slide-stage .frame h1 {{
  padding:0 0 18px !important; border:0 !important; border-radius:0 !important;
  background:transparent !important; box-shadow:none !important;
}}
.slide-stage .reveal-node.is-active,
.slide-stage .impact-quote-text.reveal-node.is-active,
.slide-stage .impact-sub.reveal-node.is-active,
.slide-stage .versus-panel .reveal-node.is-active,
.slide-stage .spotlight-card li.reveal-node.is-active,
.slide-stage .timeline-card.reveal-node.is-active {{
  padding:0 0 12px !important; border:0 !important; border-radius:0 !important;
  background:transparent !important; box-shadow:none !important; backdrop-filter:none !important;
}}
/* Documentary footage must remain the visual subject, not a moving wallpaper
   behind another opaque presentation card. Keep only typography and evidence. */
.slide-stage.has-broll .frame {{
  background:transparent!important; background-image:none!important;
  border:0!important; border-radius:0!important; box-shadow:none!important;
  backdrop-filter:none!important;
}}
.slide-stage.has-broll .frame h1 {{
  max-width:88%!important; margin:0 0 28px!important;
  color:#fff!important; font-size:clamp(54px,4.2vw,82px)!important;
  line-height:1.08!important; letter-spacing:-.025em!important;
  text-shadow:0 4px 30px rgba(0,0,0,.98),0 1px 5px rgba(0,0,0,.9)!important;
}}
.slide-stage.has-broll .frame .content,
.slide-stage.has-broll .frame .impact-quote-layout,
.slide-stage.has-broll .frame .timeline-steps-layout {{
  background:transparent!important;
}}
.slide-stage.has-broll .impact-quote-box,
.slide-stage.has-broll .spotlight-card,
.slide-stage.has-broll .timeline-card,
.slide-stage.has-broll .metric-card,
.slide-stage.has-broll .versus-panel,
.slide-stage.has-broll .versus-card,
.slide-stage.has-broll .news-highlight-card,
.slide-stage.has-broll .process-step,
.slide-stage.has-broll .editorial-chart-panel,
.slide-stage.has-broll .editorial-chart-notes {{
  border:0!important; border-radius:0!important;
  background:transparent!important; box-shadow:none!important;
  backdrop-filter:none!important;
}}
.slide-stage.has-broll .frame li,
.slide-stage.has-broll .impact-quote-text,
.slide-stage.has-broll .impact-sub,
.slide-stage.has-broll .versus-body,
.slide-stage.has-broll .timeline-card *,
.slide-stage.has-broll .spotlight-card *,
.slide-stage.has-broll .metric-card * {{
  color:#fff!important; text-shadow:0 3px 18px rgba(0,0,0,.98)!important;
}}
.slide-stage.has-broll .frame li {{
  padding-left:0!important; margin:0 0 22px!important;
  font-size:clamp(32px,2.7vw,52px)!important; line-height:1.24!important;
}}
.slide-stage.has-broll .frame li::before {{ display:none!important; }}
.slide-stage.has-broll .impact-quote-box {{ text-align:left!important; padding:0!important; }}
.slide-stage.has-broll .impact-quote-text {{
  max-width:92%; font-size:clamp(54px,4.5vw,88px)!important;
  line-height:1.12!important; font-weight:900!important;
}}
.slide-stage.has-broll .spotlight-card {{ padding:0!important; }}
.slide-stage.has-broll .timeline-steps-layout {{ gap:42px!important; }}
.slide-stage.has-broll .timeline-card {{ padding:0 20px 0 0!important; }}
.slide-stage.has-broll .editorial-chart-layout {{
  grid-template-columns:minmax(0,1.25fr) minmax(0,.75fr)!important;
  gap:28px!important;
}}
.slide-stage.has-broll .editorial-chart-panel {{
  padding:0!important; overflow:visible!important;
}}
.slide-stage.has-broll .editorial-chart-panel img {{
  filter:drop-shadow(0 8px 28px rgba(0,0,0,.8));
}}
.slide-stage.has-broll .scene-overlay {{ margin:10px 0 26px!important; }}
.slide-stage.has-broll .scene-overlay span,
.slide-stage.has-broll .scene-overlay b {{
  border:0!important; border-radius:0!important;
  background:rgba(2,8,23,.36)!important; padding:5px 10px!important;
  text-shadow:0 2px 14px #000!important;
}}
.slide-stage.has-broll .broll-veil {{
  position:absolute; inset:0; z-index:1; pointer-events:none;
  background:
    linear-gradient(90deg,rgba(2,6,18,.78) 0%,rgba(2,6,18,.38) 48%,rgba(2,6,18,.08) 100%),
    linear-gradient(0deg,rgba(2,6,18,.5),transparent 42%)!important;
}}
.slide-stage.has-broll .broll-bg {{
  transform-origin:center center;
  animation:documentaryPush 24s ease-in-out infinite alternate!important;
}}
@keyframes documentaryPush {{
  from {{ transform:scale(1.015) translate3d(0,0,0); }}
  to {{ transform:scale(1.09) translate3d(-1.2%,.6%,0); }}
}}
{MOTION_CSS}

/* Daily readability hierarchy: smaller editorial headings, larger chart evidence. */
.slide-stage .frame h1,
.slide-stage.has-broll .frame h1 {{
  font-size:clamp(36px,3.06vw,55px)!important;
  line-height:1.12!important;
  margin-bottom:1.2vh!important;
}}
.editorial-chart-layout {{
  grid-template-columns:minmax(0,1.48fr) minmax(260px,.52fr)!important;
  gap:18px!important;
}}
.editorial-chart-panel svg text,
.editorial-chart-panel svg .tick text,
.editorial-chart-panel .chart-label,
.editorial-chart-panel .chart-value,
.editorial-chart-panel .metric-value {{
  font-size:1.9em!important;
  font-weight:800!important;
}}
.editorial-chart-panel .chart-title,
.editorial-chart-panel .axis-label {{
  font-size:1.7em!important;
  font-weight:800!important;
}}
.editorial-chart-panel svg {{ width:100%!important; height:100%!important; overflow:visible!important; }}
.slide-stage.has-broll .frame:not(:has(.editorial-chart-panel)) {{
  left:5%!important; right:5%!important; top:auto!important; bottom:5%!important;
  width:90%!important; height:auto!important; max-height:23%!important;
  padding:14px 24px!important; overflow:hidden!important;
  border:0!important; border-radius:16px!important;
  background:rgba(5,10,20,.62)!important;
  box-shadow:0 10px 30px rgba(0,0,0,.28)!important;
  backdrop-filter:blur(5px)!important;
}}
.slide-stage.has-broll .frame:not(:has(.editorial-chart-panel)) h1 {{
  max-width:100%!important; margin:0 0 8px!important; padding:0!important;
  font-size:clamp(26px,2.2vw,40px)!important; line-height:1.1!important;
}}
.slide-stage.has-broll .frame:not(:has(.editorial-chart-panel)) .content {{
  max-height:12vh!important; gap:6px!important; overflow:hidden!important;
}}
.slide-stage.has-broll .frame:not(:has(.editorial-chart-panel)) .impact-quote-text,
.slide-stage.has-broll .frame:not(:has(.editorial-chart-panel)) .impact-sub,
.slide-stage.has-broll .frame:not(:has(.editorial-chart-panel)) .frame li,
.slide-stage.has-broll .frame:not(:has(.editorial-chart-panel)) .step-text,
.slide-stage.has-broll .frame:not(:has(.editorial-chart-panel)) .versus-body {{
  font-size:clamp(22px,1.9vw,34px)!important; line-height:1.16!important;
}}
</style>
</head>
<body>
<div class="slide-stage kinetic scene-{((idx - 1) + _scene_offset) % 4} style-{html.escape(str(slide_data.get("visual_style") or "editorial"))}{' has-broll' if broll_markup else ''}" {scene_motion_attributes} style="--pace:{pace:.2f}s;--mvrv-pct:{mvrv_pct}%;--slide-duration:{max(0.1, float(slide_data.get("overlay_duration") or dur_sec)):.3f}s;">
{broll_markup}
<header class="ticker" aria-label="即時行情狀態列">{ticker_markup}</header>
<main class="{frame_class}" style="--accent:{accent}" aria-label="{label_markup}">
  <h1>{title_markup}</h1>
  {visual_overlay_markup}
  {(
      '<div class="visual-composition"><div class="visual-composition__content">'
      + content_markup + '</div>' + visual_panel_markup + '</div>'
      if visual_panel_markup else content_markup
  )}
</main>
<div class="metric-rail">
  <p class="disclaimer-line">公開資訊整理，不構成投資建議。</p>
  <aside class="insight-dock">{insight_markup}</aside>
</div>
</div>
  <script>
  window.fitSlideLayout = () => {{
    const frame = document.querySelector(".frame");
    const title = document.querySelector("h1");
    const content = document.querySelector(".content");
    const allItems = [...document.querySelectorAll(
      ".reveal-node, .reveal-node li, .impact-quote-text, .impact-sub, .step-text, " +
      ".versus-body, .timeline-card, .spotlight-card, .metric-card, " +
      ".editorial-timeline-title, .editorial-timeline-detail, .editorial-timeline-time"
    )];
    // Ignore empty structural nodes (e.g. a blank list item left at the bottom
    // of a slide). They have a DOM rectangle but contain no text/media to clip.
    const hasRenderableContent = item => (
      ((item.innerText || item.textContent || "").replace(/\s+/g, "").trim().length > 0) ||
      !!item.querySelector("img, svg, canvas, video")
    );
    const isVisibleContent = item => {{
      if (!item.getClientRects().length || !hasRenderableContent(item)) return false;
      const rect = item.getBoundingClientRect();
      const style = getComputedStyle(item);
      // Semantic wrappers can retain text while their visual card is collapsed.
      // Zero-area placeholders are not visible content and cannot be clipped.
      return rect.width > 1 && rect.height > 1 &&
        style.display !== "none" && style.visibility !== "hidden" &&
        parseFloat(style.opacity || "1") > 0.01;
    }};
    const visibleItems = () => allItems.filter(isVisibleContent);
    // Browser scrollHeight/clientHeight are integer-rounded while card bounds can
    // land on fractional CSS pixels. Tolerate at most 4px at the parent content
    // container; individual text/card overflow and frame bounds remain strict.
    const contentRoundingTolerancePx = 4;
    const overflows = () => {{
      const contentBox = content.getBoundingClientRect();
      const frameBox = frame.getBoundingClientRect();
      const visualPanel = document.querySelector(".visual-panel");
      const visualPanelBox = visualPanel ? visualPanel.getBoundingClientRect() : null;
      const visualPanelOutsideSafeArea = !!visualPanelBox && (
        visualPanelBox.left < frameBox.left - 1 ||
        visualPanelBox.right > frameBox.right + 1 ||
        visualPanelBox.top < frameBox.top - 1 ||
        visualPanelBox.bottom > frameBox.bottom - 12
      );
      return content.scrollHeight > content.clientHeight + contentRoundingTolerancePx ||
        visibleItems().some(item => {{
          const rect = item.getBoundingClientRect();
          return item.scrollWidth > item.clientWidth + 1 ||
            item.scrollHeight > item.clientHeight + 1 ||
            (content.contains(item) && (
              rect.top < contentBox.top - 1 ||
              rect.left < contentBox.left - 1 ||
              rect.right > contentBox.right - 1 ||
              rect.bottom > contentBox.bottom - 12
            )) ||
            rect.bottom > frameBox.bottom - 12;
        }}) ||
        visualPanelOutsideSafeArea ||
        title.scrollWidth > title.clientWidth + 1 ||
        title.scrollHeight > title.clientHeight + 1 ||
        title.getBoundingClientRect().bottom > frameBox.bottom - 12 ||
        frame.scrollHeight > frame.clientHeight + 1;
    }};
    if (!frame.dataset.editorialTypographyApplied) {{
      const titleNodes = [title, ...title.querySelectorAll("*")];
      const titleSizes = titleNodes.map(el => [el, parseFloat(getComputedStyle(el).fontSize)]);
      for (const [el, size] of titleSizes) {{
        if (Number.isFinite(size) && size > 0) el.dataset.editorialBaseFontSize = String(size);
      }}
      for (const [el, size] of titleSizes) {{
        if (Number.isFinite(size) && size > 0) el.style.setProperty("font-size", `${{(size * 0.7).toFixed(1)}}px`, "important");
      }}
      // Scale block-level text owners only. Inline emphasis/highlight spans must
      // inherit their parent's fitted size; assigning them an independent size
      // freezes them at the pre-fit size and can keep a long quote overflowing.
      const bodyNodes = [...frame.querySelectorAll("*")].filter(el => {{
        if (title.contains(el)) return false;
        // Side-panel labels/captions belong to the independent visual column,
        // not the narrated content column. Keep them in panel bounds auditing,
        // but do not resize them as if they were quote/body text.
        if (el.closest(".visual-panel")) return false;
        const hasDirectText = [...el.childNodes].some(
          node => node.nodeType === Node.TEXT_NODE && node.textContent.trim()
        );
        if (!hasDirectText) return false;
        const display = getComputedStyle(el).display;
        return display !== "inline" && display !== "contents";
      }});
      for (const el of bodyNodes) if (!allItems.includes(el)) allItems.push(el);
      const bodySizes = bodyNodes.map(el => [el, parseFloat(getComputedStyle(el).fontSize)]);
      for (const [el, size] of bodySizes) {{
        if (Number.isFinite(size) && size > 0) el.dataset.editorialBaseFontSize = String(size);
      }}
      for (const [el, size] of bodySizes) {{
        if (Number.isFinite(size) && size > 0) el.style.setProperty("font-size", `${{(size * 2).toFixed(1)}}px`, "important");
      }}
      frame.dataset.editorialTypographyApplied = "true";
    }}
    const minTitleSize = 20;
    const minBodySize = 18;
    const baseFontSizes = new Map(
      [title, ...allItems].map(el => [
        el,
        parseFloat(el.dataset.editorialBaseFontSize || getComputedStyle(el).fontSize)
      ])
    );
    const shrinkByRatio = (el, ratio, floor) => {{
      const size = parseFloat(getComputedStyle(el).fontSize);
      const originalSize = baseFontSizes.get(el) || size;
      // Allow up to 45% reduction for unusually long Chinese quotations;
      // the absolute floor still protects legibility on 1080p output.
      const lowerBound = Math.max(floor, originalSize * 0.45);
      if (!Number.isFinite(size) || size <= lowerBound + 0.1) return false;
      // Fit proportionally while preserving a readable minimum size.
      const factor = Math.max(0.55, Math.min(0.98, ratio * 0.97));
      const nextSize = Math.max(lowerBound, size * factor);
      if (nextSize >= size - 0.1) return false;
      el.style.setProperty("font-size", `${{nextSize.toFixed(1)}}px`, "important");
      return true;
    }};
    for (let attempt = 0; attempt < 24 && overflows(); attempt++) {{
      if (attempt === 0) frame.classList.add("fit-compact");
      if (attempt === 3) frame.classList.add("fit-tight");
      if (attempt === 6) frame.classList.add("fit-min");
      if (attempt === 9) frame.classList.add("fit-ultra");
      let changed = false;
      const frameBox = frame.getBoundingClientRect();
      const contentBox = content.getBoundingClientRect();
      const titleBox = title.getBoundingClientRect();
      if (title.scrollHeight > title.clientHeight + 1 ||
          title.scrollWidth > title.clientWidth + 1 ||
          titleBox.bottom > frameBox.bottom - 12) {{
        const ratio = title.scrollHeight > title.clientHeight + 1
          ? (title.clientHeight - 1) / Math.max(title.scrollHeight + 1, 1)
          : title.scrollWidth > title.clientWidth + 1
            ? (title.clientWidth - 1) / Math.max(title.scrollWidth + 1, 1)
            : (frameBox.bottom - 12 - titleBox.top) / Math.max(titleBox.height, 1);
        changed = shrinkByRatio(title, ratio, minTitleSize) || changed;
      }}
      const items = visibleItems();
      for (const item of items) {{
        const rect = item.getBoundingClientRect();
        if (item.scrollHeight > item.clientHeight + 1 ||
            item.scrollWidth > item.clientWidth + 1 ||
            rect.bottom > frameBox.bottom - 12 ||
            (content.contains(item) && (
              rect.bottom > contentBox.bottom - 12 ||
              rect.right > contentBox.right - 1 ||
              rect.top < contentBox.top - 1 ||
              rect.left < contentBox.left - 1
            ))) {{
          const ratio = item.scrollHeight > item.clientHeight + 1
            ? (item.clientHeight - 1) / Math.max(item.scrollHeight + 1, 1)
            : item.scrollWidth > item.clientWidth + 1
              ? (item.clientWidth - 1) / Math.max(item.scrollWidth + 1, 1)
              : rect.bottom > contentBox.bottom - 12
                ? (contentBox.bottom - 12 - rect.top) / Math.max(rect.height, 1)
                : rect.right > contentBox.right - 1
                  ? (contentBox.right - 1 - rect.left) / Math.max(rect.width, 1)
                  : (frameBox.bottom - 12 - rect.top) / Math.max(rect.height, 1);
          changed = shrinkByRatio(item, ratio, minBodySize) || changed;
        }}
      }}
      if (content.scrollHeight > content.clientHeight + 1 ||
          frame.scrollHeight > frame.clientHeight + 1) {{
        const ratio = Math.min(
          content.clientHeight / Math.max(content.scrollHeight, 1),
          frame.clientHeight / Math.max(frame.scrollHeight, 1)
        );
        changed = shrinkByRatio(title, ratio, minTitleSize) || changed;
        for (const item of items) changed = shrinkByRatio(item, ratio, minBodySize) || changed;
      }}
      if (!changed) break;
    }}
    if (!overflows()) {{
      window.__slideLayoutFailure = null;
      return true;
    }}

    // Preserve the failing DOM geometry for the capture audit. Do not switch
    // overflow to visible here: doing so changes the very measurements needed
    // to explain the failure and can conceal a clipped child from diagnostics.
    const failureItems = visibleItems().map(item => {{
      const rect = item.getBoundingClientRect();
      const style = getComputedStyle(item);
      return {{
        tag: item.tagName.toLowerCase(),
        className: String(item.className || ""),
        text: (item.innerText || item.textContent || "").replace(/\\s+/g, " ").slice(0, 180),
        fontSize: style.fontSize,
        display: style.display,
        rect: {{
          left: +rect.left.toFixed(1), right: +rect.right.toFixed(1),
          top: +rect.top.toFixed(1), bottom: +rect.bottom.toFixed(1),
          width: +rect.width.toFixed(1), height: +rect.height.toFixed(1)
        }},
        scroll: {{
          width: item.scrollWidth, clientWidth: item.clientWidth,
          height: item.scrollHeight, clientHeight: item.clientHeight
        }},
        clipped: item.scrollWidth > item.clientWidth + 1 ||
          item.scrollHeight > item.clientHeight + 1 ||
          (content.contains(item) && rect.top < content.getBoundingClientRect().top - 1) ||
          rect.bottom > frame.getBoundingClientRect().bottom - 12 ||
          (content.contains(item) && (
            rect.right > content.getBoundingClientRect().right - 1 ||
            rect.bottom > content.getBoundingClientRect().bottom - 12
          ))
      }};
    }}).filter(item => item.clipped);
    const visualPanel = document.querySelector(".visual-panel");
    const visualPanelRect = visualPanel ? visualPanel.getBoundingClientRect() : null;
    window.__slideLayoutFailure = {{
      frame: {{ scrollHeight: frame.scrollHeight, clientHeight: frame.clientHeight }},
      visualPanel: visualPanelRect ? {{
        left: +visualPanelRect.left.toFixed(1), right: +visualPanelRect.right.toFixed(1),
        top: +visualPanelRect.top.toFixed(1), bottom: +visualPanelRect.bottom.toFixed(1),
        safeBottom: +(frame.getBoundingClientRect().bottom - 12).toFixed(1)
      }} : null,
      content: {{ scrollHeight: content.scrollHeight, clientHeight: content.clientHeight }},
      title: {{ scrollHeight: title.scrollHeight, clientHeight: title.clientHeight }},
      overflowingItems: failureItems
    }};
    console.warn("[SLIDE_LAYOUT_AUDIT] Active slide content still exceeds measured frame after compacting: " +
      JSON.stringify(window.__slideLayoutFailure));
    return false;
  }};
  </script>
  <script>
  (function () {{
    const nodes = Array.prototype.slice.call(document.querySelectorAll(".reveal-node"));
    const frame = document.querySelector(".frame");
    const times = {reveal_ts_json};
    const endTimes = {reveal_end_ts_json};
    const initialIndex = times.length ? 0 : -1;
    const start = performance.now();
    let clockOffset = 0;
    function apply(activeIndex) {{
      const hasActiveOverlay = activeIndex >= 0 && activeIndex < nodes.length;
      const cumulativeTimeline = !!document.querySelector(".timeline-steps-layout, .metric-cards-layout, .news-highlight-layout, .editorial-timeline-layout, .bar-comparison-layout, .metric-spotlight-layout");
      const arrows = Array.from(document.querySelectorAll(".timeline-arrow"));
      if (frame) frame.classList.toggle("is-overlay-hidden", !hasActiveOverlay);
      for (let i = 0; i < nodes.length; i++) {{
        const node = nodes[i];
        const active = i === activeIndex;
        const completed = cumulativeTimeline && i < activeIndex;
        node.classList.remove("is-hidden", "is-active", "is-dimmed");
        if (active || completed) {{
          node.style.removeProperty("display");
          node.classList.add(active ? "is-active" : "is-dimmed");
        }} else {{
          node.style.setProperty("display", "none", "important");
          node.classList.add("is-hidden");
        }}
      }}
      arrows.forEach((arrow, index) => {{
        const visible = cumulativeTimeline && activeIndex > index;
        arrow.style.visibility = visible ? "visible" : "hidden";
        arrow.classList.toggle("is-flow-active", visible);
      }});
    }}
    window.prepareSlideLayout = () => {{
      // Measure every reveal state, not only the first point. Later narration
      // points may be much longer or cumulative layouts may retain earlier cards.
      // Font reductions are intentionally cumulative so one stable type scale
      // fits the worst state throughout the complete slide.
      const stateFailures = [];
      for (let revealIndex = 0; revealIndex < nodes.length; revealIndex++) {{
        apply(revealIndex);
        const fits = typeof window.fitSlideLayout === "function"
          ? window.fitSlideLayout() : true;
        if (!fits) {{
          stateFailures.push({{
            reveal_index: revealIndex,
            failure: window.__slideLayoutFailure
              ? JSON.parse(JSON.stringify(window.__slideLayoutFailure)) : null
          }});
        }}
      }}
      apply(initialIndex);
      const initialFits = typeof window.fitSlideLayout === "function"
        ? window.fitSlideLayout() : true;
      window.__slideLayoutStateAudit = {{
        checked_state_count: nodes.length,
        failed_state_count: stateFailures.length,
        failed_states: stateFailures
      }};
      return !!initialFits && stateFailures.length === 0;
    }};
    window.resetSlideRevealClock = () => {{
      clockOffset = (performance.now() - start) / 1000;
      apply(-1);
    }};
    if (!nodes.length || !times.length) {{
      apply(-1);
      return;
    }}
    function tick(now) {{
      const t = Math.max(0, (now - start) / 1000 - clockOffset) * (window.__slideTimeScale || 1);
      let activeIndex = -1;
      for (let i = 0; i < times.length; i++) {{
        if (t >= times[i]) activeIndex = i;
      }}
      if (activeIndex >= 0 && t >= endTimes[activeIndex]) activeIndex = -1;
      apply(activeIndex);
      if (t < endTimes[endTimes.length - 1]) requestAnimationFrame(tick);
    }}
    apply(initialIndex);
    requestAnimationFrame(tick);
  }})();
  </script>
  <script>{build_motion_script(dur_sec, "daily", slide_data.get("motion") or "auto", slide_data.get("transition") or "auto", index=idx, chapter_boundary=bool(slide_data.get("chapter_boundary")), relation=slide_data.get("transition_relation") or infer_transition_relation(slide_data))}</script>
</body>
</html>"""

    return capture_slide_video(
        idx=idx,
        slide_data=slide_data,
        html_doc=html_doc,
        browser=browser,
        dur_sec=dur_sec,
        out_mp4=out_mp4,
        main_video_width=main_video_width,
        main_video_height=main_video_height,
        video_fps=video_fps,
        video_crf=video_crf,
        capture_preroll=capture_preroll,
        tail_record_seconds=tail_record_seconds,
    )
