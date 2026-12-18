"""Daily 驗收第 9 項：Plan 層文案預算（生成／切分／驗證三點攔截）。

背景：31be68f 已把 episode.tsx 改為 fail-loud（42px 固定、超長文案 render
時 throw），但預算只在 render 時才生效——生產 Daily 文案超過預算會在
render 時直接失敗。本檔案測 Plan 層的三個攔截點：
  1. 生成：synthesize／condense 不產生超長／孤數字文案；
  2. 切分：split_long_slide_pages 的續頁符合預算、數字與單位不切開；
  3. 驗證：validate_scene_payload 在 render 前 raising，同一份超長文案
     硬送 render（scripts/verify_episode_tsx_fail_loud.py，無瀏覽器執行
     真實 TSX）也會 throw；符合預算的文案順利通過。

對照方式為 git stash——舊程式必須失敗、新程式必須通過。
執行：cd 到工作目錄，PYTHONPATH=. /home/hatch/.venv-test/bin/pytest tests/test_plan_text_budget.py -q
"""
import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FAIL_LOUD_SCRIPT = os.path.join(
    REPO_ROOT, "scripts", "verify_episode_tsx_fail_loud.py"
)


# ---------------------------------------------------------------- 預算表＝幾何
def test_char_budgets_match_tsx_geometry():
    """字數預算表必須與 episode.tsx／telemetry 的實際幾何一致（全形字最壞情況）。

    任務要求不要照抄：這裡以 telemetry 的 _estimate_wrapped_lines 實測每一種
    卡片寬度的一行字數 × 行數，與 CHAR_BUDGETS 逐項對照。
    """
    from media.card_text_budget import (
        CHAR_BUDGETS,
        chars_per_line,
        char_budget,
    )
    from media.slide_layout_telemetry import _estimate_wrapped_lines

    def measured_max_chars(width, max_lines):
        text = "測"
        count = 0
        while _estimate_wrapped_lines(text * (count + 1), width, 42) <= max_lines:
            count += 1
        return count

    cases = [
        ("quote", 1308, 2, "heading"), ("quote", 1308, 4, "detail"),
        ("comparison", 648, 2, "heading"), ("comparison", 648, 4, "detail"),
        ("process_2", 478, 2, "heading"), ("process_2", 478, 4, "detail"),
        ("process_3", 358, 2, "heading"), ("process_3", 358, 4, "detail"),
        ("process_4", 258, 2, "heading"), ("process_4", 258, 4, "detail"),
        ("evidence_quote", 788, 5, "total"),
        ("evidence_support", 508, 5, "total"),
        ("timeline_item", 360, 3, "total"),
        ("metric_kpi_sub_2", 506, 4, "total"),
        ("metric_kpi_sub_3", 386, 4, "total"),
        ("metric_kpi_sub_4", 286, 4, "total"),
    ]
    for key, width, lines, field in cases:
        assert CHAR_BUDGETS[key][field] == measured_max_chars(width, lines), (
            f"{key}/{field}：預算表 {CHAR_BUDGETS[key][field]} 字，"
            f"實測幾何 {measured_max_chars(width, lines)} 字"
        )
        assert chars_per_line(width) * lines == measured_max_chars(width, lines)
    # 合計行數預算（標題＋內文 ≤5 行）同樣實測。
    assert CHAR_BUDGETS["quote"]["total"] == measured_max_chars(1308, 5)
    assert CHAR_BUDGETS["comparison"]["total"] == measured_max_chars(648, 5)
    assert CHAR_BUDGETS["process_4"]["total"] == measured_max_chars(258, 5)
    # bar：標籤＋數值共 2 行；Ethereum＋120B 剛好 2 行，長標籤一定超。
    assert _estimate_wrapped_lines("Ethereum\n120B", 268, 42) == 2
    assert _estimate_wrapped_lines("這是一個非常長的區塊鏈名稱\n120B", 268, 42) > 2
    # 標題：58px 時 2 行剛好 48 字——這就是 48 字上限的幾何來源。
    assert _estimate_wrapped_lines("測" * 48, 1580, 58) == 2
    assert _estimate_wrapped_lines("測" * 49, 1580, 58) == 3


