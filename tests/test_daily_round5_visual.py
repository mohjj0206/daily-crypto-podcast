"""第五輪視覺修復（run 49108840641 驗收項目 1／2／5／6／14）的回歸測試。

全部走真實呼叫路徑：真實快取劇本（cache_last_script.json）、真實 TTS
實測秒數（verify-run-49108840641 preview 的 daily_voice_delivery_audit.json，
51 段、641.64 秒）、真實 fill／split／synthesize／telemetry／visual_qa。
舊程式對照：把本輪改動 git stash 後，本檔的 condense／fill／metric／
split／hero-metric／visual_qa 測試必須失敗（見各測試 docstring 標註的
舊行為），unstash 後通過。
"""
import json
import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_PATH = os.path.join(REPO_ROOT, "cache_last_script.json")
AUDIT_PATH = os.path.join(
    os.path.expanduser("~"),
    "workspace/goals/goal/hidden_files/verify-run-49108840641/preview",
    "daily_voice_delivery_audit.json",
)


def _load_cache():
    with open(CACHE_PATH, encoding="utf-8") as handle:
        return json.load(handle)


def _load_audit_durations():
    with open(AUDIT_PATH, encoding="utf-8") as handle:
        audit = json.load(handle)
    return [float(segment["duration_seconds"]) for segment in audit["segments"]]


def _simulate_render_loop_layouts(slides):
    """照 media/main_renderer.py 渲染迴圈的順序，對每頁決定真正渲染的
    版型與 episode 分支（assign → 拆分版型 → 交替 → synthesize →
    resolve_episode_branch），不真的渲染。回傳每頁
    (index, title, plan_layout, render_layout, branch)。"""
    import presentation

    temporal_words = ("時間線", "歷程", "演進", "此前", "隨後", "之後", "同日", "階段")
    contrast_words = ("然而", "但是", "相反", "另一方面", "差異", "比較", "對比", "多空", "利多", "風險")
    prev_layout = None
    prev_render_layout = None
    prev_branch = None
    rows = []
    for index, slide in enumerate(slides):
        title = presentation.display_text(slide.get("title") or "")
        body = presentation.display_text(slide.get("body") or "")
        semantic = presentation.assign_daily_layout(
            {"title": title, "body": body, "chart": "", "role": ""}, index
        )
        layout = slide.get("layout") or semantic
        variant = str(slide.get("_split_visual_variant") or "").strip()
        if variant:
            layout = variant
        elif layout in {"impact_quote", "quote_impact", "quote", "hero", "summary"} \
                and semantic != "quote_impact":
            layout = semantic
        # 交替檢查比 plan 版型與上一頁「渲染版型」兩者（與
        # media/main_renderer.py 同步）：上一頁可能被
        # resolve_episode_branch 從 plan 版型換走，觀眾看到的是渲染版型；
        # 只比 plan 版型時，下一頁會與上一頁渲染版型重複。
        if layout == prev_layout or layout == prev_render_layout:
            layout = presentation.alternate_daily_layout(
                {"title": title, "body": body, "chart": ""}, layout
            )
        prev_layout = layout
        elements = presentation.synthesize_visual_elements(
            layout, title, body, slide.get("visual_elements") or {}
        )
        lines = [line.strip() for line in body.splitlines() if line.strip()]
        metrics = []
        if layout in {"metric_spotlight", "metric_cards"}:
            metrics = elements.get("cards") or (
                [{"label": elements.get("label"), "value": elements.get("value")}]
                if elements.get("label") and elements.get("value") else []
            )
        if layout == "news_highlight":
            lines = [
                str(elements.get("headline") or ""),
                str(elements.get("excerpt") or "")[:100],
                str(elements.get("takeaway") or ""),
            ]
            lines = [line for line in lines if line]
        elif layout in {"quote_impact", "impact_quote"}:
            lines = [
                str(item) for item in (elements.get("supporting_points") or [])
                if str(item).strip()
            ]
        context = title + " " + body
        has_temporal = any(word in context for word in temporal_words) or bool(
            re.search(r"(?:19|20)\d{2}年|\d{1,2}月\d{1,2}日", context)
        )
        has_contrast = any(word in context for word in contrast_words)
        flow = elements.get("steps") or elements.get("events") or []
        render_layout, render_branch = presentation.resolve_episode_branch(
            layout, prev_branch=prev_branch,
            has_chart_points=bool(elements.get("chart_points")),
            has_metrics=bool(metrics), has_flow_steps=len(flow) >= 2,
            has_temporal=has_temporal, has_contrast=has_contrast,
            line_count=len(lines),
        )
        rows.append((index + 1, title, layout, render_layout, render_branch))
        prev_branch = render_branch
        prev_render_layout = render_layout
    return rows


