"""教學卡片 HTML 產生與 B-roll 背景嵌入。"""

import base64
import html
import os

from media.visual_composition import VISUAL_PANEL_CSS, build_visual_panel_markup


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
    if layout == "compare":
        body = (
            '<div class="split"><article class="bad"><small>迷思 ❌</small>'
            f'<p>{myth}</p></article><article class="good"><small>真相 ✅</small>'
            f'<p>{truth}</p></article></div>'
        )
    elif layout == "steps":
        body = f'<ol class="steps">{steps}</ol>'
    elif layout == "chart" and chart_markup:
        body = f'<div class="chart-row">{chart_markup}<aside><p>{truth}</p></aside></div>'
    else:
        body = f'<p class="giant">{headline}</p><p class="sub">{truth}</p>'
    visual_type = str(card.get("visual_type") or "broll")
    composition = str(card.get("composition") or (
        "side_panel" if visual_type in {"photo", "infographic"}
        else "full_bleed"
    ))
    use_panel = composition in {"side_panel", "split_panel"} and layout not in {"chart", "compare"}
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
            '<video autoplay muted playsinline preload="auto" '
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
</style></head><body>{broll_markup}{'<div class="broll-shade"></div>' if broll_markup else ''}<div class="safe" style="--card-duration:{max(0.1, float(card_duration)):.3f}s;">
<div class="tutorial-composition"><div class="tutorial-copy"><div class="kicker">{title}</div><h1>{headline}</h1>{body}{visual_overlay}</div>{visual_panel}</div>
</div></body></html>"""
