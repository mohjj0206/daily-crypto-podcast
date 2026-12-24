"""獨立時事 Shorts 資訊卡接通簡報技巧庫（Mo 2026-12-16）。

獨立 Shorts 每集本機組裝（build.py 複製改參數），資訊卡過去是
手繪靜態大字卡。本模組是組裝腳本的共用入口：數據幕把查證過的
series 交給 presentation_capability 的 shorts 直式子集
（choose_for_line 決定性選技巧、render_technique_frames 逐項揭示
+count-up），回傳可直接貼進既有版面（資訊卡 828x386 於 (72,1004)、
安全區不變）的 RGBA 卡片幀。播音室春聯、主播庫、hook/CTA 版面
都不在本模組範圍，保持既有 Shorts 格式。

用法（組裝腳本）：
    sys.path.insert(0, "<repo 根目錄>")
    from media.shorts_info_card import info_card_frame
    card = {"title_zh": "退出 vs 進場",
            "series": [{"label": "退出隊列", "value": 1446795,
                        "display": "144.7 萬顆"},
                       {"label": "進場隊列", "value": 336825,
                        "display": "33.7 萬顆"}],
            "source_note": "幣圈報報整理"}
    frame.paste(info_card_frame(card, progress), (72, 1004), ...)
progress 為該幕 0..1 進度，前 35% 做揭示（≤2 秒規則內由幕長決定，
組裝端幕長通常 6-10 秒，揭示約 2 秒）。

版型跨集輪替（Mo 2026-12-18）：組裝完成後呼叫
record_info_card_episode() 把本支 combo 寫入 shorts 歷史，
下一支 pick_technique/choose_for_line 避開近集版型。獨立
Shorts 本機組裝腳本不在 repo 內，完成點由組裝端呼叫本函式。
"""
from __future__ import annotations

from PIL import Image, ImageDraw

from media.presentation_capability import (
    choose_for_line, render_technique)

CARD_SIZE = (828, 386)
# 動畫順暢定版（Mo 2026-12-24：移植後動畫變慢/卡卡）：
# GROK 原生 30fps + 元素揭示 0.5-0.9s stagger；Muse 本機 Shorts
# 組裝曾用 FPS=20（17 支 build.py 實測）且揭示綁幕長比例
# （12s 幕揭示拖 4.2s）。定版：組裝一律 30fps、揭示以秒計
# 1.2s 內完成，不隨幕長拉長。
SHORTS_FPS = 30
REVEAL_SEC = 1.2


def reveal_progress(progress: float, scene_dur_sec: float = 0.0) -> float:
    """幕進度 0..1 → 揭示進度 0..1（smoothstep 前由呼叫端做）。

    給 scene_dur_sec 時揭示固定 REVEAL_SEC 秒完成；未給時維持
    舊比例行為（相容既有組裝腳本），但上限壓到前 20%。
    """
    progress = min(1.0, max(float(progress), 0.0))
    if scene_dur_sec and scene_dur_sec > 0:
        return min(1.0, progress * float(scene_dur_sec) / REVEAL_SEC)
    return min(1.0, progress / 0.20)
_pick_cache: dict[str, dict] = {}


def _spec_key(spec: dict) -> str:
    return repr(sorted((k, repr(v)) for k, v in spec.items()))


# 資訊卡只有 828x386，橫條圖標籤縮小後不可讀（實測），限定大字子集
CARD_TECHNIQUES = (
    "vs_cards", "bignum_cards", "number_impact", "full_bigtext",
    "ranking_list", "column_compare", "gauge_arc", "index_gauge",
    "progress_ring", "thermometer", "share_bar", "donut_share",
    "heatmap_tiles", "price_change", "headline_card", "checklist_card",
    "milestone_steps", "flow_arrows", "countdown_card", "news_card",
    "quote_card",
)


def pick_technique(spec: dict, used_this_episode=None) -> dict:
    """為一幕數據選 shorts 子集技巧（同 spec 快取，同集去重由
    used_this_episode 傳入已用 combo）。選到資訊卡不可讀技巧就
    加入已用清單重選，直到落入 CARD_TECHNIQUES。"""
    # 快取鍵含已用清單：同 spec 不同幕/不同集不得回同一版型
    # （Mo 2026-12-18：Shorts 版型同樣禁止固定）。
    key = _spec_key(spec) + "|" + ",".join(used_this_episode or [])
    if key not in _pick_cache:
        used = list(used_this_episode or [])
        for _ in range(200):
            pick = choose_for_line("shorts", spec,
                                   used_this_episode=used)
            if pick["chart_type"] in CARD_TECHNIQUES:
                break
            used.append(pick["combo"])
        _pick_cache[key] = pick
    return _pick_cache[key]