def test_card_width_for_count_matches_tsx():
    from media.card_text_budget import card_width_for_count

    assert card_width_for_count(1) == 590
    assert card_width_for_count(2) == 590
    assert card_width_for_count(3) == 470
    assert card_width_for_count(4) == 370
    assert card_width_for_count(9) == 370


# ---------------------------------------------------------------- 生成點
def test_synthesize_metric_skips_date_numbers():
    """「7月」「6週」不是指標：metric_spotlight 不得把 7／6 抽成卡片數值。

    驗收項目 6 的根因：_NUMBER_TOKEN_RE 的單位組是選填的，「7月」被抽成
    「7」，再經 main_renderer → TSX KPI 卡放大成中央孤數字。
    """
    from presentation import synthesize_visual_elements

    elements = synthesize_visual_elements(
        "metric_spotlight", "比特幣ETF終結六週流出",
        "7月，比特幣ETF終結六週流出，資金重新回流市場。", {},
    )
    assert elements.get("value") in (None, ""), (
        f"日期數字被抽成指標值：{elements.get('value')!r}"
    )
    # 有真正指標數字時仍要抽得到。
    elements = synthesize_visual_elements(
        "metric_spotlight", "單週淨流入",
        "單週淨流入 5.71億美元，創下新高。", {},
    )
    assert elements.get("value") == "5.71億美元"


def test_synthesize_metric_cards_skip_date_numbers_and_keep_labels_intact():
    from presentation import synthesize_visual_elements

    elements = synthesize_visual_elements(
        "metric_cards", "本週資金流向",
        "7月資金回流、RSI 58、資金費率0.01%", {},
    )
    cards = elements.get("cards") or []
    assert cards, "沒有任何指標卡被建出"
    assert all(card["value"] != "7" for card in cards), f"日期數字成卡：{cards}"
    assert all("月" not in (card["label"] or "") or "7月" not in (card["label"] or "")
               for card in cards)
    # 標籤不得殘留被剝掉的單位（舊版會把「7月」剝成「月」留在標籤裡）。
    assert all(not card["label"].startswith("月") for card in cards)


def test_synthesize_bar_skips_date_numbers():
    from presentation import synthesize_visual_elements

    elements = synthesize_visual_elements(
        "bar_comparison", "本週資金流向",
        "7月資金回流、比特幣漲2.82%，以太幣漲1.84%", {},
    )
    bars = elements.get("bars") or []
    assert bars, "沒有任何柱子被建出"
    assert all(bar["numeric_value"] != 7.0 for bar in bars), f"日期數字成柱：{bars}"


def test_condense_never_returns_lone_number():
    """condense_slide_line 不得把「7月，……」濃縮成孤數字「7」或「7月」。"""
    from media.card_text_budget import is_lone_number_text
    from presentation import condense_slide_line

    for line in (
        "7月，比特幣ETF終結六週流出，資金重新回流市場",
        "6週流出終結，比特幣ETF單週淨流入5.71億美元",
        "7月比特幣ETF淨流入5.71億美元，創下三個月新高",
    ):
        condensed = condense_slide_line(line)
        assert condensed, f"濃縮結果為空：{line!r}"
        assert not is_lone_number_text(condensed), (
            f"濃縮成孤數字：{line!r} -> {condensed!r}"
        )


def test_condense_still_keeps_real_metric_numbers():
    """回歸：真正指標數字仍要保留（舊測試的行為不得被日期過濾破壞）。"""
    from presentation import condense_slide_line

    assert "5.709億美元" in condense_slide_line("美國比特幣現貨ETF上週淨流入 5.709億美元")
    assert "47,795美元" in condense_slide_line("比特幣現貨ETF上週淨流入47,795美元")


