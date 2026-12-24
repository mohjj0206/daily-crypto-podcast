"""GROK BOT video_engine_v2 技巧的正式管線疊加層（2026-12-20）。

Mo 指示「能學的都學一學，應用到下次影片製作」。v2 隔離引擎的
sprite 耳位未符一前一後定版，不得換正式主播；本模組只學其動態
手法，套在現有主播/圖卡上：數據場景（surge/fear gauge/ETF tug
-of-war）、雙主持聽者反應徽章、口型平滑聲波環、逐字字幕關鍵詞
高亮、相聲節奏氣泡、30fps Canvas 動態框。老莫手勢片段與去背
不在此模組（mask 預設關，觸發時走 laomo_v2 整幅片段）。

所有數字只來自 scene/spec 已查證值；找不到對應數字就不畫數字，
絕不編造。繪製失敗回傳 False，不擋片。
"""
from __future__ import annotations

import math
import re

V2_TECHNIQUES = (
    "v2_canvas_30fps_scene", "v2_banter_listener_badge",
    "v2_lipsync_blink_ring", "v2_wordboundary_highlight",
    "v2_surge_chart", "v2_fear_gauge", "v2_etf_tugofwar",
    "v2_crosstalk_rhythm", "v2_procedural_sfx_wave",
    "v2_shorts_9x16_frame", "v2_laomo_gesture_tvcard",
    # Cycle 2+3 (grokbot 69102f7): editorial scenes
    "v2_scale_metaphor", "v2_editorial_callout",
    "v2_frontier_curve", "v2_chapter_rail",
    # Cycle 4 (grokbot 55451ab): Solana visuals scenes
    "v2_sol_chapter_divider", "v2_sol_quote_card",
    "v2_sol_cycle_chart", "v2_sol_etf_flows", "v2_sol_timeline",
    # Cycle 5 (grokbot 03d9b01): evolution v5 templates
    "v2_psychology_gauge", "v2_evidence_board", "v2_laomo_desk",
    # Cycle 6 (grokbot b523b4f): evolution v6 templates
    "v2_hidden_mechanism", "v2_timeline_domino",
    # Cold wallet (grokbot 981fc65): concept diagrams, verified numbers only
    "v2_cw_protection_boundary", "v2_cw_address_anatomy",
    "v2_cw_signature_types",
    # Cycle 7 (grokbot 855db90): evolution v7 templates
    "v2_macro_contagion", "v2_leverage_decay", "v2_orderflow_ledger",
    # Cycle 8 (grokbot 4f78787): evolution v8 templates
    "v2_expectation_flip", "v2_stablecoin_ebb_tide",
)

# 非 v2 學入技巧（2026-12-22 技巧審計：46 overlay 中 21 非 v2
# 選了畫不出、假記 applied）。全部補可見繪製（見
# _draw_learned_overlay），與 v2 同池依內容資格＋歷史輪替，
# 不再插隊、不再餓死、不再假記。
LEARNED_OVERLAY_TECHNIQUES = (
    "full_frame_material", "indicator_big_title",
    "chart_emphasis_trio", "split_screen_compare",
    "metaphor_scene", "simplified_redraw", "table_crop_circle",
    "new_element_per_line", "fixed_subtitle_sync",
    "storyboard_alignment", "frameless_fullbleed",
    "smooth_rolling_number", "headline_highlighter",
    "fund_flow_particles", "conflict_number_hook",
    "speaking_ring_anchor", "cinematic_fullbleed_broll",
    "camera_push_grade", "host_window_punchin",
    "sound_design_hits", "number_landing_ritual",
)
DRAWABLE_OVERLAY_TECHNIQUES = V2_TECHNIQUES + LEARNED_OVERLAY_TECHNIQUES

# 簡報底圖上的技巧徽章符號：絕不用數字，否則會被讀成數據值
# （2026-12-24 日報 scene7 恐懼指數 10 旁出現綠色「12」徽章，
# 與旁白矛盾，嚴格審查擋公開）。
BADGE_SYMBOLS = {"gauge": "+", "chart": "%", "tug": "VS",
                 "badge": "!", "wave": "~", "rail": ">",
                 "callout": "?", "highlight": "*", "curve": "/",
                 "ring": "o", "board": "#", "card": "="}


# GROK BOT 手法參數（拆解自 video_engine_v2，見
# docs/GROKBOT_TECHNIQUE_PLAYBOOK.md；供各線重用與補庫 brief）
V2_PARAMS = {
    "fps": 30,
    "lipsync": {"rms_smooth_frames": 5, "min_hold_frames": 4,
                "peak_hold_frames": 5, "mouth_states": 4},
    "blink": {"cat_period_s": 2.85, "dog_period_s": 3.10,
              "blink_frames": 5, "cat_offset_s": 0.60,
              "dog_offset_s": 1.05},
    "pose_tilt_deg": (8, 12),
    "badge_pop_delay_s": 0.10,
    "element_ease_s": (0.55, 0.85),
    "stagger_row_delay_s": 0.14,
    "kpi_slam": {"delay_s": 0.18, "land_s": 0.55},
    "headline_zoom": {"from": 0.94, "to": 1.02, "dur_s": 2.6,
                      "highlight_delay_s": 0.35, "highlight_s": 0.85},
    "bgm_duck": {"voice_gain": 0.30, "idle_gain": 0.88,
                 "envelope_thresh": 0.015},
    "tts_trim": {"thresh": 0.012, "pad_ms": 22},
    "master_lufs": -14,
    "poses": ("neutral", "point_explain", "excited_pump",
              "shocked_lean", "thinking_chin", "smirk_roast"),
    "scale_metaphor": {"sync_t": 1.65, "slam_frac": 0.45,
                       "breath_amp": 0.012, "breath_hz": 2.4},
    "chapter_rail": {"bar_px": 4, "label_px": 24},
    "uniqueness_guard": "same asset once per episode (hard fail)",
    "speaker_bound": {"push_in": 0.035, "focus_speaker_gain": 1.06,
                      "focus_listener_gain": 0.76, "scrim_top_y": 910},
    "sol_visuals": {"chapter_divider": "emblem+chapter", "quote_card": "quote+attribution", "cycle_chart": "verified series only", "etf_flows": "in/out bars verified", "timeline": "dated milestones verified"},
    "storytelling": {"rules": 10, "pre_script_qa": 6},
    "evolution_v5": {"psychology_gauge": "verified 0-100 only", "evidence_board": "spotlight+pin+wire+stamp", "laomo_desk": "TV inset 4pct, whole clip no keying"},
    "evolution_v6": {"hidden_mechanism": "surface KPI -> xray bridge -> verified bars only", "timeline_domino": "dated nodes verified only, now node highlighted", "vtuber_stabilizer": "static-anchor median lock, opt-in clips, ear check still required"},
    "cold_wallet": {"protection_boundary": "hot/cold zones, no invented stats", "address_anatomy": "head/tail check concept", "signature_types": "blind vs clear signing concept"},
    "joke_regimes": ("extreme_fear", "short_squeeze",
                     "etf_divergence", "regulation_bullish", "rally"),
}

_CYAN = (56, 189, 248, 255)
_ORANGE = (249, 115, 22, 255)
_YELLOW = (250, 204, 21, 255)
_GREEN = (34, 197, 94, 255)
_RED = (239, 68, 68, 255)
_DARK = (7, 17, 34, 215)
_WHITE = (255, 255, 255, 255)


# 同幕文字去重（Mo 2026-12-24 09:17 截圖：今天日報同一幕
# 「假期先別追價」標題條＋highlighter 黃條＋白字同文三次、
# 「三個方向不一致」標題＋callout 同文）。底層標題條已畫
# slide_title，overlay 不得再畫相同正規化文字；無不同資訊
# （數字/意義標籤/章節）就只畫圖形不畫字，不退回固定版型。
def _norm_text(value) -> str:
    return re.sub(r"[\s，。；：、！？·・|/\\\-_()（）\[\]]+",
                  "", str(value or "")).lower()

def _scene_title(scene) -> str:
    scene = scene or {}
    return str(scene.get("slide_title") or scene.get("title_zh")
               or "").strip()