class CondenseHyloTest(unittest.TestCase):
    def test_hylo_sentence_no_lone_digit_truncation(self):
        """舊程式：condense 把「Hylo對同一個hyloSOL用了兩種匯率」切成
        「Hylo對同 1」（數字分支誤把「一個」正規化後的 1 當指標）。
        新程式：不截出孤數字，整句保留，V2 不斷字。"""
        from presentation import condense_slide_line

        condensed = condense_slide_line("Hylo對同一個hyloSOL用了兩種匯率")
        self.assertNotIn("Hylo對同 1", condensed, condensed)
        self.assertFalse(condensed.rstrip().endswith(" 1"), condensed)
        self.assertIn("hyloSOL", condensed, condensed)
        self.assertGreaterEqual(len(condensed), 10, condensed)

    def test_hylo_v2_sentence_intact(self):
        """「Hylo的V 2」斷字在 run 49108840641 是靠整段文字消失掩蓋的；
        新程式要把 V2 正確放回去：V2 完整、七月在句中。"""
        from presentation import condense_slide_line

        condensed = condense_slide_line("Hylo的V2協議今年七月就被審計公司警告過")
        self.assertIn("V2", condensed, condensed)
        self.assertNotIn("V 2", condensed, condensed)
        self.assertIn("審計公司警告過", condensed, condensed)

    def test_magnitude_number_still_preferred(self):
        from presentation import condense_slide_line

        condensed = condense_slide_line("美國比特幣現貨ETF上週淨流入5.709億美元")
        self.assertIn("5.709億美元", condensed, condensed)


class FillQuoteRealCacheTest(unittest.TestCase):
    def _filled(self):
        from presentation import fill_slide_bodies_from_narration

        cache = _load_cache()
        slides = [dict(item) for item in cache["visual_slides"]]
        return fill_slide_bodies_from_narration(slides, cache["full_script"])

    def test_slide11_body_restores_v2_sentence(self):
        """舊程式：slide 11 引言框只取 1 句開場白，V2 句從未被選中。
        新程式：內文含 V2 數據句，且不只一行（不再是單行引言空框）。"""
        filled = self._filled()
        body = filled[10].get("body") or ""
        self.assertIn("Hylo的V2協議今年7月就被審計公司警告過", body, body)
        self.assertGreaterEqual(len([line for line in body.splitlines() if line.strip()]), 2, body)

    def test_slide5_body_has_data_lines(self):
        """舊程式：slide 5 引言框是「拆開來看」類開場白單行。
        新程式：內文含帶日期／數字的數據句。"""
        filled = self._filled()
        body = filled[4].get("body") or ""
        self.assertTrue(
            any(token in body for token in ("4.181", "2.139", "1.771", "10月21日")),
            body,
        )

    def test_quote_bodies_do_not_duplicate_titles(self):
        filled = self._filled()
        for slide in filled:
            body = (slide.get("body") or "").strip()
            title = (slide.get("title") or "").strip()
            if body and slide.get("layout_type") in ("quote_impact", "impact_quote"):
                self.assertNotEqual(body, title, slide)


