"""合理性把關第二批（Mo 2026-12-24 13:21 十張截圖、13:22 定調）。

Mo 原話大意：隨便抓就看到奇怪畫面與資訊；做好的先不要公開；
把關不過的影片不要發給他看，直接繼續修改；品質約 15/100。
日報已取消自主公開（unlisted 等 Mo 同意），在此之上加內部
品質門檻：自檢未達標不送 Mo、自己修到達標才送。

十項缺陷全部程式化（純函式，渲染前靜幀檢查＋繪製時守門共用）：
1. 雷達圖至少 5 個同口徑維度才准用（3 值/混口徑排除，降級橫條）。
2. 三框碎片禁止：框須 label+value 完整意義，做不到降級單卡。
3. 柱狀圖標籤須可區分，同名禁止；衍生百分比不另畫柱。
4. 英文專有名詞換行不得拆字（Deribit 不得斷成 Deribi/t）。
5. 同值數字同幕只呈現一次（+3.6% 與 3.6 重複禁止）。
6. 空框/空條/單字條禁止上畫面，無內容就不畫。
7. VS 對照框須有實質內容，空標題框禁止。
8. 框不得壓住標題文字（版面碰撞檢查）。
9. 科學記號（1.21e+10）禁止上畫面，格式化為 121 億；零值框禁止。
10. 把關機制：逐幕檢查不合格自動降級安全呈現；整片自評未達標
    不送 Mo、不公開（internal_quality_gate）。
"""
from __future__ import annotations

import re

_SCI_RE = re.compile(r"\d+(?:\.\d+)?[eE][+-]?\d+")
_ZERO_RE = re.compile(r"(?<![\d.])0(?:\.0+)?\s*(?:美元|USD|億|萬|%)")
_PLACEHOLDERS = {"本集重點", "重點", "編輯註解", "placeholder"}
_PERIOD_WORDS = ("年增", "月增", "季增", "年減", "月減", "同比", "環比")


def format_display_value(value, unit: str = "") -> str:
    """數字上畫面格式化：永不科學記號；大數用億/萬（121 億）。"""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value or "")
    sign = "-" if v < 0 else ""
    a = abs(v)
    if a >= 1e8:
        num = a / 1e8
        text = f"{num:,.1f}".rstrip("0").rstrip(".")
        return f"{sign}{text} 億{unit}"
    if a >= 1e4:
        num = a / 1e4
        text = f"{num:,.1f}".rstrip("0").rstrip(".")
        return f"{sign}{text} 萬{unit}"
    if a == int(a):
        return f"{sign}{int(a):,}{unit}"
    return f"{sign}{a:,.2f}".rstrip("0").rstrip(".") + unit


def clean_display_text(text) -> str:
    """上畫面文字清科學記號：1.21e+10 -> 121 億。"""
    def _sub(m):
        return format_display_value(float(m.group(0)))
    return _SCI_RE.sub(_sub, str(text or ""))


def _row_label(row) -> str:
    return str(row.get("label") or row.get("context_zh") or "").strip()


def _row_display(row) -> str:
    return str(row.get("display") or row.get("label_zh") or "").strip()


def _period_of(row) -> str:
    text = _row_label(row) + _row_display(row) + str(row.get("period") or "")
    for word in _PERIOD_WORDS:
        if word in text:
            return word
    return str(row.get("unit") or "")


def radar_eligible(series) -> bool:
    """雷達圖：>=5 維度且同口徑（同期間詞/同單位）才准用。

    2026-12-24 PCE 幕：3 值（總年增/核心年增/核心月增）混口徑
    畫成怪三角形。維度不足或口徑不一律排除，降級橫條比較。
    """
    rows = [r for r in (series or [])
            if isinstance(r, dict) and r.get("value") is not None]
    if len(rows) < 5:
        return False
    periods = {_period_of(r) for r in rows}
    return len(periods) == 1


def is_derived_percent(row, series) -> bool:
    """衍生百分比列（兩值差距 +27%）：標註即可，不另畫柱。

    繪製層缺陷（2026-12-24 preview）：+27% 列 label 為空、kind=
    percent_change，舊判定只看 label 關鍵詞而漏放，畫成小黃柱。
    百分比列混在 >=2 個非百分比值之間即衍生差距，不畫柱。"""
    label = _row_label(row)
    others = [r for r in series if r is not row
              and r.get("value") is not None]
    if any(k in label for k in ("差距", "漲幅", "跌幅", "相差", "增幅")):
        return len(others) >= 2
    is_pct = (str(row.get("kind") or "") == "percent_change"
              or str(row.get("unit") or "") == "%"
              or _row_display(row).strip().endswith("%"))
    if not is_pct:
        return False
    # 有意義標籤的百分比是占比/費率本身（Deribit佔比76%），
    # 不是衍生差距；只有無標籤百分比才是兩值差距標註。
    if label and not any(k in label for k in ("差距", "相差")):
        return False
    non_pct = [r for r in others
               if str(r.get("kind") or "") != "percent_change"
               and not _row_display(r).strip().endswith("%")]
    return len(non_pct) >= 2


