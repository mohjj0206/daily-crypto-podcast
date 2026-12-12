"""HTML composition for Mini Story slides and their timed overlays."""

import base64
import html
import json
import mimetypes
import os
import re

import media_engine
from media.slide_motion import MOTION_CSS, build_motion_script, build_scene_motion_attributes
from media.crypto_visuals import build_coin_badges_html
from media.visual_composition import VISUAL_PANEL_CSS, build_visual_panel_markup


MAIN_W = media_engine.MAIN_VIDEO_WIDTH
MAIN_H = media_engine.MAIN_VIDEO_HEIGHT


CINEMATIC_STORY_CSS = r"""
/* CINEMATIC VISUAL SYSTEM
   Full-frame footage/photography is the scene, not a decorative card background.
   Keep editorial overlays inside the upper 80%; leave the lower band clear for
   the channel's subtitles and animated hosts. */
.stage > .content {
  position:absolute!important; z-index:4!important;
  left:0!important; right:0!important; top:0!important;
  width:100%!important; height:78%!important; max-height:78%!important;
  min-height:0!important; overflow:hidden!important;
  padding:4.2% 6% 2.2%!important; margin:0!important;
  border:0!important; border-radius:0!important;
  background:transparent!important; box-shadow:none!important;
  display:flex!important; flex-direction:column!important;
  justify-content:flex-start!important; gap:2.4%!important;
}
.stage.has-broll::after {
  content:""; position:absolute; inset:0; z-index:1; pointer-events:none;
  background:
    linear-gradient(90deg,rgba(2,8,20,.86) 0%,rgba(2,8,20,.54) 44%,rgba(2,8,20,.10) 100%),
    linear-gradient(0deg,rgba(2,8,20,.72) 0%,transparent 44%,rgba(2,8,20,.30) 100%),
    radial-gradient(ellipse at center,transparent 58%,rgba(2,6,18,.42) 100%);
}
.stage.has-broll > .content,
.stage.has-broll.broll-playing > .content,
.stage.has-broll.broll-playing > .coin-dock,
.stage.has-broll.broll-playing > .visual-overlay { opacity:1!important; }
.stage.has-broll > .broll {
  z-index:0!important; opacity:1!important; filter:saturate(1.16) contrast(1.08);
}
.stage.has-broll .dark-mask { display:none!important; }
.stage .headline { position:relative; z-index:3; flex:0 0 auto; max-width:88%; margin:0!important; }
.stage .big {
  max-width:100%!important; color:#fff!important;
  font-size:clamp(46px,3.7vw,73px)!important; line-height:1.10!important;
  font-weight:950!important; letter-spacing:-.025em!important;
  text-shadow:0 5px 28px rgba(0,0,0,.96),0 1px 3px rgba(0,0,0,.9)!important;
}
.stage .lower {
  position:relative; z-index:3; display:grid!important;
  grid-template-columns:minmax(0,1fr)!important; gap:1.6%!important;
  flex:1 1 auto!important; min-height:0!important; overflow:hidden!important;
}
.stage .insights {
  display:grid!important; grid-template-columns:repeat(2,minmax(0,1fr))!important;
  align-content:center!important; align-items:center!important;
  gap:2.0% 4.0%!important; min-height:0!important; overflow:hidden!important;
}
.stage .insight,
.stage .metric-card,
.stage .chart-timed,
.stage .chart-visual,
.stage .metric-cards-layout,
.stage .process-flow-node,
.stage .editorial-timeline-event,
.stage .news-highlight-card {
  border:0!important; border-radius:0!important;
  background:transparent!important; box-shadow:none!important;
  backdrop-filter:none!important;
}
.stage .insight {
  position:relative!important; min-width:0!important; min-height:0!important;
  display:flex!important; align-items:flex-start!important;
  padding:12px 0 12px 22px!important; margin:0!important;
  border-left:5px solid rgba(125,211,252,.9)!important;
  color:#f8fafc!important; font-size:clamp(28px,2.1vw,42px)!important;
  font-weight:850!important; line-height:1.24!important;
  text-shadow:0 3px 18px rgba(0,0,0,.98)!important;
}
.stage .insight:nth-child(even) { border-left-color:#fbbf24!important; }
.stage .insight.active {
  opacity:1!important; transform:translateX(0)!important;
  border-left-color:#fbbf24!important;
  text-shadow:0 0 24px rgba(251,191,36,.28),0 3px 18px rgba(0,0,0,.98)!important;
}
.stage .insight.done { opacity:.76!important; }
.stage .metrics {
  display:flex!important; align-items:flex-end!important; flex-wrap:wrap!important;
  gap:3.2%!important; margin:0!important;
}
.stage .metric-card {
  flex:1 1 28%!important; min-width:0!important; padding:0 0 0 20px!important;
  border-left:4px solid #fbbf24!important;
}
.stage .metric-label { color:#dbeafe!important; font-size:clamp(18px,1.35vw,26px)!important; }
.stage .metric-value {
  color:#fff!important; font-size:clamp(64px,6.5vw,124px)!important;
  line-height:.98!important; font-weight:950!important;
  text-shadow:0 5px 28px rgba(0,0,0,.98),0 0 30px rgba(56,189,248,.22)!important;
}
.stage .metric-detail { color:#e2e8f0!important; font-size:clamp(17px,1.25vw,24px)!important; }
.stage .chart-visual {
  min-height:0!important; padding:0!important; overflow:visible!important;
}
.stage .chart-row { margin:2.0% 0!important; }
.stage .chart-track { height:22px!important; border-radius:0!important; background:rgba(226,232,240,.18)!important; }
.stage .chart-bar { border-radius:0!important; transform-origin:left center; }
.stage .chart-label,.stage .chart-value {
  color:#fff!important; font-size:clamp(20px,1.5vw,30px)!important;
  text-shadow:0 2px 12px rgba(0,0,0,.95)!important;
}
/* Cold-hot zone bar: boundary numbers are chart axis labels, not slide text. */
.stage .range-chart { margin:1.0% 0 0!important; }
.stage .range-bar { display:flex!important; height:110px!important; border-radius:14px!important; overflow:hidden!important; box-shadow:0 10px 30px rgba(0,0,0,.35)!important; }
.stage .range-zone { display:flex!important; flex-direction:column!important; align-items:center!important; justify-content:center!important; padding:8px!important; }
.stage .range-zone-label { color:#0b1220!important; font-size:clamp(30px,2.4vw,44px)!important; font-weight:950!important; line-height:1.1!important; text-align:center!important; }
.stage .range-ticks { position:relative!important; height:52px!important; }
.stage .range-tick { position:absolute!important; top:6px!important; transform:translateX(-50%)!important; color:#fff!important; font-size:clamp(26px,2vw,36px)!important; font-weight:900!important; text-shadow:0 2px 12px rgba(0,0,0,.95)!important; }
.stage .range-tick-edge-left { left:0!important; transform:none!important; }
.stage .range-tick-edge-right { left:100%!important; transform:translateX(-100%)!important; }
/* A different visual grammar per story beat; no generic rounded-card grid. */
.stage.layout-quote .content { justify-content:center!important; }
.stage.layout-quote .headline { max-width:94%; }
.stage.layout-quote .big { font-size:clamp(55px,4.7vw,92px)!important; }
.stage.layout-quote .insights { grid-template-columns:1fr!important; max-width:78%; }
.stage.layout-quote .insight {
  border-left:0!important; border-bottom:2px solid rgba(251,191,36,.72)!important;
  padding:12px 0!important; font-size:clamp(26px,1.9vw,38px)!important;
}
.stage.layout-comparison .headline { max-width:100%; }
.stage.layout-comparison .insights {
  grid-template-columns:repeat(2,minmax(0,1fr))!important;
  gap:0!important; position:relative;
}
.stage.layout-comparison .insight {
  min-height:100%!important; padding:18px 34px!important;
  font-size:clamp(32px,2.6vw,52px)!important;
}
.stage.layout-comparison .insight:nth-child(odd) {
  border-left:0!important; border-right:2px solid rgba(56,189,248,.62)!important;
  color:#bae6fd!important;
}
.stage.layout-comparison .insight:nth-child(even) {
  border-left:0!important; color:#fecdd3!important;
}
.stage.layout-comparison .insights::after {
  content:"VS"; position:absolute; z-index:5; left:50%; top:50%;
  transform:translate(-50%,-50%); display:grid; place-items:center;
  width:76px; height:76px; border-radius:50%; background:#fbbf24;
  color:#111827; font-size:26px; font-weight:1000;
  box-shadow:0 0 0 8px rgba(7,15,30,.72);
}
.stage.layout-process .insights {
  grid-template-columns:repeat(3,minmax(0,1fr))!important;
  align-items:stretch!important; gap:3%!important;
}
.stage.layout-process .insight {
  align-items:flex-start!important; padding:26px 18px 0!important;
  border-left:0!important; border-top:5px solid #38bdf8!important;
  font-size:clamp(25px,2vw,40px)!important;
}
.stage.layout-process .insight:nth-child(2) { border-top-color:#fbbf24!important; }
.stage.layout-process .insight:nth-child(3) { border-top-color:#fb7185!important; }
.stage.layout-process .insight:not(:last-child)::after {
  content:"→"; position:absolute; right:-34px; top:42%;
  color:#fbbf24; font-size:42px; font-weight:900;
}
.stage.layout-timeline .insights {
  grid-template-columns:repeat(4,minmax(0,1fr))!important;
  align-items:start!important; gap:2.4%!important; padding-top:32px;
  background:linear-gradient(90deg,transparent 0%,rgba(125,211,252,.8) 8%,rgba(251,191,36,.85) 92%,transparent 100%) left 15px/100% 4px no-repeat;
}
.stage.layout-timeline .insight {
  border:0!important; padding:26px 10px 0!important;
  font-size:clamp(22px,1.75vw,34px)!important;
}
.stage.layout-timeline .insight::before {
  content:""; position:absolute; top:-28px; left:10px;
  width:18px; height:18px; border-radius:50%; background:#fbbf24;
  box-shadow:0 0 0 6px rgba(7,15,30,.75),0 0 18px rgba(251,191,36,.75);
}
.stage.layout-evidence .insights { grid-template-columns:1fr!important; max-width:82%; }
.stage.layout-evidence .insight {
  border-left:7px solid #38bdf8!important; padding:14px 0 14px 28px!important;
  font-size:clamp(32px,2.6vw,52px)!important;
}
.stage.layout-data .lower { grid-template-columns:minmax(0,1.3fr) minmax(0,.7fr)!important; }
.stage.layout-data .chart-visual { transform:scale(1.02); }
.stage.layout-metrics .metrics { min-height:48%; }
.stage.layout-metrics .metric-card:first-child { flex-basis:42%!important; }
.stage.layout-metrics .metric-card:first-child .metric-value { font-size:clamp(92px,8vw,154px)!important; }
.stage .visual-overlay { z-index:6; }
.stage .visual-overlay span,.stage .visual-overlay b {
  border:0!important; border-radius:0!important;
  background:rgba(3,10,24,.42)!important; backdrop-filter:blur(4px);
}
@keyframes bookManualImageWindow { 0%,100% { opacity:0; } 3%,97% { opacity:1; } }
.book-manual-image-window { animation-fill-mode:both!important; }
.manual-visual-stack { position:relative!important; width:100%; height:100%; min-width:0; min-height:0; overflow:hidden; }
.manual-visual-stack > .visual-panel { position:absolute!important; inset:0!important; width:100%!important; height:100%!important; min-height:0!important; opacity:0; }
.book-manual-image-window.book-manual-image--left { order:-1; }
.book-manual-image-window.book-manual-fit-cover .visual-panel__media img,
.book-manual-image-window.book-manual-fit-cover .visual-panel__media video { object-fit:cover!important; }
@media (prefers-reduced-motion: reduce) {
  .stage .broll-image { animation:none!important; }
  .book-manual-image-window { animation:none!important; opacity:1!important; }
}
"""