def _numeric_core(value) -> str:
    """數字核心：+3.6% / 3.6 / 121億美元 / 121億 視為同值。"""
    m = re.search(r"[+-]?[\d,]+(?:\.\d+)?", str(value or ""))
    if not m:
        return ""
    try:
        return f"{float(m.group(0).replace(',', '')):g}"
    except ValueError:
        return ""


def _distinct_overlay_text(scene, candidates, taken=()) -> str:
    """回傳第一個與標題及 taken 皆不同的候選文字，否則空字串。

    同值數字不同寫法（+3.6% 與 3.6、121億美元 與 121億）也算
    重複（2026-12-24 preview 繪製層缺陷：同值畫兩次）。"""
    blocked = {_norm_text(_scene_title(scene))}
    blocked |= {_norm_text(t) for t in taken}
    blocked.discard("")
    blocked_num = {_numeric_core(t) for t in taken}
    blocked_num.discard("")
    for cand in candidates or []:
        text = str(cand or "").strip()
        if not text or _norm_text(text) in blocked:
            continue
        core = _numeric_core(text)
        # 純數字候選與已用同值即重複；帶意義詞的標籤不受影響
        if core and core in blocked_num and \
                re.fullmatch(r"[+\-]?[\d,.]+\s*(%|億美元|億|萬美元|萬|美元|顆)?",
                             text):
            continue
        return text
    return ""

def _overlay_label(scene, taken=()) -> str:
    """overlay 可畫的不同資訊：rows label/display、章節、數字標籤。"""
    scene = scene or {}
    rows = merged_scene_rows(scene)
    cands = []
    for row in rows:
        cands += [row.get("label"), row.get("display")]
    cands.append(scene.get("chapter"))
    for num in scene.get("numbers") or []:
        if isinstance(num, dict):
            cands += [num.get("label_zh"), num.get("context_zh")]
    return _distinct_overlay_text(scene, cands, taken)