class MetricNoBareDigitTest(unittest.TestCase):
    def test_slide11_continuation_metric_is_10_percent(self):
        """舊程式：metric_spotlight 從標題「7月…」（sanitize 後七→7）取首個
        數字當指標值「7」。新程式：取「10%」（白帽懸賞），絕不取裸數字。"""
        from presentation import synthesize_visual_elements
        from scripts.voice_text import sanitize_text

        elements = synthesize_visual_elements(
            "metric_spotlight", sanitize_text("七月審計早就警告過（續）"),
            "審計公司Accretion七月已警告\nHylo認了問題、沒有修\nHylo開出10%白帽懸賞、48小時期限",
            {},
        )
        self.assertEqual(elements.get("value"), "10%", elements)
        self.assertNotEqual(str(elements.get("value")), "7", elements)

    def test_slide4_continuation_metric_not_bare_6(self):
        from presentation import synthesize_visual_elements

        elements = synthesize_visual_elements(
            "metric_spotlight", "ETF資金回流（續）",
            "終結6週流出\n上週淨流入5.709億美元",
            {},
        )
        value = str(elements.get("value") or "")
        self.assertNotEqual(value, "6", elements)
        self.assertIn("5.709", value, elements)

    def test_metric_cards_label_supplies_unit_for_rsi(self):
        """「RSI 58」：標籤 RSI 就是單位語境，裸數字可當值；
        但「7月」的 7 仍不可當值。"""
        from presentation import synthesize_visual_elements

        elements = synthesize_visual_elements(
            "metric_cards", "三項指標",
            "多項指標一覽：RSI 58、資金費率0.01%、未平倉量上升。",
            {},
        )
        cards = elements.get("cards") or []
        self.assertGreaterEqual(len(cards), 2, elements)
        values = [str(card.get("value")) for card in cards]
        self.assertIn("58", values, elements)
        self.assertNotIn("7", values, elements)


class DisplayTermConsistencyTest(unittest.TestCase):
    def test_display_text_keeps_ai_currency(self):
        """舊程式：display_text 經 sanitize_text 把 AI 唸成「自動化」，
        slide 13 標題變「自動化貨幣」，與劇本／章節「AI貨幣」不一致。
        新程式：顯示用 AI，口播用自動化。"""
        from presentation import display_text
        from scripts.voice_text import sanitize_text

        self.assertIn("AI貨幣", display_text("AI貨幣、DeFi信任與監管動作"))
        self.assertIn("自動化貨幣", sanitize_text("AI貨幣、DeFi信任與監管動作"))

    def test_slide_title_term_mismatches(self):
        from presentation import slide_title_term_mismatches

        old = slide_title_term_mismatches(
            ["自動化貨幣、DeFi信任與監管動作"],
            ["AI貨幣、DeFi信任與監管動作"],
        )
        self.assertEqual(len(old), 1, old)
        fixed = slide_title_term_mismatches(
            ["AI貨幣、DeFi信任與監管動作"],
            ["AI貨幣、DeFi信任與監管動作"],
        )
        self.assertEqual(fixed, [], fixed)


