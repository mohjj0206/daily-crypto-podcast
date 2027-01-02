"""場景判斷：段落清單 -> 幕計畫（一段旁白一幕全幅）。

規則（可解釋，每幕附 reason）：
1. 實體／機構命中 -> 照片（pinned 優先）或相關影片。
2. 數據密集（>=2 個可比數字或指數）-> 圖表。
3. 單一衝擊數字 -> bignum。
4. 其餘 -> 關鍵字匹配影片／照片。
5. 配不到 -> bignum（有數字時）或降級照片（asset_id=None，
   needs_material=True，絕不拿無關 B-roll 充數）。

約束修正 pass：真實素材時長占比 >=60%（不足時把圖表幕改回素材幕，
保留最數據密集的圖表）、圖表不連續、第一幕必須真實素材、同一素材
一集只用一次（Mo 2026-12-15：同支影片素材反覆出現非常不應該，
選材時排除已用素材；配不到未用過的相關素材就降級圖表／大數字，
不重複湊數、不硬湊無關素材）。跨集依 asset_history 近幾集用量
降權輪替，避免連續幾天同一素材。約束無法滿足時不假裝成功，
plan_episode 的 violations 會明列。

版型多樣性（Mo 2026-12-15 全新日報驗收）：所有 chart/bignum 幕
（含無數字、只有分鏡標題/旁白重點的降級幕）一律在 planner 內組
presentation_spec 並進呈現輪替，同集組合不重複、連續幕版型不同；
降級不再交給 renderer 在輪替外改成白底「關鍵數字」卡。抽象旁白
配不到關鍵字時，先用同分鏡主題＋素材類別標籤擴大相關匹配（素材庫
未用完前不大量降級），仍配不到才降級文字卡。
"""
from __future__ import annotations

import re

from . import presentation as _presentation
from .library import Library, Match
from .numbers import (
    ASSET_ZH, KIND_AMOUNT_USD, KIND_COUNT, KIND_DATE_PRICE, KIND_INDEX,
    KIND_PERCENT_CHANGE, KIND_PERCENT_SHARE, KIND_PRICE_USD, KIND_VOTE,
    SemanticNumber, extract_numbers,
)

REAL_SCENE_TYPES = ("video", "photo")
# 嚴格審查實測近乎全白/全灰的素材（2026-12-24 日報 scene13/27
# 整幕空白）：關鍵字分數再高也不得選，寧可換其他素材或降級圖表。
_WASHED_OUT_ASSET_IDS = frozenset({
    "lib_eb3f862021c9094d75c583457fea271f",
    "lib_b2529fefa1c9589c3bc3e1326c4286a3",
})
_PERIOD_ZH = {"24h": "24 小時", "weekly": "本週", "monthly": "本月",
              "ytd": "今年以來", "last_year": "去年", "intraday": "盤中"}
_KIND_ZH = {KIND_PRICE_USD: "價格", KIND_DATE_PRICE: "價格",
            KIND_PERCENT_CHANGE: "漲跌幅", KIND_AMOUNT_USD: "金額",
            KIND_INDEX: "指數", KIND_VOTE: "票數", KIND_COUNT: "數量"}

# 圖表來源標籤（Mo 2026-12-15）：有真實外部來源才標來源名稱；
# 數據由劇本整理、無單一外部來源時用品牌口吻「幣圈報報整理」，
# 絕不把「數字取自本集旁白」這類內部語言畫到畫面上。
_INTERNAL_SOURCE_PHRASES = ("本集旁白", "取自本集", "needs_material",
                            "placeholder", "示意圖")


def audience_source_note(segment: dict) -> str:
    raw = str(segment.get("source_note") or "").strip()
    if raw and not any(ph in raw for ph in _INTERNAL_SOURCE_PHRASES):
        return raw if raw.startswith(("來源", "幣圈報報")) else f"來源：{raw}"
    return "幣圈報報整理"


def _displayable(numbers: list[SemanticNumber]) -> list[SemanticNumber]:
    return [n for n in numbers if n.confidence >= 0.6]


def _comparable_groups(numbers: list[SemanticNumber]) -> dict[str, list[SemanticNumber]]:
    """可互相比較的數字群組（同 kind，或價格+漲跌配對）。"""
    groups: dict[str, list[SemanticNumber]] = {}
    for n in numbers:
        if n.kind in (KIND_PRICE_USD, KIND_DATE_PRICE):
            groups.setdefault("price", []).append(n)
        elif n.kind == KIND_PERCENT_CHANGE and n.subject == "price":
            groups.setdefault("percent", []).append(n)
        elif n.kind == KIND_PERCENT_SHARE:
            groups.setdefault("share", []).append(n)
        elif n.kind == KIND_AMOUNT_USD:
            groups.setdefault("amount", []).append(n)
        elif n.kind == KIND_VOTE:
            groups.setdefault("vote", []).append(n)
        elif n.kind == KIND_COUNT:
            groups.setdefault(f"count:{n.unit}", []).append(n)
    return {k: v for k, v in groups.items() if len(v) >= 2}


def _chart_spec(numbers: list[SemanticNumber], segment: dict) -> dict | None:
    """組 chart_spec 並過濾泛用／裸數字 series 標籤（意義閘門自癒）。

    標籤講不出意義的條目直接不上卡（Mo 2026-12-18），而不是組完
    才被 presentation gate 整集擋公開（2026-12-19 run
    50439615566 scene 61）。過濾後條目不足以成圖就回 None 降級。
    """
    spec = _chart_spec_raw(numbers, segment)
    if not spec:
        return None
    from media.meaning_gate import is_meaningless_label
    series = [row for row in spec.get("series") or []
              if not is_meaningless_label(row.get("label"))]
    minimum = 1 if spec.get("chart_type") in (
        "index_gauge", "price_change") or spec.get("single_beat") else (
        3 if spec.get("chart_type") == "line_trend" else 2)
    if len(series) < minimum:
        return None
    spec = dict(spec)
    if spec.get("chart_type") == "bar_compare" and len(series) < 2:
        # 合理性降級：單值不成對比圖，改大數字卡照常出片
        spec["chart_type"] = "bignum_cards"
        spec["single_beat"] = True
    spec["series"] = series
    # 優化第一階段第2步：series label 產出時跑 fact 一致性 report
    # （report 模式 blocking=False，零阻擋、只記錄）。segment 帶
    # explicit facts（04:30 查證輸出）優先，否則 SemanticNumber
    # 衍生同源對照。結果附 spec 進 scene plan artifact + log 一行。
    try:
        from media.fact_consistency import report_for_chart_spec
        report = report_for_chart_spec(
            spec, [n.to_dict() for n in numbers], segment,
            narration=str(segment.get("text") or ""))
        spec["fact_report"] = report
        print(f"[FactReport] origin={report['origin']} "
              f"checked={report['checked']} "
              f"unpaired={report['unpaired_claims']} "
              f"reasons={report['reasons']}", flush=True)
    except Exception as exc:  # report 永不擋渲染
        spec["fact_report"] = {"mode": "report", "blocking": False,
                               "checked": 0, "reasons": [],
                               "error": repr(exc)}
    return spec


_INDEX_LEAD_WORDS = ("恐懼", "貪婪", "情緒指數", "rsi")
_NON_INDEX_LEAD_WORDS = ("資金費率", "費率", "永續合約", "未平倉",
                         "爆倉", "清算", "槓桿")


def _gauge_eligible(n: SemanticNumber) -> bool:
    """只有真正的 0-100 情緒/RSI 指數可上儀表/溫度計。

    MVRV（0.87）、股價指數點位（18,000 點）不是 0-100 刻度，
    硬套儀表會誤導（2026-12-22 日報根因）。
    """
    if not (0 <= n.value <= 100):
        return False
    ctx = (n.context_zh or "").lower()
    return any(w in ctx for w in _INDEX_LEAD_WORDS) or (
        "指數" in ctx and n.value <= 100)


def _index_is_lead(numbers, segment: dict) -> bool:
    """本幕主 beat 是否為指數（依分鏡標題與數字出現順序判斷）。

    字幕在講資金費率、畫面卻是恐懼儀表，就是舊邏輯無條件
    優先 index_gauge 的結果（2026-12-22 日報根因）：指數只是
    順帶提及時，畫面必須跟主 beat（費率/價格/金額）走。
    """
    title = str(segment.get("slide_title") or "")
    if any(w in title for w in _NON_INDEX_LEAD_WORDS) and not any(
            w in title for w in _INDEX_LEAD_WORDS):
        return False
    if any(w in title.lower() for w in _INDEX_LEAD_WORDS):
        return True
    # 無標題線索：以第一個數字為主 beat（旁白先講什麼畫什麼）
    return bool(numbers) and numbers[0].kind == KIND_INDEX


def _primary_number(numbers, segment: dict):
    """降級 bignum 的主數字：跟主 beat 走，不讓順帶指數搶畫面。"""
    if not numbers:
        return None
    if _index_is_lead(numbers, segment):
        for n in numbers:
            if n.kind == KIND_INDEX:
                return n
    for n in numbers:
        if n.kind != KIND_INDEX:
            return n
    return numbers[0]


def _index_spec(n: SemanticNumber, source_note: str) -> dict:
    return {"chart_type": "index_gauge",
            "title_zh": n.context_zh or "指數",
            "series": [{"label": n.context_zh or "指數", "value": n.value,
                        "display": n.label_zh, "highlight": True,
                        "kind": n.kind}],
            "source_note": source_note}


_PERIOD_SORT_RE = re.compile(r"^\d{4}-\d{2}(?:-\d{2})?$")


