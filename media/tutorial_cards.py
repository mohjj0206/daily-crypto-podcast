"""教學卡片 HTML 產生與 B-roll 背景嵌入。"""

import base64
import html
import os

from media.visual_composition import VISUAL_PANEL_CSS, build_visual_panel_markup


def tutorial_technique_markup(card):
    """技巧庫接通（Mo 2026-12-16）：教學卡有真實數值（chart points
    或 metrics）時用 34 種技巧教學子集逐幀揭示；無數值不硬套、
    不編數字，回傳空字串走原版型。"""
    chart = card.get("chart") or {}
    points = chart.get("points") or []
    series = []
    if points:
        unit = str(chart.get("unit") or "")
        for p in points:
            try:
                value = float(p["value"])
            except (KeyError, TypeError, ValueError):
                continue
            series.append({
                "label": str(p.get("label") or ""), "value": value,
                "display": f"{value:,.2f}".rstrip("0").rstrip(".") + unit})
    else:
        for item in card.get("metrics") or []:
            raw = str(item.get("value") or "").replace(",", "")
            try:
                value = float(raw.rstrip("%"))
            except ValueError:
                continue
            series.append({
                "label": str(item.get("label") or ""), "value": value,
                "display": str(item.get("value"))})
    if not series:
        return ""
    from media.presentation_capability import (
        TUTORIAL_CHART_TECHNIQUES, choose_for_line, technique_frames_html)
    spec = {"title_zh": str(card.get("title") or "教學重點"),
            "series": series, "source_note": "幣圈報報整理"}
    # chart 幕限定數據類技巧：文字卡與教學卡標題/真相文重複，不可選。
    pick = choose_for_line("tutorial", spec,
                           techniques=TUTORIAL_CHART_TECHNIQUES)
    spec["overlay_techniques"] = pick.get("overlay_techniques") or []
    return technique_frames_html(
        spec, pick["chart_type"], size=(1100, 620),
        layout=pick["layout"],
        css_class="technique-frames tutorial-technique")


def tutorial_card_html(card, chart_markup, broll_path=None, card_duration=12.0):
    layout = card.get("layout") or "impact"
    title = html.escape(str(card.get("title") or ""))
    headline = html.escape(str(card.get("headline") or ""))
    myth = html.escape(str(card.get("myth") or ""))
    truth = html.escape(str(card.get("truth") or ""))
    steps = "".join(
        f'<li><b>{index}</b><span>{html.escape(str(step))}</span></li>'
        for index, step in enumerate(card.get("steps") or [], 1)
    )
    overlay_text = html.escape(str(card.get("overlay_text") or "").strip())
    emphasis_words = [
        html.escape(str(word).strip()) for word in (card.get("emphasis_words") or [])
        if str(word).strip()
    ][:4]
    visual_overlay = (
        f'<div class="visual-overlay"><span>{overlay_text}</span>'
        + "".join(f'<b>{word}</b>' for word in emphasis_words)
        + '</div>'
        if overlay_text or emphasis_words else ""
    )
    technique_markup = tutorial_technique_markup(card) \
        if layout == "chart" else ""
    if layout == "compare":
        body = (
            '<div class="split"><article class="bad"><small>迷思 ❌</small>'
            f'<p>{myth}</p></article><article class="good"><small>真相 ✅</small>'
            f'<p>{truth}</p></article></div>'
        )
    elif layout == "steps":
        body = f'<ol class="steps">{steps}</ol>'
    elif layout == "chart" and (chart_markup or technique_markup):
        # 有真實數值優先技巧幀（逐項揭示/count-up），外部圖為備援
        body = (f'<div class="chart-row">{technique_markup or chart_markup}'
                f'<aside><p>{truth}</p></aside></div>')
    else:
        body = f'<p class="giant">{headline}</p><p class="sub">{truth}</p>'
    visual_type = str(card.get("visual_type") or "broll")
    composition = str(card.get("composition") or (
        "none" if layout == "chart" else "full_bleed"
    ))
    # Full-bleed documentary footage is the default; a small decorative
    # thumbnail beside the same text card is no longer an accepted composition.
    use_panel = composition == "split_panel" and layout in {"steps", "impact"}
    visual_panel = (
        build_visual_panel_markup(
            broll_path,
            title=card.get("visual_prompt") or card.get("visual_query") or title,
            visual_type=visual_type,
        )
        if use_panel else ""
    )
    broll_markup = ""
    if broll_path and os.path.isfile(broll_path) and not visual_panel:
        with open(broll_path, "rb") as handle:
            encoded = base64.b64encode(handle.read()).decode("ascii")
        broll_markup = (
            '<video autoplay muted loop playsinline preload="auto" '
            f'src="data:video/mp4;base64,{encoded}"></video>'
        )
    return f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<style>
{VISUAL_PANEL_CSS}
html,body {{ margin:0; width:1920px; height:1080px; overflow:hidden; background:#070b14; color:#f8fafc;
  font-family:'Noto Sans CJK TC',sans-serif; }}
