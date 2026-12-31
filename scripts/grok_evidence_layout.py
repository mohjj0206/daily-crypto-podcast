#!/usr/bin/env python3
"""GROK evidence/PiP layout template, copied from grokbot anti_scam_ep02.

Source (Mo 2026-12-31 praised O-byBVGU9Ns layout; learn it into program):
  mohjj0206/daily-crypto-podcast-grokbot @ feat/vtuber-30fps-engine-v2
  video_engine_v2/episodes/anti_scam_ep02/{engine_parts,shot_plan,build_main}.py
Episode content is NOT copied; only layout geometry, shot kinds and gates.

Layout essence (1920x1080, fps30):
- Full-frame moving B-roll background (never static card), darkened/blurred
  under evidence/steps/url_compare; bottom scrim keeps subtitles readable.
- Series pill top-left (54,38) yellow; red kicker pill + bold white headline
  with black stroke; speaker tag top-right (cat sky / dog yellow).
- Six shot kinds rotate by data shape, not by habit:
  broll / host / pip / evidence / steps / url_compare.
- evidence: real screenshots large & tight-cropped, aspect-locked, red
  outline, animated red boxes drawn over 0.35s with numbered badge,
  note chips in a band above the subtitle safe zone.
- pip: host studio window 700x394 rounded, yellow border, side alternates,
  headline opposite the window.
- steps: numbered cards appear one by one (1-col flow or 2-col grid).
- url_compare: split real-vs-fake cards, suffix highlighted.
- Host clip is ONE semantic/emotion-matched clip per line, ping-ponged if
  short; zero auto-rotation. Every B-roll background used at most once.
- Subtitle safe zone: no content below y=860 (notes end <=834).
"""
from __future__ import annotations

FPS = 30
W, H = 1920, 1080
SUBTITLE_SAFE_TOP = 860          # nothing may enter below this line
SERIES_PILL = dict(x=54, y=38, font=30, fill=(250, 204, 21), fg=(15, 23, 42))
KICKER_FILL = (220, 38, 38)
SPEAKER_ACCENT = {"cat": (125, 211, 252), "dog": (250, 204, 21)}
SPEAKER_TAG = {"cat": "以太喵", "dog": "比特汪"}

SHOT_KINDS = ("broll", "host", "pip", "evidence", "steps", "url_compare")

