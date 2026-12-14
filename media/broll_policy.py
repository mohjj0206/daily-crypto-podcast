"""B-roll retrieval policy compatibility facade.

Provider retrieval lives here; pure timeline QA and report serialization are
separated into media.visual_timeline and media.broll_reporting.
"""
import os

from media.broll_query import build_search_queries
from media.broll_constants import (
    METADATA_RELEVANCE_METHOD, VISUAL_SCORE_METHOD,
    VISUAL_ACCEPTANCE_THRESHOLD, PIXABAY_LICENSE_URL,
)
from media.visual_timeline import (
    _unique_sources, _safe_nonnegative_seconds, normalize_visual_timeline,
    analyze_visual_timeline, analyze_subtitle_timeline,
    analyze_visual_asset_diversity, analyze_visual_motion_diversity,
    analyze_visual_effect_coverage, build_visual_timeline_summary,
    _interval_coverage, build_narration_visual_alignment,
)
from media.broll_reporting import (
    build_broll_report, write_broll_report, format_broll_attribution,
    _visual_output_quality_summary, _build_visual_quality_summary,
    attach_output_validation,
)

def fetch_broll_reel(
    engine,
    keywords,
    duration_seconds,
    orientation,
    *,
    clip_seconds=4.0,
    max_clips=6,
    context="B-Roll",
    image_types=None,
    motion="slow_zoom_in",
    explicit_scenes=False,
):
    """統一 B-Roll 取得、例外處理與檔案驗證；無素材交由版型做動態備援。

    explicit_scenes is reserved for storyboard-authored scene alternatives (Mini Story).
    Reel keyword seeds keep the legacy taxonomy expansion by default.
    """
    try:
        duration = float(duration_seconds)
    except (TypeError, ValueError):
        print(f"[{context}] 無效的 B-Roll 目標長度：{duration_seconds!r}")
        return None
    search_queries = build_search_queries(
        keywords, max_queries=6, explicit_scenes=explicit_scenes,
    )
    if duration <= 0 or not search_queries:
        print(f"[{context}] 缺少有效搜尋詞或目標長度，使用版型動態背景。")
        return None
    print(f"[{context}] B-Roll 搜尋策略：{len(search_queries)} 組短查詢 -> {', '.join(search_queries)}")

    engine_call_failed = False
    try:
        engine_kwargs = {
            "orientation": orientation,
            "clip_seconds": clip_seconds,
            "max_clips": max_clips,
        }
        if explicit_scenes:
            engine_kwargs["explicit_scenes"] = True
        path = engine.fetch_pixabay_broll_reel(
            search_queries, duration, **engine_kwargs,
        )
    except Exception as error:
        engine_call_failed = True
        print(f"[{context}] B-Roll 影片搜尋／下載失敗，改試圖片素材：{type(error).__name__}")
        path = None

    # 正式 broll_engine 在同一個呼叫內已執行影片 -> 圖片 -> 原生動態補尾。
    # 若它正常回傳 None，代表圖片也未命中，應直接回到原生簡報；
    # 再查一次同一組圖片關鍵字只會重複 API／CLIP 工作並拖長整集時間。
    engine_completed_fallback_chain = (
        bool(getattr(engine, "IMAGE_FALLBACK_IN_REEL", False))
        and not engine_call_failed
    )
    # 本地優先模式（BROLL_LOCAL_ONLY=1）下，絕不經由政策層再對外補抓圖片：
    # 沒有內建圖片備援的引擎走這條 fallback 時無法保證只用本地庫，
    # 寧可回原生簡報，也不在渲染時對外搜尋（run 49093969374 的教訓）。
    local_only = False
    local_only_flag = getattr(engine, "broll_local_only_enabled", None)
    if callable(local_only_flag):
        try:
            local_only = bool(local_only_flag())
        except Exception:
            local_only = False
    if not path and not engine_completed_fallback_chain and not local_only and hasattr(engine, "fetch_pixabay_image_reel"):
        try:
            image_kwargs = {"orientation": orientation}
            if image_types or motion != "slow_zoom_in":
                image_kwargs.update(image_types=("photo",), motion=motion)
            if explicit_scenes:
                image_kwargs["explicit_scenes"] = True
            path = engine.fetch_pixabay_image_reel(
                search_queries, duration, **image_kwargs,
            )
            if path:
                print(f"[{context}] 動態影片未命中，改用通過 OpenCLIP 驗證的 Pixabay 真實照片並製作動態推鏡。")
        except Exception as error:
            print(f"[{context}] Pixabay 圖片備援失敗，保留原生動態背景：{type(error).__name__}")
            path = None
    if not path:
        return None
    if not os.path.isfile(path) or os.path.getsize(path) <= 0:
        print(f"[{context}] B-Roll 回傳路徑不存在或為空檔，拒絕使用：{path}")
        return None
    return path

__all__ = [
    "fetch_broll_reel", "METADATA_RELEVANCE_METHOD", "VISUAL_SCORE_METHOD",
    "VISUAL_ACCEPTANCE_THRESHOLD", "PIXABAY_LICENSE_URL",
    "build_broll_report", "write_broll_report", "format_broll_attribution",
    "attach_output_validation",
]
