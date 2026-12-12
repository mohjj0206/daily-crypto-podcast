"""Regression guards for the shared Revideo scene's frame geometry."""
import unittest
from pathlib import Path


class RevideoSceneGeometryContractTests(unittest.TestCase):
    def test_title_text_box_is_centered_inside_frame(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("x={0}", source)
        self.assertIn("so its left edge is -820", source)
        self.assertNotIn("x={-820}", source)
        # 人工素材場景的標題改由疊層計畫排進文字欄，不再用寫死的位移硬擠。
        self.assertNotIn("manualTextX", source)

    def test_overlay_scenes_draw_the_python_layout_plan(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("scene.overlay", source)
        self.assertIn("overlay.texts", source)
        self.assertIn("overlay.rects", source)
        self.assertIn("overlay.masks", source)
        self.assertIn("overlay.mediaFrame", source)
        self.assertIn("overlay.manualPanel", source)
        # 鏡頭推移必須被裁切在媒體框內，不能漂到文字欄上。
        self.assertIn("clip={true}", source)
        # 舊版把所有重點擠成一段、且不依版型配置的說明文字框已移除。
        self.assertNotIn("mediaCaptionRef", source)

    def test_text_nodes_never_use_pixel_line_height_or_dark_stroke(self):
        import re
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        # Revideo 把數字 lineHeight 當成像素：1.3 會讓每一行疊在同一個位置。
        self.assertIsNone(re.search(r"lineHeight=\{\s*[0-9.]+\s*\}", source))
        self.assertIn("lineHeight={'130%'}", source)
        self.assertIn("* 100)}%`}", source)
        # 描邊畫在填色之上，深色粗描邊會吃掉筆畫，讓白字變得又細又暗。
        self.assertNotIn("stroke={'rgba(0,0,0,0.92)'}", source)
        self.assertIsNone(re.search(r"<Txt[^>]*\bstroke=", source, re.S))

    def test_chart_axis_dates_are_shortened_and_readable(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("const chartAxisLabel", source)
        self.assertIn("chartAxisLabel(point.label", source)
        self.assertIn("fontSize={26}", source)

    def test_cards_use_high_contrast_and_length_aware_font_sizing(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        # 內文字體下限 42px：卡片標題與內文固定 42px，放不下時減少內文行數，
        # 不再縮小字級。
        self.assertIn("const fittedFontSize = 42", source)
        self.assertIn("const detailFontSize = 42", source)
        self.assertIn("let detailMaxLines = 2", source)
        self.assertIn("if (detailMaxLines > 1) detailMaxLines -= 1", source)
        self.assertNotIn("detailFontSize -= 1", source)
        self.assertNotIn("fittedFontSize -= 1", source)
        self.assertIn("fittedHeading = wrapForBox", source)
        self.assertIn("fittedDetail = safeDetail", source)
        self.assertIn("clean(heading, 52)", source)
        self.assertIn("clean(detail, 120)", source)
        # H4（2026-12-12）：卡片底板由 #050c17 提亮為 #162c48（rgba 22,44,72），
        # 仍是深色底板配純白字（高對比不變），避免原生幕平均亮度被壓到 28.8。
        self.assertIn("fill={'rgba(22,44,72,0.97)'}", source)
        self.assertIn("fill={'#ffffff'}", source)
        # 高對比來自深色底板與純白字，不再依賴會蓋住筆畫的黑色描邊。
        self.assertNotIn("stroke={'rgba(0,0,0,0.92)'}", source)

    def test_card_heading_and_detail_use_independent_measured_text_nodes(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("const headingRef = createRef<Txt>()", source)
        self.assertIn("const detailRef = detail ? createRef<Txt>() : null", source)
        self.assertIn("headingHeight =", source)
        self.assertIn("detailHeight =", source)
        self.assertIn("textWrap={false}", source)
        self.assertIn("detailTargetY.push(detailY)", source)
        self.assertIn("detailRefs[index]!().y(detailTargetY[index]", source)
        self.assertNotIn("const cardText =", source)



    def test_card_text_uses_shared_vertical_budget_and_centered_non_overlapping_group(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("const innerHeight = Math.max(100, h - 88)", source)
        self.assertIn("totalTextHeight <= innerHeight", source)
        self.assertIn("const groupTop = y - totalTextHeight / 2", source)
        self.assertIn("textGap = fittedDetail ? Math.max(20", source)
        self.assertIn("width={innerWidth}", source)
        self.assertNotIn("y + (fittedDetail ? -Math.min(88", source)
        self.assertNotIn("y + Math.min(92, h * 0.23)", source)

    def test_cjk_wrapping_uses_conservative_glyph_width_and_horizontal_padding(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("width - fontSize * 1.5", source)
        self.assertIn("fontSize * 1.04", source)

    def test_manual_media_supports_six_layout_geometries(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        for layout in ("left_wide", "right_wide", "full_background", "full_overlay"):
            self.assertIn("'" + layout + "'", source)
        self.assertIn("manualPanelWidth", source)
        self.assertIn("manualPanelHeight", source)
        self.assertIn("manualMediaTargetOpacity", source)
        self.assertIn("manualMediaMotion", source)
        self.assertIn("manualMotionOffsetX", source)
        self.assertIn("manualMotionOffsetY", source)
        # 素材框尺寸、各素材顯示時段與空檔補片狀態都由 Python 端傳入。
        self.assertIn("manualPanelSpec", source)
        self.assertIn("manualWindows", source)
        self.assertIn("manualGapFill", source)
        self.assertNotIn("manualTextWidth", source)

    def test_fullscreen_manual_media_is_background_under_slide_data(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        # 全螢幕人工素材改放在背景層（與非全螢幕同一位置加入），在
        # dimmer／scrim／標題／資訊卡之前：標題與數據卡必須同時看見，
        # 不再被不透明全幅影片蓋住。舊寫法是延後建立、置於所有簡報層之上。
        self.assertNotIn("if (hasManualMedia && isFullBleedManual)", source)
        self.assertNotIn("全螢幕人工素材延後建立", source)
        background_layer = source.index("if (isFullBleedManual) {")
        overlay_text = source.index("for (const item of overlay.texts || [])")
        card_layout = source.index("const cardRefs:")
        self.assertLess(background_layer, overlay_text)
        self.assertLess(background_layer, card_layout)
        self.assertIn("const manualMediaTargetOpacity = isFullBleedManual ? 1", source)

    def test_fullscreen_broll_media_is_background_under_slide_layers(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        # 全螢幕 B-roll 改放在背景層，與非全螢幕同一位置加入，在
        # dimmer／scrim／標題／數據卡之前；舊寫法最後加入 scene graph，
        # 不透明全幅影片整場蓋住標題／重點／進度條。
        self.assertNotIn("const isFullBleedBroll", source)
        self.assertNotIn("if (isFullBleedBroll)", source)
        self.assertNotIn("全螢幕 B-roll 最後加入 scene graph", source)
        self.assertIn(
            "} else if (scene.media && scene.mediaType === 'video') {", source
        )
        self.assertIn(
            "} else if (scene.media && scene.mediaType === 'image') {", source
        )
        background_media = source.index(
            "} else if (scene.media && scene.mediaType === 'video') {"
        )
        overlay_text = source.index("for (const item of overlay.texts || [])")
        slide_cards = source.index("const cardRefs:")
        self.assertLess(background_media, overlay_text)
        self.assertLess(background_media, slide_cards)

    def test_timeline_labels_stay_above_subtitle_band(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("x={x} y={130}", source)
        self.assertIn("height={180}", source)
        self.assertNotIn("x={x} y={199}", source)


if __name__ == "__main__":
    unittest.main()
