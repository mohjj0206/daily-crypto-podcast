"""Shared narration-synchronised motion primitives for rendered slides."""
import html
import json

MOTION_CSS = """
.motion-running .broll, .motion-running .broll-bg,
.motion-running .visual-panel img, .motion-running .visual-panel video {
  will-change: transform;
}
.motion-running .chart-bar { transform-origin: left center; will-change: transform; }
.motion-running .metric-card, .motion-running .timeline-card,
.motion-running .step-card, .motion-running .chart-row {
  will-change: transform, opacity;
}
/* Process layouts retain completed steps while the narration advances. */
.stage.layout-process .lower { display:block !important; }
.stage.layout-process .insights {
  display:grid !important; grid-template-columns:repeat(auto-fit,minmax(340px,1fr)) !important;
  align-items:stretch !important; gap:22px !important; counter-reset:process-step;
}
.stage.layout-process .insight {
  position:relative !important; display:flex !important; align-items:center !important;
  min-height:150px; padding:22px 22px 22px 66px !important;
  border:1px solid rgba(56,189,248,.5) !important; border-left:5px solid #38bdf8 !important;
  border-radius:18px !important; background:rgba(8,25,46,.82) !important;
}
.stage.layout-process .insight::before {
  counter-increment:process-step; content:counter(process-step);
  position:absolute; left:18px; top:50%; transform:translateY(-50%);
  color:#fbbf24; font-size:34px; font-weight:900;
}
.stage.layout-process .insight.active {
  border-color:rgba(251,191,36,.92) !important;
  background:rgba(31,43,55,.94) !important;
  box-shadow:0 0 28px rgba(251,191,36,.2) !important;
  transform:scale(1.02);
}
.stage.layout-process .insight:not(:last-child)::after {
  content:"→"; position:absolute; right:-24px; top:50%; transform:translateY(-50%);
  color:#fbbf24; font-size:30px; font-weight:900; z-index:4; opacity:0;
}
.stage.layout-process .insight.done::after { opacity:1; }
.slide-stage .timeline-steps-layout .timeline-arrow {
  display:flex !important; align-items:center; justify-content:center;
  flex:0 0 42px !important; font-size:38px !important; opacity:.95 !important;
}
.slide-stage .timeline-steps-layout .timeline-card.reveal-node.is-dimmed {
  display:flex !important; opacity:.66 !important; visibility:visible !important;
  transform:scale(.985) !important; padding:16px 20px !important;
  border:2px solid rgba(125,160,205,.38) !important; border-radius:16px !important;
  background:rgba(9,25,43,.58) !important;
}
.slide-stage .timeline-steps-layout .timeline-card.reveal-node.is-active {
  display:flex !important; opacity:1 !important; visibility:visible !important;
  transform:scale(1.025) !important; padding:16px 20px !important;
  border:2px solid rgba(251,191,36,.9) !important; border-radius:16px !important;
  background:rgba(9,25,43,.78) !important;
  box-shadow:0 0 28px rgba(251,191,36,.22) !important;
}
@media (prefers-reduced-motion: reduce) {
  .motion-running *, .motion-running *::before, .motion-running *::after {
    animation-duration: .01ms !important;
    transition-duration: .01ms !important;
  }
}
"""

TRANSITION_SEQUENCE = ("fade", "dissolve", "wipe", "cut")
MOTION_SEQUENCE = (
    "slow_zoom_in", "pan_left", "slow_zoom_out", "pan_right",
    "parallax", "pan_up", "pan_down",
)


def resolve_slide_motion(index, requested=None):
    """Preserve explicit camera moves; rotate deterministic moves for missing/auto values."""
    value = str(requested or "").strip().lower()
    valid = set(MOTION_SEQUENCE) | {"static"}
    if value in valid:
        return value
    try:
        position = max(1, int(index)) - 1
    except (TypeError, ValueError):
        position = 0
    return MOTION_SEQUENCE[position % len(MOTION_SEQUENCE)]


CHAPTER_TRANSITION_SEQUENCE = ("fade", "dissolve")
CONTRAST_RELATIONS = {"contrast", "comparison", "counterpoint", "vs"}
TIME_RELATIONS = {"time", "timeline", "chronology", "sequence"}