def test_truncate_at_token_boundary_keeps_number_and_unit_together():
    """切點落在「7」與「月」之間時，必須退回數字開頭，不得留下孤「7」。"""
    from scripts.narration_beats import truncate_at_token_boundary as cut

    assert cut("比特幣ETF終結六週流出7月資金回流", 12) == "比特幣ETF終結六週流出"
    assert cut("單週淨流入5.71億美元創下新高", 8) == "單週淨流入"
    assert cut("美國比特幣現貨ETF上週淨流入", 9) == "美國比特幣現貨"
    # 切點不在詞中間時不退回：15 字切在「7月」之後，完整保留。
    assert cut("比特幣ETF終結六週流出7月資金回流", 15) == "比特幣ETF終結六週流出7月資"


# ---------------------------------------------------------------- 切分點
def _fragment(text, raw, dialogue_index):
    return {
        "text": text, "raw_text": raw,
        "dialogue_index": dialogue_index, "fragment_index": 0, "fragment_count": 1,
    }


def test_split_pages_fit_budget_and_never_emit_lone_numbers():
    """持有 70 秒的頁拆成 3 頁：每頁符合預算，孤數字片段改用口播原文。"""
    from media.card_text_budget import validate_split_page
    from presentation import split_long_slide_pages

    slides = [{
        "title": "比特幣ETF終結六週流出",
        "layout": "news_highlight",
        "body": "7月，比特幣ETF終結六週流出",
        "_narration_fragments": [
            _fragment("資金重新回流市場", "資金重新回流市場，單週淨流入5.71億美元", 0),
            _fragment("7月", "7月，比特幣ETF終結六週流出，資金重新回流市場", 1),
            _fragment("單週淨流入轉正", "單週淨流入轉正，結束連續六週流出", 2),
            _fragment("量能跟上現貨", "量能跟上現貨，價格站回47,795美元", 3),
            _fragment("市場情緒回暖", "市場情緒回暖，恐懼貪婪指數回到7", 4),
            _fragment("結論仍待觀察", "結論仍待觀察，短線量能若未跟上仍有回撤壓力", 5),
            _fragment("下一週值得關注", "下一週值得關注，資金是否持續流入是關鍵", 6),
        ],
        "_body_timeline": [],
    }]
    new_slides, _anchors, report = split_long_slide_pages(
        slides, dialogue_durations=[10.0] * 7, slide_anchors=[0.0],
        total_speech_duration=70.0,
    )
    assert report["slides_split"] == 1
    assert len(new_slides) == 3, f"應拆成 3 頁，實際 {len(new_slides)} 頁"
    for page in new_slides:
        assert validate_split_page(page.get("title") or "", page.get("body") or "") == [], (
            f"續頁超出預算：{page.get('title')!r} / {page.get('body')!r}"
        )
    bodies = "\n".join(page.get("body") or "" for page in new_slides)
    assert "\n7月\n" not in "\n" + bodies + "\n" and not bodies.startswith("7月")
    assert "7月，比特幣ETF終結六週流出" in bodies, (
        f"孤數字片段應改用口播原文，實際各頁內文：{bodies!r}"
    )


def test_split_continuation_title_stays_within_48_chars():
    """續頁標題含「（續）」不得超過 48 字：過長原標題先縮短，絕不靜默切掉。"""
    from media.card_text_budget import TITLE_MAX_CHARS
    from presentation import split_long_slide_pages

    long_title = "非常長的投影片標題" * 6
    assert len(long_title) > TITLE_MAX_CHARS
    slides = [{
        "title": long_title,
        "layout": "news_highlight",
        "body": "資金重新回流市場",
        "_narration_fragments": [
            _fragment("資金重新回流市場", "資金重新回流市場，單週淨流入5.71億美元", index)
            for index in range(7)
        ],
        "_body_timeline": [],
    }]
    new_slides, _anchors, _report = split_long_slide_pages(
        slides, dialogue_durations=[10.0] * 7, slide_anchors=[0.0],
        total_speech_duration=70.0,
    )
    continued = [page for page in new_slides if page.get("title", "").endswith("（續）")]
    assert continued, "應有續頁"
    for page in continued:
        assert len(page["title"]) <= TITLE_MAX_CHARS, (
            f"續頁標題 {len(page['title'])} 字：{page['title']!r}"
        )
        assert page["title"].endswith("（續）"), f"「（續）」被切掉了：{page['title']!r}"


