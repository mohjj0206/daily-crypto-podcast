"""折線圖呈現技巧閘門（Mo 2027-01-02 指定學習，技巧 75-81）。

來源：Mo 給影片 https://youtu.be/mETUNvYJApk 並明令學習，補充
「他的折線圖非常靈活」，重點學折線怎麼畫、怎麼動、怎麼標數字
事件、怎麼跟旁白同步。查核限制誠實記錄：2027-01-02 抓取時
YouTube 回 429、vidIQ 點數為 0，未能取得逐字稿與畫面，故本模組
不宣稱拆解該片逐幕參數；技巧依 Mo 點明的「靈活折線」方向，
對照 repo 現況落地——盤點發現 media/scene_engine/charts.py
只有長條/漲跌/儀表，折線型別不存在、未知型別降級長條，這是
我方折線不靈活的根因。本次補齊 line_trend 渲染＋本閘門；
待能實際看片時再逐幕對照參數修訂（只增不刪）。

學到的技巧（TECHNIQUES 登錄 75-81）：
75. 逐段畫出跟旁白走：折線不一次全秀，emphasis 進度＝旁白走到
    哪線畫到哪，線頭圓點＋當前值標籤跟著走；觀眾眼睛被線牽著
    聽，不先看到結局（與 38 字幕驅動揭露、72 一句一鏡合流）。
76. 事件標記釘在線上：事件（上市/崩盤/政策）標在對應時間點，
    線畫到才出現，上下交錯避碰撞；事件標籤必綁旁白句與秒數，
    出現時間單調遞增，不搶在旁白前面劇透。
77. 軸誠實：y 軸刻度數字＋單位必標；截斷軸（不從 0 起）須明標
    baseline_truncated，不得用截斷放大漲跌騙眼睛；x 軸日期
    刻度最多 6 個、首尾必標。
78. 局部放大＋全圖小窗：講細節段落時 zoom 到該區間，右上小窗
    秀全程灰線＋框出放大範圍，觀眾不迷路（與運鏡聚焦停留合流）。
79. 多線對照直接標名：highlight 一條、其餘弱化，系列名標在
    線尾不用圖例框找顏色；交叉點可標事件（76）。
80. 區間漲跌程式算：兩點 delta 的 % 由程式計算標註，證據附
    起訖值閘門驗算，不手寫百分比（與 51 算帳驗算合流）。
81. 標註節制：起訖/最高/最低自動標、事件＋自動標註合計 ≤7，
    標籤不進字幕保留區、不遮線頭當前值；數字同幕只呈現一次。

不學/不適合：截斷軸誇大波動、無刻度無單位的「示意走勢」冒充
真實數據、事件標籤先於旁白劇透、整條線一次秀完再逐點講
（眼睛先看完結局）、圖例框找顏色。折線只用於時間序列數據
（技巧合理性：單一數字用大數字、兩值對比用對照，不硬套折線）。

各線套用：週報/底部指標（價格與訊號走勢主力）、喵懂/比特汪
（價格崩塌/成長曲線）、好書（複利曲線）、防詐（損失擴散曲線
選用）、Shorts（單線逐段畫＋一事件標記）。下一支含折線的片
證據附 line_chart_evidence，逐幕親眼驗證畫出同步。

證據 schema（line_chart_evidence）：
{
 "chart_count": int>=1,
 "charts": [{
   "scene": str, "points": int>=3, "series_count": int>=1,
   "source_note": str, "y_unit": str,
   "baseline_zero": bool, "baseline_truncated_labelled": bool,
   "draw_on_sync": [{"narration_line": str, "at_sec": float,
                     "reveal_fraction": 0..1}...] 單調遞增,
   "events": [{"label_zh": str, "point_index": int,
               "narration_line": str, "at_sec": float}...]<=4,
   "delta": {"from_value": float, "to_value": float,
             "pct_shown": float} | null,
   "focus_zoom": bool, "overview_minimap": bool,
   "label_count": int<=7, "labels_clear_subtitle_zone": true
 }]
}
"""
from __future__ import annotations

