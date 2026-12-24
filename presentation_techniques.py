"""簡報技巧定版（2026-12-18 學自「一起學投資」量子集，Mo 指示套用到所有版型）。

七技巧：數字物件化、逐步揭露與旁白字幕同步、眉標+結論大標三層文字、
色彩語意固定、素材每幕跟當句息息相關無填空、動態克制（硬切+壓暗大字強調）、
主持縮小當錨點。避開參考影片缺點：字幕遮步驟、主持遮內容、文件小字密。
"""
from __future__ import annotations

import re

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
    # 冷錢包深潛（grokbot 981fc65）概念圖，只增不刪全部輪替
    "v2_cw_protection_boundary": "v2 冷熱錢包安全邊界雙區圖（概念、無編造統計）",
    "v2_cw_address_anatomy": "v2 地址投毒解剖（頭尾逐字核對概念圖）",
    "v2_cw_signature_types": "v2 盲簽 vs 明文簽名對照圖",
    # Cycle 7（grokbot 855db90）v7 模板，只增不刪全部輪替
    "v2_macro_contagion": "v2 全球流動性傳染鏈（東京→華盛頓→幣圈清算概念圖）",
    "v2_leverage_decay": "v2 槓桿波動耗損雙曲線（現貨 vs 槓桿概念圖）",
    "v2_orderflow_ledger": "v2 訂單流帳本（散戶止損→演算法→造市商）",
    # Cycle 8（grokbot 4f78787）v8 模板，只增不刪全部輪替
    "v2_expectation_flip": "v2 直覺 vs 現實翻牌反轉卡（反差問句 hook）",
    "v2_stablecoin_ebb_tide": "v2 BTC×穩定幣雙軌退潮圖（最終值 KPI）",
}


def drawable_overlay_techniques() -> tuple:
    """真正能在畫面上畫出來的 overlay 技巧（v2 33＋學入 21＝54）。

    2026-12-22 技巧審計：21 項非 v2 已在 media/v2_overlay 補齊
    可見繪製，不再不可選、也不假記 applied；全部同池輪替。
    """
    try:
        from media.v2_overlay import DRAWABLE_OVERLAY_TECHNIQUES
        return tuple(t for t in DRAWABLE_OVERLAY_TECHNIQUES
                     if t in LEARNED_TECHNIQUES)
    except Exception:
        return tuple(LEARNED_TECHNIQUES)


# 素材幕（video/photo）只上輕量 overlay，不用大圖表蓋住素材；
# 圖卡幕（chart/bignum）全池依內容資格選。
_LIGHT_OVERLAY = {
    "v2_canvas_30fps_scene", "v2_banter_listener_badge",
    "v2_lipsync_blink_ring", "v2_wordboundary_highlight",
    "v2_crosstalk_rhythm", "v2_procedural_sfx_wave",
    "v2_chapter_rail", "v2_editorial_callout",
    "full_frame_material", "new_element_per_line",
    "fixed_subtitle_sync", "storyboard_alignment",
    "frameless_fullbleed", "headline_highlighter",
    "speaking_ring_anchor", "cinematic_fullbleed_broll",
    "camera_push_grade", "host_window_punchin",
    "sound_design_hits", "indicator_big_title",
    "chart_emphasis_trio", "v2_evidence_board",
    "v2_expectation_flip",
}


def _overlay_context(scene=None, spec=None, context=None) -> dict:
    """由 scene/spec 組內容資格判定用的事實（不編造）。"""
    scene = scene or {}
    spec = spec or {}
    merged = dict(scene)
    if spec:
        merged.setdefault("presentation_spec", spec)
        merged.setdefault("slide_title", spec.get("title_zh"))
    try:
        from media.v2_overlay import merged_scene_rows
        rows = merged_scene_rows(merged)
    except Exception:
        rows = list(scene.get("numbers") or []) + list(
            spec.get("series") or [])
    vals = [float(r["value"]) for r in rows
            if isinstance(r.get("value"), (int, float))]
    text = " ".join(str(x or "") for x in (
        scene.get("text"), scene.get("slide_title"),
        scene.get("title_zh"), spec.get("title_zh"),
        scene.get("chapter"),
        " ".join(str(r.get("label") or "") for r in rows)))
    ctx = {
        "rows": rows, "vals": vals, "text": text,
        "has_number": bool(vals),
        "n_series": len(rows),
        "has_title": bool(str(scene.get("slide_title")
                              or spec.get("title_zh") or "").strip()),
        "has_text": bool(str(scene.get("text") or "").strip()),
        "has_speaker": bool(scene.get("speaker")),
        "scene_type": scene.get("scene_type") or "",
        "index_value": next(
            (v for v in vals if 0 <= v <= 100), None),
        "has_date": any(r.get("time_label") for r in rows) or bool(
            re.search(r"\d{1,2}月\d{1,2}日|\d{4}年", text)),
    }
    ctx.update(context or {})
    return ctx


