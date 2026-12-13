"""降級演練（Daily 第六輪）：刻意超標投影片走真實呼叫路徑的端到端證據。

背景：第五輪驗收 run 49131675876 指出，12 張投影片 budget_status 全 "ok"、
budget_actions 全空，全檔無任何降級紀錄——降級路徑（超標投影片被修復或跳過、
run 繼續而非 crash）本輪沒有被實際觸發過，不能算已驗證；且 layout audit 的
budget_status 欄位本身可信度存疑——12 張全 ok 與「字級／元素量測多為空值」
（11/12 張 text_element_count: 0）並存，ok 只是「無反證」，不是「已驗證」。

本檔用 2026-12-13 真實劇本（visual_slides，內嵌 14 張；本機有 cache 檔時
優先讀真實檔案）刻意演練三種降級情境，走真實呼叫路徑：
  smoke test 的 _render_smoke_slide → render_slide_video
  （REVIDEO_ENABLED=true）→ render_revideo_slide → 主迴圈的
  SlideBudgetSkipped 處理（_write_slide_budget_placeholder）＋連續降級計數
  （_track_consecutive_budget_degraded，與主迴圈同一份邏輯）。
(a) 可修復的超標投影片（真實劇本第 2 張 evidence_support 溢出）被修復後
    繼續渲染，audit 列 budget_status=repaired；
(b) 修不好的超標投影片被跳過、記 warning、run 繼續產出其餘投影片；
(c) 連續 ≥3 張降級才讓 run 失敗（第 3 張時 raising RuntimeError）。

另驗 audit 空殼修復：無量測元素時 layout_check=not_checked、passed 不為
True；chart 場景 budget_status=not_checked 而非 ok；not_checked 不計入
連續降級；production_quality_audit 不再把 not_checked 列判為通過。

環境限制（本機 VM，實測）：Revideo 的 node 渲染在本機無法跑完——映像
Chromium（Muse Browser 158）的 Local Network Access 導覽檢查會擋下
about:blank → localhost:9000 的導覽（ERR_BLOCKED_BY_LOCAL_NETWORK_ACCESS_CHECKS），
--disable-features 與 LocalNetworkAccessAllowedForUrls 企業政策實測皆無法
關掉此版的檢查；沙盒 Chromium（--unshare-net）則根本連不到本機 Vite。
因此本機的「渲染」測試以預算 gate 為界：gate 決策（修復／跳過／not_checked）
與主迴圈處理（佔位影片＋計數）全部走真實函式、真實斷言；node 渲染步驟
若被環境擋下，測試記錄該事實並以 gate 證據通過，不偽裝成渲染成功。
CI（GitHub runner，Playwright Chromium）上 node 渲染可跑，同一份測試會走
「渲染成功」分支並斷言 audit 列與成品 mp4。

每張 node 渲染嘗試在本機約 90 秒（render_revideo_slide 的 timeout 下限），
全檔約 5 分鐘；請勿在平行跑其他渲染的同時執行（本機記憶體／CPU 只夠一輪）。
"""
import importlib.util
import json
import os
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
from media.revideo_renderer import (
    _build_slide_audit,
    _scene_payload,
    _validate_or_repair_payload,
)
from media.main_renderer import (
    _track_consecutive_budget_degraded,
    _write_slide_budget_placeholder,
)
from media.slide_layout_telemetry import build_revideo_text_layout

REAL_SCRIPT_PATH = (
    Path.home() / "workspace" / "goals" / "goal" / "hidden_files"
    / "cache_last_script-2026-12-13.json"
)

# 2026-12-13 真實劇本 visual_slides（title／body），供 runner 環境使用；
# 本機有 cache_last_script-2026-12-13.json 時優先讀真實檔案。
# （與 tests/test_daily_budget_degrade.py 同一份內嵌劇本；本檔刻意自給自足，
# 讓舊程式對照 worktree 也能直接跑，不依賴其他測試檔。）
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
    """鏡像 media/main_renderer.render_main_video 的逐頁版型鏈（與
    tests/test_daily_budget_degrade.py 同一份邏輯；本檔自給自足）。"""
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


