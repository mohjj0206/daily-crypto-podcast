"""Daily 修正第四輪（2026-12-13）第 5＋6 項：投影片品質與版型／持有時間。

對照 run 49093969374 的 VERDICT（6/14）第 5、6、14 項：
- 空框投影片 143 秒＋中央框 30px 小字＋「Hylo的V 2」斷字；
- 計畫稱 5 種版型，成品仍是同一模板、標籤對不上；
- 每張投影片持有 33–64 秒。

每一項都走真正的呼叫路徑（fill_slide_bodies_from_narration／
assign_daily_layout／synthesize_visual_elements／build_overlay_plan／
split_long_slide_pages），不只測 helper。

執行：cd 到工作目錄，PYTHONPATH=. /home/hatch/.venv-test/bin/pytest tests/test_daily_round4_slides.py -q
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


# ---------------------------------------------------------------- 第 5 項：斷字
def test_item5_condense_keeps_ascii_token_intact():
    """「Hylo的V 2」根因：condense 把 V2 裡的 2 當成獨立數字 token，
    在 V 與 2 之間插空格。修法：數字正則加 ASCII 前瞻守衛，V2 不再被拆。"""
    from presentation import condense_slide_line

    condensed = condense_slide_line("Hylo的V2版本即將上線，兌換用的價格直接取質押池即時餘額")
    assert "V 2" not in condensed, f"V2 又被拆成 V 2：{condensed}"
    assert "V2" in condensed, f"V2 不見了：{condensed}"


def test_item5_condense_keeps_number_and_etf_intact():
    """千分位數字與 ETF 不被切斷。"""
    from presentation import condense_slide_line

    condensed = condense_slide_line("美國比特幣現貨ETF上週淨流入47億美元，終結連續六週流出")
    assert "美國比特幣現貨ETF" in condensed, f"ETF 被切斷：{condensed}"
    assert "47億美元" in condensed, f"數字被切斷：{condensed}"


def test_item5_integrity_checker_flags_space_inserted_split():
    """逐句對照檢查必須抓到「空格切斷」——舊版只檢查前綴切斷，
    「Hylo的V 2」這種插空格的斷詞完全漏網（audit truncated: false 假陰性）。"""
    from presentation import condensed_line_is_intact, validate_slide_body_integrity

    issues = condensed_line_is_intact("Hylo的V 2", "Hylo的V2版本即將上線")
    assert issues, "「Hylo的V 2」未被抓出"
    assert condensed_line_is_intact("Hylo的V2", "Hylo的V2版本即將上線") == []
    assert condensed_line_is_intact("美國比特幣現貨ETF", "美國比特幣現貨ETF上週淨流入") == []
    body_issues = validate_slide_body_integrity(
        "Hylo的V 2\n週二4.181億", ["Hylo的V2版本即將上線", "週二4.181億美元淨流入"]
    )
    assert body_issues, "整頁對照未抓到斷詞"


def test_item5_fit_complete_phrase_fallback_keeps_token_intact():
    """fit_complete_phrase 的備援句不得用 backup[:high] 硬切。"""
    from presentation import fit_complete_phrase

    # 切點落在 ETF 的 E／T 之間時，舊寫法 backup[:high] 會留下「現貨E」。
    phrase = fit_complete_phrase("短句", 4, 8, "美國比特幣現貨ETF值得持有")
    assert phrase == "美國比特幣現貨", f"備援句斷詞：{phrase}"
    assert not phrase.endswith("E"), f"備援句斷詞：{phrase}"


# ---------------------------------------------------------------- 第 5 項：空引言框
def test_item5_quote_body_differs_from_title():
    """run 49093969374 slide 5：標題「錢週一到週三進、週四週五出」，
    中央框又重複同一句。走真正的 fill：引言內文必須選與標題不重疊的口播句，
    且完整口播片段要留下來（_narration_fragments，供拆分用）。"""
    from presentation import fill_slide_bodies_from_narration, validate_slide_body_integrity

    slides = [{
        "title": "錢週一到週三進、週四週五出",
        "body": "", "layout_type": "quote_impact",
    }]
    script = (
        "[SLIDE_1]\n"
        "男：錢週一到週三進、週四週五出。週二4.181億、週三1.771億美元，連3天淨流入。"
    )
    filled = fill_slide_bodies_from_narration(slides, script)
    body = filled[0].get("body", "")
    assert body, "引言內文為空"
    assert body != filled[0]["title"], f"引言內文仍是標題重複：{body}"
    assert "4.181" in body, f"引言內文未選到數據句：{body}"
    assert not filled[0].get("_quote_body_duplicates_title"), "不該標記重複"
    assert len(filled[0].get("_narration_fragments") or []) >= 3, "完整口播片段未保留"
    raw_sources = [
        item.get("raw_text") or "" for item in filled[0]["_narration_fragments"]
    ]
    assert validate_slide_body_integrity(body, raw_sources) == [], (
        f"內文仍有斷詞：{validate_slide_body_integrity(body, raw_sources)}"
    )


def test_item5_quote_all_duplicate_flagged_not_faked():
    """全部口播句都等於標題時，不得硬湊一句假內文：如實標記
    _quote_body_duplicates_title，由渲染層改走其他版型。"""
    from presentation import fill_slide_bodies_from_narration

    slides = [{
        "title": "比特幣不是投機工具而是長期儲值手段",
        "body": "", "layout_type": "quote_impact",
    }]
    script = "[SLIDE_1]\n男：比特幣不是投機工具而是長期儲值手段。"
    filled = fill_slide_bodies_from_narration(slides, script)
    assert filled[0].get("_quote_body_duplicates_title") is True, "重複未標記"


def test_item5_synthesize_quote_not_title():
    """synthesize_visual_elements 的 quote 不得再等於標題；
    supporting_points 也不得含標題重述。"""
    from presentation import synthesize_visual_elements

    elements = synthesize_visual_elements(
        "quote_impact",
        "錢週一到週三進、週四週五出",
        "錢週一到週三進、週四週五出\n週二4.181億 週三1.771億美元 連3天淨流入",
        {},
    )
    assert elements.get("quote") != "錢週一到週三進、週四週五出", (
        f"quote 仍是標題：{elements}"
    )
    assert "4.181" in str(elements.get("quote") or ""), f"quote 未選到數據句：{elements}"
    for point in elements.get("supporting_points") or []:
        assert point != "錢週一到週三進、週四週五出", f"supporting 仍重複標題：{elements}"


# ---------------------------------------------------------------- 第 5 項：像素級驗收
def test_item5_overlay_beats_never_below_42px():
    """BEAT_FONTS 舊階梯 (34,32,30,28) 是 30px 小字的來源之一。
    長頁 beats 模式下，每個 beat／point 字級都必須 ≥42px，
    且像素級驗收 validate_overlay_plan_fonts 回傳空清單。"""
    from media.slide_overlay_plan import build_overlay_plan, validate_overlay_plan_fonts

    long_narration = [
        {"text": "比特幣供給上限是協議規則，市場普遍把它視為稀缺性的核心。", "duration": 30.0},
        {"text": "稀缺只是價值形成的其中一個條件，不是價值保證。", "duration": 30.0},
        {"text": "託管風險代表使用者必須自己保管私鑰，否則資產控制權在平台手上。", "duration": 30.0},
        {"text": "監管差異會導致不同市場的流動性成本不同。", "duration": 30.0},
        {"text": "量子遷移的關鍵是公鑰是否已經曝光，這決定風險類型。", "duration": 30.0},
        {"text": "長期投資最重要的不是預測每一次回檔，而是控制部位風險。", "duration": 30.0},
    ]
    plan = build_overlay_plan(
        title="數位黃金與資產定位", points=["貨幣購買力", "供給上限", "風險"],
        duration=180.0, media_role="broll", composition="split_right",
        narration_segments=long_narration,
    )
    assert plan["mode"] == "beats", f"長頁未進 beats 模式：{plan['mode']}"
    texts = [item for item in plan["texts"] if item.get("kind") != "title"]
    assert texts, "beats 模式沒有文字"
    for item in texts:
        assert item["fontSize"] >= 42, (
            f"{item['id']} 字級 {item['fontSize']}px 低於 42px 下限"
        )
    assert validate_overlay_plan_fonts(plan) == [], (
        f"像素級驗收仍有問題：{validate_overlay_plan_fonts(plan)}"
    )
    assert not any(issue.startswith("small_text:") for issue in plan["findings"]), (
        f"plan findings 含小字：{plan['findings']}"
    )


def test_item5_overlay_validator_flags_small_text():
    """驗收本身必須會叫：偽造一份 30px beat 的 plan，驗收要抓出來，
    而不是像舊 audit 那樣報 truncated: false 就放行。"""
    from media.slide_overlay_plan import validate_overlay_plan_fonts

    fake_plan = {"texts": [
        {"id": "beat0", "kind": "beat", "fontSize": 30},
        {"id": "title", "kind": "title", "fontSize": 58},
    ]}
    issues = validate_overlay_plan_fonts(fake_plan)
    assert issues and "30px" in issues[0] and "beat0" in issues[0], f"小字未被抓出：{issues}"
    assert validate_overlay_plan_fonts({"texts": [
        {"id": "point0", "kind": "point", "fontSize": 42},
    ]}) == []


# ---------------------------------------------------------------- 第 6 項：版型
def test_item6_episode_branch_mapping():
    """plan 版型要對到 episode.tsx 實際分支：quote_impact／impact_quote
    走同一條預設引言分支（quote）；versus_split 走 comparison；
    news_highlight 走 evidence；bar 有圖表才走 bar，否則走 metric。"""
    from presentation import episode_branch_for_layout

    assert episode_branch_for_layout("quote_impact") == "quote"
    assert episode_branch_for_layout("impact_quote") == "quote"
    assert episode_branch_for_layout("versus_split") == "comparison"
    assert episode_branch_for_layout("versus_clash") == "comparison"
    assert episode_branch_for_layout("news_highlight") == "evidence"
    assert episode_branch_for_layout("timeline") == "timeline"
    assert episode_branch_for_layout("process_flow") == "process"
    assert episode_branch_for_layout("metric_spotlight") == "metric"
    assert episode_branch_for_layout("metric_cards") == "metric"
    assert episode_branch_for_layout("bar_comparison", has_chart_points=True) == "bar"
    assert episode_branch_for_layout("bar_comparison") == "metric"


def test_item6_layout_sequence_diverse_and_no_adjacent_repeat():
    """走真正的 assign＋alternate＋分支去重（resolve_episode_branch）：
    一組內容各異的投影片，至少出現 3 種成品分支，且相鄰不重複。

    注意：只比 plan 字串不夠——alternate 會把 metric_spotlight 換成
    metric_cards，字串不同、成品分支卻同是 metric；必須以 episode 分支
    為準再去重一次。"""
    import re

    from presentation import (
        alternate_daily_layout,
        assign_daily_layout,
        resolve_episode_branch,
    )

    slides = [
        {"title": "比特幣ETF終結六週流出", "body": "47,795美元反彈 淨流入5.709億美元"},
        {"title": "恐懼貪婪指數7：市場真的在怕嗎", "body": "恐慌指數7 極度恐慌\n價格47,795美元 漲幅2.82%"},
        {"title": "資金輪動流程", "body": "第一步進入交易所，第二步轉入鏈上錢包，第三步回到現貨"},
        {"title": "歷史時間線", "body": "2020年減半後上漲 2024年ETF上市 時間線演進"},
        {"title": "多空對比", "body": "多頭認為資金回流\n空頭認為量能不足 反方檢驗"},
        {"title": "機構宣布採用", "body": "新聞報導 機構宣布買入 監管消息"},
    ]
    branches, prev_layout, prev_branch = [], None, None
    for slide in slides:
        layout = assign_daily_layout(slide)
        if layout == prev_layout:
            layout = alternate_daily_layout(slide, layout)
        context = slide["title"] + " " + slide["body"]
        layout, branch = resolve_episode_branch(
            layout,
            prev_branch=prev_branch,
            has_metrics=bool(re.search(r"\d[\d,]*(?:\.\d+)?\s*(?:%|億|萬|美元|枚)", context)),
            has_flow_steps="第一步" in context and "第二步" in context,
            has_temporal=bool(re.search(r"(?:19|20)\d{2}年|時間線|演進", context)),
            has_contrast=any(word in context for word in ("多空", "反方", "差異", "對比")),
            line_count=len(slide["body"].splitlines()),
        )
        branches.append(branch)
        prev_layout, prev_branch = layout, branch
    assert len(set(branches)) >= 3, f"成品分支不足 3 種：{branches}"
    assert all(a != b for a, b in zip(branches, branches[1:])), f"相鄰重複：{branches}"


def test_item6_main_renderer_layout_wiring():
    """main_renderer 的版型接線：slide_data 只應有一個 layout 鍵（取
    story_layout_hint），舊的後寫 `"layout": layout` 會蓋掉它——
    那是 plan 標籤與成品不符的改寫層之一（versus_split／quote_impact
    在兩個渲染器的對照表裡都不存在）。同時釘住拆分與逐句重點的接線。"""
    source = open(os.path.join(REPO_ROOT, "media", "main_renderer.py"), encoding="utf-8").read()
    # slide_data 字典內只應有一個 layout 鍵（取 story_layout_hint）。
    # 舊的後寫 `"layout": layout` 會蓋掉它；同字串在別處（快取 key、
    # 時間軸紀錄）是合法的 plan 紀錄，所以只檢查 slide_data 內的上下文。
    assert '"layout": layout,\n                    "visual_type": visual_type,' not in source, (
        "slide_data 仍有重複 layout 鍵蓋掉提示"
    )
    assert '"layout": story_layout_hint,' in source, "slide_data 未用 story_layout_hint"
    assert '"versus_split": "versus_clash"' in source, "versus_split 未對到 versus_clash"
    assert '"quote_impact": "impact_quote"' in source, "quote_impact 未對到 impact_quote"
    assert "split_long_slide_pages(" in source, "持有拆分未接進 main_renderer"
    assert '"_narration_segments"' in source, "逐句重點未交給 Revideo 疊層"
    assert "prev_episode_branch" in source, "相鄰分支去重未接進渲染迴圈"
    assert "slides_below_42px_body_font" in source, "字級下限觀測未寫進版型摘要"
    assert "_quote_body_duplicates_title" in source, "重複引言頁未接防線"
    assert 'slide_data["layout"] = "quote"' in source, "重複引言頁未改走 quote 分支"


# ---------------------------------------------------------------- 第 6 項：持有 ≤30 秒
def _fragment(dialogue_index, text, fragment_index=0, fragment_count=1):
    return {
        "text": text, "raw_text": text,
        "dialogue_index": dialogue_index,
        "fragment_index": fragment_index, "fragment_count": fragment_count,
    }


def test_item6_split_long_slides_to_30s():
    """兩張 42 秒頁 → 各拆成 30＋12 秒；拆分前後每頁持有秒數量化，
    錨點嚴格遞增，續頁標題帶（續），_body_timeline 與揭示時間軸長度一致。"""
    from media.timeline import calculate_slide_durations, compute_slide_reveal_timestamps
    from presentation import split_long_slide_pages

    durations = [6.0] * 14
    slides = [
        {"title": "第一頁標題", "layout": "quote_impact", "body": "第一句重點",
         "_body_timeline": [_fragment(0, "第一句重點")],
         "_narration_fragments": [_fragment(i, f"第{i + 1}句重點內容") for i in range(7)]},
        {"title": "第二頁標題", "layout": "news_highlight", "body": "第八句",
         "_body_timeline": [_fragment(7, "第八句重點"), _fragment(9, "第十句重點")],
         "_narration_fragments": [_fragment(i, f"第{i + 1}句重點內容") for i in range(7, 14)]},
    ]
    new_slides, new_anchors, report = split_long_slide_pages(
        slides, dialogue_durations=durations, slide_anchors=[0.0, 7.0],
        total_speech_duration=84.0,
    )
    assert report["max_hold_seconds_before"] == 42.0, report
    assert report["max_hold_seconds_after"] <= 30.0, report
    assert report["pages_added"] == 2, report
    assert len(new_slides) == 4 and len(new_anchors) == 4, report
    assert new_anchors == sorted(new_anchors) and len(set(new_anchors)) == 4, new_anchors
    assert new_slides[1]["title"].endswith("（續）"), new_slides[1]["title"]
    assert new_slides[3]["title"].endswith("（續）"), new_slides[3]["title"]
    # 下游時間軸重算一致：每頁持有 ≤30s，且揭示時間戳數量＝_body_timeline 長度。
    results = [(i, f"seg{i}.mp3", f"第{i + 1}句", 6.0) for i in range(14)]
    anchor_positions = {i + 1: pos for i, pos in enumerate(new_anchors)}
    slide_starts = {}
    cursor = 0.0
    # slide_start_times 的算法：錨點對應的口播絕對時間（片頭 0 秒計）。
    starts = [sum(durations[:i]) for i in range(14)]
    for number, pos in anchor_positions.items():
        index, frac = int(pos), pos - int(pos)
        slide_starts[number] = starts[index] + durations[index] * frac
    hold_seconds = calculate_slide_durations(slide_starts, 84.0, 0.0, 4, 0.0)
    assert hold_seconds == [30.0, 12.0, 30.0, 12.0], hold_seconds
    reveal_map = compute_slide_reveal_timestamps(results, anchor_positions, 4, new_slides)
    for number, slide in enumerate(new_slides, 1):
        assert len(reveal_map[number]) == len(slide["_body_timeline"]), (
            f"第 {number} 頁時間軸長度不一致："
            f"{len(reveal_map[number])} vs {len(slide['_body_timeline'])}"
        )


def test_item6_split_unsplittable_reported_not_faked():
    """單一片段 40 秒、沒有可切邊界時：不硬湊、不謊報，整頁保留、
    列進 unsplittable 並說明原因。"""
    from presentation import split_long_slide_pages

    slides = [{
        "title": "單句長頁", "layout": "quote_impact", "body": "一句很長的口播",
        "_body_timeline": [_fragment(0, "一句很長的口播")],
        "_narration_fragments": [_fragment(0, "一句很長的口播")],
    }]
    new_slides, _anchors, report = split_long_slide_pages(
        slides, dialogue_durations=[40.0], slide_anchors=[0.0],
        total_speech_duration=40.0,
    )
    assert len(new_slides) == 1, report
    assert report["max_hold_seconds_after"] == 40.0, report
    assert len(report["unsplittable"]) == 1, report
    assert report["unsplittable"][0]["slide"] == 1
    assert report["unsplittable"][0]["reason"], "未說明切不開的原因"


def test_item6_split_short_slides_untouched():
    """≤30 秒的頁完全不動（標題、內文、錨點、頁數都不變）。"""
    from presentation import split_long_slide_pages

    slides = [{
        "title": "短頁", "layout": "metric_spotlight", "body": "47,795美元",
        "_body_timeline": [_fragment(0, "47,795美元")],
        "_narration_fragments": [_fragment(0, "47,795美元")],
    }]
    new_slides, new_anchors, report = split_long_slide_pages(
        slides, dialogue_durations=[12.0], slide_anchors=[0.0],
        total_speech_duration=12.0,
    )
    assert report["pages_added"] == 0 and report["slides_split"] == 0, report
    assert new_slides == slides and new_anchors == [0.0], report