def _line_trend_spec(segment: dict, source_note: str) -> dict | None:
    """explicit facts 同主體/單位/種類 >=3 期 -> line_trend（技巧75-81）。

    2027-01-02 早上審計：charts._draw_line_trend 富折線（逐段畫/
    事件/zoom/delta）與 presentation trend 池都存在，但 planner
    從不產 line_trend、也不設 is_trend/time_label，生產路徑永遠
    選不到、畫不出來。改由結構化 facts（查證值，不從文案正則
    撈）組雙相容 spec：series 列供 presentation 輪替（label=
    期別、time_label、value、display），points 供 charts 富折線。
    來源 unknown/缺、期別不可排序、不足 3 期一律不組（降級照常
    出片，不編造走勢）。
    """
    facts = segment.get("facts") or []
    groups: dict[tuple, dict[str, dict]] = {}
    for f in facts:
        if not isinstance(f, dict):
            continue
        entity = str(f.get("entity") or "").strip()
        period = str(f.get("period") or "").strip()
        source = str(f.get("source") or "").strip()
        if not entity or entity == "unknown" or not source \
                or source == "unknown" \
                or not _PERIOD_SORT_RE.match(period):
            continue
        try:
            value = float(f.get("value"))
        except (TypeError, ValueError):
            continue
        sign = f.get("sign")
        if sign in (-1, "-") and value > 0:
            value = -value
        key = (entity, str(f.get("unit") or "").strip(),
               str(f.get("kind") or "").strip())
        groups.setdefault(key, {})[period] = {
            "value": value, "source": source}
    best = None
    for (entity, unit, kind), by_period in groups.items():
        if len(by_period) < 3:
            continue
        if best is None or len(by_period) > len(best[3]):
            best = (entity, unit, kind, by_period)
    if best is None:
        return None
    entity, unit, kind, by_period = best
    periods = sorted(by_period)[-12:]
    points = [{"label": per, "value": by_period[per]["value"]}
              for per in periods]
    series = [{"label": per, "time_label": per,
               "value": by_period[per]["value"],
               "display": f"{by_period[per]['value']:g}{unit}",
               "highlight": i == len(periods) - 1}
              for i, per in enumerate(periods)]
    events = []
    for ev in segment.get("chart_events") or []:
        if not isinstance(ev, dict):
            continue
        try:
            idx = int(ev.get("point_index"))
        except (TypeError, ValueError):
            continue
        label = str(ev.get("label_zh") or "").strip()
        if label and 0 <= idx < len(points) and len(events) < 4:
            events.append({"point_index": idx, "label_zh": label})
    src = by_period[periods[-1]]["source"]
    return {"chart_type": "line_trend", "is_trend": True,
            "title_zh": f"{entity}走勢",
            "series": series, "points": points,
            "label_zh": entity, "y_unit": unit,
            "baseline_zero": False,
            "baseline_truncated_labelled": True,
            "events": events,
            "delta": {"from_index": 0, "to_index": len(points) - 1},
            "source_note": (src if src.startswith(("來源", "幣圈報報"))
                            else f"來源：{src}")}


def _chart_spec_raw(numbers: list[SemanticNumber], segment: dict) -> dict | None:
    """由語意數字組 chart_spec；組不出來回 None（降級，不編數字）。

    依 beat 選圖（2026-12-22 日報根因）：index_gauge 不再無條件
    優先。只有指數是本幕主 beat（標題/首個數字）才上儀表；
    主 beat 是資金費率/價格/金額時先組那些圖，組不出比較圖就
    用主數字單值卡，順帶的恐懼指數不搶畫面。
    """
    source_note = audience_source_note(segment)
    index_nums = [n for n in numbers
                  if n.kind == KIND_INDEX and _gauge_eligible(n)]
    if index_nums and _index_is_lead(numbers, segment):
        return _index_spec(index_nums[0], source_note)
    trend = _line_trend_spec(segment, source_note)
    if trend is not None:
        return trend
    groups = _comparable_groups(numbers)
    prices = [n for n in numbers if n.kind in (KIND_PRICE_USD, KIND_DATE_PRICE)]
    percents = [n for n in numbers
                if n.kind == KIND_PERCENT_CHANGE and n.subject == "price"]
    # 價格+漲跌配對（同資產）：price_change
    paired = []
    for price in prices:
        pct = next((p for p in percents
                    if p.asset and price.asset and p.asset == price.asset), None)
        if pct is not None:
            paired.append((price, pct))
    if paired and (len(paired) >= 2 or len(prices) == 1):
        series = []
        for i, (price, pct) in enumerate(paired[:3]):
            label = f"{ASSET_ZH.get(price.asset, price.asset or '')}價格"
            series.append({"label": label, "value": price.value,
                           "display": price.label_zh, "pct": pct.value,
                           "pct_display": pct.label_zh,
                           "highlight": i == 0})
        period = _PERIOD_ZH.get(paired[0][1].period or "", "")
        return {"chart_type": "price_change",
                "title_zh": f"{period}價格與漲跌".strip(),
                "series": series, "source_note": source_note}
    if "percent" in groups:
        series = []
        for n in groups["percent"][:3]:
            label = n.context_zh or f"{ASSET_ZH.get(n.asset, n.asset or '')}漲跌幅"
            if any(row["label"] == label for row in series):
                continue  # 同標籤（區間上下限）只留一條，不拆成兩條假比較
            series.append({"label": label, "value": n.value,
                           "display": n.label_zh,
                           "highlight": not series})
        period = _PERIOD_ZH.get(groups["percent"][0].period or "", "")
        return {"chart_type": "bar_compare",
                "title_zh": f"{period}漲跌幅比較".strip(),
                "series": series, "source_note": source_note}
    if "share" in groups:
        series = []
        for n in groups["share"][:3]:
            label = n.context_zh or f"{ASSET_ZH.get(n.asset, n.asset or '')}佔比"
            if any(row["label"] == label for row in series):
                continue  # 「占約76%到77%」是區間不是兩家比較，只留一條
            series.append({"label": label, "value": n.value,
                           "display": n.label_zh,
                           "highlight": not series})
        return {"chart_type": "bar_compare", "title_zh": "佔比對比",
                "is_share": True,
                "series": series, "source_note": source_note}
    if "amount" in groups:
        # 標籤只用每個數字自己的局部語境（context_zh）；整段關鍵字
        # 會把買盤標成淨流出（2026-12-17 缺陷），禁止退回整段判斷。
        amounts = [n for n in groups["amount"] if n.value > 0][:3]
        if len(amounts) < 2:
            return None
        series = []
        seen_labels: set[str] = set()
        for n in amounts:
            # 意義標籤鐵則（Mo 2026-12-18）：每行必須講清是什麼錢；
            # 抽不到意義（context_zh 空）就不上卡，不用資產名/泛用詞湊。
            label = (n.context_zh or "").strip()
            if not label or label in ("市值", "總市值", "流出", "流入",
                                      "淨流出", "淨流入", "金額", "數量"):
                continue
            if label in seen_labels:
                continue  # 同標籤重複條只留第一條，不編號湊數
            seen_labels.add(label)
            series.append({"label": label, "value": n.value,
                           "display": n.label_zh,
                           "highlight": not series})
        if len(series) < 2:
            return None
        return {"chart_type": "amount_compare", "title_zh": "資金流向對比",
                "series": series, "source_note": source_note}
    if "vote" in groups:
        series = [{"label": "贊成" if i == 0 else "反對" if i == 1 else f"第{i + 1}方",
                   "value": n.value, "display": n.label_zh,
                   "highlight": i == 0}
                  for i, n in enumerate(groups["vote"][:3])]
        return {"chart_type": "bar_compare", "title_zh": "票數比較",
                "series": series, "source_note": source_note}
    for key, group in groups.items():
        if key.startswith("count:"):
            counts = [n for n in group[:3] if (n.context_zh or "").strip()]
            series = [{"label": n.context_zh, "value": n.value,
                       "display": n.label_zh, "highlight": i == 0}
                      for i, n in enumerate(counts)]
            if len(series) < 2:
                return None
            return {"chart_type": "bar_compare", "title_zh": "數量比較",
                    "series": series, "source_note": source_note}
    if len(prices) >= 2:
        series = [{"label": n.context_zh or f"{ASSET_ZH.get(n.asset, n.asset or '')}價格",
                   "value": n.value, "display": n.label_zh,
                   "highlight": i == 0}
                  for i, n in enumerate(prices[:3])]
        return {"chart_type": "price_change", "title_zh": "價格比較",
                "series": series, "source_note": source_note}
    # 主 beat 單值（如資金費率 -0.01%）：單值卡跟字幕走，
    # 不退回去拿順帶的恐懼指數上儀表（2026-12-22 日報根因）。
    primary = _primary_number(numbers, segment)
    if primary is not None and primary.kind != KIND_INDEX:
        label = (primary.context_zh or "").strip() or (
            f"{ASSET_ZH.get(primary.asset, '')}"
            f"{_KIND_ZH.get(primary.kind, '')}").strip() or "本集重點"
        # 單一數字用大數字卡，不用 bar_compare 畫單柱圖
        # （Mo 2026-12-24 合理性匹配）。
        return {"chart_type": "bignum_cards", "single_beat": True,
                "title_zh": label,
                "series": [{"label": label, "value": primary.value,
                            "display": primary.label_zh,
                            "highlight": True, "kind": primary.kind}],
                "source_note": source_note}
    if index_nums:
        return _index_spec(index_nums[0], source_note)
    return None


def _is_impactful(n: SemanticNumber) -> bool:
    """單一衝擊數字（窄定義，避免 bignum 吃掉真實素材占比）。"""
    if n.kind == KIND_AMOUNT_USD and n.value >= 1e9:
        return True
    if n.kind == KIND_PERCENT_CHANGE and n.subject == "price" and abs(n.value) >= 5:
        return True
    if n.kind == KIND_INDEX and (n.value <= 20 or n.value >= 80):
        return True
    if n.kind == KIND_COUNT and n.value >= 1e6:
        return True
    if n.kind == KIND_PERCENT_SHARE and n.value >= 50:
        return True
    return False