def resolve_manual_visual_assets(slide):
    """Normalize current and legacy manual visual asset fields to one list."""
    if not isinstance(slide, dict):
        return []
    manual_assets = slide.get("manual_visual_assets")
    if not isinstance(manual_assets, list) or not manual_assets:
        manual_assets = slide.get("book_manual_images")
    if not isinstance(manual_assets, list) or not manual_assets:
        legacy_manual = slide.get("book_manual_image")
        manual_assets = [legacy_manual] if isinstance(legacy_manual, dict) else []
    return [dict(item) for item in manual_assets if isinstance(item, dict)]


def _broll_background_html(broll_path):
    """Embed verified video or image B-roll without mislabeling photos as MP4."""
    if not broll_path:
        return ""
    if not os.path.isfile(broll_path) or os.path.getsize(broll_path) < 1024:
        raise RuntimeError(f"Pixabay 素材不存在或檔案異常：{broll_path}")
    mime_type, _ = mimetypes.guess_type(broll_path)
    with open(broll_path, "rb") as handle:
        encoded = base64.b64encode(handle.read()).decode("ascii")
    if mime_type and mime_type.startswith("image/"):
        media_markup = f'<img class="broll broll-image" src="data:{mime_type};base64,{encoded}" alt="">'
    else:
        # H7（Mo 2026-12-12）：背景影片不循環——同一支短片重複播放是他點名
        # 的品質問題。影片播一次就停在最後一幀；蓋不滿時長的影片由呼叫端
        # 改用照片動態推鏡，不在這裡用 loop 湊滿。
        media_markup = (
            '<video class="broll" autoplay muted playsinline preload="auto" '
            f'src="data:video/mp4;base64,{encoded}"></video>'
        )
    return media_markup + '<div class="dark-mask"></div>'


def resolve_story_layout_variant(slide):
    """Choose a composition from the evidence available on this slide.

    Structured data takes precedence over a generic quote hint, so the
    normalizer default "quote" cannot mask charts, metrics or timelines.
    """
    slide = slide if isinstance(slide, dict) else {}
    lines = slide.get('flow_steps') or slide.get('lines') or []
    metrics = slide.get('metrics') or []
    chart = slide.get('chart')
    hint = str(slide.get('layout') or slide.get('slide_type') or slide.get('visual_layout') or '').strip().lower()
    if (chart and chart.get('points')) or slide.get('chart_path'):
        return 'data'
    if len(metrics) >= 2:
        return 'metrics'
    # 區間圖（冷熱區間 bar）本身就是數據對照：左右兩端是兩個量級數字
    # （＜1 vs ＞3.5），應走 comparison 版型＋巨大數字（I3）。
    # 舊流程回傳 evidence，導致 comparison 巨大數字在稽核與渲染兩路
    # 都被吃掉（run 48927549648：版型分佈 comparison 0、幀上無巨大數字）。
    range_chart = slide.get('range_chart') or {}
    if len(range_chart.get('zones') or []) >= 2:
        return 'comparison'
    # Preserve explicit editorial intent. Previously a quote/comparison/timeline
    # hint was often overwritten by the generic "two lines => evidence" fallback,
    # making nominally different layouts look almost identical in the final video.
    explicit_layouts = {
        'quote': 'quote', 'impact_quote': 'quote', 'hero': 'quote',
        'evidence': 'evidence',
        'comparison': 'comparison', 'versus': 'comparison',
        'compare': 'comparison', 'versus_clash': 'comparison',
        'process': 'process', 'process_flow': 'process',
        'timeline': 'timeline', 'timeline_steps': 'timeline',
        'timeline_visual': 'timeline',
        'metrics': 'metrics', 'metric_spotlight': 'metrics',
        'metric_cards': 'metrics',
    }
    if hint in explicit_layouts:
        return explicit_layouts[hint]
    context = ' '.join([str(slide.get('big') or ''), *[str(x) for x in lines], *[str(x) for x in (slide.get('dialogue') or [])]]).lower()
    temporal = ('時間線', '演進', '歷程', '先是', '接著', '隨後', '之後', '此前', '同日', '第一階段', '第二階段')
    comparison = ('比較', '對比', '差異', '相較', '優劣', ' vs ', 'versus')
    process = ('流程', '步驟', '如何運作', '運作方式', '依序', '首先', '接下來', '最後')
    has_dates = bool(re.search(r'(?:19|20)\d{2}年|\d{1,2}月\d{1,2}日', context))
    if len(lines) >= 2 and (
        hint in {'timeline', 'timeline_steps'}
        or any(word in context for word in temporal)
        or has_dates
    ):
        return 'timeline'
    if len(lines) >= 2 and (
        len(slide.get('flow_steps') or []) >= 2
        or any(word in context for word in process)
    ):
        return 'process'
    if len(lines) >= 2 and (hint in {'comparison', 'versus', 'compare'} or any(w in context for w in comparison)):
        return 'comparison'
    if len(lines) >= 2:
        return 'evidence'
    if hint in {'evidence', 'quote'}:
        return hint
    return 'quote'


