"""Shared layout constants for YouTube Shorts' mobile UI-safe composition."""
import re


SHORTS_SUBTITLE_BASELINE_RATIO = 0.78

# 這些詞要整組換行，避免「簽／章」、「量子電／腦」這類單字斷行。
_KEEP_TOGETHER = (
    "橢圓曲線簽章",
    "橢圓曲線",
    "量子電腦",
    "量子威脅",
    "ECDSA",
    "Schnorr",
    "Shor",
)


def shorts_subtitle_baseline_y(frame_height):
    """Place captions above the lower platform-control overlay area."""
    height = int(frame_height)
    if height <= 0:
        raise ValueError("Shorts frame height must be positive.")
    return int(round(height * SHORTS_SUBTITLE_BASELINE_RATIO))


def _char_units(ch):
    if ch.isspace():
        return 0.35
    if ord(ch) < 128:
        return 0.55
    return 1.0


def _units(text):
    return sum(_char_units(ch) for ch in text)


def wrap_short_display_lines(text, max_units, max_lines=2):
    """把直式標題與資訊卡拆成均衡行，不在詞中間留下單字。

    中文約 1 個單位，英文約 0.55。優先在標點、空白，以及橢圓曲線、
    量子電腦、ECDSA 這類專名之前斷行。
    """
    raw = re.sub(r"\s+", " ", str(text or "")).strip()
    if not raw:
        return []
    max_units = float(max_units)
    max_lines = max(1, int(max_lines))
    if max_units <= 0 or max_lines == 1 or _units(raw) <= max_units + 0.01:
        return [raw]

    protected_starts = set()
    for token in _KEEP_TOGETHER:
        start = 0
        while True:
            found = raw.find(token, start)
            if found < 0:
                break
            if found > 0:
                protected_starts.add(found)
            start = found + max(1, len(token))

    def rank(index):
        if index <= 0 or index >= len(raw):
            return 0
        if raw[index] in "，。！？、；：":
            return 0
        if index in protected_starts:
            return 8
        prev = raw[index - 1]
        if prev in "，。！？、；：":
            return 7
        if prev in "／/":
            return 6
        if prev == " " or raw[index] == " ":
            return 5
        return 1

    lines = []
    cursor = 0
    while cursor < len(raw) and len(lines) < max_lines - 1:
        remaining = raw[cursor:]
        if _units(remaining) <= max_units + 0.01:
            lines.append(remaining.strip())
            cursor = len(raw)
            break
        best_index = None
        best_key = None
        acc = 0.0
        for offset in range(1, len(remaining)):
            acc += _char_units(remaining[offset - 1])
            if acc > max_units + 0.01:
                break
            score = rank(cursor + offset)
            if score <= 0:
                continue
            left = remaining[:offset].strip()
            right = remaining[offset:].strip()
            if _units(left) < 1.6 or _units(right) < 1.6:
                continue
            key = (score, acc, offset)
            if best_key is None or key > best_key:
                best_key = key
                best_index = offset
        if best_index is None:
            acc = 0.0
            best_index = 1
            for offset in range(1, len(remaining)):
                acc += _char_units(remaining[offset - 1])
                right_units = _units(remaining[offset:].strip())
                if acc <= max_units + 0.01 and right_units >= 1.6:
                    best_index = offset
                elif acc > max_units + 0.01:
                    break
        left = remaining[:best_index].strip()
        if not left:
            break
        lines.append(left)
        cursor += best_index
        while cursor < len(raw) and raw[cursor].isspace():
            cursor += 1
    if cursor < len(raw):
        tail = raw[cursor:].strip()
        if tail:
            lines.append(tail)
    lines = _pull_orphan_onto_previous_break(lines)
    return lines or [raw]