# ---------------------------------------------------------------- 驗證點
def _fitting_scene(**overrides):
    scene = {
        "title": "測試標題", "layout": "evidence", "mediaRole": "native",
        "quote": "比特幣ETF終結六週流出，資金重新回流市場。",
        "source": "公開資料",
        "supporting": [{"detail": "單週淨流入約5.71億美元"}, {"detail": "資金連續六週流出後轉正"}],
        "body": "比特幣ETF終結六週流出。",
    }
    scene.update(overrides)
    return scene


def test_validate_scene_payload_passes_fitting_copy():
    """符合預算的文案順利通過 plan 層驗證（不要誤擋正常文案）。"""
    from media.card_text_budget import validate_scene_payload

    validate_scene_payload(_fitting_scene(), 0)
    validate_scene_payload(_fitting_scene(
        layout="comparison", leftTitle="支持因素", left=["資金回流市場", "ETF淨流入轉正"],
        rightTitle="限制與風險", right=["短線量能未跟上", "波動仍大"],
    ), 1)
    validate_scene_payload(_fitting_scene(
        layout="process_flow",
        steps=[{"label": "研究", "detail": "來源與證據"},
               {"label": "分析", "detail": "機制與數據"},
               {"label": "結論", "detail": "可驗證的影響"}],
    ), 2)
    validate_scene_payload(_fitting_scene(
        layout="metric_spotlight",
        cards=[{"label": "恐懼貪婪指數", "value": "7", "detail": "滿分 100"}],
    ), 3)
    validate_scene_payload(_fitting_scene(
        layout="timeline",
        events=[{"time": "7月", "label": "資金回流", "detail": "ETF轉正"},
                {"time": "8月", "label": "量能跟上", "detail": "現貨跟進"}],
    ), 4)
    validate_scene_payload(_fitting_scene(
        layout="bar_comparison",
        chart={"unit": "US$B", "points": [
            {"label": "Ethereum", "value": 120, "display": "120B"},
            {"label": "Tron", "value": 75, "display": "75B"},
        ]},
    ), 5)