def assign_story_layouts(slides):
    """Assign evidence-backed layouts and return the actual layout distribution."""
    from collections import Counter
    counts = Counter()
    previous = None
    for slide in slides or []:
        if not isinstance(slide, dict):
            continue
        layout = resolve_story_layout_variant(slide)
        if layout == 'evidence' and isinstance(slide.get('range_chart'), dict):
            # H6：帶 range_chart（冷熱區間）的 evidence 頁本質是數據對照，
            # 走 comparison 版型＋巨大數字（edge_left／edge_right），
            # 不再用 evidence 卡片只列 4 條文字。
            layout = 'comparison'
        if layout == 'evidence' and previous == 'evidence':
            text_blob = ' '.join([str(slide.get('big') or ''), *[str(x) for x in (slide.get('lines') or [])]])
            if len(slide.get('lines') or []) >= 2 and any(token in text_blob for token in ('然而', '但是', '相反', '另一方面', '差異', '比較')):
                layout = 'comparison'
        canonical_layout = {
            'process': 'process_flow',
            'timeline': 'timeline_steps',
        }.get(layout, layout)
        slide['layout'] = canonical_layout
        slide['slide_type'] = canonical_layout
        counts[canonical_layout] += 1
        previous = layout
    return dict(counts)


def dedupe_slide_lines(title, lines):
    """Remove exact and near-duplicate visual copy without changing narration."""
    def key(value):
        return "".join(ch.casefold() for ch in str(value or "") if ch.isalnum())

    def bigrams(value):
        return {value[index:index + 2] for index in range(max(0, len(value) - 1))}

    headline = key(title)
    headline_grams = bigrams(headline)
    kept = []
    for line in lines or []:
        text = str(line or "").strip()
        candidate = key(text)
        if not candidate:
            continue
        if candidate == headline:
            continue
        if len(candidate) >= 8 and candidate in headline:
            continue
        if len(headline) >= 8 and headline in candidate:
            continue
        # Titles and body copy are sometimes regenerated with a short qualifier
        # or punctuation change. Suppress only very high character-bigram overlap;
        # narration remains untouched.
        candidate_grams = bigrams(candidate)
        if len(candidate) >= 10 and len(headline) >= 10 and candidate_grams and headline_grams:
            overlap = len(candidate_grams & headline_grams) / len(candidate_grams | headline_grams)
            containment = len(candidate_grams & headline_grams) / min(len(candidate_grams), len(headline_grams))
            if overlap >= 0.72 or containment >= 0.88:
                continue
        kept.append(text)
    return kept


def resolve_story_visual_asset(slide, broll_path=None):
    """Return the actual visual source selected by Mini Story's render policy."""
    slide = slide if isinstance(slide, dict) else {}
    if broll_path:
        return {
            "path": broll_path,
            "source": "pixabay",
            "visual_type": str(slide.get("visual_type") or "broll"),
            "reason": "Pixabay B-roll has priority over NotebookLM Studio",
        }

    studio_path = str(slide.get("notebooklm_slide_path") or "").strip()
    if not studio_path or not os.path.isfile(studio_path) or os.path.getsize(studio_path) <= 0:
        return {
            "path": None, "source": "native",
            "visual_type": str(slide.get("visual_type") or "broll"),
            "reason": "No valid NotebookLM Studio page is attached",
        }

    chart = slide.get("chart")
    has_chart = bool(isinstance(chart, dict) and chart.get("points"))
    chart_path = str(slide.get("chart_path") or "").strip()
    has_chart = has_chart or bool(chart_path and os.path.isfile(chart_path))
    if has_chart or str(slide.get("visual_type") or "").lower() in {"chart", "native"}:
        return {
            "path": None, "source": "native",
            "visual_type": str(slide.get("visual_type") or "native"),
            "reason": "Native chart/data visual takes priority",
        }

    layout_variant = resolve_story_layout_variant(slide)
    supported_layouts = {"comparison", "evidence", "process", "timeline", "quote", "metrics", "data"}
    if layout_variant not in supported_layouts:
        return {
            "path": None, "source": "native",
            "visual_type": str(slide.get("visual_type") or "broll"),
            "reason": "Scene layout is not suitable for a Studio side panel: " + str(layout_variant),
        }

    return {
        "path": studio_path,
        "source": "notebooklm_studio",
        "visual_type": "infographic",
        "reason": "No validated B-roll; matched Studio page is used as the scene visual",
    }


_RANGE_CHART_ZONE_COLORS = ("#38bdf8", "#4ade80", "#fbbf24", "#f87171", "#e879f9")


def _range_chart_markup(slide):
    """Render a cold-hot zone bar (e.g. MVRV ranges) as a chart graphic.

    The boundary numbers live ON the chart (axis labels), not in slide text
    cards: count_visible_numbers() excludes chart numbers from the 3-number
    slide cap, so a 4-zone teaching chart does not force content truncation.
    Returns "" when the slide carries no range_chart spec.
    """
    spec = slide.get("range_chart") or {}
    zones = [zone for zone in (spec.get("zones") or []) if isinstance(zone, dict)]
    boundaries = list(spec.get("boundaries") or [])
    if len(zones) < 2 or len(boundaries) < len(zones) - 1:
        return ""
    width = 100.0 / len(zones)
    segments = "".join(
        f'<div class="range-zone" style="width:{width:.2f}%;background:{_RANGE_CHART_ZONE_COLORS[index % len(_RANGE_CHART_ZONE_COLORS)]}">'
        f'<span class="range-zone-label">{html.escape(str(zone.get("label") or ""))}</span>'
        "</div>"
        for index, zone in enumerate(zones)
    )
    ticks = "".join(
        f'<span class="range-tick" style="left:{(index + 1) * width:.2f}%">{html.escape(str(value))}</span>'
        for index, value in enumerate(boundaries[:len(zones) - 1])
    )
    edge_left = str(spec.get("edge_left") or "").strip()
    edge_right = str(spec.get("edge_right") or "").strip()
    if edge_left:
        ticks += f'<span class="range-tick range-tick-edge-left">{html.escape(edge_left)}</span>'
    if edge_right:
        ticks += f'<span class="range-tick range-tick-edge-right">{html.escape(edge_right)}</span>'
    return (
        '<div class="range-chart">'
        f'<div class="range-bar">{segments}</div>'
        f'<div class="range-ticks">{ticks}</div>'
        "</div>"
    )


