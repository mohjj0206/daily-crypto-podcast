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
           "card_array")

# 數據性質 -> 可用呈現（依適合度排序；輪替在其中選最近最少用者）
# 全部格式皆 PIL 程式繪製、依數據參數自動生成（GitHub runner 可重現，
# 不依賴人工製圖/本機工具，Mo 2026-12-15 00:17）。
KIND_PRESENTATIONS = {
    "trend": ["line_trend", "column_compare", "milestone_steps",
              "mini_bars_array", "bar_compare"],
    "compare": ["bar_compare", "column_compare", "ranking_list",
                "vs_cards", "heatmap_tiles", "flow_arrows",
                "bignum_cards"],
    "share": ["share_bar", "donut_share", "progress_ring",
              "bignum_cards"],
    "ranking": ["ranking_list", "heatmap_tiles", "bar_compare",
                "column_compare", "milestone_steps"],
    "events": ["timeline_events", "news_card", "ranking_list"],
    "index": ["index_gauge", "gauge_arc", "progress_ring",
              "bignum_cards"],
    "price": ["price_change", "vs_cards", "heatmap_tiles",
              "bignum_cards", "bar_compare"],
    "single": ["bignum_cards", "progress_ring", "news_card",
               "bar_compare"],
    # 無數字、只有標題/旁白重點的降級幕（Mo 2026-12-15）：也要進
    # 輪替，用文字卡格式呈現，絕不反覆同一張白底「關鍵數字」卡。
    # progress_ring/bar_compare 需要數值，不硬套。
    "text": ["news_card", "bignum_cards", "ranking_list",
             "timeline_events"],
}
# 只適合全幅的格式（分欄會擠壓判讀）
_FULL_ONLY = {"vs_cards", "heatmap_tiles", "flow_arrows",
              "milestone_steps", "mini_bars_array", "news_card",
              "gauge_arc"}


def classify_data(spec: dict) -> str:
    """由 chart_spec 性質分類（決定可用呈現，不看日期不靠人工）。"""
    ct = spec.get("chart_type")
    series = spec.get("series") or []
    if spec.get("kind_hint") == "text" or (
            series and all(s.get("value") is None for s in series)):
        return "text"
    if ct == "index_gauge":
        return "index"
    if ct == "price_change":
        return "price"
    if spec.get("events"):
        return "events"
    if spec.get("is_share") or (series and all(
            0 <= float(s.get("value") or 0) <= 100 for s in series)
            and abs(sum(float(s.get("value") or 0) for s in series) - 100) < 2):
        return "share"
    if spec.get("is_trend") or (len(series) >= 4 and all(
            s.get("time_label") for s in series)):
        return "trend"
    if len(series) >= 4:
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
    kind = classify_data(spec)
    options = KIND_PRESENTATIONS[kind]
    used_list = list(used_this_episode or [])
    used = set(used_list)
    # 近期使用計分：最近一集權重最高，往前遞減
    score: dict[str, float] = {}
    for age, entry in enumerate(reversed(history or [])):
        weight = 1.0 / (age + 1)
        for combo in entry.get("combos") or []:
            score[combo] = score.get(combo, 0.0) + weight
    candidates = []
    for rank, chart_type in enumerate(options):
        for lrank, layout in enumerate(LAYOUTS):
            if chart_type == "index_gauge" and layout != "full":
                continue
            if chart_type == "timeline_events" and layout == "card_array":
                continue
            if chart_type in _FULL_ONLY and layout not in (
                    "full", "top_title_bottom_chart"):
                continue
            if chart_type == "vs_cards" and len(spec.get("series") or []) != 2:
                continue
            if chart_type == "heatmap_tiles" and len(spec.get("series") or []) < 3:
                continue
            if chart_type == "progress_ring" and not (
                    spec.get("series") and 0 <= abs(float(
                        spec["series"][0].get("value") or 0)) <= 100):
                continue
            combo = f"{chart_type}/{layout}"
            penalty = score.get(combo, 0.0) * 10
            if combo in used:
                penalty += 1000  # 同集組合不重複（硬規則，歷史權重不可蓋過）
            if chart_type in {c.split("/")[0] for c in used}:
                penalty += 5  # 同集同圖表類型也避開，版面換了還是不夠
            if used_list and chart_type == used_list[-1].split("/")[0]:
                penalty += 50  # 連續幕版型必須明顯不同
            # 適合度微調：同分時選性質最合、版面最穩者（決定性）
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
                   keep: int = 14) -> list[dict]:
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
    if not m:
        return display  # 文字卡重點（無數字）：不 count-up 成裸 0
    suffix = m.group(2)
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
    if "." in num:
        dec = len(num.split(".")[1])
        return f"{shown:,.{min(dec,2)}f}{suffix}"
    return f"{shown:,.0f}{suffix}"


def _reveal(i: int, n: int, emphasis: float) -> float:
    """第 i 項的揭示進度：依序亮起，每項 0..1。"""
    if n <= 1:
        return emphasis
    start = i / n * 0.7
    return max(0.0, min(1.0, (emphasis - start) / 0.3))