# === 技巧合理性匹配（Mo 2026-12-24 11:04-11:05）===
# 匹配順序：數據形狀×主題語意先決定候選，適配主排序，輪替/歷史
# 罰分只在適配候選內次要排序；未宣告技巧預設不合格（fail-closed，
# 舊 rules.get(t, True) 黑名單式放行是音波/名牌/WiFi弧亂入根因）。
# 無適配技巧自動降級安全預設，合理性檢查失敗換預設並 log，
# 整片照常產出不卡片；硬錯誤（事實/內部標籤/同文）才擋公開。
SAFE_DEFAULT_OVERLAY = "fixed_subtitle_sync"  # 素材全幅+字幕同步

# 每項技巧宣告適用數據形狀：single單數字 compare兩值對比 trend序列
# share占比 index指數 flow資金流 dialogue對話 sound聲音 network網路
# material素材幕 text文字重點 topic主題限定
TECHNIQUE_SHAPES = {
    "v2_canvas_30fps_scene": ("text", "material"),
    "v2_banter_listener_badge": ("dialogue",),
    "v2_lipsync_blink_ring": ("dialogue",),
    "v2_wordboundary_highlight": ("text", "single"),
    "v2_surge_chart": ("single", "compare", "trend"),
    "v2_fear_gauge": ("index",), "v2_psychology_gauge": ("index",),
    "v2_etf_tugofwar": ("flow", "compare"),
    "v2_crosstalk_rhythm": ("dialogue",),
    "v2_procedural_sfx_wave": ("sound",),
    "v2_shorts_9x16_frame": ("topic",),
    "v2_laomo_gesture_tvcard": ("topic",), "v2_laomo_desk": ("topic",),
    "v2_scale_metaphor": ("compare",),
    "v2_editorial_callout": ("text", "single"),
    "v2_frontier_curve": ("index", "trend"),
    "v2_chapter_rail": ("text",),
    "v2_sol_chapter_divider": ("topic",), "v2_sol_quote_card": ("topic",),
    "v2_sol_cycle_chart": ("topic", "trend"),
    "v2_sol_etf_flows": ("topic", "flow"), "v2_sol_timeline": ("topic", "trend"),
    "v2_evidence_board": ("text", "single"),
    "v2_hidden_mechanism": ("single", "compare"),
    "v2_timeline_domino": ("trend",),
    "v2_cw_protection_boundary": ("topic",),
    "v2_cw_address_anatomy": ("topic",), "v2_cw_signature_types": ("topic",),
    "v2_macro_contagion": ("topic", "flow"),
    "v2_leverage_decay": ("topic", "trend"),
    "v2_orderflow_ledger": ("topic", "flow"),
    "v2_expectation_flip": ("text",), "v2_stablecoin_ebb_tide": ("topic", "flow"),
    "full_frame_material": ("material",),
    "indicator_big_title": ("index", "single"),
    "chart_emphasis_trio": ("compare",),
    "split_screen_compare": ("compare",),
    "metaphor_scene": ("compare",), "simplified_redraw": ("compare",),
    "table_crop_circle": ("compare",),
    "new_element_per_line": ("compare",), "storyboard_alignment": ("compare",),
    "fixed_subtitle_sync": ("text",), "frameless_fullbleed": ("material",),
    "smooth_rolling_number": ("single",), "headline_highlighter": ("text", "single"),
    "fund_flow_particles": ("flow",), "conflict_number_hook": ("compare",),
    "speaking_ring_anchor": ("dialogue",), "host_window_punchin": ("dialogue",),
    "cinematic_fullbleed_broll": ("material",),
    "camera_push_grade": ("network",),
    "sound_design_hits": ("sound",), "number_landing_ritual": ("single",),
}