def flow_sign(row) -> int:
    """資金流方向：流出/淨流出/賣出為負，流入/買進為正，其餘 0。

    繪製層缺陷（2026-12-24 preview）：ETF 流出值為正數，瀑布圖
    以 value>=0 畫綠柱，流出變綠色。方向由標籤語意決定。"""
    text = _row_label(row) + _row_display(row)
    if any(k in text for k in ("淨流出", "流出", "賣出", "拋售",
                               "減持", "撤出", "贖回")):
        return -1
    if any(k in text for k in ("淨流入", "流入", "買進", "買入",
                               "增持", "申購")):
        return 1
    return 0


def sanitize_series(series) -> list[dict]:
    """上畫面前清洗 series：去零值、去同值重複、衍生百分比移出柱列、
    同名標籤加區分詞（role/context），仍同名者保留給檢查 flag。"""
    rows = [dict(r) for r in (series or []) if isinstance(r, dict)]
    out, seen_values = [], set()
    for row in rows:
        value = row.get("value")
        if value is not None:
            try:
                fv = float(value)
            except (TypeError, ValueError):
                fv = None
            if fv == 0:
                continue  # 零值框（0 美元）禁止
            if fv is not None and is_derived_percent(row, rows):
                continue  # +27% 標註即可，不畫小黃柱
            # 同值同顯示只呈現一次（121億到期幕同值出現兩次，
            # 繪製層畫成標籤+大字重複）；同值不同標籤才保留。
            key = (fv, _row_display(row).replace("+", "").replace(
                " ", "").strip())
            if fv is not None and key in seen_values:
                continue
            if fv is not None:
                seen_values.add(key)
        if _row_display(row):
            row["display"] = strip_duplicate_number(
                _row_label(row),
                clean_display_text(_row_display(row)))
        out.append(row)
    # 同名標籤區分：用 role/context/display 前綴補區分詞
    labels = [_row_label(r) for r in out]
    for row in out:
        label = _row_label(row)
        if label and labels.count(label) > 1:
            hint = str(row.get("role") or row.get("context") or
                       row.get("qualifier") or "").strip()
            if hint and hint not in label:
                row["label"] = f"{hint}{label}"
    return out


def strip_duplicate_number(label, display) -> str:
    """標籤已含數字時移除 display 重複數字（17檔/17、2.941億/2.9億）。"""
    lab, disp = str(label or ""), str(display or "")
    nums = re.findall(r"\d+(?:\.\d+)?", lab)
    if disp and nums:
        dnums = re.findall(r"\d+(?:\.\d+)?", disp)
        if dnums and any(abs(float(a)-float(b)) < 1e-9 or
                         abs(float(a)-float(b))/max(float(a),1) < 0.02
                         for a in nums for b in dnums):
            return ""
    return disp


def chart_eligible(series, chart_type: str = "") -> bool:
    """圖表只准比例正確、標籤完整才用（Mo 2026-12-25）：
    >=2 值、每柱有唯一意義標籤、最大/最小比 <=20（25 vs 50,000
    畫柱必失真，改大數字文字）、K線/折線另須值差可辨且標籤為
    時間/對象可區分。任一不符降級素材全幅+字幕+大數字。"""
    rows = [r for r in (series or []) if isinstance(r, dict)
            and isinstance(r.get("value"), (int, float))
            and float(r["value"]) != 0]
    if len(rows) < 2:
        return False
    labels = [_row_label(r) or str(r.get("time_label") or "").strip()
              for r in rows]
    if any(len(lab) < 2 for lab in labels):
        return False
    if len(set(labels)) != len(labels):
        return False
    vals = [abs(float(r["value"])) for r in rows]
    if max(vals) / min(vals) > 20:
        return False
    if chart_type in ("candlestick", "line_trend", "waterfall"):
        if max(vals) / min(vals) < 1.02:
            return False
    return True


def duplicate_bar_labels(series) -> list[str]:
    labels = [_row_label(r) for r in (series or [])
              if isinstance(r, dict) and _row_label(r)]
    return sorted({lab for lab in labels if labels.count(lab) > 1})