def infer_transition_relation(scene):
    """段落關係推斷：對比版型/反方角色→contrast，時間軸版型→time。"""
    scene = scene if isinstance(scene, dict) else {}
    layout = str(scene.get("layout") or scene.get("layout_type") or "").strip().lower()
    role = str(scene.get("role") or scene.get("narrative_role") or "").strip().lower()
    chart = str(scene.get("chart") or "").strip().lower()
    if layout in {"comparison", "vs", "vs_cards"} or role == "counterpoint":
        return "contrast"
    if layout in {"timeline", "timeline_steps", "process_flow"} or chart in {"timeline", "line_trend"}:
        return "time"
    return None


def resolve_slide_transition(index, requested=None, *, chapter_boundary=False,
                             relation=None, chapter_index=None):
    """轉場依段落邏輯（合理性 (j)，Mo 2026-12-24）：只在章節邊界用
    fade/dissolve/wipe，非邊界一律硬切；對比段 wipe、時間推進 fade、
    一般章節 fade/dissolve 依章序輪替。顯式指定保留（編輯意圖優先）。"""
    value = str(requested or "").strip().lower()
    if value in TRANSITION_SEQUENCE:
        return value
    if not chapter_boundary:
        return "cut"
    rel = str(relation or "").strip().lower()
    if rel in CONTRAST_RELATIONS:
        return "wipe"
    if rel in TIME_RELATIONS:
        return "fade"
    try:
        position = max(1, int(chapter_index if chapter_index is not None else index)) - 1
    except (TypeError, ValueError):
        position = 0
    return CHAPTER_TRANSITION_SEQUENCE[position % len(CHAPTER_TRANSITION_SEQUENCE)]


def transition_plan_reasons(scenes):
    """逐幕轉場稽核（report）：非章節邊界卻用非 cut 轉場＝轉場亂入。
    scenes 每幕 dict 可帶 transition/chapter_boundary。"""
    reasons = []
    for index, scene in enumerate(scenes or [], 1):
        scene = scene if isinstance(scene, dict) else {}
        transition = str(scene.get("transition") or "").strip().lower()
        if transition and transition != "cut" and not scene.get("chapter_boundary"):
            reasons.append(
                f"scene{index}:non_boundary_transition:{transition}")
    return reasons


def build_scene_motion_attributes(scene):
    """Return safe data attributes used by the shared narrative motion controller."""
    scene = scene if isinstance(scene, dict) else {}
    direction = scene.get("visual_direction")
    direction = direction if isinstance(direction, dict) else {}
    role = str(direction.get("narrative_role") or scene.get("narrative_role") or "context").strip().lower()
    beat = str(direction.get("visual_beat") or scene.get("visual_beat") or "world_building").strip().lower()
    allowed_roles = {"hook", "context", "tension", "mechanism", "evidence", "counterpoint", "payoff"}
    allowed_beats = {
        "cinematic_hook", "world_building", "visual_conflict",
        "mechanism_reveal", "evidence_reveal", "counterpoint_turn",
        "cinematic_payoff",
    }
    if role not in allowed_roles:
        role = "context"
    if beat not in allowed_beats:
        beat = "world_building"
    return (
        f'data-narrative-role="{html.escape(role, quote=True)}" '
        f'data-visual-beat="{html.escape(beat, quote=True)}"'
    )