def _bignum_spec(n: SemanticNumber, segment: dict) -> dict:
    asset_zh = ASSET_ZH.get(n.asset, "") if n.asset else ""
    if n.context_zh:
        title = n.context_zh
    elif asset_zh and _KIND_ZH.get(n.kind) not in ("金額", "數量"):
        title = f"{asset_zh}{_KIND_ZH.get(n.kind, '')}"
    else:
        title = "關鍵數字"
    sub_parts = []
    if n.period and n.period in _PERIOD_ZH:
        sub_parts.append(_PERIOD_ZH[n.period])
    if n.kind == KIND_PERCENT_CHANGE and n.subject == "volume":
        sub_parts.append("成交量變化")
    return {"title_zh": title, "display": n.label_zh, "value": n.value,
            "sub_zh": "・".join(sub_parts),
            "number": n.to_dict(),
            "source_note": audience_source_note(segment)}


# 主題類別 -> 旁白觸發詞。抽象旁白（「結論是短線超賣…」「傳統市場
# 也要學幣圈不睡覺」）沒有具體實體/關鍵字時，用類別擴大到同主題
# 素材（交易所/華爾街街景之於盤面技術面、英格蘭銀行之於歐英央行），
# 而不是素材庫還有 19 項未用就降級呆板卡。觸發詞必須是主題詞，
# 不放「市場/資金」這類泛用詞，避免無關硬湊。
CATEGORY_TRIGGERS: dict[str, tuple[str, ...]] = {
    "market_price": ("盤面", "盯盤", "均線", "技術面", "超賣", "空頭排列",
                     "支撐", "低點守", "站穩", "站回", "抄底", "追高",
                     "賣壓", "山寨幣", "龍頭", "跌幅", "價格守不住",
                     "守不住", "保衛戰", "反彈"),
    "sentiment": ("恐懼貪婪", "極度恐懼", "恐慌", "情緒", "追空"),
    "leverage_risk": ("槓桿", "爆倉", "清算", "紀律", "防守", "風險",
                      "去槓桿", "繳械", "資金費率", "費率", "永續合約",
                      "未平倉"),
    "spot_longterm": ("現貨", "分批", "長期看好", "長期持有", "定投",
                      "留現金", "定期定額"),
    "central_bank": ("央行", "聯準會", "利率週", "利率決策", "升息",
                     "降息", "生產者物價", "物價指數", "鷹派", "行事曆"),
    "regulation_us": ("監管", "委員會", "衍生品", "期貨", "傳統市場",
                      "代幣化", "法案", "會議結論", "開會"),
    "ethereum_tech": ("測試網", "測試網路", "驗證者",
                      "抗量子", "量子", "基礎建設", "開發者", "錢包簽名",
                      "主網"),
    "bitcoin": ("山寨幣", "龍頭", "盯盤順序"),
    "asia_market": ("台股", "台灣市場", "香港市場", "亞洲股市", "港股"),
    "tech_stocks": ("半導體", "晶片", "輝達", "AI概念", "台積電", "晶圓"),
    "closing": ("今日結論", "明天見", "下次見", "晚安",
                "感謝你的收看", "按讚", "訂閱"),
}
_CATEGORY_ZH = {
    "market_price": "盤面觀察", "sentiment": "市場情緒",
    "leverage_risk": "風險紀律", "spot_longterm": "現貨分批",
    "central_bank": "央行動向", "regulation_us": "監管動向",
    "ethereum_tech": "以太坊進展", "bitcoin": "比特幣主導",
    "asia_market": "亞洲市場", "tech_stocks": "科技股",
    "closing": "今日結論",
}


def scene_categories(text: str, slide_title: str = "") -> list[str]:
    """由旁白＋分鏡標題判定主題類別（決定性，依觸發詞命中數排序）。"""
    haystack = f"{slide_title} {text}"
    scored = []
    for category, triggers in CATEGORY_TRIGGERS.items():
        hits = sum(1 for t in triggers if t in haystack)
        if hits:
            scored.append((-hits, category))
    return [c for _, c in sorted(scored)]


def _key_clauses(text: str, limit: int = 3) -> list[str]:
    """從旁白抽短重點子句做文字卡內容（只用旁白原字，不編數字/結論）。"""
    clauses = []
    for raw in re.split(r"[。；！？，、：:]", str(text or "")):
        clause = raw.strip(" 　喵汪")
        clause = re.sub(r"^(喵|汪)[，、]?", "", clause).strip()
        if 4 <= len(clause) <= 18 and clause not in clauses:
            clauses.append(clause)
    trigger_words = [t for triggers in CATEGORY_TRIGGERS.values()
                     for t in triggers]

    def score(clause: str) -> tuple:
        return (0 if any(ch.isdigit() for ch in clause) else 1,
                0 if any(t in clause for t in trigger_words) else 1,
                abs(len(clause) - 10))

    clauses.sort(key=score)
    return clauses[:limit]


def presentation_spec_for_scene(scene: dict) -> dict:
    """所有 chart/bignum 幕的 presentation_spec（含無 value 降級幕）。

    有數字用數字組 series；無數字用分鏡標題＋旁白重點子句組文字卡
    series（value=None，kind_hint=text），讓降級幕也進呈現輪替，
    不再落到 renderer 的白底「關鍵數字」單一版型。
    """
    if scene.get("scene_type") == "chart" and scene.get("chart_spec"):
        return scene["chart_spec"]
    bignum = scene.get("bignum_spec") or {}
    segment = scene.get("_segment") or {}
    slide_title = str(scene.get("slide_title")
                      or segment.get("slide_title") or "").strip()
    title = str(bignum.get("title_zh") or "").strip() or slide_title
    if title in ("關鍵數字", "本集重點", "數據圖表") and slide_title:
        title = slide_title  # 泛用標題不上畫面，用分鏡主題名
    numbers = scene.get("numbers") or []
    # 依 beat 選圖：主 beat 不是指數時，順帶的恐懼指數不進
    # series 搶畫面（字幕資金費率、畫面恐懼的根因，2026-12-22）。
    _seg_for_lead = dict(segment)
    _seg_for_lead.setdefault("slide_title", slide_title)
    _objs = []
    for n in numbers:
        if isinstance(n, dict):
            _objs.append(type("N", (), {
                "kind": n.get("kind"), "value": n.get("value") or 0,
                "context_zh": n.get("context_zh") or ""})())
    if _objs and not _index_is_lead(_objs, _seg_for_lead):
        numbers = [n for n in numbers
                   if not (isinstance(n, dict)
                           and n.get("kind") == KIND_INDEX)] or numbers
    series = []
    from media.meaning_gate import is_meaningless_label
    for n in numbers[:3]:
        if isinstance(n, dict) and n.get("label_zh"):
            meaning = (n.get("context_zh") or "").strip()
            if is_meaningless_label(meaning):
                continue  # 無意義／泛用標籤數字不上卡（Mo 2026-12-18）
            series.append({
                "label": meaning,
                "value": n.get("value"), "display": n.get("label_zh"),
                "kind": n.get("kind"),
                "highlight": not series})
    if not series and bignum.get("value") is not None \
            and not is_meaningless_label(title):
        # 標題本身講不出意義（如「關鍵數字」）就不組數字卡，
        # 落到下方文字卡，不讓泛用標籤擋整集公開。
        series = [{"label": title,
                   "value": bignum.get("value"),
                   "display": bignum.get("display"), "highlight": True}]
    if series:
        return {"chart_type": "bignum", "title_zh": title or "關鍵數字",
                "series": series,
                "source_note": bignum.get("source_note")
                or audience_source_note(segment)}
    clauses = _key_clauses(scene.get("text") or "")
    if not clauses:
        clauses = [title or "本集重點"]
    categories = scene_categories(scene.get("text") or "", slide_title)
    label = (_CATEGORY_ZH.get(categories[0]) if categories else "") \
        or slide_title or "本集重點"
    # 標籤用主題名，不用「重點 2/3」佔位字（2026-12-18 自檢缺陷）。
    # 每列同名類別標籤（盤面觀察 x3）與下一子句重複小字禁止：
    # 標題已講主題，列只放子句本身（2026-12-24 preview）。
    series = [{"label": "",
               "value": None, "display": clause,
               "text": "",
               "highlight": i == 0}
              for i, clause in enumerate(clauses)]
    return {"chart_type": "text_card", "kind_hint": "text",
            "title_zh": title or label, "series": series,
            "events": series,
            "source_note": bignum.get("source_note") or ""}


def _estimate_duration(segment: dict) -> float:
    duration = segment.get("duration_sec")
    if duration:
        return float(duration)
    return max(2.0, len(str(segment.get("text") or "")) / 4.0)


# 具名機構守衛（2026-12-18 自檢）：旁白點名特定央行/機構時，
# 素材只能是該機構本身，禁止同類別其他機構建築/人物亂配
# （歐央行配聯準會講台、英央行配華盛頓、日央行配台北101）。
_INSTITUTIONS = {
    # 觸發詞含旁白常用簡稱（歐英央行＝歐洲央行＋英國央行、歐央行、
    # 英央行）：漏了簡稱會把被點名的歐/英央行素材也擋下，利率週幕
    # 配不到任何央行素材而降級文字卡。
    "ecb": (("歐洲央行", "歐央行", "歐英央行", "ecb", "拉加德"), ("歐洲央行", "ecb", "法蘭克福")),
    "boe": (("英國央行", "英央行", "歐英央行", "英格蘭銀行", "英國意外", "英國利率", "英國不升息"), ("英格蘭銀行", "英國央行", "倫敦")),
    "boj": (("日本央行", "日本銀行", "植田"), ("日本央行", "日本銀行", "boj", "東京")),
    "fed": (("聯準會", "美聯儲", "華許"), ("聯準會", "美聯儲", "federal reserve")),
    "sec": (("sec", "證券交易委員會"), ("sec", "證券交易委員會")),
    "capitol": (("美國國會", "國會大廈"), ("國會", "capitol", "congress")),
}
# 具名機構段禁止出現的其他地標/人物素材標記
_FOREIGN_LANDMARKS = ("台北101", "華盛頓紀念碑", "白宮", "鮑爾", "powell",
                      "財政部", "金條", "金庫")


def _named_institutions(text: str) -> set[str]:
    low = str(text or "").lower()
    return {k for k, (triggers, _) in _INSTITUTIONS.items()
            if any(t.lower() in low for t in triggers)}


