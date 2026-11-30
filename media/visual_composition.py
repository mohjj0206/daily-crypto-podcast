"""Reusable visual-panel markup and styling for editorial video compositions."""

import base64
import html
import os
import re


VISUAL_PANEL_CSS = """
.visual-panel {
  position:relative; min-width:0; min-height:0; overflow:hidden;
  display:flex; flex-direction:column; padding:14px;
  border:1px solid rgba(148,163,184,.34); border-radius:22px;
  background:linear-gradient(145deg,rgba(15,23,42,.92),rgba(7,13,26,.86));
  box-shadow:0 18px 48px rgba(0,0,0,.34),inset 0 0 24px rgba(125,211,252,.06);
  animation:visualPanelIn .72s cubic-bezier(.2,.8,.2,1) both;
}
.visual-panel__media { position:relative; flex:1; min-height:0; overflow:hidden; border-radius:14px; background:#0b1220; }
.visual-panel__media::after {
  content:""; position:absolute; inset:0; pointer-events:none;
  background:linear-gradient(180deg,rgba(2,6,23,.02),rgba(2,6,23,.16));
}
.visual-panel__media video { display:block; width:100%; height:100%; object-fit:cover;
  animation:visualPanelDrift 22s ease-in-out infinite alternate; }
.visual-panel__caption {
  flex:0 0 auto; margin:12px 4px 2px; color:#dbeafe;
  font-size:clamp(15px,1.15vw,23px); line-height:1.3; font-weight:800;
  letter-spacing:.02em; overflow-wrap:anywhere;
}
.visual-panel__kind {
  position:absolute; top:26px; left:26px; z-index:2; padding:6px 11px;
  border:1px solid rgba(255,255,255,.25); border-radius:999px;
  color:#fff; background:rgba(2,6,23,.72); font-size:13px; font-weight:900;
  letter-spacing:.08em; text-transform:uppercase; backdrop-filter:blur(8px);
}
@keyframes visualPanelIn { from {opacity:0;transform:translateX(22px) scale(.985)} to {opacity:1;transform:none} }
@keyframes visualPanelDrift { from {transform:scale(1.02) translateX(-.5%)} to {transform:scale(1.09) translateX(.5%)} }
.visual-composition {
  display:grid; grid-template-columns:minmax(0,1.35fr) minmax(280px,.65fr);
  align-items:stretch; gap:24px; flex:1 1 auto; min-height:0;
}
.visual-composition__content { min-width:0; min-height:0; overflow:hidden; }
.visual-composition__content > .content { height:100%; }
.visual-composition--wide { grid-template-columns:minmax(0,1fr) minmax(340px,.82fr); }
.visual-composition--portrait .visual-panel__media { aspect-ratio:4/5; }
@media (prefers-reduced-motion: reduce) {
  .visual-panel, .visual-panel__media video { animation:none !important; }
}
"""


def build_visual_panel_markup(video_path, *, title="", visual_type="illustration"):
    """Embed a verified local visual clip as a framed editorial panel."""
    if not video_path or not os.path.isfile(video_path) or os.path.getsize(video_path) <= 0:
        return ""
    kind = re.sub(r"[^a-z0-9_-]", "", str(visual_type or "visual").lower())[:24] or "visual"
    label = html.escape(str(title or "").strip()[:96])
    with open(video_path, "rb") as handle:
        encoded = base64.b64encode(handle.read()).decode("ascii")
    kind_label = html.escape(kind.replace("_", " ").upper())
    caption = f'<div class="visual-panel__caption">{label}</div>' if label else ""
    return (
        f'<aside class="visual-panel visual-panel--{kind}" aria-label="{kind_label}">'
        f'<span class="visual-panel__kind">{kind_label}</span>'
        '<div class="visual-panel__media">'
        '<video autoplay muted playsinline preload="auto" loop '
        f'src="data:video/mp4;base64,{encoded}"></video>'
        '</div>'
        f'{caption}</aside>'
    )