def data_shape(scene=None, spec=None, context=None) -> str:
    """由數據形狀+主題語意判定本幕形狀（匹配第一步）。"""
    ctx = _overlay_context(scene, spec, context)
    text = ctx["text"]
    if any(w in text for w in ("聲音", "音效", "廣播", "播客", "podcast",
                               "訪談", "演講", "聽眾", "音波")):
        return "sound"
    if any(w in text for w in ("網路", "訊號", "連線", "傳輸", "直播",
                               "節點", "區塊鏈網路")):
        return "network"
    if ctx["scene_type"] in ("video", "photo") and not ctx["has_number"]:
        return "material"
    if ctx["index_value"] is not None and any(
            w in text for w in ("恐懼", "貪婪", "情緒", "指數")):
        return "index"
    if ctx["n_series"] >= 3 and ctx["has_date"]:
        return "trend"
    if ctx["n_series"] >= 2:
        return "compare"
    if ctx["n_series"] == 1:
        return "single"
    if ctx["has_speaker"] and ctx["has_text"]:
        return "dialogue"
    return "text"


def rationality_check(technique, scene=None, spec=None,
                      context=None) -> tuple:
    """合理性檢查：技巧是否與本幕數據形狀/主題匹配。

    回 (ok, reason)。失敗不擋出片，caller 換安全預設並 log。
    """
    if technique not in TECHNIQUE_SHAPES:
        return False, f"未宣告適用形狀:{technique}（fail-closed）"
    if technique in eligible_overlay_techniques(scene, spec, context):
        return True, f"形狀{data_shape(scene, spec, context)}適配"
    return False, (f"{technique} 不適配形狀"
                   f"{data_shape(scene, spec, context)}，降級安全預設")



