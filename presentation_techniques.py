"""簡報技巧定版（2026-12-18 學自「一起學投資」量子集，Mo 指示套用到所有版型）。

七技巧：數字物件化、逐步揭露與旁白字幕同步、眉標+結論大標三層文字、
色彩語意固定、素材每幕跟當句息息相關無填空、動態克制（硬切+壓暗大字強調）、
主持縮小當錨點。避開參考影片缺點：字幕遮步驟、主持遮內容、文件小字密。
"""
from __future__ import annotations

# 1. 數字物件化：數據類型 -> 物件化呈現（先變畫面再講結論，禁用裸座標圖當預設）
OBJECTIFICATION = {
    "ratio": "waffle_100",        # 比例 -> 100 格方格圖，可數面積
    "filter": "two_piles",        # 篩選/保留淘汰 -> 兩疊物件
    "race": "dual_track",         # 雙方進度競賽 -> 雙賽道
    "process": "steps_highlight", # 流程/升級 -> 步驟列+目前步高亮
    "compare": "versus_objects",  # 對比 -> 左右物件隱喻（如實習生 vs 大腦）
    "share": "stacked_objects",   # 佔比結構 -> 物件堆疊
}

# 3. 三層文字：眉標（章節）-> 結論大標 -> 標籤/小字註明（來源日期）
TEXT_LAYERS = ("kicker", "headline", "label_source")

# 4. 色彩語意固定（全頻道一致，不逐集換）
COLOR_SEMANTICS = {
    "primary": "cyan",      # 主體/資產/一方
    "accent": "orange",     # 對方/目前步驟/主持
    "warning": "pink_red",  # 警告/笑點強調
    "done": "green",        # 通過/完成/安全墊
}

# 6. 動態克制
MOTION_RULES = {
    "transition": "hard_cut",          # 硬切為主，無花俏擦除翻頁
    "emphasis": "dim_plus_big_text",   # 強調=背景壓暗+超大字，同步旁白
    "reveal": "stepwise_with_narration",  # 逐步揭露，講到才出現
    "visual_beat_sec": (5, 12),        # 每 5-12 秒一個新元素
    "subtitle_beat_sec": (2, 4),
}

# 7. 主持縮小當錨點 + 避開缺點的安全區
HOST_ANCHOR = {"corner": "bottom_right", "max_width_ratio": 0.18,
               "must_not_cover": ("steps", "labels", "source_note")}
SUBTITLE_ZONE = {"must_not_cover": ("steps", "source_note", "face")}
MIN_LABEL_FONT_PX = 28  # 文件/小字下限，低於此改物件化或拆幕（避文件小字密）

# 各版型套用方式
FORMAT_APPLICATION = {
    "daily": "數據幕物件化（ETF流向=兩疊、佔比=方格、競賽=雙賽道）；眉標=章節、結論大標；雙主持縮角落錨點不遮步驟；逐步揭露同步旁白。",
    "book_deep_dive": "左視覺右條列保留，條列逐步揭露同步聽書旁白；數字物件化；眉標=章節、結論大標；主持縮小錨點。",
    "miaodong": "春聯邊框或A版窗式；框內簡報主體物件化+逐步揭露；貓小隻右下角動畫錨點、零去背；三層文字。",
    "shorts": "直式 hook 大字壓暗強調；單一物件化數字（方格/兩疊）逐步揭露；主持縮小錨點避 Shorts UI；字幕不遮 CTA。",
    "beginner_course": "四步流程高亮逐步推進（實作步驟）；眉標=堂/步、結論大標；截圖逐步揭露同步講解；主持錨點不遮截圖操作區。",
    "laomo": "TV 卡物件化（賽道/方格/兩疊）逐步揭露同步老莫旁白；眉標=指標類別、結論大標；老莫整幅不縮（人物即主體），字幕不遮 TV 卡步驟列。",
}