def _slide_html(slide, reveal_seconds, broll_path, page_label, slide_duration=12.0, coin_context=''):
    big = html.escape(slide["big"])
    overlay_text = html.escape(str(slide.get("overlay_text") or "").strip())
    emphasis_words = [
        html.escape(str(word).strip()) for word in (slide.get("emphasis_words") or [])
        if str(word).strip()
    ][:4]
    visual_overlay = (
        f'<div class="visual-overlay"><span>{overlay_text}</span>'
        + "".join(f'<b>{word}</b>' for word in emphasis_words)
        + '</div>'
        if overlay_text or emphasis_words else ""
    )
    visual_lines = slide.get("flow_steps") or slide.get("lines") or []
    coin_context_text = " ".join([str(slide.get("big") or ""), " ".join(visual_lines)])
    coin_badges = build_coin_badges_html(coin_context_text, fallback_text=coin_context)
    lines = dedupe_slide_lines(big, slide.get("flow_steps") or slide.get("lines") or [])
    # Choose a readable layout from actual rendered copy, not only the nominal layout.
    max_line_chars = max((len(str(line)) for line in lines), default=0)
    density_class = "content-dense" if len(lines) >= 4 or (len(lines) >= 3 and sum(len(str(line)) for line in lines) / len(lines) >= 24) else ""
    if max_line_chars >= 34:
        density_class = "content-long"
    metrics = slide.get("metrics") or []
    chart = slide.get("chart")
    # 不在正文旁插入 01/02 等裝飾序號，避免被誤認為內容殘留的孤立數字。
    line_markup = "".join(
        f'<div class="insight" data-i="{i}"><span>{html.escape(ln)}</span></div>'
        for i, ln in enumerate(lines)
    )
    metric_cards = []
    for metric_index, item in enumerate(metrics[:4]):
        reveal_at = (
            float(reveal_seconds[min(metric_index, len(reveal_seconds) - 1)])
            if reveal_seconds else 0.0
        )
        next_reveal = (
            float(reveal_seconds[metric_index + 1])
            if metric_index + 1 < len(reveal_seconds)
            else float(slide_duration)
        )
        card_life = max(0.5, float(slide_duration) - reveal_at + 0.15)
        metric_label_markup = (
            f'<div class="metric-label">{html.escape(item["label"])}</div>'
            if item.get("label") else ""
        )
        metric_cards.append(
            f'<div class="metric-card" data-reveal-index="{min(metric_index, len(reveal_seconds) - 1) if reveal_seconds else 0}">'
            f'{metric_label_markup}'
            f'<div class="metric-value">{html.escape(item["value"])}</div>'
            f'<div class="metric-detail">{html.escape(item["detail"])}</div>'
            '</div>'
        )
    metric_markup = "".join(metric_cards)
    metrics_section = f'<div class="metrics">{metric_markup}</div>' if metric_markup else ""
    chart_markup = ""
    if chart and chart.get("points"):
        max_value = max(abs(point["value"]) for point in chart["points"]) or 1.0
        bars = []
        for point in chart["points"]:
            width = max(3.0, min(100.0, abs(point["value"]) / max_value * 100))
            value_text = f'{point["value"]:,.2f}'.rstrip("0").rstrip(".")
            bars.append(
                '<div class="chart-row">'
                f'<div class="chart-label">{html.escape(point["label"])}</div>'
                f'<div class="chart-track"><div class="chart-bar {"negative" if point["value"] < 0 else "positive"}" '
                f'style="width:{width:.1f}%"></div></div>'
                f'<div class="chart-value">{value_text}{html.escape(chart.get("unit") or "")}</div>'
                '</div>'
            )
        chart_markup = (
            '<div class="chart-visual">'
            f'{"".join(bars)}'
            '</div>'
        )
    elif slide.get("chart_path") and os.path.isfile(slide.get("chart_path")):
        # Daily 的正式圖表沿用 Mini Story 圖表主視覺容器。
        chart_path = slide.get("chart_path")
        chart_mime, _ = mimetypes.guess_type(chart_path)
        chart_mime = chart_mime or "image/png"
        with open(chart_path, "rb") as chart_file:
            chart_data = base64.b64encode(chart_file.read()).decode("ascii")
        chart_markup = (
            '<div class="chart-visual chart-image">'
            f'<img alt="" src="data:{chart_mime};base64,{chart_data}">'
            '</div>'
        )
    else:
        # 沒有真實圖表資料就不顯示空白模板或固定提示字。
        chart_markup = ""
    chart_delay = float(reveal_seconds[0]) if reveal_seconds else 0.0
    chart_life = max(0.5, float(slide_duration) - chart_delay)
    range_chart_markup = _range_chart_markup(slide)
    if range_chart_markup:
        chart_markup += range_chart_markup
    if chart_markup:
        chart_markup = f'<div class="chart-timed" data-reveal-index="0">{chart_markup}</div>'
    reveal_json = json.dumps([round(x, 3) for x in reveal_seconds])
    notebooklm_slide_path = slide.get("notebooklm_slide_path")
    visual_asset = resolve_story_visual_asset(slide, broll_path)
    manual_assets = resolve_manual_visual_assets(slide)
    for manual in manual_assets:
        manual_path = str(manual.get("path") or "").strip()
        if not manual_path or not os.path.isfile(manual_path) or os.path.getsize(manual_path) <= 0:
            raise RuntimeError(
                "人工指定的視覺素材不存在或為空檔："
                + str(manual.get("id") or manual_path or "(missing path)")
            )
    if manual_assets:
        first_manual = manual_assets[0]
        manual_path = str(first_manual.get("path") or "").strip()
        manual_media_type = str(first_manual.get("media_type") or "").lower()
        if not manual_media_type:
            manual_media_type = "video" if os.path.splitext(manual_path)[1].lower() == ".mp4" else "image"
        visual_asset = {
            "path": manual_path,
            "source": "manual_visual_asset",
            "visual_type": "video" if manual_media_type == "video" else "photo",
            "reason": "Explicitly assigned episode assets take priority over automatic B-roll",
        }
    selected_visual_path = visual_asset["path"]
    visual_type = visual_asset["visual_type"]
    layout_variant = resolve_story_layout_variant(slide)
    scene_motion_attributes = build_scene_motion_attributes(slide)
    composition = str(slide.get("composition") or (
        "side_panel" if visual_type in {"photo", "infographic"}
        else "full_bleed"
    ))
    # Side-panel media is only selected when the editorial plan requests it,
    # except explicitly assigned manual assets which always receive their own
    # timed visual slot. Automatic B-roll remains active behind those slots.
    use_visual_panel = (
        bool(selected_visual_path) and (
            composition == "split_panel"
            or visual_asset["source"] in {"notebooklm_studio", "book_manual", "manual_visual_asset"}
        )
        and layout_variant in {"comparison", "evidence", "process", "timeline", "quote", "metrics", "data"}
        and (not chart_markup or visual_asset["source"] in {"book_manual", "manual_visual_asset"})
    )
    if manual_assets:
        manual_windows = []
        for manual in manual_assets:
            start_at = manual.get("start_seconds")
            if start_at is None:
                start_at = float(manual.get("start_fraction") or 0) * float(slide_duration)
            start_at = max(0.0, min(float(start_at), max(0.0, float(slide_duration) - 0.5)))
            display_duration = max(0.5, min(
                float(manual.get("duration_seconds") or 8),
                max(0.5, float(slide_duration) - start_at),
            ))
            manual_windows.append((
                start_at,
                start_at + display_duration,
                str(manual.get("position") or "right"),
                str(manual.get("id") or "unknown"),
            ))
        manual_windows.sort(key=lambda item: item[0])
        allowed_positions = {
            "right", "left", "left_wide", "right_wide",
            "full_background", "full_overlay",
        }
        requested_position = str(manual_windows[0][2] or "right")
        if requested_position not in allowed_positions:
            raise ValueError("不支援的人工素材版型：" + requested_position)
        if len({item[2] for item in manual_windows}) > 1:
            raise ValueError("同一幕的多筆人工素材必須使用相同畫面版型")
        for previous, current in zip(manual_windows, manual_windows[1:]):
            if current[0] < previous[1] - 0.05:
                raise ValueError(
                    "同一幕的人工素材顯示時間重疊：" + previous[3] + " / " + current[3]
                )
        panel_items = []
        for manual_index, manual in enumerate(manual_assets):
            manual_path = str(manual.get("path") or "").strip()
            manual_media_type = str(manual.get("media_type") or "").lower()
            if not manual_media_type:
                manual_media_type = "video" if os.path.splitext(manual_path)[1].lower() == ".mp4" else "image"
            panel = build_visual_panel_markup(
                manual_path,
                title=manual.get("title") or slide.get("visual_prompt") or slide.get("visual_query") or big,
                visual_type="video" if manual_media_type == "video" else "photo",
                show_caption=False,
                motion=manual.get("motion") or "",
                source_start_seconds=manual.get("source_start_seconds", 0),
                source_end_seconds=manual.get("source_end_seconds"),
            )
            start_at = manual.get("start_seconds")
            if start_at is None:
                start_at = float(manual.get("start_fraction") or 0) * float(slide_duration)
            start_at = max(0.0, min(float(start_at), max(0.0, float(slide_duration) - 0.5)))
            duration = max(0.5, min(
                float(manual.get("duration_seconds") or 8),
                max(0.5, float(slide_duration) - start_at),
            ))
            classes = ["book-manual-image-window"]
            if manual.get("position") == "left":
                classes.append("book-manual-image--left")
            if manual.get("fit") == "cover":
                classes.append("book-manual-fit-cover")
            style = (
                f"animation:bookManualImageWindow {duration:.3f}s linear "
                f"{float(start_at):.3f}s both;z-index:{10 + manual_index};"
            )
            panel = panel.replace(
                '<aside class="visual-panel',
                '<aside class="visual-panel ' + " ".join(classes)
                + f'" data-window-start="{float(start_at):.3f}" data-window-end="{float(start_at + duration):.3f}" style="' + style + '"',
                1,
            )
            panel_items.append(panel)
        visual_panel_markup = (
            '<div class="visual-panel manual-visual-stack">' + "".join(panel_items) + '</div>'
        )
    else:
        visual_panel_markup = (
            build_visual_panel_markup(
                selected_visual_path,
                title=slide.get("visual_prompt") or slide.get("visual_query") or big,
                visual_type=visual_type,
                show_caption=False,
                motion=(
                    slide.get("notebooklm_motion") if visual_asset["source"] == "notebooklm_studio" else ""
                ),
            )
            if use_visual_panel else ""
        )
    background_markup = (
        _broll_background_html(broll_path)
        if broll_path and (not visual_panel_markup or visual_asset["source"] in {"book_manual", "manual_visual_asset"}) else ""
    )
    content_markup = f"""<div class="content">
    <div class="headline"><div class="big">{big}</div></div>
    {metrics_section}
    <div class="lower">
      {chart_markup}
      <div class="insights">{line_markup}</div>
    </div>
  </div>"""
    if visual_panel_markup:
        composition_position = str(manual_assets[0].get("position") or "right") if manual_assets else "right"
        if composition_position not in {
            "right", "left", "left_wide", "right_wide", "full_background", "full_overlay"
        }:
            composition_position = "right"
        # P 輪：全幅釘選影片窗口結束秒數寫進 CSS 變數，.metrics／.lower
        # 延到該時間才淡入（窗口內只留標題列，影片全幅可見）。
        _pinned_until_style = ""
        if composition_position == "full_background" and manual_assets:
            try:
                _pinned_until = float((manual_windows or [[0.0, 8.0]])[0][1])
                _pinned_until_style = f' style="--pinned-until:{_pinned_until:.3f}s"'
            except (TypeError, ValueError, IndexError):
                _pinned_until_style = ""
        composition_markup = (
            '<div class="story-composition story-composition--' + composition_position
            + '"' + _pinned_until_style
            + '"><div class="story-composition__content">'
            + content_markup + '</div>' + visual_panel_markup + '</div>'
        )
    else:
        composition_markup = content_markup
    return f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<style>
{VISUAL_PANEL_CSS}
{CINEMATIC_STORY_CSS}
@page {{ margin: 0; }}
* {{ box-sizing: border-box; }}
html, body {{ margin:0; padding:0; width:{MAIN_W}px; height:{MAIN_H}px; overflow:hidden; background:#050914; }}
.stage {{ position:relative; width:{MAIN_W}px; height:{MAIN_H}px; overflow:hidden; background:radial-gradient(100% 100% at 50% 0%,#142746 0%,#091426 48%,#050914 100%); font-family:"Noto Sans CJK TC","Noto Sans CJK","Microsoft JhengHei",sans-serif; }}
.stage::before {{ content:""; position:absolute; inset:0; z-index:1; pointer-events:none; background:linear-gradient(135deg,rgba(7,17,34,.22),rgba(7,17,34,.08)); }}
.broll {{ position:absolute; inset:0; width:100%; height:100%; object-fit:cover; z-index:0; opacity:1; }}
.broll-image {{ animation:visualPanelDrift 9s ease-in-out infinite alternate; }}
.stage.has-broll > .content {{ opacity:1; transition:opacity .45s ease; }}
.stage.has-broll.broll-playing > .content,
.stage.has-broll.broll-playing > .coin-dock,
.stage.has-broll.broll-playing > .visual-overlay {{ opacity:0; }}
.dark-mask {{ display:none; }}
.coin-dock {{ position:absolute; top:24px; right:34px; z-index:8; display:flex; gap:10px; align-items:center; padding:8px 12px; border-radius:999px; background:rgba(5,12,25,.82); border:1px solid rgba(255,255,255,.22); }}
.coin-badge {{ display:flex; flex-direction:column; align-items:center; gap:3px; color:#fff; font-size:15px; font-weight:900; }}
.coin-badge img {{ width:54px; height:54px; object-fit:contain; }}
.visual-overlay {{ position:absolute; left:5%; bottom:21%; z-index:7; display:flex; align-items:center; gap:10px; max-width:80%; flex-wrap:wrap; }}
.visual-overlay span {{ padding:8px 14px; border-radius:12px; background:rgba(2,8,23,.92); border:1px solid rgba(125,211,252,.65); color:#e0f2fe; font-size:20px; font-weight:900; }}
.visual-overlay b {{ padding:7px 12px; border-radius:10px; background:rgba(245,158,11,.95); color:#111827; font-size:18px; font-weight:900; }}
.stage > .content {{ position:absolute; z-index:3; left:5% !important; right:5% !important; top:2% !important; width:90% !important; height:auto; max-height:78% !important; overflow:visible; padding:30px 36px; display:flex; flex-direction:column; gap:18px; border:1px solid rgba(148,180,220,.24); border-radius:24px; background:rgba(10,25,46,.94); box-shadow:0 18px 48px rgba(0,0,0,.34); }}
.story-composition {{ position:absolute; z-index:3; left:5%; right:5%; top:2%; width:90%; height:76%; display:grid; grid-template-columns:minmax(0,1.25fr) minmax(280px,.75fr); gap:22px; transition:grid-template-columns .35s ease, gap .35s ease; }}
.story-composition__content {{ min-width:0; min-height:0; overflow:hidden; }}
.story-composition__content > .content {{ position:relative; left:auto !important; right:auto !important; top:auto !important; width:100% !important; height:100%; max-height:none !important; overflow:hidden; padding:28px 30px; }}
.story-composition .visual-panel {{ min-height:0; border-radius:22px; overflow:hidden; transition:opacity .3s ease; }}
.story-composition--media-idle:not(.story-composition--full_background):not(.story-composition--full_overlay) {{ grid-template-columns:minmax(0,1fr) 0px !important; gap:0px !important; }}
.story-composition--media-idle.story-composition--left,
.story-composition--media-idle.story-composition--left_wide {{ grid-template-columns:0px minmax(0,1fr) !important; gap:0px !important; }}
.story-composition--media-idle:not(.story-composition--full_background):not(.story-composition--full_overlay) > .manual-visual-stack {{ opacity:0 !important; pointer-events:none; border:0 !important; box-shadow:none !important; background:transparent !important; }}
.story-composition--left {{ grid-template-columns:minmax(280px,.75fr) minmax(0,1.25fr); }}
.story-composition--left > .manual-visual-stack {{ grid-column:1; grid-row:1; }}
.story-composition--left > .story-composition__content {{ grid-column:2; grid-row:1; }}
.story-composition--left_wide {{ grid-template-columns:minmax(0,1.15fr) minmax(280px,.85fr); }}
.story-composition--left_wide > .manual-visual-stack {{ grid-column:1; grid-row:1; }}
.story-composition--left_wide > .story-composition__content {{ grid-column:2; grid-row:1; }}
.story-composition--right_wide {{ grid-template-columns:minmax(280px,.85fr) minmax(0,1.15fr); }}
.story-composition--full_background,.story-composition--full_overlay {{ display:block; left:0;right:0;top:0;width:100%;height:100%; }}
.story-composition--full_background > .manual-visual-stack,.story-composition--full_overlay > .manual-visual-stack {{ position:absolute!important;inset:0!important;width:100%!important;height:100%!important;border-radius:0!important; }}
.story-composition--full_background > .story-composition__content {{ position:absolute;z-index:2;left:5%;right:5%;top:7%;bottom:24%;padding:0;background:transparent;border:0;box-shadow:none; }}
/* P 輪：全幅釘選影片窗口內只留標題列——.metrics／.lower（卡片、圖表、重點）
   延到 --pinned-until（影片窗口結束）才淡入；舊版是不透明底板從開場就
   蓋住影片（O 輪宣稱 95 秒只看得見約 24 秒）。 */
.story-composition--full_background .metrics,.story-composition--full_background .lower {{ opacity:0;animation:pinnedSlideBodyIn .45s linear var(--pinned-until,8s) both; }}
@keyframes pinnedSlideBodyIn {{ from {{ opacity:0; }} to {{ opacity:1; }} }}
.story-composition--full_background .story-composition__content > .content {{ background:transparent!important;border:0!important;box-shadow:none!important; }}
.story-composition--full_overlay > .manual-visual-stack {{ z-index:4;opacity:.34; }}
.story-composition--full_overlay > .story-composition__content {{ position:absolute;z-index:5;left:5%;right:5%;top:5%;bottom:24%;padding:0;background:rgba(5,14,27,.26);border:1px solid rgba(255,255,255,.12);border-radius:20px; }}
.story-composition--full_overlay .story-composition__content > .content {{ background:rgba(5,14,27,.42)!important;border:0!important;box-shadow:none!important; }}
.headline {{ display:flex; align-items:flex-start; gap:16px; min-width:0; }}
.big {{ min-width:0; color:#fff; font-size:clamp(68px,4.1vw,82px); font-weight:900; animation:none !important; opacity:1 !important; line-height:1.13; letter-spacing:.2px; max-width:100%; overflow-wrap:anywhere; text-shadow:0 3px 16px rgba(0,0,0,.55); }}
.metrics {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(230px,1fr)); gap:14px; min-height:0; }}
.metric-card {{ min-width:0; padding:18px 20px; border:1px solid rgba(148,180,220,.30); border-radius:16px; background:rgba(15,38,66,.96); opacity:0; visibility:hidden; transform:translateY(10px); transition:opacity .35s ease,transform .35s ease; }}
.metric-card.is-revealed {{ opacity:1; visibility:visible; transform:translateY(0); }}
.metric-label {{ color:#a9c0dd; font-size:21px; font-weight:700; }}
.metric-value {{ margin-top:8px; color:#fbbf24; font-size:clamp(52px,3.4vw,64px); font-weight:900; line-height:1.08; overflow-wrap:anywhere; }}
.metric-detail {{ margin-top:8px; color:#e0e8f3; font-size:19px; line-height:1.32; }}
.lower {{ display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:16px; flex:1; min-height:0; }}
.chart-timed {{ min-width:0; min-height:0; opacity:0; visibility:hidden; transform:translateY(10px); transition:opacity .4s ease,transform .4s ease; }}
.chart-timed.is-revealed {{ opacity:1; visibility:visible; transform:translateY(0); }}
.chart-visual {{ height:100%; min-height:150px; padding:18px 20px; border:1px solid rgba(148,180,220,.28); border-radius:16px; background:rgba(8,21,40,.96); }}
.chart-visual.chart-image {{ display:flex; align-items:center; justify-content:center; padding:8px; overflow:hidden; }}
.chart-visual.chart-image img {{ display:block; width:100%; height:100%; max-width:100%; max-height:100%; object-fit:contain; }}
.chart-row {{ display:grid; grid-template-columns:minmax(90px,.8fr) minmax(120px,1.6fr) minmax(80px,.6fr); gap:12px; align-items:center; margin:16px 0; }}
.chart-label {{ color:#d8e3f1; font-size:19px; overflow-wrap:anywhere; }}
.chart-track {{ height:18px; border-radius:20px; background:rgba(148,163,184,.2); overflow:hidden; }}
.chart-bar {{ height:100%; border-radius:20px; background:linear-gradient(90deg,#38bdf8,#fbbf24); }}
.chart-bar.negative {{ background:linear-gradient(90deg,#fb7185,#be123c); }}
.chart-value {{ color:#fbbf24; font-size:20px; font-weight:900; text-align:right; }}
.insights {{ display:grid; grid-template-columns:minmax(0,1fr); gap:12px; min-width:0; align-content:start; }}
.insight {{ display:block; box-sizing:border-box; min-width:0; width:100%; max-width:100%; padding:14px 18px; border:1px solid rgba(148,180,220,.30); border-radius:15px; background:rgba(13,32,56,.96); color:#e8eef7; font-size:clamp(34px,2.25vw,42px); font-weight:750; line-height:1.3; text-shadow:0 2px 12px rgba(0,0,0,.98); opacity:0; visibility:hidden; transform:translateY(8px); transition:opacity .35s ease,transform .35s ease,border-color .35s ease; overflow-wrap:anywhere; word-break:break-all; white-space:normal; }}
.insight > span {{ display:block; box-sizing:border-box; width:100%; min-width:0; max-width:100%; white-space:normal !important; overflow-wrap:anywhere !important; word-break:break-all !important; }}
.insight.active, .insight.done {{ opacity:1; visibility:visible; transform:translateY(0); }}
.insight.active {{ border-color:rgba(251,191,36,.78); background:rgba(31,47,67,.98); box-shadow:inset 5px 0 0 #fbbf24; }}
.insight.done {{ opacity:.72 !important; visibility:visible !important; }}
.insight-index {{ flex:0 0 36px; color:#fbbf24; font-size:19px; }}
.layout-comparison .lower:not(:has(.chart-timed)) {{ display:block; }}
.layout-comparison .insights {{ grid-template-columns:repeat(2,minmax(0,1fr)); align-items:stretch; }}
.layout-comparison .insight {{ min-height:118px; }}
.layout-process .lower:not(:has(.chart-timed)) {{ display:block; }}
.layout-process .insights {{ grid-template-columns:repeat(3,minmax(0,1fr)); align-items:stretch; }}
.layout-process .insight {{ min-height:130px; border-top:4px solid #38bdf8; }}
.layout-timeline .lower:not(:has(.chart-timed)) {{ display:block; }}
.layout-timeline .insights {{ grid-template-columns:1fr; }}
.layout-timeline .insight {{ border-left:5px solid #38bdf8; border-radius:4px 14px 14px 4px; }}
.layout-data .lower {{ grid-template-columns:minmax(0,1.2fr) minmax(0,.8fr); }}
.layout-data .chart-visual {{ border-color:rgba(56,189,248,.4); }}
.layout-metrics .metrics {{ grid-template-columns:repeat(2,minmax(0,1fr)); }}
.layout-metrics .metric-card {{ border-left:5px solid #fbbf24; }}
.layout-evidence .lower:not(:has(.chart-timed)) {{ display:block; }}
.layout-evidence .insights {{ grid-template-columns:repeat(2,minmax(0,1fr)); }}
.layout-quote .big {{ max-width:88%; }}

/* Editorial motion upgrade: each layout has its own visual grammar rather than
   re-skinning the same stack of rounded cards. All reveals remain tied to speech. */
.layout-quote.stage > .content {{
  justify-content:center; padding:54px 72px;
  background:radial-gradient(ellipse at 12% 18%,rgba(56,189,248,.20),transparent 48%),
             linear-gradient(135deg,rgba(6,18,36,.97),rgba(17,35,62,.96));
  border-left:8px solid #fbbf24;
}}
.layout-quote .headline {{ position:relative; }}
.layout-quote .headline::before {{
  content:"“"; position:absolute; left:-34px; top:-70px; color:rgba(251,191,36,.30);
  font-family:Georgia,serif; font-size:190px; line-height:1; pointer-events:none;
}}
.layout-quote .big {{ max-width:100%; font-size:clamp(76px,5.2vw,108px); line-height:1.12; }}
.layout-quote .insights {{ grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); }}
.layout-quote .insight {{ border:0; border-bottom:2px solid rgba(56,189,248,.5); border-radius:0; background:linear-gradient(90deg,rgba(56,189,248,.13),transparent); }}

.layout-evidence.stage > .content {{
  background:radial-gradient(ellipse at 85% 12%,rgba(251,191,36,.14),transparent 42%),
             linear-gradient(145deg,rgba(8,22,42,.97),rgba(11,31,54,.96));
}}
.layout-evidence .lower:not(:has(.chart-timed)) {{ display:block; }}
.layout-evidence .insights {{ grid-template-columns:repeat(2,minmax(0,1fr)); gap:18px 24px; }}
.layout-evidence .insight {{
  min-height:126px; display:flex; align-items:center; padding:22px 26px;
  border:0; border-left:6px solid #38bdf8; border-radius:4px 18px 18px 4px;
  background:linear-gradient(105deg,rgba(23,61,91,.96),rgba(9,25,46,.78));
  box-shadow:0 14px 30px rgba(0,0,0,.22);
}}
.layout-evidence .insight:nth-child(even) {{ margin-top:24px; border-left-color:#fbbf24; }}
.layout-evidence .insight.active {{ animation:evidenceLift .62s cubic-bezier(.16,1,.3,1) both; }}

.layout-comparison .lower:not(:has(.chart-timed)) {{ display:block; }}
.layout-comparison .insights {{ grid-template-columns:repeat(2,minmax(0,1fr)); gap:24px; position:relative; }}
.layout-comparison .insights::before {{
  content:"VS"; position:absolute; z-index:4; left:50%; top:50%; transform:translate(-50%,-50%);
  display:grid; place-items:center; width:74px; height:74px; border-radius:50%;
  border:4px solid #071426; background:#fbbf24; color:#101827; font-size:25px; font-weight:1000;
  box-shadow:0 0 0 2px rgba(251,191,36,.65),0 10px 28px rgba(0,0,0,.45);
}}
.layout-comparison .insight {{ min-height:180px; display:flex; align-items:center; padding:28px 34px; font-size:clamp(36px,2.5vw,48px); }}
.layout-comparison .insight:nth-child(odd) {{ margin-right:18px; border:2px solid rgba(56,189,248,.58); background:linear-gradient(135deg,rgba(8,75,108,.88),rgba(10,27,49,.96)); }}
.layout-comparison .insight:nth-child(even) {{ margin-left:18px; border:2px solid rgba(251,113,133,.55); background:linear-gradient(135deg,rgba(103,35,54,.72),rgba(29,24,43,.96)); }}
.layout-comparison .insight.active {{ box-shadow:0 0 34px rgba(251,191,36,.28); }}

.layout-process .lower:not(:has(.chart-timed)) {{ display:block; }}
.layout-process .insights {{ grid-template-columns:repeat(3,minmax(0,1fr)); gap:22px; align-items:stretch; }}
.layout-process .insight {{
  position:relative; min-height:190px; display:flex; align-items:center;
  padding:28px 24px; border:1px solid rgba(56,189,248,.42);
  border-top:6px solid #38bdf8; border-radius:20px 20px 8px 8px;
  background:linear-gradient(160deg,rgba(16,52,80,.96),rgba(7,20,39,.98));
}}
.layout-process .insight:not(:last-child)::after {{
  content:"➜"; position:absolute; right:-28px; top:50%; z-index:5;
  color:#fbbf24; font-size:32px; font-weight:900; opacity:.9;
}}
.layout-process .insight.active {{ border-top-color:#fbbf24; box-shadow:0 18px 40px rgba(56,189,248,.16); }}

.layout-timeline .lower:not(:has(.chart-timed)) {{ display:block; }}
.layout-timeline .insights {{
  position:relative; display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr));
  gap:18px; align-items:stretch; padding-top:34px;
}}
.layout-timeline .insights::before {{
  content:""; position:absolute; left:4%; right:4%; top:13px; height:4px;
  background:linear-gradient(90deg,#38bdf8,#fbbf24,#fb7185); border-radius:8px;
}}
.layout-timeline .insight {{
  position:relative; min-height:150px; padding:28px 20px 20px;
  border:1px solid rgba(125,211,252,.32); border-top:4px solid #38bdf8;
  border-radius:4px 4px 18px 18px; background:rgba(8,25,46,.92);
}}
.layout-timeline .insight::before {{
  content:""; position:absolute; top:-42px; left:22px; width:18px; height:18px;
  border:4px solid #071426; border-radius:50%; background:#38bdf8;
  box-shadow:0 0 0 2px rgba(56,189,248,.55);
}}
.layout-timeline .insight.active {{ border-top-color:#fbbf24; box-shadow:0 0 28px rgba(251,191,36,.18); }}
.layout-timeline .insight.active::before {{ background:#fbbf24; transform:scale(1.35); }}

.layout-data .chart-visual {{ overflow:hidden; position:relative; background:radial-gradient(ellipse at 10% 0%,rgba(56,189,248,.18),transparent 55%),rgba(8,21,40,.96); }}
.layout-data .chart-bar {{ transform-origin:left center; animation:chartGrow 1.05s cubic-bezier(.16,1,.3,1) both; }}
.layout-data .chart-row:nth-child(2) .chart-bar {{ animation-delay:.12s; }}
.layout-data .chart-row:nth-child(3) .chart-bar {{ animation-delay:.24s; }}
.layout-data .chart-row:nth-child(4) .chart-bar {{ animation-delay:.36s; }}
.layout-metrics .metrics {{ grid-template-columns:repeat(2,minmax(0,1fr)); }}
.layout-metrics .metric-card {{ position:relative; overflow:hidden; border:1px solid rgba(251,191,36,.35); border-left:6px solid #fbbf24; background:linear-gradient(145deg,rgba(34,54,79,.98),rgba(8,22,42,.98)); }}
.layout-metrics .metric-card:first-child {{ grid-row:span 2; display:flex; flex-direction:column; justify-content:center; }}
.layout-metrics .metric-card:first-child .metric-value {{ font-size:clamp(72px,5.2vw,104px); }}
.layout-metrics .metric-card::after {{
  content:""; position:absolute; width:180px; height:180px; right:-80px; bottom:-100px;
  border:2px solid rgba(56,189,248,.22); border-radius:50%; box-shadow:0 0 0 18px rgba(56,189,248,.04),0 0 0 38px rgba(56,189,248,.025);
}}
@keyframes chartGrow {{ from {{ transform:scaleX(.02); filter:brightness(1.8); }} to {{ transform:scaleX(1); filter:brightness(1); }} }}
@keyframes evidenceLift {{ 0% {{ transform:translateY(18px) scale(.97); }} 70% {{ transform:translateY(-4px) scale(1.015); }} 100% {{ transform:translateY(0) scale(1); }} }}
.fit-compact.stage > .content {{ gap:12px; padding:24px 28px; }}
.fit-compact .story-composition__content > .content {{ gap:12px; padding:18px 20px; }}
.fit-compact .insight {{ padding:10px 14px; font-size:clamp(24px,1.5vw,30px); }}
.fit-dense.stage > .content,
.fit-dense .story-composition__content > .content {{ gap:6px !important; padding:10px 14px !important; }}
.fit-dense .headline {{ gap:8px; }}
.fit-dense .big {{ line-height:1.02 !important; letter-spacing:0 !important; }}
.fit-dense .lower {{ gap:6px !important; }}
.fit-dense .insights {{ gap:4px !important; }}
.fit-dense .insight {{ min-height:0 !important; padding:5px 8px !important; line-height:1.08 !important; }}
.fit-dense .metrics {{ gap:6px !important; }}
.fit-dense .metric-card {{ padding:7px 9px !important; }}
.fit-dense .metric-detail {{ line-height:1.15 !important; }}
.fit-dense .chart-visual {{ min-height:90px !important; padding:7px 9px !important; }}
.fit-dense .chart-row {{ margin:7px 0 !important; }}
@media (prefers-reduced-motion: reduce) {{
  .insight,.metric-card,.chart-timed {{ transition:none !important; transform:none !important; }}
}}
{MOTION_CSS}
/* Final text-layout guard: keep this AFTER shared motion CSS so animation styles
   cannot silently restore nowrap/fixed-width behavior on flex children. */
.stage .insights {{ min-width:0!important; max-width:100%!important; overflow:visible!important; }}
.stage .insight {{
  min-width:0!important; max-width:100%!important; height:auto!important;
  white-space:normal!important; overflow-wrap:anywhere!important;
  word-break:normal!important; line-height:1.32!important;
}}
.stage .insight > span {{
  display:block!important; flex:1 1 100%!important;
  width:100%!important; min-width:0!important; max-width:100%!important;
  white-space:normal!important; overflow-wrap:anywhere!important;
  word-break:break-word!important;
}}
.stage.layout-comparison .insights {{
  gap:clamp(22px,2.4vw,44px)!important;
  align-content:center!important; align-items:stretch!important;
}}
.stage.layout-comparison .insight {{
  min-height:0!important; height:auto!important; align-self:stretch!important;
  justify-content:center!important; padding:clamp(22px,2vw,38px)!important;
  font-size:clamp(30px,2.1vw,42px)!important;
}}
.stage.layout-comparison .insights::after {{ pointer-events:none; }}
.stage.layout-timeline .insights {{
  grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr))!important;
  gap:24px 30px!important; align-content:center!important;
  padding-top:48px!important; background:none!important;
}}
.stage.layout-timeline .insights::before {{ top:18px!important; }}
.stage.layout-timeline .insight {{
  min-height:0!important; height:auto!important;
  padding:24px 22px!important; border:0!important;
  border-left:4px solid #38bdf8!important;
  background:linear-gradient(90deg,rgba(8,75,108,.42),rgba(8,21,40,.16))!important;
}}
.stage.layout-timeline .insight::before {{ top:-38px!important; }}
.stage.layout-process .insights {{
  grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr))!important;
}}
.stage.layout-evidence .insights {{
  grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr))!important;
}}
/* Repeatable semantic layouts get controlled composition variations to avoid
   consecutive identical two-card / four-node screens. */
.stage.layout-comparison.layout-variant-1 .insights {{
  grid-template-columns:1fr!important; max-width:88%; margin:0 auto;
}}
.stage.layout-comparison.layout-variant-1 .insights::after {{ display:none!important; }}
.stage.layout-comparison.layout-variant-1 .insight {{
  min-height:0!important; border:0!important; border-left:6px solid #38bdf8!important;
  background:linear-gradient(90deg,rgba(8,75,108,.48),transparent)!important;
}}
.stage.layout-comparison.layout-variant-1 .insight:nth-child(even) {{
  border-left-color:#fb7185!important; background:linear-gradient(90deg,rgba(103,35,54,.42),transparent)!important;
}}
.stage.layout-comparison.layout-variant-2 .insights::after {{
  width:54px!important; height:54px!important; font-size:20px!important;
}}
.stage.layout-timeline.layout-variant-1 .insights {{
  grid-template-columns:1fr!important; max-width:88%; margin:0 auto;
}}
.stage.layout-timeline.layout-variant-2 .insights {{
  grid-template-columns:repeat(2,minmax(0,1fr))!important;
}}
/* Dense/long Chinese copy uses a single readable column instead of shrinking into cards. */
.stage.content-dense .insights,
.stage.content-long .insights {{
  grid-template-columns:minmax(0,1fr)!important;
  max-width:100%!important;
  gap:clamp(12px,1.2vw,22px)!important;
}}
.stage.content-dense .insight,
.stage.content-long .insight {{
  min-height:0!important;
  height:auto!important;
  padding:clamp(16px,1.35vw,26px) clamp(18px,1.6vw,30px)!important;
  font-size:clamp(30px,2.05vw,40px)!important;
  line-height:1.28!important;
  overflow:visible!important;
}}
.stage.content-long .insight > span {{
  overflow-wrap:anywhere!important;
  word-break:normal!important;
}}
</style></head>
<body>
<div class="stage {' '.join(class_name for class_name in (f'layout-{layout_variant}', f'layout-variant-{(int(page_label) - 1) % 3 if str(page_label).isdigit() else 0}', density_class, 'has-broll' if background_markup else '') if class_name)}" {scene_motion_attributes} style="--slide-duration:{max(0.1, float(slide_duration)):.3f}s;">
  {background_markup}
  {coin_badges}
  {visual_overlay}
  {composition_markup}
</div>
<script>
(function () {{
  const nodes = Array.prototype.slice.call(document.querySelectorAll(".insight"));
  const metrics = Array.prototype.slice.call(document.querySelectorAll(".metric-card"));
  const charts = Array.prototype.slice.call(document.querySelectorAll(".chart-timed"));
  const times = {reveal_json};
  const duration = {max(0.1, float(slide_duration)):.3f};
  let start = null;
  // Only video elements expose pause()/playing; photo B-roll uses CSS camera motion.
  const broll = document.querySelector("video.broll");
  const stage = document.querySelector(".stage");
  if (broll && stage) {{
    // H7（Mo 2026-12-12）：B-roll 不循環——短片播完停在最後一幀，仍留在
    // 畫面上當連續場景，不消失、也不重播。蓋不滿時長的影片由呼叫端改用
    // 照片動態推鏡，不在這裡用 loop 湊滿。
    broll.loop = false;
    broll.addEventListener("playing", () => stage.classList.add("broll-playing"), {{ once: true }});
    broll.addEventListener("error", () => {{
      stage.classList.add("broll-unavailable");
      broll.style.display = "none";
    }}, {{ once: true }});
  }}
  const composition = document.querySelector(".story-composition");
  const manualWindows = Array.prototype.slice.call(document.querySelectorAll(".book-manual-image-window"));
  function apply(elapsed) {{
    let active = -1;
    for (let i = 0; i < times.length; i++) if (elapsed >= times[i]) active = i;
    for (let i = 0; i < nodes.length; i++) {{
      nodes[i].classList.remove("active", "done");
      if (i < active) nodes[i].classList.add("done");
      else if (i === active) nodes[i].classList.add("active");
    }}
    metrics.forEach((node) => {{
      const index = Number(node.dataset.revealIndex || 0);
      node.classList.toggle("is-revealed", elapsed >= (times[index] || 0));
    }});
    charts.forEach((node) => {{
      const index = Number(node.dataset.revealIndex || 0);
      node.classList.toggle("is-revealed", elapsed >= (times[index] || 0));
    }});
    // 素材未進場或已播完時動態收合側欄，讓投影片內容平滑延展至全寬，不留空方框。
    if (composition && manualWindows.length > 0 && elapsed >= 0) {{
      const anyActive = manualWindows.some((node) => {{
        const s = Number(node.dataset.windowStart || 0);
        const e = Number(node.dataset.windowEnd || 0);
        return elapsed >= s - 0.12 && elapsed <= e + 0.12;
      }});
      composition.classList.toggle("story-composition--media-idle", !anyActive);
    }}
  }}
  function tick(now) {{
    if (start === null) return;
    const elapsed = (now - start) / 1000 * (window.__slideTimeScale || 1);
    apply(elapsed);
    if (elapsed < duration) requestAnimationFrame(tick);
  }}
  apply(-1);
  window.startRevealTimeline = function () {{
    if (start !== null) return;
    start = performance.now();
    requestAnimationFrame(tick);
  }};
}})();
</script>
<script>{build_motion_script(slide_duration, "story", slide.get("motion") or "auto", slide.get("transition") or "auto", index=page_label)}</script>
</body></html>"""