GEOMETRY = {
    "broll":    dict(scrim_start=720, kicker_xy=(70, 690), kicker_font=32,
                     headline_xy=(72, 760), headline_font=58, stroke=4),
    "host":     dict(scrim_start=800, kicker_xy=(54, 106), kicker_font=30,
                     headline_xy=(56, 176), headline_font=40, stroke=3,
                     tag_right=1866, tag_y=(40, 94)),
    "pip":      dict(scrim_start=700, window=(700, 394), window_y=148,
                     window_margin=48, border=(250, 204, 21), border_w=6,
                     radius=22, kicker_font=34, headline_font=54,
                     headline_max_w=1080, text_y=620),
    "evidence": dict(top=112, bottom_with_notes=755, bottom_no_notes=865,
                     side=28, gap=26, kicker_xy_x=250, kicker_y=34,
                     title_font=46, panel_outline=(248, 113, 113),
                     panel_outline_w=5, panel_radius=16,
                     box_color=(255, 59, 48), box_w=8, box_draw_s=0.35,
                     badge_r=24, note_chip_y=772, note_chip_h=62,
                     bg_dark=0.30, bg_blur=8),
    "steps":    dict(kicker_xy=(54, 112), title_xy=(56, 180), title_font=60,
                     one_col=dict(x=(120, 1800), y0=290, bottom=845, gap=14),
                     two_col=dict(card_w=860, card_h=200, x0=80, y0=300,
                                  col_gap=40, row_gap=36),
                     bg_dark=0.25, bg_blur=5),
    "url_compare": dict(card_y=148, card_w=868, card_h=685,
                        left_x=64, right_x=988, radius=26, border_w=6,
                        real_outline=(34, 197, 94), fake_outline=(239, 68, 68),
                        bg_dark=0.32, bg_blur=6),
}
ENC = ["-r", str(FPS), "-fps_mode", "cfr", "-an", "-c:v", "libx264",
       "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]


def layout_spec() -> dict:
    return dict(fps=FPS, size=(W, H), subtitle_safe_top=SUBTITLE_SAFE_TOP,
                series_pill=SERIES_PILL, kicker_fill=KICKER_FILL,
                speaker_accent=SPEAKER_ACCENT, geometry=GEOMETRY, enc=ENC)


def validate_shot_plan(plan: dict) -> list[str]:
    """Fail-closed gate for a GROK-layout shot plan. Returns error strings.

    plan: {beat_id: [shot, ...]}; shot kinds/fields as in shot_plan.py
    (broll: src; host: clip; pip: src+clip+side; evidence: bg+panels;
     steps: bg+steps+cols; url_compare: bg). kicker/headline/title optional
    per kind but evidence/steps/url_compare must carry a kicker or title.
    """
    errs: list[str] = []
    if not plan:
        return ["empty shot plan"]
    used_bg: dict[str, str] = {}
    kinds_seen: set[str] = set()
    for beat, shots in plan.items():
        if not shots:
            errs.append(f"{beat}: no shot")
            continue
        for sh in shots:
            kind = sh.get("kind")
            kinds_seen.add(kind)
            if kind not in SHOT_KINDS:
                errs.append(f"{beat}: unknown shot kind {kind!r}")
                continue
            bg = sh.get("src") or sh.get("bg")
            if kind in ("broll", "pip", "evidence", "steps", "url_compare"):
                if not bg:
                    errs.append(f"{beat}: {kind} missing background src")
                elif bg in used_bg:
                    errs.append(f"{beat}: background {bg!r} reused "
                                f"(first at {used_bg[bg]}); B-roll once only")
                else:
                    used_bg[bg] = beat
            if kind in ("host", "pip") and not sh.get("clip"):
                errs.append(f"{beat}: {kind} missing semantic host clip")
            if kind == "pip" and sh.get("side", "right") not in ("left", "right"):
                errs.append(f"{beat}: pip side must be left/right")
            if kind == "evidence":
                panels = sh.get("panels") or []
                if not panels:
                    errs.append(f"{beat}: evidence needs >=1 real screenshot panel")
                if not (sh.get("kicker") or sh.get("title")):
                    errs.append(f"{beat}: evidence needs kicker/title")
                for p in panels:
                    if not p.get("img"):
                        errs.append(f"{beat}: evidence panel missing img")
                    crop = p.get("crop")
                    for bx in p.get("boxes", []):
                        if len(bx) < 5:
                            errs.append(f"{beat}: red box needs x0,y0,x1,y1,t_app")
                            continue
                        x0, y0, x1, y1 = bx[:4]
                        if not (x0 < x1 and y0 < y1):
                            errs.append(f"{beat}: red box not axis-aligned {bx[:4]}")
                        if crop and not (crop[0] <= x0 and crop[1] <= y0
                                         and x1 <= crop[2] and y1 <= crop[3]):
                            errs.append(f"{beat}: red box {bx[:4]} outside crop {crop}")
            if kind == "steps":
                steps = sh.get("steps") or []
                if not 2 <= len(steps) <= 6:
                    errs.append(f"{beat}: steps count {len(steps)} not in 2..6")
                if sh.get("cols", 1) not in (1, 2):
                    errs.append(f"{beat}: steps cols must be 1 or 2")
                if not (sh.get("kicker") or sh.get("title")):
                    errs.append(f"{beat}: steps needs kicker/title")
            head = sh.get("headline") or ""
            if len(head) > 42:
                errs.append(f"{beat}: headline {len(head)} chars > 42, will overflow")
    # A long-form episode in this layout must actually rotate shot kinds:
    # evidence + host/pip + one of steps/url_compare/broll (anti static-card).
    if len(plan) >= 12:
        if "evidence" not in kinds_seen:
            errs.append("plan >=12 beats but no evidence shot (real screenshots)")
        if not ({"host", "pip"} & kinds_seen):
            errs.append("plan >=12 beats but no host/pip shot")
        if len(kinds_seen) < 4:
            errs.append(f"plan >=12 beats but only {len(kinds_seen)} shot kinds; "
                        "rotate >=4 kinds by data shape")
    return errs


def check_grok_evidence_layout(plan: dict) -> None:
    errs = validate_shot_plan(plan)
    if errs:
        raise ValueError("GROK evidence layout gate failed:\n- " + "\n- ".join(errs))


def validate_grok_distribution(lines) -> list[str]:
    """Big-change gate (Mo 2026-12-31: teal_right colour swap = <60).

    A GROK evidence episode must visibly rotate structure, not recolour
    the old card layout: all six shot kinds present, no kind dominates,
    steps <=25%, host+pip <=45%, evidence >=3 scenes, url_compare >=1,
    pip sides alternate. Fail-closed before rendering.
    """
    from collections import Counter
    errs: list[str] = []
    total = len(lines or [])
    if total < 12:
        return [f"GROK evidence 長片幕數 {total} < 12"]
    c = Counter(l.get("shot", "?") for l in lines)
    for kind in SHOT_KINDS:
        if c.get(kind, 0) == 0:
            errs.append(f"GROK 版型缺 {kind} 幕，六種 shot 必須全用")
    for kind, n in c.items():
        if kind in SHOT_KINDS and n / total > 0.35:
            errs.append(f"{kind} 占比 {n}/{total} 超過 35%，版型單調")
    if c.get("steps", 0) / total > 0.25:
        errs.append(f"steps 占比 {c['steps']}/{total} 超過 25%")
    if (c.get("host", 0) + c.get("pip", 0)) / total > 0.45:
        errs.append("host+pip 占比超過 45%，證據/資訊幕不足")
    if c.get("evidence", 0) < 3:
        errs.append(f"evidence 幕僅 {c.get('evidence', 0)}，至少 3")
    sides = [l.get("side", "right") for l in lines if l.get("shot") == "pip"]
    if len(sides) >= 2 and len(set(sides)) < 2:
        errs.append("pip 主播窗未左右交替")
    # No three same-kind scenes in a row (visible monotony)
    run_kind, run_n = None, 0
    for l in lines:
        run_n = run_n + 1 if l.get("shot") == run_kind else 1
        run_kind = l.get("shot")
        if run_n >= 3:
            errs.append(f"連續 3 幕同為 {run_kind}，必須輪替")
            break
    return errs
