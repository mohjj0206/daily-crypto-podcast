"""Shot 版型／音效多樣性閘門（2026-12-28 下午寫死版型審計）。

根因：cache script -> episode JSON 的轉換程式（cache_to_episode_v2.py）
不在 repo 內，episode JSON 是外部／手寫產物；今日週報
daily-2026-12-28.json 24 shots 只有 v2_studio_banter /
v2_headline_zoom 兩種 scene 交替、sfx 全部 whoosh 24/24，
repo 內沒有任何檢查擋得住，技巧輪替與音效情緒對應形同虛設。

本模組在渲染前（pipeline.run_episode，TTS 之前）fail-closed：
手寫／外部產生的 episode 必須依內容動態選 scene（數據幕／
對比／時間／流程／對話用既有 v2 scene 池）與 sfx（依 role：
hook/tension 用 impact、payoff 用 chime、一般幕無或稀疏 whoosh），
不得兩種版型交替、不得單一 sfx 洗版。技巧只增不刪，本閘門
只查分布，不指定用哪一種。

門檻（shots < 8 的小樣／測試不查）：
- scene 種數 >= min(4, ceil(n/6))（24 鏡至少 4 種）
- 單一 scene 占比 <= 60%
- 有 sfx 的幕占比 <= 75%（音效稀疏，不得每幕都加）
- sfx 種類中單一種類占比 <= 50%（sfx 幕 >= 8 時）
- 相鄰同 sfx 重複次數 <= max(2, 25% 轉場數)
"""
from __future__ import annotations

import math
from collections import Counter

MIN_SHOTS_TO_CHECK = 8
MAX_SINGLE_SCENE_SHARE = 0.60
MAX_SFX_COVERAGE = 0.75
MAX_SINGLE_SFX_SHARE = 0.50


def _scene_key(shot) -> str:
    if not isinstance(shot, dict):
        return ""
    return str(shot.get("scene") or shot.get("kind") or "").strip()


def _sfx_key(shot) -> str:
    if not isinstance(shot, dict):
        return ""
    return str(shot.get("sfx") or "").strip().lower()


def shot_plan_reasons(shots) -> list[str]:
    """回傳違規理由 list；空 list = 通過。純函數、無依賴。"""
    rows = [s for s in (shots or []) if isinstance(s, dict)]
    n = len(rows)
    if n < MIN_SHOTS_TO_CHECK:
        return []
    reasons = []
    scenes = Counter(k for k in (_scene_key(s) for s in rows) if k)
    min_kinds = min(4, math.ceil(n / 6))
    if len(scenes) < min_kinds:
        reasons.append(
            f"shot_scene_diversity:{n} 鏡只有 {len(scenes)} 種 scene"
            f"（{sorted(scenes)}），至少 {min_kinds} 種；"
            "依內容（數據／對比／時間／流程／對話）動態選既有 "
            "v2 scene 池，不得兩種版型寫死交替")
    if scenes:
        top_scene, top_count = scenes.most_common(1)[0]
        if top_count / n > MAX_SINGLE_SCENE_SHARE:
            reasons.append(
                f"shot_scene_dominance:{top_scene} 占 {top_count}/{n}"
                f"（{top_count / n:.0%}）> {MAX_SINGLE_SCENE_SHARE:.0%}")
    sfx_list = [_sfx_key(s) for s in rows]
    sfx_rows = [k for k in sfx_list if k]
    if len(sfx_rows) / n > MAX_SFX_COVERAGE:
        reasons.append(
            f"shot_sfx_coverage:{len(sfx_rows)}/{n} 幕有 sfx"
            f"（{len(sfx_rows) / n:.0%}）> {MAX_SFX_COVERAGE:.0%}；"
            "音效依 role 稀疏使用（hook/tension=impact、"
            "payoff=chime、一般幕無或稀疏 whoosh）")
    if len(sfx_rows) >= MIN_SHOTS_TO_CHECK:
        kinds = Counter(sfx_rows)
        top_sfx, top_sfx_count = kinds.most_common(1)[0]
        if top_sfx_count / len(sfx_rows) > MAX_SINGLE_SFX_SHARE:
            reasons.append(
                f"shot_sfx_dominance:{top_sfx} 占 sfx "
                f"{top_sfx_count}/{len(sfx_rows)}"
                f"（{top_sfx_count / len(sfx_rows):.0%}）"
                f"> {MAX_SINGLE_SFX_SHARE:.0%}，不得單一音效寫死全片")
    adjacent_repeats = sum(
        1 for a, b in zip(sfx_list, sfx_list[1:]) if a and a == b)
    max_repeats = max(2, int((n - 1) * 0.25))
    if adjacent_repeats > max_repeats:
        reasons.append(
            f"shot_sfx_adjacent_repeat:相鄰同 sfx 重複 "
            f"{adjacent_repeats} 次 > 上限 {max_repeats}")
    return reasons