@pytest.mark.parametrize("label,scene", [
    ("evidence_quote", _fitting_scene(
        quote="這是一段用來驗證 Evidence 引文自動換行與文字區域配置的內容。" * 3)),
    ("evidence_support", _fitting_scene(
        supporting=[{"detail": "第一項非常長的佐證資料內容需要很多字"},
                    {"detail": "第二項非常長的佐證資料內容需要很多字"},
                    {"detail": "第三項非常長的佐證資料內容需要很多字"},
                    {"detail": "第四項非常長的佐證資料內容需要很多字"}])),
    ("comparison", _fitting_scene(
        layout="comparison", leftTitle="支持因素",
        left=["這是一項非常長的支持因素說明需要很多字才能講完",
              "這是第二項非常長的支持因素說明也需要很多字",
              "這是第三項非常長的支持因素說明也需要很多字"],
        rightTitle="限制與風險", right=["短線量能未跟上"])),
    ("process", _fitting_scene(
        layout="process_flow",
        steps=[{"label": "研究", "detail": "這是一段非常長的步驟說明需要很多字才能講完"},
               {"label": "分析", "detail": "機制與數據"},
               {"label": "結論", "detail": "可驗證的影響"},
               {"label": "追蹤", "detail": "持續觀察"}])),
    ("metric_sub", _fitting_scene(
        layout="metric_spotlight",
        cards=[{"label": "這是一個非常長的指標標籤需要很多字",
                "value": "7",
                "detail": "這是一段非常長的指標補充說明需要很多字才能講完"}])),
    ("timeline", _fitting_scene(
        layout="timeline",
        events=[{"time": "7月", "label": "這是一個非常長的時間軸標籤",
                 "detail": "這是一段非常長的時間軸說明需要很多字"},
                {"time": "8月", "label": "量能跟上", "detail": "現貨跟進"}])),
    ("bar", _fitting_scene(
        layout="bar_comparison",
        chart={"unit": "US$B", "points": [
            {"label": "這是一個非常長的區塊鏈名稱", "value": 120, "display": "120B"},
            {"label": "Tron", "value": 75, "display": "75B"},
        ]})),
    ("quote", _fitting_scene(
        layout="quote",
        quote="這是一段非常長的引言內容需要很多字才能講完而且還要更長一點才會超過兩行上限再加幾個字而且還要更長一點才會超過兩行上限再加幾個字")),
])
def test_validate_scene_payload_rejects_overflow_per_branch(label, scene):
    """每種原生版型：超長文案在 plan 層就被攔下，錯誤附卡片類型與字數。"""
    from media.card_text_budget import CardTextBudgetError, validate_scene_payload

    with pytest.raises(CardTextBudgetError) as excinfo:
        validate_scene_payload(scene, 0)
    message = str(excinfo.value)
    assert label.split("_")[0] in message or "42px" in message, (
        f"{label}：錯誤未附卡片類型／預算：{message}"
    )


def test_validate_scene_payload_rejects_lone_number_detail():
    """孤數字內文在 plan 層就被攔下（驗收項目 6：slide 11 續「7」）。"""
    from media.card_text_budget import CardTextBudgetError, validate_scene_payload

    with pytest.raises(CardTextBudgetError) as excinfo:
        validate_scene_payload(_fitting_scene(
            layout="timeline",
            events=[{"time": "7月", "label": "資金回流", "detail": "7"},
                    {"time": "8月", "label": "量能跟上", "detail": "現貨跟進"}],
        ), 0)
    assert "孤數字" in str(excinfo.value)
    # 對照：time 欄位「7月」是合法時間標記，detail 有內容時應通過。
    validate_scene_payload(_fitting_scene(
        layout="timeline",
        events=[{"time": "7月", "label": "資金回流", "detail": "ETF轉正"},
                {"time": "8月", "label": "量能跟上", "detail": "現貨跟進"}],
    ), 0)


def test_validate_scene_payload_rejects_overlong_title():
    """標題超過 48 字在 plan 層就被攔下（TSX clean(48) 會靜默切掉）。"""
    from media.card_text_budget import CardTextBudgetError, validate_scene_payload

    with pytest.raises(CardTextBudgetError) as excinfo:
        validate_scene_payload(_fitting_scene(
            title="非常長的投影片標題" * 6,
        ), 0)
    assert "48" in str(excinfo.value)


def test_validate_scene_payload_rejects_truncated_overlay_text():
    """疊層計畫裡被靜默截斷的文字（truncated）同樣在 plan 層被攔下。

    注意：_stack_blocks 在文字排不下時是「整點刪掉」而非截斷，所以此處以
    build_overlay_plan 的標題路徑觸發 truncated——90 字標題在最小字級仍
    超過 2 行，fit_text 回傳 truncated=True，telemetry 轉成
    overlay_text_truncated  finding，驗證直接 raising。
    """
    from media.card_text_budget import CardTextBudgetError, validate_scene_payload
    from media.slide_overlay_plan import build_overlay_plan

    overlay = build_overlay_plan(
        title="非常長的投影片標題" * 10,
        points=["資金回流市場", "ETF淨流入轉正"], body="測試內文。",
        duration=12.0, media_role="broll",
    )
    assert overlay["truncatedCount"] == 1
    payload = {
        "title": "測試標題", "layout": "evidence", "mediaRole": "broll",
        "overlay": overlay, "body": "測試內文。",
    }
    with pytest.raises(CardTextBudgetError) as excinfo:
        validate_scene_payload(payload, 0)
    assert "truncated" in str(excinfo.value)


