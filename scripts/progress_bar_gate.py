"""無意義進度條／假比例條閘門（Mo 2027-01-02，Hub §26 L64）。

教訓：iOS 漏洞 Shorts 把「2 層防護」「2 步觸發」畫成填滿長度
不同的進度條——不是比例、沒有分母、兩條無共同尺度，條長純裝飾，
觀眾會誤讀成程度／占比。技巧合理性檢查此前沒擋住，補此閘門。

規則：
- 進度／比例條（fill/track）：只准真比例數據——占比、百分比、
  完成度，且必須有分子＋分母（或 0–100 百分比）、單位、來源；
  填滿比例須與數值驗算一致。
- 計數／步驟／層數／判別句等非比例數據禁用進度條，改步驟卡、
  大數字、條列、對照卡（降級安全預設，不擋出片、擋假圖）。
- 柱狀／條形比較圖：只准 >=2 個同單位同尺度可比數值；單一
  數值禁柱圖（改大數字卡）；不同單位／無共同尺度禁並排比長短。
證據格式：{"scenes": [{"scene": 1, "technique": "progress_bar",
  "data_kind": "share|percent|completion|count|steps|...",
  "value": 30, "denominator": 100, "unit": "%",
  "source": "...", "fill_fraction": 0.30,
  "series": [{"label": "...", "value": 1, "unit": "..."}]}]}
"""
PROGRESS_TECHNIQUES = {
    "progress", "progress_bar", "ratio_bar", "fill_bar",
    "percentage_bar", "進度條", "比例條",
}
BAR_TECHNIQUES = {
    "bar", "bar_chart", "column", "column_chart", "horizontal_bar",
    "柱狀圖", "條形圖",
}
RATIO_KINDS = {"share", "percent", "percentage", "ratio", "completion",
               "占比", "百分比", "比例", "完成度"}
FILL_TOLERANCE = 0.03


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _scene_reasons(s):
    if not isinstance(s, dict):
        return ["進度條證據 scene 非物件"]
    tech = str(s.get("technique") or "").strip().lower()
    label = f"幕{s.get('scene', '?')}"
    reasons = []
    if tech in PROGRESS_TECHNIQUES:
        kind = str(s.get("data_kind") or "").strip().lower()
        if kind not in RATIO_KINDS:
            reasons.append(
                f"{label} 非比例數據（data_kind={kind or '未標'}）禁用進度條／"
                "假比例條：計數、步驟、層數、判別句改步驟卡／大數字／條列")
            return reasons
        value, denom = _num(s.get("value")), _num(s.get("denominator"))
        if value is None:
            reasons.append(f"{label} 進度條缺數值 value")
        if denom is None or denom <= 0:
            reasons.append(f"{label} 進度條缺分母 denominator（無分母即假比例）")
        if not str(s.get("unit") or "").strip():
            reasons.append(f"{label} 進度條缺單位 unit")
        if not str(s.get("source") or "").strip():
            reasons.append(f"{label} 進度條缺來源 source")
        fill = _num(s.get("fill_fraction"))
        if fill is not None and value is not None and denom:
            if abs(fill - value / denom) > FILL_TOLERANCE:
                reasons.append(
                    f"{label} 進度條填滿 {fill:g} 與數值比例 "
                    f"{value:g}/{denom:g}={value/denom:.3f} 不符（假比例）")
        if fill is not None and not 0 <= fill <= 1:
            reasons.append(f"{label} 進度條 fill_fraction 超出 0–1")
    elif tech in BAR_TECHNIQUES:
        series = s.get("series") or []
        vals = [x for x in series if isinstance(x, dict)
                and _num(x.get("value")) is not None]
        if len(vals) < 2:
            reasons.append(
                f"{label} 單一數值禁用柱狀／條形圖（改大數字卡），"
                f"可比數值僅 {len(vals)} 個")
        units = {str(x.get("unit") or s.get("unit") or "").strip()
                 for x in vals}
        if len(vals) >= 2 and ("" in units or len(units) > 1):
            reasons.append(
                f"{label} 柱狀／條形圖數值單位不一致或缺單位"
                f"（{sorted(units)}），無共同尺度禁比長短")
        if not str(s.get("source") or "").strip():
            reasons.append(f"{label} 柱狀／條形圖缺來源 source")
    return reasons


def progress_bar_reasons(evidence, line=""):
    """回傳擋下理由清單；空清單＝通過。evidence 可為 dict 或 scenes list。"""
    scenes = evidence.get("scenes") if isinstance(evidence, dict) else evidence
    if not isinstance(scenes, list) or not scenes:
        return ["進度條／柱圖證據缺 scenes 清單（逐幕 technique/data_kind）"]
    reasons = []
    for s in scenes:
        reasons.extend(_scene_reasons(s))
    return reasons
