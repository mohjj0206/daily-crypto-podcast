"""Geometric model of the Shorts safe-area fit gate (B-R2).

No browser can launch in this sandbox (Chromium is blocked by Hatch policy),
so the real Shorts render cannot run here. This test models the panel box in
design px (720x1280, scaled 1.5x to the 1080x1920 viewport) with the REAL
B-run inputs -- headline/beats built by the repo's own functions from the
2026-12-13 Muse cache values -- and the REAL wrap function, and proves:

* pre-fix: the panel MUST overflow. The point cards are absolutely
  positioned and stacked inside the .points box; an inactive card's
  translateY(24px) hangs its bottom below the box and into the panel's
  scrollHeight. The panel height is auto, so clientHeight always equals
  content height -- no amount of font shrinking or copy truncation can
  remove that overflow. That is why baselines A and B failed with the
  identical numbers (scrollHeight 284 > clientHeight 276, fitMarginPx -8).
* post-fix: the panel CANNOT overflow. With no translate and zero margin,
  no descendant extends beyond the content box, so scrollHeight equals
  clientHeight exactly, independent of font metrics.

The observed A/B overflow was 8px; the model predicts the same direction
(about 13px at a 1.4 line height). The exact pixel count depends on
Chromium's font metrics and transform-origin rounding, which cannot be
measured without a browser. The post-fix result (margin 0) is exact by
construction, not by measurement.
"""
import inspect
import unittest

from media import short_renderer
from media.short_strategy import build_short_beats
from media.shorts_layout import wrap_short_display_lines
from script_writer import clean_slide_title

# B 輪真值（2026-12-13 Muse 快取 cache_last_script.json）：
# slide_news_details[0].slide_title；slide_news[0]；CTA 為程式內固定字串。
B_HEADLINE = clean_slide_title("比特幣ETF終結六週流出")[:22]
B_SUMMARY = (
    "利多：上週淨流入5.709億美元，週一到週三連三天流入，富達FBTC單週吸金6.061億美元。"
    "；風險：週四週五回吐2.383億美元；累計淨流入跌破500億美元，淨資產為2024年9月以來最低。"
)
B_CTA = "想看完整推演，請觀看今天的正片"
B_DURATION = 29.688

# 面板幾何（設計 px，720x1280；viewport 1080x1920 為 1.5 倍縮放）。
PANEL_PADDING = 8          # micro-fit 最終 padding
POINTS_MARGIN_TOP = 10     # .points margin-top
POINTS_MIN_HEIGHT = 180    # micro-fit 最終 min-height
SYMBOL_FONT_PX = 24        # compact pass 最終 symbol 字體
COPY_FONT_PX = 28          # 自適應下限，B 輪三點皆 28px
COPY_LINE_HEIGHT = 1.10    # micro-fit 最終 line-height
COPY_PADDING_Y = 8         # micro-fit 最終 padding 上下合計 4+4


def _b_run_beats():
    return build_short_beats(
        B_HEADLINE, B_SUMMARY, B_SUMMARY, B_CTA,
        total_duration=B_DURATION, cta_seconds=10.0,
    )


def _card_bottom(*, translated, li_margin):
    """重點卡 margin box 的底部（相對於 .points 框頂），設計 px。

    卡片絕對定位、inset:0 疊在框內：上下 margin 會吃掉卡高（框高 − 2m），
    再以卡中心為原點 scale(.97)，舊版另有 translateY(24px) 下移，
    最後底 margin 算進 margin box。
    """
    height = POINTS_MIN_HEIGHT - 2 * li_margin
    bottom = POINTS_MIN_HEIGHT / 2 + height / 2 * 0.97
    if translated:
        bottom += 24
    return bottom + li_margin


def _panel_geometry(line_height_factor, *, translated, li_margin):
    """回傳 (clientHeight, scrollHeight)，單位設計 px。"""
    symbol_lines = wrap_short_display_lines(B_HEADLINE, 8, max_lines=2)
    symbol_height = len(symbol_lines) * SYMBOL_FONT_PX * line_height_factor
    points_top = PANEL_PADDING + symbol_height + POINTS_MARGIN_TOP
    client_height = points_top + POINTS_MIN_HEIGHT + PANEL_PADDING
    scroll_height = max(
        client_height,
        points_top + _card_bottom(translated=translated, li_margin=li_margin),
    )
    return client_height, scroll_height


class ShortsLayoutFitModelTests(unittest.TestCase):
    def test_b_run_inputs_reproduce_three_beats(self):
        beats = _b_run_beats()
        self.assertEqual(len(beats), 3)
        for beat in beats:
            self.assertLessEqual(len(beat["text"]), 36)
        symbol_lines = wrap_short_display_lines(B_HEADLINE, 8, max_lines=2)
        self.assertEqual(len(symbol_lines), 2)
        max_beat_lines = max(
            len(wrap_short_display_lines(beat["text"], 11, max_lines=3))
            for beat in beats
        )
        self.assertEqual(max_beat_lines, 3)

    def test_copy_fits_inside_point_card(self):
        # 最長的重點卡 3 行文案，在 28px 下限＋1.10 行高下仍塞得進 180px 卡內。
        max_lines = max(
            len(wrap_short_display_lines(beat["text"], 11, max_lines=3))
            for beat in _b_run_beats()
        )
        copy_height = max_lines * COPY_FONT_PX * COPY_LINE_HEIGHT + COPY_PADDING_Y
        self.assertLessEqual(copy_height, POINTS_MIN_HEIGHT)

    def test_pre_fix_model_overflows_gate(self):
        # 舊版幾何（translateY + 5px margin）：在任何合理行高下都溢出，
        # 重現基準 A/B 的失敗機制。方向與實測一致（實測溢出 8px）。
        for factor in (1.3, 1.4, 1.5):
            client_height, scroll_height = _panel_geometry(
                factor, translated=True, li_margin=5
            )
            self.assertGreater(
                scroll_height,
                client_height + 1,
                f"line-height {factor}：舊版模型應溢出，"
                f"scrollHeight={scroll_height:.1f} clientHeight={client_height:.1f}",
            )

    def test_post_fix_model_fits_exactly(self):
        # 修復後幾何（無 translate、margin 0）：沒有任何後代伸出內容框，
        # scrollHeight 恆等於 clientHeight，與字體度量無關，fit gate 必過。
        # 同時把模型假設綁回原始碼：程式碼若改回舊值，本測試也要跟著失敗。
        source = inspect.getsource(short_renderer.render_short_video)
        self.assertIn('point.style.setProperty("margin", "0", "important")', source)
        self.assertNotIn('transform:translateY(24px) scale(.97)', source)
        for factor in (1.3, 1.4, 1.5):
            client_height, scroll_height = _panel_geometry(
                factor, translated=False, li_margin=0
            )
            self.assertEqual(
                scroll_height,
                client_height,
                f"line-height {factor}：修復後 scrollHeight 應等於 clientHeight，"
                f"scrollHeight={scroll_height:.1f} clientHeight={client_height:.1f}",
            )


if __name__ == "__main__":
    unittest.main()