def validate_scene(scene: dict) -> list[str]:
    """回傳違規清單；空清單=通過。scene 欄位見 docs/PRESENTATION_TECHNIQUES.md。"""
    v = []
    if scene.get("data_type") and OBJECTIFICATION.get(scene["data_type"]) != scene.get("objectification"):
        v.append("數字未物件化或物件化類型不符")
    if not scene.get("narration_aligned"):
        v.append("素材與當句旁白未對齊（填空素材禁用）")
    if scene.get("reveal") != "stepwise_with_narration" and scene.get("data_type"):
        v.append("數據幕須逐步揭露同步旁白")
    for layer in TEXT_LAYERS:
        if not scene.get(layer):
            v.append(f"缺三層文字:{layer}")
    if scene.get("host_width_ratio", 0) > HOST_ANCHOR["max_width_ratio"] and scene.get("format") != "laomo":
        v.append("主持過大，須縮小當錨點")
    if scene.get("host_covers") or scene.get("subtitle_covers"):
        v.append("主持/字幕遮住步驟、標籤或來源小字")
    if scene.get("label_font_px", MIN_LABEL_FONT_PX) < MIN_LABEL_FONT_PX:
        v.append("小字過密，改物件化或拆幕")
    if scene.get("transition") not in (None, "hard_cut"):
        v.append("轉場須硬切克制")
    return v

# 2026-12-19 學自一起學投資/投資家富士的新增技巧（Mo：只增不刪、
# 不取代舊技巧、全部輪流用）。與 34 種圖表技巧並用：圖表技巧由
# choose_presentation 輪替，這 10 項疊加技巧由 choose_overlay_
# techniques 依歷史輪替，長期未用優先，確保每項都被排到。
LEARNED_TECHNIQUES = {
    "full_frame_material": "滿版素材打底（一句旁白一畫面）",
    "indicator_big_title": "指標中央大標命名（英文名＋中文譯名）",
    "chart_emphasis_trio": "圖表強調三工具（紅框/紅箭頭/黃結論框）",
    "split_screen_compare": "左右分屏對照（過去vs現在）",
    "metaphor_scene": "場景比喻字面化",
    "simplified_redraw": "重畫簡化圖（只留關鍵數字逐個彈出）",
    "table_crop_circle": "表格裁切放大＋紅圈圈關鍵值",
    "new_element_per_line": "每句新元素進場（3-6秒一景）",
    "fixed_subtitle_sync": "字幕固定樣式置底關鍵詞同步",
    "storyboard_alignment": "分鏡逐句對齊檢查",
    # 2026-12-20 自學進化 10 輪新增（只增不刪，輪替使用）
    "frameless_fullbleed": "無框全幅視覺（拔矩形圖卡框，數字直接長在畫面裡）",
    "smooth_rolling_number": "30fps 平滑滾動數字（smoothstep 落地同步口播）",
    "headline_highlighter": "頭條螢光筆（新聞標題黃底掃過關鍵句，附來源日期）",
    "fund_flow_particles": "資金流向粒子（節點間流動點，方向=流入/流出）",
    "conflict_number_hook": "衝突數字對開場（價格 vs 情緒背離，0-5秒丟出）",
    "speaking_ring_anchor": "主持說話聲波環錨點（音量脈動，不遮字幕）",
    # 2026-12-20 自學進化 R11-R15 新增（只增不刪，輪替使用）
    "cinematic_fullbleed_broll": "電影感滿版素材（實景/生成素材滿版打底）",
    "camera_push_grade": "慢推調色（慢推8-12%+統一調色顆粒vignette）",
    "host_window_punchin": "主播窗 punch-in（主播庫片段整幅圓角窗+說話者punch-in）",
    "sound_design_hits": "音效設計落點（whoosh換場/impact數字落點/riser揭曉）",
    "number_landing_ritual": "數字落地儀式（easeOutExpo滾動1.6s+落點停留+標籤後出）",
    # 2026-12-20 GROK BOT video_engine_v2 學入（Mo：能學的都學、
    # 應用到下次製作；只增不刪、全部輪替。sprite 未驗收不換主播，
    # 只學動態手法套現有主播/圖卡，繪製在 media/v2_overlay.py）
    "v2_canvas_30fps_scene": "v2 30fps Canvas 動態場景框（角標+速度線）",
    "v2_banter_listener_badge": "v2 雙主持聽者反應漫畫徽章",
    "v2_lipsync_blink_ring": "v2 口型平滑/眨眼聲波環錨點（套現有主播窗）",
    "v2_wordboundary_highlight": "v2 逐字字幕同步關鍵詞高亮條",
    "v2_surge_chart": "v2 surge 上衝折線箭頭數據場景",
    "v2_fear_gauge": "v2 fear gauge 恐懼貪婪儀表場景（查證值才畫指針）",
    "v2_etf_tugofwar": "v2 ETF tug-of-war 拉鋸雙向條場景",
    "v2_crosstalk_rhythm": "v2 相聲逗哏捧哏節奏氣泡",
    "v2_procedural_sfx_wave": "v2 程序化 SFX/BGM ducking 聲波落點",
    "v2_shorts_9x16_frame": "v2 9:16 Shorts builder 安全框",
    "v2_laomo_gesture_tvcard": "v2 老莫手勢整幅片段+動態電視卡（不去背）",
    # Cycle 2+3（grokbot 69102f7）編輯場景，只增不刪全部輪替
    "v2_scale_metaphor": "v2 實體尺度對比等角柱（高度=查證值比例）",
    "v2_editorial_callout": "v2 編輯註解引線卡（Vox式註解）",
    "v2_frontier_curve": "v2 效率前沿曲線+查證點",
    "v2_chapter_rail": "v2 章節路標進度條+章節標籤",
    # Cycle 4（grokbot 55451ab）Solana 場景，只增不刪全部輪替
    "v2_sol_chapter_divider": "v2 Solana 章節分隔幕（徽章+章節名）",
    "v2_sol_quote_card": "v2 Solana 引言卡（逐字查證引言才用）",
    "v2_sol_cycle_chart": "v2 Solana 週期圖（查證 series 才畫）",
    "v2_sol_etf_flows": "v2 Solana ETF 流向柱（進出查證值）",
    "v2_sol_timeline": "v2 Solana 時間軸里程碑（日期查證）",
    # Cycle 5（grokbot 03d9b01）v5 模板，只增不刪全部輪替
    "v2_psychology_gauge": "v2 心理儀表（查證0-100值才畫指針）",
    "v2_evidence_board": "v2 證據板（聚光+圖釘+連線+印章）",
    "v2_laomo_desk": "v2 老莫播報桌電視卡（整幅不去背）",
    # Cycle 6（grokbot b523b4f）v6 模板，只增不刪全部輪替
    "v2_hidden_mechanism": "v2 隱藏機制（表面KPI→X光橋→查證長條）",
    "v2_timeline_domino": "v2 歷史骨牌時間軸（日期查證、當下節點高亮）",
}