def _font(size):
    from PIL import ImageFont
    for p in ("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def merged_scene_rows(scene):
    """series 併入（2026-12-22 審計）：numbers＋series＋
    presentation_spec/chart_spec/bignum_spec 的 series 全部合併
    去重，overlay 不再只看 numbers 而漏掉圖卡 series。"""
    scene = scene or {}
    rows, seen = [], set()
    sources = [scene.get("numbers"), scene.get("series")]
    for key in ("presentation_spec", "chart_spec"):
        spec = scene.get(key) or {}
        if isinstance(spec, dict):
            sources.append(spec.get("series"))
    bignum = scene.get("bignum_spec") or {}
    if isinstance(bignum, dict) and bignum.get("value") is not None:
        sources.append([{"label": bignum.get("title_zh"),
                         "value": bignum.get("value"),
                         "display": bignum.get("display")}])
    for source in sources:
        for row in source or []:
            if not isinstance(row, dict):
                continue
            key = (str(row.get("label") or row.get("context_zh") or ""),
                   row.get("value"),
                   str(row.get("display") or row.get("label_zh") or ""))
            if key in seen:
                continue
            seen.add(key)
            rows.append({
                "label": str(row.get("label") or row.get("context_zh")
                             or ""),
                "value": row.get("value"),
                "display": str(row.get("display")
                               or row.get("label_zh") or ""),
                "kind": row.get("kind"),
                "unit": row.get("unit"),
                "time_label": row.get("time_label"),
            })
    # 繪製層守門（2026-12-24 preview）：overlay 繞過 choose 的
    # sanitize，衍生百分比小柱/同值重複/同名標籤直接上畫面。
    try:
        from media.rationality_gate import sanitize_series
        rows = sanitize_series(rows)
    except Exception:
        pass
    # 同名標籤區分：現價 vs 最大痛點（標題/旁白有最大痛點時），
    # 其餘同名依序加對照詞，柱下標籤必須可區分。
    labels = [r.get("label") or "" for r in rows]
    haystack = str(scene.get("slide_title") or "") + str(
        scene.get("text") or "")
    seen_dup: dict[str, int] = {}
    for row in rows:
        lab = row.get("label") or ""
        if lab and labels.count(lab) > 1:
            idx = seen_dup.get(lab, 0)
            seen_dup[lab] = idx + 1
            if "最大痛點" in haystack and "價格" in lab:
                row["label"] = ("現價" if idx == 0 else "最大痛點")
            elif idx:
                row["label"] = f"{lab}（對照）"
    return rows


def _scene_value(scene, lo=None, hi=None):
    """從併入後的 rows 取已查證值；範圍不符回 None。"""
    vals = [float(r["value"]) for r in merged_scene_rows(scene)
            if isinstance(r.get("value"), (int, float))]
    for v in vals:
        if lo is not None and v < lo:
            continue
        if hi is not None and v > hi:
            continue
        return v
    return None


def _draw_learned_overlay(d, technique, scene, w, h, s):
    """21 項非 v2 學入技巧的可見繪製（2026-12-22 審計補齊）。

    每項都畫內容衍生元素（標籤/數值/series 長條/關鍵詞），
    不是空殼框；無對應內容時資格判定（presentation_techniques.
    eligible_overlay_techniques）根本不會選到它。
    """
    import re
    rows = merged_scene_rows(scene)
    vals = [float(r["value"]) for r in rows
            if isinstance(r.get("value"), (int, float))]
    title = _scene_title(scene) or str(scene.get("chapter") or "本集重點")
    title = title[:24]
    # 去重：label/disp 只用與標題不同的資訊，退回 title 即三重複
    _num0 = (scene.get("numbers") or [{}])[0]
    label = _distinct_overlay_text(
        scene, [rows[0].get("label") if rows else "",
                _num0.get("label_zh") if isinstance(_num0, dict) else "",
                _num0.get("context_zh") if isinstance(_num0, dict) else "",
                scene.get("chapter")])[:24]
    # 科學記號禁止上畫面（1.21e+10 -> 121 億，Mo 2026-12-24）
    try:
        from media.rationality_gate import (clean_display_text,
                                            format_display_value)
        _disp_cands = [clean_display_text(rows[0].get("display"))
                       if rows else "",
                       format_display_value(vals[0]) if vals else ""]
    except Exception:
        _disp_cands = [rows[0].get("display") if rows else "",
                       f"{vals[0]:,.0f}" if vals else ""]
    disp = _distinct_overlay_text(scene, _disp_cands,
                                  taken=(label,))[:24]
    text = str(scene.get("text") or title)

    def chip(x, y, txt, fill, ink=(15, 23, 42, 255), size=42):
        # 實測文字寬＋夾在畫面內（2026-12-23：估寬 chip 截斷/溢出）
        txt = str(txt or "").strip()
        if not txt:
            return 0
        font = _font(int(size * s))
        max_tw = w - int(96 * s)
        while txt and d.textbbox((0, 0), txt, font=font)[2] > max_tw - int(56 * s):
            txt = txt[:-1]
        tw = d.textbbox((0, 0), txt, font=font)[2] + int(56 * s)
        x = max(int(24 * s), min(x, w - tw - int(24 * s)))
        d.rounded_rectangle([x, y, x + tw, y + int(84 * s)],
                            int(18 * s), fill=fill)
        d.text((x + int(28 * s), y + int(42 * s)), txt, fill=ink,
               font=font, anchor="lm")
        return tw

    def bars(x0, y0, bw, bh, colors=(_CYAN, _ORANGE, _YELLOW, _GREEN)):
        # 深色面板＋柱寬上限：單值不再變整片藍色空框（2026-12-23
        # scene11/32）；標籤在柱下、數值在柱上，都在面板內。
        data = vals[:4] or [1.0]
        mx = max(abs(v) for v in data) or 1.0
        d.rounded_rectangle([x0 - int(36 * s), y0 - int(84 * s),
                             x0 + bw + int(36 * s), y0 + bh + int(96 * s)],
                            int(22 * s), fill=(7, 17, 34, 225),
                            outline=_CYAN, width=max(3, int(5 * s)))
        slot = bw / max(1, len(data))
        bar_w = min(slot * 0.52, 340 * s) if len(data)==1 else min(slot * 0.52, 230 * s)
        for i, v in enumerate(data):
            bh_i = max(bh * abs(v) / mx, int(36 * s))
            cx = x0 + slot * i + slot / 2
            _col = colors[i % len(colors)]
            try:
                from media.rationality_gate import flow_sign
                _sign = flow_sign(rows[i]) if i < len(rows) else 0
            except Exception:
                _sign = 0
            if _sign < 0:
                _col = _RED  # 流出紅柱（原綠柱缺陷）
            elif _sign > 0:
                _col = _GREEN
            d.rounded_rectangle(
                [cx - bar_w / 2, y0 + bh - bh_i,
                 cx + bar_w / 2, y0 + bh], int(12 * s),
                fill=_col)
            d.text((cx, y0 + bh - bh_i - int(40 * s)),
                   str(rows[i].get("display") or f"{v:,.4g}")[:14]
                   if i < len(rows) else f"{v:,.4g}",
                   fill=_YELLOW, font=_font(int(42 * s)), anchor="mm")
            lab = str(rows[i].get("label") or "")[:10] if i < len(rows) else ""
            if lab:
                d.text((cx, y0 + bh + int(48 * s)), lab, fill=_WHITE,
                       font=_font(int(36 * s)), anchor="mm")
        d.line([(x0, y0 + bh), (x0 + bw, y0 + bh)], fill=_WHITE,
               width=max(3, int(5 * s)))

    if technique in ("full_frame_material", "cinematic_fullbleed_broll",
                     "frameless_fullbleed", "camera_push_grade"):
        # 全幅素材強調：四角取景框＋上下電影黑邊＋標題 chip
        bar = int(h * (0.07 if technique != "frameless_fullbleed"
                       else 0.03))
        d.rectangle([0, 0, w, bar], fill=(0, 0, 0, 190))
        d.rectangle([0, h - bar, w, h], fill=(0, 0, 0, 190))
        m, ln = int(36 * s), int(150 * s)
        for x, y, dx, dy in ((m, bar + m, 1, 1), (w - m, bar + m, -1, 1),
                             (m, h - bar - m, 1, -1),
                             (w - m, h - bar - m, -1, -1)):
            d.line([(x, y), (x + dx * ln, y)], fill=_YELLOW,
                   width=max(3, int(7 * s)))
            d.line([(x, y), (x, y + dy * ln)], fill=_YELLOW,
                   width=max(3, int(7 * s)))
        # 不重畫標題 chip：base 已有標題帶（2026-12-23 重疊根因）
        if technique == "camera_push_grade":
            for i in range(5):
                r = int((90 + i * 46) * s)
                d.arc([w // 2 - r, h // 2 - r, w // 2 + r, h // 2 + r],
                      200, 340, fill=_CYAN, width=max(2, int(4 * s)))
    elif technique == "indicator_big_title":
        if not label and not disp:
            return
        # 無標籤時大數字置中，框高依內容，不畫大半空框
        _single = not label or not disp
        _y0, _y1 = (int(h * 0.38), int(h * 0.58)) if _single \
            else (int(h * 0.34), int(h * 0.62))
        d.rounded_rectangle([int(w * 0.24), _y0,
                             int(w * 0.76), _y1],
                            int(24 * s), fill=_DARK,
                            outline=_CYAN, width=max(3, int(6 * s)))
        if _single:
            d.text((w // 2, (_y0 + _y1) // 2), disp or label,
                   fill=_YELLOW, font=_font(int(96 * s)), anchor="mm")
        else:
            d.text((w // 2, int(h * 0.42)), label, fill=_WHITE,
                   font=_font(int(56 * s)), anchor="mm")
            d.text((w // 2, int(h * 0.54)), disp, fill=_YELLOW,
                   font=_font(int(84 * s)), anchor="mm")
    elif technique in ("chart_emphasis_trio", "table_crop_circle"):
        bars(int(w * 0.26), int(h * 0.40), int(w * 0.48), int(h * 0.30))
        if technique == "table_crop_circle":
            r = int(90 * s)
            d.ellipse([int(w * 0.50) - r, int(h * 0.55) - r,
                       int(w * 0.50) + r, int(h * 0.55) + r],
                      outline=_RED, width=max(4, int(9 * s)))
    elif technique in ("split_screen_compare", "conflict_number_hook"):
        # VS空標題框禁止（大家的直覺/鏈上的現實無內容）
        try:
            from media.rationality_gate import vs_eligible
            if not vs_eligible(rows[:2]):
                chip(int(w * 0.38), int(h * 0.42),
                     f"{label} {disp}".strip()[:26], _YELLOW)
                return
        except Exception:
            pass
        d.rectangle([0, int(h * 0.24), w // 2, int(h * 0.78)],
                    fill=(10, 40, 70, 165))
        d.rectangle([w // 2, int(h * 0.24), w, int(h * 0.78)],
                    fill=(70, 25, 10, 165))
        d.line([(w // 2, int(h * 0.24)), (w // 2, int(h * 0.78))],
               fill=_WHITE, width=max(3, int(6 * s)))
        for i in range(2):
            row = rows[i] if i < len(rows) else {}
            cx = w // 4 if i == 0 else 3 * w // 4
            d.text((cx, int(h * 0.38)),
                   str(row.get("label") or label)[:16], fill=_WHITE,
                   font=_font(int(52 * s)), anchor="mm")
            d.text((cx, int(h * 0.55)),
                   str(row.get("display") or disp)[:16],
                   fill=_CYAN if i == 0 else _ORANGE,
                   font=_font(int(96 * s)), anchor="mm")
        r = int(58 * s)
        d.ellipse([w // 2 - r, h // 2 - r, w // 2 + r, h // 2 + r],
                  fill=_YELLOW)
        d.text((w // 2, h // 2), "VS", fill=(15, 23, 42, 255),
               font=_font(int(52 * s)), anchor="mm")
    elif technique in ("metaphor_scene", "simplified_redraw"):
        # 比喻/簡化重畫：物件柱＋標籤（高度=查證值比例）
        bars(int(w * 0.26), int(h * 0.40), int(w * 0.48), int(h * 0.30))
    elif technique in ("new_element_per_line", "storyboard_alignment"):
        # 三框碎片禁止（Mo 2026-12-24 13:21）：框須 label+value
        # 完整意義，旁白切碎片（再看機構的錢/方向還沒轉）不准；
        # 不足三框完整意義降級單卡，不畫空框/重點N 佔位。
        try:
            from media.rationality_gate import multi_box_eligible
            _eligible = multi_box_eligible(rows)
        except Exception:
            _eligible = False
        if not _eligible:
            chip(int(w * 0.38), int(h * 0.42),
                 f"{label} {disp}".strip()[:26], _YELLOW)
            return
        box_texts = []
        for i in range(3):
            row = rows[i]
            cand = str(row.get("label") or "")
            if row.get("display"):
                cand = f"{cand} {row['display']}"
            box_texts.append(cand[:16])
        for i in range(3):
            x = int(w * (0.14 + 0.25 * i))
            active = i == 1
            d.rounded_rectangle(
                [x, int(h * 0.32), x + int(w * 0.22), int(h * 0.48)],
                int(18 * s), fill=_YELLOW if active else _DARK,
                outline=_CYAN, width=max(3, int(5 * s)))
            _txt = box_texts[i]
            # 英文專有名詞不斷字（Deribit 不得斷 Deribi/t）
            try:
                from media.rationality_gate import wrap_protect_english
                _lines = wrap_protect_english(_txt, 8)[:2]
            except Exception:
                _lines = [_txt] if len(_txt) <= 6 else [_txt[:6],
                                                         _txt[6:12]]
            _fs = int(48 * s)
            while _fs > int(28 * s) and max(d.textbbox(
                    (0, 0), ln, font=_font(_fs))[2] for ln in _lines) > int(w * 0.22) - int(28 * s):
                _fs -= int(2 * s)
            for _li, _ln in enumerate(_lines):
                d.text((x + int(w * 0.11), int(h * 0.40) + int((_li - (len(_lines)-1)/2) * 58 * s)), _ln,
                       fill=(15, 23, 42, 255) if active else _WHITE,
                       font=_font(_fs), anchor="mm")
        chip(int(w * 0.38), int(h * 0.58), disp, _ORANGE)
    elif technique in ("fixed_subtitle_sync", "headline_highlighter"):
        # 中央帶高亮條，避開頂部標題帶與底部字幕/主播。
        # 空條/佔位禁止（Mo 2026-12-24：本集重點空條、單字汪條）：
        # 無完整內容就不畫，不拿佔位詞填。
        try:
            from media.rationality_gate import box_content_ok
            if not box_content_ok(label):
                label = ""
            if not box_content_ok(disp):
                disp = ""
        except Exception:
            pass
        if not label and not disp:
            return
        y = int(h * 0.42)
        x0, x1 = int(w * 0.22), int(w * 0.78)
        if not disp:
            # 無右側內容時條寬貼合標籤，不留空黑段
            _tw = d.textbbox((0, 0), label[:12],
                             font=_font(int(44 * s)))[2]
            x1 = x0 + int(64 * s) + _tw
        d.rounded_rectangle([x0, y, x1, y + int(104 * s)],
                            int(16 * s), fill=_DARK)
        if label:
            d.rounded_rectangle([x0 + int(16 * s), y + int(16 * s),
                                 x1 - int(16 * s) if not disp
                                 else x0 + int(w * 0.30),
                                 y + int(88 * s)],
                                int(10 * s), fill=_YELLOW)
            d.text((x0 + int(32 * s), y + int(52 * s)), label[:12],
                   fill=(15, 23, 42, 255), font=_font(int(44 * s)),
                   anchor="lm")
        if disp:
            d.text((x0 + int(w * 0.33), y + int(52 * s)), disp[:14],
                   fill=_WHITE, font=_font(int(52 * s)), anchor="lm")
    elif technique == "fund_flow_particles":
        y = int(h * 0.58)
        d.line([(int(w * 0.14), y), (int(w * 0.86), y)],
               fill=_CYAN, width=max(3, int(6 * s)))
        for i in range(14):
            x = int(w * (0.10 + 0.06 * i))
            r = int((14 + 10 * abs(math.sin(i * 1.3))) * s)
            d.ellipse([x - r, y - r, x + r, y + r],
                      fill=_GREEN if i % 3 else _RED)
        d.polygon([(int(w * 0.94), y), (int(w * 0.89), y - int(34 * s)),
                   (int(w * 0.89), y + int(34 * s))], fill=_GREEN)
        chip(int(w * 0.36), int(h * 0.34), f"{label} {disp}"[:26],
             _CYAN)
    elif technique in ("smooth_rolling_number", "number_landing_ritual"):
        for i, alpha in enumerate((70, 120, 200)):
            yy = int(h * (0.32 + 0.11 * i))
            d.rounded_rectangle(
                [int(w * 0.28), yy, int(w * 0.72), yy + int(96 * s)],
                int(20 * s), fill=(7, 17, 34, alpha),
                outline=_CYAN if i == 2 else _WHITE,
                width=max(2, int(4 * s)))
        d.text((w // 2, int(h * 0.575)), disp, fill=_YELLOW,
               font=_font(int(110 * s)), anchor="mm")
        d.text((w // 2, int(h * 0.68)), label, fill=_WHITE,
               font=_font(int(52 * s)), anchor="mm")
        if technique == "number_landing_ritual":
            for i in range(8):
                ang = i * math.pi / 4
                x1 = w // 2 + int(330 * s * math.cos(ang))
                y1 = int(h * 0.575) + int(130 * s * math.sin(ang))
                d.line([(w // 2 + int(270 * s * math.cos(ang)),
                         int(h * 0.575) + int(105 * s * math.sin(ang))),
                        (x1, y1)], fill=_ORANGE,
                       width=max(3, int(7 * s)))
    elif technique in ("speaking_ring_anchor", "host_window_punchin"):
        # 說話環只貼主播頭像外圈一圈，不畫三層 WiFi 弧
        # （2026-12-24 preview：豬公仔旁說話弧像訊號圖示）。
        cx, cy = w - int(190 * s), h - int(190 * s)
        r = int(168 * s)
        d.ellipse([cx - r, cy - r, cx + r, cy + r],
                  outline=_CYAN, width=max(4, int(8 * s)))
        if technique == "host_window_punchin":
            d.rounded_rectangle(
                [cx - int(150 * s), cy - int(150 * s),
                 cx + int(150 * s), cy + int(150 * s)],
                int(36 * s), outline=_YELLOW, width=max(4, int(9 * s)))
    elif technique == "sound_design_hits":
        base_y = int(h * 0.62)
        for i in range(22):
            x = int(w * 0.08) + i * int(38 * s)
            amp = int((36 + 96 * abs(math.sin(i * 2.1))) * s)
            d.rounded_rectangle([x, base_y - amp, x + int(18 * s),
                                 base_y + amp], int(9 * s),
                                fill=_ORANGE if i % 4 == 0 else _CYAN)
    else:  # 未知學入技巧：畫標題 chip，不空殼
        chip(int(w * 0.38), int(h * 0.42), disp, _YELLOW)


def apply_v2_overlay_image(img, technique, scene=None):
    """疊加 overlay 技巧（v2＋學入 21 項皆可繪），未知技巧原圖回傳。"""
    if technique not in DRAWABLE_OVERLAY_TECHNIQUES:
        return img
    from PIL import Image, ImageDraw
    base = img.convert("RGBA")
    w, h = base.size
    s = max(0.35, min(w, h) / 1080.0)
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    scene = scene or {}
    if (scene.get("presentation") or scene.get("presentation_spec")
            or scene.get("_base_has_content")):
        # base 已是簡報/圖卡（標題+數字都在畫面上）：overlay 只做
        # 強調 accent，不重畫標題/數字/卡片（2026-12-23 多幕重疊
        # 根因）。技巧差異以顏色/徽章符號/框型呈現，避開標題帶、
        # 主播與字幕區。
        palette = (_CYAN, _ORANGE, _YELLOW, _GREEN, _RED)
        col = palette[sum(technique.encode()) % len(palette)]
        m, ln, wd = int(30 * s), int(110 * s), max(3, int(7 * s))
        for x, y, dx, dy in ((m, int(h * 0.20), 1, 1),
                             (w - m, int(h * 0.20), -1, 1),
                             (m, int(h * 0.80), 1, -1),
                             (w - m, int(h * 0.80), -1, -1)):
            d.line([(x, y), (x + dx * ln, y)], fill=col, width=wd)
            d.line([(x, y), (x, y + dy * ln)], fill=col, width=wd)
        sym = next((v for k, v in BADGE_SYMBOLS.items()
                    if k in technique), "!")
        r = int(52 * s); cx, cy = w - r - int(44 * s), int(h * 0.27)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col,
                  outline=_DARK, width=max(3, int(5 * s)))
        d.text((cx, cy), sym, fill=(15, 23, 42, 255),
               font=_font(int(52 * s)), anchor="mm")
        d.rounded_rectangle([int(w * 0.36), int(h * 0.795),
                             int(w * 0.64), int(h * 0.795) + int(14 * s)],
                            int(7 * s), fill=col)
        return Image.alpha_composite(base, ov).convert(img.mode)

    if technique == "v2_canvas_30fps_scene":
        # 動態框角標 + 速度線（Canvas 場景感，不遮內容中心）
        m, ln, wd = int(28 * s), int(120 * s), max(3, int(6 * s))
        for x, y, dx, dy in ((m, m, 1, 1), (w - m, m, -1, 1),
                             (m, h - m, 1, -1), (w - m, h - m, -1, -1)):
            d.line([(x, y), (x + dx * ln, y)], fill=_CYAN, width=wd)
            d.line([(x, y), (x, y + dy * ln)], fill=_CYAN, width=wd)
        for i in range(3):
            y = int(h * 0.12) + i * int(26 * s)
            d.line([(int(w * 0.86), y), (int(w * 0.96), y)],
                   fill=_ORANGE, width=max(2, int(4 * s)))
    elif technique == "v2_banter_listener_badge":
        # 聽者反應漫畫徽章（右上，不換主播、不遮字幕）
        r = int(64 * s); cx, cy = w - r - int(36 * s), int(h * 0.27)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=_YELLOW,
                  outline=_DARK, width=max(3, int(5 * s)))
        d.text((cx, cy), "!", fill=(20, 20, 20, 255),
               font=_font(int(84 * s)), anchor="mm")
    elif technique == "v2_lipsync_blink_ring":
        # 主播頭像外圈一圈（不畫多層聲波弧，避免 WiFi 弧誤讀）
        cx, cy = w - int(190 * s), h - int(190 * s)
        r = int(168 * s)
        d.ellipse([cx - r, cy - r, cx + r, cy + r],
                  outline=_ORANGE, width=max(3, int(7 * s)))
    elif technique == "v2_wordboundary_highlight":
        # 逐字同步關鍵詞高亮條（中央帶，避標題帶；顯示值用
        # rows display 帶單位，不裸數字截斷）
        rows = merged_scene_rows(scene)
        label = str((rows[0].get("label") if rows else "") or "")[:14]
        disp = str((rows[0].get("display") if rows else "") or "")[:16]
        if not label or not disp:
            import re as _re
            _text = str(scene.get("text") or "")
            _m = _re.search(r"\d[\d,]*\.?\d*\s*(?:%|萬顆|億美元|度|顆|家)?",
                            _text)
            if not disp and _m:
                disp = _m.group(0).replace(" ", "")
            if not label:
                _first = _re.sub(r"^(喵|汪)[，、]?", "",
                                 _re.split(r"[，。；]", _text)[0])
                label = _distinct_overlay_text(scene, [_first])[:12]
        # 空條/單字條禁止（汪條缺陷）：內容不合格就不畫
        try:
            from media.rationality_gate import box_content_ok
            if not box_content_ok(label):
                label = ""
            if not box_content_ok(disp):
                disp = ""
        except Exception:
            pass
        if not label and not disp:
            return Image.alpha_composite(base, ov).convert(img.mode)
        y = int(h * 0.40); bh = int(96 * s)
        x0, x1 = int(w * 0.22), int(w * 0.78)
        d.rounded_rectangle([x0, y, x1, y + bh], int(18 * s), fill=_DARK)
        d.rounded_rectangle([x0 + int(16 * s), y + int(16 * s),
                             x0 + int(w * 0.28), y + bh - int(16 * s)],
                            int(10 * s), fill=_YELLOW)
        if label:
            d.text((x0 + int(32 * s), y + bh // 2), label,
                   fill=(20, 20, 20, 255), font=_font(int(42 * s)),
                   anchor="lm")
        if disp:
            d.text((x0 + int(w * 0.31), y + bh // 2), disp, fill=_WHITE,
                   font=_font(int(48 * s)), anchor="lm")
    elif technique == "v2_surge_chart":
        # surge 上衝折線箭頭（底部帶，不冒充真實走勢，純動態強調）
        y0 = int(h * 0.72)
        pts = [(int(w * x), y0 - int(h * y)) for x, y in
               ((0.06, 0.0), (0.22, 0.03), (0.38, 0.015),
                (0.54, 0.07), (0.70, 0.11))]
        d.line(pts, fill=_GREEN, width=max(4, int(9 * s)))
        x, y = pts[-1]
        d.polygon([(x + int(46 * s), y - int(30 * s)),
                   (x - int(8 * s), y - int(34 * s)),
                   (x + int(10 * s), y + int(16 * s))], fill=_GREEN)
    elif technique == "v2_fear_gauge":
        # 恐懼貪婪儀表：只有 scene 帶 0-100 查證值才畫指針與數字
        v = _scene_value(scene, 0, 100)
        r = int(150 * s); cx, cy = w - r - int(90 * s), int(h * 0.42)
        d.pieslice([cx - r, cy - r, cx + r, cy + r], 180, 360,
                   fill=_DARK)
        for i, col in enumerate((_RED, _ORANGE, _YELLOW, _GREEN)):
            d.arc([cx - r, cy - r, cx + r, cy + r],
                  start=180 + i * 45, end=180 + (i + 1) * 45,
                  fill=col, width=max(6, int(26 * s)))
        if v is not None:
            ang = math.radians(180 + 180 * v / 100.0)
            d.line([(cx, cy),
                    (cx + (r - int(30 * s)) * math.cos(ang),
                     cy + (r - int(30 * s)) * math.sin(ang))],
                   fill=_WHITE, width=max(4, int(8 * s)))
            d.text((cx, cy + int(34 * s)), f"{v:.0f}", fill=_WHITE,
                   font=_font(int(56 * s)), anchor="mm")
    elif technique == "v2_etf_tugofwar":
        # ETF 拉鋸雙向條（方向感強調，長度不代表未查證金額）
        y = int(h * 0.70); bh = int(44 * s); mid = w // 2
        d.rounded_rectangle([int(w * 0.08), y, mid, y + bh],
                            int(12 * s), fill=_RED)
        d.rounded_rectangle([mid, y, int(w * 0.92), y + bh],
                            int(12 * s), fill=_GREEN)
        d.ellipse([mid - int(34 * s), y - int(14 * s),
                   mid + int(34 * s), y + bh + int(14 * s)],
                  fill=_YELLOW, outline=_DARK, width=max(3, int(5 * s)))
        d.text((mid, y + bh // 2), "VS", fill=(20, 20, 20, 255),
               font=_font(int(36 * s)), anchor="mm")
    elif technique == "v2_crosstalk_rhythm":
        # 相聲節奏氣泡帶實際台詞（Mo 2026-12-24：空主持名牌禁止，
        # 資格已要求 speaker+台詞+dual_host；氣泡顯示說話者+台詞摘句）
        _line = str(scene.get("text") or scene.get("slide_title") or "").strip()[:18]
        _who = "以太喵" if str(scene.get("speaker") or "") in (
            "female", "meow", "以太喵") else "比特汪"
        _col = _ORANGE if _who == "以太喵" else _CYAN
        if _line:
            x, y = int(w * 0.30), int(h * 0.28)
            d.rounded_rectangle([x, y, x + int(w * 0.40),
                                 y + int(120 * s)], int(34 * s), fill=_col)
            d.text((x + int(28 * s), y + int(36 * s)), _who,
                   fill=(15, 23, 42, 255), font=_font(int(36 * s)),
                   anchor="lm")
            d.text((x + int(28 * s), y + int(84 * s)), _line,
                   fill=(15, 23, 42, 255), font=_font(int(40 * s)),
                   anchor="lm")
    elif technique == "v2_procedural_sfx_wave":
        # 程序化音效聲波條（視覺落點；音效本體走 media/audio SFX bank）
        base_y = int(h * 0.68)
        for i in range(18):
            x = int(w * 0.06) + i * int(34 * s)
            amp = int((30 + 70 * abs(math.sin(i * 1.7))) * s)
            d.rounded_rectangle([x, base_y - amp, x + int(16 * s),
                                 base_y + amp], int(8 * s),
                                fill=_CYAN if i % 3 else _ORANGE)
    elif technique == "v2_shorts_9x16_frame":
        # 9:16 安全框強調（直式適用，橫式畫左右安全帶）
        m = int(30 * s)
        d.rounded_rectangle([m, m, w - m, h - m], int(36 * s),
                            outline=_ORANGE, width=max(4, int(8 * s)))
    elif technique == "v2_laomo_gesture_tvcard":
        # 老莫動態電視卡框（整幅片段不去背，只加 TV 卡邊框強調）
        x0, y0 = int(w * 0.58), int(h * 0.28)
        x1, y1 = w - int(90 * s), int(h * 0.66)
        d.rounded_rectangle([x0, y0, x1, y1], int(24 * s),
                            outline=_CYAN, width=max(4, int(8 * s)))
        d.rounded_rectangle([x0, y0, x0 + int(220 * s),
                             y0 + int(58 * s)], int(16 * s), fill=_CYAN)
        d.text((x0 + int(24 * s), y0 + int(29 * s)), "老莫分析",
               fill=(15, 23, 42, 255), font=_font(int(38 * s)),
               anchor="lm")
    elif technique == "v2_scale_metaphor":
        vals = [abs(float(r["value"])) for r in merged_scene_rows(scene)
                if isinstance(r.get("value"), (int, float))]
        vals = (vals + [0, 0])[:2]; mx = max(vals) or 1
        base_y = int(h * 0.82)
        for i, (v, col) in enumerate(zip(vals, (_YELLOW, _CYAN))):
            cx = int(w * (0.30 + 0.40 * i)); bw = int(w * 0.11)
            bh = int(h * 0.52 * (v / mx)) if v else int(h * 0.06)
            d.polygon([(cx-bw, base_y), (cx, base_y-int(30*s)), (cx+bw, base_y),
                       (cx+bw, base_y-bh), (cx, base_y-bh-int(30*s)),
                       (cx-bw, base_y-bh)], fill=col)
            if v:
                d.text((cx, base_y-bh-int(64*s)), f"{v:,.4g}", fill=_WHITE,
                       font=_font(int(52*s)), anchor="mm")
    elif technique == "v2_editorial_callout":
        label = _overlay_label(scene)[:20]
        if not label:
            return Image.alpha_composite(base, ov).convert(img.mode)
        x0, y0 = int(w*0.14), int(h*0.30)
        x1, y1 = int(w*0.52), y0 + int(120*s)
        d.rounded_rectangle([x0, y0, x1, y1], int(18*s), fill=_DARK,
                            outline=_YELLOW, width=max(3, int(5*s)))
        d.line([(x1, (y0+y1)//2), (int(w*0.66), int(h*0.52))],
               fill=_YELLOW, width=max(3, int(6*s)))
        r = int(14*s)
        d.ellipse([int(w*0.66)-r, int(h*0.52)-r, int(w*0.66)+r,
                   int(h*0.52)+r], fill=_YELLOW)
        if label:
            d.text((x0+int(28*s), (y0+y1)//2), label, fill=_WHITE,
                   font=_font(int(44*s)), anchor="lm")
    elif technique == "v2_frontier_curve":
        pts = [(w*0.10 + w*0.78*i/40, h*0.84 - h*0.58*(1-(1-i/40)**2))
               for i in range(41)]
        d.line(pts, fill=_CYAN, width=max(4, int(9*s)))
        v = _scene_value(scene, 0, 100)
        if v is not None:
            x, y = pts[int(40*v/100)]; r = int(26*s)
            d.ellipse([x-r, y-r, x+r, y+r], fill=_YELLOW, outline=_DARK,
                      width=max(3, int(5*s)))
            d.text((x, y-int(56*s)), f"{v:.0f}", fill=_WHITE,
                   font=_font(int(48*s)), anchor="mm")
    elif technique == "v2_chapter_rail":
        label = _distinct_overlay_text(
            scene, [scene.get("chapter")])[:16]
        d.rectangle([0, 0, w, max(4, int(6*s))], fill=_CYAN)
        d.rectangle([0, 0, int(w*0.38), max(4, int(6*s))], fill=_YELLOW)
        if label:
            _tw = d.textbbox((0, 0), label, font=_font(int(40*s)))[2]
            d.rounded_rectangle([int(w*0.38), int(h*0.26),
                                 int(w*0.38)+_tw+int(56*s),
                                 int(h*0.26)+int(76*s)], int(14*s),
                                fill=_DARK, outline=_CYAN,
                                width=max(2, int(3*s)))
            d.text((int(w*0.38)+int(28*s), int(h*0.26)+int(38*s)),
                   label, fill=_WHITE, font=_font(int(40*s)),
                   anchor="lm")

    elif technique in ("v2_sol_chapter_divider", "v2_sol_quote_card",
                       "v2_sol_cycle_chart", "v2_sol_etf_flows",
                       "v2_sol_timeline"):
        # Cycle 4 sol_visuals 手法通用化：數字只用 scene 查證值
        label = (_distinct_overlay_text(scene, [scene.get("chapter")])
                 or _overlay_label(scene))[:24]
        if not label:
            return Image.alpha_composite(base, ov).convert(img.mode)
        vals = [float(r["value"]) for r in merged_scene_rows(scene)
                if isinstance(r.get("value"), (int, float))]
        if technique == "v2_sol_chapter_divider":
            d.rectangle([0, int(h*0.42), w, int(h*0.58)], fill=_DARK)
            d.ellipse([int(w*0.08), int(h*0.44), int(w*0.08)+int(90*s),
                       int(h*0.44)+int(90*s)], outline=_GREEN,
                      width=max(3, int(6*s)))
            d.text((int(w*0.16), int(h*0.50)), label, fill=_WHITE,
                   font=_font(int(56*s)), anchor="lm")
        elif technique == "v2_sol_quote_card":
            x0, y0, x1, y1 = int(w*0.14), int(h*0.30), int(w*0.86), int(h*0.62)
            d.rounded_rectangle([x0, y0, x1, y1], int(24*s), fill=_DARK,
                                outline=_CYAN, width=max(3, int(5*s)))
            d.text(((x0+x1)//2, (y0+y1)//2), label, fill=_WHITE,
                   font=_font(int(54*s)), anchor="mm")
        elif technique in ("v2_sol_cycle_chart", "v2_sol_etf_flows"):
            vals = (vals or [0])[:6]; mx = max(abs(v) for v in vals) or 1
            base_y = int(h*0.80); bw = int(w*0.09)
            for i, v in enumerate(vals):
                cx = int(w*(0.16+0.13*i)); bh = int(h*0.5*abs(v)/mx)
                col = _GREEN if v >= 0 else _RED
                d.rectangle([cx-bw//2, base_y-bh, cx+bw//2, base_y], fill=col)
                if v:
                    d.text((cx, base_y-bh-int(40*s)), f"{v:,.4g}",
                           fill=_WHITE, font=_font(int(40*s)), anchor="mm")
            d.line([(int(w*0.08), base_y), (int(w*0.92), base_y)],
                   fill=_WHITE, width=max(3, int(4*s)))
        else:  # timeline
            y = int(h*0.62)
            d.line([(int(w*0.08), y), (int(w*0.92), y)], fill=_CYAN,
                   width=max(4, int(7*s)))
            for i in range(5):
                x = int(w*(0.12+0.19*i)); r = int(20*s)
                d.ellipse([x-r, y-r, x+r, y+r], fill=_YELLOW, outline=_DARK,
                          width=max(2, int(4*s)))
            d.text((int(w*0.14), int(h*0.42)), label, fill=_WHITE,
                   font=_font(int(48*s)), anchor="lm")

    elif technique in ("v2_psychology_gauge", "v2_evidence_board", "v2_laomo_desk"):
        # Cycle 5 v5 手法通用化：數字只用 scene 查證值
        label = _overlay_label(scene)[:24]
        if technique == "v2_psychology_gauge":
            # 深色面板襯底：白字在淺色簡報底上不可見（scene6）
            d.rounded_rectangle([int(w*0.10), int(h*0.28),
                                 int(w*0.90), int(h*0.78)],
                                int(24*s), fill=(7, 17, 34, 232),
                                outline=_CYAN, width=max(3, int(5*s)))
            v = _scene_value(scene, 0, 100)
            cx, cy, r = int(w*0.30), int(h*0.62), int(190*s)
            d.arc([cx-r, cy-r, cx+r, cy+r], 180, 360, fill=_CYAN, width=max(4,int(14*s)))
            if v is not None:
                ang = math.radians(180 + 180*v/100)
                d.line([(cx,cy),(cx+int(r*0.85*math.cos(ang)),cy+int(r*0.85*math.sin(ang)))], fill=_YELLOW, width=max(4,int(10*s)))
                d.text((cx, cy+int(70*s)), f"{v:.0f}", fill=_WHITE, font=_font(int(72*s)), anchor="mm")
            d.text((int(w*0.62), int(h*0.50)), label, fill=_WHITE, font=_font(int(52*s)), anchor="lm")
        elif technique == "v2_evidence_board":
            # 證據板只列有意義標籤+數值的列，面板高度依列數，
            # 不畫壓住標題帶的空大框（2026-12-24 preview 缺陷：
            # 空框壓標題、只有 121億美元 一行在框底）。
            _rows = [r for r in merged_scene_rows(scene)
                     if (r.get("label") or r.get("display"))][:3]
            _lines = []
            for r in _rows:
                _lab = str(r.get("label") or "").strip()
                _disp = str(r.get("display") or "").strip()
                if _lab and _disp and _disp.startswith(_lab):
                    _lines.append(_disp)
                elif _lab and _disp and _disp not in _lab:
                    _lines.append(f"{_lab} {_disp}")
                elif _disp or _lab:
                    _lines.append(_disp or _lab)
            _lines = list(dict.fromkeys(_lines))
            if not _lines:
                return Image.alpha_composite(base, ov).convert(img.mode)
            x0, x1 = int(w*0.30), int(w*0.86)
            y0 = int(h*0.36)
            y1 = y0 + int((70 + 92*len(_lines))*s)
            d.rounded_rectangle([x0,y0,x1,y1],int(20*s),fill=(20,16,12,225),outline=_ORANGE,width=max(3,int(5*s)))
            for i, _ln in enumerate(_lines):
                py = y0 + int((62 + 92*i)*s)
                d.ellipse([x0+int(34*s),py-int(13*s),x0+int(60*s),py+int(13*s)],fill=_RED)
                d.text((x0+int(84*s),py),_ln[:26],fill=_WHITE,
                       font=_font(int(50*s)),anchor="lm")
        else:  # laomo desk: TV frame inset, whole clip, no keying
            x0,y0,x1,y1=int(w*0.52),int(h*0.28),int(w*0.90),int(h*0.68)
            d.rounded_rectangle([x0,y0,x1,y1],int(18*s),fill=_DARK,outline=_CYAN,width=max(4,int(8*s)))
            d.rectangle([x0+int(28*s),y0+int(28*s),x1-int(28*s),y1-int(28*s)],outline=_WHITE,width=max(2,int(3*s)))
            d.text(((x0+x1)//2,(y0+y1)//2),label,fill=_WHITE,font=_font(int(48*s)),anchor="mm")

    elif technique in ("v2_hidden_mechanism", "v2_timeline_domino"):
        # Cycle 6 v6 手法通用化：數字/日期只用 scene 查證值，無值不畫
        label = _overlay_label(scene)[:24]
        if technique == "v2_hidden_mechanism":
            # 左表面敘事卡 -> 中央 X 光掃描橋 -> 右查證長條
            d.rounded_rectangle([int(w*0.06),int(h*0.30),int(w*0.30),int(h*0.66)],int(18*s),fill=_DARK,outline=_RED,width=max(3,int(5*s)))
            d.text((int(w*0.18),int(h*0.42)),"表面",fill=_WHITE,font=_font(int(52*s)),anchor="mm")
            v = _scene_value(scene)
            if v is not None:
                d.text((int(w*0.18),int(h*0.56)),f"{v:g}",fill=_YELLOW,font=_font(int(56*s)),anchor="mm")
            for i in range(5):  # xray scan bridge
                x=int(w*(0.34+0.05*i)); d.line([(x,int(h*0.28)),(x,int(h*0.68))],fill=_CYAN,width=max(2,int(4*s)))
            vals=[float(r["value"]) for r in merged_scene_rows(scene) if isinstance(r.get("value"),(int,float))][:3]
            mx=max([abs(x) for x in vals],default=1) or 1
            for i,val in enumerate(vals):
                y=int(h*(0.34+0.13*i)); bw=int(w*0.30*abs(val)/mx)
                d.rounded_rectangle([int(w*0.60),y,int(w*0.60)+max(bw,int(30*s)),y+int(52*s)],int(10*s),fill=_GREEN if val>=0 else _RED)
                d.text((int(w*0.60),y-int(8*s)),f"{val:g}",fill=_WHITE,font=_font(int(36*s)),anchor="lb")
            d.text((int(w*0.50),int(h*0.18)),label,fill=_WHITE,font=_font(int(52*s)),anchor="mm")
        else:  # timeline domino: 4 dated nodes, last = now highlight
            y=int(h*0.58); d.line([(int(w*0.08),y),(int(w*0.92),y)],fill=_CYAN,width=max(4,int(7*s)))
            years=[str(r.get("label")) for r in merged_scene_rows(scene) if r.get("label")][:4]
            for i in range(4):
                x=int(w*(0.16+0.23*i)); now=(i==3)
                d.rounded_rectangle([x-int(110*s),y-int(150*s),x+int(110*s),y-int(30*s)],int(16*s),fill=(60,45,5,235) if now else _DARK,outline=_YELLOW if now else _CYAN,width=max(3,int(6*s if now else 4*s)))
                if i < len(years):
                    d.text((x,y-int(90*s)),years[i][:10],fill=_YELLOW if now else _WHITE,font=_font(int(44*s)),anchor="mm")
                r=int(18*s); d.ellipse([x-r,y-r,x+r,y+r],fill=_YELLOW if now else _CYAN,outline=_DARK,width=max(2,int(4*s)))
            d.rounded_rectangle([int(w*0.30),int(h*0.24),int(w*0.70),int(h*0.24)+int(84*s)],int(16*s),fill=_DARK)
            d.text((int(w*0.50),int(h*0.24)+int(42*s)),label,fill=_WHITE,font=_font(int(52*s)),anchor="mm")
    elif technique in LEARNED_OVERLAY_TECHNIQUES:
        _draw_learned_overlay(d, technique, scene, w, h, s)
    elif technique in ("v2_cw_protection_boundary", "v2_cw_address_anatomy",
                       "v2_cw_signature_types"):
        # 冷錢包概念圖（981fc65）：只畫概念，數字只用 scene 查證值，
        # 原 visuals 的未查證統計（83%/99% 等）不移植上片。
        label = _overlay_label(scene)[:24]
        d.rounded_rectangle([int(w*0.30), int(h*0.24), int(w*0.70), int(h*0.24)+int(84*s)], int(16*s), fill=_DARK)
        d.text((int(w*0.50), int(h*0.24)+int(42*s)), label, fill=_WHITE,
               font=_font(int(52*s)), anchor="mm")
        if technique == "v2_cw_protection_boundary":
            for i, (t_, c_) in enumerate((("熱錢包\n日常小額", _RED),
                                          ("冷錢包\n離線保管", _GREEN))):
                x0 = int(w*(0.08+0.46*i))
                d.rounded_rectangle([x0, int(h*0.30), x0+int(w*0.38), int(h*0.72)],
                                    int(20*s), fill=_DARK, outline=c_,
                                    width=max(3, int(6*s)))
                d.multiline_text((x0+int(w*0.19), int(h*0.51)), t_, fill=_WHITE,
                                 font=_font(int(54*s)), anchor="mm", align="center")
            d.line([(int(w*0.50), int(h*0.30)), (int(w*0.50), int(h*0.72))],
                   fill=_YELLOW, width=max(3, int(6*s)))
        elif technique == "v2_cw_address_anatomy":
            d.rounded_rectangle([int(w*0.10), int(h*0.38), int(w*0.90), int(h*0.58)],
                                int(18*s), fill=_DARK, outline=_CYAN,
                                width=max(3, int(6*s)))
            d.text((int(w*0.50), int(h*0.48)), "0x 頭尾逐字核對 · 中段也要看",
                   fill=_WHITE, font=_font(int(52*s)), anchor="mm")
            for x_ in (0.16, 0.84):
                d.ellipse([int(w*x_)-int(26*s), int(h*0.30)-int(26*s),
                           int(w*x_)+int(26*s), int(h*0.30)+int(26*s)],
                          outline=_YELLOW, width=max(3, int(6*s)))
        else:
            for i, (t_, c_) in enumerate((("盲簽\n看不懂就簽", _RED),
                                          ("明文簽名\n看懂再簽", _GREEN))):
                x0 = int(w*(0.08+0.46*i))
                d.rounded_rectangle([x0, int(h*0.30), x0+int(w*0.38), int(h*0.72)],
                                    int(20*s), fill=_DARK, outline=c_,
                                    width=max(3, int(6*s)))
                d.multiline_text((x0+int(w*0.19), int(h*0.51)), t_, fill=_WHITE,
                                 font=_font(int(54*s)), anchor="mm", align="center")
        v = _scene_value(scene)
        if v is not None:
            d.text((int(w*0.50), int(h*0.76)), f"{v:g}", fill=_YELLOW,
                   font=_font(int(56*s)), anchor="mm")

    elif technique in ("v2_macro_contagion", "v2_leverage_decay",
                       "v2_orderflow_ledger"):
        # Cycle 7 v7（855db90）：概念圖，數字只用 scene 查證值，
        # 原模板示範數字不移植上片。
        label = _overlay_label(scene)[:24]
        d.rounded_rectangle([int(w*0.30), int(h*0.24), int(w*0.70), int(h*0.24)+int(84*s)], int(16*s), fill=_DARK)
        d.text((int(w*0.50), int(h*0.24)+int(42*s)), label, fill=_WHITE,
               font=_font(int(52*s)), anchor="mm")
        if technique == "v2_macro_contagion":
            nodes = ("東京\n日圓利差", "華盛頓\n美債殖利率", "幣圈\n24H清算")
            for i, t_ in enumerate(nodes):
                x = int(w*(0.18+0.32*i))
                d.rounded_rectangle([x-int(150*s), int(h*0.38),
                                     x+int(150*s), int(h*0.62)],
                                    int(18*s), fill=_DARK, outline=_CYAN,
                                    width=max(3, int(6*s)))
                d.multiline_text((x, int(h*0.50)), t_, fill=_WHITE,
                                 font=_font(int(44*s)), anchor="mm",
                                 align="center")
                if i < 2:
                    d.line([(x+int(155*s), int(h*0.50)),
                            (x+int(w*0.32)-int(155*s), int(h*0.50))],
                           fill=_YELLOW, width=max(3, int(7*s)))
        elif technique == "v2_leverage_decay":
            import math as _m
            for lev, col in ((0, _GREEN), (1, _RED)):
                pts = []
                for i in range(61):
                    x = w*(0.10+0.80*i/60)
                    ybase = 0.62 - 0.10*_m.sin(i/60*6.28*3)
                    y = h*(ybase + (0.16*i/60 if lev else 0.0))
                    pts.append((x, y))
                d.line(pts, fill=col, width=max(3, int(7*s)))
            d.text((int(w*0.14), int(h*0.34)), "1x 現貨", fill=_GREEN,
                   font=_font(int(46*s)), anchor="lm")
            d.text((int(w*0.14), int(h*0.74)), "槓桿震盪耗損", fill=_RED,
                   font=_font(int(46*s)), anchor="lm")
        else:
            rows_ = ("散戶止損簇", "演算法訂單流", "造市商帳本")
            for i, t_ in enumerate(rows_):
                y = int(h*(0.34+0.17*i))
                d.rounded_rectangle([int(w*0.14), y, int(w*0.86),
                                     y+int(92*s)], int(14*s), fill=_DARK,
                                    outline=(_RED, _CYAN, _YELLOW)[i],
                                    width=max(3, int(6*s)))
                d.text((int(w*0.50), y+int(46*s)), t_, fill=_WHITE,
                       font=_font(int(46*s)), anchor="mm")
        v = _scene_value(scene)
        if v is not None:
            d.text((int(w*0.50), int(h*0.76)), f"{v:g}", fill=_YELLOW,
                   font=_font(int(52*s)), anchor="mm")

    elif technique in ("v2_expectation_flip", "v2_stablecoin_ebb_tide"):
        # Cycle 8 v8（4f78787）：概念圖，數字只用 scene 查證值。
        label = _overlay_label(scene)[:24]
        # 空標籤不畫空條（2026-12-24 preview：頂部空黑條）
        try:
            from media.rationality_gate import box_content_ok
            if not box_content_ok(label):
                label = ""
        except Exception:
            pass
        if label:
            d.rounded_rectangle([int(w*0.30), int(h*0.24), int(w*0.70), int(h*0.24)+int(84*s)], int(16*s), fill=_DARK)
            d.text((int(w*0.50), int(h*0.24)+int(42*s)), label, fill=_WHITE,
                   font=_font(int(52*s)), anchor="mm")
        if technique == "v2_expectation_flip":
            # VS 框須有實質內容：兩側放查證列 label+display，
            # 不足兩列就不畫空 VS 框（大家的直覺/鏈上的現實缺陷）。
            _rows = [r for r in merged_scene_rows(scene)
                     if r.get("display") or r.get("label")][:2]
            if len(_rows) < 2:
                # 只留標籤條（若有），不畫空 VS 框、不重畫同值數字
                return Image.alpha_composite(base, ov).convert(img.mode)
            for i, col in enumerate((_CYAN, _YELLOW)):
                x = int(w*(0.27+0.46*i))
                d.rounded_rectangle([x-int(300*s), int(h*0.36),
                                     x+int(300*s), int(h*0.66)],
                                    int(18*s), fill=_DARK, outline=col,
                                    width=max(3, int(6*s)))
                _r = _rows[i]
                d.text((x, int(h*0.46)), str(_r.get("label") or "")[:14],
                       fill=_WHITE, font=_font(int(48*s)), anchor="mm")
                d.text((x, int(h*0.56)), str(_r.get("display") or "")[:16],
                       fill=col, font=_font(int(64*s)), anchor="mm")
            d.text((int(w*0.50), int(h*0.51)), "vs", fill=_RED,
                   font=_font(int(56*s)), anchor="mm")
        else:
            import math as _m
            for lane, (name, col, ph) in enumerate(
                    (("BTC 價格", _YELLOW, 0.0), ("穩定幣供應", _CYAN, 1.6))):
                pts = []
                for i in range(61):
                    x = w*(0.10+0.80*i/60)
                    y = h*((0.42+0.22*lane)
                           - 0.07*_m.sin(i/60*6.28*2+ph)
                           + (0.05*i/60 if lane else -0.03*i/60))
                    pts.append((x, y))
                d.line(pts, fill=col, width=max(3, int(7*s)))
                d.text((int(w*0.11), int(h*(0.30+0.22*lane))), name,
                       fill=col, font=_font(int(44*s)), anchor="lm")
        v = _scene_value(scene)
        if v is not None and not _numeric_core(label):
            # 標籤已含同值數字時不重畫裸數字（+4.3% 與 4.3 缺陷）
            try:
                from media.rationality_gate import format_display_value
                _vt = format_display_value(v)
            except Exception:
                _vt = f"{v:g}"
            d.text((int(w*0.50), int(h*0.76)), _vt, fill=_YELLOW,
                   font=_font(int(52*s)), anchor="mm")

    return Image.alpha_composite(base, ov).convert(img.mode)


def changed_pixel_count(before, after) -> int:
    """兩張同尺寸圖的像素差異數（overlay 是否真的畫上去）。"""
    if before.size != after.size:
        return 0
    a = before.convert("RGBA")
    b = after.convert("RGBA")
    return sum(1 for x, y in zip(a.getdata(), b.getdata()) if x != y)


def apply_v2_overlay_png(png_path, techniques, scene=None) -> bool:
    """對 PNG 檔套用第一個可繪 v2 技巧，像素驗證通過才回 True。

    非 v2 技巧畫不出來：直接回 False，不存檔、不假裝 applied
    （2026-12-22 日報根因）。
    """
    tech = next((t for t in (techniques or [])
                 if t in DRAWABLE_OVERLAY_TECHNIQUES), None)
    if not tech or not png_path:
        return False
    try:
        from PIL import Image
        with Image.open(png_path) as im:
            base = im.copy()
            out = apply_v2_overlay_image(base, tech, scene)
            if changed_pixel_count(base, out) <= 200:
                print(f"[V2Overlay] {tech} 像素驗證未過，不記 applied")
                return False
            out.save(png_path)
        print(f"[V2Overlay] {tech} -> {png_path}")
        return True
    except Exception as e:  # 疊加失敗不擋片
        print(f"[V2Overlay] {tech} 略過：{e}")
        return False