def _pull_orphan_onto_previous_break(lines):
    """最後一行若只剩一個字，就從上一行移一個字下來。"""
    if len(lines) < 2:
        return lines
    adjusted = list(lines)
    while len(adjusted) >= 2 and _units(adjusted[-1]) < 1.6 and _units(adjusted[-2]) > 2.4:
        previous = adjusted[-2]
        moved = previous[-1]
        adjusted[-2] = previous[:-1].rstrip()
        adjusted[-1] = (moved + adjusted[-1]).lstrip()
        if not adjusted[-2]:
            adjusted.pop(-2)
            break
    return [line for line in adjusted if line]


# 直式版型變體（Mo 2026-12-18：Shorts 版型禁止固定一種）。
# 依內容性質給可用清單，再選近集最少用者（決定性輪替）。
SHORTS_LAYOUT_VARIANTS = {
    "data": ("data_card_bottom", "data_card_center", "vs_split",
             "ranking_stack", "big_number_top"),
    "news": ("headline_top", "quote_center", "timeline_vertical",
             "checklist_stack"),
    "story": ("full_bleed_caption", "split_host_card", "card_array_2x2",
              "big_number_top"),
}


def choose_shorts_layout(kind: str, history=None,
                         used_this_episode=None) -> str:
    """依內容性質輪替直式版型：近集用過加重避開、同集不重複。"""
    options = SHORTS_LAYOUT_VARIANTS.get(kind) or \
        SHORTS_LAYOUT_VARIANTS["data"]
    used = list(used_this_episode or [])
    score = {}
    for age, entry in enumerate(reversed(history or [])):
        weight = 1.0 / (age + 1)
        for combo in entry.get("combos") or []:
            # 版型以 layout:<name>/shorts 記入歷史（2026-12-22 早上
            # 審計 C1：舊版讀技巧 combo 名，罰分恆 0 永遠選第一個）
            raw = str(combo)
            name = (raw[len("layout:"):].split("/")[0]
                    if raw.startswith("layout:")
                    else raw.split("/")[0])
            score[name] = score.get(name, 0.0) + weight
    ranked = sorted(
        options,
        key=lambda name: (1000 if name in used else 0)
        + score.get(name, 0.0) * 10 + options.index(name) * 0.1)
    return ranked[0]