class SplitRealCacheTest(unittest.TestCase):
    def _split(self):
        import presentation
        from media.timeline import extract_dialogues_and_slide_anchors

        cache = _load_cache()
        slides = [dict(item) for item in cache["visual_slides"]]
        filled = presentation.fill_slide_bodies_from_narration(slides, cache["full_script"])
        dialogues, anchors = extract_dialogues_and_slide_anchors(
            cache["full_script"], len(filled), visual_slides=filled
        )
        durations = _load_audit_durations()
        new_slides, new_anchors, report = presentation.split_long_slide_pages(
            filled,
            dialogue_durations=durations,
            slide_anchors=[anchors[number] for number in range(1, len(filled) + 1)],
            total_speech_duration=sum(durations),
        )
        return new_slides, new_anchors, report

    def test_real_cache_all_pages_within_30s_nothing_unsplittable(self):
        """run 49108840641：每張持有 34–64 秒、無一張 ≤30 秒。
        新程式：真實 TTS 秒數下全部 ≤30 秒、無切不開的頁。"""
        _slides, _anchors, report = self._split()
        self.assertLessEqual(report["max_hold_seconds_after"], 30.0, report)
        self.assertEqual(report["unsplittable"], [], report)
        self.assertGreaterEqual(report["pages_added"], 1, report)

    def test_continuation_pages_change_episode_branch(self):
        """舊程式：續頁版型重推回原版型，29 場連續 6 張 impact_quote，
        主題持有仍 34–64 秒、近靜止 135 秒。
        新程式：每個原頁→首個續頁的渲染分支都不同；全片只剩一處
        相鄰同分支——第 14 張結論頁拆成 3 頁的第 2→3 續（內容不足，
        如實保留，已在訊息中列出）。"""
        new_slides, _anchors, _report = self._split()
        rows = _simulate_render_loop_layouts(new_slides)
        branches = [row[4] for row in rows]
        same = [
            (rows[i][0], rows[i + 1][0])
            for i in range(len(rows) - 1)
            if branches[i] == branches[i + 1]
        ]
        self.assertLessEqual(len(same), 1, f"same-branch adjacencies: {same}; rows: {rows}")
        for index, slide in enumerate(new_slides):
            if slide.get("_split_page") == 2:
                self.assertNotEqual(
                    branches[index], branches[index - 1],
                    f"續頁與原頁同分支：{rows[index - 1]} vs {rows[index]}",
                )
        for index, slide in enumerate(new_slides):
            if slide.get("_split_page", 1) >= 2:
                # 舊程式：續頁 layout=""、沒有 _split_visual_variant，
                # 版型重推回原版型；新程式：每個續頁都帶明確指定版型。
                self.assertTrue(
                    str(slide.get("_split_visual_variant") or "").strip(),
                    f"續頁未指定版型：{slide.get('title')}",
                )
                self.assertTrue(
                    str(slide.get("layout") or "").strip(),
                    f"續頁 layout 為空：{slide.get('title')}",
                )

    def test_alternation_uses_previous_render_layout_not_plan_layout(self):
        """交替檢查必須比上一頁「渲染版型」，不只是 plan 版型。

        回歸案例（第五輪整合）：XRP 續頁 plan 是 metric_cards，但
        resolve_episode_branch 因上一頁已是 metric 分支而改走
        news_highlight／evidence；下一頁 Ledger 的 plan 也是
        news_highlight——只比 plan 版型時交替不觸發，連續兩幕同一模板
        （evidence）。新程式：比對上一頁渲染版型後觸發交替，Ledger 頁
        依內容改走 metric_spotlight（0.006%），分支不再連續重複。
        舊程式（只比 plan 版型）在此案例會得到 evidence／evidence。
        """
        slides = [
            {"title": "比特幣站回47,795美元",
             "body": "比特幣站回47,795美元\n單週淨流入5.709億美元"},
            {"title": "比特幣站回47,795美元（續）",
             "body": "XRP 0.7811美元\n報0.1241美元",
             "layout": "metric_cards",
             "_split_visual_variant": "metric_cards"},
            {"title": "Ledger漏洞：舊版App恐洩私鑰",
             "body": "接下來是今天最重要的一則安全新聞\n大約是全部供應量的0.006%"},
        ]
        rows = _simulate_render_loop_layouts(slides)
        branches = [row[4] for row in rows]
        self.assertEqual(branches[0], "metric", rows)
        self.assertEqual(branches[1], "evidence", rows)
        self.assertNotEqual(
            branches[2], "evidence",
            f"第三頁應交替離開 evidence（上一頁渲染版型），不是連續重複：{rows}",
        )
        self.assertEqual(branches[2], "metric", rows)

    def test_split_continuation_layout_helper(self):
        from presentation import split_continuation_layout

        number_chunk = [
            {"text": "週二流入2.139億美元"},
            {"text": "週三流出4.181億美元"},
        ]
        self.assertEqual(
            split_continuation_layout("quote_impact", number_chunk), "metric_cards"
        )
        plain_chunk = [{"text": "先備份助記詞"}, {"text": "再建立新錢包"}]
        self.assertEqual(
            split_continuation_layout("quote_impact", plain_chunk), "news_highlight"
        )
        self.assertEqual(
            split_continuation_layout("news_highlight", plain_chunk), "quote_impact"
        )


