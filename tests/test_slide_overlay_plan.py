"""B-roll／人工素材文字疊層排版計畫的單元測試（純函式）。"""
import unittest

from media.slide_layout_telemetry import build_revideo_text_layout
from media.slide_overlay_plan import (
    _BROLL_SPECS,
    BEAT_FONTS,
    BODY_FONTS,
    BODY_LINE_HEIGHT,
    PAST_OPACITY,
    SAFE_BOTTOM,
    _cap_slide_numbers,
    build_overlay_plan,
    dedupe_points,
    fit_text,
    manual_media_size,
    text_width,
    wrap_text,
)

MANUAL_POSITIONS = ("right", "left", "right_wide", "left_wide", "full_background", "full_overlay")
POINTS = [
    "P2PK、P2TR：公鑰可直接在鏈上看見",
    "P2PKH、P2WPKH：通常花費時才揭露",
    "重複使用地址會增加長期暴露",
]
NARRATION = [
    {"text": "先看 P2PK 和 P2TR，這兩種輸出的公鑰可以直接在鏈上看見，所以風險類型不同。", "duration": 16.0},
    {"text": "P2PKH 和 P2WPKH 通常要等到花費的時候才會揭露公鑰，這代表曝光時間比較短。", "duration": 16.0},
    {"text": "如果重複使用地址，長期暴露的風險就會增加，這是使用者自己可以控制的成本。", "duration": 16.0},
]


def _bounds(item):
    return (
        item["x"] - item["width"] / 2.0, item["x"] + item["width"] / 2.0,
        item["y"] - item["height"] / 2.0, item["y"] + item["height"] / 2.0,
    )


def _visible_together(first, second):
    return first["visibleFrom"] < second["visibleTo"] and second["visibleFrom"] < first["visibleTo"]


class WrapTextTests(unittest.TestCase):
    def test_every_line_fits_the_box_and_no_text_is_lost(self):
        text = "Shor 演算法可能威脅 ECDSA／Schnorr 橢圓曲線簽章，需要足夠規模與容錯能力的量子電腦"
        for font_size in (28, 34, 36, 58):
            for width in (380, 660, 950):
                lines, truncated = wrap_text(text, width, font_size)
                self.assertFalse(truncated)
                self.assertEqual("".join(lines).replace(" ", ""), text.replace(" ", ""))
                for line in lines:
                    self.assertLessEqual(text_width(line, font_size), width)

    def test_latin_tokens_and_numbers_are_not_split(self):
        lines, _ = wrap_text("Phase A：160,000 區塊，約三年後才會限制 ECDSA 簽章", 300, 36)
        joined = "\n".join(lines)
        self.assertIn("160,000", joined)
        self.assertIn("ECDSA", joined)
        self.assertIn("Phase", joined)

    def test_lines_do_not_start_with_closing_punctuation_or_end_with_opening_bracket(self):
        text = "比特幣的回答，是讓網路參與者共同維護公開帳本。「稀缺」只是其中一個條件，不是保證。"
        for width in range(260, 700, 20):
            lines, _ = wrap_text(text, width, 34)
            for line in lines:
                self.assertNotIn(line[0], "，。、；：！？）」』")
                self.assertNotIn(line[-1], "「『（")

    def test_two_line_text_breaks_after_punctuation_instead_of_orphaning_a_character(self):
        lines, _ = wrap_text("P2PK、P2TR：公鑰可直接在鏈上看見", 662, 36)
        self.assertEqual(lines, ["P2PK、P2TR：", "公鑰可直接在鏈上看見"])
        balanced, _ = wrap_text("某位基金經理人願意承擔高波動，不代表一般家庭也應該照做", 674, 34)
        self.assertEqual(balanced, ["某位基金經理人願意承擔高波動，", "不代表一般家庭也應該照做"])
        for lines in (lines, balanced):
            self.assertGreaterEqual(min(len(line) for line in lines), 4)

    def test_truncation_only_happens_at_the_line_limit_and_is_marked(self):
        lines, truncated = wrap_text("很長的說明文字" * 20, 400, 30, max_lines=2)
        self.assertTrue(truncated)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[-1].endswith("…"))
        self.assertLessEqual(text_width(lines[-1], 30), 400)

    def test_fit_text_shrinks_before_it_truncates(self):
        title = "數位黃金與資產定位——比特幣的優勢，真的沒有代價嗎？"
        size, lines, truncated = fit_text(title, 1200, (58, 52, 46, 40), 1)
        self.assertFalse(truncated)
        self.assertEqual(lines, [title])
        self.assertEqual(size, 40)
        size, lines, truncated = fit_text(title, 1200, (58, 52), 1)
        self.assertTrue(truncated)
        self.assertEqual(size, 52)
        self.assertTrue(lines[0].endswith("…"))

    def test_points_duplicating_the_title_or_each_other_are_dropped(self):
        rows = dedupe_points(
            ["比特幣的技術原理", "", "雜湊是單向摘要", "雜湊是單向摘要。", "挖礦提供經濟成本"], "比特幣的技術原理",
        )
        self.assertEqual([row["text"] for row in rows], ["雜湊是單向摘要", "挖礦提供經濟成本"])
        self.assertEqual([row["source_index"] for row in rows], [2, 4])


