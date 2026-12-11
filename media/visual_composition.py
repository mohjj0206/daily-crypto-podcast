"""Reusable visual-panel markup and styling for editorial video compositions."""

import base64
import html
import mimetypes
import os
import re


VISUAL_PANEL_CSS = """
.visual-panel {
  position:relative; min-width:0; min-height:0; overflow:hidden;
  display:flex; flex-direction:column; padding:0;
  border:0; border-radius:0; background:transparent; box-shadow:none;
  animation:visualPanelIn .72s cubic-bezier(.2,.8,.2,1) both;
}
.visual-panel__media {
  position:relative; flex:1; min-width:0; min-height:0; overflow:hidden;
  display:flex; align-items:center; justify-content:center;
  border-radius:14px; background:#050914;
  border:1px solid rgba(245,197,107,.42);
  box-shadow:0 18px 46px rgba(0,0,0,.48),0 0 24px rgba(56,189,248,.12);
}
.visual-panel__media::after {
  content:""; position:absolute; inset:0; pointer-events:none;
  background:
    linear-gradient(180deg,rgba(2,6,23,.06) 0%,transparent 28%,transparent 76%,rgba(2,6,23,.28) 100%);
  box-shadow:inset 0 0 0 1px rgba(255,255,255,.08);
}
/* Every editorial asset must fit its actual panel without losing any edge. */
.visual-panel__media video, .visual-panel__media img {
  display:block; flex:0 1 auto; width:100%; height:100%;
  min-width:0; min-height:0; max-width:100%; max-height:100%;
  object-fit:contain; object-position:center center;
  animation:none !important; background:#050914;
}
/* Full-bleed B-roll must cover the canvas; framed editorial panels retain contain.
   This rule intentionally outranks the renderer's legacy contain fallback. */
.stage .broll, .slide-stage .broll-bg {
  object-fit:cover !important;
  object-position:center center !important;
  animation:none !important;
  background:#050914;
}
.visual-panel__caption {
  flex:0 0 auto; margin:12px 4px 2px; color:#dbeafe;
  font-size:clamp(15px,1.15vw,23px); line-height:1.3; font-weight:800;
  letter-spacing:.02em; overflow-wrap:anywhere;
}
.visual-panel__kind {
  position:absolute; top:22px; left:22px; z-index:2; padding:6px 13px;
  border:1px solid rgba(245,197,107,.52); border-radius:999px;
  color:#fef3c7; background:rgba(5,12,23,.82); font-size:13px; font-weight:900;
  letter-spacing:.1em; text-transform:uppercase; backdrop-filter:blur(10px);
  box-shadow:0 6px 20px rgba(0,0,0,.4);
}
@keyframes visualPanelIn { from {opacity:0;transform:translateX(22px) scale(.985)} to {opacity:1;transform:none} }
@keyframes visualPanelDrift { from {transform:scale(1.02) translateX(-.5%)} to {transform:scale(1.09) translateX(.5%)} }
.visual-composition {
  display:grid; grid-template-columns:minmax(0,1.35fr) minmax(280px,.65fr);
  align-items:stretch; gap:24px; flex:1 1 auto; min-height:0;
  /* Reserve the same 12px bottom safety margin required by slide capture. */
  box-sizing:border-box; padding-bottom:12px;
}
.visual-composition__content { min-width:0; min-height:0; overflow:hidden; }
.visual-composition__content > .content { height:100%; }
.visual-composition--wide { grid-template-columns:minmax(0,1fr) minmax(340px,.82fr); }
.visual-composition--portrait .visual-panel__media { aspect-ratio:4/5; }
/* Scene-aware NotebookLM page reveals. Animate the panel mask, not slide artwork. */
.visual-panel[data-motion="timeline"] .visual-panel__media { animation: visualRevealLeft .95s cubic-bezier(.2,.75,.25,1) both; }
.visual-panel[data-motion="process"] .visual-panel__media { animation: visualRevealTop .9s cubic-bezier(.2,.75,.25,1) both; }
.visual-panel[data-motion="comparison"] .visual-panel__media { animation: visualRevealCenter 1s cubic-bezier(.2,.75,.25,1) both; }
.visual-panel[data-motion="data"] .visual-panel__media { animation: visualRevealBottom .85s cubic-bezier(.2,.75,.25,1) both; }
.visual-panel[data-motion="evidence"] .visual-panel__media { animation: visualRevealFade .7s ease-out both; }
.visual-panel[data-motion="focus"] .visual-panel__media { animation: visualRevealFocus .8s cubic-bezier(.2,.8,.2,1) both; }
@keyframes visualRevealLeft { from { clip-path:inset(0 100% 0 0); } to { clip-path:inset(0 0 0 0); } }
@keyframes visualRevealTop { from { clip-path:inset(0 0 100% 0); } to { clip-path:inset(0 0 0 0); } }
@keyframes visualRevealCenter { from { clip-path:inset(0 50% 0 50%); } to { clip-path:inset(0 0 0 0); } }
@keyframes visualRevealBottom { from { clip-path:inset(100% 0 0 0); } to { clip-path:inset(0 0 0 0); } }
@keyframes visualRevealFade { from { opacity:.12; filter:contrast(.88); } to { opacity:1; filter:contrast(1); } }
@keyframes visualRevealFocus { from { clip-path:inset(0 0 0 100%); opacity:.4; } to { clip-path:inset(0 0 0 0); opacity:1; } }
@media (prefers-reduced-motion: reduce) {
  .visual-panel, .visual-panel__media video, .visual-panel__media img,
  .visual-panel[data-motion] .visual-panel__media { animation:none !important; clip-path:none !important; }
}
"""


