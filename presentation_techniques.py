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