def build_motion_script(duration, mode="daily", motion="auto", transition="auto", index=1,
                        *, chapter_boundary=False, relation=None, chapter_index=None):
    """Build the shared browser animation controller."""
    try:
        duration = max(0.5, min(600.0, float(duration)))
    except (TypeError, ValueError):
        duration = 12.0
    mode = mode if mode in {"daily", "story"} else "daily"
    motion = resolve_slide_motion(index, motion)
    transition = resolve_slide_transition(
        index, transition, chapter_boundary=chapter_boundary,
        relation=relation, chapter_index=chapter_index)
    script = r"""
(function () {
  const duration = __DURATION__;
  const mode = __MODE__;
  const motionHint = __MOTION__;
  const transitionHint = __TRANSITION__;
  const root = document.querySelector(".slide-stage, .stage");
  if (!root || root.dataset.motionEngineInstalled === "1") return;
  const narrativeRole = root.dataset.narrativeRole || "context";
  root.classList.add("narrative-" + narrativeRole);
  root.dataset.motionEngineInstalled = "1";
  let started = false;
  const reduceMotion = window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function play(el, frames, options) {
    if (!el || reduceMotion || typeof el.animate !== "function") return;
    try {
      const animation = el.animate(frames, Object.assign({
        duration: 620, easing: "cubic-bezier(.2,.8,.2,1)", fill: "both"
      }, options || {}));
      animation.playbackRate = window.__slideTimeScale || 1;
    } catch (error) {
      console.warn("[SLIDE_MOTION] animation skipped");
    }
  }
  function cameraFrames() {
    const directions = {
      slow_zoom_in: [{transform:"scale(1)"},{transform:"scale(1.075)"}],
      slow_zoom_out: [{transform:"scale(1.075)"},{transform:"scale(1)"}],
      pan_left: [{transform:"scale(1.06) translateX(1.5%)"},{transform:"scale(1.06) translateX(-1.5%)"}],
      pan_right: [{transform:"scale(1.06) translateX(-1.5%)"},{transform:"scale(1.06) translateX(1.5%)"}],
      pan_up: [{transform:"scale(1.06) translateY(1.5%)"},{transform:"scale(1.06) translateY(-1.5%)"}],
      pan_down: [{transform:"scale(1.06) translateY(-1.5%)"},{transform:"scale(1.06) translateY(1.5%)"}],
      parallax: [{transform:"scale(1.015) translate3d(-.5%,.3%,0)"},{transform:"scale(1.075) translate3d(.5%,-.3%,0)"}]
    };
    return directions[motionHint] || directions.slow_zoom_in;
  }
  function animateActive(el) {
    if (!el || el.dataset.motionActivated === "1") return;
    el.dataset.motionActivated = "1";
    play(el, [
      {opacity:0, transform:"translateY(18px) scale(.965)"},
      {opacity:1, transform:"translateY(0) scale(1.015)", offset:.72},
      {opacity:1, transform:"translateY(0) scale(1)"}
    ], {duration:680});
    const metricValue = el.querySelector && el.querySelector(".metric-value");
    if (metricValue) play(metricValue, [
      {opacity:.25, transform:"scale(.72)"},
      {opacity:1, transform:"scale(1.12)", offset:.72},
      {opacity:1, transform:"scale(1)"}
    ], {duration:760, delay:120, easing:"cubic-bezier(.16,1,.3,1)"});
    if (el.querySelectorAll) el.querySelectorAll(".news-marker").forEach(marker => {
      play(marker, [{backgroundSize:"0% 100%"},{backgroundSize:"100% 100%"}],
        {duration:720, delay:90, easing:"cubic-bezier(.16,1,.3,1)"});
    });
    const comparisonBar = el.querySelector && el.querySelector(".comparison-bar-track i");
    if (comparisonBar) play(comparisonBar, [
      {transform:"scaleX(0)"},{transform:"scaleX(1)"}
    ], {duration:950, delay:150, easing:"cubic-bezier(.16,1,.3,1)"});
    const spotlightValue = el.querySelector && el.querySelector(".metric-spotlight-value");
    if (spotlightValue) play(spotlightValue, [
      {opacity:.25, transform:"scale(.78)"},{opacity:1, transform:"scale(1.04)", offset:.72},
      {opacity:1, transform:"scale(1)"}
    ], {duration:820, delay:100, easing:"cubic-bezier(.16,1,.3,1)"});
  }
  function start() {
    if (started) return;
    started = true;
    root.classList.add("motion-running");
    const transitionTarget = root.querySelector(".frame, .lower, main") || root;
    const transitionFrames = {
      fade: [{opacity:0},{opacity:1}],
      dissolve: [{opacity:0,filter:"blur(9px)",transform:"scale(1.012)"},
                 {opacity:1,filter:"blur(0px)",transform:"scale(1)"}],
      wipe: [{clipPath:"inset(0 100% 0 0)"},{clipPath:"inset(0 0 0 0)"}]
    };
    if (transitionHint !== "cut" && transitionFrames[transitionHint]) {
      play(transitionTarget, transitionFrames[transitionHint], {
        duration:520, easing:"cubic-bezier(.22,1,.36,1)"
      });
    }
    const media = root.querySelector(".broll, .broll-bg, .visual-panel img, .visual-panel video");
    const cameraTarget = media;
    if (cameraTarget && motionHint !== "static") {
      // Camera movement is reserved for real photographic/video media.
      // Native slide regions and content cards never receive automatic camera
      // transforms; purposeful reveal animations below remain enabled.
      // Daily slides often stay on screen for 80–150 seconds. A single
      // duration-length pan is almost imperceptible; use restrained alternating
      // camera cycles so the footage keeps breathing without abrupt loop resets.
      const cameraOptions = mode === "story" ? {
        duration:9000,
        iterations:Math.max(1, Math.ceil(duration / 9)),
        direction:"alternate",
        easing:"ease-in-out"
      } : {
        // Daily B-roll needs visible but restrained movement across long scenes.
        duration:18000,
        iterations:Math.max(1, Math.ceil(duration / 18)),
        direction:"alternate",
        easing:"ease-in-out"
      };
      play(cameraTarget, cameraFrames(), cameraOptions);
    }
    const title = root.querySelector("h1, .big");
    const titleChoreography = {
      hook: [
        {opacity:0, transform:"translateY(30px) scale(.88)", filter:"blur(8px)", clipPath:"inset(0 0 35% 0)"},
        {opacity:1, transform:"translateY(0) scale(1)", filter:"blur(0)", clipPath:"inset(0 0 0 0)"}
      ],
      context: [
        {opacity:.12, transform:"translateX(-26px)"},
        {opacity:1, transform:"translateX(0)"}
      ],
      tension: [
        {opacity:0, transform:"scale(.9)", filter:"blur(5px)"},
        {opacity:1, transform:"scale(1)", filter:"blur(0)"}
      ],
      mechanism: [
        {opacity:0, transform:"translateY(24px) rotateX(12deg)"},
        {opacity:1, transform:"translateY(0) rotateX(0deg)"}
      ],
      evidence: [
        {opacity:0, transform:"translateY(16px) scale(.96)"},
        {opacity:1, transform:"translateY(0) scale(1)"}
      ],
      counterpoint: [
        {opacity:0, transform:"translateX(34px)"},
        {opacity:1, transform:"translateX(0)"}
      ],
      payoff: [
        {opacity:0, transform:"translateY(26px) scale(.94)"},
        {opacity:1, transform:"translateY(0) scale(1.025)", offset:.78},
        {opacity:1, transform:"translateY(0) scale(1)"}
      ]
    };
    if (title) play(title, titleChoreography[narrativeRole] || titleChoreography.context, {
      duration:narrativeRole === "hook" || narrativeRole === "payoff" ? 920 : 720,
      easing:narrativeRole === "tension" ? "cubic-bezier(.16,1,.3,1)" : "cubic-bezier(.2,.8,.2,1)"
    });
    const cards = Array.from(root.querySelectorAll(
      (mode === "story" ? ".timeline-card, .step-card, .step-node, .timeline-step, " :
        ".metric-card, .timeline-card, .step-card, .step-node, .timeline-step, ") +
      ".editorial-timeline-event, .comparison-bar-row, .metric-spotlight-comparison, .metric-spotlight-context"
    ));
    cards.forEach((card,index) => play(card, [
      {opacity:0, transform:"translateY(22px) scale(.91)"},
      {opacity:1, transform:"translateY(0) scale(1)"}
    ], {duration:620, delay:Math.min(index*180,900)}));
    const rows = mode === "story" ? [] : Array.from(root.querySelectorAll(".chart-row"));
    rows.forEach((row,index) => play(row, [
      {opacity:0, transform:"translateX(24px)"},
      {opacity:1, transform:"translateX(0)"}
    ], {duration:560, delay:Math.min(index*140,840)}));
    const bars = mode === "story" ? [] : Array.from(root.querySelectorAll(".chart-bar, .chart-track > span"));
    bars.forEach((bar,index) => play(bar, [
      {transform:"scaleX(0)"},{transform:"scaleX(1)"}
    ], {duration:900, delay:260+Math.min(index*160,960), easing:"cubic-bezier(.16,1,.3,1)"}));
    root.querySelectorAll(".is-active, .active, .is-flow-active").forEach(animateActive);

    const values = mode === "story" ? [] : Array.from(root.querySelectorAll(".metric-value, .gauge-value"));
    values.forEach((value,index) => play(value, [
      {opacity:.35, transform:"scale(.78)"},
      {opacity:1, transform:"scale(1.12)", offset:.72},
      {opacity:1, transform:"scale(1)"}
    ], {duration:760, delay:350+index*150}));
    root.querySelectorAll("svg path, svg line, svg polyline").forEach(path => {
      if (typeof path.getTotalLength !== "function") return;
      try {
        const length = path.getTotalLength();
        path.style.strokeDasharray = String(length);
        path.style.strokeDashoffset = String(length);
        play(path, [{strokeDashoffset:length},{strokeDashoffset:0}],
          {duration:Math.min(1600,duration*180),delay:250});
      } catch (_) {}
    });
    const choreographySelectors = {
      tension: ".versus-panel, .insight, .step-card",
      mechanism: ".process-flow-node, .process-flow-arrow, .insight",
      evidence: ".metric-card, .comparison-bar-row, .editorial-timeline-event, .chart-row",
      counterpoint: ".versus-panel, .insight",
      payoff: ".metric-spotlight-main, .news-takeaway, .metric-card"
    };
    const roleSelector = choreographySelectors[narrativeRole];
    if (roleSelector) {
      root.querySelectorAll(roleSelector).forEach((node, index) => {
        const from = narrativeRole === "counterpoint"
          ? {opacity:0, transform:"translateX(28px) scale(.97)"}
          : narrativeRole === "tension"
            ? {opacity:0, transform:"translateY(18px) scale(.92)", filter:"blur(3px)"}
            : {opacity:0, transform:"translateY(20px) scale(.96)"};
        const to = narrativeRole === "tension"
          ? {opacity:1, transform:"translateY(0) scale(1)", filter:"blur(0)"}
          : {opacity:1, transform:"translate(0) scale(1)"};
        play(node, [from, to], {
          duration:760,
          delay:Math.min(index * (narrativeRole === "mechanism" ? 190 : 135), 760),
          easing:"cubic-bezier(.16,1,.3,1)"
        });
      });
    }
    if (narrativeRole === "mechanism") {
      root.querySelectorAll(".process-flow-arrow, .timeline-arrow").forEach((arrow, index) => {
        play(arrow, [
          {opacity:.15, transform:"translateX(-8px) scale(.8)"},
          {opacity:1, transform:"translateX(0) scale(1.08)", offset:.7},
          {opacity:1, transform:"translateX(0) scale(1)"}
        ], {duration:620, delay:260 + index * 180});
      });
    }
  }
  const observer = new MutationObserver(records => {
    for (const record of records) {
      if (record.type !== "attributes" || !started) continue;
      const el = record.target;
      if (el.classList.contains("is-active") || el.classList.contains("active") ||
          el.classList.contains("is-flow-active") || el.classList.contains("is-revealed")) {
        animateActive(el);
      }
    }
  });
  observer.observe(root, {subtree:true, attributes:true, attributeFilter:["class"]});
  window.startPresentationMotion = start;
  if (mode === "story") {
    const original = window.startRevealTimeline;
    window.startRevealTimeline = function () {
      start();
      if (typeof original === "function") original();
    };
  }
})();
"""
    return (script.replace("__DURATION__", json.dumps(round(duration, 3)))
        .replace("__MODE__", json.dumps(mode))
        .replace("__MOTION__", json.dumps(motion))
        .replace("__TRANSITION__", json.dumps(transition))
    )
