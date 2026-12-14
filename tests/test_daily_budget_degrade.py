"""Regression tests for the run-49124385830 zero-output failure.

Run 49124385830 died 104s in at the Revideo smoke test:
`CardTextBudgetError: 第 14 張投影片文案超出 42px 預算：low_contrast_count:3`
— a single slide's budget failure terminated the whole workflow, 0/14 output.

These tests prove, with the REAL 2026-12-13 script (visual_slides, 14 slides),
that the render path now continues:
  * slide 14 (conclusion) passes the budget directly after the bright-safe
    metric accent fix (no repair needed);
  * the other previously-failing slides (1, 2, 5, 6, 7, 11) pass through the
    repair ladder (shorten / switch layout) instead of crashing the run;
  * the old entry (validate_scene_payload) still raises on an over-budget
    payload, while the new entry (_validate_or_repair_payload) returns a
    renderable payload — old fails, new passes, same payload.

The 14 slides are embedded so the test also runs on the GitHub runner
(where the agent-workspace cache file does not exist); when the real cache
file is present it is used instead.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import presentation
import script_writer
from media.card_text_budget import (
    CardTextBudgetError,
    SlideBudgetSkipped,
    repair_scene_payload,
    validate_scene_payload,
)
from media.revideo_renderer import _scene_payload, _validate_or_repair_payload

REAL_SCRIPT_PATH = (
    Path.home() / "workspace" / "goals" / "goal" / "hidden_files"
    / "cache_last_script-2026-12-13.json"
)

# 2026-12-13 真實劇本 visual_slides（title／body），供 runner 環境使用；
# 本機有 cache_last_script-2026-12-13.json 時優先讀真實檔案。
EMBEDDED_SLIDES = [
    ("比特幣站回47,795美元", "BTC 47,795美元（+2.82%）\n一週漲約13.6%\n上週末低點約41,300美元"),
    ("週五跌破46,000美元又收回", "週五一度跌破46,000美元\n聯準會週三升息一碼\n週末收復47,795美元"),
    ("恐懼貪婪指數7：極度恐懼", "恐懼貪婪指數 7（極度恐懼）\n昨天 5（極度恐懼）\n價格漲、情緒還在怕"),
    ("比特幣ETF終結六週流出", "上週淨流入 5.709億美元\n終結六週流出（共77.8億美元）\n10月23日那週以來首次轉正"),
    ("錢週一到週三進、週四週五出", "週一 +2.139億美元\n週二 +4.181億美元（10月21日以來最大單日）\n週三 +1.771億美元｜週四、週五回吐"),
    ("以太幣ETF連11週流出", "上週淨流出 2,180萬美元\n連續第11週流出（史上最長）\nETH 1,463美元（+1.84%）"),
    ("XRP、SOL、ZEC的ETF也失血", "XRP ETF -3,170萬美元\nSOL ETF -1,480萬美元\n整體加密ETF +4.933億美元"),
    ("Ledger漏洞：舊版App恐洩私鑰", "舊版比特幣App（2.6.0以前）\nTaproot（bc1p）私鑰有外洩風險\n約1,211枚比特幣曝險"),
    ("中招了怎麼辦：更新再搬幣", "第一步：更新到 2.6.0 版\n第二步：搬到新助記詞或 bc1q 地址\n助記詞本身未受影響"),
    ("Hylo十二秒被搬走520萬美元", "Solana協議Hylo遭閃電貸攻擊\n12秒、11筆交易、損失約986萬美元\n駭客獲利520萬美元"),
    ("七月審計早就警告過", "審計公司Accretion七月已警告\nHylo認了問題、沒有修\n10%白帽懸賞、48小時期限"),
    ("量子陰影與三萬美元預言", "Zcash測試網啟用抗量子簽名\nScaramucci：BTC或跌至三萬美元區間\nETF資金回流 vs 看空預言"),
    ("AI貨幣、DeFi信任與監管動作", "Armstrong：加密將成AI首選貨幣\nWaller：DeFi逃不掉信任問題\n美議員提案阻擋CFTC預測市場框架"),
    ("今日結論：錢回來了，怕還在", "BTC ETF +5.709億美元回流\nETH ETF 連11週流出\n保管與協議風險是真金白銀"),
]

DAILY_ALIASES = {
    "impact_quote": "quote_impact",
    "quote_impact": "quote_impact",
    "versus_clash": "versus_split",
    "versus_split": "versus_split",
    "timeline_steps": "timeline",
    "timeline": "timeline",
    "timeline_visual": "timeline",
    "process_flow": "process_flow",
    "bar_comparison": "bar_comparison",
    "metric_spotlight": "metric_spotlight",
    "metric_cards": "metric_cards",
    "news_highlight": "news_highlight",
}
STORY_HINT = {
    "process_flow": "process_flow",
    "timeline_steps": "timeline",
    "timeline_visual": "timeline",
    "versus_clash": "versus_clash",
    "versus_split": "versus_clash",
    "impact_quote": "impact_quote",
    "quote_impact": "impact_quote",
    "chart_spotlight": "chart_spotlight",
    "bar_comparison": "bar_comparison",
    "metric_spotlight": "metric_spotlight",
    "metric_cards": "metric_cards",
    "news_highlight": "news_highlight",
}


def load_real_slides():
    """真實劇本優先（本機 cache 檔），否則用內嵌的 14 張。"""
    if REAL_SCRIPT_PATH.is_file():
        data = json.loads(REAL_SCRIPT_PATH.read_text(encoding="utf-8"))
        slides = data.get("visual_slides") or []
        if len(slides) == 14:
            return [(s.get("title") or "", s.get("body") or "") for s in slides]
    return list(EMBEDDED_SLIDES)


def build_slide_data(slides, idx, prev_resolved_layout, prev_render_layout, prev_branch):
    """鏡像 media/main_renderer.render_main_video 的逐頁版型鏈：
    assign_daily_layout → alternate_daily_layout → synthesize_visual_elements
    → story_* 推導 → resolve_episode_branch → slide_data。
    （主迴圈本體需 TTS／音訊／B-roll，無法在單元測試呼叫；此處走同一組
    真實函式與同一順序，驗的是預算 gate 的輸入。）"""
    title_raw, body_raw = slides[idx - 1]
    title = presentation.display_text(script_writer.clean_slide_title(title_raw or "分鏡 {}".format(idx)))
    body = presentation.display_text(body_raw or "")
    semantic = presentation.assign_daily_layout(
        {"title": title, "body": body, "chart": None, "role": ""}, idx - 1)
    layout = semantic
    if layout == prev_resolved_layout or layout == prev_render_layout:
        layout = presentation.alternate_daily_layout(
            {"title": title, "body": body, "chart": None}, layout)
    visual_elements = presentation.synthesize_visual_elements(layout, title, body, {})
    story_lines = [line.strip() for line in body.splitlines() if line.strip()]
    story_flow_steps, story_metrics, story_chart = [], [], None
    if isinstance(visual_elements, dict):
        for step in (visual_elements.get("steps") or []):
            if isinstance(step, dict):
                label = str(step.get("label") or step.get("title") or "").strip()
                detail = str(step.get("detail") or step.get("body") or "").strip()
                story_flow_steps.append((label + "：" if label else "") + detail if detail else label)
            elif str(step).strip():
                story_flow_steps.append(str(step).strip())
    if layout in {"metric_spotlight", "metric_cards"}:
        if layout == "metric_spotlight":
            label = str(visual_elements.get("label") or "").strip()
            value = str(visual_elements.get("value") or "").strip()
            detail = str(visual_elements.get("context") or "").strip()
            if label and value:
                story_metrics.append({"label": label, "value": value, "detail": detail})
        else:
            for card in (visual_elements.get("cards") or [])[:4]:
                if not isinstance(card, dict):
                    continue
                label = str(card.get("label") or "").strip()
                value = str(card.get("value") or "").strip()
                detail = "｜".join(part for part in (
                    str(card.get("trend") or "").strip(),
                    str(card.get("detail") or "").strip()) if part)
                if label and value:
                    story_metrics.append({"label": label, "value": value, "detail": detail})
    elif layout == "bar_comparison":
        bars = [item for item in (visual_elements.get("bars") or [])
                if isinstance(item, dict) and item.get("label")
                and isinstance(item.get("numeric_value"), (int, float))]
        if len(bars) >= 2:
            story_chart = {
                "unit": str(bars[0].get("unit") or ""),
                "points": [
                    {"label": str(item["label"]), "value": float(item["numeric_value"])}
                    for item in bars[:4]
                ],
            }
    elif layout in {"timeline", "timeline_steps", "timeline_visual"}:
        events = [item for item in (visual_elements.get("events") or [])
                  if isinstance(item, dict) and item.get("title")]
        if len(events) >= 2:
            story_lines = [
                "｜".join(part for part in (
                    str(item.get("time") or "").strip(),
                    str(item.get("title") or "").strip(),
                    str(item.get("detail") or "").strip()[:54]) if part)
                for item in events[:4]
            ]
    elif layout == "news_highlight":
        story_lines = [line for line in (
            str(visual_elements.get("headline") or "").strip(),
            str(visual_elements.get("excerpt") or "").strip()[:100],
            str(visual_elements.get("takeaway") or "").strip()) if line]
    elif layout in {"quote_impact", "impact_quote"}:
        story_lines = [str(item).strip()
                       for item in (visual_elements.get("supporting_points") or [])
                       if str(item).strip()]
    _temporal = ("時間線", "歷程", "演進", "此前", "隨後", "之後", "同日", "階段")
    _context = title + " " + body
    has_temporal = any(word in _context for word in _temporal) or bool(
        re.search(r"(?:19|20)\d{2}年|\d{1,2}月\d{1,2}日", _context))
    has_contrast = any(word in _context for word in (
        "然而", "但是", "相反", "另一方面", "差異", "比較", "對比", "多空", "利多", "風險"))
    render_layout, render_branch = presentation.resolve_episode_branch(
        str(layout or ""), prev_branch=prev_branch,
        has_chart_points=bool(story_chart and (story_chart.get("points") or [])),
        has_metrics=bool(story_metrics),
        has_flow_steps=len(story_flow_steps) >= 2,
        has_temporal=has_temporal, has_contrast=has_contrast,
        line_count=len(story_lines))
    final_layout = render_layout if render_layout != layout else layout
    slide_data = {
        "big": title, "title": title, "body": body,
        "lines": story_lines, "flow_steps": story_flow_steps,
        "metrics": story_metrics, "chart": story_chart,
        "layout": STORY_HINT.get(final_layout, final_layout),
        "layout_type": DAILY_ALIASES.get(final_layout, ""),
        "visual_elements": visual_elements,
        "visual_direction": {},
        "narrative_role": "",
        "highlights": [line for line in body.splitlines() if line.strip()],
    }
    return slide_data, final_layout, render_branch


def render_path_statuses(slides):
    """14 張真實投影片走真實 render 入口（_scene_payload → 預算預檢／修復），
    回傳每張的 (payload, budget_status, budget_actions)。"""
    prev_resolved = prev_render = prev_branch = None
    results = []
    for idx in range(1, len(slides) + 1):
        slide_data, final_layout, branch = build_slide_data(
            slides, idx, prev_resolved, prev_render, prev_branch)
        prev_resolved = final_layout
        prev_render = final_layout
        prev_branch = branch
        payload = _scene_payload(slide_data, 30.0, None, [], "native")
        repaired, status, actions = _validate_or_repair_payload(payload, idx - 1)
        results.append((repaired, status, actions))
    return results


class TestRealScriptBudgetDegrade:
    def test_all_14_real_slides_produce_renderable_payload(self):
        """14 張真實投影片：沒有一張能再終止 render（舊程式 7 張直接 raising）。"""
        slides = load_real_slides()
        assert len(slides) == 14
        results = render_path_statuses(slides)
        assert len(results) == 14
        for idx, (payload, status, actions) in enumerate(results, 1):
            assert payload is not None, "slide {} 未產出 payload".format(idx)
            assert status in ("ok", "repaired"), "slide {} status={}".format(idx, status)
            # 修復後的 payload 必須真正通過預算（不是放水）。
            validate_scene_payload(payload, idx - 1)

    def test_conclusion_slide_14_passes_directly_without_repair(self):
        """結論投影片（visual_slides[13]）：亮底安全色修復後直接通過，不靠修復梯子。"""
        slides = load_real_slides()
        assert slides[13][0] == "今日結論：錢回來了，怕還在"
        results = render_path_statuses(slides)
        payload, status, actions = results[13]
        assert status == "ok", "slide 14 仍需修復：{}".format(actions)
        assert payload.get("layout") in ("metric_spotlight", "metric_cards")
        validate_scene_payload(payload, 13)

    def test_previously_failing_slides_now_render(self):
        """第五輪原生路徑失敗的 1／2／5／6／7／11 張：現在都能產出可渲染 payload。"""
        slides = load_real_slides()
        results = render_path_statuses(slides)
        for idx in (1, 2, 5, 6, 7, 11):
            payload, status, actions = results[idx - 1]
            assert payload is not None and status in ("ok", "repaired"), (
                "slide {} 仍失敗：{}".format(idx, actions))
            validate_scene_payload(payload, idx - 1)

    def test_smoke_data_fixture_passes_directly(self):
        """run 49124385830 的致命 fixture（3 張 metric 卡）：亮底安全色後直接通過。"""
        scene = {
            "title": "穩定幣市場觀察重點",
            "layout": "data",
            "visual_elements": {
                "cards": [
                    {"label": "供應規模", "value": "US$180B", "detail": "觀察整體市場容量"},
                    {"label": "鏈上流動", "value": "持續追蹤", "detail": "比較主要公鏈變化"},
                    {"label": "風險指標", "value": "儲備透明度", "detail": "核對發行方公開資訊"},
                ],
            },
        }
        payload = _scene_payload(scene, 2.0, None, None, "native")
        repaired, status, actions = _validate_or_repair_payload(payload, 13)
        assert status == "ok", "data fixture 仍需修復：{}".format(actions)
        validate_scene_payload(repaired, 13)

    def test_bright_safe_metric_accents_pass_on_bright_and_dark_cards(self):
        """三個亮底安全色在亮底與深底卡片上都 ≥4.5（舊色在亮底 4.46／3.91／2.98）。"""
        from media.slide_layout_telemetry import (
            BRIGHT_CARD, BRIGHT_CARD_TEXT_ACCENTS, DARK_CARD, _contrast,
        )

        for old, new in BRIGHT_CARD_TEXT_ACCENTS.items():
            assert _contrast(old, BRIGHT_CARD) < 4.5, "舊色 {} 在亮底竟已通過".format(old)
            assert _contrast(new, BRIGHT_CARD) >= 4.5, "新色 {} 亮底對比不足".format(new)
            assert _contrast(new, DARK_CARD) >= 4.5, "新色 {} 深底對比不足".format(new)


class TestOldVsNewBudgetGate:
    """舊程式對照：同一份超預算 payload，舊入口 raising、新入口修復後通過。"""

    def _over_budget_evidence_payload(self):
        scene = {
            "title": "週五跌破46,000美元又收回",
            "layout": "news_highlight",
            "lines": ["週五一度跌破46,000美元", "聯準會週三升息一碼", "週末收復47,795美元"],
            "highlights": ["週五一度跌破46,000美元", "聯準會週三升息一碼", "週末收復47,795美元"],
            "visual_elements": {"label": "週五跌破", "value": "46,000美元", "context": "聯準會升息"},
        }
        return _scene_payload(scene, 30.0, None, [], "native")

    def test_old_entry_raises_new_entry_repairs(self):
        payload = self._over_budget_evidence_payload()
        with pytest.raises(CardTextBudgetError):
            validate_scene_payload(payload, 1)
        repaired, status, actions = _validate_or_repair_payload(payload, 1)
        assert status == "repaired"
        assert actions, "修復應記錄動作"
        validate_scene_payload(repaired, 1)

    def test_repair_shortens_evidence_support_but_keeps_layout(self):
        payload = self._over_budget_evidence_payload()
        repaired, actions = repair_scene_payload(payload, 1)
        assert repaired is not None
        assert repaired.get("layout") in ("news_highlight", "evidence", "quote")
        validate_scene_payload(repaired, 1)

    def test_repair_shortens_metric_sub_overflow(self):
        payload = {
            "title": "錢週一到週三進、週四週五出", "layout": "metric_cards",
            "mediaRole": "native", "brightCard": True, "duration": 30.0,
            "cards": [
                {"label": "週一", "value": "+2.139億美元", "detail": ""},
                {"label": "週二 （10月21日以來最大單日）", "value": "+4.181億美元",
                 "detail": "10月21日以來最大單日"},
                {"label": "週三", "value": "+1.771億美元", "detail": "週四、週五回吐"},
            ],
        }
        with pytest.raises(CardTextBudgetError):
            validate_scene_payload(payload, 4)
        repaired, status, actions = _validate_or_repair_payload(payload, 4)
        assert status == "repaired"
        validate_scene_payload(repaired, 4)

    def test_repair_truncates_overlong_title(self):
        payload = {
            "title": "非常長的投影片標題，超過四十八個字會被靜靜切掉所以必須在計畫層攔下來，"
                     "這句話就是要故意寫得很長很長很長",
            "layout": "quote", "mediaRole": "native", "brightCard": True,
            "duration": 30.0, "body": "簡短內文",
        }
        assert len(payload["title"]) > 48
        with pytest.raises(CardTextBudgetError):
            validate_scene_payload(payload, 0)
        repaired, status, actions = _validate_or_repair_payload(payload, 0)
        assert status == "repaired"
        assert len(repaired["title"]) <= 48
        validate_scene_payload(repaired, 0)

    def test_repair_switches_to_quote_when_shortening_cannot_fix(self):
        """缺內容無法靠縮短解決：comparison 只有一邊，換 quote 版型後通過。"""
        payload = {
            "title": "對比測試", "layout": "comparison",
            "mediaRole": "native", "brightCard": True, "duration": 30.0,
            "left": ["只有左邊"], "right": [],
            "body": "左邊有內容，右邊是空的",
        }
        with pytest.raises(CardTextBudgetError):
            validate_scene_payload(payload, 0)
        repaired, status, actions = _validate_or_repair_payload(payload, 0)
        assert status == "repaired"
        assert repaired.get("layout") == "quote"
        validate_scene_payload(repaired, 0)

    def test_shortening_never_splits_number_and_unit(self):
        """修復截短絕不在數字／數字＋單位中間切（slide 5 曾切出「+4.18」）。"""
        from media.card_text_budget import _shorten_at_clause

        assert _shorten_at_clause(
            "週二 +4.181億美元（10月21日以來最大單日）", 8) == "週二"
        assert _shorten_at_clause(
            "週二 +4.181億美元（10月21日以來最大單日）", 12) == "週二 +4.181億美元"
        assert "+4.18" not in _shorten_at_clause("週二 +4.181億美元", 8)

    def test_unfixable_payload_returns_none(self, monkeypatch):
        """修復梯子全數失敗時回傳 (None, actions)，由呼叫端跳過單張。"""
        import media.card_text_budget as budget

        monkeypatch.setattr(
            budget, "_payload_issues",
            lambda scene, slide_index=0: (["always_broken"], {"layout": "quote"}))
        repaired, actions = repair_scene_payload(
            {"title": "測試", "layout": "quote", "mediaRole": "native"}, 0)
        assert repaired is None
        assert actions


class TestSlideBudgetPlaceholder:
    def test_placeholder_mp4_and_skip_audit_row(self, tmp_path, monkeypatch):
        """佔位影片：1920x1080、正確幀數、無聲；skip audit row 讓主迴圈繼續。"""
        monkeypatch.chdir(tmp_path)
        from media.main_renderer import _write_slide_budget_placeholder

        output = _write_slide_budget_placeholder(
            14, 30.0, 900, "今日結論：錢回來了，怕還在",
            "daily_slide_layout_audit.jsonl", "測試跳過原因")
        assert Path(output).is_file() and Path(output).stat().st_size >= 1024
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height,nb_frames",
             "-of", "json", output],
            check=True, capture_output=True, text=True, timeout=30)
        stream = json.loads(probe.stdout or "{}")["streams"][0]
        assert (int(stream["width"]), int(stream["height"])) == (1920, 1080)
        assert int(stream["nb_frames"]) == 900
        rows = [json.loads(line) for line in
                (tmp_path / "daily_slide_layout_audit.jsonl").read_text(
                    encoding="utf-8").splitlines() if line.strip()]
        assert len(rows) == 1
        row = rows[0]
        assert row["slide"] == 14
        assert row["budget_status"] == "skipped"
        assert row["slide_metadata"]["effective_layout"] == "skipped"