def eligible_overlay_techniques(scene=None, spec=None,
                                context=None) -> list[str]:
    """內容資格判定（2026-12-22 審計：8 內容不對位、8 空殼）。

    技巧必須與本幕內容對位才可選：恐懼儀表只在 0-100 指數幕、
    Solana 技巧只在 Solana 幕、老莫技巧只在老莫幕、9:16 框只
    在直式、ETF 拉鋸只在 ETF/資金流幕、對比/衝突需至少兩值、
    時間軸需日期或多期資料、無數字不選數字技巧。
    無 scene/spec/context（舊呼叫/模擬）時全池可選。
    """
    pool = list(drawable_overlay_techniques())
    if scene is None and spec is None and context is None:
        return pool
    ctx = _overlay_context(scene, spec, context)
    if not ctx["text"].strip() and not ctx["has_title"] \
            and not ctx["has_number"]:
        # 內容未知：不臆測對位、不全池放行；回空池由 caller
        # 降級安全預設（素材全幅+字幕），不卡出片。
        return []
    text, low = ctx["text"], ctx["text"].lower()
    sol = bool(ctx.get("is_solana")) or "solana" in low or "sol " in low
    laomo = bool(ctx.get("is_laomo")) or "老莫" in text
    vertical = bool(ctx.get("is_vertical"))
    fear = any(w in text for w in ("恐懼", "貪婪", "情緒")) or bool(
        ctx.get("is_index"))
    etf = "etf" in low or any(w in text for w in (
        "資金流", "淨流入", "淨流出", "流入", "流出"))
    flow = etf or any(w in text for w in ("資金", "費率", "搬移", "轉移"))
    indicator = fear or any(w in text for w in (
        "指數", "rsi", "mvrv", "指標", "費率"))
    sound_topic = bool(ctx.get("is_sound")) or any(w in text for w in (
        "聲音", "音效", "廣播", "播客", "訪談", "演講", "聽眾", "音波")) \
        or "podcast" in low
    network_topic = bool(ctx.get("is_network")) or any(w in text for w in (
        "網路", "訊號", "連線", "傳輸", "直播", "節點"))
    material_scene = ctx["scene_type"] in ("video", "photo") or bool(ctx.get("is_material"))
    # 對話技巧須有實際台詞：speaker+旁白文字，dual_host 須明確
    # 傳入（舊預設 True 使空名牌永遠合格，2026-12-24 根因）。
    # 氣泡已帶說話者+台詞摘句（v2_overlay），有台詞即合理；
    # 無台詞（空名牌）不合格。dual_host 明確 False 時排除。
    dialogue = ctx["has_speaker"] and ctx["has_text"] and \
        ctx.get("dual_host") is not False
    # 多框技巧每框完整意義：至少兩列有意義標籤（誰/什麼+值），
    # 不切旁白碎片湊框（Strategy/1,500/比特幣價格三框根因）。
    labelled_rows = [r for r in ctx["rows"]
                     if len(str(r.get("label") or "").strip()) >= 4
                     and r.get("value") is not None]
    multi_box = len(labelled_rows) >= 2
    cold_wallet = bool(ctx.get("is_cold_wallet")) or any(
        w in text for w in ("冷錢包", "熱錢包", "助記詞", "盲簽",
                            "地址投毒", "硬體錢包"))
    rules = {
        "v2_fear_gauge": fear and ctx["index_value"] is not None,
        "v2_psychology_gauge": fear and ctx["index_value"] is not None,
        "v2_etf_tugofwar": etf and ctx["has_number"],
        "v2_sol_etf_flows": sol and etf and ctx["has_number"],
        "v2_sol_chapter_divider": sol and ctx["has_title"],
        "v2_sol_quote_card": sol and (ctx["has_text"] or ctx["has_title"]),
        "v2_sol_cycle_chart": sol and ctx["n_series"] >= 2,
        "v2_sol_timeline": sol and (ctx["has_date"]
                                    or ctx["n_series"] >= 3),
        "v2_cw_protection_boundary": cold_wallet,
        "v2_cw_address_anatomy": cold_wallet,
        "v2_cw_signature_types": cold_wallet,
        "v2_macro_contagion": any(w in text for w in (
            "利差", "殖利率", "美債", "流動性", "傳染", "清算")),
        "v2_leverage_decay": any(w in text for w in (
            "槓桿", "耗損", "震盪", "波動率")),
        "v2_orderflow_ledger": any(w in text for w in (
            "止損", "訂單流", "造市", "流動性提供")),
        "v2_expectation_flip": ctx["has_title"] or ctx["has_text"],
        "v2_stablecoin_ebb_tide": any(w in text for w in (
            "穩定幣", "USDT", "退潮", "供應")),
        "v2_laomo_gesture_tvcard": laomo,
        "v2_laomo_desk": laomo,
        "v2_shorts_9x16_frame": vertical,
        "v2_surge_chart": ctx["has_number"] and any(
            v > 0 for v in ctx["vals"]),
        "v2_scale_metaphor": ctx["n_series"] >= 2,
        "v2_frontier_curve": ctx["index_value"] is not None
        or ctx["n_series"] >= 3,
        "v2_timeline_domino": ctx["has_date"] or ctx["n_series"] >= 3,
        "v2_hidden_mechanism": ctx["has_number"],
        "v2_evidence_board": ctx["has_text"] or ctx["has_number"],
        "v2_editorial_callout": ctx["has_title"] or ctx["has_text"],
        "v2_chapter_rail": ctx["has_title"],
        "v2_wordboundary_highlight": ctx["has_text"] or ctx["has_title"],
        "v2_banter_listener_badge": dialogue,
        "v2_crosstalk_rhythm": dialogue,
        "v2_lipsync_blink_ring": dialogue,
        "indicator_big_title": indicator and ctx["has_number"],
        "chart_emphasis_trio": ctx["n_series"] >= 2,
        "split_screen_compare": ctx["n_series"] >= 2,
        "conflict_number_hook": ctx["n_series"] >= 2,
        "metaphor_scene": ctx["n_series"] >= 2,
        "simplified_redraw": ctx["n_series"] >= 2,
        "table_crop_circle": ctx["n_series"] >= 2,
        "smooth_rolling_number": ctx["has_number"],
        "number_landing_ritual": ctx["has_number"],
        "fund_flow_particles": flow,
        "headline_highlighter": ctx["has_title"] or ctx["has_text"],
        "fixed_subtitle_sync": ctx["has_text"],
        "new_element_per_line": multi_box,
        "storyboard_alignment": multi_box,
        "speaking_ring_anchor": dialogue,
        "host_window_punchin": dialogue,
        "v2_canvas_30fps_scene": ctx["has_text"] or ctx["has_title"],
        "v2_procedural_sfx_wave": sound_topic,
        "sound_design_hits": sound_topic,
        "camera_push_grade": network_topic,  # 同心弧只准網路/訊號主題
        "full_frame_material": material_scene,
        "frameless_fullbleed": material_scene,
        "cinematic_fullbleed_broll": material_scene,
    }
    eligible = [t for t in pool if rules.get(t, False)]  # fail-closed
    if ctx["scene_type"] in ("video", "photo"):
        eligible = [t for t in eligible if t in _LIGHT_OVERLAY]
    return eligible