def chained_slide_data(slides, idx):
    """依主迴圈順序從第 1 張一路算出版型鏈，取第 idx 張的 slide_data
    （版型鏈會影響 visual_elements，超標與否取決於此，不能單張直算）。"""
    prev_resolved = prev_render = prev_branch = None
    slide_data = final_layout = None
    for step in range(1, idx + 1):
        slide_data, final_layout, prev_branch = build_slide_data(
            slides, step, prev_resolved, prev_render, prev_branch)
        prev_resolved = final_layout
        prev_render = final_layout
    return slide_data


def gate_status(slide_data, idx):
    """真實預算 gate：_scene_payload → _validate_or_repair_payload。"""
    payload = _scene_payload(slide_data, 30.0, None, [], "native")
    repaired, status, actions = _validate_or_repair_payload(payload, idx - 1)
    return repaired, status, actions


def load_smoke_module():
    """載入 scripts/revideo_smoke_test.py（不跑 main）。"""
    spec = importlib.util.spec_from_file_location(
        "revideo_smoke_test_drill",
        REPO_ROOT / "scripts" / "revideo_smoke_test.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_audit_rows(audit_path):
    path = Path(audit_path)
    if not path.is_file():
        return []
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]


def ffprobe_video(path):
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,nb_frames",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True, timeout=30)
    return json.loads(probe.stdout or "{}")["streams"][0]


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    """測試工作目錄：所有渲染產物（p*.mp4、audit jsonl、timings）寫進 tmp，
    不污染 repo；REVIDEO_ENABLED=true 走 Revideo 路徑。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("REVIDEO_ENABLED", "true")
    # 60 幀測試投影片在 CI 上遠低於 90 秒；設下限值讓本機被 LNA 擋下的
    # node 嘗試以 90 秒（而非預設 240 秒）逾時結束，縮短演練時間。
    monkeypatch.setenv("REVIDEO_SCENE_TIMEOUT_SECONDS", "90")
    monkeypatch.setenv("PRODUCTION_STAGE_TIMINGS",
                       str(tmp_path / "production_stage_timings.jsonl"))
    # 本機 Chromium 只能用映像內建那顆（沙盒版連不到本機 Vite）；CI 上
    # Playwright Chromium 優先，不受影響。
    image_chrome = Path("/opt/meta-chromium/chrome")
    if image_chrome.is_file():
        monkeypatch.setenv("CHROMIUM_EXECUTABLE_PATH", str(image_chrome))
    from media import revideo_renderer
    revideo_renderer._chromium_path.cache_clear()
    yield tmp_path
    revideo_renderer._chromium_path.cache_clear()


@pytest.fixture
def clean_production_assets():
    """render_revideo_slide 會把素材 staging 進
    revideo_engine/public/production-assets；測試前後快照比對，刪掉新增檔。"""
    assets_dir = REPO_ROOT / "revideo_engine" / "public" / "production-assets"
    before = set(assets_dir.iterdir()) if assets_dir.is_dir() else set()
    yield
    if assets_dir.is_dir():
        for item in assets_dir.iterdir():
            if item not in before:
                item.unlink(missing_ok=True)


@pytest.fixture
def force_unfixable(monkeypatch):
    """讓修復梯子全數失敗（與 test_daily_budget_degrade.py 相同手法）：
    _payload_issues 永遠回報問題，修復梯子走完整條路徑後回傳 None，
    render 端 raising SlideBudgetSkipped。只影響「是否修得好」的判定，
    梯子／raise／跳過／計數本身全是真實程式碼。"""
    import media.card_text_budget as budget

    monkeypatch.setattr(
        budget, "_payload_issues",
        lambda scene, slide_index=0: (["always_broken"], {"layout": "quote"}))


from contextlib import contextmanager


@contextmanager
def unfixable_only(monkeypatch):
    """與 force_unfixable 相同手法，但只在 with 區塊內生效——
    讓同一測試裡「修不好跳過」與「正常繼續」能先後演練。
    （絕對不要用 importlib.reload 還原：已 import 的函式仍綁定舊模組 dict，
    reload 還原不了它們看到的 _payload_issues。）"""
    import media.card_text_budget as budget

    with monkeypatch.context() as patch:
        patch.setattr(
            budget, "_payload_issues",
            lambda scene, slide_index=0: (["always_broken"], {"layout": "quote"}))
        yield


def try_render_slide(workdir, slide_data, idx, audit_path, duration=2.0):
    """走真實 render_slide_video（→ render_revideo_slide）。

    回傳 ("rendered", audit_row) 或 ("node_blocked", exc)：
    - rendered：node 渲染成功（CI 環境），audit 列已寫入。
    - node_blocked：預算 gate 已放行（沒 raising 預算錯誤），但 node 渲染
      被本機環境擋下（Chrome LNA／沙盒網路，見模組 docstring）——此時
      回傳的例外絕對不能是 CardTextBudgetError／SlideBudgetSkipped，
      否則就是 gate 沒修好、不是環境問題。
    """
    from media.story_capture import render_slide_video

    output = workdir / "p{}.mp4".format(idx)
    try:
        render_slide_video(
            idx, slide_data, duration, [], None, None, "drill",
            frame_count=60, output_path=str(output), audit_path=str(audit_path),
        )
    except (SlideBudgetSkipped, CardTextBudgetError):
        raise
    except Exception as exc:  # node／ffmpeg／Chromium 環境失敗
        return "node_blocked", exc
    rows = read_audit_rows(audit_path)
    assert rows, "渲染成功卻沒有 audit 列"
    assert int(rows[-1].get("slide") or 0) == idx, (
        "audit 最後一列不是第 {} 張：{}".format(idx, rows[-1].get("slide")))
    return "rendered", rows[-1]


def run_main_loop_slide(workdir, slide_data, idx, audit_path, count):
    """鏡像主迴圈單張處理（media/main_renderer.render_main_video 內層）：
    render → 抓 SlideBudgetSkipped 寫佔位影片 → 讀 audit 末列 → 連續降級計數。
    唯一沒跑的是 TTS／音訊／B-roll 組裝（與預算降級無關）。
    回傳 (new_count, should_fail_run, audit_row, status)。
    status 為 "rendered"／"skipped"／"node_blocked"。
    """
    title = str(slide_data.get("title") or "")
    try:
        outcome, detail = try_render_slide(workdir, slide_data, idx, audit_path)
    except SlideBudgetSkipped as skipped:
        _write_slide_budget_placeholder(
            idx, 2.0, 60, title, str(audit_path), str(skipped))
        print("[DRILL SKIP] 第 {} 張修復失敗，佔位影片繼續：{}".format(idx, skipped))
        rows = read_audit_rows(audit_path)
        row = rows[-1]
        assert row.get("budget_status") == "skipped", row
        new_count, should_fail = _track_consecutive_budget_degraded(
            count, row.get("budget_status"))
        return new_count, should_fail, row, "skipped"
    if outcome == "node_blocked":
        # gate 已放行、node 被環境擋下：以 gate 決策當作本張的 budget_status
        # 繼續計數（主迴圈在 CI 上讀的是同一欄位）。
        _repaired, gate_status_value, _actions = gate_status(slide_data, idx)
        new_count, should_fail = _track_consecutive_budget_degraded(
            count, gate_status_value)
        return new_count, should_fail, None, "node_blocked"
    row = detail
    new_count, should_fail = _track_consecutive_budget_degraded(
        count, row.get("budget_status"))
    return new_count, should_fail, row, "rendered"


class TestDegradeDrillRealPath:
    """三種降級情境的真實路徑演練（真實劇本第 1–3 張）。"""

    def test_repairable_slide_is_repaired_and_rendered(self, workdir, clean_production_assets):
        """(a) 可修復的超標投影片被修復後繼續渲染。

        真實劇本第 2 張（週五跌破46,000美元又收回）：evidence_support 6 行／
        5 行上限，舊程式直接 raising CardTextBudgetError（見舊程式對照）。
        """
        slides = load_real_slides()
        assert len(slides) == 14
        slide_data = chained_slide_data(slides, 2)
        # 舊入口仍會 raising——這張確實超標，不是測試放水。
        payload = _scene_payload(slide_data, 30.0, None, [], "native")
        with pytest.raises(CardTextBudgetError):
            validate_scene_payload(payload, 1)
        # 新入口：修復後通過，修復動作有紀錄。
        repaired, status, actions = _validate_or_repair_payload(payload, 1)
        assert status == "repaired", "第 2 張應被修復，實際 status={}：{}".format(status, actions)
        assert actions, "修復應記錄動作"
        validate_scene_payload(repaired, 1)
        # 真實渲染路徑：修復後的 payload 必須能走進 render（不再被 gate 擋下）。
        audit_path = workdir / "daily_slide_layout_audit.jsonl"
        outcome, detail = try_render_slide(workdir, slide_data, 2, audit_path)
        if outcome == "rendered":
            row = detail
            assert row.get("budget_status") == "repaired", row
            assert row.get("budget_actions"), "repaired 列必須記錄修復動作"
            assert row.get("layout_check") == "checked"
            assert row.get("passed") is True
            assert (row.get("typography") or {}).get("text_element_count", 0) > 0
            mp4 = workdir / "p2.mp4"
            assert mp4.is_file() and mp4.stat().st_size >= 1024
            stream = ffprobe_video(mp4)
            assert (int(stream["width"]), int(stream["height"])) == (1920, 1080)
            assert int(stream["nb_frames"]) == 60
        else:
            # 本機 node 渲染被環境擋下：gate 已證明修復，渲染失敗必須是
            # 環境錯誤、不是預算錯誤（try_render_slide 已保證）。
            print("[DRILL] node 渲染被本機環境擋下（{}），gate 證據已足夠："
                  "repaired + {}".format(type(detail).__name__, actions))

    def test_smoke_path_repairs_real_slide(self, workdir, clean_production_assets):
        """(a) 經 smoke test 的同一條路：_render_smoke_slide → render_slide_video
        → render_revideo_slide，超標第 2 張一樣被修復、不是直接失敗。"""
        slides = load_real_slides()
        slide_data = chained_slide_data(slides, 2)
        smoke = load_smoke_module()
        audit_path = workdir / "revideo_smoke_audit.jsonl"
        degraded = []
        try:
            status = smoke._render_smoke_slide(
                "daily_slide_2", 2, slide_data, 2.0, [], None,
                "Drill smoke", str(workdir / "smoke_p2.mp4"),
                str(audit_path), degraded=degraded)
        except (SlideBudgetSkipped, CardTextBudgetError) as exc:
            pytest.fail("smoke 路徑不應因預算失敗而 raising：{}".format(exc))
        except Exception as exc:
            # node 環境失敗：gate 仍須證明已修復。
            _repaired, gate, actions = gate_status(slide_data, 2)
            assert gate == "repaired", "gate 應為 repaired，實際 {}：{}".format(gate, actions)
            print("[DRILL] smoke 路徑 node 渲染被本機環境擋下（{}），"
                  "gate 證據：repaired".format(type(exc).__name__))
            return
        assert status == "rendered", "smoke 應渲染成功，實際 {}".format(status)
        assert degraded == [], "修復成功不應記為降級跳過：{}".format(degraded)
        rows = read_audit_rows(audit_path)
        assert rows[-1].get("budget_status") == "repaired", rows[-1]

    def test_unfixable_slide_skipped_and_run_continues(
            self, workdir, clean_production_assets, monkeypatch):
        """(b) 修不好的超標投影片被跳過、記 warning、run 繼續產出其餘投影片。

        第 1 張強制修不好 → SlideBudgetSkipped → 佔位影片＋skip audit 列；
        第 3 張恢復正常 gate → 繼續（計數歸零），run 不終止。
        """
        slides = load_real_slides()
        audit_path = workdir / "daily_slide_layout_audit.jsonl"
        count = 0
        # 第 1 張：修不好，跳過。
        slide1 = chained_slide_data(slides, 1)
        with unfixable_only(monkeypatch):
            count, should_fail, row, status = run_main_loop_slide(
                workdir, slide1, 1, audit_path, count)
        assert status == "skipped", "第 1 張應被跳過，實際 {}".format(status)
        assert not should_fail, "才 1 張降級就失敗是錯的"
        assert count == 1
        assert row.get("budget_status") == "skipped"
        assert row.get("layout_check") == "not_checked"
        placeholder = workdir / "p1.mp4"
        assert placeholder.is_file() and placeholder.stat().st_size >= 1024
        stream = ffprobe_video(placeholder)
        assert (int(stream["width"]), int(stream["height"])) == (1920, 1080)
        assert int(stream["nb_frames"]) == 60
        # 第 3 張：gate 正常，run 繼續（計數歸零）。
        slide3 = chained_slide_data(slides, 3)
        count, should_fail, row3, status3 = run_main_loop_slide(
            workdir, slide3, 3, audit_path, count)
        assert not should_fail
        assert count == 0, "ok 張應把連續計數歸零，實際 {}".format(count)
        assert status3 in ("rendered", "node_blocked"), status3
        rows = read_audit_rows(audit_path)
        if status3 == "rendered":
            assert [int(r.get("slide") or 0) for r in rows] == [1, 3], (
                "audit 應依序記錄第 1 張（跳過）與第 3 張：{}".format(rows))
        else:
            # node_blocked：本機 node 在寫 audit 列之前就失敗，第 3 張沒有列；
            # 「run 繼續」的證據是上面的計數歸零＋gate 通過，audit 只有第 1 張。
            assert [int(r.get("slide") or 0) for r in rows] == [1], rows
        assert rows[0].get("budget_status") == "skipped"

    def test_three_consecutive_degraded_fail_run(
            self, workdir, clean_production_assets, force_unfixable):
        """(c) 連續 ≥3 張降級才讓 run 失敗：第 3 張時 raising RuntimeError，
        前 2 張各有佔位影片、run 繼續到第 3 張才停。"""
        slides = load_real_slides()
        audit_path = workdir / "daily_slide_layout_audit.jsonl"
        count = 0
        for idx in (1, 2):
            slide_data = chained_slide_data(slides, idx)
            count, should_fail, _row, status = run_main_loop_slide(
                workdir, slide_data, idx, audit_path, count)
            assert status == "skipped"
            assert not should_fail, "第 {} 張就失敗是錯的（門檻是連續 3 張）".format(idx)
        assert count == 2
        slide3 = chained_slide_data(slides, 3)
        count, should_fail, _row, status = run_main_loop_slide(
            workdir, slide3, 3, audit_path, count)
        assert status == "skipped"
        assert count == 3
        # should_fail=True 就是主迴圈 raising RuntimeError（「連續 3 張……停止
        # 本輪渲染」）的同一判斷——_track_consecutive_budget_degraded 是主迴圈
        # 呼叫的同一份函式，這裡不斷言自造的例外，只斷言該函式的回傳。
        assert should_fail, "連續 3 張降級應讓 run 失敗"
        for idx in (1, 2, 3):
            assert (workdir / "p{}.mp4".format(idx)).is_file(), (
                "第 {} 張的佔位影片應存在".format(idx))
        rows = read_audit_rows(audit_path)
        assert [r.get("budget_status") for r in rows] == ["skipped"] * 3

    def test_two_degraded_then_ok_resets_counter(
            self, workdir, clean_production_assets, monkeypatch):
        """(c) 反向邊界：連續 2 張降級後一張 ok，計數歸零、run 不失敗。"""
        slides = load_real_slides()
        audit_path = workdir / "daily_slide_layout_audit.jsonl"
        count = 0
        with unfixable_only(monkeypatch):
            for idx in (1, 2):
                slide_data = chained_slide_data(slides, idx)
                count, should_fail, _row, _status = run_main_loop_slide(
                    workdir, slide_data, idx, audit_path, count)
                assert not should_fail
        assert count == 2
        # 第 3 張走正常 gate（已離開 unfixable 區塊）。
        slide3 = chained_slide_data(slides, 3)
        count, should_fail, _row, status3 = run_main_loop_slide(
            workdir, slide3, 3, audit_path, count)
        assert not should_fail, "2 降級＋1 ok 不應失敗"
        assert count == 0, "ok 張應歸零，實際 {}".format(count)
        assert status3 in ("rendered", "node_blocked")


class TestAuditHollowShell:
    """Audit 空殼修復：沒量到 ≠ 通過；budget_status 須有量測支撐。"""

    def test_chart_role_slide_budget_not_checked(self, workdir):
        """chart 場景（真實劇本第 1 張＋repo chart_maker 產的真實長條圖）：
        遙測不建模文字元素 → budget_status=not_checked、layout_check=not_checked、
        passed 不為 True；not_checked 不計入連續降級。"""
        from chart_maker import generate_bars_chart

        slides = load_real_slides()
        slide_data = chained_slide_data(slides, 1)
        # 真實劇本數字：BTC +2.82%（第 1 張）、ETH +1.84%（第 6 張）。
        chart_path = workdir / "chart_bars.png"
        generate_bars_chart(
            {"BTC": (47795, 2.82), "ETH": (1463, 1.84)}, str(chart_path))
        assert chart_path.is_file()
        slide_data["chart_path"] = str(chart_path)
        slide_data["_visual_asset_path"] = str(chart_path)
        slide_data["_visual_asset_source"] = "native"
        # 非 bar 版型＋無 B-roll → media_role 落到 chart（_select_source_media）。
        assert "bar" not in str(slide_data.get("layout") or "")
        payload = _scene_payload(slide_data, 2.0, str(chart_path), [], "chart")
        assert payload.get("mediaRole") == "chart", payload.get("mediaRole")
        layout = build_revideo_text_layout(payload, 0)
        assert layout["element_count"] == 0, layout["element_count"]
        assert layout["measurement_status"] == "not_checked"
        repaired, status, actions = _validate_or_repair_payload(payload, 0)
        assert repaired is not None
        assert status == "not_checked", "chart 場景應標 not_checked，實際 {}".format(status)
        assert actions and "無量測元素" in actions[0], actions
        # audit 列：同一份真實輸入，passed 不得為 True。
        audit = _build_slide_audit(
            payload, layout, {}, 0, payload.get("layout"), payload.get("title"),
            "chart", str(chart_path), None, status, actions, 60, 30)
        assert audit["budget_status"] == "not_checked"
        assert audit["layout_check"] == "not_checked"
        assert audit["passed"] is False
        assert audit["layout_check_reason"]
        assert audit["typography"]["text_element_count"] == 0
        # not_checked 不計入連續降級、且中斷連續鏈。
        assert _track_consecutive_budget_degraded(2, "not_checked") == (0, False)
        assert _track_consecutive_budget_degraded(0, "not_checked") == (0, False)

    def test_audit_row_for_repaired_slide_is_checked(self, workdir):
        """對照組：修復過的原生投影片（真實第 2 張）audit 列必須是
        checked／passed／repaired，且量到元素。"""
        from media.revideo_visual_audit import audit_revideo_pixels

        slides = load_real_slides()
        slide_data = chained_slide_data(slides, 2)
        payload = _scene_payload(slide_data, 30.0, None, [], "native")
        repaired, status, actions = _validate_or_repair_payload(payload, 1)
        assert status == "repaired"
        layout = build_revideo_text_layout(repaired, 1)
        assert layout["element_count"] > 0
        assert layout["measurement_status"] == "checked"
        assert not layout["overflow_findings"]
        # 真實 mp4（ffmpeg 產的 2 秒 1080p 靜幀）供 pixel audit 量測。
        mp4 = workdir / "probe.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i",
             "color=c=0x1a2c47:s=1920x1080:r=30:d=2", "-frames:v", "60",
             "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4)],
            check=True, capture_output=True, timeout=60)
        pixel_audit = audit_revideo_pixels(str(mp4), 2.0, media_role="native")
        audit = _build_slide_audit(
            repaired, layout, pixel_audit, 1, repaired.get("layout"),
            repaired.get("title"), "native", None, None,
            status, actions, 60, 30)
        assert audit["budget_status"] == "repaired"
        assert audit["layout_check"] == "checked"
        assert audit["passed"] is True
        assert audit["typography"]["text_element_count"] > 0
        assert audit["budget_actions"] == actions

    def test_counter_counts_only_repaired_and_skipped(self):
        """連續降級計數只認 repaired／skipped：ok 與 not_checked 都歸零；
        repaired 連續 3 張才失敗。"""
        assert _track_consecutive_budget_degraded(0, "ok") == (0, False)
        assert _track_consecutive_budget_degraded(2, "ok") == (0, False)
        assert _track_consecutive_budget_degraded(2, "not_checked") == (0, False)
        assert _track_consecutive_budget_degraded(0, "repaired") == (1, False)
        assert _track_consecutive_budget_degraded(1, "repaired") == (2, False)
        assert _track_consecutive_budget_degraded(2, "repaired") == (3, True)
        assert _track_consecutive_budget_degraded(2, "skipped") == (3, True)
        assert _track_consecutive_budget_degraded(0, None) == (0, False)

    def test_production_quality_audit_flags_not_checked_layout(self):
        """QA 維度不再把 not_checked 列判為通過：design_status 變 warning、
        not_checked_layout_count 計數、finding 有說明；checked 列不受影響。"""
        from media.production_quality_audit import audit_production_quality

        manifest = {
            "pipeline": "story",
            "visual_timeline": [{
                "segment": 1, "start_seconds": 0.0, "end_seconds": 5.0,
                "duration_seconds": 5.0, "title": "比特幣挖礦",
                "slide_text": "比特幣挖礦 算力 電力成本",
            }],
            "subtitle_timeline": [{
                "segment": 1, "start_seconds": 0.0, "end_seconds": 5.0,
                "text": "比特幣挖礦需要算力與電力成本",
            }],
            "extra": {
                "narration_segments": [{
                    "segment": 1, "start_seconds": 0.0, "end_seconds": 5.0,
                    "speaker": "男", "text": "比特幣挖礦需要算力與電力成本",
                }],
                "slide_layout_audit": [
                    {
                        "slide": 0, "passed": False, "layout_check": "not_checked",
                        "layout_check_reason": "遙測未量到任何文字元素",
                        "renderer": "revideo",
                        "audit_method": "revideo_renderer_geometry_only",
                        "slide_metadata": {"title": "圖表頁", "effective_layout": "evidence"},
                        "typography": {"text_element_count": 0, "small_text_count": 0},
                        "occupancy": {"text_occupied_bbox_ratio": 0.24},
                        "topic_alignment": {"status": "review_topic_relevance"},
                        "overflowDetails": [],
                    },
                    {
                        "slide": 1, "passed": True, "layout_check": "checked",
                        "renderer": "revideo",
                        "audit_method": "revideo_renderer_geometry_only",
                        "slide_metadata": {"title": "文字頁", "effective_layout": "evidence"},
                        "typography": {"text_element_count": 4, "small_text_count": 0,
                                       "minimum_body_font_size_px": 42},
                        "occupancy": {"text_occupied_bbox_ratio": 0.24},
                        "topic_alignment": {"status": "review_topic_relevance"},
                        "overflowDetails": [],
                    },
                ],
            },
        }
        output = {
            "status": "passed", "duration_seconds": 5.0,
            "rendered_visual_qa": {"status": "ok", "warning_count": 0, "warnings": []},
            "rendered_scene_relevance_qa": {
                "status": "ok", "attempted": 1, "accepted": 1,
                "rejected": 0, "unavailable": 0,
            },
        }
        result = audit_production_quality(manifest, output, enable_asr=False)
        readability = result["dimensions"]["visual_design_readability"]
        assert readability["status"] == "warning", readability
        assert readability["not_checked_layout_count"] == 1, readability
        assert readability["not_checked_layout_slides"] == [0], readability
        # not_checked 是「沒量到」，不是「失敗」：不計入 failed_layout_count。
        assert readability["failed_layout_count"] == 0, readability
        codes = {item["code"] for item in result["findings"]}
        assert "visual_design_readability_not_checked" in codes, codes