def drawable_overlay_techniques() -> tuple:
    """真正能在圖卡幕上畫出來的 overlay 技巧（v2 繪製層）。

    LEARNED_TECHNIQUES 其餘項目是版型/節奏原則（滿版素材、
    分鏡對齊等），由其他層實現、不是 overlay 繪製；把它們選進
    overlay 會畫不出來卻被記成 applied（2026-12-22 日報根因）。
    技巧不刪、仍在盤點內，只是不再冒充 overlay。
    """
    try:
        from media.v2_overlay import V2_TECHNIQUES
        return tuple(t for t in V2_TECHNIQUES if t in LEARNED_TECHNIQUES)
    except Exception:
        return tuple(t for t in LEARNED_TECHNIQUES
                     if t.startswith("v2_"))


def choose_overlay_techniques(history, count: int = 3,
                              used_this_episode=None) -> list[str]:
    """疊加技巧輪替：只選可繪 v2 技巧，歷史越久未用越優先。

    history 同 presentation 歷史格式，combos 可含技巧名本身或
    combo 字串。決定性選擇，GitHub 可重現。"""
    last_age: dict[str, int] = {}
    total: dict[str, int] = {}
    for age, entry in enumerate(reversed(history or [])):
        for combo in entry.get("combos") or []:
            name = str(combo).split("/")[0]
            if name in LEARNED_TECHNIQUES:
                last_age.setdefault(name, age)
                total[name] = total.get(name, 0) + 1
    used = set(used_this_episode or [])
    ranked = sorted(
        (t for t in drawable_overlay_techniques() if t not in used),
        key=lambda t: (-min(last_age.get(t, 99), 99),
                       0 if (t.startswith("v2_")
                             and last_age.get(t, 99) >= 99) else 1,
                       total.get(t, 0), t))
    return ranked[:count]