def choose_overlay_techniques(history, count: int = 3,
                              used_this_episode=None, scene=None,
                              spec=None, context=None) -> list[str]:
    """疊加技巧輪替：內容資格過濾＋歷史罰分＋長期未用加權。

    2026-12-22 審計修復：移除 v2 插隊（非 v2 不再餓死）、移除
    字母序寫死（同分以名稱雜湊決定性打破，不依字母）、選取看
    內容（scene/spec 資格判定）。歷史越新罰分越重、總次數計入、
    長期未用加權，確保 46 項全部輪流。
    """
    import hashlib
    last_age: dict[str, int] = {}
    total: dict[str, int] = {}
    weighted: dict[str, float] = {}
    for age, entry in enumerate(reversed(history or [])):
        weight = 1.0 / (age + 1)
        for combo in entry.get("combos") or []:
            name = str(combo).split("/")[0]
            if name in LEARNED_TECHNIQUES:
                last_age.setdefault(name, age)
                total[name] = total.get(name, 0) + 1
                weighted[name] = weighted.get(name, 0.0) + weight
    # 同集已用次數計入罰分而非完全排除（2026-12-22 立即審計：
    # 素材幕輕量池只有 21 項、49 幕，完全排除後 caller 以
    # used[-3:] fallback，決定性排序使同 4 項循環 31 幕）。
    # 改為次數罰分：未用優先，池用完後最少用者先輪替，
    # 49 幕均勻分布於合格池，不再固定四項循環。
    from collections import Counter
    used_counts = Counter(used_this_episode or [])
    pool = eligible_overlay_techniques(scene, spec, context)
    shape = data_shape(scene, spec, context) if (
        scene is not None or spec is not None or context) else None
    if not pool:
        # 無適配技巧：降級安全預設（素材全幅+字幕），不卡出片
        print(f"[Rationality] shape={shape} candidates=[] "
              f"chosen={SAFE_DEFAULT_OVERLAY} reason=無適配降級預設")
        return [SAFE_DEFAULT_OVERLAY] * count

    def score(name: str) -> tuple:
        stale = min(last_age.get(name, 99), 12)
        penalty = (used_counts.get(name, 0) * 100.0
                   + weighted.get(name, 0.0) * 10
                   + total.get(name, 0) * 0.35
                   - stale * 1.2)
        tie = int(hashlib.sha256(name.encode()).hexdigest()[:8], 16)
        # 適配主排序=資格過濾（不合格者不進候選池）；池內
        # 輪替罰分次要排序，不加形狀分避免霸榜餓死輪替。
        return (penalty, tie)

    picks = sorted(pool, key=score)[:count]
    print(f"[Rationality] shape={shape} candidates={len(pool)} "
          f"chosen={picks} reason=數據形狀匹配+輪替次序")
    return picks


def simulate_overlay_rotation(episodes: int = 30, per_episode: int = 3,
                              context=None) -> dict:
    """模擬分布證據：連跑多集回傳每項次數/覆蓋/相鄰重複。

    context 預設為內容齊全幕（全池合格）；正式選取另有資格過濾。
    """
    from collections import Counter
    rich = {"is_solana": True, "is_laomo": True, "is_vertical": True,
            "is_index": True, "dual_host": True,
            "is_cold_wallet": True, "is_material": True,
            "is_sound": True, "is_network": True}
    rich.update(context or {})
    scene = {"text": "恐懼貪婪指數14，ETF資金流出，Solana老莫分析，"
                     "12月23日選擇權到期，冷錢包盲簽防護，美債殖利率利差清算，槓桿震盪耗損，散戶止損訂單流造市，穩定幣供應退潮",
             "slide_title": "市場情緒", "speaker": "female",
             "scene_type": "chart",
             "numbers": [{"label": "恐懼貪婪指數", "value": 14,
                          "display": "14"},
                         {"label": "ETF淨流出", "value": -9.02,
                          "display": "-9.02億"},
                         {"label": "選擇權到期", "value": 95,
                          "display": "95億",
                          "time_label": "12月23日"}]}
    hist, counts, prev, adjacent_repeat = [], Counter(), set(), 0
    for ep in range(episodes):
        picks = choose_overlay_techniques(
            hist, count=per_episode, scene=scene, context=rich)
        if prev & set(picks):
            adjacent_repeat += 1
        prev = set(picks)
        counts.update(picks)
        hist.append({"date": f"sim-{ep}",
                     "combos": [f"{p}/overlay" for p in picks]})
    pool = drawable_overlay_techniques()
    return {"episodes": episodes, "per_episode": per_episode,
            "pool_size": len(pool),
            "covered": sum(1 for t in pool if counts.get(t)),
            "counts": {t: counts.get(t, 0) for t in pool},
            "min_count": min(counts.get(t, 0) for t in pool),
            "max_count": max(counts.get(t, 0) for t in pool),
            "adjacent_repeat_episodes": adjacent_repeat}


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
