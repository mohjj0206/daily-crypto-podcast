"""GROK BOT 版型照抄參數（Mo 2026-12-24 13:55-13:57 明令複製優先於自學）。

來源原始碼（已移植進本 repo，逐值照抄不改）：
- Shorts: video_engine_v2/build_sol_ep02_shorts.py（Solana EP02 引流 Shorts
  v4Rr5apHPCE，1080x1920/30fps/42.8s）
- 長片深潛: video_engine_v2/build_eth_ep01_long.py（ETH EP01 Oxm0MTOHTK0）
  + video_engine_v2/book_visuals.py + speaker_vtuber.build_header_overlay
本模組只集中參數供各線組裝端引用，繪製邏輯仍用原 builder/visuals，
避免複製貼上漂移。改參數須同步原始 builder。
"""

# ---- Shorts（build_sol_ep02_shorts.py）----
GROK_SHORTS = dict(
    canvas=(1080, 1920), fps=30,
    bg=(8, 12, 24), grid_step=72, grid_color=(19, 28, 52),
    palette=dict(purple=(153, 69, 255), mint=(20, 241, 149),
                 cyan=(0, 194, 255), warn=(255, 92, 108),
                 gold=(255, 209, 102), cat=(135, 128, 255),
                 dog=(255, 195, 75)),
    safe_right=900, safe_bottom=1540, sub_center_x=480,
    # 頂部 banner: 漸層遮罩高270、頂條10px紫->綠漸層
    banner=dict(gradient_h=270, top_strip_h=10,
                label_box=(48, 52, None, 118), label_font=38,
                channel_font=34, title_xy=(48, 142), title_font=54,
                title_max_w=980),
    # 資訊面板: y248..825 全寬卡（x48..1032, radius26, outline3）
    panel=dict(box=(48, 248, 1032, 825), radius=26, outline_w=3),
    # 主播窗: dual (28,846,1024x558) / solo (255,846,570x560), radius24,
    # 邊框6px 說話者色, 陰影偏移(8,12) blur14
    stage_dual=(28, 846, 1024, 558), stage_solo=(255, 846, 570, 560),
    stage_radius=24, stage_outline_w=6,
    # 字幕: 說話者 pill(38字,高60)+48字兩行, 底 y=1534, radius24
    subtitle=dict(pill_font=38, pill_h=60, font=48, min_font=32,
                  radius=24, bottom=1534),
    # 動畫: ease_out_quart 進場 0.65-0.85s, 逐項延遲 0.35s, count-up 1.4-1.5s,
    # Ken Burns zoom 1.0->1.08/1.10, CTA bob sin 1.1Hz 振幅7px
    anim=dict(enter_s=0.8, stagger_s=0.35, countup_s=1.45,
              kenburns=(1.0, 1.08), cta_bob_hz=1.1, cta_bob_px=7),
    visuals=("hook_crash", "doubt_card", "paradox_split", "etf_bars",
             "alpenglow_speed", "risks_panel", "cta_ep02"),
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