class HeroMetricTest(unittest.TestCase):
    def test_hero_metric_never_bare_digit(self):
        """舊程式：_extract_hero_metric 只認量級單位，「7月」取不到指標
        （回傳 None，焦點卡沒有數字）；更糟的是別處的指標抽取會把 7
        當裸數字。新程式：日期／時長單位也認，值帶單位「7月」。"""
        from media.slide_overlay_plan import _extract_hero_metric

        metric = _extract_hero_metric(
            "7月審計早就警告過", [], "審計公司Accretion七月已警告"
        )
        self.assertIsNotNone(metric, "7月應取到帶單位的指標值")
        self.assertEqual(str(metric.get("value")), "7月", metric)
        metric = _extract_hero_metric(
            "Hylo十二秒被搬走520萬美元", [], "十二秒被搬走520萬美元"
        )
        self.assertEqual(metric.get("value"), "520萬美元", metric)

    def test_focal_headline_not_cut_mid_word(self):
        from media.slide_overlay_plan import _truncate_at_token_boundary

        self.assertEqual(
            _truncate_at_token_boundary("自動化貨幣、DeFi信任與監管動作", 8),
            "自動化貨幣",
        )
        short = _truncate_at_token_boundary("比特幣站回", 26)
        self.assertEqual(short, "比特幣站回")


class VisualQaNearStaticTest(unittest.TestCase):
    @staticmethod
    def _frames(colors, width=8, height=8):
        frame_size = width * height * 3
        out = bytearray()
        for color in colors:
            out.extend(bytes([color, color, color]) * (width * height))
        return bytes(out)

    def test_static_dark_segment_measured_with_correct_seconds(self):
        """合成靜態暗段必須被量出：10 幀相同暗色（亮度 20）以 3 秒間隔
        抽樣，相鄰差 0、持續 27 秒 → 近靜止 27 秒；疑似空框以每幀
        覆蓋一個 interval 計（第七輪像素分類），10 幀 × 3 秒 = 30 秒。
        舊程式：沒有 near_static／empty_box 欄位（KeyError）。"""
        from media.visual_qa import analyze_frame_samples

        frames = self._frames([20] * 10 + [200, 200])
        result = analyze_frame_samples(
            frames, width=8, height=8, sample_interval_seconds=3.0
        )
        self.assertEqual(result["near_static_seconds_total"], 27.0, result)
        self.assertEqual(result["longest_near_static_seconds"], 27.0, result)
        self.assertEqual(result["empty_box_like_seconds_total"], 30.0, result)
        self.assertEqual(len(result["near_static_segments"]), 1, result)
        segment = result["near_static_segments"][0]
        self.assertEqual(segment["start_seconds"], 0.0, result)
        self.assertEqual(segment["end_seconds"], 27.0, result)

    def test_moving_frames_measure_zero_near_static(self):
        from media.visual_qa import analyze_frame_samples

        frames = self._frames([20, 60, 100, 140, 180, 220, 40, 90, 150, 210, 30, 80])
        result = analyze_frame_samples(
            frames, width=8, height=8, sample_interval_seconds=3.0
        )
        self.assertEqual(result["near_static_seconds_total"], 0.0, result)
        self.assertEqual(result["empty_box_like_seconds_total"], 0.0, result)

    def test_bright_frame_luma_above_dark_frame(self):
        from media.visual_qa import analyze_frame_samples

        bright = analyze_frame_samples(
            self._frames([200] * 4), width=8, height=8, sample_interval_seconds=3.0
        )
        dark = analyze_frame_samples(
            self._frames([20] * 4), width=8, height=8, sample_interval_seconds=3.0
        )
        self.assertGreater(bright["average_luma"], 100.0, bright)
        self.assertLess(dark["average_luma"], 30.0, dark)
        self.assertGreater(bright["average_luma"], dark["average_luma"])


