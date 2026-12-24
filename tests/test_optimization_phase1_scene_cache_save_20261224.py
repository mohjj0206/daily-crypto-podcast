"""第一階段第4步後半：scene clip 跨 run 保存（2026-12-24 早上審計）。

保存前補齊 cache key 欄位：compose/v2_overlay 實際讀的 scene 欄位
（text_safe_side/chapter/title_zh/series/_base_has_content）漏進 key
時，跨 run 會誤重用舊 overlay 文字。render.yml 必須 restore+save
scene_engine_work/scene*.mp4(+.hash)，且 save 在 always() 下執行，
render 中途失敗也保存已完成幕。
"""
import os

from media.scene_engine.compose import scene_clip_cache_key

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _scene(**over):
    scene = {
        "scene_type": "chart",
        "duration_sec": 8.0,
        "text_spec": {"title": "恐懼指數只剩10"},
        "chart_spec": {"series": [{"label": "恐懼指數", "value": 10}]},
        "slide_title": "恐懼指數只剩10",
        "text": "恐懼指數只剩10，市場極度恐懼",
        "numbers": [10],
        "overlay_techniques": ["v2_editorial_callout"],
        "text_safe_side": "left",
        "chapter": "盤面",
        "title_zh": "恐懼指數只剩10",
        "series": [{"label": "恐懼指數", "value": 10}],
        "_base_has_content": True,
    }
    scene.update(over)
    return scene


def test_key_changes_with_overlay_text_fields():
    base, cacheable, _ = scene_clip_cache_key(
        _scene(), None, prog_fingerprint="prog")
    assert cacheable
    for field, value in (
        ("text_safe_side", "right"),
        ("chapter", "資金流"),
        ("title_zh", "另一幕標題"),
        ("series", [{"label": "恐懼指數", "value": 12}]),
        ("_base_has_content", False),
    ):
        key, _, _ = scene_clip_cache_key(
            _scene(**{field: value}), None, prog_fingerprint="prog")
        assert key != base, f"{field} 改變必須換 key，否則跨 run 誤重用"


def test_render_workflow_restores_and_saves_scene_clips():
    yml = open(os.path.join(
        ROOT, ".github/workflows/render.yml"), encoding="utf-8").read()
    assert "actions/cache/restore@v4" in yml
    assert "actions/cache/save@v4" in yml
    assert yml.count("scene_engine_work/scene*.mp4") >= 2
    assert yml.count("scene_engine_work/scene*.mp4.hash") >= 2
    assert "scene-clips-v1-${{ runner.os }}-" in yml
    # restore 必須在 render 之前、save 必須 always（失敗也保存已完成幕）
    assert yml.index("Restore scene clip cache") < yml.index(
        "Run render and upload script")
    save_at = yml.index("Save scene clip cache")
    assert "always()" in yml[save_at:save_at + 600]