def build_visual_panel_markup(
    video_path, *, title="", visual_type="broll", show_caption=True, motion="",
    source_start_seconds=0.0, source_end_seconds=None,
):
    """Embed a verified local image or muted MP4, optionally trimming its source window."""
    if not video_path or not os.path.isfile(video_path) or os.path.getsize(video_path) <= 0:
        return ""
    kind = re.sub(r"[^a-z0-9_-]", "", str(visual_type or "visual").lower())[:24] or "visual"
    mime_type, _ = mimetypes.guess_type(video_path)
    with open(video_path, "rb") as handle:
        encoded = base64.b64encode(handle.read()).decode("ascii")
    kind_label = html.escape(kind.replace("_", " ").upper())
    motion_name = str(motion or "").strip().lower()
    if motion_name not in {"timeline", "process", "comparison", "data", "evidence", "focus"}:
        motion_name = ""
    label = html.escape(str(title or "").strip()[:96])
    caption = f'<div class="visual-panel__caption">{label}</div>' if show_caption and label else ""
    if mime_type and mime_type.startswith("image/"):
        media_markup = f'<img src="data:{mime_type};base64,{encoded}" alt="">'
    elif mime_type == "video/mp4" or not mime_type:
        start = max(0.0, float(source_start_seconds or 0.0))
        end = float(source_end_seconds) if source_end_seconds is not None else 0.0
        if end and end <= start:
            raise ValueError("手動影片來源結束秒數必須大於來源起始秒數")
        media_markup = (
            '<video autoplay muted playsinline preload="auto" '
            f'data-source-start="{start:.3f}" data-source-end="{end:.3f}" '
            'onloadedmetadata="const s=Number(this.dataset.sourceStart||0);this.dataset.sourceStart=String(Math.min(s,Math.max(0,this.duration-.1)));if(Number(this.dataset.sourceEnd)>0){this.dataset.sourceEnd=String(Math.min(Number(this.dataset.sourceEnd),this.duration))}this.currentTime=Number(this.dataset.sourceStart||0)" '
            'ontimeupdate="const e=Number(this.dataset.sourceEnd)>0?Number(this.dataset.sourceEnd):this.duration;if(this.currentTime>=e-.05){this.currentTime=Number(this.dataset.sourceStart||0)}" '
            f'src="data:video/mp4;base64,{encoded}"></video>'
        )
    else:
        raise ValueError(f"不支援的手動視覺素材格式：{mime_type or os.path.splitext(video_path)[1]}")
    return (
        f'<aside class="visual-panel visual-panel--{kind}" data-motion="{motion_name}" aria-label="{kind_label}">'
        f'<span class="visual-panel__kind">{kind_label}</span>'
        f'<div class="visual-panel__media">{media_markup}</div>'
        f'{caption}</aside>'
    )