def test_scene_payload_rejects_overlong_title_before_render():
    """_scene_payload 在組 payload 時就對 >48 字標題 raising，不送 TSX。"""
    from media.card_text_budget import CardTextBudgetError
    from media.revideo_renderer import _scene_payload

    with pytest.raises(CardTextBudgetError):
        _scene_payload({
            "title": "非常長的投影片標題" * 6,
            "layout": "evidence",
        }, 8.0)


# ---------------------------------------------------------------- 預檢閘門
def test_render_preflight_repairs_overflow_before_node(monkeypatch, tmp_path):
    """render_revideo_slide 在呼叫 node 之前先修復超長文案（不浪費一次 render
    在已知會 throw 的 payload 上）；修復後才走到 node。

    run 49124385830 教訓：單張超預算不應終止整輪，舊版「預檢攔截即拋錯」
    已由降級（修復／跳過單張）取代。直接呼叫 validate_scene_payload 仍會
    raising（舊入口行為不變）；render 入口則修復後繼續。
    """
    import subprocess as stdlib_subprocess

    import media.revideo_renderer as renderer
    from media.card_text_budget import CardTextBudgetError, validate_scene_payload

    # 舊入口：同一份超長文案仍被攔下（fail-loud 的 plan 層檢查還在）。
    scene = _fitting_scene(
        quote="這是一段用來驗證 Evidence 引文自動換行與文字區域配置的內容。" * 3)
    with pytest.raises(CardTextBudgetError):
        validate_scene_payload(
            renderer._scene_payload(scene, 2.0, None, None, "native"), 0)

    calls = []
    monkeypatch.setattr(renderer, "_ensure_node_modules", lambda _root: None)

    def fake_run(*args, **kwargs):
        calls.append(args[0])
        if args[0][0] == "npm":
            # render_revideo_slide 在 node 之前先取全域 npm root（設 NODE_PATH）。
            return stdlib_subprocess.CompletedProcess(args[0], 0, "/usr/lib/node_modules\n", "")
        if args[0][0] == "node":
            # 送進 node 的必須是修復後、符合預算的 payload。
            with open(args[0][2], encoding="utf-8") as payload_file:
                payload = json.load(payload_file)
            validate_scene_payload(payload["scene"], 0)
            raise stdlib_subprocess.CalledProcessError(1, args[0], "simulated node failure")
        raise AssertionError("unexpected subprocess call: %r" % (args,))

    monkeypatch.setattr(renderer.subprocess, "run", fake_run)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(stdlib_subprocess.CalledProcessError):
        renderer.render_revideo_slide(scene, 2.0, None, str(tmp_path / "p1.mp4"), 0,
                                      frame_count=60)
    assert any(call[0] == "node" for call in calls), (
        "修復後的 payload 應走到 node render，實際呼叫：{}".format(calls))


def test_render_preflight_passes_fitting_copy_to_node(monkeypatch, tmp_path):
    """符合預算的文案順利通過預檢、走到 node render（不要誤擋正常文案）。"""
    import subprocess as stdlib_subprocess

    import media.revideo_renderer as renderer

    calls = []
    monkeypatch.setattr(renderer, "_ensure_node_modules", lambda _root: None)

    def fake_run(*args, **kwargs):
        calls.append(args[0])
        if args[0][0] == "npm":
            # render_revideo_slide 在 node 之前先取全域 npm root（設 NODE_PATH）。
            return stdlib_subprocess.CompletedProcess(args[0], 0, "/usr/lib/node_modules\n", "")
        raise stdlib_subprocess.CalledProcessError(1, args[0], "simulated node failure")

    monkeypatch.setattr(renderer.subprocess, "run", fake_run)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(stdlib_subprocess.CalledProcessError):
        renderer.render_revideo_slide(_fitting_scene(), 2.0, None,
                                      str(tmp_path / "p1.mp4"), 0, frame_count=60)
    node_calls = [call for call in calls if call[0] == "node"]
    assert node_calls and "render.mjs" in node_calls[0][1], (
        f"符合預算的文案應走到 node render，實際呼叫：{calls}"
    )