TECHNIQUES = {
    75: "逐段畫出跟旁白走（線頭圓點＋當前值）",
    76: "事件標記釘在線上（線到才出現、綁旁白秒數）",
    77: "軸誠實（刻度單位必標、截斷軸明標）",
    78: "局部放大＋全圖小窗（zoom 不迷路）",
    79: "多線對照直接標名（highlight＋線尾標名）",
    80: "區間漲跌程式算（% 閘門驗算）",
    81: "標註節制（合計≤7、不進字幕區）",
}


def line_chart_reasons(evidence, line: str = "") -> list[str]:
    reasons: list[str] = []
    if not isinstance(evidence, dict):
        return ["line_chart_evidence 缺失或非物件（技巧75-81）"]
    charts = evidence.get("charts")
    if not isinstance(charts, list) or not charts:
        return ["line_chart_evidence.charts 至少一張折線圖證據"]
    if evidence.get("chart_count") != len(charts):
        reasons.append("chart_count 與 charts 筆數不符")
    for c in charts:
        tag = str(c.get("scene") or "?")
        if int(c.get("points") or 0) < 3:
            reasons.append(f"{tag}: 折線點數<3 不成趨勢，改大數字/對照")
        if not str(c.get("source_note") or "").strip():
            reasons.append(f"{tag}: 折線缺來源標示（77）")
        if not str(c.get("y_unit") or "").strip():
            reasons.append(f"{tag}: y軸缺單位（77）")
        if not c.get("baseline_zero") and not c.get(
                "baseline_truncated_labelled"):
            reasons.append(f"{tag}: 截斷軸未明標（77）")
        sync = c.get("draw_on_sync") or []
        if len(sync) < 2:
            reasons.append(f"{tag}: 缺逐段畫出旁白同步證據（75）")
        secs = [float(s.get("at_sec", -1)) for s in sync]
        fracs = [float(s.get("reveal_fraction", -1)) for s in sync]
        if secs != sorted(secs) or fracs != sorted(fracs):
            reasons.append(f"{tag}: 畫出同步秒數/進度非單調遞增（75）")
        if any(not str(s.get("narration_line") or "").strip() for s in sync):
            reasons.append(f"{tag}: 同步點缺旁白句（75）")
        events = c.get("events") or []
        if len(events) > 4:
            reasons.append(f"{tag}: 事件標記>4 過密（76/81）")
        esecs = [float(e.get("at_sec", -1)) for e in events]
        if esecs != sorted(esecs):
            reasons.append(f"{tag}: 事件出現秒數非單調遞增（76）")
        for e in events:
            if not str(e.get("label_zh") or "").strip() or not str(
                    e.get("narration_line") or "").strip():
                reasons.append(f"{tag}: 事件缺標籤或旁白句（76）")
                break
        delta = c.get("delta")
        if delta:
            va, vb = float(delta["from_value"]), float(delta["to_value"])
            if va == 0:
                reasons.append(f"{tag}: delta 起值為0 不得算%（80）")
            elif abs((vb - va) / abs(va) * 100
                     - float(delta["pct_shown"])) > 0.15:
                reasons.append(f"{tag}: delta % 與起訖值驗算不符（80）")
        if c.get("focus_zoom") and not c.get("overview_minimap"):
            reasons.append(f"{tag}: 局部放大缺全圖小窗（78）")
        if int(c.get("label_count") or 0) > 7:
            reasons.append(f"{tag}: 標註合計>7（81）")
        if c.get("labels_clear_subtitle_zone") is not True:
            reasons.append(f"{tag}: 標籤未確認避開字幕保留區（81）")
    return reasons


def assert_line_chart(evidence, line: str = "") -> None:
    reasons = line_chart_reasons(evidence, line=line)
    if reasons:
        raise RuntimeError("[Line Chart Gate] " + "；".join(reasons))