class TelemetryFocalAndBrightCardTest(unittest.TestCase):
    def test_focal_scene_reports_no_sub_42px_elements(self):
        """舊程式：遙測不建模焦點卡（徽章 22px／標題 38px／指標標籤
        28px）與編輯徽章 20px，audit 驗不到。
        新程式：建模後全部 ≥42px。"""
        from media.slide_layout_telemetry import build_revideo_text_layout
        from media.slide_overlay_plan import build_overlay_plan

        overlay = build_overlay_plan(
            title="七月審計早就警告過", points=["Hylo開出10%白帽懸賞"],
            body="審計公司七月已警告", duration=12.0,
            media_role="book_manual", composition="split_right",
            manual_position="right",
        )
        self.assertIsNotNone(overlay.get("ambientFocal"), overlay)
        scene = {
            "layout": "quote_impact", "title": "七月審計早就警告過",
            "mediaRole": "book_manual", "mediaComposition": "split_right",
            "manualMediaPosition": "right", "media": "manual.mp4",
            "mediaType": "video", "overlay": overlay,
        }
        layout = build_revideo_text_layout(scene, 1)
        elements = layout["elements"]
        focal = [item for item in elements if item["role"].startswith("focal")]
        self.assertGreaterEqual(len(focal), 2, elements)
        for item in focal:
            self.assertGreaterEqual(item["font_size"], 42, item)
        for item in elements:
            self.assertGreaterEqual(item["font_size"], 42, item)

    def test_bright_card_quote_scene_reports_bright_fill(self):
        """亮底卡片場景：遙測的卡片底色必須是 #3a4f6e，不是舊深色卡。"""
        from media.slide_layout_telemetry import build_revideo_text_layout

        scene = {
            "layout": "quote_impact", "title": "七月審計早就警告過",
            "mediaRole": "native", "brightCard": True,
            "quote": "Hylo的V2協議今年七月就被審計公司警告過",
            "supporting": [
                {"detail": "Hylo開出10%白帽懸賞"},
                {"detail": "48小時內歸還九成就不追究"},
            ],
            "source": "Accretion 審計報告",
        }
        layout = build_revideo_text_layout(scene, 1)
        quote = [item for item in layout["elements"] if item["role"] == "quote"]
        self.assertEqual(len(quote), 1, layout["elements"])
        self.assertEqual(quote[0]["background_color"], "#3a4f6e", quote[0])
        self.assertGreaterEqual(quote[0]["font_size"], 42, quote[0])

    def test_native_title_floor_is_42px_for_long_titles(self):
        from media.slide_layout_telemetry import build_revideo_text_layout

        # >36 字標題：舊版 titleFontSize 會縮到 36px（>36 字分支）；
        # 新版下限 42px。
        title = "AI貨幣、DeFi信任與監管動作：本週三件大事一次看懂全貌總整理版：一次看懂"
        self.assertGreater(len(title), 36, title)
        scene = {
            "layout": "quote_impact", "mediaRole": "native",
            "title": title,
        }
        layout = build_revideo_text_layout(scene, 1)
        titles = [item for item in layout["elements"] if item["role"] == "title"]
        self.assertEqual(len(titles), 1, layout["elements"])
        self.assertEqual(titles[0]["font_size"], 42, titles[0])


if __name__ == "__main__":
    unittest.main()
