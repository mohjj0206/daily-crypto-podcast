"""GROK BOT 版型照抄參數（Mo 2026-12-24 明令複製優先於自學；
2026-12-25 13:33-13:36 定版 100% 版型套用、不要亂改）。

Shorts 版型範本 = Solana Shorts https://youtube.com/shorts/v4Rr5apHPCE
（1080x1920、30fps、42.77s）。生產程式不是照本模組自寫模板，而是
直接用 GROK 原程式邏輯參數化：
  video_engine_v2/build_shorts_grok.py
  （原程式 video_engine_v2/build_sol_ep02_shorts.py 950 行逐行參數化；
    版型幾何/配色/字級/主播位置大小/面板/字幕/動畫曲線與時長/fps=30
    全部原封不動，只換內容參數：標題文字、劇本、數字、素材圖、配音。
    任何版型參數改動 = 不合格。）
本模組是逐值對照表：每個值都標原程式出處，驗收時原片值 vs 成品值
相同才交付。長片深潛來源 build_eth_ep01_long.py + book_visuals.py。
"""

TEMPLATE_SOURCE = "v4Rr5apHPCE"
TEMPLATE_URL = "https://youtube.com/shorts/v4Rr5apHPCE"
SHORTS_PRODUCTION_BUILDER = "video_engine_v2/build_shorts_grok.py"
SHORTS_ORIGINAL_BUILDER = "video_engine_v2/build_sol_ep02_shorts.py"
SHORTS_EPISODE_EXAMPLE = "video_engine_v2/episodes/shorts_grok_sol_ep02.json"

# 連續動畫規則（原程式 render 迴圈本就如此，寫死防回歸）：
# host/card 每幀以 t = i / FPS（t*30 取樣）連續計算；禁止 20fps 取幀、
# progress 量化 20 階、重複幀湊 30。揭示後持續微動畫 = 原程式的
# count-up/bar 連續進度、Ken Burns、CTA bob、主播逐幀 ping-pong。
# 靜止幀門檻 <=25%（原片 17%、中午重做版 33% 應擋），閘門實作
# media/shorts_fps_gate.py。
CONTINUOUS_ANIMATION = dict(
    sample_fps=30, forbid_quantize_fps=20,
    forbid_duplicate_frame_padding=True,
    host_sampling="t*30 pingpong_index(i, len(frames))",
    card_sampling="continuous t=i/FPS, ease_out_quart/cubic",
    post_reveal_motion=("countup", "bar", "kenburns", "cta_bob",
                        "host_pingpong"),
    static_frame_ratio_max=0.25,
    static_diff_threshold=0.05,
    reference_static_ratio=0.17,
)

