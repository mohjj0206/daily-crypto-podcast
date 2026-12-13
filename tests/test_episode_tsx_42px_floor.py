"""Daily 驗收 item 6：原生場景卡片內文 42px 下限（episode.tsx 聚焦改寫）。

背景：run 49093969374 實測成品幀投影片文字只有 30px，低於 42px 下限。
根因在 episode.tsx：addCard 標題 26–30px、evidence 卡 30/32px、
metric／process／timeline 卡 26–34px；且 slide_layout_telemetry.py 的
small_text 門檻是 <26px，所以 30px 會被認證為合格（假陰性）。
Python 側（疊層計畫）早已有 42px 下限（BODY_FONT_FLOOR_PX），只有
原生卡片分支是寫死小字，Python 補丁修不到。

本檔案測兩層：
1. telemetry 層（不用渲染）：各原生版型的宣告字級 ≥42px、
   small_text_count == 0、超長文案會被標成 overflow（與 TSX 的
   fail-loud 行為對齊）。
2. TSX 原始碼守衛：卡片分支不得出現 <42px 的字級字面量，
   字級擬合必須以 MIN_BODY_FONT_PX = 42 為下限、超長文案拋錯
   而非縮小字級。

小測試先行：本檔案先於改寫撰寫；對照方式為 git stash——
舊程式必須失敗、新程式必須通過。

執行：cd 到工作目錄，PYTHONPATH=. /home/hatch/.venv-test/bin/pytest tests/test_episode_tsx_42px_floor.py -q
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EPISODE_TSX = os.path.join(REPO_ROOT, "revideo_engine", "src", "scenes", "episode.tsx")

BODY_FLOOR_PX = 42


def _layout(scene):
    from media.slide_layout_telemetry import build_revideo_text_layout

    return build_revideo_text_layout(scene, 1)


def _body_elements(layout):
    return [item for item in layout["elements"] if item["role"] != "title"]


def _assert_all_body_text_at_floor(layout, label):
    body = _body_elements(layout)
    assert body, f"{label}：沒有任何內文元素"
    assert layout["small_text_count"] == 0, (
        f"{label}：small_text_count={layout['small_text_count']}，"
        + repr([(item["role"], item["font_size"]) for item in body])
    )
    small = [item for item in body if item["font_size"] < BODY_FLOOR_PX]
    assert not small, f"{label}：低於 42px 的內文：{[(item['role'], item['font_size']) for item in small]}"
    assert not layout["overflow_findings"], f"{label}：溢出：{layout['overflow_findings']}"
    assert not layout["empty_required_content"], f"{label}：缺內容：{layout['empty_required_content']}"
    assert layout["overlap_count"] == 0, f"{label}：重疊：{layout['overlap_pairs']}"


# ---------------------------------------------------------------- 門檻本身
def test_telemetry_small_text_threshold_is_42_not_26():
    """門檻必須是 <42px：41px 的內文要被計為小字，42px 不計。

    舊門檻 <26px 會讓 30px 通過（run 49093969374 的假陰性）。
    用 broll 疊層文字直接注入精確字級，獨立於 TSX 測試門檻本身。
    """
    from media.slide_layout_telemetry import build_revideo_text_layout

    def broll_scene(font_size):
        return {
            "layout": "evidence",
            "title": "測試標題",
            "mediaRole": "broll",
            "overlay": {
                "mode": "beats",
                "composition": "full_bleed",
                "texts": [{
                    "id": "beat0", "kind": "beat", "raw": "測試內文",
                    "text": "測試內文", "x": 0, "y": 0, "width": 800,
                    "height": 100, "fontSize": font_size, "fontWeight": 700,
                    "fill": "#ffffff", "background": "rgba(5,12,23,0.97)",
                    "backgroundSource": "declared_card_fill",
                    "lineHeight": 1.3, "align": "left",
                    "visibleFrom": 0.0, "visibleTo": 2.0,
                }],
                "findings": [],
            },
        }

    below = build_revideo_text_layout(broll_scene(41), 1)
    assert below["small_text_count"] == 1, (
        f"41px 內文未被計為小字：{below['small_text_count']}"
    )
    at_floor = build_revideo_text_layout(broll_scene(42), 1)
    assert at_floor["small_text_count"] == 0, (
        f"42px 內文被誤計為小字：{at_floor['small_text_count']}"
    )


def test_telemetry_threshold_matches_overlay_floor_constant():
    """telemetry 的小字門檻必須與疊層計畫的 BODY_FONT_FLOOR_PX（42）一致，
    單一事實來源，不要兩邊各寫一個數字。"""
    import inspect

    from media import slide_layout_telemetry

    assert slide_layout_telemetry.BODY_FONT_FLOOR_PX == 42
    source = inspect.getsource(slide_layout_telemetry.build_revideo_text_layout)
    assert "BODY_FONT_FLOOR_PX" in source, "telemetry 未使用 BODY_FONT_FLOOR_PX 常數"


# ---------------------------------------------------------------- 各版型宣告字級
def test_bar_chart_labels_at_floor():
    scene = {
        "layout": "bar_comparison", "title": "各公鏈穩定幣供應量",
        "mediaRole": "native",
        "chart": {"unit": "US$B", "points": [
            {"label": "Ethereum", "value": 120, "display": "120B"},
            {"label": "Tron", "value": 75, "display": "75B"},
            {"label": "Solana", "value": 24, "display": "24B"},
        ]},
    }
    _assert_all_body_text_at_floor(_layout(scene), "bar")


def test_comparison_cards_at_floor():
    scene = {
        "layout": "comparison", "title": "比特幣與以太坊的核心差異",
        "mediaRole": "native",
        "leftTitle": "比特幣", "rightTitle": "以太坊",
        "left": ["供給上限明確", "以價值儲存為主要定位"],
        "right": ["支援智慧合約", "以應用生態與結算為核心"],
    }
    _assert_all_body_text_at_floor(_layout(scene), "comparison")


def test_timeline_items_at_floor():
    scene = {
        "layout": "timeline", "title": "區塊鏈發展的重要節點",
        "mediaRole": "native",
        "events": [
            {"date": "2009", "label": "比特幣啟動", "detail": "去中心化帳本"},
            {"date": "2015", "label": "以太坊上線", "detail": "智慧合約"},
            {"date": "2022", "label": "共識轉換", "detail": "轉向權益證明"},
        ],
    }
    _assert_all_body_text_at_floor(_layout(scene), "timeline")


def test_process_cards_at_floor():
    scene = {
        "layout": "process_flow", "title": "驗證流程",
        "mediaRole": "native",
        "steps": [
            {"label": "研究", "detail": "來源與證據"},
            {"label": "分析", "detail": "機制與數據"},
            {"label": "結論", "detail": "可驗證的影響"},
        ],
    }
    _assert_all_body_text_at_floor(_layout(scene), "process")


def test_metric_kpi_cards_at_floor():
    scene = {
        "layout": "data", "title": "穩定幣市場觀察重點",
        "mediaRole": "native",
        "cards": [
            {"label": "供應規模", "value": "US$180B", "detail": "觀察整體市場容量"},
            {"label": "鏈上流動", "value": "持續追蹤", "detail": "比較主要公鏈變化"},
            {"label": "風險指標", "value": "儲備透明度", "detail": "核對發行方公開資訊"},
        ],
    }
    layout = _layout(scene)
    _assert_all_body_text_at_floor(layout, "metric-kpi")
    # KPI 卡是兩個獨立文字節點：大數字（44/56）＋42px 說明。
    subs = [item for item in layout["elements"] if item["role"] == "metric_card_sub"]
    assert len(subs) == 3, f"KPI 說明節點應為 3 個：{len(subs)}"
    assert all(item["font_size"] == 42 for item in subs)


def test_metric_fallback_card_at_floor():
    """沒有短版 hero 值時走 addCard 備援：同樣要 42px。"""
    scene = {
        "layout": "data", "title": "鏈上數據觀察",
        "mediaRole": "native",
        "cards": [
            {"label": "長期持有者", "value": "這是一個超過十六個字元的長數值說明", "detail": "短期波動參考"},
        ],
    }
    _assert_all_body_text_at_floor(_layout(scene), "metric-fallback")


def test_evidence_cards_at_floor():
    scene = {
        "layout": "evidence", "title": "市場數據需要交叉驗證",
        "mediaRole": "native",
        "quote": "單一指標不能代表整體市場趨勢",
        "source": "交叉比對鏈上數據與公開報告",
        "supporting": [
            {"label": "鏈上資料", "detail": "檢查實際資金流向"},
            {"label": "公開報告", "detail": "核對統計口徑與時間"},
        ],
    }
    _assert_all_body_text_at_floor(_layout(scene), "evidence")


def test_quote_default_card_at_floor():
    scene = {
        "layout": "quote", "title": "本集重點",
        "mediaRole": "native",
        "quote": "把幣放在自己手上，才是真正擁有它。",
        "source": "本集整理",
    }
    _assert_all_body_text_at_floor(_layout(scene), "quote-default")


# ---------------------------------------------------------------- 超長文案必須被標出（與 TSX 拋錯對齊）
def test_overflow_is_flagged_not_silently_shrunk():
    """各分支超長文案必須出現在 overflow_findings，而不是被縮小字級塞進去。
    舊 telemetry 對 comparison／process／metric／quote 根本沒有行數估算，
    超長文案只會在成品幀上被截斷或溢出。"""
    overlong = "這是一段故意寫得很長很長的文案，長到在四十二像素字級下絕對不可能塞進同一張卡片，必須被標成溢出而不是偷偷縮小。"
    cases = {
        "comparison": {
            "layout": "comparison", "title": "對照", "mediaRole": "native",
            "leftTitle": "左方", "rightTitle": "右方",
            "left": [overlong], "right": ["短句"],
        },
        "process": {
            "layout": "process_flow", "title": "流程", "mediaRole": "native",
            "steps": [{"label": "步驟一", "detail": overlong}],
        },
        "metric-fallback": {
            "layout": "data", "title": "數據", "mediaRole": "native",
            "cards": [{"label": "指標", "value": "超過十六個字元的長值說明文字串", "detail": overlong}],
        },
        "timeline": {
            "layout": "timeline", "title": "時間線", "mediaRole": "native",
            "events": [{"date": "2026", "label": "事件", "detail": overlong}],
        },
        "evidence-quote": {
            "layout": "evidence", "title": "證據", "mediaRole": "native",
            "quote": overlong + overlong, "source": "來源",
            "supporting": [{"label": "甲", "detail": "短句"}],
        },
        "quote-default": {
            "layout": "quote", "title": "引言", "mediaRole": "native",
            "quote": overlong + overlong + overlong, "source": "來源",
        },
    }
    for name, scene in cases.items():
        layout = _layout(scene)
        assert layout["overflow_findings"], f"{name}：超長文案未被標成溢出"


def test_short_copy_still_fits_after_rewrite():
    """短文案在 42px 下仍要裝得下（smoke fixture 的文案量），
    避免改寫把正常投影片也判成溢出。"""
    scene = {
        "layout": "comparison", "title": "比特幣與以太坊的核心差異",
        "mediaRole": "native",
        "leftTitle": "比特幣", "rightTitle": "以太坊",
        "left": ["供給上限明確", "以價值儲存為主要定位"],
        "right": ["支援智慧合約", "以應用生態與結算為核心"],
    }
    assert _layout(scene)["overflow_findings"] == []


# ---------------------------------------------------------------- TSX 原始碼守衛
def _tsx_card_region():
    source = open(EPISODE_TSX, encoding="utf-8").read()
    start = source.index("const addCard = (")
    end = source.index("const titleDuration = ")
    return source, source[start:end]


def test_tsx_defines_42px_body_floor_constant():
    source, _ = _tsx_card_region()
    assert "MIN_BODY_FONT_PX = 42" in source, "episode.tsx 未定義 42px 內文下限常數"


def test_tsx_card_branches_never_render_below_floor():
    """卡片分支（addCard／addEvidenceCard／bar／metric／timeline／
    process／comparison／evidence／quote）不得出現 <42px 的字級字面量，
    也不得再用「字越長字越小」的縮小擬合。"""
    _, region = _tsx_card_region()
    literals = [int(size) for size in re.findall(r"fontSize=\{(\d+)\}", region)]
    assert literals, "卡片區域找不到任何 fontSize 字面量"
    small = [size for size in literals if size < BODY_FLOOR_PX]
    assert not small, f"卡片分支仍有低於 42px 的字級：{small}"
    identifiers = sorted(set(re.findall(r"fontSize=\{([A-Za-z_][A-Za-z0-9_]*)\}", region)))
    # 字級變數必須在區域內被指派為下限常數，不能是舊的縮小擬合結果。
    allowed_identifiers = {"MIN_BODY_FONT_PX", "valFont", "detailFontSize", "fittedFontSize", "headingFontSize"}
    unexpected = [name for name in identifiers if name not in allowed_identifiers]
    assert not unexpected, f"卡片分支出現未預期的字級變數：{unexpected}"
    for name in ("detailFontSize", "fittedFontSize", "headingFontSize"):
        if name in identifiers:
            assert f"const {name} = MIN_BODY_FONT_PX" in region, (
                f"{name} 未被指派為 42px 下限常數"
            )
    assert "safeHeading.length > 42 ? 26" not in region, "addCard 仍在用舊的縮小擬合"
    assert "detailFontSize > 26" not in region, "addCard 仍在用舊的縮小迴圈"
    assert "headingFontSize = 28" not in region, "evidence 卡標題仍是 28px"


def test_tsx_card_overflow_fails_loud_not_silent_clip():
    """超長文案必須拋錯（像 evidence 卡既有的 rejectOverflow），
    不能靜靜截斷或縮小字級。舊程式只有 evidence 卡傳 true，
    其餘卡片分支都用預設裁切；新程式每個卡片分支都要傳 true。"""
    _, region = _tsx_card_region()
    strict_calls = re.findall(r"wrapForBox\([^;]*?,\s*true\)", region)
    assert len(strict_calls) >= 5, (
        f"只有 {len(strict_calls)} 處卡片換行用 rejectOverflow（舊程式僅 evidence 卡 1 處）"
    )
    assert "超出可用行數" in region or "超出卡片" in region, "沒有超長文案的拋錯訊息"