video {{ position:absolute; inset:0; width:100%; height:100%; z-index:0;
  object-fit:cover; border:0; border-radius:0; opacity:.78; }}
 .broll-shade {{ position:absolute; inset:0; z-index:1; background:rgba(3,8,18,.16); }}
.safe {{ position:absolute; left:110px; right:110px; top:95px; bottom:150px; z-index:2;
  display:flex; flex-direction:column; min-height:0;
  padding:38px 46px; border:2px solid rgba(214,182,107,.72); border-radius:26px;
  background:rgba(7,13,26,.34); backdrop-filter:blur(7px);
  animation:tutorialDataCard var(--card-duration,12s) linear both; }}
.tutorial-composition {{ display:grid; grid-template-columns:minmax(0,1.25fr) minmax(300px,.75fr); gap:26px; flex:1; min-height:0; }}
.tutorial-copy {{ min-width:0; min-height:0; overflow:hidden; }}
.tutorial-composition .visual-panel {{ min-height:0; }}
@keyframes tutorialDataCard {{
  0% {{ opacity:0; }} 1.5%,98% {{ opacity:1; }} 100% {{ opacity:0; }}
}}
.visual-overlay {{ display:flex; align-items:center; gap:12px; flex-wrap:wrap; margin-top:24px; }}
.visual-overlay span {{ padding:9px 18px; border-radius:999px; background:rgba(2,8,23,.84); border:1px solid rgba(125,211,252,.7); color:#e0f2fe; font-size:25px; font-weight:900; }}
.visual-overlay b {{ padding:8px 14px; border-radius:12px; background:rgba(245,158,11,.92); color:#111827; font-size:22px; font-weight:900; }}
.kicker {{ color:#f59e0b; font-size:34px; font-weight:800; }}
h1 {{ margin:12px 0 24px; font-size:54px; line-height:1.25; }}
.giant {{ margin:20px 0; font-size:92px; font-weight:900; line-height:1.15; color:#fff7ed;
  text-shadow:0 0 28px rgba(245,158,11,.45); animation:glow 2.8s ease-in-out infinite; }}
.sub {{ font-size:36px; color:#cbd5e1; }}
.split {{ display:grid; grid-template-columns:1fr 1fr; gap:28px; height:72%; }}
article {{ border-radius:28px; padding:36px; }}
.bad {{ background:rgba(63,18,24,.58); border:4px solid #ef4444; }}
.good {{ background:rgba(5,46,26,.58); border:4px solid #22c55e; }}
small {{ font-size:32px; font-weight:800; }}
p {{ font-size:40px; line-height:1.35; }}
.steps {{ list-style:none; margin:0; padding:0; position:relative; }}
.steps::before {{ content:""; position:absolute; left:34px; top:36px; bottom:36px; width:4px; background:#f59e0b; }}
.steps li {{ display:flex; gap:22px; align-items:center; margin:18px 0; font-size:36px;
  animation:pop .45s ease-out both; }}
.steps li:nth-child(2) {{ animation-delay:.15s; }}
.steps li:nth-child(3) {{ animation-delay:.3s; }}
.steps b {{ width:72px; height:72px; border-radius:50%; display:grid; place-items:center;
  background:#f59e0b; color:#111827; }}
.chart-row {{ display:grid; grid-template-columns:1.3fr .7fr; gap:24px; height:100%; }}
.tutorial-technique {{ position:relative; width:100%; height:620px;
  overflow:hidden; }}
.tutorial-technique img {{ position:absolute; inset:0; width:100%;
  height:100%; object-fit:contain; opacity:0;
  animation:techniqueReveal 1.6s ease-out both; }}
.tutorial-technique img:last-child {{ opacity:1;
  animation-name:techniqueRevealLast; }}
@keyframes techniqueReveal {{
  0% {{ opacity:0; }} 18%,82% {{ opacity:1; }} 100% {{ opacity:0; }} }}
@keyframes techniqueRevealLast {{
  0% {{ opacity:0; }} 18%,100% {{ opacity:1; }} }}
.chart-row img {{ width:100%; height:620px; object-fit:contain; }}
aside {{ border:4px solid #38bdf8; border-radius:24px; padding:28px; background:rgba(15,23,42,.52); }}
@keyframes glow {{ 50% {{ text-shadow:0 0 42px rgba(245,158,11,.8); }} }}
@keyframes pop {{ from {{ opacity:0; transform:translateY(16px); }} to {{ opacity:1; transform:none; }} }}
/* Match the requested editorial hierarchy across tutorial slide cards. */
.safe .kicker {{ font-size:23.8px !important; }}
.safe h1 {{ font-size:37.8px !important; }}
.safe .giant {{ font-size:184px !important; }}
.safe .sub {{ font-size:72px !important; }}
.safe small {{ font-size:64px !important; }}
.safe p {{ font-size:80px !important; }}
.safe .steps li {{ font-size:72px !important; }}

/* Cinematic tutorial scenes: remove the opaque card shell and let footage
   occupy the canvas while the lesson copy sits directly over the scene. */
.safe {{
  left:0!important; right:0!important; top:0!important; bottom:22%!important;
  width:100%!important; height:78%!important; box-sizing:border-box!important;
  padding:5% 6%!important; border:0!important; border-radius:0!important;
  background:transparent!important; backdrop-filter:none!important;
  animation:none!important;
}}
.broll-shade {{
  background:
    linear-gradient(90deg,rgba(2,8,20,.82),rgba(2,8,20,.38) 54%,rgba(2,8,20,.04)),
    linear-gradient(0deg,rgba(2,8,20,.58),transparent 46%)!important;
}}
.tutorial-composition {{
  display:grid!important; grid-template-columns:minmax(0,1fr)!important;
  gap:0!important; width:100%!important; height:100%!important;
}}
.tutorial-copy {{ max-width:88%!important; overflow:visible!important; }}
.kicker {{ color:#7dd3fc!important; font-size:24px!important; letter-spacing:.12em; }}
.safe h1 {{
  margin:14px 0 26px!important; color:#fff!important;
  font-size:clamp(64px,5.2vw,100px)!important; line-height:1.08!important;
  text-shadow:0 4px 24px rgba(0,0,0,.98)!important;
}}
.safe .giant {{
  margin:20px 0!important; color:#fff!important;
  font-size:clamp(88px,7.2vw,138px)!important;
  text-shadow:0 4px 26px rgba(0,0,0,.98),0 0 24px rgba(245,158,11,.32)!important;
}}
.safe .sub {{ color:#e2e8f0!important; font-size:clamp(32px,2.5vw,48px)!important; text-shadow:0 3px 18px rgba(0,0,0,.98); }}
.split {{ grid-template-columns:1fr 1fr!important; gap:0!important; height:auto!important; }}
.split article {{ padding:16px 28px!important; border:0!important; border-radius:0!important; background:transparent!important; }}
.split .bad {{ border-right:2px solid rgba(248,113,113,.7)!important; }}
.split .good {{ border:0!important; }}
.split small {{ color:#fca5a5!important; font-size:28px!important; }}
.split .good small {{ color:#86efac!important; }}
.safe .steps {{ max-width:90%; }}
.safe .steps li {{ border:0!important; background:transparent!important; font-size:clamp(30px,2.4vw,46px)!important; }}
.safe .steps b {{ width:54px!important; height:54px!important; flex:0 0 54px; background:transparent!important; color:#fbbf24!important; border:2px solid #fbbf24; }}
.chart-row {{ grid-template-columns:minmax(0,1fr)!important; gap:14px!important; }}
.chart-row img {{ width:100%!important; height:420px!important; object-fit:contain!important; }}
.chart-row aside {{ border:0!important; border-left:5px solid #38bdf8!important; border-radius:0!important; padding:10px 22px!important; background:transparent!important; }}
.visual-overlay span,.visual-overlay b {{ border:0!important; border-radius:0!important; background:rgba(2,8,20,.38)!important; }}
</style></head><body>{broll_markup}{'<div class="broll-shade"></div>' if broll_markup else ''}<div class="safe" style="--card-duration:{max(0.1, float(card_duration)):.3f}s;">
<div class="tutorial-composition"><div class="tutorial-copy"><div class="kicker">{title}</div><h1>{headline}</h1>{body}{visual_overlay}</div>{visual_panel}</div>
</div></body></html>"""