def info_card_frame(spec: dict, progress: float,
                    size: tuple[int, int] = CARD_SIZE,
                    used_this_episode=None,
                    scene_dur_sec: float = 0.0) -> Image.Image:
    """回傳資訊卡一幀（RGBA，圓角深藍卡＋技巧揭示內容）。

    progress 0..1：0..0.35 映射 emphasis 0.3→1.0 逐項揭示/count-up，
    之後停留完成幀。數字只來自 spec series（查證值），不自行生成。
    """
    if not spec.get("series"):
        raise ValueError("資訊卡 spec 必須帶查證過的 series 數據")
    # 圖卡意義閘門（Mo 2026-12-18）：裸數字／泛用標籤不上卡，
    # 組裝端必須給意義標籤（誰的、期間、流入流出）才准渲染。
    from media.meaning_gate import series_reasons_for_spec
    _bad = series_reasons_for_spec(spec)
    if _bad:
        raise ValueError("資訊卡意義閘門未過：" + "；".join(_bad))
    pick = pick_technique(spec, used_this_episode)
    p = reveal_progress(progress, scene_dur_sec)
    emphasis = 0.3 + 0.7 * (p * p * (3 - 2 * p))
    inner = render_technique(spec, pick["chart_type"],
                             (size[0] - 24, size[1] - 24), emphasis,
                             layout=pick["layout"], fit="cover")
    card = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle([2, 2, size[0] - 2, size[1] - 2], 26,
                        fill=(13, 24, 48, 235),
                        outline=(79, 195, 247, 200), width=3)
    # 直式版型變體（依輪替 layout）：強調邊上/左/下/四角，
    # 不是永遠同一張卡（Mo 2026-12-18）。
    accent = (249, 115, 22, 255)
    variant = pick.get("layout") or "full"
    if variant == "top_title_bottom_chart":
        d.rounded_rectangle([2, 2, size[0] - 2, 14], 6, fill=accent)
    elif variant == "left_chart_right_list":
        d.rounded_rectangle([2, 2, 14, size[1] - 2], 6, fill=accent)
    elif variant == "card_array":
        for cx, cy in ((2, 2), (size[0] - 42, 2),
                       (2, size[1] - 14), (size[0] - 42, size[1] - 14)):
            d.rounded_rectangle([cx, cy, cx + 40, cy + 12], 6,
                                fill=accent)
    else:
        d.rounded_rectangle([2, size[1] - 14, size[0] - 2,
                             size[1] - 2], 6, fill=accent)
    mask = Image.new("L", inner.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, inner.width - 1, inner.height - 1], 20, fill=255)
    card.paste(inner, (12, 12), mask)
    # GROK BOT v2 手法疊加（2026-12-20）：overlay 輪替選到的 v2
    # 技巧實際畫進資訊卡（9:16 Shorts builder/fear gauge 等），
    # 數字只用 spec 查證 series；失敗不擋片。
    try:
        from media.v2_overlay import apply_v2_overlay_image
        card = apply_v2_overlay_image(
            card, (pick.get("overlay_techniques") or [None])[0],
            {**spec, "_base_has_content": True})
    except Exception as _v2e:
        print(f"[V2Overlay] Shorts 資訊卡略過：{_v2e}")
    return card


def record_info_card_episode(episode_key: str = "",
                             is_test: bool = False,
                             combos=None) -> list[dict]:
    """獨立 Shorts 組裝完成後寫入 shorts 版型歷史（best-effort）。

    episode_key 未傳時用台北時間 key（一天兩支不互相覆蓋）；
    test/小樣傳 is_test=True 不寫。失敗只印 log 不擋片。"""
    from media.presentation_capability import (
        record_line_episode_best_effort, taipei_now_key)
    return record_line_episode_best_effort(
        "shorts", episode_key or taipei_now_key("shorts"),
        combos=combos, is_test=is_test)


def info_card_frames(spec: dict, steps: int = 4,
                     size: tuple[int, int] = CARD_SIZE,
                     used_this_episode=None) -> list[Image.Image]:
    """揭示幀序列（測試/小樣用）：progress 均分 0..0.35。"""
    steps = max(2, steps)
    return [info_card_frame(spec, 0.20 * i / (steps - 1), size,
                            used_this_episode)
            for i in range(steps)]