# ── 獨立時事 Shorts 整片骨架（2026-12-25 Mo 定版固定 GROK 版型）──
# 根因：獨立 Shorts 組裝不在 repo、每集複製上一集 build.py 改文案，
# 骨架座標（標題 y64/132、主播窗 (72,377) 936x572、資訊卡 (72,1004)
# 828x386、字幕 y1448）從未輪替；只有資訊卡「內部」技巧在換，
# 觀眾看到的整片版型永遠同一張。以下骨架讓標題/主播/資訊卡/字幕
# 的位置與大小真的換，組裝端必須用 pick_frame_layout 選版並照
# geometry 渲染，禁止再複製上一集座標。安全區：x<=900（右側 UI）、
# 字幕底 <=1620（下方 UI）。
FRAME_LAYOUTS = {
    # 經典：標題上、主播中、卡下（舊版，保留為輪替一員不再獨佔）
    "classic_studio": dict(title=(72, 64, 92), host=(72, 377, 936, 572),
                           card=(72, 1004, 828, 386), subtitle_y=1448,
                           couplet="window"),
    # 卡片主導：資訊卡放大置中上、主播縮小下左
    "card_dominant": dict(title=(72, 56, 84), host=(72, 1080, 560, 342),
                          card=(72, 330, 828, 640), subtitle_y=1470,
                          couplet="host"),
    # 主播大窗：主播佔上半大面積、卡片扁條下
    "host_big_top": dict(title=(72, 1080, 88), host=(36, 90, 936, 760),
                         card=(72, 1300, 828, 250), subtitle_y=1580,
                         couplet="window"),
    # 左右分屏：主播左上、卡片右下錯位
    "split_offset": dict(title=(72, 64, 88), host=(36, 360, 700, 428),
                         card=(170, 860, 730, 470), subtitle_y=1390,
                         couplet="host"),
    # 標題置底：主播上、卡中、標題壓字幕上方
    "title_bottom": dict(title=(72, 1180, 96), host=(72, 80, 936, 572),
                         card=(72, 700, 828, 420), subtitle_y=1450,
                         couplet="window"),
    # 全幅主播背景：主播鋪滿上 2/3、卡片疊下緣
    "host_fullbleed": dict(title=(72, 70, 90), host=(0, 0, 1080, 1180),
                           card=(90, 1020, 760, 360), subtitle_y=1430,
                           couplet="none"),
    # 時間軸側欄：左窄欄放標題、主播右上、卡右下
    "rail_left": dict(title=(48, 420, 72), host=(300, 90, 620, 520),
                      card=(300, 660, 600, 560), subtitle_y=1290,
                      couplet="host"),
    # 數字先行：卡片置頂（第一幀衝突數字）、主播中下
    "number_first": dict(title=(72, 760, 88), host=(72, 1030, 700, 428),
                         card=(72, 80, 828, 600), subtitle_y=1500,
                         couplet="host"),
    # GROK Solana Shorts 照抄骨架（build_sol_ep02_shorts.py 原始參數）：
    # 標題banner上、資訊面板 y248..825、主播窗 y846、字幕底1534
    # 逐值對齊原片 v4Rr5apHPCE / build_sol_ep02_shorts.py（Mo 2026-12-25
    # 100% 套用）：banner label pill (48,52) 38字、標題 mint 54字 y142
    # 單行、面板 (48,248)-(1032,825)、stage solo (255,846,570x560) /
    # dual (28,846,1024x558) radius24 outline6、字幕 pill 左置+48字兩行
    # 底1534 center480、fps30 連續動畫。生產程式
    # video_engine_v2/build_shorts_grok.py（原程式參數化），本 geometry
    # 只作對照，任何值改動 = 不合格。
    "grok_panel_stage": dict(
        title=(48, 142, 54), host=(28, 846, 1024, 558),
        host_dual=(28, 846, 1024, 558), host_solo=(255, 846, 570, 560),
        card=(48, 248, 984, 577), card_box=(48, 248, 1032, 825),
        banner_label=(48, 52, 38), banner_channel_font=34,
        stage_radius=24, stage_outline_w=6, panel_radius=26,
        subtitle_y=1382,  # 兩行字幕 box 頂 = 底1534-152
        subtitle_bottom=1534, subtitle_center_x=480,
        subtitle_font=48, subtitle_pill_font=38, subtitle_pill_h=60,
        fps=30, template_source="v4Rr5apHPCE",
        production_builder="video_engine_v2/build_shorts_grok.py",
        couplet="none"),
}


# Mo 2026-12-25 12:49 定版：Shorts 固定用 GROK 版型，不再輪替骨架。
# 其他骨架保留在 FRAME_LAYOUTS 供查閱/回退，生產選版一律不選。
# 引流 Shorts 若共用本函數同樣固定 GROK；日常生活 Shorts（Mo 手機
# 素材型態）不走本函數，不受影響。資訊卡技巧輪替不在此列、不變。
FIXED_FRAME_LAYOUT = "grok_panel_stage"


def pick_frame_layout(history_names=None, kind="news", seed=""):
    """選整片骨架：固定回 grok_panel_stage（Mo 2026-12-25 定版）。

    history_names/kind/seed 保留參數相容既有呼叫端，但不再影響結果：
    不論歷史、題材、seed，連跑多次皆 grok_panel_stage，照
    media/grok_template.py GROK_SHORTS 參數渲染。
    """
    return FIXED_FRAME_LAYOUT


def frame_layout_geometry(name):
    if name not in FRAME_LAYOUTS:
        raise ValueError(f"未知 Shorts 骨架: {name}")
    return dict(FRAME_LAYOUTS[name])