def render_presentation(spec: dict, presentation: dict,
                        emphasis: float = 1.0) -> Image.Image:
    """依輪替選定的呈現繪製一幀（emphasis 驅動逐項揭示/count-up）。"""
    ct = presentation["chart_type"]
    layout = presentation["layout"]
    series = list(spec.get("series") or [])[:6]
    title = str(spec.get("title_zh") or "數據圖表")
    img, d = _canvas(title, "" if ct in ("bar_compare","price_change","index_gauge") else str(spec.get("source_note") or ""))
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
            d.rounded_rectangle([lx, yy, x1, yy + 104], 18,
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

    if ct == "line_trend":
        pts = []
        for i, s in enumerate(series):
            px = x0 + 60 + i * (chart_right - x0 - 160) / max(1, len(series) - 1)
            py = y1 - 90 - (values[i] / vmax) * (y1 - top - 220)
            pts.append((px, py))
        shown = max(2, int(len(pts) * (0.2 + 0.8 * emphasis)))
        if shown >= 2:
            d.line(pts[:shown], fill=_charts.TEAL, width=10, joint="curve")
        for i, (px, py) in enumerate(pts[:shown]):
            hl = series[i].get("highlight") or i == shown - 1
            r = 20 if hl else 13
            d.ellipse([px - r, py - r, px + r, py + r],
                      fill=_charts.ACCENT if hl else _charts.TEAL)
            d.text((px, py - 64), str(series[i].get("display") or ""),
                   font=_charts._font(42, hl), fill=_charts.INK, anchor="mm")
            d.text((px, y1 - 44), str(series[i].get("time_label")
                                      or series[i].get("label", "")),
                   font=_charts._font(36), fill=_charts.MUTED, anchor="mm")
    elif ct == "column_compare":
        n = len(series)
        slot = (chart_right - x0 - 80) / max(1, n)
        base_y = y1 - 110
        for i, s in enumerate(series):
            p = _reveal(i, n, emphasis)
            cx = x0 + 40 + slot * i + slot / 2
            bh = (abs(values[i]) / vmax) * (base_y - top - 130) * p
            color = (_charts.ACCENT if s.get("highlight")
                     else _charts.TEAL if values[i] >= 0 else _charts.DOWN)
            d.rounded_rectangle([cx - slot * 0.3, base_y - bh,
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
                    d.rounded_rectangle([cursor, by, cursor + seg, by + 150],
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
            d.rounded_rectangle([x0 + 20, yy, x1 - 20, yy + 96], 18,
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
            d.rounded_rectangle([x0 + 640, yy + 30, x0 + 640 + bar_w, yy + 66],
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
            d.text((px, ty), str(ev.get("time_label") or ev.get("label", "")),
                   font=_charts._font(42, True), fill=_charts.ACCENT,
                   anchor="ma")
            d.text((px, ty + 58), str(ev.get("display") or ev.get("text", "")),
                   font=_charts._font(40), fill=_charts.INK, anchor="ma")
    elif ct == "bignum_cards":
        n = min(len(series), 3)
        card_w = min((x1 - x0 - 60 * (n - 1)) / max(1, n), 620)
        x0 = x0 + ((x1 - x0) - (card_w * n + 60 * (n - 1))) // 2
        for i, s in enumerate(series[:n]):
            p = _reveal(i, n, emphasis)
            cx0 = x0 + i * (card_w + 60)
            lift = int(26 * (1 - p))
            d.rounded_rectangle([cx0, top + 90 + lift, cx0 + card_w,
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
            d.rounded_rectangle([cx0, cy0, cx0 + tw, cy0 + th], 24,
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
            d.rounded_rectangle([cx0, top + 60 + lift, cx1, y1 - 60 + lift],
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
        v = abs(float(s0.get("value") or 0))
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
            d.rounded_rectangle([sx0, base_y - sh, sx0 + sw - 24, base_y],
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
            d.rounded_rectangle([min(mid, x_end), yy, max(mid, x_end),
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
            d.rounded_rectangle([cx0, cy0, cx0 + tw, cy0 + th], 22,
                                fill=(255, 255, 255),
                                outline=_charts.ACCENT if s.get("highlight")
                                else (220, 216, 204), width=5)
            bh = (th - 170) * abs(values[i]) / vmax * p
            d.rounded_rectangle([cx0 + tw / 2 - 56, cy0 + th - 96 - bh,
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
            d.rounded_rectangle([cx0, top + 50 + lift, cx0 + cw,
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
            d.rounded_rectangle([x0 + 20, yy, chart_right - 30, yy + 168],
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
    else:
        # bar_compare / price_change / index_gauge 沿用既有繪製，
        # 但整張內縮進 SAFE_RECT（修安全區根因，不再貼邊）。
        inner = _charts._render_chart_image(spec, emphasis=emphasis)
        # 左圖右列：內圖只佔左欄，右側條列不被覆蓋（小樣缺口修正）
        sw = (chart_right - SAFE_RECT[0]
              if layout == "left_chart_right_list"
              else SAFE_RECT[2] - SAFE_RECT[0])
        sh = SUBTITLE_TOP - 70 - SAFE_RECT[1]
        img.paste(inner.resize((int(sw), sh), Image.LANCZOS),
                  (SAFE_RECT[0], SAFE_RECT[1]))
        return img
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