class OverlayPlanGeometryTests(unittest.TestCase):
    def _assert_plan_is_clean(self, plan, label):
        self.assertEqual(plan["findings"], [], label)
        texts = plan["texts"]
        for item in texts:
            left, right, top, bottom = _bounds(item)
            self.assertGreaterEqual(left, -960, label)
            self.assertLessEqual(right, 960, label)
            self.assertGreaterEqual(top, -540, label)
            self.assertLessEqual(bottom, SAFE_BOTTOM, label)
            self.assertGreaterEqual(item["fontSize"], 28, label)
            for line in item["text"].split("\n"):
                self.assertLessEqual(text_width(line, item["fontSize"]), item["width"] + 0.5, label)
            self.assertAlmostEqual(
                item["height"], item["lineCount"] * item["fontSize"] * item["lineHeight"], places=1, msg=label,
            )
        for index, first in enumerate(texts):
            for second in texts[index + 1:]:
                if not _visible_together(first, second):
                    continue
                a, b = _bounds(first), _bounds(second)
                separated = a[1] <= b[0] or b[1] <= a[0] or a[3] <= b[2] or b[3] <= a[2]
                self.assertTrue(separated, label + ": " + first["id"] + " 與 " + second["id"] + " 重疊")

    def test_every_broll_composition_keeps_text_inside_its_area_and_off_the_media(self):
        for composition, spec in _BROLL_SPECS.items():
            for points in (POINTS, POINTS[:1], POINTS + ["第四個重點：量子遷移需要時間"]):
                plan = build_overlay_plan(
                    title="公鑰是否曝光，決定風險類型", points=points, duration=48.0,
                    media_role="broll", composition=composition, narration_segments=NARRATION,
                    overlay_mode="points",
                )
                label = composition + "/" + str(len(points))
                self.assertEqual(plan["mode"], "points", label)
                self._assert_plan_is_clean(plan, label)
                frame = plan["mediaFrame"]
                self.assertEqual(
                    (frame["x"], frame["y"], frame["width"], frame["height"]), spec["media"], label,
                )
                body = [item for item in plan["texts"] if item["kind"] != "title"]
                self.assertEqual(len(body), len(points), label)
                left, right, top, bottom = spec["area"]
                for item in body:
                    bounds = _bounds(item)
                    self.assertGreaterEqual(bounds[0], left, label)
                    self.assertLessEqual(bounds[1], right, label)
                    self.assertGreaterEqual(bounds[2], top - 0.5, label)
                    self.assertLessEqual(bounds[3], bottom + 0.5, label)
                    if frame["framed"]:
                        media_left = frame["x"] - frame["width"] / 2.0
                        media_right = frame["x"] + frame["width"] / 2.0
                        self.assertTrue(bounds[1] <= media_left or bounds[0] >= media_right, label)

    def test_framed_media_stays_inside_the_visible_safe_area(self):
        for composition in ("split_left", "split_right"):
            frame = build_overlay_plan(body="說明", media_role="broll", composition=composition)["mediaFrame"]
            self.assertTrue(frame["framed"])
            self.assertLessEqual(frame["y"] + frame["height"] / 2.0, SAFE_BOTTOM)
            self.assertGreaterEqual(frame["y"] - frame["height"] / 2.0, -240)
            self.assertLessEqual(abs(frame["x"]) + frame["width"] / 2.0, 960)

    def test_text_over_footage_always_sits_on_an_opaque_panel(self):
        for composition, spec in _BROLL_SPECS.items():
            plan = build_overlay_plan(
                title="標題", points=POINTS, duration=30.0, media_role="broll", composition=composition,
            )
            rect_ids = {rect["id"] for rect in plan["rects"]}
            mask_ids = {mask["id"] for mask in plan["masks"]}
            self.assertIn("title_panel", rect_ids)
            if spec["panel"]:
                self.assertIn("caption_panel", rect_ids)
                panel = next(rect for rect in plan["rects"] if rect["id"] == "caption_panel")
                for item in plan["texts"]:
                    if item["kind"] == "title":
                        continue
                    self.assertGreaterEqual(_bounds(item)[0], panel["x"] - panel["width"] / 2.0)
                    self.assertLessEqual(_bounds(item)[1], panel["x"] + panel["width"] / 2.0)
                    self.assertGreaterEqual(_bounds(item)[2], panel["y"] - panel["height"] / 2.0)
                    self.assertLessEqual(_bounds(item)[3], panel["y"] + panel["height"] / 2.0)
            else:
                self.assertIn("band_mask", mask_ids)

    def test_manual_layouts_balance_media_panel_and_text_column(self):
        for position in MANUAL_POSITIONS:
            plan = build_overlay_plan(
                title="長期投資與風險防禦——在波動、託管與量子遷移中保持紀律", points=POINTS,
                duration=48.0, media_role="book_manual", manual_position=position,
                narration_segments=NARRATION,
            )
            self._assert_plan_is_clean(plan, position)
            panel = plan["manualPanel"]
            self.assertIsNone(plan["mediaFrame"])
            self.assertEqual(manual_media_size(position), (panel["mediaWidth"], panel["mediaHeight"]))
            self.assertLessEqual(panel["y"] + panel["height"] / 2.0, SAFE_BOTTOM if panel["framed"] else 540)
            if not panel["framed"]:
                self.assertEqual((panel["width"], panel["height"]), (1920, 1080))
                continue
            panel_left = panel["x"] - panel["width"] / 2.0
            panel_right = panel["x"] + panel["width"] / 2.0
            self.assertGreaterEqual(panel_left, -960)
            self.assertLessEqual(panel_right, 960)
            column = next(rect for rect in plan["rects"] if rect["id"] == "text_panel")
            # 文字欄與素材框等高、上下對齊，且彼此不重疊。
            self.assertEqual(column["height"], panel["height"])
            self.assertEqual(column["y"], panel["y"])
            column_left = column["x"] - column["width"] / 2.0
            column_right = column["x"] + column["width"] / 2.0
            self.assertTrue(column_right <= panel_left or column_left >= panel_right)
            for item in plan["texts"]:
                bounds = _bounds(item)
                self.assertGreaterEqual(bounds[0], column_left, position)
                self.assertLessEqual(bounds[1], column_right, position)
                self.assertTrue(bounds[1] <= panel_left or bounds[0] >= panel_right, position)

    def test_wide_manual_media_uses_a_wider_panel_than_the_standard_one(self):
        self.assertEqual(manual_media_size("right"), (700, 600))
        self.assertEqual(manual_media_size("left_wide"), (940, 600))
        self.assertEqual(manual_media_size("full_background"), (1920, 1080))
        self.assertEqual(build_overlay_plan(media_role="book_manual", manual_position="full_overlay")["manualPanel"]["opacity"], 0.34)

    def test_non_overlay_roles_have_no_plan(self):
        for role in ("native", "chart", "notebooklm"):
            self.assertIsNone(build_overlay_plan(title="標題", media_role=role))