def technique_inventory(history=None) -> dict:
    """技巧盤點：總數、每項使用次數/最近使用集數、從未用清單。

    34 圖表技巧在 scene_engine.presentation.ALL_TECHNIQUES，
    此處盤點疊加技巧；合併盤點見 docs/PRESENTATION_TECHNIQUES.md。
    """
    counts = {t: 0 for t in LEARNED_TECHNIQUES}
    last = {}
    for age, entry in enumerate(reversed(history or [])):
        for combo in entry.get("combos") or []:
            name = str(combo).split("/")[0]
            if name in counts:
                counts[name] += 1
                last.setdefault(name, age)
    return {"total": len(LEARNED_TECHNIQUES), "counts": counts,
            "episodes_since_last_use": last,
            "never_used": [t for t, c in counts.items() if c == 0]}

# 2026-12-19 學習模組四函式併入（Mo 同意繼續處理 repo 做完）：
# storyboard_alignment_check / draw_emphasis / simplified_redraw_plan /
# keyword_sync_reveal，學自一起學投資與投資家富士。
RED = (230, 40, 40)
YELLOW = (255, 210, 0)


def storyboard_alignment_check(scenes, max_scene_sec=6.0, min_scene_sec=2.5):
    """scenes: [{narration, visual, duration}]。回傳問題清單（空=合格）。
    規則：一句旁白一畫面（每景恰一句）、3-6 秒一景、畫面不得空、
    相鄰版型不得相同（輪替）。"""
    problems = []
    prev_layout = None
    for i, s in enumerate(scenes):
        text = (s.get("narration") or "").strip()
        if not text:
            problems.append(f"scene{i}: 無旁白")
        if text.count("。") + text.count("！") + text.count("？") > 1:
            problems.append(f"scene{i}: 一景多句，違反一句一畫面")
        if not (s.get("visual") or "").strip():
            problems.append(f"scene{i}: 無畫面元素")
        d = float(s.get("duration") or 0)
        if d > max_scene_sec:
            problems.append(f"scene{i}: {d:.1f}s 超過 {max_scene_sec}s 一景上限")
        if 0 < d < min_scene_sec:
            problems.append(f"scene{i}: {d:.1f}s 太短看不清")
        layout = s.get("layout")
        if layout and layout == prev_layout:
            problems.append(f"scene{i}: 版型與上一景相同未輪替")
        prev_layout = layout
    return problems


def keyword_sync_reveal(narration, keywords, duration):
    """依關鍵詞在旁白中的位置比例，算出揭露時刻（秒）。
    字幕黃字與畫面元素在同一時刻出現＝同步。"""
    out = []
    n = max(len(narration), 1)
    for kw in keywords:
        pos = narration.find(kw)
        if pos < 0:
            continue
        out.append({"keyword": kw, "at_sec": round(duration * pos / n, 2)})
    return sorted(out, key=lambda x: x["at_sec"])


def simplified_redraw_plan(points, keep=3):
    """簡化重畫：只留關鍵數字（首、極值、尾），其餘捨棄；
    回傳逐個彈出順序（每 0.8 秒一個）。"""
    if len(points) <= keep:
        chosen = list(points)
    else:
        idx = {0, len(points) - 1,
               max(range(len(points)), key=lambda i: points[i][1]),
               min(range(len(points)), key=lambda i: points[i][1])}
        chosen = [points[i] for i in sorted(idx)][:keep + 1]
    return [{"label": l, "value": v, "pop_at_sec": round(0.8 * i, 2)}
            for i, (l, v) in enumerate(chosen)]


def draw_emphasis(draw, kind, box, text="", font=None):
    """圖表三強調。box=(x0,y0,x1,y1)。
    range_box 紅框區間；arrow 紅箭頭指向；conclusion 黃結論框。"""
    x0, y0, x1, y1 = box
    if kind == "range_box":
        draw.rectangle(box, outline=RED, width=6)
    elif kind == "arrow":
        draw.line([(x0, y1), (x1, y0)], fill=RED, width=8)
        draw.polygon([(x1, y0), (x1 - 34, y0 + 6), (x1 - 6, y0 + 34)], fill=RED)
    elif kind == "conclusion":
        draw.rectangle(box, fill=YELLOW)
        if text and font:
            draw.text(((x0 + x1) / 2, (y0 + y1) / 2), text,
                      fill=(20, 20, 20), font=font, anchor="mm")
    else:
        raise ValueError(kind)