def _institution_ok(item, text: str) -> bool:
    named = _named_institutions(text)
    if not named:
        return True
    marks = " ".join([str(getattr(item, "id", "")),
                      " ".join(getattr(item, "entities", []) or []),
                      " ".join(getattr(item, "keywords", []) or [])]).lower()
    # 素材屬於被點名機構 -> 放行
    for k in named:
        if any(m.lower() in marks for m in _INSTITUTIONS[k][1]):
            return True
    # 素材屬於其他具名機構或外國地標/舊主席 -> 擋下
    for k, (_, asset_marks) in _INSTITUTIONS.items():
        if k not in named and any(m.lower() in marks for m in asset_marks):
            return False
    if any(m.lower() in marks for m in _FOREIGN_LANDMARKS):
        return False
    # 其他央行類素材（美元鈔票/金條/他國央行建築）不配具名機構段
    if "central_bank" in (getattr(item, "categories", []) or []):
        return False
    return True


def plan_episode(segments: list[dict], library: Library | None, *,
                 min_real_ratio: float = 0.6,
                 max_reuse: int = 1,
                 presentation_history: list[dict] | None = None,
                 asset_history: list[dict] | None = None,
                 today_str: str | None = None) -> dict:
    """回傳 {scenes, stats, violations}。scenes 為幕計畫 list[dict]。

    today_str：同日未公開嘗試的 history entry 不計入跨集輪替與
    overlap（2026-12-19 二次擋下根因，見 material_system.
    exclude_same_day）。renderer 拿不到 publish 結果、history 又在
    gate 前寫入，故在規劃與 gate 計算層排除同日，是最小正確修法。
    """
    segments = list(segments or [])
    if today_str:
        from media.material_system import exclude_same_day
        asset_history = exclude_same_day(asset_history, today_str)
        presentation_history = exclude_same_day(
            presentation_history, today_str)
    # 同一分鏡（slide）的主題文字：抽象旁白（「費率貼地的好處是…」）本身
    # 沒有具體關鍵字時，用同主題上下文選材，而不是硬湊無關影片或降級
    # 靜態大字（Mo 2026-12-14 否決硬湊素材）。
    slide_texts: dict = {}
    for seg in segments:
        slide_texts.setdefault(seg.get("slide"), []).append(
            str(seg.get("text") or ""))
    slide_texts = {k: " ".join(v) for k, v in slide_texts.items()}
    usage: dict[str, int] = {}
    scenes: list[dict] = []
    # 跨集輪替：近 3 集用過的素材降權（最近一集權重最高），
    # 同分/接近時優先選沒用過的；實體專屬素材（如塞勒照片）仍可
    # 勝出，但有同等實體替代時選較少用的。
    recent_penalty: dict[str, float] = {}
    recent_ids: set[str] = set()
    for age, entry in enumerate(reversed((asset_history or [])[-3:])):
        weight = (3.0, 2.0, 1.0)[age]
        for aid in entry.get("asset_ids") or []:
            recent_penalty[aid] = recent_penalty.get(aid, 0.0) + weight
            recent_ids.add(aid)
    # 跨集去重（Mo 2026-12-18）：近 3 集用過先硬排除，配不到才
    # 放行（素材庫只有 37 項、每集用約 20 項，硬排除到底會全降級；
    # 放行時仍降權）。自有收集庫優先（collected_library 加分），
    # 即時網路素材只補缺、不給優先分（Mo 2026-12-18）。

    # ---- 素材視覺多樣性（Mo 2026-12-25）----
    # 同 asset_id 去重擋不住「不同 id、同一視覺主體」：41 幕
    # 25 幕 bitcoin 圓圖。選材排名即扣同主體已用次數與相鄰同
    # 主體；旁白有具體對象（ETF/礦機/貿易…）時具體主體加分、
    # 比特幣圓圖在有替代時直接排除——圓圖只准旁白明確講比特幣
    # 本身且無更具體素材時用，同片上限 25%（後段再平衡+閘門）。
    from media.material_system import (
        bitcoin_coin_allowed as _coin_allowed,
        preferred_subjects_for_narration as _preferred_subjects,
        subject_cap as _subject_cap,
        visual_subject_for_asset as _subject_of,
    )

    def _scene_subjects(exclude_index: int | None = None) -> list[str]:
        return [_subject_of(s.get("asset")) for s in scenes
                if s.get("asset_id") and s.get("index") != exclude_index]

    def _subject_adjust(item, text: str) -> float:
        """多樣性/具體對象排名調整（正=加分、負=扣分）。"""
        subject = _subject_of(item)
        adjust = 0.0
        if subject != "other":
            used = _scene_subjects()
            adjust -= 5.0 * used.count(subject)
            if used and used[-1] == subject:
                adjust -= 8.0  # 相鄰不重複主體
        preferred = _preferred_subjects(text)
        if subject in preferred:
            adjust += 6.0
        elif preferred and subject == "bitcoin_coin":
            adjust -= 12.0
        if subject == "bitcoin_coin" and not _coin_allowed(text):
            adjust -= 12.0
        return adjust

    def _drop_coin_if_alternative(matches, text: str):
        """有非圓圖替代、且圓圖不合資格時排除圓圖候選。

        合資格 = 旁白明確講比特幣本身且無具體對象映射；其餘
        情況（講其他主題、或有 ETF/礦機/貿易等具體對象）只要
        有其他素材能配就不用比特幣圓圖。無替代時保留（保底，
        仍受同片上限與閘門管）。
        """
        if _coin_allowed(text) and not _preferred_subjects(text):
            return matches
        non_coin = [m for m in matches
                    if _subject_of(m.item) != "bitcoin_coin"]
        return non_coin if non_coin else matches

    def _pick_diverse_fallback(scene: dict, used_ids: set):
        """保底素材挑選：相關性＋視覺多樣性，不依庫存順序拿第一個。

        舊保底依庫存順序拿未用素材，庫存偏比特幣圓圖就整段圓圖
        （2026-12-25 根因之一）。新規則：人物/機構專屬不保底上片；
        具體對象主體加分、同主體已用/相鄰扣分、不合資格圓圖大扣
        （有替代必不選圓圖）；關鍵字分與影片型態加分；決定性排序。
        """
        if library is None or len(library) == 0:
            return None
        text = scene.get("text") or ""
        keyword_scores = {
            m.item.id: m.score for m in library.match(
                _match_text(text), exclude_ids=used_ids,
                limit=len(library), min_score=0)}
        candidates = []
        for item in library:
            if item.id in used_ids or item.id in _WASHED_OUT_ASSET_IDS:
                continue
            cats = set(getattr(item, "categories", []) or [])
            if cats & {"person", "entity_specific"}:
                continue
            if "closing" in cats and "closing" not in scene_categories(
                    text, scene.get("slide_title") or ""):
                continue
            if not _institution_ok(item, text):
                continue
            score = (min(keyword_scores.get(item.id, 0.0), 8.0)
                     + (1.0 if item.type == "video" else 0.0)
                     + (3.0 if "collected_library" in cats else 0.0)
                     - 3.0 * recent_penalty.get(item.id, 0.0)
                     + _subject_adjust(item, text))
            candidates.append((-score, item.id, item))
        if not candidates:
            return None
        candidates.sort(key=lambda c: c[:2])
        # 有非圓圖替代且圓圖不合資格時，保底也不選圓圖。
        if not (_coin_allowed(text) and not _preferred_subjects(text)):
            for _, _, item in candidates:
                if _subject_of(item) != "bitcoin_coin":
                    return item
        return candidates[0][2]

    def rank_matches(matches, text: str = ""):
        """依相關分數扣跨集重用與同視覺主體懲罰排序（決定性）。"""
        return sorted(
            matches,
            key=lambda m: (-(m.score
                             - 3.0 * recent_penalty.get(m.item.id, 0.0)
                             + (3.0 if "collected_library" in
                                (getattr(m.item, "categories", []) or [])
                                else 0.0)
                             + _subject_adjust(m.item, text)),
                           recent_penalty.get(m.item.id, 0.0), m.item.id))

    def _match_text(text: str) -> str:
        # 語意標籤：旁白講價格/漲跌但沒說「價格」二字時，仍應配盤面素材
        # （2026-12-14 開場「比特幣現在47,995美元，小漲0.39%」實測）。
        kinds = {n.kind for n in extract_numbers(text)}
        tags = []
        if kinds & {KIND_PRICE_USD, KIND_DATE_PRICE, KIND_PERCENT_CHANGE}:
            tags += ["價格", "行情", "盤面"]
        if KIND_INDEX in kinds:
            tags += ["指數", "情緒"]
        if KIND_AMOUNT_USD in kinds:
            tags += ["資金"]
        return text + " " + " ".join(tags) if tags else text

    def pick_match(text: str, prev_asset_id: str | None,
                   *, allow_weak: bool = False,
                   strict_non_recent: bool = False):
        if library is None or len(library) == 0:
            return None
        exclude = {aid for aid, count in usage.items() if count >= max_reuse} | _WASHED_OUT_ASSET_IDS
        if prev_asset_id:
            exclude.add(prev_asset_id)
        matches = library.match(_match_text(text),
                                exclude_ids=exclude | recent_ids,
                                limit=12,
                                min_score=5 if allow_weak else 6)
        if not matches and not strict_non_recent:
            # 近 3 集全排除配不到才放行舊素材（strict 時不放行，
            # overlap 預算自癒專用：寧可降級也不再用 recent）
            matches = library.match(_match_text(text), exclude_ids=exclude,
                                    limit=12,
                                    min_score=5 if allow_weak else 6)
        if not matches:
            return None
        matches = [m for m in matches if _institution_ok(m.item, text)]
        # 前任官員照片不得當現任畫面（Mo 2026-12-17：聯準會主席
        # 是華許，鮑爾舊素材不得充數）。鮑爾素材 entities 含
        # 「聯準會」會被當實體命中配上通膨幕（2026-12-21
        # scene30）；旁白未明提鮑爾/Powell 就排除，歷史脈絡
        # 明提時才可用。
        if "鮑爾" not in text and "powell" not in text.lower():
            matches = [m for m in matches
                       if m.item.id != "jerome_powell"]
        # 具名人物素材（Satoshi 面具等）旁白未提及不得上片
        # （2026-12-23 scene26 資金費率配 Satoshi）。
        _named_people = (("satoshi", ("satoshi", "中本聰")),
                         ("vitalik", ("vitalik", "布特林")),
                         ("musk", ("musk", "馬斯克")),
                         ("saylor", ("saylor", "賽勒")))
        for _mark, _triggers in _named_people:
            if not any(tr in text.lower() for tr in _triggers):
                matches = [m for m in matches if _mark not in
                           " ".join([str(m.item.id),
                                     str(getattr(m.item, "title_zh", "")),
                                     " ".join(getattr(m.item, "keywords", []) or [])
                                     ]).lower()]
        if not matches:
            return None
        if not matches:
            return None
        matches = _drop_coin_if_alternative(matches, text)
        matches = rank_matches(matches, text)
        # 實體命中優先；否則分數接近時偏好影片（動態素材為主體）
        entity = [m for m in matches if m.has_entity_hit]
        if entity:
            return entity[0]
        best = matches[0]
        videos = [m for m in matches if m.item.type == "video"]
        if videos and videos[0].score >= best.score - 2:
            return videos[0]
        return best

    def _raw_keyword_hit(item, haystack: str) -> bool:
        # 字面命中也算相關訊號：泛用詞（如「盤面」）被 match 計分
        # 過濾為 0 分，但素材標題/關鍵字真的出現在旁白裡不是泛配。
        low = str(haystack or "").lower()
        words = [str(getattr(item, "title_zh", "") or "")]
        words += [str(k or "") for k in
                  (getattr(item, "keywords", []) or [])]
        return any(len(w.strip()) >= 2 and w.strip().lower() in low
                   for w in words)

    def category_match(text: str, slide_title: str = "",
                       exclude_ids=(), _allow_recent: bool = False,
                       strict_non_recent: bool = False,
                       allow_filler: bool = False) -> Match | None:
        """同主題類別擴大匹配：未用素材中類別與本幕主題相符者。

        特定人物/機構（person/entity_specific）未被旁白提及時不靠
        類別上片；其餘同主題素材（交易所街景之於盤面、央行建築之於
        利率週）是正常 B-roll 相關性，不算硬湊。排序決定性：類別
        重疊多、關鍵字分高、影片優先、跨集少用者優先。
        """
        if library is None or len(library) == 0:
            return None
        categories = scene_categories(text, slide_title)
        if not categories:
            return None
        excluded = {aid for aid, c in usage.items() if c >= max_reuse} | _WASHED_OUT_ASSET_IDS
        excluded |= set(exclude_ids or ())
        if not _allow_recent:
            excluded |= recent_ids
        keyword_scores = {
            m.item.id: m.score for m in library.match(
                _match_text(f"{slide_title} {text}"),
                exclude_ids=excluded, limit=len(library), min_score=0)}
        candidates = []
        for item in library:
            if item.id in excluded:
                continue
            item_categories = set(getattr(item, "categories", []) or [])
            if item_categories & {"person", "entity_specific"}:
                continue
            # 結尾專用素材（城市夜景/金融區空拍）保留給結尾幕，
            # 不被中段盤面幕先消耗，免得結尾連續呆板卡。
            if "closing" in item_categories and "closing" not in categories:
                continue
            overlap = item_categories & set(categories)
            if not overlap:
                continue
            if not _institution_ok(item, f"{slide_title} {text}"):
                continue
            # 合理性（Mo 2026-12-24）：只靠單一類別、關鍵字零命中
            # 者不配——單類別重疊是泛配形狀（紡織廠配 PCE、杜拜
            # 天際線、金條配避險，2026-12-23 scene28/31/34）。
            # 零關鍵字須至少兩類別重疊才算同主題；否則降級圖卡，
            # 不硬湊無關素材、不擋出片。
            # allow_filler 只給真實占比/連續卡救援（convert_to_material）：
            # 一般選材寧可降級圖卡，救援時才用單類別泛配且 reason 可稽核。
            if not allow_filler and len(overlap) < 2 and \
                    keyword_scores.get(item.id, 0.0) <= 0 and \
                    not _raw_keyword_hit(item, f"{slide_title} {text}"):
                continue
            score = (4.0 * len(overlap)
                     + min(keyword_scores.get(item.id, 0.0), 8.0)
                     + (1.0 if item.type == "video" else 0.0)
                     + (3.0 if "collected_library" in item_categories else 0.0)
                     - 3.0 * recent_penalty.get(item.id, 0.0)
                     + _subject_adjust(item, f"{slide_title} {text}"))
            candidates.append((-score, recent_penalty.get(item.id, 0.0),
                               item.id, item, sorted(overlap)))
        if not candidates:
            if not _allow_recent and recent_ids and not strict_non_recent:
                return category_match(text, slide_title, exclude_ids,
                                      _allow_recent=True,
                                      allow_filler=allow_filler)
            return None
        candidates.sort(key=lambda c: c[:3])
        _, _, _, item, overlap = candidates[0]
        return Match(item=item, score=-candidates[0][0],
                     reasons=[f"category:{','.join(overlap)}"])

    def pick_expanded(text: str, segment: dict,
                      prev_asset_id: str | None,
                      exclude_ids=(),
                      strict_non_recent: bool = False,
                      allow_filler: bool = False) -> tuple[Match | None, str]:
        """降級前擴大匹配：弱關鍵字 -> 同分鏡主題 -> 類別標籤。

        素材庫未用完前不應大量降級 bignum（Mo 2026-12-15）；每一層
        都只配未用過的相關素材，配不到才回 None 由上層降級文字卡。
        """
        slide_title = str(segment.get("slide_title") or "")

        def usable(match) -> bool:
            # 特定人物/機構未被旁白實體提及時，不靠弱關鍵字/同主題
            # 上片（鮑爾照片配利率週、Vitalik 配測試網同主題都誤導）。
            if not match or match.item.id in set(exclude_ids or ()):
                return False
            cats = set(getattr(match.item, "categories", []) or [])
            return match.has_entity_hit or not (
                cats & {"person", "entity_specific"})

        weak = pick_match(text, prev_asset_id, allow_weak=True,
                          strict_non_recent=strict_non_recent)
        if usable(weak):
            return weak, "downgrade_weak_match"
        topic_text = slide_texts.get(segment.get("slide"), "")
        if topic_text and topic_text != text:
            weak = pick_match(topic_text, prev_asset_id, allow_weak=True,
                              strict_non_recent=strict_non_recent)
            if usable(weak):
                return weak, "topic_inherit"
        match = category_match(text, slide_title,
                               exclude_ids={prev_asset_id, *exclude_ids}
                               - {None},
                               strict_non_recent=strict_non_recent,
                               allow_filler=allow_filler)
        if match:
            return match, ("category_filler_rescue" if allow_filler
                           else "category_match")
        if topic_text and topic_text != text:
            match = category_match(topic_text, slide_title,
                                   exclude_ids={prev_asset_id, *exclude_ids}
                                   - {None},
                                   strict_non_recent=strict_non_recent,
                                   allow_filler=allow_filler)
            if match:
                return match, "topic_category_match"
        return None, ""

    def assign_material(scene: dict, match, reason: str) -> None:
        scene["scene_type"] = match.item.type
        scene["asset_id"] = match.item.id
        scene["asset"] = match.item.to_dict()
        scene["chart_spec"] = None
        scene["bignum_spec"] = None
        scene["needs_material"] = False
        scene["match_score"] = match.score
        scene["match_reasons"] = list(match.reasons)
        scene["reason"] = reason
        usage[match.item.id] = usage.get(match.item.id, 0) + 1

    def release_material(scene: dict) -> None:
        asset_id = scene.get("asset_id")
        if asset_id and usage.get(asset_id):
            usage[asset_id] -= 1
            if usage[asset_id] <= 0:
                del usage[asset_id]
        scene["asset_id"] = None
        scene["asset"] = None

    # ---- 第一 pass：逐幕判斷 ----
    for index, segment in enumerate(segments):
        text = str(segment.get("text") or "")
        numbers = _displayable(extract_numbers(text))
        prev_asset_id = scenes[-1]["asset_id"] if scenes else None
        scene = {
            "index": index,
            "speaker": segment.get("speaker"),
            "text": text,
            "duration_sec": _estimate_duration(segment),
            "scene_type": None, "asset_id": None, "asset": None,
            "chart_spec": None, "bignum_spec": None,
            "numbers": [n.to_dict() for n in numbers],
            "reason": "", "needs_material": False,
            "match_score": None, "match_reasons": [],
            "slide_title": segment.get("slide_title") or "",
            "_numbers_obj": numbers, "_segment": segment,
            "_chart_density": 0,
        }
        spec = _chart_spec(numbers, segment)
        groups = _comparable_groups(numbers)
        density = max([len(g) for g in groups.values()], default=0)
        if spec and spec["chart_type"] == "index_gauge":
            density = max(density, 2)
        scene["_chart_density"] = density if spec else 0
        match = pick_match(text, prev_asset_id)
        entity_match = match if (match and match.has_entity_hit) else None

        if index == 0 and match:
            # 第一幕必須真實素材（開場先給真實畫面，數據圖表稍後再上）；
            # 在第一 pass 就定案，避免約束 pass 時好素材已被重用上限佔滿。
            assign_material(scene, match,
                            f"first_scene_real:{','.join(match.reasons)}")
        elif entity_match and not (spec and density >= 3):
            assign_material(scene, entity_match,
                            f"entity_hit:{','.join(entity_match.reasons)}")
        elif spec and density >= 2 and (
                density >= 3 or not match or match.score < 6):
            # 數據幕優先真實素材＋數字 overlay（Mo：真實素材為主體，
            # 圖表只在數據真的密集/配不到素材時上；index_gauge 已
            # 由 _chart_spec 依 beat 決定，不再無條件搶圖表幕）。
            # 同一素材
            # 一集只用一次後素材更珍貴，不能讓圖表吃掉大半集（2026-12-15
            # 實測真實占比掉到 38%）。
            scene["scene_type"] = "chart"
            scene["chart_spec"] = spec
            scene["reason"] = f"data_dense:density={density}:{spec['chart_type']}"
        elif match and spec and density >= 2:
            assign_material(scene, match,
                            f"data_with_material:{','.join(match.reasons)}")
        elif len(numbers) == 1 and _is_impactful(numbers[0]) \
                and not (match and match.score >= 6):
            scene["scene_type"] = "bignum"
            scene["bignum_spec"] = _bignum_spec(numbers[0], segment)
            scene["reason"] = f"single_impactful_number:{numbers[0].label_zh}"
        elif match:
            assign_material(scene, match,
                            f"keyword_match:{','.join(match.reasons)}")
        elif numbers:
            weak, how = pick_expanded(text, segment, prev_asset_id)
            if weak:
                assign_material(scene, weak,
                                f"{how}:{','.join(weak.reasons)}")
            else:
                primary = _primary_number(numbers, segment)
                scene["scene_type"] = "bignum"
                scene["bignum_spec"] = _bignum_spec(primary, segment)
                scene["reason"] = "no_material_match:downgrade_bignum"
        else:
            weak, how = pick_expanded(text, segment, prev_asset_id)
            if weak:
                assign_material(scene, weak,
                                f"{how}:{','.join(weak.reasons)}")
            else:
                # 降級在 planner 內定案為 bignum 文字卡並進呈現輪替，
                # 不再以 needs_material 照片交給 renderer 在輪替外
                # 改成白底「關鍵數字」卡（2026-12-15 版型呆板根因）。
                scene["scene_type"] = "bignum"
                scene["needs_material"] = True
                scene["bignum_spec"] = {
                    "title_zh": segment.get("slide_title") or "",
                    "display": (_key_clauses(text, 1) or ["本集重點"])[0],
                    "value": None, "sub_zh": "", "source_note": ""}
                scene["reason"] = "no_material_match:downgrade_text_card"
        scenes.append(scene)

    violations: list[str] = []

    def is_real(scene: dict) -> bool:
        return scene["scene_type"] in REAL_SCENE_TYPES and bool(scene["asset_id"])

    def real_ratio() -> float:
        total = sum(s["duration_sec"] for s in scenes)
        if total <= 0:
            return 0.0
        return sum(s["duration_sec"] for s in scenes if is_real(s)) / total

    def convert_to_material(scene: dict, why: str, allow_weak: bool = False, exclude_ids=()) -> bool:
        """把圖表／bignum 幕改回素材幕（尊重不連續重用與重用上限）。"""
        idx = scene["index"]
        neighbors = {scenes[j]["asset_id"] for j in (idx - 1, idx + 1)
                     if 0 <= j < len(scenes) and scenes[j]["asset_id"]}
        if library is None or len(library) == 0:
            return False
        if allow_weak:
            best, how = pick_expanded(scene["text"], scene["_segment"],
                                      None, exclude_ids=neighbors | set(exclude_ids),
                                      allow_filler=True)
            if not best:
                return False
            release_material(scene)
            assign_material(
                scene, best,
                f"{why}:converted_to_material:{how}:{','.join(best.reasons)}")
            return True
        exclude = {aid for aid, c in usage.items() if c >= max_reuse} | neighbors | _WASHED_OUT_ASSET_IDS
        matches = library.match(_match_text(scene["text"]),
                                exclude_ids=exclude, limit=12, min_score=6)
        if not matches:
            return False
        matches = _drop_coin_if_alternative(matches, scene["text"])
        best = rank_matches(matches, scene["text"])[0]
        release_material(scene)
        assign_material(scene, best,
                        f"{why}:converted_to_material:{','.join(best.reasons)}")
        return True

    def convert_to_bignum_or_photo(scene: dict, why: str) -> None:
        release_material(scene)
        scene["chart_spec"] = None
        numbers = scene["_numbers_obj"]
        scene["scene_type"] = "bignum"
        if numbers:
            primary = _primary_number(numbers, scene["_segment"])
            scene["bignum_spec"] = _bignum_spec(primary, scene["_segment"])
        else:
            scene["needs_material"] = True
            scene["bignum_spec"] = {
                "title_zh": scene["_segment"].get("slide_title") or "",
                "display": (_key_clauses(scene["text"], 1)
                            or ["本集重點"])[0],
                "value": None, "sub_zh": "", "source_note": ""}
        scene["reason"] = f"{why}:{scene['reason']}"

    # ---- 約束 1：第一幕必須真實素材 ----
    if scenes and not is_real(scenes[0]):
        if not convert_to_material(scenes[0], "first_scene_must_be_real", allow_weak=True):
            violations.append("first_scene_not_real:no_matching_material")

    # ---- 約束 2：圖表不連續（保留數據較密集者） ----
    # 兩幕都試著改回素材（含類別擴大匹配）；都配不到就保留並在
    # 最終複查明列 violation，不再把 victim 轉成 bignum 假裝修好
    # （bignum 仍是同類呆板卡，連續問題根本沒解）。
    for i in range(1, len(scenes)):
        if scenes[i]["scene_type"] in ("chart", "bignum") and scenes[i - 1]["scene_type"] in ("chart", "bignum"):
            ordered = sorted((scenes[i - 1], scenes[i]),
                             key=lambda sc: sc["_chart_density"])
            for victim in ordered:
                if convert_to_material(victim, "no_consecutive_charts",
                                       allow_weak=True):
                    break

    # ---- 約束 3：真實素材時長占比 >= min_real_ratio ----
    if scenes and real_ratio() < min_real_ratio:
        candidates = sorted(
            (s for s in scenes if not is_real(s)),
            key=lambda s: (s["_chart_density"], -s["duration_sec"]))
        for scene in candidates:
            if real_ratio() >= min_real_ratio:
                break
            convert_to_material(scene, "real_ratio_below_min",
                                allow_weak=True)
        if real_ratio() < min_real_ratio:
            violations.append(
                f"real_ratio_below_min:{real_ratio():.2f}<{min_real_ratio}:"
                "no_more_matching_material")

    # ---- 約束 3b：連續卡幕再平衡（版型輪替）----
    # 素材庫配完後仍有 >=3 連續 chart/bignum 時，不硬湊無關素材，
    # 也不放任整段呆板卡：從「轉成卡也不會形成連續卡」的真實幕借
    # 一張與卡幕同主題類別的素材拆串，借出幕改進呈現輪替。真實
    # 占比不因借調下降（優先借時長不長於目標幕者），素材仍一集
    # 一次、機構守衛與人物/結尾專用限制照舊。
    def _card_run_around(idx: int) -> int:
        length = 1
        j = idx - 1
        while j >= 0 and scenes[j]["scene_type"] in ("chart", "bignum"):
            length += 1
            j -= 1
        j = idx + 1
        while j < len(scenes) and scenes[j]["scene_type"] in (
                "chart", "bignum"):
            length += 1
            j += 1
        return length

    if library is not None and len(library) > 0:
        for _ in range(len(scenes)):
            runs = []
            start = None
            for i, scene in enumerate(scenes + [None]):
                is_card = scene is not None and scene["scene_type"] in (
                    "chart", "bignum")
                if is_card and start is None:
                    start = i
                elif not is_card and start is not None:
                    if i - start >= 3:
                        runs.append(list(range(start, i)))
                    start = None
            if not runs:
                break
            run = runs[0]
            targets = sorted(
                run,
                key=lambda idx: max(idx - run[0], run[-1] - idx))
            swapped = False
            for target_idx in targets:
                target = scenes[target_idx]
                categories = set(scene_categories(
                    target["text"], target["slide_title"]))
                if not categories:
                    continue
                keyword_scores = {
                    m.item.id: m.score for m in library.match(
                        _match_text(target["text"]), exclude_ids=(),
                        limit=len(library), min_score=0)}
                donors = []
                for donor in scenes:
                    if donor["index"] in run or donor["index"] == 0:
                        continue
                    if not is_real(donor):
                        continue
                    if _card_run_around(donor["index"]) > 2:
                        continue
                    item = library.get(donor["asset_id"])
                    if item is None:
                        continue
                    item_categories = set(
                        getattr(item, "categories", []) or [])
                    if item_categories & {"person", "entity_specific"}:
                        continue
                    if "closing" in item_categories and \
                            "closing" not in categories:
                        continue
                    overlap = item_categories & categories
                    keyword = keyword_scores.get(item.id, 0.0)
                    if not overlap and keyword < 3:
                        continue
                    # 同 category_match 合理性規則：單類別＋零關鍵字
                    # 不借調（泛配形狀），寧可連續卡也不硬湊。
                    if len(overlap) < 2 and keyword <= 0 and \
                            not _raw_keyword_hit(item, target["text"]):
                        continue
                    if not _institution_ok(item, target["text"]):
                        continue
                    # 借出幕本身越能站成卡（數據密度高）、素材對目標
                    # 越相關、時長越不吃真實占比，越優先借。
                    donors.append((
                        -(4.0 * len(overlap) + min(keyword, 8.0)
                          + 2.0 * donor["_chart_density"]
                          + (1.0 if item.type == "video" else 0.0)),
                        max(0.0, donor["duration_sec"]
                            - target["duration_sec"]),
                        donor["index"], donor, item, sorted(overlap)))
                if not donors:
                    continue
                donors.sort(key=lambda d: d[:3])
                _, _, _, donor, item, overlap = donors[0]
                donor_idx = donor["index"]
                release_material(donor)
                convert_to_bignum_or_photo(donor, "card_run_rebalance")
                assign_material(
                    target,
                    Match(item=item,
                          score=keyword_scores.get(item.id, 0.0),
                          reasons=[f"category:{','.join(overlap)}"]),
                    f"card_run_rebalance:swapped_from_scene_{donor_idx}:"
                    f"category:{','.join(overlap)}")
                swapped = True
                break
            if not swapped:
                break

    # ---- 約束 4（複查）：同一素材一集只用一次（Mo 2026-12-15）----
    # 選材當下已排除已用素材，這裡是最後防線：任何重複（含不連續）
    # 後出現者改配未用素材，配不到就降級圖表／大數字，絕不重複上片。
    seen_assets: set[str] = set()
    for scene in scenes:
        aid = scene["asset_id"]
        if not aid:
            continue
        if aid in seen_assets:
            if not convert_to_material(scene, "no_duplicate_asset"):
                convert_to_bignum_or_photo(scene, "no_duplicate_asset")
            aid = scene["asset_id"]
            if not aid:
                continue
        seen_assets.add(aid)
    duplicates = sorted(aid for aid, c in usage.items() if c > max_reuse)
    if duplicates:
        violations.append(f"duplicate_assets:{','.join(duplicates)}")

    # ---- 約束 5（複查）：連續 chart/bignum 明列，不假裝通過 ----
    run_start = None
    for i, scene in enumerate(scenes + [None]):
        is_card = scene is not None and scene["scene_type"] in (
            "chart", "bignum")
        if is_card and run_start is None:
            run_start = i
        elif not is_card and run_start is not None:
            run = list(range(run_start, i))
            if len(run) >= 3:
                violations.append(
                    f"consecutive_chart_run:{run[0]}-{run[-1]}:"
                    f"len={len(run)}:no_more_matching_material")
            elif len(run) == 2:
                violations.append(
                    f"consecutive_chart_scenes:{run[0]},{run[1]}:"
                    "no_more_matching_material")
            run_start = None

    # ---- 約束 6：素材 overlap 預算自癒（2026-12-19 二次擋下）----
    # 近 3 集重用 >25% 會被 publish gate 擋公開；過去 planner 配不到
    # 非 recent 就放行 recent、renderer 又只在缺素材/占比不足時補
    # fresh，overlap 超標無人自癒、整集渲完才被擋。這裡在規劃層
    # 保證預算：超標時逐幕把 recent 幕換成非 recent 弱匹配/類別
    # 素材（strict，不放行 recent）；換不到才降級為有意義標籤的
    # bignum 卡（不連續成串、真實占比留緩衝、第一幕不降級）。
    # 門檻不放寬；真的降不下來明列 violation 交 gate 裁決。
    from media.material_system import ASSET_OVERLAP_MAX as _OVERLAP_MAX
    overlap_budget_actions: list[str] = []

    def _overlap_now() -> tuple[int, int]:
        ids = [s["asset_id"] for s in scenes if s.get("asset_id")]
        return sum(1 for a in ids if a in recent_ids), len(ids)

    _recent_before, _total_before = _overlap_now()
    asset_overlap_before_budget = (
        _recent_before / _total_before if _total_before else 0.0)
    if recent_ids:
        for _ in range(len(scenes) + 1):
            recent_n, total_n = _overlap_now()
            if not total_n or recent_n / total_n <= _OVERLAP_MAX:
                break
            candidates = [s for s in scenes
                          if s.get("asset_id") in recent_ids]
            # 實體命中幕最後動（換掉會失去具名畫面）；其餘短幕優先
            # （降級時真實占比損失最小）。
            candidates.sort(key=lambda s: (
                "entity_hit" in (s.get("reason") or ""),
                s["duration_sec"], s["index"]))
            progressed = False
            for scene in candidates:
                neighbors = {scenes[j]["asset_id"]
                             for j in (scene["index"] - 1,
                                       scene["index"] + 1)
                             if 0 <= j < len(scenes)
                             and scenes[j]["asset_id"]}
                best, how = pick_expanded(
                    scene["text"], scene["_segment"], None,
                    exclude_ids=neighbors, strict_non_recent=True)
                if best and best.item.id not in recent_ids:
                    release_material(scene)
                    assign_material(
                        scene, best,
                        f"overlap_budget_replace:{how}:"
                        f"{','.join(best.reasons)}")
                    overlap_budget_actions.append(
                        f"scene{scene['index']}:replace:{best.item.id}")
                    progressed = True
                    break
            if progressed:
                continue
            for scene in candidates:
                if scene["index"] == 0:
                    continue  # 第一幕必須真實素材，不降級
                idx = scene["index"]
                if any(0 <= j < len(scenes) and scenes[j]["scene_type"]
                       in ("chart", "bignum")
                       for j in (idx - 1, idx + 1)):
                    continue  # 降級會形成連續卡串，換下一幕
                total_dur = sum(s["duration_sec"] for s in scenes) or 1.0
                if (real_ratio()
                        - scene["duration_sec"] / total_dur
                        < min_real_ratio + 0.05):
                    continue  # 真實占比緩衝不足，不降級
                convert_to_bignum_or_photo(scene, "overlap_budget_downgrade")
                overlap_budget_actions.append(
                    f"scene{idx}:downgrade_bignum")
                progressed = True
                break
            if not progressed:
                break
        recent_n, total_n = _overlap_now()
        if total_n and recent_n / total_n > _OVERLAP_MAX:
            violations.append(
                f"asset_overlap_above_budget:{recent_n}/{total_n}"
                f"={recent_n / total_n:.2f}>{_OVERLAP_MAX}:"
                "no_non_recent_material")

    # ---- 圖卡類型全刪（Mo 2026-12-25 09:33）----
    # 柱圖/黃條chip/標籤線/價格條/大數字count-up 全部停用，
    # 日報只用素材全幅＋字幕＋標題文字。chart/bignum 幕一律
    # 轉素材幕；配不到就用未用過的庫存素材保底，絕不畫圖卡。
    for scene in scenes:
        if scene["scene_type"] in ("chart", "bignum"):
            _used = {sc["asset_id"] for sc in scenes if sc.get("asset_id")}
            if not convert_to_material(scene, "cards_disabled_20261225",
                                       allow_weak=True,
                                       exclude_ids=_used | recent_ids):
                used_ids = {sc["asset_id"] for sc in scenes
                            if sc.get("asset_id")}
                # 保底不依庫存順序拿第一個未用素材（庫存偏比特幣
                # 圓圖就整段圓圖）：依相關性＋視覺多樣性挑。
                # 保底不碰 recent（overlap 預算已自癒降級的幕，
                # 保底再拿 recent 會把 overlap 拉回超標）。
                picked = _pick_diverse_fallback(
                    scene, used_ids | recent_ids)
                if picked is not None:
                    from .library import Match as _Match
                    assign_material(scene, _Match(item=picked, score=1,
                                                  reasons=["cards_disabled_fallback"]),
                                    "cards_disabled_20261225:fallback_material")
                else:
                    scene["scene_type"] = "photo"
                    scene["chart_spec"] = None
                    scene["bignum_spec"] = None
                    scene["needs_material"] = True
                    violations.append(
                        f"cards_disabled_no_material:scene{scene['index']}")
        scene["overlay_techniques"] = []
        scene["presentation"] = None
        scene["presentation_spec"] = None

    # cards_disabled 已把 chart/bignum 全轉素材幕，約束5的連續卡
    # violation 若最終已無連續卡幕即為過時紀錄，清除避免誤擋公開。
    _still_card_run = False
    _run = 0
    for _sc in scenes:
        _run = _run + 1 if _sc["scene_type"] in ("chart", "bignum") else 0
        if _run >= 2:
            _still_card_run = True
    if not _still_card_run:
        violations = [v for v in violations
                      if not v.startswith("consecutive_chart")]

    # ---- 約束 7：素材視覺多樣性上限（Mo 2026-12-25）----
    # 任一視覺主體 <=25% 幕、相鄰不重複主體；比特幣圓圖另須
    # 旁白明確講比特幣本身。超標幕逐幕換未用過的多樣素材
    # （_pick_diverse_fallback 已含具體對象加分與圓圖排除）；
    # 換不到（庫存真的只有同主體）明列 violation 交閘門裁決，
    # 不假裝通過、也不拿重複 asset_id 湊。
    from media.material_system import (
        diversity_gate_reasons as _diversity_reasons,
        visual_subject_counts as _subject_counts,
    )
    diversity_actions: list[str] = []
    for _ in range(len(scenes) + 1):
        material_scenes = [s for s in scenes if s.get("asset_id")]
        subjects = [_subject_of(s.get("asset")) for s in material_scenes]
        if not _diversity_reasons(subjects):
            # 占比/相鄰合格後，再查圓圖資格（講其他主題不用圓圖）。
            bad_coin = [s for s in material_scenes
                        if _subject_of(s.get("asset")) == "bitcoin_coin"
                        and not _coin_allowed(s.get("text") or "")]
            if not bad_coin:
                break
            targets = bad_coin
        else:
            counts = _subject_counts(subjects)
            cap = _subject_cap(len(subjects))
            over = {subj for subj, n in counts.items() if n > cap}
            targets = []
            for pos, scene in enumerate(material_scenes):
                subj = subjects[pos]
                adjacent = pos > 0 and subj != "other" \
                    and subj == subjects[pos - 1]
                if subj in over or adjacent:
                    targets.append(scene)
            # 後出現者先換（保留先出現的同主體幕）、實體命中最後動。
            targets.sort(key=lambda s: (
                "entity_hit" in (s.get("reason") or ""),
                -s["index"]))
        progressed = False
        for scene in targets:
            used_ids = {sc["asset_id"] for sc in scenes
                        if sc.get("asset_id")} - {scene["asset_id"]}
            # 再平衡不拿 recent 換材，避免破壞 overlap 預算自癒。
            picked = _pick_diverse_fallback(
                scene, used_ids | recent_ids)
            if picked is None or picked.id == scene["asset_id"]:
                continue
            old_subject = _subject_of(scene.get("asset"))
            if _subject_of(picked) == old_subject \
                    and old_subject != "other":
                continue  # 換了還是同主體，不算修復
            release_material(scene)
            assign_material(
                scene, Match(item=picked, score=1,
                             reasons=[f"diversity:{old_subject}"
                                      f"->{_subject_of(picked)}"]),
                f"visual_diversity_replace:{old_subject}"
                f"->{_subject_of(picked)}")
            diversity_actions.append(
                f"scene{scene['index']}:{old_subject}"
                f"->{_subject_of(picked)}:{picked.id}")
            progressed = True
            break
        if not progressed:
            break
    _final_subjects = [_subject_of(s.get("asset")) for s in scenes
                       if s.get("asset_id")]
    violations.extend(_diversity_reasons(_final_subjects))
    _bad_coin_n = sum(
        1 for s in scenes if s.get("asset_id")
        and _subject_of(s.get("asset")) == "bitcoin_coin"
        and not _coin_allowed(s.get("text") or ""))
    if _bad_coin_n:
        violations.append(
            f"bitcoin_coin_without_bitcoin_itself_narration:x{_bad_coin_n}")

    # ---- 呈現輪替（Mo 2026-12-14 19:52；2026-12-15 全覆蓋）：
    # 所有 chart/bignum 幕都進輪替，含無 value 的降級文字卡（舊邏輯
    # 只給有 value 者，19 幕 presentation=None 反覆白底關鍵數字卡）。
    # 同集組合不重複、連續幕版型不同；真實素材幕不套圖表呈現。
    used_combos: list[str] = []
    used_overlay: list[str] = []
    card_idx = [sc["index"] for sc in scenes
                if sc["scene_type"] in ("chart", "bignum")]
    section_no = 0
    prev_slide = None
    for scene in scenes:
        scene["presentation"] = None
        slide_now = scene.get("slide_title") or ""
        is_section_start = bool(slide_now) and slide_now != prev_slide
        if is_section_start:
            section_no += 1
        prev_slide = slide_now or prev_slide
        if False and scene["scene_type"] in ("chart", "bignum"):
            spec = presentation_spec_for_scene(scene)
            # 情境提示（Mo 2026-12-15 驚艷手法進正式流程）：第一張
            # 卡幕數字衝擊、段落首幕段落標題、最後一張卡幕清單卡。
            if card_idx and scene["index"] == card_idx[-1] \
                    and len(card_idx) > 2:
                spec["_hint"] = "closing"
            elif card_idx and scene["index"] == card_idx[0]:
                spec["_hint"] = "opening"
            elif is_section_start and section_no > 1:
                spec["_hint"] = "section"
                spec["_section_no"] = f"{section_no:02d}"
                spec["_section_idx"] = section_no - 1
            pres = _presentation.choose_presentation(
                spec, presentation_history or [], used_combos)
            if pres["chart_type"] in _presentation.WOW_TECHNIQUES \
                    and library is not None:
                # 驚艷幕掛真實照片背景：只用未被其他幕用過的照片
                # （素材一集一次不破例），人物/機構專屬圖不靠弱匹配上。
                used_ids = {sc["asset_id"] for sc in scenes
                            if sc.get("asset_id")}
                used_ids |= {sc.get("bg_asset_id") for sc in scenes
                             if sc.get("bg_asset_id")}
                picked = None
                for m in library.match(
                        _match_text(f"{slide_now} {scene['text']}"),
                        exclude_ids=used_ids, limit=8, min_score=6):
                    cats = set(getattr(m.item, "categories", []) or [])
                    if m.item.type != "photo" or (
                            cats & {"person", "entity_specific"}
                            and not m.has_entity_hit):
                        continue
                    picked = m.item
                    break
                if picked is None:
                    # 類別相符的未用照片當背景層（壓暗模糊，不搶主體）
                    want = set(scene_categories(scene["text"], slide_now))
                    for item in library.by_type("photo"):
                        cats = set(getattr(item, "categories", []) or [])
                        if item.id in used_ids or cats & {
                                "person", "entity_specific"}:
                            continue
                        if "closing" in cats and \
                                spec.get("_hint") != "closing":
                            continue
                        if want & cats:
                            picked = item
                            break
                if picked is not None:
                    spec["bg_image"] = picked.path
                    spec["bg_asset_id"] = picked.id
                    scene["bg_asset_id"] = picked.id
                    usage[picked.id] = usage.get(picked.id, 0) + 1
            pres = dict(pres)
            scene["presentation"] = pres
            scene["presentation_spec"] = spec
            used_combos.append(pres["combo"])
            scene["reason"] = (scene.get("reason") or "") + \
                f";presentation:{pres['combo']}"
        # overlay 全幕覆蓋（2026-12-22 整片審計：57 場僅 2 場
        # presentation、55 場 None，技巧輪替沒發生）：素材幕也
        # 依內容資格選輕量可見技巧，數據幕必有可見技巧；選取
        # 看內容（scene+spec），同集不重複、池用完才允許重用
        # 非相鄰技巧。fallback 幕同樣走這裡，不漏接。
        from presentation_techniques import choose_overlay_techniques
        _spec_for_overlay = scene.get("presentation_spec") or {
            "title_zh": slide_now,
            "series": [{"label": n.get("context_zh"),
                        "value": n.get("value"),
                        "display": n.get("label_zh"),
                        "kind": n.get("kind")}
                       for n in scene.get("numbers") or []
                       if isinstance(n, dict)]}
        _overlay = choose_overlay_techniques(
            presentation_history or [], count=1,
            used_this_episode=used_overlay,
            scene=scene, spec=_spec_for_overlay)
        if not _overlay:
            _overlay = choose_overlay_techniques(
                presentation_history or [], count=1,
                used_this_episode=used_overlay[-3:],
                scene=scene, spec=_spec_for_overlay)
        scene["overlay_techniques"] = []  # 圖卡全刪 2026-12-25
        if scene.get("presentation"):
            scene["presentation"]["overlay_techniques"] = []
    card_scenes = [sc for sc in scenes
                   if sc["scene_type"] in ("chart", "bignum")]
    missing_pres = [sc["index"] for sc in card_scenes
                    if not sc.get("presentation")]
    if missing_pres:
        violations.append(
            f"presentation_missing:{','.join(map(str, missing_pres))}")
    if len(used_combos) != len(set(used_combos)):
        violations.append("presentation_combo_repeated_in_episode")

    duplicates = sorted(aid for aid, c in usage.items() if c > max_reuse)
    total_duration = sum(s["duration_sec"] for s in scenes)
    stats = {
        "scene_count": len(scenes),
        "total_duration_sec": total_duration,
        "real_duration_sec": sum(s["duration_sec"] for s in scenes if is_real(s)),
        "real_ratio": real_ratio(),
        "chart_count": sum(1 for s in scenes if s["scene_type"] == "chart"),
        "bignum_count": sum(1 for s in scenes if s["scene_type"] == "bignum"),
        "needs_material_count": sum(1 for s in scenes if s["needs_material"]),
        "asset_usage": dict(usage),
        "fresh_asset_count": sum(
            1 for sc in scenes if sc.get("asset")
            and "fresh_daily" in (sc["asset"].get("categories") or [])),
        "recent_reused_count": sum(
            1 for sc in scenes if sc.get("asset_id") in recent_ids),
        "asset_overlap_before_budget": asset_overlap_before_budget,
        "overlap_budget_actions": overlap_budget_actions,
        "collected_asset_count": sum(
            1 for sc in scenes if sc.get("asset")
            and "collected_library" in (sc["asset"].get("categories") or [])),
        "asset_overlap_rate": __import__(
            "media.material_system", fromlist=["overlap_rate"]).overlap_rate(
            [sc["asset_id"] for sc in scenes if sc.get("asset_id")],
            asset_history or [], "asset_ids"),
        "presentation_overlap_rate": __import__(
            "media.material_system", fromlist=["overlap_rate"]).overlap_rate(
            used_combos, presentation_history or [], "combos"),
        "library_size": len(library) if library is not None else 0,
        "duplicate_asset_ids": duplicates,
        "visual_subject_counts": _subject_counts(_final_subjects),
        "visual_subject_max_share": (
            max(_subject_counts(_final_subjects).values(), default=0)
            / len(_final_subjects) if _final_subjects else 0.0),
        "bitcoin_coin_count": _final_subjects.count("bitcoin_coin"),
        "bitcoin_coin_share": (
            _final_subjects.count("bitcoin_coin") / len(_final_subjects)
            if _final_subjects else 0.0),
        "diversity_actions": diversity_actions,
        "presentation_combos": used_combos,
        "overlay_techniques": used_overlay,
        "presentation_coverage": (
            len(used_combos) / len(card_scenes) if card_scenes else 1.0),
        # 可見技巧覆蓋率（presentation 或 overlay）：整片審計
        # 2/57 的反面指標，gate 以此擋下（verify.py）。
        "visible_technique_coverage": (
            sum(1 for sc in scenes
                if sc.get("presentation")
                or sc.get("overlay_techniques")) / len(scenes)
            if scenes else 1.0),
        "data_scene_technique_coverage": (
            sum(1 for sc in scenes if sc.get("numbers") and (
                sc.get("presentation") or sc.get("overlay_techniques")))
            / max(1, sum(1 for sc in scenes if sc.get("numbers")))),
        "distinct_presentation_combos": len(set(used_combos)),
        "plain_bignum_count": sum(
            1 for sc in card_scenes if not sc.get("presentation")),
    }
    for scene in scenes:
        scene.pop("_numbers_obj", None)
        scene.pop("_segment", None)
        scene.pop("_chart_density", None)
    return {"scenes": scenes, "stats": stats, "violations": violations}


def plan_scenes(segments: list[dict], library: Library | None, *,
                min_real_ratio: float = 0.6,
                max_reuse: int = 1,
                presentation_history: list[dict] | None = None,
                asset_history: list[dict] | None = None,
                today_str: str | None = None) -> list[dict]:
    """幕計畫 list[dict]（需要 stats/violations 時用 plan_episode）。"""
    return plan_episode(segments, library, min_real_ratio=min_real_ratio,
                        max_reuse=max_reuse,
                        presentation_history=presentation_history,
                        asset_history=asset_history,
                        today_str=today_str)["scenes"]
