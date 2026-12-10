"""Regression guards for the shared Revideo scene's frame geometry."""
import unittest
from pathlib import Path


class RevideoSceneGeometryContractTests(unittest.TestCase):
    def test_title_text_box_is_centered_inside_frame(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("x={isManualMedia ? manualTextX : 0}", source)
        self.assertIn("so its left edge is -820", source)
        self.assertNotIn("x={-820}", source)

    def test_chart_axis_dates_are_shortened_and_readable(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("const chartAxisLabel", source)
        self.assertIn("chartAxisLabel(point.label", source)
        self.assertIn("fontSize={20}", source)

    def test_cards_use_high_contrast_and_length_aware_font_sizing(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("const fittedFontSize", source)
        self.assertIn("const fittedHeading = wrapForBox", source)
        self.assertIn("const fittedDetail = safeDetail", source)
        self.assertIn("clean(heading, 52)", source)
        self.assertIn("clean(detail, 120)", source)
        self.assertIn("fill={'rgba(5,12,23,0.97)'}", source)
        self.assertIn("fill={'#ffffff'}", source)
        self.assertIn("stroke={'rgba(0,0,0,0.92)'}", source)

    def test_card_heading_and_detail_use_independent_measured_text_nodes(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("const headingRef = createRef<Txt>()", source)
        self.assertIn("const detailRef = detail ? createRef<Txt>() : null", source)
        self.assertIn("const headingHeight =", source)
        self.assertIn("const detailHeight =", source)
        self.assertIn("textWrap={false}", source)
        self.assertIn("detailTargetY.push(detailY)", source)
        self.assertIn("detailRefs[index]!().y(detailTargetY[index]", source)
        self.assertNotIn("const cardText =", source)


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
        self.assertIn("manualTextWidth", source)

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
