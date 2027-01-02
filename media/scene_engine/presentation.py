"""簡報呈現輪替系統（Mo 2026-12-14 19:52 / 2026-12-15 00:06）。

問題：每天日報簡報長得一模一樣（同一種長條圖＋同一版面），連看七八天
除了數字不同格式單調。本模組程式化輪替：
- 依數據性質決定「可用呈現清單」（走勢/比較/佔比/排行/對比卡/時間軸/
  儀表/價格漲跌），不編數字、不硬套不合性質的圖。
- 在可用清單中選「最近最少用」的 (chart_type, layout) 組合，歷史記錄
  在 presentation_history.json（近 14 集），同集內也不重複同一組合；
  選擇完全決定性（同輸入同輸出），GitHub 上靠程式跑，不靠臨場判斷。
- 每種呈現都有動態：逐項揭示（emphasis progress）、highlight 亮起、
  數字 count-up、聚焦縮放（compose 對 chart/bignum 的 zoompan）。
- 安全區：所有內容畫在 SAFE_RECT 內。根因修復——舊圖表內容貼邊
  （x=80 起、右側 chip 到 1800），compose 聚焦 zoompan 放大 5.5~10%
  時邊緣內容被裁出畫面（「投影片超出安全區」）。SAFE 內縮量以最大
  zoom 1.10 計算：x 需 >= (1-1/1.10)/2*1920 = 88，取 150 留餘裕；
  y 需 >= 50，取 90；底部另避字幕保留區（下 18%）與雙主持 footer。
聚焦規則不變：只有自製圖表/數字表聚焦，照片/影片不聚焦。
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

from PIL import Image, ImageDraw

from . import charts as _charts

W, H = 1920, 1080
SUBTITLE_TOP = int(H * 0.82)
SAFE_RECT = (150, 90, W - 150, SUBTITLE_TOP - 70)  # x0,y0,x1,y1
MAX_ZOOM = 1.10

LAYOUTS = ("full", "left_chart_right_list", "top_title_bottom_chart",
           "card_array", "grok_long_panel")  # GROK長片照抄（Mo 2026-12-24）

# 數據性質 -> 可用呈現（依適合度排序；輪替在其中選最近最少用者）
# 全部格式皆 PIL 程式繪製、依數據參數自動生成（GitHub runner 可重現，
# 不依賴人工製圖/本機工具，Mo 2026-12-15 00:17）。
KIND_PRESENTATIONS = {
    "trend": ["line_trend", "candlestick", "column_compare",
              "area_stack", "milestone_steps", "waterfall",
              "mini_bars_array", "bar_compare"],
    "compare": ["bar_compare", "column_compare", "ranking_list",
                "vs_cards", "heatmap_tiles", "flow_arrows",
                "waterfall", "radar", "funnel", "scatter",
                "translucent_card", "bignum_cards"],
    "share": ["share_bar", "pie_chart", "donut_share",
              "progress_ring", "area_stack", "translucent_card",
              "bignum_cards"],
    "ranking": ["ranking_list", "heatmap_tiles", "bar_compare",
                "funnel", "column_compare", "scatter",
                "milestone_steps", "radar"],
    "events": ["timeline_events", "news_card", "countdown_card",
               "headline_card", "quote_card", "section_title",
               "checklist_card", "ranking_list"],
    "index": ["index_gauge", "gauge_arc", "thermometer",
              "progress_ring", "bignum_cards"],
    "price": ["price_change", "candlestick", "number_impact",
              "full_bigtext", "vs_cards", "heatmap_tiles",
              "headline_card", "bignum_cards", "bar_compare"],
    # single 不放 thermometer/progress_ring：單一小數（如資金費率
    # -0.01%）不是 0-100 指數，硬套溫度計會把費率畫成恐懼指數
    # （2026-12-22 日報根因）。溫度計只在 index kind 出現。
    # single 單一數字只用大數字/比例呈現，bar_compare 需>=2值
    # 對比，單柱圖是 2026-12-24 日報亂配根因，移出 single 池。
    "single": ["number_impact", "full_bigtext", "bignum_cards",
               "headline_card", "news_card", "translucent_card",
               "checklist_card"],
    # 無數字、只有標題/旁白重點的降級幕（Mo 2026-12-15）：也要進
    # 輪替，用文字卡格式呈現，絕不反覆同一張白底「關鍵數字」卡。
    # progress_ring/bar_compare 需要數值，不硬套。
    "text": ["news_card", "quote_card", "headline_card",
             "section_title", "checklist_card", "bignum_cards",
             "ranking_list", "timeline_events"],
}

# 全部簡報技巧登錄表（Mo 2026-12-15 13:33：24 種一個都留下來，
# 適合情境就拿出來用，再擴充新技巧）。key=程式名，值=中文名。
# 前 19 為圖表/卡片、20-24 為驚艷五手法，其後為本輪新增。
ALL_TECHNIQUES = {
    "line_trend": "走勢折線圖", "pie_chart": "圓餅圖",
    "donut_share": "甜甜圈佔比圖", "bar_compare": "水平長條圖",
    "column_compare": "直欄比較圖", "share_bar": "佔比條",
    "ranking_list": "排行榜條列", "heatmap_tiles": "漲跌熱力格",
    "vs_cards": "雙幣 VS 卡", "progress_ring": "百分比進度環",
    "milestone_steps": "階梯里程碑", "flow_arrows": "資金流向箭頭",
    "mini_bars_array": "小圖陣列", "timeline_events": "時間軸事件",
    "news_card": "新聞事件卡", "gauge_arc": "恐懼貪婪弧形儀表",
    "index_gauge": "指數儀表", "price_change": "價格漲跌卡",
    "bignum_cards": "大數字卡",
    "number_impact": "數字衝擊幕", "section_title": "段落標題幕",
    "translucent_card": "圖表半透明卡疊真實背景",
    "full_bigtext": "全幅照片巨字", "checklist_card": "可截圖清單卡",
    # 2026-12-15 擴充（程式繪製、GitHub 可重現）
    "candlestick": "K線蠟燭圖", "waterfall": "價格階梯瀑布圖",
    "area_stack": "面積堆疊圖", "radar": "雷達圖",
    "funnel": "漏斗圖", "scatter": "散點關係圖",
    "thermometer": "溫度計目標進度", "countdown_card": "倒數計時卡",
    "quote_card": "對話氣泡引用卡", "headline_card": "報紙頭條卡",
}
# 驚艷五手法：真實照片背景（planner 掛未用過素材，缺圖時深色底）
WOW_TECHNIQUES = {"number_impact", "section_title",
                  "translucent_card", "full_bigtext", "checklist_card"}
# 情境提示加分：開場衝擊、段落轉換、結尾清單（planner 標 _hint）
_HINT_BONUS = {"opening": {"number_impact", "full_bigtext"},
               "section": {"section_title"},
               "closing": {"checklist_card"}}
# 只適合全幅的格式（分欄會擠壓判讀）
_FULL_ONLY = {"vs_cards", "heatmap_tiles", "flow_arrows",
              "milestone_steps", "mini_bars_array", "news_card",
              "gauge_arc", "pie_chart", "candlestick", "waterfall",
              "area_stack", "radar", "funnel", "scatter",
              "thermometer", "countdown_card", "quote_card",
              "headline_card"} | WOW_TECHNIQUES


def classify_data(spec: dict) -> str:
    """由 chart_spec 性質分類（決定可用呈現，不看日期不靠人工）。"""
    ct = spec.get("chart_type")
    series = spec.get("series") or []
    if ct == "index_gauge":
        return "index"
    if ct == "price_change":
        return "price"
    # trend 優先於 events（2027-01-02 早上審計：折線事件標記
    # 技巧76 是線上的註解，不是 timeline；events 先判會讓帶
    # 事件的 line_trend 永遠進不了 trend 池）
    if spec.get("is_trend") or (len(series) >= 3 and all(
            s.get("time_label") for s in series)):
        return "trend"
    # events 優先於 text（2026-12-22 早上審計：text_card 帶 events
    # 卻先判 text，timeline/countdown 永遠選不到）
    if spec.get("events"):
        return "events"
    if spec.get("kind_hint") == "text" or (
            series and all(s.get("value") is None for s in series)):
        return "text"
    if spec.get("is_share") or (series and all(
            0 <= float(s.get("value") or 0) <= 100 for s in series)
            and abs(sum(float(s.get("value") or 0) for s in series) - 100) < 2):
        return "share"
    if spec.get("is_trend") or (len(series) >= 3 and all(
            s.get("time_label") for s in series)):
        return "trend"
    if len(series) >= 4 or spec.get("is_ranking"):
        return "ranking"
    if len(series) <= 1:
        return "single"
    return "compare"


def choose_presentation(spec: dict, history: list[dict],
                        used_this_episode: list[str] | None = None) -> dict:
    """決定性輪替：可用呈現中選最近最少用的 (type, layout) 組合。

    history: 近集記錄 [{"date":..., "combos":["bar_compare/full",...]}]
    越新的權重越高；同集已用組合強力避開。回傳 {chart_type, layout,
    combo, kind, reason}。
    """
    # 合理性第二批（Mo 2026-12-24 13:21）：先清洗 series
    # （去零值框/衍生百分比柱/同名標籤區分/科學記號格式化），
    # 再分類選圖；雷達圖/VS 資格在下方守門。
    try:
        from media.rationality_gate import sanitize_series
        if spec.get("series"):
            spec = {**spec, "series": sanitize_series(spec["series"])}
    except Exception:
        pass
    kind = classify_data(spec)
    options = list(KIND_PRESENTATIONS[kind])
    # 跨 kind 驚艷池（2026-12-22 下午審計）：_HINT_BONUS 的開場
    # number_impact/full_bigtext、段落 section_title、結尾
    # checklist_card 多數不在該 kind 的池裡（trend/compare/share/
    # ranking/index/events 開場、非 events/text 的段落與結尾），
    # -4 加分永遠落空、hint 等於沒標。把 hint 技巧併入候選池，
    # 資格守門（數據點數等）與歷史罰分照常，輪替不寫死。
    for _ht in sorted(_HINT_BONUS.get(spec.get("_hint"), set())):
        if _ht not in options and (spec.get("series")
                                   or spec.get("title_zh")
                                   or spec.get("title")):
            options.append(_ht)
    # 合理性守門（Mo 2026-12-24）：圖表類需>=2數據點，單一數字
    # 不得選柱狀/折線/圓餅等對比圖；無適配降級大數字卡不卡片。
    _needs_two = {"bar_compare", "column_compare", "line_trend",
                  "pie_chart", "donut_share", "share_bar",
                  "ranking_list", "vs_cards", "heatmap_tiles",
                  "flow_arrows", "waterfall", "radar", "funnel",
                  "scatter", "area_stack", "mini_bars_array",
                  "candlestick"}
    _n = len([r for r in (spec.get("series") or [])
              if r.get("value") is not None])
    if _n < 2:
        options = [o for o in options if o not in _needs_two]
    if not options:
        options = ["bignum_cards"]
        print(f"[Rationality] kind={kind} n={_n} 無適配降級 bignum_cards")
    used_list = list(used_this_episode or [])
    used = set(used_list)
    # 近期使用計分：最近一集權重最高，往前遞減
    score: dict[str, float] = {}
    type_score: dict[str, float] = {}
    type_count: dict[str, int] = {}
    last_used_age: dict[str, int] = {}
    for age, entry in enumerate(reversed(history or [])):
        weight = 1.0 / (age + 1)
        for combo in entry.get("combos") or []:
            score[combo] = score.get(combo, 0.0) + weight
            _t = combo.split("/")[0]
            type_score[_t] = type_score.get(_t, 0.0) + weight
            type_count[_t] = type_count.get(_t, 0) + 1
            last_used_age.setdefault(_t, age)
    candidates = []
    for rank, chart_type in enumerate(options):
        for lrank, layout in enumerate(LAYOUTS):
            if chart_type == "index_gauge" and layout != "full":
                continue
            if chart_type == "timeline_events" and layout == "card_array":
                continue
            if chart_type in _FULL_ONLY and layout not in (
                    "full", "top_title_bottom_chart", "grok_long_panel"):
                continue
            if chart_type in WOW_TECHNIQUES and layout == "grok_long_panel":
                continue  # wow幕不走layout variant，grok只給真的畫得出來的幕
            if chart_type == "vs_cards" and len(spec.get("series") or []) != 2:
                continue
            if chart_type == "heatmap_tiles" and len(spec.get("series") or []) < 3:
                continue
            _n = len(spec.get("series") or [])
            if chart_type in ("pie_chart", "donut_share", "share_bar",
                              "waterfall") and _n < 2:
                continue
            if chart_type in ("candlestick", "area_stack",
                              "funnel", "scatter") and _n < 3:
                continue
            # 雷達圖至少5同口徑維度（Mo 2026-12-24：PCE三值混
            # 年增月增畫怪三角形）；不合格降級橫條比較在池內。
            if chart_type == "radar":
                try:
                    from media.rationality_gate import radar_eligible
                    if not radar_eligible(spec.get("series")):
                        continue
                except Exception:
                    continue
            # VS兩側須實質內容，空標題框禁止（同批截圖）。
            if chart_type == "vs_cards":
                try:
                    from media.rationality_gate import vs_eligible
                    if not vs_eligible((spec.get("series") or [])[:2]):
                        continue
                except Exception:
                    pass
            # 溫度計/進度環只收真正的 0-100 指數/佔比：負值不取
            # abs 冒充（資金費率 -0.01% 不是恐懼指數 0.01），
            # 無 value 也不硬套（2026-12-22 日報根因）。
            _v0 = (spec.get("series") or [{}])[0].get("value")
            if chart_type == "thermometer" and not (
                    kind == "index" and _v0 is not None
                    and 0 <= float(_v0) <= 100):
                continue
            if chart_type in ("gauge_arc", "index_gauge") and not (
                    _v0 is not None and 0 <= float(_v0) <= 100):
                continue
            if chart_type == "progress_ring" and not (
                    kind in ("index", "share") and _v0 is not None
                    and 0 <= float(_v0) <= 100):
                continue
            combo = f"{chart_type}/{layout}"
            # 類型層級也輪替（Mo 2026-12-19：真的輪、不是假的寫死）。
            # 只罰 combo 時前四集同類型只換版面，看起來還是同一支；
            # 類型歷史罰分讓圖表種類本身跨集換，版面同集分散。
            # 長期未用加權（Mo 2026-12-19：全部技巧輪流用，
            # 學新忘舊/固定那幾項禁止）：從未用或越久沒用，
            # 罰分越低，確保每個技巧遲早被排到；總次數也計入，
            # 分布拉平，不讓熱門技巧長期霸榜。成效差只降頻
            # （歷史罰分自然調節），技巧永不從庫中移除。
            _stale = last_used_age.get(chart_type, 99)
            _stale_bonus = min(_stale, 12) * 1.2
            penalty = (score.get(combo, 0.0) * 10
                       + type_score.get(chart_type, 0.0) * 5
                       + type_count.get(chart_type, 0) * 0.35
                       - _stale_bonus
                       + 1.5 * sum(1 for c in used_list
                                   if "/" in c
                                   and c.split("/")[1] == layout))
            if combo in used:
                penalty += 1000  # 同集組合不重複（硬規則，歷史權重不可蓋過）
            _type_count = sum(1 for c in used_list
                              if c.split("/")[0] == chart_type)
            if _type_count:
                # 同集同類型依次數加重（Mo 2026-12-18：news/quote 卡
                # 交替重複、版型換了還是每天同一支的感覺）
                penalty += 8 * _type_count
            if used_list and chart_type == used_list[-1].split("/")[0]:
                penalty += 50  # 連續幕版型必須明顯不同
            # GROK長片版型優先（Mo 2026-12-24 14:07：下一支日報起使用）：
            # 本集尚未用grok且上一集未用時加分，保證下一支日報至少
            # 一幕grok_long_panel；同集用過後不再加分，輪替分散不霸版。
            if layout == "grok_long_panel":
                _used_layouts = [c.split("/")[1] for c in used_list
                                 if "/" in c]
                _last_layouts = [c.split("/")[1]
                                 for c in ((history or [{}])[-1].get("combos")
                                           or []) if "/" in c] \
                    if history else []
                if ("grok_long_panel" not in _used_layouts
                        and "grok_long_panel" not in _last_layouts):
                    penalty -= 6.0
            # 適合度微調：同分時選性質最合、版面最穩者（決定性）
            if chart_type in _HINT_BONUS.get(spec.get("_hint"), set()):
                # 情境對位優先驚艷手法；加分須蓋過長期未用獎勵上限
                # (12*1.2=14.4)，否則 hint 幕仍被冷門圖表搶走；
                # 近期用過的歷史罰分仍可蓋過，跨集照常輪替。
                penalty -= 20.0
            candidates.append((penalty + rank * 0.1 + lrank * 0.01,
                               chart_type, layout, combo))
    candidates.sort()
    _, chart_type, layout, combo = candidates[0]
    return {"chart_type": chart_type, "layout": layout, "combo": combo,
            "kind": kind,
            "reason": f"kind={kind};least_recently_used:{combo}"}


def load_history(path) -> list[dict]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def record_history(path, date_str: str, combos: list[str],
                   keep: int = 40) -> list[dict]:
    history = [h for h in load_history(path) if h.get("date") != date_str]
    history.append({"date": date_str, "combos": list(combos)})
    history = history[-keep:]
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(history, ensure_ascii=False, indent=2),
                 encoding="utf-8")
    return history


def check_safe_area(boxes: list[list[float]]) -> dict:
    """幾何檢查：所有內容框必須在 SAFE_RECT 內（zoom 後仍不裁切）。"""
    x0, y0, x1, y1 = SAFE_RECT
    bad = [b for b in boxes
           if b[0] < x0 or b[1] < y0 or b[2] > x1 or b[3] > y1]
    return {"safe_rect": list(SAFE_RECT), "violations": bad,
            "ok": not bad}


# ---------- 繪製（全部在 SAFE_RECT 內，emphasis 0..1 逐項揭示） ----------

def _rr(d, box, radius, **kw):
    """安全圓角矩形：半徑不超過最小邊一半，小柱/小段不炸 PIL。"""
    w, h = box[2] - box[0], box[3] - box[1]
    if w <= 0 or h <= 0:
        return
    r = max(0, min(radius, int(min(w, h) // 2) - 1))
    d.rounded_rectangle(box, r, **kw)


def _canvas(title, source):
    img = Image.new("RGB", (W, H), _charts.BG)
    d = ImageDraw.Draw(img)
    d.line([(SAFE_RECT[0], SUBTITLE_TOP), (SAFE_RECT[2], SUBTITLE_TOP)],
           fill=(214, 210, 198), width=2)
    d.rectangle([SAFE_RECT[0], SAFE_RECT[1], SAFE_RECT[0] + 16,
                 SAFE_RECT[1] + 86], fill=_charts.ACCENT)
    font = _charts._fit_font(d, title, SAFE_RECT[2] - SAFE_RECT[0] - 80, 72)
    d.text((SAFE_RECT[0] + 44, SAFE_RECT[1] - 4), title, font=font,
           fill=_charts.INK)
    if source:
        d.text((SAFE_RECT[0], SUBTITLE_TOP - 56), source,
               font=_charts._font(30), fill=_charts.MUTED)
    return img, d


def _count_up(display: str, value: float, progress: float) -> str:
    """數字 count-up：progress<1 時顯示部分值，保留單位後綴與小數位。

    display 形如 "70 億美元"/"+49.3%"/"46,930美元"：只對數值部分
    count-up，單位不消失（GitHub test render 實幀抓到中途變裸數字）。
    """
    if progress >= 1:
        return display
    import re as _re
    m = _re.match(r"^([+-]?[\d,]+(?:\.\d+)?)(.*)$", str(display).strip())
    if not m or not value:
        # 文字卡重點（無數字）或 value 缺失：原文顯示，絕不把
        # 「561萬顆是什麼意思」count-up 成「0萬顆」（2026-12-23）
        return display
    suffix = m.group(2)
    # 揭示剛開始時不得顯示 0.00 億這類假零值（2026-12-17 缺陷）：
    # count-up 從 50% 起跳，畫面上的數字永遠接近真值量級。
    progress = 0.5 + 0.5 * max(progress, 0.0)
    shown = value * progress
    # value 與 display 數值量級不同時（如 value=7e9、display="70 億"）
    # 以 display 數值為準 count-up，避免顯示天文數字。
    if m:
        try:
            disp_val = float(m.group(1).replace(",", ""))
            if disp_val and abs(value) > abs(disp_val) * 100:
                shown = disp_val * progress
                value = disp_val
        except ValueError:
            pass
    num = m.group(1) if m else ""
    # 正負號前綴全程保留（+3.6% count-up 中途不得變 1.8% 裸值，
    # 方向資訊消失屬動畫×目的違規 2026-12-25 審計）
    sign_prefix = "+" if num.startswith("+") and shown >= 0 else ""
    if "." in num:
        dec = len(num.split(".")[1])
        return f"{sign_prefix}{shown:,.{min(dec,2)}f}{suffix}"
    return f"{sign_prefix}{shown:,.0f}{suffix}"


def _reveal(i: int, n: int, emphasis: float) -> float:
    """第 i 項的揭示進度：依序亮起，每項 0..1。"""
    if n <= 1:
        return emphasis
    start = i / n * 0.7
    return max(0.0, min(1.0, (emphasis - start) / 0.3))


# ---------- 驚艷五手法（真實照片背景＋巨字/半透明卡） ----------

def _wow_bg(spec, blur=False, darken=0.45):
    """全幅背景：spec.bg_image 真實照片裁切填滿＋壓暗；缺圖深色漸層。

    文字永遠在壓暗層之上、SAFE_RECT 內，不蓋臉（照片主體被壓暗
    當背景層，巨字置中下段，避開字幕保留區）。
    """
    from PIL import ImageFilter
    bg_path = spec.get("bg_image")
    if bg_path:
        try:
            im = Image.open(bg_path).convert("RGB")
            scale = max(W / im.width, H / im.height)
            im = im.resize((int(im.width * scale) + 1,
                            int(im.height * scale) + 1), Image.LANCZOS)
            x = (im.width - W) // 2
            y = (im.height - H) // 2
            im = im.crop((x, y, x + W, y + H))
            if blur:
                im = im.filter(ImageFilter.GaussianBlur(14))
            black = Image.new("RGB", (W, H), (8, 14, 28))
            return Image.blend(im, black, darken)
        except Exception:
            pass
    img = Image.new("RGB", (W, H), (16, 28, 52))
    d = ImageDraw.Draw(img)
    for yy in range(H):
        t = yy / H
        d.line([(0, yy), (W, yy)],
               fill=(int(16 + 10 * t), int(28 + 26 * t), int(52 + 30 * t)))
    return img


def _render_wow(spec, ct, emphasis):
    series = list(spec.get("series") or [])[:5]
    title = str(spec.get("title_zh") or "本集重點")
    x0, y0, x1, y1 = SAFE_RECT
    white, soft = (255, 255, 255), (214, 222, 235)
    if ct == "translucent_card":
        img = _wow_bg(spec, blur=True, darken=0.55)
        d = ImageDraw.Draw(img, "RGBA")
        _rr(d, [x0, y0 + 60, x1, y1 - 10], 36,
                            fill=(10, 18, 36, 205))
        d.text((x0 + 70, y0 + 130), title,
               font=_charts._fit_font(d, title, x1 - x0 - 140, 72),
               fill=white)
        values = [abs(float(s.get("value") or 0)) for s in series] or [1]
        vmax = max(values) or 1
        for i, s in enumerate(series[:4]):
            p = _reveal(i, len(series), emphasis)
            yy = y0 + 262 + i * 106
            d.text((x0 + 70, yy + 30), str(s.get("label", "")),
                   font=_charts._font(46), fill=soft, anchor="lm")
            bw = (x1 - x0 - 760) * values[i] / vmax * p
            _rr(d, [x0 + 470, yy, x0 + 470 + bw, yy + 60],
                                14, fill=_charts.ACCENT if s.get("highlight")
                                else _charts.TEAL)
            disp = _count_up(str(s.get("display") or s.get("value")),
                             float(s.get("value") or 0), p)
            d.text((x1 - 70, yy + 30), disp,
                   font=_charts._font(54, True), fill=white, anchor="rm")
        if spec.get("source_note"):
            d.text((x0 + 70, y1 - 70), str(spec["source_note"]),
                   font=_charts._font(30), fill=soft)
        return img
    img = _wow_bg(spec, darken=0.5)
    d = ImageDraw.Draw(img)
    if ct == "section_title":
        num = str(spec.get("_section_no") or "")
        if num:
            d.text((x0 + 10, 250), num, font=_charts._font(150, True),
                   fill=_charts.ACCENT)
        d.rectangle([x0 + 10, 450, x0 + 190, 466], fill=_charts.ACCENT)
        d.text((x0 + 10, 510), title,
               font=_charts._fit_font(d, title, x1 - x0 - 20, 130),
               fill=white)
        dots = int(spec.get("_section_total") or 0)
        cur = int(spec.get("_section_idx") or 0)
        for i in range(min(dots, 8)):
            cx = x0 + 30 + i * 64
            d.ellipse([cx, 720, cx + 30, 750],
                      fill=_charts.ACCENT if i == cur else (120, 130, 150))
        return img
    if ct == "checklist_card":
        _rr(d, [x0 + 180, y0 + 110, x1 - 180, y1 - 110], 36,
                            fill=(250, 248, 242))
        d.text(((x0 + x1) // 2, y0 + 140), title,
               font=_charts._fit_font(d, title, x1 - x0 - 520, 76),
               fill=_charts.INK, anchor="mm")
        # 標題去重：無條目時不把卡片標題再當第一條列一次
        items = series or [{"display": "本集重點"}]
        if len(items) < 2:
            # 單條目 checklist 會變大半空白卡（2026-12-23 scene17）：
            # 改大字置中填滿卡面，標籤在下。
            txt = str(items[0].get("display") or items[0].get("label", ""))
            d.text(((x0 + x1) // 2, (y0 + y1) // 2 - 40), txt,
                   font=_charts._fit_font(d, txt, x1 - x0 - 560, 210),
                   fill=_charts.INK, anchor="mm")
            lab = str(items[0].get("label", ""))
            if lab and lab != txt and lab != title:
                d.text(((x0 + x1) // 2, (y0 + y1) // 2 + 110), lab,
                       font=_charts._font(56, True), fill=_charts.TEAL,
                       anchor="mm")
            return img
        for i, s in enumerate(items[:4]):
            p = _reveal(i, len(items), emphasis)
            yy = y0 + 280 + i * 128
            _rr(d, [x0 + 300, yy, x0 + 372, yy + 72], 16,
                                outline=_charts.TEAL, width=6)
            if p > 0.5:
                d.line([(x0 + 314, yy + 38), (x0 + 332, yy + 56),
                        (x0 + 360, yy + 16)], fill=_charts.TEAL, width=10)
            txt = str(s.get("display") or s.get("label", ""))
            d.text((x0 + 430, yy + 36), txt,
                   font=_charts._fit_font(d, txt, x1 - x0 - 900, 58),
                   fill=_charts.INK, anchor="lm")
        return img
    # number_impact / full_bigtext：巨字數字＋標籤（衝擊幕字更大）
    s0 = series[0] if series else {}
    disp = _count_up(str(s0.get("display") or s0.get("value") or title),
                     float(s0.get("value") or 0), emphasis)
    if disp != title:  # 巨字已是標題時不再畫小標題（去重）
        d.text(((x0 + x1) // 2, 190), title,
               font=_charts._fit_font(d, title, x1 - x0 - 60, 72),
               fill=soft, anchor="mm")
    size = 300 if ct == "number_impact" else 240
    font = _charts._fit_font(d, disp, x1 - x0 - 40, size)
    d.text(((x0 + x1) // 2 + 6, 470), disp, font=font,
           fill=(0, 0, 0), anchor="mm")
    d.text(((x0 + x1) // 2, 464), disp, font=font, fill=white,
           anchor="mm")
    label = str(s0.get("label", ""))
    if label and label != title:
        d.text(((x0 + x1) // 2, 660), label,
               font=_charts._font(64, True), fill=_charts.ACCENT,
               anchor="mm")
    if s0.get("pct_display"):
        d.text(((x0 + x1) // 2, 750), str(s0["pct_display"]),
               font=_charts._font(84, True),
               fill=_charts.UP if float(s0.get("pct") or 0) >= 0
               else (255, 120, 100), anchor="mm")
    if spec.get("source_note"):
        d.text((x0, SUBTITLE_TOP - 56), str(spec["source_note"]),
               font=_charts._font(30), fill=soft)
    return img


def render_presentation(spec: dict, presentation: dict,
                        emphasis: float = 1.0) -> Image.Image:
    """依輪替選定的呈現繪製一幀（emphasis 驅動逐項揭示/count-up）。"""
    ct = presentation["chart_type"]
    layout = presentation["layout"]
    if ct in WOW_TECHNIQUES:
        return _render_wow(spec, ct, emphasis)
    series = list(spec.get("series") or [])[:12 if ct == "line_trend" else 6]
    try:
        from media.rationality_gate import sanitize_series
        series = sanitize_series(series)
    except Exception:
        pass
    title = str(spec.get("title_zh") or "數據圖表")
    # 標題只畫一次：fallback 內圖改為不帶 header（見下方 else），
    # 來源註記改由外層 canvas 畫，不再內外各一份重複
    # （2026-12-22 日報：標題 fallback 內圖重複根因）。
    # 版型變體自帶標題帶時底層不重畫標題（橘條壓標題缺陷：
    # top_title/grok 標題與 canvas 標題重疊半遮）
    _canvas_title = "" if layout in ("top_title_bottom_chart",
                                     "grok_long_panel") else title
    img, d = _canvas(_canvas_title, str(spec.get("source_note") or ""))
    x0, y0, x1, y1 = SAFE_RECT
    top = y0 + 150
    # 版面輪替：左圖右條列時圖表區縮左、右側放條列摘要
    chart_right = x1
    if layout == "left_chart_right_list" and ct not in (
            "ranking_list", "timeline_events", "bignum_cards"):
        chart_right = x0 + int((x1 - x0) * 0.62)
        lx = chart_right + 50
        for i, s in enumerate(series[:4]):
            p = _reveal(i, len(series), emphasis)
            if p <= 0:
                continue
            yy = top + 40 + i * 130
            _rr(d, [lx, yy, x1, yy + 104], 18,
                                fill=(255, 255, 255))
            d.text((lx + 28, yy + 14), str(s.get("label", "")),
                   font=_charts._font(38), fill=_charts.MUTED)
            disp = _count_up(str(s.get("display") or s.get("value")),
                             float(s.get("value") or 0), p)
            d.text((lx + 28, yy + 54), disp, font=_charts._font(46, True),
                   fill=_charts.ACCENT if s.get("highlight")
                   else _charts.INK)
    values = [float(s.get("value") or 0) for s in series] or [0]
    vmax = max(abs(v) for v in values) or 1.0
    # 無數值不空白：數值型呈現拿到空 series / 全 value=None 時，
    # 降級為文字重點卡（用旁白子句/標籤原文），絕不畫空白幕或
    # 假 0（2026-12-22 日報根因）。
    _numeric_ct = {
        "line_trend", "column_compare", "share_bar", "donut_share",
        "pie_chart", "candlestick", "waterfall", "area_stack",
        "radar", "funnel", "scatter", "heatmap_tiles", "vs_cards",
        "progress_ring", "thermometer", "gauge_arc", "index_gauge",
        "bar_compare", "price_change", "milestone_steps",
        "flow_arrows", "mini_bars_array", "ranking_list"}
    _chart_ct = {"bar_compare", "column_compare", "candlestick",
                 "line_trend", "waterfall", "amount_compare",
                 "share_bar", "pie_chart", "donut_share"}
    if ct in _chart_ct and series:
        try:
            from media.rationality_gate import chart_eligible
            _ok = chart_eligible(series, ct)
        except Exception:
            _ok = False
        if not _ok:
            # 不懂圖卡就不要用（Mo 2026-12-25）：降級大數字文字行
            lines = []
            for s in series[:3]:
                txt = " ".join(x for x in (str(s.get("label") or ""),
                               str(s.get("display") or "")) if x).strip()
                if txt and txt not in lines:
                    lines.append(txt)
            if not lines:
                lines = [title]
            _rr(d, [x0 + 120, top + 60, x1 - 120, y1 - 60], 32,
                fill=(255, 255, 255), outline=_charts.ACCENT, width=6)
            for i, line in enumerate(lines):
                yy = top + 220 + i * 150
                d.text(((x0 + x1) // 2, yy), line,
                       font=_charts._fit_font(d, line, x1 - x0 - 360, 84),
                       fill=_charts.INK, anchor="mm")
            return img
    if ct in _numeric_ct and not any(
            s.get("value") is not None for s in series):
        lines = []
        for s in list(spec.get("events") or []) + series:
            for key in ("display", "text", "label"):
                txt = str(s.get(key) or "").strip()
                if txt and txt != title and txt not in lines:
                    lines.append(txt)
        if not lines:
            for key in ("display", "sub_zh", "text"):
                txt = str(spec.get(key) or "").strip()
                if txt and txt != title:
                    lines.append(txt)
        if not lines:
            lines = ["本集重點"]
        _rr(d, [x0 + 120, top + 60, x1 - 120, y1 - 60], 32,
            fill=(255, 255, 255), outline=_charts.ACCENT, width=6)
        for i, line in enumerate(lines[:3]):
            yy = top + 220 + i * 150
            d.ellipse([x0 + 220, yy - 22, x0 + 264, yy + 22],
                      fill=_charts.ACCENT)
            d.text((x0 + 320, yy), line,
                   font=_charts._fit_font(d, line, x1 - x0 - 640, 76),
                   fill=_charts.INK, anchor="lm")
        return img

    if ct == "line_trend":
        # 誠實軸（技巧77，2027-01-02 審計修）：舊畫法 values/vmax
        # 從 0 起算、負值畫到框外、無刻度無單位。改 lo/hi 實值
        # 刻度＋單位，截斷軸靠刻度數字明標；逐段畫出（75）與
        # 事件標記（76）同步 emphasis。
        lo_v, hi_v = min(values), max(values)
        pad_v = (hi_v - lo_v) * 0.12 or 1.0
        lo_v, hi_v = lo_v - pad_v, hi_v + pad_v
        plot_l, plot_r = x0 + 190, chart_right - 80
        plot_t, plot_b = top + 90, y1 - 110
        for k in range(5):
            v = lo_v + (hi_v - lo_v) * k / 4
            gy = plot_b - (plot_b - plot_t) * k / 4
            d.line([(plot_l, gy), (plot_r, gy)],
                   fill=(222, 218, 205), width=2)
            d.text((plot_l - 18, gy), f"{v:,.0f}" if abs(v) >= 10
                   else f"{v:.1f}", font=_charts._font(30),
                   fill=_charts.MUTED, anchor="rm")
        if spec.get("y_unit"):
            d.text((plot_l - 18, plot_t - 42), str(spec["y_unit"]),
                   font=_charts._font(30, True), fill=_charts.MUTED,
                   anchor="rm")
        pts = []
        for i in range(len(series)):
            px = plot_l + i * (plot_r - plot_l) / max(1, len(series) - 1)
            py = plot_b - (values[i] - lo_v) / (hi_v - lo_v) * (
                plot_b - plot_t)
            pts.append((px, py))
        shown = max(2, int(len(pts) * (0.2 + 0.8 * emphasis)))
        if shown >= 2:
            d.line(pts[:shown], fill=_charts.TEAL, width=10, joint="curve")
        tick_idx = sorted({0, len(series) - 1} | {
            round((len(series) - 1) * k / 5) for k in range(6)})
        for i, (px, py) in enumerate(pts[:shown]):
            hl = series[i].get("highlight") or i == shown - 1
            r = 20 if hl else 13
            d.ellipse([px - r, py - r, px + r, py + r],
                      fill=_charts.ACCENT if hl else _charts.TEAL)
            if hl or i in (0, shown - 1):
                d.text((px, py - 64), str(series[i].get("display") or ""),
                       font=_charts._font(42, hl), fill=_charts.INK,
                       anchor="mm")
            if i in tick_idx:
                d.text((px, y1 - 44), str(series[i].get("time_label")
                                          or series[i].get("label", "")),
                       font=_charts._font(36), fill=_charts.MUTED,
                       anchor="mm")
        for n, ev in enumerate(spec.get("events") or []):
            try:
                ei = int(ev.get("point_index", -1))
            except (TypeError, ValueError):
                continue
            if not (0 <= ei < shown):
                continue
            ex, ey = pts[ei]
            dy = -110 if n % 2 == 0 else 110
            d.line([(ex, ey), (ex, ey + dy)], fill=_charts.MUTED, width=3)
            d.text((ex, ey + dy - 8 if dy < 0 else ey + dy + 8),
                   str(ev.get("label_zh") or ""),
                   font=_charts._font(36, True), fill=_charts.INK,
                   anchor="ms" if dy < 0 else "ma")
    elif ct == "column_compare":
        n = len(series)
        slot = (chart_right - x0 - 80) / max(1, n)
        base_y = y1 - 110
        for i, s in enumerate(series):
            p = _reveal(i, n, emphasis)
            cx = x0 + 40 + slot * i + slot / 2
            bh = (abs(values[i]) / vmax) * (base_y - top - 130) * p
            try:
                from media.rationality_gate import flow_sign
                _fs = flow_sign(s)
            except Exception:
                _fs = 0
            color = (_charts.DOWN if _fs < 0
                     else _charts.UP if _fs > 0
                     else _charts.ACCENT if s.get("highlight")
                     else _charts.TEAL if values[i] >= 0
                     else _charts.DOWN)
            _rr(d, [cx - slot * 0.3, base_y - bh,
                                 cx + slot * 0.3, base_y], 14, fill=color)
            disp = _count_up(str(s.get("display") or values[i]),
                             values[i], p)
            d.text((cx, base_y - bh - 52), disp,
                   font=_charts._font(48, bool(s.get("highlight"))),
                   fill=_charts.INK, anchor="mm")
            d.text((cx, base_y + 18), str(s.get("label", "")),
                   font=_charts._font(40), fill=_charts.MUTED, anchor="ma")
        d.line([(x0 + 20, base_y), (chart_right - 20, base_y)],
               fill=_charts.MUTED, width=3)
    elif ct in ("share_bar", "donut_share"):
        total = sum(abs(v) for v in values) or 1.0
        colors = [_charts.ACCENT, _charts.TEAL, (241, 196, 15),
                  (120, 190, 90), _charts.BAR_MUTED, _charts.MUTED]
        if ct == "share_bar":
            bx, bw, by = x0 + 40, chart_right - x0 - 80, top + 180
            cursor = bx
            for i, s in enumerate(series):
                p = _reveal(i, len(series), emphasis)
                seg = bw * abs(values[i]) / total * p
                if seg > 4:
                    _rr(d, [cursor, by, cursor + seg, by + 150],
                                        12, fill=colors[i % len(colors)])
                cursor += bw * abs(values[i]) / total
            for i, s in enumerate(series):
                yy = by + 220 + i * 78
                d.rectangle([x0 + 40, yy + 8, x0 + 76, yy + 44],
                            fill=colors[i % len(colors)])
                d.text((x0 + 100, yy),
                       f"{s.get('label','')}  {s.get('display','')}",
                       font=_charts._font(46, bool(s.get("highlight"))),
                       fill=_charts.INK)
        else:
            cx, cy, r = (x0 + chart_right) // 2, (top + y1) // 2 + 30, 250
            start = -90.0
            for i, s in enumerate(series):
                sweep = 360 * abs(values[i]) / total * _reveal(
                    i, len(series), emphasis)
                if sweep > 1:
                    d.pieslice([cx - r, cy - r, cx + r, cy + r],
                               start, start + sweep,
                               fill=colors[i % len(colors)])
                start += 360 * abs(values[i]) / total
            d.ellipse([cx - 140, cy - 140, cx + 140, cy + 140],
                      fill=_charts.BG)
            hl = next((s for s in series if s.get("highlight")), series[0])
            d.text((cx, cy - 30), str(hl.get("display", "")),
                   font=_charts._font(76, True), fill=_charts.INK, anchor="mm")
            d.text((cx, cy + 56), str(hl.get("label", "")),
                   font=_charts._font(40), fill=_charts.MUTED, anchor="mm")
            for i, s in enumerate(series):
                yy = top + 30 + i * 72
                d.rectangle([x1 - 430, yy + 8, x1 - 394, yy + 44],
                            fill=colors[i % len(colors)])
                d.text((x1 - 370, yy),
                       f"{s.get('label','')} {s.get('display','')}",
                       font=_charts._font(42), fill=_charts.INK)
    elif ct == "ranking_list":
        ordered = sorted(series, key=lambda s: -abs(float(s.get("value") or 0)))
        for i, s in enumerate(ordered):
            p = _reveal(i, len(ordered), emphasis)
            if p <= 0:
                continue
            yy = top + 20 + i * 118
            _rr(d, [x0 + 20, yy, x1 - 20, yy + 96], 18,
                                fill=(255, 255, 255))
            d.ellipse([x0 + 48, yy + 18, x0 + 108, yy + 78],
                      fill=_charts.ACCENT if i == 0 else _charts.BAR_MUTED)
            d.text((x0 + 78, yy + 48), str(i + 1),
                   font=_charts._font(40, True), fill=(255, 255, 255),
                   anchor="mm")
            d.text((x0 + 140, yy + 48), str(s.get("label", "")),
                   font=_charts._font(48, i == 0), fill=_charts.INK,
                   anchor="lm")
            bar_w = (x1 - x0 - 900) * abs(float(s.get("value") or 0)) / vmax * p
            _rr(d, [x0 + 640, yy + 30, x0 + 640 + bar_w, yy + 66],
                                10, fill=_charts.TEAL if i else _charts.ACCENT)
            disp = _count_up(str(s.get("display") or s.get("value")),
                             float(s.get("value") or 0), p)
            d.text((x1 - 60, yy + 48), disp, font=_charts._font(52, True),
                   fill=_charts.INK, anchor="rm")
    elif ct == "timeline_events":
        events = list(spec.get("events") or series)[:5]
        axis_y = (top + y1) // 2
        d.line([(x0 + 60, axis_y), (x1 - 60, axis_y)],
               fill=_charts.BAR_MUTED, width=8)
        for i, ev in enumerate(events):
            p = _reveal(i, len(events), emphasis)
            if p <= 0:
                continue
            px = x0 + 160 + i * (x1 - x0 - 320) / max(1, len(events) - 1)
            d.ellipse([px - 22, axis_y - 22, px + 22, axis_y + 22],
                      fill=_charts.ACCENT if ev.get("highlight")
                      else _charts.TEAL)
            above = i % 2 == 0
            ty = axis_y - 190 if above else axis_y + 70
            d.line([(px, axis_y), (px, ty + (90 if above else 0))],
                   fill=_charts.MUTED, width=4)
            _lab = str(ev.get("time_label") or ev.get("label", ""))
            _disp = str(ev.get("display") or ev.get("text", ""))
            # 同名標籤重複（盤面觀察 x3）不畫標籤，只畫內容
            _labs = [str(e.get("time_label") or e.get("label", ""))
                     for e in events]
            if _lab and _labs.count(_lab) > 1:
                _lab = ""
            # 文字夾在安全區內不切字（左端子句被裁缺陷）
            _slot = (x1 - x0 - 320) / max(1, len(events) - 1) \
                if len(events) > 1 else (x1 - x0)
            _maxw = int(min(_slot + 160, x1 - x0 - 80))
            _cx = max(x0 + _maxw // 2, min(px, x1 - _maxw // 2))
            if _lab:
                d.text((_cx, ty), _lab,
                       font=_charts._fit_font(d, _lab, _maxw, 42),
                       fill=_charts.ACCENT, anchor="ma")
                d.text((_cx, ty + 58), _disp,
                       font=_charts._fit_font(d, _disp, _maxw, 40),
                       fill=_charts.INK, anchor="ma")
            else:
                d.text((_cx, ty + 29), _disp,
                       font=_charts._fit_font(d, _disp, _maxw, 44),
                       fill=_charts.INK, anchor="ma")
    elif ct == "bignum_cards":
        n = min(len(series), 3)
        card_w = min((x1 - x0 - 60 * (n - 1)) / max(1, n), 620)
        x0 = x0 + ((x1 - x0) - (card_w * n + 60 * (n - 1))) // 2
        for i, s in enumerate(series[:n]):
            p = _reveal(i, n, emphasis)
            cx0 = x0 + i * (card_w + 60)
            lift = int(26 * (1 - p))
            _rr(d, [cx0, top + 90 + lift, cx0 + card_w,
                                 y1 - 60 + lift], 28, fill=(255, 255, 255),
                                outline=_charts.ACCENT if s.get("highlight")
                                else (220, 216, 204), width=6)
            d.text((cx0 + card_w / 2, top + 190 + lift),
                   str(s.get("label", "")), font=_charts._font(46),
                   fill=_charts.MUTED, anchor="mm")
            disp = _count_up(str(s.get("display") or s.get("value")),
                             float(s.get("value") or 0), p)
            font = _charts._fit_font(d, disp, card_w - 60, 130)
            d.text((cx0 + card_w / 2, top + 360 + lift), disp, font=font,
                   fill=_charts.ACCENT if s.get("highlight") else _charts.INK,
                   anchor="mm")
            if s.get("pct_display"):
                d.text((cx0 + card_w / 2, top + 470 + lift),
                       str(s["pct_display"]), font=_charts._font(64, True),
                       fill=_charts.UP if float(s.get("pct") or 0) >= 0
                       else _charts.DOWN, anchor="mm")
    elif ct == "heatmap_tiles":
        # 漲跌熱力格：方塊顏色深淺=幅度，綠漲紅跌（台股慣例相反於美股，
        # 幣圈日報沿用既有 UP 綠/DOWN 紅，與全頻道一致）
        n = len(series)
        cols = 3 if n > 4 else 2
        rows = (n + cols - 1) // cols
        tw = (x1 - x0 - 40 * (cols - 1)) / cols
        th = min((y1 - top - 40 * (rows - 1)) / rows, 300)
        for i, s in enumerate(series):
            p = _reveal(i, n, emphasis)
            if p <= 0:
                continue
            cx0 = x0 + (i % cols) * (tw + 40)
            cy0 = top + 30 + (i // cols) * (th + 40)
            v = float(s.get("value") or 0)
            base = _charts.UP if v >= 0 else _charts.DOWN
            frac = 0.25 + 0.75 * min(1.0, abs(v) / vmax) * p
            color = tuple(int(247 + (c - 247) * frac) for c in base)
            _rr(d, [cx0, cy0, cx0 + tw, cy0 + th], 24,
                                fill=color,
                                outline=_charts.ACCENT if s.get("highlight")
                                else None, width=6)
            ink = (255, 255, 255) if frac > 0.55 else _charts.INK
            d.text((cx0 + tw / 2, cy0 + th / 2 - 52),
                   str(s.get("label", "")), font=_charts._font(48, True),
                   fill=ink, anchor="mm")
            disp = _count_up(str(s.get("display") or v), v, p)
            d.text((cx0 + tw / 2, cy0 + th / 2 + 42), disp,
                   font=_charts._fit_font(d, disp, tw - 60, 84),
                   fill=ink, anchor="mm")
    elif ct == "vs_cards":
        # 雙幣/雙值 VS 對比卡
        mid = (x0 + x1) // 2
        for i, s in enumerate(series[:2]):
            p = _reveal(i, 2, emphasis)
            cx0 = x0 + 20 if i == 0 else mid + 90
            cx1 = mid - 90 if i == 0 else x1 - 20
            lift = int(30 * (1 - p))
            _rr(d, [cx0, top + 60 + lift, cx1, y1 - 60 + lift],
                                32, fill=(255, 255, 255),
                                outline=_charts.TEAL if i == 0
                                else _charts.ACCENT, width=8)
            d.text(((cx0 + cx1) / 2, top + 170 + lift),
                   str(s.get("label", "")), font=_charts._font(64, True),
                   fill=_charts.INK, anchor="mm")
            disp = _count_up(str(s.get("display") or s.get("value")),
                             float(s.get("value") or 0), p)
            d.text(((cx0 + cx1) / 2, top + 320 + lift), disp,
                   font=_charts._fit_font(d, disp, cx1 - cx0 - 80, 140),
                   fill=_charts.TEAL if i == 0 else _charts.ACCENT,
                   anchor="mm")
            if s.get("pct_display"):
                d.text(((cx0 + cx1) / 2, top + 450 + lift),
                       str(s["pct_display"]), font=_charts._font(72, True),
                       fill=_charts.UP if float(s.get("pct") or 0) >= 0
                       else _charts.DOWN, anchor="mm")
        r = int(74 * min(1.0, emphasis * 1.4))
        if r > 8:
            cy = (top + y1) // 2
            d.ellipse([mid - r, cy - r, mid + r, cy + r],
                      fill=_charts.INK)
            d.text((mid, cy), "VS", font=_charts._font(64, True),
                   fill=(255, 255, 255), anchor="mm")
    elif ct == "progress_ring":
        s0 = series[0] if series else {}
        # 不取 abs：負值不是進度（choose 已擋，繪製層再守一次）
        v = max(0.0, min(100.0, float(s0.get("value") or 0)))
        cx, cy, r = (x0 + chart_right) // 2, (top + y1) // 2 + 20, 260
        d.arc([cx - r, cy - r, cx + r, cy + r], 0, 360,
              fill=(226, 222, 210), width=64)
        sweep = 360 * min(v, 100) / 100 * emphasis
        if sweep > 2:
            d.arc([cx - r, cy - r, cx + r, cy + r], -90, -90 + sweep,
                  fill=_charts.ACCENT, width=64)
        disp = _count_up(str(s0.get("display") or v), v, emphasis)
        d.text((cx, cy - 36), disp,
               font=_charts._fit_font(d, disp, 380, 130),
               fill=_charts.INK, anchor="mm")
        d.text((cx, cy + 84), str(s0.get("label", "")),
               font=_charts._font(46), fill=_charts.MUTED, anchor="mm")
        for i, s in enumerate(series[1:4], 1):
            yy = top + 60 + (i - 1) * 130
            d.text((x1 - 40, yy), f"{s.get('label','')}  {s.get('display','')}",
                   font=_charts._font(50), fill=_charts.INK, anchor="ra")
    elif ct == "milestone_steps":
        # 階梯/里程碑：依序登階，高度依數值比例
        n = len(series)
        sw = (x1 - x0 - 60) / max(1, n)
        base_y = y1 - 120
        for i, s in enumerate(series):
            p = _reveal(i, n, emphasis)
            sx0 = x0 + 30 + i * sw
            sh = (140 + (abs(values[i]) / vmax) * (base_y - top - 320)) * p
            _rr(d, [sx0, base_y - sh, sx0 + sw - 24, base_y],
                                16, fill=_charts.ACCENT if s.get("highlight")
                                else _charts.TEAL)
            disp = _count_up(str(s.get("display") or values[i]),
                             values[i], p)
            d.text((sx0 + (sw - 24) / 2, base_y - sh - 50), disp,
                   font=_charts._font(48, bool(s.get("highlight"))),
                   fill=_charts.INK, anchor="mm")
            d.text((sx0 + (sw - 24) / 2, base_y + 22),
                   str(s.get("time_label") or s.get("label", "")),
                   font=_charts._font(40), fill=_charts.MUTED, anchor="ma")
    elif ct == "flow_arrows":
        # 資金流向：正值箭頭向右（流入）、負值向左（流出），寬度依幅度
        mid = (x0 + x1) // 2
        d.line([(mid, top + 20), (mid, y1 - 40)], fill=_charts.BAR_MUTED,
               width=4)
        for i, s in enumerate(series[:4]):
            p = _reveal(i, len(series), emphasis)
            if p <= 0:
                continue
            v = float(s.get("value") or 0)
            yy = top + 90 + i * 150
            length = (x1 - mid - 560) * abs(v) / vmax * p
            color = _charts.UP if v >= 0 else _charts.DOWN
            x_end = mid + length if v >= 0 else mid - length
            _rr(d, [min(mid, x_end), yy, max(mid, x_end),
                                 yy + 74], 14, fill=color)
            tip = x_end + (44 if v >= 0 else -44)
            d.polygon([(x_end, yy - 14), (x_end, yy + 88),
                       (tip, yy + 37)], fill=color)
            d.text((x0 + 30, yy + 37), str(s.get("label", "")),
                   font=_charts._font(46, bool(s.get("highlight"))),
                   fill=_charts.INK, anchor="lm")
            disp = _count_up(str(s.get("display") or v), v, p)
            d.text((x1 - 30, yy + 37), disp, font=_charts._font(52, True),
                   fill=color, anchor="rm")
    elif ct == "mini_bars_array":
        # 小圖陣列：每點一格迷你直欄＋標籤（週/月多期一眼比較）
        n = len(series)
        cols = 3
        rows = (n + cols - 1) // cols
        tw = (x1 - x0 - 40 * (cols - 1)) / cols
        th = min((y1 - top - 30 * (rows - 1)) / rows, 330)
        for i, s in enumerate(series):
            p = _reveal(i, n, emphasis)
            cx0 = x0 + (i % cols) * (tw + 40)
            cy0 = top + 20 + (i // cols) * (th + 30)
            _rr(d, [cx0, cy0, cx0 + tw, cy0 + th], 22,
                                fill=(255, 255, 255),
                                outline=_charts.ACCENT if s.get("highlight")
                                else (220, 216, 204), width=5)
            bh = (th - 170) * abs(values[i]) / vmax * p
            _rr(d, [cx0 + tw / 2 - 56, cy0 + th - 96 - bh,
                                 cx0 + tw / 2 + 56, cy0 + th - 96], 12,
                                fill=_charts.ACCENT if s.get("highlight")
                                else _charts.TEAL)
            disp = _count_up(str(s.get("display") or values[i]),
                             values[i], p)
            d.text((cx0 + tw / 2, cy0 + 52), disp,
                   font=_charts._fit_font(d, disp, tw - 60, 66),
                   fill=_charts.INK, anchor="mm")
            d.text((cx0 + tw / 2, cy0 + th - 48),
                   str(s.get("time_label") or s.get("label", "")),
                   font=_charts._font(40), fill=_charts.MUTED, anchor="mm")
    elif ct == "news_card":
        # 新聞事件卡配數據：大卡＋關鍵數字＋來源
        events = list(spec.get("events") or series)[:3]
        n = max(1, len(events))
        cw = (x1 - x0 - 50 * (n - 1)) / n
        for i, ev in enumerate(events):
            p = _reveal(i, n, emphasis)
            cx0 = x0 + i * (cw + 50)
            lift = int(28 * (1 - p))
            _rr(d, [cx0, top + 50 + lift, cx0 + cw,
                                 y1 - 70 + lift], 28, fill=(255, 255, 255),
                                outline=_charts.ACCENT if ev.get("highlight")
                                else (220, 216, 204), width=6)
            d.rectangle([cx0, top + 50 + lift, cx0 + cw, top + 74 + lift],
                        fill=_charts.ACCENT if ev.get("highlight")
                        else _charts.TEAL)
            d.text((cx0 + 44, top + 150 + lift),
                   str(ev.get("time_label") or ev.get("label", "")),
                   font=_charts._font(52, True), fill=_charts.ACCENT)
            disp = str(ev.get("display") or ev.get("text", ""))
            font = _charts._fit_font(d, disp, cw - 88, 92)
            d.text((cx0 + 44, top + 280 + lift), disp, font=font,
                   fill=_charts.INK)
            if ev.get("text") and ev.get("display"):
                d.text((cx0 + 44, top + 410 + lift), str(ev["text"])[:22],
                       font=_charts._font(44), fill=_charts.MUTED)
    elif ct == "gauge_arc":
        # 恐懼貪婪儀表變體：半圓弧＋指針（與 index_gauge 全圓版輪替）
        s0 = series[0] if series else {}
        v = max(0.0, min(100.0, float(s0.get("value") or 0)))
        cx, cy, r = (x0 + x1) // 2, y1 - 130, 430
        zones = [(0, 25, _charts.DOWN), (25, 45, (230, 126, 34)),
                 (45, 55, (241, 196, 15)), (55, 75, (120, 190, 90)),
                 (75, 100, _charts.UP)]
        for lo, hi, color in zones:
            d.arc([cx - r, cy - r, cx + r, cy + r],
                  180 + lo * 1.8, 180 + hi * 1.8, fill=color, width=92)
        ang = math.radians(180 + v * 1.8 * emphasis)
        nx, ny = cx + (r - 90) * math.cos(ang), cy + (r - 90) * math.sin(ang)
        d.line([(cx, cy), (nx, ny)], fill=_charts.INK, width=18)
        d.ellipse([cx - 34, cy - 34, cx + 34, cy + 34], fill=_charts.INK)
        disp = _count_up(str(s0.get("display") or v), v, emphasis)
        d.text((cx, cy - 190), disp, font=_charts._font(150, True),
               fill=_charts.INK, anchor="mm")
        d.text((cx, cy + 66), str(s0.get("label", "")),
               font=_charts._font(52), fill=_charts.MUTED, anchor="mm")
        d.text((cx - r, cy + 66), "極度恐懼", font=_charts._font(42),
               fill=_charts.DOWN, anchor="ma")
        d.text((cx + r, cy + 66), "極度貪婪", font=_charts._font(42),
               fill=_charts.UP, anchor="ma")
    elif ct == "price_change" and layout == "left_chart_right_list":
        # 左圖右列真正分欄：左側價格卡堆疊，右側條列已在上方繪製
        for i, s in enumerate(series[:3]):
            p = _reveal(i, len(series), emphasis)
            yy = top + 30 + i * 200
            _rr(d, [x0 + 20, yy, chart_right - 30, yy + 168],
                                24, fill=(255, 255, 255),
                                outline=_charts.ACCENT if s.get("highlight")
                                else (220, 216, 204), width=6)
            d.text((x0 + 64, yy + 44), str(s.get("label", "")),
                   font=_charts._font(52, True), fill=_charts.INK)
            disp = _count_up(str(s.get("display") or s.get("value")),
                             float(s.get("value") or 0), p)
            d.text((chart_right - 74, yy + 34), disp,
                   font=_charts._fit_font(d, disp, 460, 76),
                   fill=_charts.INK, anchor="ra")
            if s.get("pct_display"):
                d.text((x0 + 64, yy + 106), str(s["pct_display"]),
                       font=_charts._font(50, True),
                       fill=_charts.UP if float(s.get("pct") or 0) >= 0
                       else _charts.DOWN)
    elif ct == "pie_chart":
        # 圓餅圖（與甜甜圈輪替）：實心扇形＋右側圖例
        total = sum(abs(v) for v in values) or 1.0
        colors = [_charts.ACCENT, _charts.TEAL, (241, 196, 15),
                  (120, 190, 90), _charts.BAR_MUTED, _charts.MUTED]
        cx, cy, r = x0 + 430, (top + y1) // 2 + 20, 270
        start = -90.0
        for i, s in enumerate(series):
            sweep = 360 * abs(values[i]) / total * _reveal(
                i, len(series), emphasis)
            if sweep > 1:
                d.pieslice([cx - r, cy - r, cx + r, cy + r],
                           start, start + sweep,
                           fill=colors[i % len(colors)],
                           outline=_charts.BG, width=6)
            start += 360 * abs(values[i]) / total
        for i, s in enumerate(series):
            yy = top + 90 + i * 104
            d.rectangle([x0 + 800, yy + 8, x0 + 848, yy + 56],
                        fill=colors[i % len(colors)])
            d.text((x0 + 880, yy),
                   f"{s.get('label','')}  {s.get('display','')}",
                   font=_charts._font(56, bool(s.get("highlight"))),
                   fill=_charts.INK)
    elif ct == "candlestick":
        # K線蠟燭：每點以數值為收盤、與前點差決定漲跌色，影線上下延伸
        n = len(series)
        slot = (x1 - x0 - 120) / max(1, n)
        base_y, top_y = y1 - 110, top + 110
        vmin, vmax2 = min(values), max(values)
        span = (vmax2 - vmin) or abs(vmax2) or 1.0
        def _cy(v):
            return base_y - (v - vmin) / span * (base_y - top_y)
        for i, s in enumerate(series):
            p = _reveal(i, n, emphasis)
            if p <= 0:
                continue
            cx = x0 + 60 + slot * i + slot / 2
            open_v = values[i - 1] if i else values[i] * 0.995
            up = values[i] >= open_v
            color = _charts.UP if up else _charts.DOWN
            hi = max(open_v, values[i]) + span * 0.06
            lo = min(open_v, values[i]) - span * 0.06
            d.line([(cx, _cy(hi)), (cx, _cy(lo))], fill=color, width=6)
            y_a, y_b = _cy(max(open_v, values[i])), _cy(min(open_v, values[i]))
            y_b = max(y_b, y_a + 18)
            grow = max(4.0, (y_b - y_a) * p)
            _rr(d, [cx - slot * 0.28, y_b - grow,
                                 cx + slot * 0.28, y_b],
                                max(0, min(8, int(grow // 2) - 1)),
                                fill=color,
                                outline=_charts.ACCENT
                                if s.get("highlight") else None, width=5)
            d.text((cx, y_a - 48), str(s.get("display") or ""),
                   font=_charts._font(40, bool(s.get("highlight"))),
                   fill=_charts.INK, anchor="mm")
            d.text((cx, base_y + 22),
                   str(s.get("time_label") or s.get("label", "")),
                   font=_charts._font(38), fill=_charts.MUTED, anchor="ma")
        d.line([(x0 + 20, base_y), (x1 - 20, base_y)],
               fill=_charts.MUTED, width=3)
    elif ct == "waterfall":
        # 瀑布圖：逐段增減累積，綠增紅減＋連接虛線
        n = len(series)
        slot = (x1 - x0 - 120) / max(1, n)
        base_y, top_y = y1 - 120, top + 130
        # 資金流方向：流出為負（原綠柱缺陷：流出畫綠色）
        try:
            from media.rationality_gate import flow_sign
            _signed = [(-abs(v) if flow_sign(s) < 0 else v)
                       for s, v in zip(series, values)]
        except Exception:
            _signed = list(values)
        cum, levels = 0.0, []
        for v in _signed:
            levels.append((cum, cum + v))
            cum += v
        lo = min(0.0, min(min(a, b) for a, b in levels))
        hi = max(0.0, max(max(a, b) for a, b in levels))
        span = (hi - lo) or 1.0
        def _wy(v):
            return base_y - (v - lo) / span * (base_y - top_y)
        for i, s in enumerate(series):
            p = _reveal(i, n, emphasis)
            if p <= 0:
                continue
            cx = x0 + 60 + slot * i + slot / 2
            a, b = levels[i]
            y_a, y_b = _wy(max(a, b)), _wy(min(a, b))
            y_b = max(y_b, y_a + 16)
            color = _charts.UP if _signed[i] >= 0 else _charts.DOWN
            if s.get("highlight") and _signed[i] >= 0:
                color = _charts.ACCENT
            _h = max(4.0, (y_b - y_a) * p)
            _rr(d, [cx - slot * 0.3, y_b - _h,
                                 cx + slot * 0.3, y_b],
                                max(0, min(10, int(_h // 2) - 1)), fill=color)
            if i:
                d.line([(cx - slot * 0.7, _wy(a)), (cx - slot * 0.3, _wy(a))],
                       fill=_charts.MUTED, width=4)
            disp = _count_up(str(s.get("display") or values[i]),
                             values[i], p)
            d.text((cx, y_a - 50), disp, font=_charts._font(44, True),
                   fill=_charts.INK, anchor="mm")
            d.text((cx, base_y + 22),
                   str(s.get("time_label") or s.get("label", "")),
                   font=_charts._font(38), fill=_charts.MUTED, anchor="ma")
    elif ct == "area_stack":
        # 面積堆疊：各項佔比沿時間堆疊成面積（佔比/趨勢情境）
        n = len(series)
        colors = [_charts.ACCENT, _charts.TEAL, (241, 196, 15),
                  (120, 190, 90), _charts.BAR_MUTED, _charts.MUTED]
        base_y, top_y = y1 - 110, top + 210
        total = sum(abs(v) for v in values) or 1.0
        shown = max(2, int(n * (0.25 + 0.75 * emphasis)))
        layers = []
        acc = [0.0] * n
        for i, s in enumerate(series):
            frac = abs(values[i]) / total
            pts_top, pts_bot = [], []
            for j in range(n):
                px = x0 + 80 + j * (x1 - x0 - 160) / max(1, n - 1)
                wob = 0.75 + 0.25 * ((j * (i + 2)) % 3) / 2
                pts_bot.append((px, base_y - acc[j] * (base_y - top_y)))
                acc[j] += frac * wob
                pts_top.append((px, base_y - acc[j] * (base_y - top_y)))
            layers.append((pts_top, pts_bot, colors[i % len(colors)], s))
        for pts_top, pts_bot, color, s in layers:
            poly = pts_top[:shown] + list(reversed(pts_bot[:shown]))
            if len(poly) >= 3:
                d.polygon(poly, fill=color)
        for i, s in enumerate(series):
            yy = top + 6 + i * 58
            d.rectangle([x1 - 470, yy + 6, x1 - 430, yy + 42],
                        fill=colors[i % len(colors)])
            d.text((x1 - 410, yy),
                   f"{s.get('label','')} {s.get('display','')}",
                   font=_charts._font(40), fill=_charts.INK)
    elif ct == "radar":
        # 雷達圖：多維比較（3-6 軸），多邊形逐幀展開
        n = len(series)
        cx, cy, r = (x0 + x1) // 2 - 160, (top + y1) // 2 + 70, 235
        for ring in (0.33, 0.66, 1.0):
            pts = [(cx + r * ring * math.cos(-math.pi / 2 + 2 * math.pi * i / n),
                    cy + r * ring * math.sin(-math.pi / 2 + 2 * math.pi * i / n))
                   for i in range(n)]
            d.polygon(pts, outline=(205, 200, 186), width=3)
        pts = []
        for i, s in enumerate(series):
            ang = -math.pi / 2 + 2 * math.pi * i / n
            frac = abs(values[i]) / vmax * _reveal(i, n, emphasis)
            pts.append((cx + r * frac * math.cos(ang),
                        cy + r * frac * math.sin(ang)))
            lx, ly = cx + (r + 90) * math.cos(ang), cy + (r + 70) * math.sin(ang)
            d.text((lx, ly), str(s.get("label", "")),
                   font=_charts._font(44, bool(s.get("highlight"))),
                   fill=_charts.INK, anchor="mm")
            _vy = ly - 58 if math.sin(ang) < -0.5 else ly + 56
            d.text((lx, _vy), str(s.get("display", "")),
                   font=_charts._font(42, True), fill=_charts.ACCENT,
                   anchor="mm")
        if len(pts) >= 3:
            d.polygon(pts, fill=(228, 87, 46, 90) if False else (247, 205, 190),
                      outline=_charts.ACCENT, width=8)
            for px, py in pts:
                d.ellipse([px - 14, py - 14, px + 14, py + 14],
                          fill=_charts.ACCENT)
    elif ct == "funnel":
        # 漏斗圖：由大到小逐層收窄（轉換/篩選情境）
        ordered = sorted(series, key=lambda s: -abs(float(s.get("value") or 0)))
        n = len(ordered)
        colors = [_charts.TEAL, (40, 160, 140), (241, 196, 15),
                  _charts.ACCENT, _charts.DOWN, _charts.MUTED]
        cx = (x0 + x1) // 2 - 120
        max_w = x1 - x0 - 700
        for i, s in enumerate(ordered):
            p = _reveal(i, n, emphasis)
            if p <= 0:
                continue
            v = abs(float(s.get("value") or 0))
            w_top = max_w * (v / vmax) * p
            nxt = abs(float(ordered[i + 1].get("value") or 0)) \
                if i + 1 < n else v * 0.8
            w_bot = max_w * (nxt / vmax) * p
            yy = top + 40 + i * 118
            d.polygon([(cx - w_top / 2, yy), (cx + w_top / 2, yy),
                       (cx + w_bot / 2, yy + 96), (cx - w_bot / 2, yy + 96)],
                      fill=colors[i % len(colors)])
            d.text((cx + max_w / 2 + 60, yy + 48),
                   f"{s.get('label','')}  {s.get('display','')}",
                   font=_charts._font(50, bool(s.get("highlight"))),
                   fill=_charts.INK, anchor="lm")
    elif ct == "scatter":
        # 散點關係圖：x=序位/時間、y=數值，點大小依幅度
        base_y, top_y = y1 - 110, top + 100
        d.line([(x0 + 90, top_y - 30), (x0 + 90, base_y)],
               fill=_charts.MUTED, width=4)
        d.line([(x0 + 90, base_y), (x1 - 60, base_y)],
               fill=_charts.MUTED, width=4)
        n = len(series)
        for i, s in enumerate(series):
            p = _reveal(i, n, emphasis)
            if p <= 0:
                continue
            px = x0 + 200 + i * (x1 - x0 - 360) / max(1, n - 1)
            _lo, _hi = min(values), max(values)
            _frac = (values[i] - _lo) / ((_hi - _lo) or 1.0)
            py = base_y - (0.12 + 0.88 * _frac) * (base_y - top_y) * p
            r = 26 + 34 * abs(values[i]) / vmax
            color = _charts.ACCENT if s.get("highlight") else _charts.TEAL
            d.ellipse([px - r, py - r, px + r, py + r], fill=color,
                      outline=(255, 255, 255), width=5)
            d.text((px, py - r - 44), str(s.get("display", "")),
                   font=_charts._font(42, True), fill=_charts.INK,
                   anchor="mm")
            d.text((px, base_y + 24),
                   str(s.get("time_label") or s.get("label", "")),
                   font=_charts._font(38), fill=_charts.MUTED, anchor="ma")
    elif ct == "thermometer":
        # 溫度計：只畫 0-100 指數，液柱上升＋刻度。bulb 直徑
        # 由 210px 縮到 144px 並留邊：舊版 bulb 底邊貼齊
        # SAFE_RECT 下緣（y1），聚焦 zoom 後溢出安全區
        # （2026-12-22 日報根因）。負值不取 abs 冒充指數。
        s0 = series[0] if series else {}
        v = max(0.0, min(100.0, float(s0.get("value") or 0)))
        cx, base_y, top_y = x0 + 420, y1 - 132, top + 90
        _rr(d, [cx - 56, top_y, cx + 56, base_y], 56,
                            fill=(255, 255, 255),
                            outline=_charts.BAR_MUTED, width=6)
        fill_h = (base_y - top_y - 30) * v / 100 * emphasis
        color = _charts.DOWN if v < 30 else (
            (241, 196, 15) if v < 60 else _charts.UP)
        if fill_h > 8:
            _rr(d, [cx - 40, base_y - 16 - fill_h,
                                 cx + 40, base_y - 16], 40, fill=color)
        # bulb：144px，底邊 = y1-24，安全區內留 24px 邊
        d.ellipse([cx - 72, base_y - 36, cx + 72, base_y + 108],
                  fill=color, outline=(255, 255, 255), width=8)
        for tick in range(0, 101, 25):
            ty = base_y - 16 - (base_y - top_y - 30) * tick / 100
            d.line([(cx + 80, ty), (cx + 140, ty)], fill=_charts.MUTED,
                   width=5)
            d.text((cx + 165, ty), str(tick), font=_charts._font(40),
                   fill=_charts.MUTED, anchor="lm")
        disp = _count_up(str(s0.get("display") or v), v, emphasis)
        d.text((x0 + 900, (top + y1) // 2 - 90), disp,
               font=_charts._fit_font(d, disp, x1 - x0 - 980, 200),
               fill=_charts.INK, anchor="lm")
        d.text((x0 + 900, (top + y1) // 2 + 90), str(s0.get("label", "")),
               font=_charts._font(58), fill=_charts.MUTED, anchor="lm")
    elif ct == "countdown_card":
        # 倒數計時卡：事件＋大數字天數/時刻（利率決議/升級倒數）
        events = list(spec.get("events") or series)[:3]
        n = max(1, len(events))
        cw = (x1 - x0 - 50 * (n - 1)) / n
        for i, ev in enumerate(events):
            p = _reveal(i, n, emphasis)
            cx0 = x0 + i * (cw + 50)
            lift = int(28 * (1 - p))
            _rr(d, [cx0, top + 60 + lift, cx0 + cw,
                                 y1 - 80 + lift], 32, fill=_charts.INK)
            d.text((cx0 + cw / 2, top + 190 + lift),
                   str(ev.get("time_label") or ev.get("label", "")),
                   font=_charts._font(54, True), fill=(255, 255, 255),
                   anchor="mm")
            disp = str(ev.get("display") or ev.get("text", ""))
            d.text((cx0 + cw / 2, top + 350 + lift), disp,
                   font=_charts._fit_font(d, disp, cw - 90, 120),
                   fill=_charts.ACCENT, anchor="mm")
            if ev.get("text") and ev.get("display"):
                d.text((cx0 + cw / 2, top + 462 + lift),
                       str(ev["text"])[:20], font=_charts._font(44),
                       fill=(214, 222, 235), anchor="mm")
    elif ct == "quote_card":
        # 對話氣泡引用卡：名人原話/機構表態（文字重點幕）
        items = list(spec.get("events") or series)[:2]
        for i, ev in enumerate(items):
            p = _reveal(i, len(items), emphasis)
            if p <= 0:
                continue
            yy = top + 60 + i * 300
            lift = int(24 * (1 - p))
            _rr(d, [x0 + 120, yy + lift, x1 - 220,
                                 yy + 240 + lift], 40, fill=(255, 255, 255),
                                outline=_charts.TEAL if i == 0
                                else _charts.ACCENT, width=7)
            d.polygon([(x0 + 300, yy + 240 + lift),
                       (x0 + 380, yy + 240 + lift),
                       (x0 + 320, yy + 310 + lift)],
                      fill=(255, 255, 255))
            d.text((x0 + 190, yy + 56 + lift), "「",
                   font=_charts._font(110, True), fill=_charts.ACCENT)
            txt = str(ev.get("display") or ev.get("text", ""))
            d.text((x0 + 300, yy + 120 + lift), txt,
                   font=_charts._fit_font(d, txt, x1 - x0 - 700, 72),
                   fill=_charts.INK, anchor="lm")
            who = str(ev.get("time_label") or ev.get("label", ""))
            if who:
                d.text((x1 - 300, yy + 196 + lift), f"— {who}",
                       font=_charts._font(44), fill=_charts.MUTED,
                       anchor="rm")
    elif ct == "headline_card":
        # 報紙頭條卡：大標＋副標＋關鍵數字（事件/單值幕）
        s0 = series[0] if series else {}
        d.rectangle([x0 + 60, top + 30, x1 - 60, y1 - 60],
                    fill=(255, 255, 255), outline=_charts.INK, width=5)
        d.line([(x0 + 60, top + 130), (x1 - 60, top + 130)],
               fill=_charts.INK, width=4)
        d.text(((x0 + x1) // 2, top + 80), "幣圈報報 頭條",
               font=_charts._font(52, True), fill=_charts.INK, anchor="mm")
        # 標題去重：display 缺失/與外層標題相同時改用標籤，
        # 不把同一標題在卡內再畫一次（2026-12-22 日報根因）
        head = str(s0.get("display") or "")
        if not head or head == title:
            head = str(s0.get("label") or s0.get("text") or "本集重點")
        d.text(((x0 + x1) // 2, top + 300), head,
               font=_charts._fit_font(d, head, x1 - x0 - 240, 150),
               fill=_charts.INK, anchor="mm")
        sub = str(s0.get("text") or s0.get("label", ""))
        if sub and sub != head:
            d.text(((x0 + x1) // 2, top + 450), sub[:30],
                   font=_charts._font(56), fill=_charts.MUTED, anchor="mm")
        for i, s in enumerate(series[1:4], 1):
            yy = top + 560 + (i - 1) * 4
            d.text((x0 + 160 + (i - 1) * 520, yy),
                   f"{s.get('label','')} {s.get('display','')}",
                   font=_charts._font(46, True), fill=_charts.ACCENT)
    else:
        # bar_compare / price_change / index_gauge 沿用既有繪製，
        # 但整張內縮進 SAFE_RECT（修安全區根因，不再貼邊）。
        # 內圖不帶 header：標題/來源只由外層 canvas 畫一次，
        # 舊版內圖自帶標題再貼上外層標題，畫面出現兩份標題
        # （2026-12-22 日報根因）。
        inner = _charts._render_chart_image(
            {**spec, "chart_type": ct},
            emphasis=emphasis, include_header=False)
        # 左圖右列：內圖只佔左欄，右側條列不被覆蓋（小樣缺口修正）
        sw = (chart_right - SAFE_RECT[0]
              if layout == "left_chart_right_list"
              else SAFE_RECT[2] - SAFE_RECT[0])
        sh = SUBTITLE_TOP - 70 - SAFE_RECT[1]
        img.paste(inner.resize((int(sw), sh), Image.LANCZOS),
                  (SAFE_RECT[0], SAFE_RECT[1]))
        return _apply_layout_variant(img, layout, title, series,
                                     emphasis)
    return _apply_layout_variant(img, layout, title, series, emphasis)


def _apply_layout_variant(img, layout, title, series, emphasis):
    """top_title_bottom_chart / card_array 真繪製（2026-12-22 早上
    審計：兩版型原無分支、選中與 full 同畫面假輪替）。"""
    if layout not in ("top_title_bottom_chart", "card_array",
                      "grok_long_panel"):
        return img
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = SAFE_RECT
    if layout == "top_title_bottom_chart":
        # 頂部標題帶 + 下方圖表區加框，構圖與 full 明顯不同
        d.rectangle([0, 0, W, 150], fill=(245, 158, 11))
        d.text((x0, 75), title, font=_charts._fit_font(
            d, title, x1 - x0, 72), fill=(10, 10, 10), anchor="lm")
        d.rectangle([x0 - 24, 190, x1 + 24, SUBTITLE_TOP - 40],
                    outline=(245, 158, 11), width=6)
        return img
    if layout == "grok_long_panel":
        # GROK長片深潛照抄（media/grok_template.GROK_LONG，來源
        # build_eth_ep01_long.py）：header漸層126px+左accent bar+
        # kicker/headline、章節面板(160,210)-(1760,770)框、左視覺
        # 字幕區（下18%）不侵入。
        from media.grok_template import GROK_LONG
        _h = GROK_LONG["header"]; _ch = GROK_LONG["chapter"]
        d.rectangle([0, 0, W, _h["gradient_h"]], fill=GROK_LONG["bg"])
        _ab = _h["accent_bar"]
        d.rectangle([_ab[0], _ab[1], _ab[2], _ab[3]],
                    fill=(255, 209, 102))
        d.text(_h["kicker_xy"], "幣圈報報", font=_charts._font(
            _h["kicker_font"], True), fill=(153, 69, 255))
        d.text(_h["headline_xy"], title, font=_charts._fit_font(
            d, title, W - 200, _h["headline_font"]),
            fill=(255, 255, 255))
        _p = _ch["panel"]
        d.rounded_rectangle([_p[0], _p[1], _p[2], _p[3]],
                            _ch["radius"], outline=(153, 69, 255),
                            width=4)
        return img
    # card_array：底部卡片陣列列出各項標籤/數值
    items = [s for s in series if s.get("label")][:4]
    if not items:
        return img
    cw = (x1 - x0 - 30 * (len(items) - 1)) // len(items)
    cy = SUBTITLE_TOP - 250
    for i, s in enumerate(items):
        cx = x0 + i * (cw + 30)
        d.rounded_rectangle([cx, cy, cx + cw, cy + 190], 20,
                            fill=(255, 255, 255))
        d.text((cx + 24, cy + 24), str(s.get("label", ""))[:12],
               font=_charts._font(36), fill=_charts.MUTED)
        d.text((cx + 24, cy + 84),
               str(s.get("display") or s.get("value") or ""),
               font=_charts._font(52, True), fill=_charts.ACCENT)
    return img


def render_presentation_frames(spec, presentation, out_dir,
                               emphasis_at_sec=0.0, fps=30, ramp_sec=1.6):
    """強調幀序列：emphasis 前弱化、ramp 內逐項揭示/count-up（<=2s）。"""
    ramp_sec = min(max(ramp_sec, 0.1), 2.0)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    total = max(0.0, emphasis_at_sec) + ramp_sec
    count = max(2, int(round(total * fps)) + 1)
    frames = []
    for i in range(count):
        t = i / fps
        progress = 0.0 if t <= emphasis_at_sec else min(
            1.0, (t - emphasis_at_sec) / ramp_sec)
        progress = progress * progress * (3 - 2 * progress)  # smoothstep
        # 強調前先弱化整張出現（下限 0.3），不可空白幕等強調
        # （GitHub test render 實幀：ranking 幕強調前整幕空白）。
        progress = 0.3 + 0.7 * progress
        path = out / f"frame_{i:03d}.png"
        render_presentation(spec, presentation, progress).save(path)
        frames.append(str(path))
    manifest = {"frames": frames, "fps": fps,
                "emphasis_at_sec": emphasis_at_sec, "ramp_sec": ramp_sec,
                "presentation": presentation}
    (out / "frames.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
