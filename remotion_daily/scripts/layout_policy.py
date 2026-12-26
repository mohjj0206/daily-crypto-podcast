#!/usr/bin/env python3
"""Layout mix policy (Mo 2026-12-26): option 2 + option 4 only.

- split (二左右分割 素材60/簡報40): data-contrast scenes (bars>=2,
  chart points, cards>=3, gauge) and complex charts.
- bottom_bar (四底部資訊條 素材全幅): single-number scenes and the
  default for every other material scene.
Occlusion gate: card rect vs material subject rect overlap ratio;
over threshold auto-switches to the other layout (never blocks).
Canvas 1920x1080, subtitle band bottom 140px reserved.
"""
W, H, SUB = 1920, 1080, 140
THRESHOLD = 0.02

def subject_rect(item):
    f = (item.get("material") or {}).get("focus") if isinstance(item.get("material"), dict) else None
    if isinstance(f, (list, tuple)) and len(f) == 4:
        return tuple(float(v) for v in f)  # x,y,w,h fractions
    return (0.35, 0.18, 0.30, 0.52)  # assumed centre subject

def card_rect(layout):
    if layout == "split":
        return (0.60, 0.0, 0.40, (H - SUB) / H)
    if layout == "bottom_bar":
        return (300 / W, 800 / H, 1320 / W, 120 / H)
    return (0, 0, 0, 0)

def overlap_ratio(a, b):
    x = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    y = max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    area = a[2] * a[3]
    return (x * y / area) if area else 0.0

def is_contrast(item):
    t = item.get("type") or item.get("scene") or ""
    return bool((item.get("bars") and len(item["bars"]) >= 2)
                or item.get("points") or t in ("chart", "gauge", "bars")
                or (item.get("cards") and len(item["cards"]) >= 3))

def choose_layout(item):
    """Return (layout, reason). No material -> none (full chart)."""
    if item.get("material") is None:
        return "none", "no material, full-frame chart"
    if is_contrast(item):
        layout, reason = "split", "data contrast/complex chart -> 二左右分割"
    elif item.get("to") is not None:
        layout, reason = "bottom_bar", "single number -> 四底部資訊條"
    else:
        layout, reason = "bottom_bar", "material scene default -> 四底部資訊條"
    # Occlusion gate: overlap over threshold -> auto-switch, never block.
    subj = subject_rect(item)
    # For split, material is cropped to left 60%: subject maps into it.
    eff = (subj[0] * 0.6, subj[1], subj[2] * 0.6, subj[3]) if layout == "split" else subj
    ov = overlap_ratio(eff, card_rect(layout))
    if ov > THRESHOLD:
        other = "split" if layout == "bottom_bar" else "bottom_bar"
        eff2 = (subj[0] * 0.6, subj[1], subj[2] * 0.6, subj[3]) if other == "split" else subj
        if overlap_ratio(eff2, card_rect(other)) < ov:
            return other, f"occlusion {ov:.1%} > {THRESHOLD:.0%} auto-switch {layout}->{other}"
    return layout, reason

def apply_layouts(items):
    log = []
    for it in items:
        layout, reason = choose_layout(it)
        it["layout"] = layout
        log.append(f"{it.get('id')}: {layout} ({reason})")
    return log