# ---------------------------------------------------------------- TSX fail-loud 仍在
@pytest.fixture(scope="module")
def fail_loud_self_test():
    result = subprocess.run(
        [sys.executable, FAIL_LOUD_SCRIPT, "--self-test"],
        capture_output=True, text=True, timeout=300, cwd=REPO_ROOT,
    )
    return result


def test_overlong_copy_still_throws_in_real_tsx(fail_loud_self_test):
    """同一份超長文案硬送 render 會 throw：以無瀏覽器 harness 執行真實
    episode.tsx 證明 fail-loud 仍在（15/15：每種版型符合預算通過、超長拋錯）。

    本地完整 Revideo render 因沙盒 Chromium 連不上 Vite server（localhost:9000）
    而無法執行；場景設定階段（所有文案預算拋錯發生處）是同步純計算，
    harness 執行的是同一份轉譯後的 TSX，不需要瀏覽器。
    """
    if "找不到 tsc" in (fail_loud_self_test.stdout + fail_loud_self_test.stderr):
        pytest.skip("tsc (TypeScript compiler) not installed in this environment")
    assert fail_loud_self_test.returncode == 0, (
        "fail-loud 自測未通過：\n" + fail_loud_self_test.stdout + fail_loud_self_test.stderr
    )
    assert "15/15 cases passed" in fail_loud_self_test.stdout


# ---------------------------------------------------------------- 標題用詞對照
def test_title_term_check_flags_verdict_case():
    """驗收項目 6 的 slide 13 案例：標題「自動化貨幣」vs 章節「AI貨幣」應被標出。"""
    from media.card_text_budget import check_title_term_consistency

    missing = check_title_term_consistency(
        "自動化貨幣", "AI貨幣、DeFi信任與監管動作\nArmstrong：加密將成AI首選貨幣")
    assert "自動" in missing and "動化" in missing
    # 用詞一致時不應標出。
    assert check_title_term_consistency(
        "AI貨幣、DeFi信任與監管動作", "AI貨幣、DeFi信任與監管動作") == []


def test_overlay_plan_hero_metric_label_not_cut_mid_number():
    """hero metric 標籤不得從數字中間切開（_extract_hero_metric 的詞邊界修正）。

    回歸案例：舊版以 [,;:] 分詞，把「47,795」的千分位逗點當分隔符，標籤剩
    「795美元起漲單週淨流入」；修正後分詞只用中文標點與空白，長詞改取末尾
    並把起點推到詞邊界。
    """
    from media.slide_overlay_plan import _extract_hero_metric

    metric = _extract_hero_metric(
        "比特幣ETF終結六週流出", [],
        "比特幣價格從47,795美元起漲單週淨流入5.71億美元")
    assert metric is not None
    assert metric["value"] == "5.71億美元"
    assert "795" not in metric["label"] and "9,795" not in metric["label"], (
        f"標籤從數字中間切開：{metric['label']!r}")
    assert metric["label"] == "美元起漲單週淨流入"
    # 正常案例：標籤取數字前面最近的完整詞。
    metric = _extract_hero_metric(
        "比特幣ETF終結六週流出", [], "單週淨流入5.71億美元創下新高")
    assert metric is not None
    assert metric["value"] == "5.71億美元"
    assert metric["label"] == "單週淨流入"
