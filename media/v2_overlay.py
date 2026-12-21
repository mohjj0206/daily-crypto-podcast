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
)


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


def _scene_value(scene, lo=None, hi=None):
    """從 scene numbers/series 取已查證值；範圍不符回 None。"""
    vals = []
    for n in (scene or {}).get("numbers") or []:
        v = n.get("value") if isinstance(n, dict) else None
        if isinstance(v, (int, float)):
            vals.append(float(v))
    for s in (scene or {}).get("series") or []:
        v = s.get("value") if isinstance(s, dict) else None
        if isinstance(v, (int, float)):
            vals.append(float(v))
    for v in vals:
        if lo is not None and v < lo:
            continue
        if hi is not None and v > hi:
            continue
        return v
    return None


def apply_v2_overlay_image(img, technique, scene=None):
    """在 PIL Image 上疊加 v2 手法，回傳新圖；非 v2 技巧原圖回傳。"""
    if technique not in V2_TECHNIQUES:
        return img
    from PIL import Image, ImageDraw
    base = img.convert("RGBA")
    w, h = base.size
    s = max(0.35, min(w, h) / 1080.0)
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    scene = scene or {}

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
        r = int(64 * s); cx, cy = w - r - int(36 * s), r + int(36 * s)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=_YELLOW,
                  outline=_DARK, width=max(3, int(5 * s)))
        d.text((cx, cy), "!", fill=(20, 20, 20, 255),
               font=_font(int(84 * s)), anchor="mm")
    elif technique == "v2_lipsync_blink_ring":
        # 說話聲波環錨點（右下主播窗外圈脈動感靜幀）
        cx, cy = w - int(190 * s), h - int(190 * s)
        for i, r in enumerate((70, 105, 140)):
            r = int(r * s)
            d.arc([cx - r, cy - r, cx + r, cy + r], start=-60, end=240,
                  fill=_CYAN if i % 2 == 0 else _ORANGE,
                  width=max(3, int(6 * s)))
    elif technique == "v2_wordboundary_highlight":
        # 逐字同步關鍵詞高亮條（頂部，數字來自 scene 已查證值）
        v = _scene_value(scene)
        label = str(scene.get("slide_title") or scene.get("title_zh")
                    or "關鍵數字")[:18]
        bh = int(76 * s)
        d.rounded_rectangle([int(36 * s), int(30 * s),
                             int(w * 0.62), int(30 * s) + bh],
                            int(18 * s), fill=_DARK)
        d.rounded_rectangle([int(52 * s), int(44 * s),
                             int(w * 0.30), int(30 * s) + bh - int(14 * s)],
                            int(10 * s), fill=_YELLOW)
        d.text((int(66 * s), int(30 * s) + bh // 2), label,
               fill=(20, 20, 20, 255), font=_font(int(40 * s)),
               anchor="lm")
        if v is not None:
            d.text((int(w * 0.33), int(30 * s) + bh // 2),
                   f"{v:,.0f}", fill=_WHITE, font=_font(int(44 * s)),
                   anchor="lm")
    elif technique == "v2_surge_chart":
        # surge 上衝折線箭頭（底部帶，不冒充真實走勢，純動態強調）
        y0 = h - int(150 * s)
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
        r = int(150 * s); cx, cy = w - r - int(48 * s), r + int(70 * s)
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
        y = int(h * 0.86); bh = int(44 * s); mid = w // 2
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
        # 相聲節奏：逗哏/捧哏雙氣泡（左上，不遮字幕）
        for i, (txt, col) in enumerate((("逗哏", _CYAN), ("捧哏", _ORANGE))):
            x = int(44 * s) + i * int(190 * s); y = int(40 * s)
            d.rounded_rectangle([x, y, x + int(164 * s),
                                 y + int(74 * s)], int(34 * s), fill=col)
            d.text((x + int(82 * s), y + int(37 * s)), txt,
                   fill=(15, 23, 42, 255), font=_font(int(42 * s)),
                   anchor="mm")
    elif technique == "v2_procedural_sfx_wave":
        # 程序化音效聲波條（視覺落點；音效本體走 media/audio SFX bank）
        base_y = h - int(120 * s)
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
        x0, y0 = int(w * 0.58), int(h * 0.08)
        x1, y1 = w - int(48 * s), int(h * 0.52)
        d.rounded_rectangle([x0, y0, x1, y1], int(24 * s),
                            outline=_CYAN, width=max(4, int(8 * s)))
        d.rounded_rectangle([x0, y0, x0 + int(220 * s),
                             y0 + int(58 * s)], int(16 * s), fill=_CYAN)
        d.text((x0 + int(24 * s), y0 + int(29 * s)), "老莫分析",
               fill=(15, 23, 42, 255), font=_font(int(38 * s)),
               anchor="lm")
    elif technique == "v2_scale_metaphor":
        vals = []
        for n in (scene.get("numbers") or scene.get("series") or []):
            v = n.get("value") if isinstance(n, dict) else None
            if isinstance(v, (int, float)): vals.append(abs(float(v)))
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
        label = str(scene.get("slide_title") or scene.get("title_zh")
                    or "編輯註解")[:20]
        x0, y0 = int(w*0.05), int(h*0.16)
        x1, y1 = int(w*0.46), y0 + int(120*s)
        d.rounded_rectangle([x0, y0, x1, y1], int(18*s), fill=_DARK,
                            outline=_YELLOW, width=max(3, int(5*s)))
        d.line([(x1, (y0+y1)//2), (int(w*0.62), int(h*0.42))],
               fill=_YELLOW, width=max(3, int(6*s)))
        r = int(14*s)
        d.ellipse([int(w*0.62)-r, int(h*0.42)-r, int(w*0.62)+r,
                   int(h*0.42)+r], fill=_YELLOW)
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
        label = str(scene.get("chapter") or scene.get("slide_title")
                    or "本章重點")[:16]
        d.rectangle([0, 0, w, max(4, int(6*s))], fill=_CYAN)
        d.rectangle([0, 0, int(w*0.38), max(4, int(6*s))], fill=_YELLOW)
        d.rounded_rectangle([int(40*s), int(28*s),
                             int(40*s)+int(34*s)*len(label)+int(48*s),
                             int(92*s)], int(14*s), fill=_DARK,
                            outline=_CYAN, width=max(2, int(3*s)))
        d.text((int(64*s), int(60*s)), label, fill=_WHITE,
               font=_font(int(40*s)), anchor="lm")

    elif technique in ("v2_sol_chapter_divider", "v2_sol_quote_card",
                       "v2_sol_cycle_chart", "v2_sol_etf_flows",
                       "v2_sol_timeline"):
        # Cycle 4 sol_visuals 手法通用化：數字只用 scene 查證值
        label = str(scene.get("chapter") or scene.get("slide_title")
                    or scene.get("title_zh") or "Solana 深潛")[:24]
        vals = []
        for n in (scene.get("numbers") or scene.get("series") or []):
            v = n.get("value") if isinstance(n, dict) else None
            if isinstance(v, (int, float)): vals.append(float(v))
        if technique == "v2_sol_chapter_divider":
            d.rectangle([0, int(h*0.42), w, int(h*0.58)], fill=_DARK)
            d.ellipse([int(w*0.08), int(h*0.44), int(w*0.08)+int(90*s),
                       int(h*0.44)+int(90*s)], outline=_GREEN,
                      width=max(3, int(6*s)))
            d.text((int(w*0.16), int(h*0.50)), label, fill=_WHITE,
                   font=_font(int(56*s)), anchor="lm")
        elif technique == "v2_sol_quote_card":
            x0, y0, x1, y1 = int(w*0.08), int(h*0.18), int(w*0.92), int(h*0.52)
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
            d.text((int(w*0.08), int(h*0.48)), label, fill=_WHITE,
                   font=_font(int(48*s)), anchor="lm")

    elif technique in ("v2_psychology_gauge", "v2_evidence_board", "v2_laomo_desk"):
        # Cycle 5 v5 手法通用化：數字只用 scene 查證值
        label = str(scene.get("slide_title") or scene.get("title_zh") or "證據")[:24]
        if technique == "v2_psychology_gauge":
            v = _scene_value(scene, 0, 100)
            cx, cy, r = int(w*0.30), int(h*0.62), int(190*s)
            d.arc([cx-r, cy-r, cx+r, cy+r], 180, 360, fill=_CYAN, width=max(4,int(14*s)))
            if v is not None:
                ang = math.radians(180 + 180*v/100)
                d.line([(cx,cy),(cx+int(r*0.85*math.cos(ang)),cy+int(r*0.85*math.sin(ang)))], fill=_YELLOW, width=max(4,int(10*s)))
                d.text((cx, cy+int(70*s)), f"{v:.0f}", fill=_WHITE, font=_font(int(72*s)), anchor="mm")
            d.text((int(w*0.62), int(h*0.50)), label, fill=_WHITE, font=_font(int(52*s)), anchor="lm")
        elif technique == "v2_evidence_board":
            x0,y0,x1,y1=int(w*0.08),int(h*0.14),int(w*0.92),int(h*0.72)
            d.rounded_rectangle([x0,y0,x1,y1],int(20*s),fill=(20,16,12,225),outline=_ORANGE,width=max(3,int(5*s)))
            for i in range(3):
                px=int(w*(0.22+0.28*i)); py=int(h*0.30)
                d.ellipse([px-int(16*s),py-int(16*s),px+int(16*s),py+int(16*s)],fill=_RED)
                if i<2: d.line([(px,py),(int(w*(0.50+0.28*i)),py)],fill=_YELLOW,width=max(2,int(4*s)))
            d.text(((x0+x1)//2,int(h*0.58)),label,fill=_WHITE,font=_font(int(54*s)),anchor="mm")
        else:  # laomo desk: TV frame inset, whole clip, no keying
            x0,y0,x1,y1=int(w*0.52),int(h*0.12),int(w*0.94),int(h*0.62)
            d.rounded_rectangle([x0,y0,x1,y1],int(18*s),fill=_DARK,outline=_CYAN,width=max(4,int(8*s)))
            d.rectangle([x0+int(28*s),y0+int(28*s),x1-int(28*s),y1-int(28*s)],outline=_WHITE,width=max(2,int(3*s)))
            d.text(((x0+x1)//2,(y0+y1)//2),label,fill=_WHITE,font=_font(int(48*s)),anchor="mm")

    elif technique in ("v2_hidden_mechanism", "v2_timeline_domino"):
        # Cycle 6 v6 手法通用化：數字/日期只用 scene 查證值，無值不畫
        label = str(scene.get("slide_title") or scene.get("title_zh") or "底層機制")[:24]
        if technique == "v2_hidden_mechanism":
            # 左表面敘事卡 -> 中央 X 光掃描橋 -> 右查證長條
            d.rounded_rectangle([int(w*0.06),int(h*0.30),int(w*0.30),int(h*0.66)],int(18*s),fill=_DARK,outline=_RED,width=max(3,int(5*s)))
            d.text((int(w*0.18),int(h*0.42)),"表面",fill=_WHITE,font=_font(int(52*s)),anchor="mm")
            v = _scene_value(scene)
            if v is not None:
                d.text((int(w*0.18),int(h*0.56)),f"{v:g}",fill=_YELLOW,font=_font(int(56*s)),anchor="mm")
            for i in range(5):  # xray scan bridge
                x=int(w*(0.34+0.05*i)); d.line([(x,int(h*0.28)),(x,int(h*0.68))],fill=_CYAN,width=max(2,int(4*s)))
            vals=[float(n["value"]) for n in (scene.get("numbers") or []) if isinstance(n,dict) and isinstance(n.get("value"),(int,float))][:3]
            mx=max([abs(x) for x in vals],default=1) or 1
            for i,val in enumerate(vals):
                y=int(h*(0.34+0.13*i)); bw=int(w*0.30*abs(val)/mx)
                d.rounded_rectangle([int(w*0.60),y,int(w*0.60)+max(bw,int(30*s)),y+int(52*s)],int(10*s),fill=_GREEN if val>=0 else _RED)
                d.text((int(w*0.60),y-int(8*s)),f"{val:g}",fill=_WHITE,font=_font(int(36*s)),anchor="lb")
            d.text((int(w*0.50),int(h*0.18)),label,fill=_WHITE,font=_font(int(52*s)),anchor="mm")
        else:  # timeline domino: 4 dated nodes, last = now highlight
            y=int(h*0.58); d.line([(int(w*0.08),y),(int(w*0.92),y)],fill=_CYAN,width=max(4,int(7*s)))
            years=[str(n.get("label")) for n in (scene.get("numbers") or []) if isinstance(n,dict) and n.get("label")][:4]
            for i in range(4):
                x=int(w*(0.16+0.23*i)); now=(i==3)
                d.rounded_rectangle([x-int(110*s),y-int(150*s),x+int(110*s),y-int(30*s)],int(16*s),fill=(60,45,5,235) if now else _DARK,outline=_YELLOW if now else _CYAN,width=max(3,int(6*s if now else 4*s)))
                if i < len(years):
                    d.text((x,y-int(90*s)),years[i][:10],fill=_YELLOW if now else _WHITE,font=_font(int(44*s)),anchor="mm")
                r=int(18*s); d.ellipse([x-r,y-r,x+r,y+r],fill=_YELLOW if now else _CYAN,outline=_DARK,width=max(2,int(4*s)))
            d.text((int(w*0.50),int(h*0.22)),label,fill=_WHITE,font=_font(int(52*s)),anchor="mm")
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
                 if t in V2_TECHNIQUES), None)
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