def multi_box_eligible(rows) -> bool:
    """三框/多框：每框須 label+value/display 完整意義。

    旁白切碎片（現貨比特幣ETF淨流出/再看機構的錢/方向還沒轉）
    不是意義標籤；任一框缺值或標籤為碎片句即不合格，降級單卡。
    """
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    if len(rows) < 2:
        return False
    for row in rows[:3]:
        label, display = _row_label(row), _row_display(row)
        if not label or (row.get("value") is None and not display):
            return False
        if len(label) > 14 and row.get("value") is None:
            return False  # 長句碎片不是標籤
    return True


def box_content_ok(text) -> bool:
    """框/黃條內容：空、單字、佔位詞（本集重點/汪）不得上畫面。"""
    t = str(text or "").strip()
    if len(t) < 2:
        return False
    if t in _PLACEHOLDERS:
        return False
    return True


def vs_eligible(sides) -> bool:
    """VS 對照：兩側須有實質內容（值或明細），空標題框禁止。"""
    sides = [s for s in (sides or []) if isinstance(s, dict)]
    if len(sides) != 2:
        return False
    for side in sides:
        detail = str(side.get("detail") or side.get("display")
                     or side.get("value") or "").strip()
        if not box_content_ok(_row_label(side)) or not detail:
            return False
    return True


def wrap_protect_english(text, max_units: int) -> list[str]:
    """換行保護英文詞：Deribit 等專有名詞整詞不拆，寧可整詞換行。"""
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9._%+-]*|\d[\d,.]*%?|.", 
                        str(text or ""))
    lines, cur = [], ""
    for tok in tokens:
        if cur and len(cur) + len(tok) > max_units:
            lines.append(cur)
            cur = tok
        else:
            cur += tok
    if cur:
        lines.append(cur)
    return lines or [""]


def english_split_in_lines(lines) -> bool:
    """偵測英文斷字：行尾英文碎片＋下行小寫英文開頭（Deribi/t）。"""
    lines = [str(ln or "") for ln in (lines or [])]
    for first, second in zip(lines, lines[1:]):
        if re.search(r"[A-Za-z]{2,}$", first.strip()) and \
                re.match(r"^[a-z]{1,4}(?![a-z])", second.strip()):
            return True
    return False


def rects_overlap(a, b) -> bool:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    return ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1


def layout_collision_reasons(boxes, title_rect=None) -> list[str]:
    """框不得壓住標題文字、框與框不得重疊。"""
    reasons = []
    rects = [tuple(b) for b in (boxes or []) if b]
    if title_rect:
        for rect in rects:
            if rects_overlap(rect, tuple(title_rect)):
                reasons.append("rationality_layout_collision:"
                               "框壓住標題文字")
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            if rects_overlap(a, b):
                reasons.append("rationality_layout_collision:框互相重疊")
    return reasons


def _scene_series(scene) -> list[dict]:
    rows = []
    for key in ("series", "numbers"):
        rows += [r for r in (scene.get(key) or []) if isinstance(r, dict)]
    for key in ("presentation_spec", "chart_spec"):
        spec = scene.get(key) or {}
        if isinstance(spec, dict):
            rows += [r for r in (spec.get("series") or [])
                     if isinstance(r, dict)]
    return rows


def _on_screen_strings(scene) -> list[str]:
    texts = []
    for key in ("slide_title", "title_zh", "chapter", "label",
                "headline", "overlay_text", "badge", "callout",
                "card_title", "banner_text"):
        if isinstance(scene.get(key), str):
            texts.append(scene[key])
    for row in _scene_series(scene):
        texts += [_row_label(row), _row_display(row)]
    for box in scene.get("boxes") or []:
        if isinstance(box, dict):
            texts.append(str(box.get("text") or box.get("label") or ""))
        elif isinstance(box, str):
            texts.append(box)
    return [t for t in texts if t]