class OverlayPlanTimingTests(unittest.TestCase):
    def test_points_light_up_when_the_narration_reaches_them(self):
        plan = build_overlay_plan(
            title="公鑰是否曝光，決定風險類型", points=POINTS, duration=48.0, media_role="broll",
            composition="split_left", narration_segments=NARRATION, reveal_seconds=[1.0, 2.0, 3.0],
        )
        self.assertEqual(plan["timingSource"], "narration_aligned")
        self.assertEqual(plan["matchedPoints"], [True, True, True])
        points = [item for item in plan["texts"] if item["kind"] == "point"]
        bright = [next(time for time, value in item["keys"] if value == 1.0) for item in points]
        # 三段口播各 16 秒：每個重點在對應段落開始時被點亮（提前不超過半秒），
        # 而不是沿用與口播無關的 reveal 時間或照比例平均分配。
        self.assertTrue(0.0 <= bright[0] < 15.5, bright)
        self.assertTrue(15.5 <= bright[1] < 31.5, bright)
        self.assertTrue(31.5 <= bright[2] < 48.0, bright)
        # F5 真逐點出現：尚未講到的重點完全隱藏（不透明度 0），講到時才點亮；
        # 講完的重點退為次要亮度。舊版以 0.55 預告全部重點，畫面上一開始
        # 就看得到所有重點，只剩金框在移動。
        self.assertEqual(points[1]["keys"][0], [0.0, 0.0])
        self.assertEqual(points[0]["keys"][-1][1], PAST_OPACITY)
        self.assertEqual(points[-1]["keys"][-1][1], 1.0)
        for item in points:
            times = [time for time, _ in item["keys"]]
            self.assertEqual(times, sorted(times))
            self.assertLessEqual(times[-1], 48.0)

    def test_reveal_timestamps_are_used_when_narration_is_unavailable(self):
        plan = build_overlay_plan(
            title="標題", points=POINTS, duration=30.0, media_role="broll", reveal_seconds=[4.0, 12.0, 21.0],
        )
        self.assertEqual(plan["timingSource"], "reveal_timestamps")
        bright = [
            next(time for time, value in item["keys"] if value == 1.0)
            for item in plan["texts"] if item["kind"] == "point"
        ]
        self.assertEqual(bright, [4.0, 12.0, 21.0])
        fallback = build_overlay_plan(title="標題", points=POINTS, duration=30.0, media_role="broll")
        self.assertEqual(fallback["timingSource"], "proportional")

    def test_long_scenes_switch_to_rolling_narration_beats(self):
        long_narration = [
            {"text": "比特幣供給上限是協議規則，市場普遍把它視為稀缺性的核心。", "duration": 30.0},
            {"text": "稀缺只是價值形成的其中一個條件，不是價值保證。", "duration": 30.0},
            {"text": "託管風險代表使用者必須自己保管私鑰，否則資產控制權在平台手上。", "duration": 30.0},
            {"text": "監管差異會導致不同市場的流動性成本不同。", "duration": 30.0},
            {"text": "量子遷移的關鍵是公鑰是否已經曝光，這決定風險類型。", "duration": 30.0},
            {"text": "長期投資最重要的不是預測每一次回檔，而是控制部位風險。", "duration": 30.0},
        ]
        for kwargs in (
            {"media_role": "broll", "composition": "split_right"},
            {"media_role": "broll", "composition": "top_band"},
            {"media_role": "book_manual", "manual_position": "left_wide"},
        ):
            plan = build_overlay_plan(
                title="數位黃金與資產定位", points=["貨幣購買力", "供給上限", "風險"],
                duration=180.0, narration_segments=long_narration, **kwargs,
            )
            self.assertEqual(plan["mode"], "beats", kwargs)
            self.assertEqual(plan["timingSource"], "narration_beats", kwargs)
            self.assertGreaterEqual(plan["pageCount"], 2, kwargs)
            self.assertEqual(plan["findings"], [], kwargs)
            beats = [item for item in plan["texts"] if item["kind"] == "beat"]
            self.assertGreaterEqual(len(beats), 4, kwargs)
            spoken = "".join(row["text"] for row in long_narration)
            for beat in beats:
                # 畫面文字是口播原文的摘錄，不是改寫。
                self.assertIn(beat["raw"].rstrip("…"), spoken, kwargs)
                self.assertEqual(beat["keys"][0][1], 1.0, kwargs)
            starts = [beat["keys"][0][0] for beat in beats]
            self.assertEqual(starts, sorted(starts), kwargs)
            # 換頁：前一頁的文字在下一頁第一句出現前完全淡出。
            first_page_end = max(beat["visibleTo"] for beat in beats if beat["keys"][-1][1] == 0.0)
            self.assertLessEqual(first_page_end, 180.0, kwargs)
            audit = build_revideo_text_layout({
                "title": "數位黃金與資產定位", "mediaRole": kwargs["media_role"], "duration": 180.0,
                "overlay": plan,
            }, 1)
            self.assertEqual(audit["overlap_count"], 0, kwargs)
            self.assertEqual(audit["low_contrast_count"], 0, kwargs)

    def test_short_scenes_keep_authored_points_and_can_force_either_mode(self):
        short = build_overlay_plan(
            title="標題", points=POINTS, duration=48.0, media_role="broll", narration_segments=NARRATION,
        )
        self.assertEqual(short["mode"], "points")
        forced = build_overlay_plan(
            title="標題", points=POINTS, duration=48.0, media_role="broll", narration_segments=NARRATION,
            overlay_mode="beats",
        )
        self.assertEqual(forced["mode"], "beats")
        no_points = build_overlay_plan(
            title="標題", points=[], duration=48.0, media_role="broll", narration_segments=NARRATION,
        )
        self.assertEqual(no_points["mode"], "beats")

    def test_body_text_is_used_when_there_are_no_points_and_very_short_scenes_stay_valid(self):
        plan = build_overlay_plan(
            title="Revideo 自動化渲染驗證", body="這是實際中文說明文字，用來驗證字體大小、深色底板、文字範圍與版面不重疊。",
            duration=2.0, media_role="broll", composition="split_right", reveal_seconds=[0.2, 0.8, 1.4],
        )
        self.assertEqual(plan["mode"], "points")
        captions = [item for item in plan["texts"] if item["role"] == "media_caption"]
        self.assertEqual(len(captions), 1)
        self.assertGreater(captions[0]["lineCount"], 1)
        self.assertEqual(plan["findings"], [])
        for item in plan["texts"]:
            for time, _ in item["keys"]:
                self.assertLessEqual(time, 2.0)
        title_only = build_overlay_plan(title="只有標題", duration=8.0, media_role="broll")
        self.assertEqual(title_only["mode"], "title_only")
        self.assertEqual([item["kind"] for item in title_only["texts"]], ["title"])

    def test_line_height_is_a_ratio_so_the_renderer_can_emit_a_percentage(self):
        plan = build_overlay_plan(title="標題", points=POINTS, duration=20.0, media_role="broll")
        for item in plan["texts"]:
            self.assertTrue(1.2 <= item["lineHeight"] <= 1.5)
        self.assertEqual(BODY_LINE_HEIGHT, 1.38)


