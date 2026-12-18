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
        # 42px 下限：軸標籤不再是 26px（Daily 驗收 item 6）。
        self.assertIn("fontSize={MIN_BODY_FONT_PX}", source)
        self.assertNotIn("fontSize={26}", source)

    def test_cards_use_42px_floor_not_length_shrinking(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        # 42px 下限（Daily 驗收 item 6）：舊的「字越長字越小」擬合已移除，
        # 卡片標題與內文固定 42px，超長文案拋錯而非縮小。
        self.assertIn("MIN_BODY_FONT_PX = 42", source)
        self.assertIn("const fittedFontSize = MIN_BODY_FONT_PX", source)
        self.assertIn("const detailFontSize = MIN_BODY_FONT_PX", source)
        self.assertNotIn("safeHeading.length > 42 ? 26", source)
        self.assertNotIn("detailFontSize > 26", source)
        self.assertIn("fittedHeading = wrapForBox", source)
        self.assertIn("fittedDetail = safeDetail", source)
        # clean() 的 1000 只是防呆上限，不是內容預算（舊版 52／120 會無聲截斷）；
        # 真正的上限是 42px 行數預算，超長文案拋錯。
        self.assertIn("clean(heading, 1000)", source)
        self.assertIn("clean(detail, 1000)", source)
        self.assertNotIn("clean(heading, 52)", source)
        self.assertNotIn("clean(detail, 120)", source)
        # 卡片底色：非亮底場景仍用深色卡 rgba(5,12,23,0.97)；亮底場景
        # （第五輪亮度修復）改用 #3a4f6e，由 scene.brightCard 三元選擇，
        # 因此這裡只斷言深色填色值仍存在，不鎖死 fill={...} 字面形式。
        self.assertIn("rgba(5,12,23,0.97)", source)
        self.assertIn("fill={scene.brightCard ? '#3a4f6e' : 'rgba(5,12,23,0.97)'}", source)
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

    def test_fullscreen_manual_media_is_opaque_foreground_over_slide_data(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        # Full-screen media is deliberately added after all slide elements so it
        # cannot be covered by overlay text, cards, chart panels, or backgrounds.
        late_layer = source.index("if (hasManualMedia && isFullBleedManual)")
        overlay_text = source.index("for (const item of overlay.texts || [])")
        card_layout = source.index("const cardRefs:")
        self.assertGreater(late_layer, overlay_text)
        self.assertGreater(late_layer, card_layout)
        self.assertIn("const manualMediaTargetOpacity = isFullBleedManual ? 1", source)
        self.assertIn("if (!isFullBleedManual)", source)
        self.assertIn("全螢幕人工素材延後建立", source)

    def test_fullscreen_broll_media_is_added_before_slide_layers(self):
        # 2026-12-13 reversal: full-bleed B-roll renders FIRST and slide
        # text/cards layer on top. The old late-add covered the whole
        # slide (slides 2/14 never appeared, only B-roll showed).
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("const isFullBleedBroll", source)
        self.assertIn("(overlay.composition || scene.mediaComposition) === 'full_bleed'", source)
        self.assertIn("else if (scene.media && scene.mediaType === 'video')", source)
        self.assertIn("else if (scene.media && scene.mediaType === 'image')", source)
        self.assertNotIn("if (isFullBleedBroll)", source)
        media_video = source.index(
            "else if (scene.media && scene.mediaType === 'video')")
        overlay_text = source.index("for (const item of overlay.texts || [])")
        slide_cards = source.index("const cardRefs:")
        self.assertLess(media_video, overlay_text)
        self.assertLess(media_video, slide_cards)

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