# ---- Shorts（build_sol_ep02_shorts.py 逐值）----
GROK_SHORTS = dict(
    template_source=TEMPLATE_SOURCE,
    production_builder=SHORTS_PRODUCTION_BUILDER,
    canvas=(1080, 1920), fps=30,  # W,H,FPS 第45行；fps 鎖定 30
    bg=(8, 12, 24), grid_step=72, grid_color=(19, 28, 52),
    glow_purple_alpha=36, glow_mint_alpha=24, glow_blur=90,
    palette=dict(purple=(153, 69, 255), mint=(20, 241, 149),
                 cyan=(0, 194, 255), warn=(255, 92, 108),
                 gold=(255, 209, 102), cat=(135, 128, 255),
                 dog=(255, 195, 75)),
    speaker_style=dict(
        cat=dict(label="以太喵", bg=(91, 82, 229, 245),
                 border=(170, 165, 255, 255), fg=(255, 255, 255, 255)),
        dog=dict(label="比特汪", bg=(245, 166, 35, 245),
                 border=(255, 214, 130, 255), fg=(20, 18, 12, 255))),
    safe_right=900, safe_bottom=1540, sub_center_x=480,
    # 頂部 banner（top_banner）：漸層遮罩高270、頂條10px 紫->mint 漸層；
    # 紫 pill (48,52)-(48+label_w+48,118) radius16 fill purple alpha240
    # outline mint width2，label 38字白字 (72,60)；頻道 34字
    # (220,228,248) 於 (48+label_w+70,64)；標題 mint 54字單行 (48,142)
    # fit_font 縮至寬<=980。禁止深色 pill/日期/白字兩行標題（中午版差異）。
    banner=dict(
        gradient_h=270, gradient_color=(6, 9, 20), gradient_alpha=220,
        top_strip_h=10,
        label_box=(48, 52, None, 118), label_radius=16,
        label_fill=(153, 69, 255, 240), label_outline=(20, 241, 149, 255),
        label_outline_w=2, label_xy=(72, 60), label_font=38,
        label_color=(255, 255, 255, 255),
        channel_dx=70, channel_y=64, channel_font=34,
        channel_color=(220, 228, 248, 255),
        title_xy=(48, 142), title_font=54, title_max_w=980,
        title_color=(20, 241, 149, 255), title_lines=1),
    # 資訊面板：(48,248,1032,825) 全幅設計內容（大數字/條列/對照），
    # radius26 outline3。禁止塞小白卡＋空置（中午版差異）。
    panel=dict(box=(48, 248, 1032, 825), radius=26, outline_w=3,
               full_bleed_content=True),
    # 主播窗（stage_geometry/compose_stage）：solo (255,846,570x560)、
    # dual (28,846,1024x558)，radius24，邊框6px 說話者色，
    # 陰影偏移(8,12) blur14 alpha175；dual 名牌 32字 (x+22,y+18) 高48。
    # solo 不得拉成 dual 窗特寫（中午版差異）。
    stage_dual=(28, 846, 1024, 558), stage_solo=(255, 846, 570, 560),
    stage_radius=24, stage_outline_w=6,
    stage_shadow_offset=(8, 12), stage_shadow_blur=14,
    stage_shadow_alpha=175, stage_nameplate_font=32,
    # 字幕（subtitle_overlay）：說話者 pill 左置（38字、高60、radius14、
    # 寬=label_w+44）＋48字文字兩行（lh=font+14，縮至 min 32），
    # 底 y=1534（SAFE_BOTTOM-6），box radius24 fill (8,12,24,238)
    # outline 說話者 border alpha210 width3，center_x=480 夾在
    # [36, SAFE_RIGHT-box_w]，文字區 x=pill右+22、左右 padding 30。
    # 禁止 pill 置中上方/分行框（中午版差異）。
    subtitle=dict(
        pill_font=38, pill_h=60, pill_radius=14, pill_pad_w=44,
        pill_left=True, font=48, min_font=32, line_h_extra=14,
        max_lines=2, radius=24, bottom=1534, center_x=480,
        box_fill=(8, 12, 24, 238), outline_alpha=210, outline_w=3,
        pad_x=30, pill_text_gap=22, min_x=36),
    # 動畫（原程式逐幕）：ease_out_quart/cubic 進場 0.65-0.85s、
    # 逐項 stagger 0.35s（risks 0.75s）、count-up 1.4-1.5s、
    # Ken Burns zoom 1.0->1.08/1.09/1.10（hook 1.02->1.10、CTA 1.0->1.04）、
    # CTA bob sin 1.1Hz 振幅7px。每幀 t=i/30 連續取樣，禁止量化。
    anim=dict(
        ease=("ease_out_quart", "ease_out_cubic"),
        enter_s_range=(0.65, 0.85), stagger_s=0.35,
        risks_stagger_s=0.75, countup_s_range=(1.4, 1.5),
        kenburns=(1.0, 1.08), kenburns_hook=(1.02, 1.10),
        kenburns_speed=(1.0, 1.09), kenburns_cta=(1.0, 1.04),
        cta_bob_hz=1.1, cta_bob_px=7,
        sample_fps=30, forbid_quantize_fps=20),
    visuals=("hook_crash", "doubt_card", "paradox_split", "etf_bars",
             "alpenglow_speed", "risks_panel", "cta_ep02"),
    continuous_animation=CONTINUOUS_ANIMATION,
)

# ---- 長片深潛（build_eth_ep01_long.py + book_visuals.py）----
GROK_LONG = dict(
    canvas=(1920, 1080), fps=30,
    bg=(10, 14, 26), grid_step=96,
    # header overlay: 漸層126px, 左 accent bar (42,22,8x78),
    # kicker 22字 (66,20), headline 34字 (66,52), 右 badge 高44
    header=dict(gradient_h=126, accent_bar=(42, 22, 50, 100),
                kicker_xy=(66, 20), kicker_font=22,
                headline_xy=(66, 52), headline_font=34, badge_h=44),
    # 左視覺右條列（book cover frame）: 封面高660 x175 y155,
    # 右欄 x740, 條列 y415 起每96px 高76, 逐項延遲0.35s
    cover=dict(h=660, x=175, y=155, right_x=740,
               bullet_y0=415, bullet_step=96, bullet_h=76),
    # 章節分隔: 中央面板 (160,210)-(1760,770) radius28, 進度條底
    chapter=dict(panel=(160, 210, 1760, 770), radius=28),
    # 金句卡: 面板 (160,155)-(1760,820), 左金色豎條, 逐行延遲0.55s
    quote=dict(panel=(160, 155, 1760, 820), radius=26),
    subtitle_font=38, subtitle_max_w=1920 - 340, subtitle_max_lines=2,
    shot_types=("vtuber_solo", "vtuber_dual", "broll_video", "broll_photo",
                "chapter_divider", "quote_card", "chart_anim"),
    chart_kinds=("eth_cycle", "eth_timeline", "comparison", "bars",
                 "allocation", "checklist"),
    anim=dict(enter_s=0.85, stagger_s=0.35, line_stagger_s=0.55),
)