class SlideDensityAndFontFloorTests(unittest.TestCase):
    """一張投影片最多 3 個數字、內文下限 42px：套用到 Mini Story 疊層路徑。"""

    def test_body_fonts_floor_at_42px(self):
        # 內文不再往下縮字級：fit 函式在 42px 截斷文案，而不是縮小字。
        self.assertEqual(BODY_FONTS, (42,))
        self.assertEqual(BEAT_FONTS, (42,))

    def test_cap_slide_numbers_keeps_first_three_and_drops_whole_rows(self):
        points = [
            {"text": "MVRV 高於 3.0 偏熱"},
            {"text": "2017 年高點約 5.5"},
            {"text": "2021 年高點約 3.2"},
            {"text": "低於 1.0 偏冷"},
        ]
        beats = [
            {"text": "冷區在 1.0 以下", "at": 1.0, "score": 1.0},
            {"text": "溫度計只是參考", "at": 5.0, "score": 1.0},
        ]
        kept_points, kept_beats = _cap_slide_numbers("MVRV 溫度計", points, beats)
        # 第一列帶 3.0（1 個），第二列帶 2017、5.5（共 3 個）保留；
        # 第三列的 2021、3.2 會推到 5 個，整列捨去；第四列的 1.0 也超過。
        self.assertEqual(
            [row["text"] for row in kept_points],
            ["MVRV 高於 3.0 偏熱", "2017 年高點約 5.5"],
        )
        # beats 依序接在後面：帶 1.0 的節拍會推到 4 個而捨去，無數字的保留。
        self.assertEqual(
            [beat["text"] for beat in kept_beats], ["溫度計只是參考"]
        )

    def test_cap_slide_numbers_keeps_rows_without_new_numbers(self):
        points = [
            {"text": "MVRV 高於 3.0 偏熱"},
            {"text": "溫度計只是參考不是水晶球"},
            {"text": "低於 1.0 偏冷"},
        ]
        kept_points, _ = _cap_slide_numbers("MVRV 溫度計", points, [])
        # 第一列帶 3.0（1 個數字），第二列無數字保留，第三列帶 1.0（第 2 個）。
        self.assertEqual(len(kept_points), 3)

    def test_overlay_plan_caps_numbers_and_uses_42px_body(self):
        import re

        number = re.compile(r"\$?\d[\d,]*(?:\.\d+)?%?")
        points = [
            "2013 年高點 MVRV 約 5.4",
            "2017 年高點約 5.5",
            "2021 年高點約 3.2",
            "2024 年高點約 2.8",
        ]
        plan = build_overlay_plan(
            title="MVRV 冷熱區間", points=points, duration=48.0,
            media_role="broll",
        )
        seen = set()
        for item in plan["texts"]:
            for line in item.get("lines") or [item.get("text", "")]:
                for match in number.findall(str(line)):
                    seen.add(match.strip("$").replace(",", ""))
            if item["kind"] in ("point", "beat"):
                self.assertEqual(item["fontSize"], 42)
        self.assertLessEqual(len(seen), 3)


if __name__ == "__main__":
    unittest.main()
