"""HTML composition for Mini Story slides and their timed overlays."""

import base64
import html
import json
import os

import media_engine
from media.slide_motion import MOTION_CSS, build_motion_script
from media.crypto_visuals import build_coin_badges_html
from media.visual_composition import VISUAL_PANEL_CSS, build_visual_panel_markup


MAIN_W = media_engine.MAIN_VIDEO_WIDTH
MAIN_H = media_engine.MAIN_VIDEO_HEIGHT


def _broll_background_html(broll_path):
    """將 Pixabay MP4 內嵌為 data URI，避開 Playwright set_content 的 file:// 權限限制。"""
    if not broll_path:
        return ""
    if not os.path.isfile(broll_path) or os.path.getsize(broll_path) < 1024:
        raise RuntimeError(f"Pixabay 素材不存在或檔案異常：{broll_path}")
    with open(broll_path, "rb") as handle:
        encoded = base64.b64encode(handle.read()).decode("ascii")
    return (
        '<video class="broll" autoplay muted playsinline preload="auto" '
        f'src="data:video/mp4;base64,{encoded}"></video>'
        '<div class="dark-mask"></div>'
    )


def resolve_story_layout_variant(slide):
    """Return the actual Mini Story composition variant used by the HTML renderer."""
    slide = slide if isinstance(slide, dict) else {}
    lines = slide.get("flow_steps") or slide.get("lines") or []
    metrics = slide.get("metrics") or []
    chart = slide.get("chart")
    layout_hint = str(slide.get("layout") or slide.get("visual_layout") or "").strip().lower()
    is_process_layout = (
        layout_hint in {"process", "process_flow", "timeline_steps", "flow"}
        or bool(slide.get("flow_steps"))
    )
    if is_process_layout and len(lines) >= 2:
        return "process"
    if chart and chart.get("points"):
        return "data"
    if len(metrics) >= 2:
        return "metrics"
    if len(lines) >= 3:
        return "evidence"
    return "quote"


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
    lines = slide.get("flow_steps") or slide.get("lines") or []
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
            f'<div class="metric-card" style="--card-delay:{reveal_at:.3f}s;'
            f'--card-life:{card_life:.3f}s">'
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
    else:
        # 沒有真實圖表資料就不顯示空白模板或固定提示字。
        chart_markup = ""
    chart_delay = float(reveal_seconds[0]) if reveal_seconds else 0.0
    chart_life = max(0.5, float(slide_duration) - chart_delay)
    if chart_markup:
        chart_markup = (
            f'<div class="chart-timed" style="--chart-delay:{chart_delay:.3f}s;'
            f'--chart-life:{chart_life:.3f}s">{chart_markup}</div>'
        )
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
html, body {{ margin: 0; padding: 0; width: {MAIN_W}px; height: {MAIN_H}px;
  overflow: hidden; background: #050914; }}
.stage {{ position: relative; width: {MAIN_W}px; height: {MAIN_H}px;
  padding: 58px 86px 54px; overflow: hidden;
  background: radial-gradient(100% 100% at 50% 0%, #142746 0%, #091426 48%, #050914 100%);
  font-family: "Noto Sans CJK TC", "Noto Sans CJK", "Microsoft JhengHei", sans-serif; }}
.story-composition {{ position:relative; z-index:3; display:grid; grid-template-columns:minmax(0,1.28fr) minmax(300px,.72fr); gap:28px; height:calc(100% - 150px); min-height:0; }}
.story-composition__content {{ min-width:0; min-height:0; overflow:hidden; }}
.story-composition__content > .content {{ height:100%; }}
.story-composition .visual-panel {{ min-height:0; }}
.stage::before {{ content:""; position:absolute; inset:-12%; z-index:1; pointer-events:none; background:radial-gradient(circle at 18% 28%,rgba(56,189,248,.24),transparent 34%),radial-gradient(circle at 82% 72%,rgba(167,139,250,.20),transparent 38%); animation:ambientDrift 18s ease-in-out infinite alternate; }}
@keyframes ambientDrift {{ from {{ transform:translate3d(-1.5%,0,0) scale(1); }} to {{ transform:translate3d(1.5%,-1%,0) scale(1.04); }} }}
.visual-overlay {{ position:absolute; left:86px; bottom:150px; z-index:6; display:flex; align-items:center; gap:12px; max-width:calc(100% - 172px); flex-wrap:wrap; }}
.visual-overlay span {{ padding:9px 18px; border-radius:999px; background:rgba(2,8,23,.82); border:1px solid rgba(125,211,252,.65); color:#e0f2fe; font-size:24px; font-weight:900; }}
.visual-overlay b {{ padding:8px 14px; border-radius:12px; background:rgba(245,158,11,.92); color:#111827; font-size:20px; font-weight:900; }}
.coin-dock {{ position:absolute; top:42px; right:58px; z-index:5; display:flex; gap:14px; align-items:center; padding:10px 14px; border-radius:999px; background:rgba(5,12,25,.58); border:1px solid rgba(255,255,255,.22); backdrop-filter:blur(8px); }}
.coin-badge {{ display:flex; flex-direction:column; align-items:center; gap:4px; color:#fff; font-size:17px; font-weight:900; text-shadow:0 2px 8px rgba(0,0,0,.9); }}
.coin-badge img {{ width:68px; height:68px; object-fit:contain; filter:drop-shadow(0 2px 8px rgba(0,0,0,.55)); }}
.broll {{ position: absolute; inset: 0; width: 100%; height: 100%;
  object-fit: cover; z-index: 2; opacity: 1;
  animation: none; }}
.dark-mask {{ display: none; }}
 .content {{ position: relative; z-index: 3; width: 100%; height: calc(100% - 150px); display: flex; flex-direction: column; }}
.topline {{ display: flex; align-items: center; justify-content: space-between;
  color: #9fb4d1; font-size: 24px; letter-spacing: 3px; font-weight: 700; }}
.brand {{ color: #fbbf24; }}
.headline {{ margin-top: 22px; display: flex; align-items: flex-end; gap: 28px; }}
.big {{ color: #ffffff; font-size: 66px; font-weight: 900; line-height: 1.16;
  letter-spacing: 1px; max-width: 1420px; overflow-wrap: anywhere;
  text-shadow: 0 4px 24px rgba(0,0,0,.55); }}
.headline-mark {{ flex: 0 0 12px; height: 62px; background: #fbbf24; border-radius: 8px; }}
.metrics {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 20px; margin-top: 32px; min-height: 190px; }}
.metric-card {{ min-width: 0; padding: 22px 24px; border: 1px solid rgba(125,160,205,.28);
  border-radius: 18px; background: rgba(9,22,42,.42); backdrop-filter: blur(5px); opacity:0; visibility:hidden;
  animation:metricPop var(--card-life,3s) ease both; animation-delay:var(--card-delay,0s); }}
@keyframes metricPop {{
  0% {{ opacity:0; visibility:hidden; transform:translateY(14px) scale(.98); }}
  5%,88% {{ opacity:1; visibility:visible; transform:translateY(0) scale(1); }}
  100% {{ opacity:0; visibility:hidden; transform:translateY(-8px) scale(.99); }}
}}
.metric-label {{ color: #9fb4d1; font-size: 24px; font-weight: 700; }}
.metric-value {{ margin-top: 12px; color: #fbbf24; font-size: 48px; font-weight: 900;
  line-height: 1.12; overflow-wrap: anywhere; }}
.metric-detail {{ margin-top: 10px; color: #d5deea; font-size: 20px; line-height: 1.35; }}
.metric-source {{ margin-top: 7px; color: #8296b2; font-size: 15px; line-height: 1.25; }}
.chart-source {{ margin-top: 10px; color: #8296b2; font-size: 16px; line-height: 1.3; }}
.lower {{ display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin-top: 28px;
  flex: 1; min-height: 0; }}
.panel {{ min-width: 0; padding: 24px 28px; border: 1px solid rgba(125,160,205,.25);
  border-radius: 18px; background: rgba(8,19,37,.42); backdrop-filter: blur(5px); overflow: hidden; }}
.chart-timed {{ min-width:0; min-height:0; opacity:0; visibility:hidden;
  animation:chartPop var(--chart-life,5s) ease both;
  animation-delay:var(--chart-delay,0s); }}
@keyframes chartPop {{
  0% {{ opacity:0; visibility:hidden; transform:translateY(12px); }}
  4%,92% {{ opacity:1; visibility:visible; transform:translateY(0); }}
  100% {{ opacity:0; visibility:hidden; transform:translateY(-8px); }}
}}
.panel-title {{ color: #ffffff; font-size: 30px; font-weight: 800; margin-bottom: 22px; }}
.placeholder-note {{ color: #9fb4d1; font-size: 25px; line-height: 1.6; padding-top: 24px; }}
.chart-row {{ display: grid; grid-template-columns: 170px 1fr 150px; gap: 16px;
  align-items: center; margin: 22px 0; }}
.chart-label {{ color: #c9d6e7; font-size: 22px; overflow-wrap: anywhere; }}
.chart-track {{ height: 22px; border-radius: 20px; background: rgba(148,163,184,.18); overflow: hidden; }}
.chart-bar {{ height: 100%; border-radius: 20px; background: linear-gradient(90deg,#38bdf8,#fbbf24); }}
.chart-bar.negative {{ background: linear-gradient(90deg,#fb7185,#be123c); }}
.chart-value {{ color: #fbbf24; font-size: 22px; font-weight: 800; text-align: right; }}
.insights {{ display: flex; flex-direction: column; gap: 22px; }}
.insight {{ display: flex; align-items: flex-start; gap: 16px; color: #e8eef7;
  font-size: 26px; font-weight: 700; line-height: 1.35; }}
.insight-index {{ flex: 0 0 42px; color: #fbbf24; font-size: 20px; padding-top: 5px; }}
.insight.active {{ color: #ffffff; text-shadow: 0 0 18px rgba(251,191,36,.3); }}
.insight.done {{ color: #9aa9bd; }}
.page-footer {{ margin-top: 20px; display: flex; justify-content: space-between;
  color: #8195b2; font-size: 18px; letter-spacing: 1px; }}

/* 影片優先：Pixabay 底片持續播放，圖表與數據卡依本頁口播時段浮現。 */
.broll {{ opacity: 1; animation: none; transition: opacity .65s ease; }}
.stage .content {{
  animation: storyDataOverlayLifetime var(--slide-duration, 12s) linear both !important;
  will-change: opacity;
}}
@keyframes storyDataOverlayLifetime {{
  0% {{ opacity: 0; }}
  1.5%, 98% {{ opacity: 1; }}
  100% {{ opacity: 0; }}
}}
.stage.has-broll .content {{
  background: transparent;
  backdrop-filter: none;
}}
/* 逐條重點只在對應口播期間顯示，講完後退場。 */
.insight {{ transition: opacity .32s ease, transform .32s ease; }}
.insight.active {{ opacity: 1 !important; visibility: visible !important; }}
.insight.done {{ opacity: .72 !important; visibility: visible !important; }}
.insight:not(.active):not(.done) {{ opacity: 0 !important; visibility: hidden !important; }}

/* 無固定簡報框：保留全螢幕實景，只讓正在講述的文字短暫浮現。 */
.stage {{ padding:0 !important; }}
.stage .content {{
  position:absolute !important; left:6% !important; right:6% !important; top:15% !important;
  width:88% !important; height:auto !important; max-height:72% !important;
  min-height:0 !important; padding:0 !important; margin:0 !important;
  display:flex !important; flex-direction:column !important; gap:18px !important;
  background:transparent !important; overflow:visible !important;
}}
.stage .headline {{ margin:0 !important; display:block !important; }}
.stage .metrics {{ display:flex !important; flex-wrap:wrap !important; gap:24px !important;
  margin:0 !important; min-height:0 !important; }}
.stage .lower {{ display:flex !important; flex-direction:column !important; gap:18px !important;
  flex:none !important; min-height:0 !important; margin:0 !important; }}
.stage .content {{ backdrop-filter:none !important; }}
.stage .topline,.stage .page-footer,.stage .headline-mark,.stage .impact-tag,
.stage .spotlight-badge,.stage .versus-badge,.stage .step-pill,.stage .chart-placeholder {{ display: none !important; }}
.stage .big {{ display: inline-block; max-width: 100%; margin: 0 0 22px !important;
  padding: 0 !important; border: 0 !important; background: transparent !important;
  box-shadow: none !important;
  /* 標題是本頁語境，不應在固定 3.8 秒後消失；由整頁口播時間軸統一淡出。 */
  animation: none !important; opacity: 1 !important; transform: none !important; }}
.stage .panel,.stage .impact-quote-box,.stage .versus-panel,.stage .spotlight-card,
.stage .spotlight-visual,.stage .timeline-card {{
  border: 0 !important; border-radius: 0 !important; padding: 0 !important;
  background: transparent !important; box-shadow: none !important; backdrop-filter: none !important;
}}
.stage .lower {{ display: flex !important; flex-direction: column !important; gap: 18px !important;
  align-items: flex-start !important; justify-content: flex-start !important; }}
.stage .insights {{ display: flex !important; flex-direction: column !important; gap: 16px !important; }}
.stage .insight {{ padding: 0 !important; margin: 0 !important; background: transparent !important;
  border: 0 !important; box-shadow: none !important; color: #fff !important; }}
.stage .insight-index {{ display: none !important; }}
.stage .metric-card {{ padding: 0 !important; border: 0 !important; border-radius: 0 !important;
  background: transparent !important; box-shadow: none !important; backdrop-filter: none !important;
  animation: storyMetricLife var(--card-life,3s) linear both !important;
  animation-delay: var(--card-delay,0s) !important; }}
@keyframes storyMetricLife {{
  0% {{ opacity: 0; transform: translateY(12px); }}
  8%,100% {{ opacity: 1; transform: translateY(0); }}
}}
.stage .chart-timed {{ animation: storyChartLife var(--chart-life,5s) linear both !important;
  animation-delay: var(--chart-delay,0s) !important; }}
@keyframes storyChartLife {{
  0% {{ opacity: 0; transform: translateY(12px); }}
  8%,100% {{ opacity: 1; transform: translateY(0); }}
}}

/* Mini Story readability: larger narration overlays remain legible over moving footage. */
.stage .big {{
  font-size: clamp(68px, 4.1vw, 82px) !important;
  line-height: 1.12 !important;
  text-shadow: 0 4px 22px rgba(0,0,0,.92), 0 1px 4px rgba(0,0,0,.98) !important;
}}
.stage .insight {{
  font-size: clamp(30px, 2vw, 36px) !important;
  line-height: 1.32 !important;
  text-shadow: 0 2px 12px rgba(0,0,0,.98), 0 1px 3px rgba(0,0,0,.95) !important;
}}
.stage .metric-label {{
  font-size: 28px !important;
  text-shadow: 0 2px 10px rgba(0,0,0,.98) !important;
}}
.stage .metric-value {{
  font-size: clamp(52px, 3.4vw, 64px) !important;
  line-height: 1.08 !important;
  text-shadow: 0 3px 16px rgba(0,0,0,.98) !important;
}}
.stage .metric-detail {{
  font-size: 24px !important;
  line-height: 1.35 !important;
  text-shadow: 0 2px 10px rgba(0,0,0,.98) !important;
}}
.stage .chart-label,.stage .chart-value {{
  font-size: 26px !important;
  text-shadow: 0 2px 10px rgba(0,0,0,.98) !important;
}}
.stage .chart-track {{ height: 24px !important; }}

/* Editorial infographic layout: restore layered information rather than one floating sentence. */
.stage .content {{
  left:5% !important; right:5% !important; top:7% !important; width:90% !important;
  max-height:86% !important; padding:34px 42px !important; gap:22px !important;
  border:1px solid rgba(255,255,255,.16) !important; border-radius:28px !important;
  background:rgba(5,13,27,.62) !important; backdrop-filter:blur(10px) !important;
}}
.stage .headline {{ align-items:flex-start !important; }}
.stage .big {{ max-width:100% !important; white-space:normal !important;
  overflow-wrap:anywhere !important; font-size:clamp(54px,3.8vw,76px) !important;
  line-height:1.16 !important; }}
.stage .metrics {{ display:grid !important; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)) !important;
  gap:16px !important; align-items:stretch !important; }}
.stage .metric-card {{ min-width:0 !important; padding:18px 22px !important;
  border:1px solid rgba(148,180,220,.32) !important; border-radius:18px !important;
  background:rgba(11,28,51,.78) !important; }}
.stage .lower {{ display:grid !important; grid-template-columns:minmax(0,1fr) minmax(0,1fr) !important;
  align-items:stretch !important; gap:20px !important; }}
.stage .lower:not(:has(.chart-timed)) {{ grid-template-columns:minmax(0,1fr) !important; }}
.stage .panel {{ min-width:0 !important; padding:18px 22px !important;
  border:1px solid rgba(148,180,220,.26) !important; border-radius:18px !important;
  background:rgba(7,19,37,.72) !important; }}
.stage .insights {{ gap:14px !important; }}
.stage .insight {{ padding:12px 16px !important; border:1px solid rgba(148,180,220,.22) !important;
  border-radius:14px !important; background:rgba(14,35,61,.74) !important;
  font-size:clamp(24px,1.65vw,32px) !important; line-height:1.34 !important; }}
.stage .insight.done {{ opacity:.74 !important; visibility:visible !important; }}
.stage .insight.active {{ opacity:1 !important; visibility:visible !important;
  border-color:rgba(251,191,36,.68) !important; background:rgba(28,45,66,.9) !important; }}
.stage .metric-value {{ overflow-wrap:anywhere !important; }}

/* Match the larger editorial typography used by Render and Upload Podcast.
   Keep all slide copy in the upper 80%, leaving the lower 20% for captions/hosts. */
.stage .big {{
  font-size: clamp(68px, 4.2vw, 84px) !important;
  line-height: 1.12 !important;
  display:block !important;
  height:auto !important;
  min-height:0 !important;
  max-height:none !important;
  overflow:visible !important;
}}
.stage .insight {{
  font-size: clamp(34px, 2.25vw, 42px) !important;
  line-height: 1.3 !important;
}}
.stage .insight-index {{
  flex-basis: 48px !important;
  font-size: 24px !important;
  line-height: 1.3 !important;
}}

/* Shared 80/20 layout: story slides use the upper 80%; lower 20% stays clear for hosts and captions. */
.stage .content {{
  left:5% !important; right:5% !important; top:2% !important; width:90% !important;
  height:auto !important; max-height:78% !important; padding:0 !important; margin:0 !important;
  border:0 !important; border-radius:0 !important; background:transparent !important;
  box-shadow:none !important; backdrop-filter:none !important;
}}
.stage .metric-card,.stage .panel,.stage .insight,.stage .impact-quote-box,
.stage .versus-panel,.stage .spotlight-card,.stage .spotlight-visual,.stage .timeline-card {{
  padding:0 !important; border:0 !important; border-radius:0 !important;
  background:transparent !important; box-shadow:none !important; backdrop-filter:none !important;
}}
/* Dense-content fallback: compress spacing before reducing readable type below the normal scale. */
.stage.fit-compact .content {{ gap:12px !important; }}
.stage.fit-compact .big {{ margin-bottom:8px !important; }}
.stage.fit-compact .metrics,.stage.fit-compact .lower,.stage.fit-compact .insights {{ gap:10px !important; }}
.stage.fit-dense .content {{ gap:8px !important; }}
.stage.fit-dense .big {{ margin-bottom:4px !important; }}
.stage.fit-dense .metrics,.stage.fit-dense .lower,.stage.fit-dense .insights {{ gap:6px !important; }}
/* Four editorial compositions prevent every Mini Story page from repeating one template. */
.stage.layout-data .lower {{ grid-template-columns:minmax(0,1.2fr) minmax(0,.8fr) !important; }}
.stage.layout-data .chart-visual {{ padding:18px 22px !important; border-radius:18px !important; background:rgba(11,28,51,.72) !important; }}
.stage.layout-metrics .metrics {{ grid-template-columns:repeat(2,minmax(0,1fr)) !important; }}
.stage.layout-metrics .metric-card {{ border-left:5px solid rgba(251,191,36,.9) !important; padding-left:18px !important; }}
.stage.layout-evidence .lower {{ grid-template-columns:minmax(0,1fr) !important; }}
.stage.layout-evidence .insights {{ display:grid !important; grid-template-columns:repeat(2,minmax(0,1fr)) !important; align-items:stretch !important; }}
.stage.layout-evidence .insight {{ border-left:4px solid rgba(56,189,248,.9) !important; padding:12px 16px !important; background:rgba(14,35,61,.55) !important; }}
.stage.layout-quote .big {{ max-width:86% !important; text-wrap:balance !important; }}
.stage.layout-quote .insights {{ border-left:5px solid rgba(251,191,36,.9) !important; padding-left:22px !important; }}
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
  const times = {reveal_json};
  let start = null;
  // 每頁素材由多個 3～5 秒片段串成完整頁面時長；整段播完才淡出，不循環。
  const broll = document.querySelector(".broll");
  if (broll) {{
    const hideBroll = () => {{
      broll.style.opacity = "0";
      window.setTimeout(() => broll.pause(), 700);
    }};
    broll.addEventListener("ended", hideBroll, {{ once: true }});
  }}
  function apply(active) {{
    for (let i = 0; i < nodes.length; i++) {{
      nodes[i].classList.remove("active", "done");
      if (i < active) nodes[i].classList.add("done");
      else if (i === active) nodes[i].classList.add("active");
    }}
  }}
  function tick(now) {{
    if (start === null) return;
    const t = (now - start) / 1000 * (window.__slideTimeScale || 1);
    let active = -1;
    for (let i = 0; i < times.length; i++) if (t >= times[i]) active = i;
    apply(active);
    if (active < nodes.length - 1) requestAnimationFrame(tick);
  }}
  apply(-1);
  // Start only after the capture pipeline has loaded and started its media.
  window.startRevealTimeline = function () {{
    if (start !== null) return;
    start = performance.now();
    requestAnimationFrame(tick);
  }};
}})();
</script>
<script>{build_motion_script(slide_duration, "story", slide.get("motion") or "auto", slide.get("transition") or "fade")}</script>
</body></html>"""
