"""HTML composition for Mini Story slides and their timed overlays."""

import base64
import html
import json
import mimetypes
import os
import re

import media_engine
from media.slide_motion import MOTION_CSS, build_motion_script
from media.crypto_visuals import build_coin_badges_html
from media.visual_composition import VISUAL_PANEL_CSS, build_visual_panel_markup


MAIN_W = media_engine.MAIN_VIDEO_WIDTH
MAIN_H = media_engine.MAIN_VIDEO_HEIGHT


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
    """Remove visual copy that repeats the headline without changing narration."""
    def key(value):
        return "".join(ch.casefold() for ch in str(value or "") if ch.isalnum())

    headline = key(title)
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
        kept.append(text)
    return kept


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
    if chart_markup:
        chart_markup = f'<div class="chart-timed" data-reveal-index="0">{chart_markup}</div>'
    reveal_json = json.dumps([round(x, 3) for x in reveal_seconds])
    visual_type = str(slide.get("visual_type") or "broll")
    layout_variant = resolve_story_layout_variant(slide)
    composition = str(slide.get("composition") or (
        "side_panel" if visual_type in {"photo", "infographic"}
        else "full_bleed"
    ))
    use_visual_panel = (
        bool(broll_path) and composition in {"side_panel", "split_panel"}
        and not chart_markup
    )
    visual_panel_markup = (
        build_visual_panel_markup(
            broll_path,
            title=slide.get("visual_prompt") or slide.get("visual_query") or big,
            visual_type=visual_type,
            show_caption=False,
        )
        if use_visual_panel else ""
    )
    background_markup = (
        _broll_background_html(broll_path)
        if broll_path and not visual_panel_markup else ""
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
        composition_markup = (
            '<div class="story-composition"><div class="story-composition__content">'
            + content_markup + '</div>' + visual_panel_markup + '</div>'
        )
    else:
        composition_markup = content_markup
    return f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<style>
{VISUAL_PANEL_CSS}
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
.story-composition {{ position:absolute; z-index:3; left:5%; right:5%; top:2%; width:90%; height:76%; display:grid; grid-template-columns:minmax(0,1.25fr) minmax(280px,.75fr); gap:22px; }}
.story-composition__content {{ min-width:0; min-height:0; overflow:hidden; }}
.story-composition__content > .content {{ position:relative; left:auto !important; right:auto !important; top:auto !important; width:100% !important; height:100%; max-height:none !important; overflow:hidden; padding:28px 30px; }}
.story-composition .visual-panel {{ min-height:0; border-radius:22px; overflow:hidden; }}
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
</style></head>
<body>
<div class="stage layout-{layout_variant}{' has-broll' if background_markup else ''}" style="--slide-duration:{max(0.1, float(slide_duration)):.3f}s;">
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
    let brollDismissed = false;
    const hideBroll = () => {{
      if (brollDismissed) return;
      brollDismissed = true;
      stage.classList.remove("broll-playing");
      broll.style.opacity = "0";
      window.setTimeout(() => broll.pause(), 700);
    }};
    broll.addEventListener("playing", () => stage.classList.add("broll-playing"), {{ once: true }});
    broll.addEventListener("ended", hideBroll, {{ once: true }});
    broll.addEventListener("error", hideBroll, {{ once: true }});
    window.setTimeout(hideBroll, Math.min(4200, Math.max(1800, duration * 1000 * 0.32)));
  }}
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
<script>{build_motion_script(slide_duration, "story", slide.get("motion") or "auto", slide.get("transition") or "fade")}</script>
</body></html>"""