def scene_rationality_reasons(scene, index: int = 0) -> list[str]:
    """逐幕合理性檢查（渲染前靜幀/渲染後抽幀文字共用同一真相）。"""
    if not isinstance(scene, dict):
        return []
    reasons = []
    where = f"scene[{index}]"
    texts = _on_screen_strings(scene)
    joined = " ".join(texts)
    if _SCI_RE.search(joined):
        reasons.append(f"rationality_scientific_notation:{where}:"
                       "科學記號禁止上畫面，格式化為億/萬")
    if _ZERO_RE.search(joined):
        reasons.append(f"rationality_zero_value_box:{where}:零值框禁止")
    # 同值重複呈現：+3.6% 與裸 3.6 同幕
    pcts = re.findall(r"\+?(\d+(?:\.\d+)?)%", joined)
    for pct in set(pcts):
        bare = re.findall(rf"(?<![\d.+]){re.escape(pct)}(?![\d.%])",
                          joined)
        if bare:
            reasons.append(f"rationality_duplicate_number:{where}:"
                           f"{pct}% 與 {pct} 同值重複呈現")
    series = _scene_series(scene)
    chart_type = str(scene.get("chart_type") or
                     (scene.get("presentation_spec") or {}).get(
                         "chart_type") or "")
    _chart_types = {"bar_compare", "column_compare", "candlestick",
                    "line_trend", "waterfall", "amount_compare",
                    "share_bar", "pie_chart", "donut_share"}
    if chart_type in _chart_types and series and \
            not chart_eligible(series, chart_type):
        reasons.append(f"rationality_chart_ineligible:{where}:"
                       "圖表比例失真/無標籤/同名標籤，降級大數字文字")
    if chart_type == "radar" and not radar_eligible(series):
        reasons.append(f"rationality_radar_misuse:{where}:"
                       "雷達圖需>=5同口徑維度，降級橫條比較")
    for label in duplicate_bar_labels(series):
        reasons.append(f"rationality_duplicate_bar_label:{where}:"
                       f"柱標籤同名無法區分:{label}")
    for box in scene.get("boxes") or []:
        text = box.get("text") or box.get("label") if isinstance(
            box, dict) else box
        if not box_content_ok(text):
            reasons.append(f"rationality_empty_box:{where}:"
                           f"空框/單字條禁止:{text!r}")
    if chart_type in ("vs_cards", "split_screen_compare") and \
            not vs_eligible(series[:2]):
        reasons.append(f"rationality_vs_empty:{where}:"
                       "VS對照框須有實質內容")
    if scene.get("boxes") and len(scene["boxes"]) >= 3 and \
            not multi_box_eligible(series):
        reasons.append(f"rationality_fragment_boxes:{where}:"
                       "多框須完整意義標籤，碎片降級單卡")
    lines = scene.get("wrapped_lines") or []
    if english_split_in_lines(lines):
        reasons.append(f"rationality_english_split:{where}:"
                       "英文專有名詞不得斷字")
    reasons += [f"{r}:{where}" for r in layout_collision_reasons(
        scene.get("box_rects"), scene.get("title_rect"))]
    return reasons


def rationality_reasons(scenes) -> list[str]:
    reasons = []
    for index, scene in enumerate(scenes or []):
        reasons += scene_rationality_reasons(scene, index)
    return reasons


# 內部品質門檻（Mo 2026-12-24 13:22）：把關不過不送 Mo、
# 不公開，自己修到達標才送。達標＝合理性理由 0（硬標準，
# 不用自評分數放水；15/100 的片子就是理由一堆的片子）。
QUALITY_PASS_MAX_REASONS = 0


def internal_quality_gate(scenes) -> dict:
    """回傳 {passed, reasons, send_to_mo, publish}。

    passed=False 時 send_to_mo=False、publish=False：執行者自己
    降級安全呈現重組不合格幕、重新檢查，達標才送 Mo 看
    unlisted，Mo 同意才公開（日報取消自主公開規則不變）。
    """
    reasons = rationality_reasons(scenes)
    passed = len(reasons) <= QUALITY_PASS_MAX_REASONS
    return {"passed": passed, "reasons": reasons,
            "send_to_mo": passed, "publish": False,
            "action": "send_unlisted_to_mo" if passed
            else "fix_internally_do_not_send"}

# ── 圖卡類型全刪（Mo 2026-12-25 09:33）────────────────────────
# 重做版仍無意義：三行比特幣價格溢出框、黃條、沙漏標籤線、
# 礦機價格條、Solana 大數字配瑞波字幕。Mo 明令這幾種圖卡類型
# 全部刪掉停用，日報只用素材全幅＋字幕＋標題文字。
DISABLED_CARD_TYPES = frozenset({
    "column_compare", "bar_compare", "candlestick", "line_trend",
    "share_bar", "pie_chart", "donut_share", "waterfall",
    "area_stack", "scatter", "radar", "funnel", "heatmap_tiles",
    "index_gauge", "gauge_arc", "thermometer", "progress_ring",
    "price_change", "number_impact", "bignum", "chart",
    "chip", "callout", "label_line", "price_bar", "count_up",
    "vs_cards", "card_array", "ranking_list", "milestone_steps",
    "timeline_events", "checklist", "three_box", "quote_card",
})

def strip_disabled_cards(scenes):
    """停用清單落地：清掉 overlay/presentation，圖卡幕標記待轉素材。

    回傳被清掉的幕數。planner 負責把 chart/bignum 轉素材幕；
    renderer 再呼叫一次確保 fallback 路徑也不漏。
    """
    stripped = 0
    for scene in scenes or []:
        if scene.get("overlay_techniques") or scene.get("presentation"):
            stripped += 1
        scene["overlay_techniques"] = []
        scene["presentation"] = None
        scene["presentation_spec"] = None
        if scene.get("scene_type") in ("chart", "bignum"):
            scene["needs_material"] = True
    return stripped
