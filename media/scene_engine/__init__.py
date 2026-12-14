"""scene_engine：Daily 重構的場景判斷＋語意數字＋圖表＋素材匹配。

compose.py / renderer.py / verify.py 由 coordinator 負責，不在此匯出。
"""
from .library import Library, LibraryItem, Match, attribution_lines, load_library, match
from .numbers import SemanticNumber, extract_numbers, primary_numbers
from .planner import plan_episode, plan_scenes

try:
    from .charts import render_bignum, render_chart, render_chart_frames
except ImportError:  # PIL 不可用時純邏輯模組仍可使用
    render_bignum = render_chart = render_chart_frames = None  # type: ignore

__all__ = [
    "Library", "LibraryItem", "Match", "attribution_lines", "load_library",
    "match", "SemanticNumber", "extract_numbers", "primary_numbers",
    "plan_episode", "plan_scenes",
    "render_bignum", "render_chart", "render_chart_frames",
]
