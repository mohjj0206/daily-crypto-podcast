"""結構化事實一致性檢查（優化第一階段第一步，2026-12-24）。

背景：日報圖卡數字長期靠 media/scene_engine/numbers.py 從旁白文案
正則抽取，事故形狀包括恐懼貪婪指數誤抓「12月」的 12（畫面 12、
旁白 10）、Bitwise 流出誤標貝萊德、11 月 PCE 誤標 12 月（公布月
混淆資料月）、漲跌符號與旁白方向相反。numbers.py 已逐案修補抽取
規則，但「畫面宣稱 vs 查證事實」之間沒有一層結構化對照。

本模組定義 fact schema 與 checker，先以 report（非阻擋）模式存在：
只回傳 reasons 清單，不 raise、不擋發布。證明不誤擋正常劇本後，
才談接成硬閘門（見 docs 優化計劃第一階段）。

Fact schema（dict 或 Fact dataclass）：
    value   float        查證數值（帶號；流出/下跌為負或以 sign 表達）
    entity  str          主體（Bitwise／恐懼貪婪指數／比特幣選擇權…）
    period  str          資料期間（2026-11／2026-12-23／24h…），
                         是「資料月」不是公布月
    source  str          來源（alternative.me／BEA 2026-12-23 公布…）
    unit    str          單位（美元／%／點／""）
    sign    int          +1 / -1 / 0，方向語意（漲/流入 +1，跌/流出 -1）
    kind    str          index/amount_usd/percent_change/price_usd/…
    published_period str 選填，公布期間，用來抓資料月/公布月混淆

Claim（畫面宣稱）dict：
    label   str          圖卡/series 標籤
    display str          畫面顯示字串（如 "12"、"-4.39%"、"121 億美元"）
    value   float|None   畫面數值（抽不到可 None，只查標籤/符號）
    narration str        對應旁白句（選填，查方向詞與日期數字）
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

# 已知實體別名 -> 標準名。標籤出現別家實體、且不含事實主體，即誤標。
ENTITY_ALIASES: dict[str, tuple[str, ...]] = {
    "貝萊德": ("貝萊德", "BlackRock", "iShares"),
    "Bitwise": ("Bitwise",),
    "富達": ("富達", "Fidelity"),
    "灰度": ("灰度", "Grayscale"),
    "ARK": ("ARK", "方舟"),
    "Deribit": ("Deribit",),
    "Strategy": ("Strategy", "微策略"),
    "幣安": ("幣安", "Binance"),
    "Coinbase": ("Coinbase",),
    "Kraken": ("Kraken",),
    "OKX": ("OKX",),
    "Bybit": ("Bybit",),
    "Tether": ("Tether", "泰達"),
}

_UP_WORDS = ("上漲", "漲幅", "漲", "回升", "攀升", "走高", "反彈",
             "流入", "淨流入", "增加", "成長", "年增", "月增")
_DOWN_WORDS = ("下跌", "跌幅", "跌", "回落", "走低", "下滑", "重挫",
               "流出", "淨流出", "減少", "下降", "年減", "月減")
_DATE_RE = re.compile(r"(\d{1,2})月(\d{1,2})日")
_MONTH_RE = re.compile(r"(\d{1,2})月")
_PERIOD_MONTH_RE = re.compile(r"^\d{4}-(\d{1,2})(?:-\d{1,2})?$")


@dataclass
class Fact:
    value: float
    entity: str
    period: str
    source: str
    unit: str = ""
    sign: int = 0
    kind: str = ""
    published_period: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _as_fact(fact) -> dict:
    if isinstance(fact, Fact):
        return fact.to_dict()
    return dict(fact or {})


def validate_fact_schema(fact) -> list[str]:
    """fact 本身的 schema 檢查；缺欄位/自相矛盾回 reasons。"""
    f = _as_fact(fact)
    reasons = []
    for key in ("value", "entity", "period", "source"):
        if f.get(key) in (None, ""):
            reasons.append(f"fact_missing_field:{key}")
    value = f.get("value")
    sign = f.get("sign") or 0
    if isinstance(value, (int, float)) and sign:
        if (value > 0 and sign < 0) or (value < 0 and sign > 0):
            reasons.append("fact_sign_value_conflict")
    if f.get("kind") == "index" and isinstance(value, (int, float)):
        if not 0 <= value <= 100:
            reasons.append("fact_index_out_of_range")
    return reasons


def _label_entities(label: str) -> set[str]:
    found = set()
    for canonical, aliases in ENTITY_ALIASES.items():
        if any(a in label for a in aliases):
            found.add(canonical)
    return found


def _fact_entity_canonical(entity: str) -> str:
    for canonical, aliases in ENTITY_ALIASES.items():
        if entity == canonical or entity in aliases:
            return canonical
    return entity


def _period_month(period: str) -> int | None:
    m = _PERIOD_MONTH_RE.match(str(period or "").strip())
    return int(m.group(1)) if m else None


def check_claim_against_fact(fact, claim, where: str = "claim") -> list[str]:
    """單一畫面宣稱 vs 查證事實；回 reasons（空 list＝一致）。

    覆蓋四種已知事故形狀：
    1. 指數值誤抓日期數字（12月23日 -> 畫面 12、事實 10）
    2. 實體標籤與來源主體不符（Bitwise 標成貝萊德）
    3. 資料月份與公布月份混淆（11 月 PCE 標成 12 月）
    4. 漲跌符號與旁白方向相反（旁白跌、畫面 +）
    """
    f = _as_fact(fact)
    claim = claim or {}
    label = str(claim.get("label") or "")
    display = str(claim.get("display") or "")
    narration = str(claim.get("narration") or "")
    claim_value = claim.get("value")
    reasons: list[str] = []

    # 2) 實體誤標：標籤點名別家實體、且事實主體不在標籤裡。
    fact_entity = _fact_entity_canonical(str(f.get("entity") or ""))
    label_entities = _label_entities(label)
    # fact 主體不是已知實體（泛用 context/unknown）時不判誤標，
    # 否則標籤點名任何機構都會誤報（report 模式寧漏勿誤）。
    if label_entities and fact_entity in ENTITY_ALIASES \
            and fact_entity not in label_entities:
        reasons.append(
            f"entity_label_mismatch:{where}:label={sorted(label_entities)}"
            f":fact={fact_entity}")

    # 1) 數值不一致；指數類再查是否誤抓旁白/標籤裡的日期數字。
    fact_value = f.get("value")
    if isinstance(claim_value, (int, float)) and isinstance(
            fact_value, (int, float)):
        if abs(float(claim_value) - float(fact_value)) > 1e-9:
            reasons.append(
                f"value_mismatch:{where}:claim={claim_value}"
                f":fact={fact_value}")
            date_numbers = set()
            for text in (narration, label, display):
                for m in _DATE_RE.finditer(text):
                    date_numbers.add(int(m.group(1)))
                    date_numbers.add(int(m.group(2)))
            if float(claim_value) in date_numbers:
                reasons.append(
                    f"suspected_date_number_grabbed:{where}"
                    f":claim={claim_value}")

    # 3) 資料月 vs 公布月：標籤月份必須等於 fact.period 的月份；
    #    若等於 published_period 的月份，明確標記混淆形狀。
    data_month = _period_month(str(f.get("period") or ""))
    if data_month is not None:
        label_months = [int(m) for m in _MONTH_RE.findall(label)]
        if label_months and data_month not in label_months:
            published_month = _period_month(
                str(f.get("published_period") or ""))
            if published_month is not None and \
                    published_month in label_months:
                reasons.append(
                    f"data_month_confused_with_published_month:{where}"
                    f":label_month={label_months}:data_month={data_month}")
            else:
                reasons.append(
                    f"period_month_mismatch:{where}"
                    f":label_month={label_months}:data_month={data_month}")

    # 4) 符號/方向：fact.sign、旁白方向詞、畫面顯示符號三方對照。
    fact_sign = f.get("sign") or 0
    display_sign = 0
    m = re.search(r"([+\-])\s*\d", display)
    if m:
        display_sign = 1 if m.group(1) == "+" else -1
    elif isinstance(claim_value, (int, float)) and claim_value != 0 \
            and f.get("kind") in ("percent_change", "percent_share"):
        # 金額/數量是無號量級（流出 7,730 萬顯示正數），不可由
        # claim_value 正負推方向，否則正常流出幕全誤報。
        display_sign = 1 if claim_value > 0 else -1
    if fact_sign and display_sign and fact_sign != display_sign:
        reasons.append(
            f"sign_direction_mismatch:{where}:fact_sign={fact_sign}"
            f":display_sign={display_sign}")
    if narration and display_sign:
        # 只看數字附近方向詞太脆弱；整句單一方向才判定，避免誤擋
        # 「先跌後漲」這類雙向句（report 模式寧可漏報不可誤報）。
        has_up = any(w in narration for w in _UP_WORDS)
        has_down = any(w in narration for w in _DOWN_WORDS)
        narration_sign = 0
        if has_up and not has_down:
            narration_sign = 1
        elif has_down and not has_up:
            narration_sign = -1
        if narration_sign and narration_sign != display_sign:
            reasons.append(
                f"narration_direction_vs_display_sign:{where}"
                f":narration_sign={narration_sign}"
                f":display_sign={display_sign}")
    if re.search(r"跌幅\s*\+|漲幅\s*-|流出\s*\+|流入\s*-",
                 f"{label} {display}"):
        reasons.append(f"label_direction_word_vs_sign:{where}"
                       f":label={label[:30]}:display={display[:20]}")
    return reasons


def fact_consistency_report(pairs) -> dict:
    """report 模式彙總：pairs = [(fact, claim), ...]。

    blocking 永遠 False（第一階段先證明不誤擋）；呼叫端只記錄
    reasons 進 log/逐幕證據，不得據此擋發布，直到另行接硬閘門。
    """
    reasons: list[str] = []
    for i, (fact, claim) in enumerate(pairs or []):
        reasons += validate_fact_schema(fact)
        reasons += check_claim_against_fact(fact, claim, where=f"pair[{i}]")
    return {"mode": "report", "blocking": False,
            "checked": len(pairs or []), "reasons": reasons}


# ---- 渲染前靜幀預檢（第一階段同片：純函式，先進測試不接生產） ----

def frame_luminance_stats(pixels) -> dict:
    """pixels: 灰階值或 (r,g,b) 的 iterable。回 mean/std（0-255）。"""
    values = []
    for p in pixels or []:
        if isinstance(p, (tuple, list)):
            values.append(0.299 * p[0] + 0.587 * p[1] + 0.114 * p[2])
        else:
            values.append(float(p))
    if not values:
        return {"mean": 0.0, "std": 0.0, "count": 0}
    mean = sum(values) / len(values)
    var = sum((v - mean) ** 2 for v in values) / len(values)
    return {"mean": mean, "std": var ** 0.5, "count": len(values)}


_BARS_OVERLAY_TECHNIQUES = ("chart_emphasis_trio", "table_crop_circle",
                            "metaphor_scene", "simplified_redraw")
_STORYBOARD_TECHNIQUES = ("storyboard_alignment", "new_element_per_line")


def check_scene_still(scene, where: str = "scene") -> list[str]:
    """單幕靜幀/規格預檢：近全白、全灰空白、單值 chart 空框、
    storyboard 三框同題。scene 為 dict，可帶：
        luminance: {mean, std}（frame_luminance_stats 結果）
        chart_spec: {chart_type, series:[...]}
        storyboard_frames: [label, ...]
    無對應欄位就不判（不臆測）。
    """
    scene = scene or {}
    reasons = []
    lum = scene.get("luminance") or {}
    if lum:
        mean, std = lum.get("mean"), lum.get("std")
        if isinstance(mean, (int, float)) and isinstance(std, (int, float)):
            if mean >= 245 and std <= 12:
                reasons.append(f"near_white_scene:{where}:mean={mean:.1f}")
            elif std <= 4:
                reasons.append(f"flat_blank_scene:{where}:mean={mean:.1f}")
    spec = scene.get("chart_spec") or {}
    if isinstance(spec, dict) and spec:
        series = spec.get("series") or []
        # index_gauge/price_change 單值有意義；bar 類單值會變大空框
        # （2026-12-23 日報 scene11/32 藍色空框根因）。
        if spec.get("chart_type") in ("bar_compare", "amount_compare") \
                and len(series) < 2:
            reasons.append(
                f"single_value_chart:{where}:type={spec.get('chart_type')}")
        labels = [str(r.get("label") or "").strip()
                  for r in series if isinstance(r, dict)]
        labels = [x for x in labels if x]
        if len(labels) >= 2 and len(set(labels)) == 1:
            reasons.append(f"duplicate_series_labels:{where}:{labels[0]}")
        # bars 類 overlay 單值同樣變藍色大空框（2026-12-23 日報
        # scene11/32 chart_emphasis_trio 根因）；index_gauge 等單值
        # 有意義的幕不套 bars overlay 時不判。
        bars_ov = [t for t in (scene.get("overlay_techniques") or [])
                   if t in _BARS_OVERLAY_TECHNIQUES]
        if bars_ov and len(series) < 2:
            reasons.append(
                f"single_value_bars_overlay:{where}:{bars_ov[0]}")
        # 單條目 checklist 大半空白（2026-12-23 scene17 形狀）。
        # presentation.py 已有單條目大字置中緩解，report 仍標記
        # 供逐幕證據對照，不代表成品必不合格。
        if spec.get("chart_type") == "checklist_card" \
                and len(series) < 2:
            reasons.append(f"checklist_sparse:{where}:items={len(series)}")
    frames = [str(x or "").strip()
              for x in (scene.get("storyboard_frames") or [])]
    frames = [x for x in frames if x]
    if len(frames) >= 2 and len(set(frames)) == 1:
        reasons.append(f"storyboard_duplicate_frames:{where}:{frames[0]}")
    return reasons


def scene_still_report(scenes) -> dict:
    """report 模式彙總（同 fact_consistency_report，不阻擋）。"""
    reasons: list[str] = []
    for i, scene in enumerate(scenes or []):
        reasons += check_scene_still(scene, where=f"scene[{i}]")
    return {"mode": "report", "blocking": False,
            "checked": len(scenes or []), "reasons": reasons}

def still_check_input_from_scene(scene, luminance=None) -> dict:
    """renderer scene dict -> check_scene_still 輸入（組裝前規格層）。

    實際形狀（2026-12-24 查核）：chart 幕 scene["chart_spec"]、
    bignum/降級幕 scene["presentation_spec"]、呈現選擇
    scene["presentation"]={chart_type,layout,combo}、overlay
    scene["overlay_techniques"]、旁白 scene["text"]。storyboard
    三框由 v2_overlay 以 rows 標籤->旁白分句->display 組字；
    rows 全空/全同標題且分句不足 2 個相異短語時，即 2026-12-23
    三框同題事故形狀，標記 frames=[title]*3 供 report flag。
    不修改原 scene/spec。
    """
    scene = scene or {}
    spec = scene.get("chart_spec") or scene.get("presentation_spec") or {}
    spec = dict(spec) if isinstance(spec, dict) else {}
    pres = scene.get("presentation") or {}
    if isinstance(pres, dict) and pres.get("chart_type"):
        # 呈現層選到的 chart_type 才是上屏形狀（如 checklist_card
        # 蓋在 bignum spec 上）；series 仍取 spec 原值。
        spec["chart_type"] = pres["chart_type"]
    out: dict = {}
    if spec:
        out["chart_spec"] = spec
    overlays = list(scene.get("overlay_techniques") or [])
    if overlays:
        out["overlay_techniques"] = overlays
    if luminance:
        out["luminance"] = luminance
    if any(t in _STORYBOARD_TECHNIQUES for t in overlays):
        title = str(spec.get("title_zh")
                    or scene.get("slide_title") or "").strip()
        rows = [r for r in (spec.get("series") or [])
                if isinstance(r, dict)]
        row_labels = [str(r.get("label") or "").strip() for r in rows]
        text = str(scene.get("text") or "")
        phrases = []
        for clause in re.split(r"[，。；、]", text):
            clause = clause.strip()
            while len(clause) > 12:
                cut = max(clause.rfind(k, 4, 13)
                          for k in "的了在用選是把被")
                if cut < 4:
                    cut = 10
                phrases.append(clause[:cut + 1])
                clause = clause[cut + 1:]
            if len(clause) >= 3:
                phrases.append(clause)
        distinct_phrases = {c[:12] for c in phrases if c != title}
        usable_labels = [x for x in row_labels if x and x != title]
        if not usable_labels and len(distinct_phrases) < 2:
            out["storyboard_frames"] = [title or "重點"] * 3
        else:
            frames: list[str] = []
            for i in range(3):
                cand = ""
                if i < len(row_labels) and row_labels[i] \
                        and row_labels[i] != title \
                        and row_labels[i][:12] not in frames:
                    cand = row_labels[i]
                if not cand:
                    cand = next((c for c in phrases
                                 if c[:12] not in frames
                                 and c != title), "")
                if not cand and i < len(rows):
                    cand = str(rows[i].get("display") or "")
                frames.append((cand[:12] or f"重點{i + 1}"))
            out["storyboard_frames"] = frames
    return out


def scene_still_report_for_scenes(scenes, luminance_by_index=None) -> dict:
    """整集組裝前靜幀預檢 report（blocking=False，永不擋渲染）。

    luminance_by_index: {scene_index: {mean,std}}，呼叫端對 photo
    素材縮圖計算；無像素資料的幕只判規格形狀，不臆測亮度。
    """
    reasons: list[str] = []
    flagged: list[int] = []
    per_scene: dict[str, list[str]] = {}
    luminance_by_index = luminance_by_index or {}
    for i, scene in enumerate(scenes or []):
        scene_reasons = check_scene_still(
            still_check_input_from_scene(
                scene, luminance=luminance_by_index.get(i)),
            where=f"scene[{i}]")
        if scene_reasons:
            flagged.append(i)
            per_scene[str(i)] = scene_reasons
            reasons += scene_reasons
    return {"mode": "report", "blocking": False,
            "checked": len(scenes or []), "flagged_scenes": flagged,
            "per_scene_reasons": per_scene, "reasons": reasons}


# ---- fact 產生端（第一階段第2步，2026-12-24） ----
# 優先序：劇本 explicit facts（04:30 查證輸出）> mdata 結構欄位 >
# planner SemanticNumber 衍生。缺欄位標 "unknown"，絕不編造；
# 衍生 fact 與 claim 同源，只能抓標籤/月份/符號內部矛盾，
# 不是獨立查證——explicit facts 進來後才有對照意義。

UNKNOWN = "unknown"

_MDATA_FACT_KEYS = {
    # mdata key: (entity, unit, kind)
    "fear_greed": ("恐懼貪婪指數", "", "index"),
    "fear_greed_index": ("恐懼貪婪指數", "", "index"),
    "btc_price_usd": ("比特幣", "美元", "price_usd"),
    "btc_change_24h_pct": ("比特幣", "%", "percent_change"),
    "eth_price_usd": ("以太幣", "美元", "price_usd"),
    "eth_change_24h_pct": ("以太幣", "%", "percent_change"),
}


def _parse_sign(raw) -> int:
    """sign 接受 -1/0/1、"+"/"-"/"0"（2026-12-25 cache facts
    實跑形狀為 "+"/"-" 字串，int("+") 使 FactReport 全幕 error、
    checked=0——explicit facts 供給等於沒對照）。"""
    if isinstance(raw, str):
        raw = raw.strip()
        if raw in ("+", "+1", "1"):
            return 1
        if raw in ("-", "-1"):
            return -1
        if raw in ("", "0"):
            return 0
    try:
        sign = int(raw or 0)
    except (TypeError, ValueError):
        return 0
    return sign if sign in (-1, 0, 1) else 0


def _norm_fact(raw) -> dict:
    f = _as_fact(raw)
    out = {"value": f.get("value"),
           "entity": str(f.get("entity") or UNKNOWN),
           "period": str(f.get("period") or UNKNOWN),
           "source": str(f.get("source") or UNKNOWN),
           "unit": str(f.get("unit") or ""),
           "sign": _parse_sign(f.get("sign")),
           "kind": str(f.get("kind") or ""),
           "published_period": str(f.get("published_period") or "")}
    if not out["sign"] and isinstance(out["value"], (int, float)) \
            and out["kind"] in ("percent_change", "percent_share") \
            and out["value"]:
        out["sign"] = 1 if out["value"] > 0 else -1
    return out


def facts_from_cache_script(cache) -> dict:
    """日報 cache script -> {facts, unknowns, origin}。

    cache 實際形狀（2026-12-24）：visual_slides/slide_news_details
    只有文字、無 mdata、無 facts 欄位——此時 facts=[]，每張 slide
    列入 unknowns 明標未結構化，不從文案正則撈數字冒充查證。
    04:30 寫稿開始輸出 facts 欄位後，本函式直接消費。
    """
    cache = cache or {}
    facts, origin = [], "none"
    explicit = cache.get("facts") or []
    if isinstance(explicit, list) and explicit:
        facts = [_norm_fact(f) for f in explicit if isinstance(f, dict)]
        origin = "explicit_facts"
    mdata = cache.get("mdata") or {}
    if isinstance(mdata, dict):
        for key, (entity, unit, kind) in _MDATA_FACT_KEYS.items():
            value = mdata.get(key)
            if isinstance(value, (int, float)):
                facts.append(_norm_fact({
                    "value": value, "entity": entity, "unit": unit,
                    "kind": kind,
                    "period": mdata.get("period") or UNKNOWN,
                    "source": mdata.get("source") or UNKNOWN}))
                origin = ("mdata" if origin in ("none", "mdata")
                          else origin + "+mdata")
    unknowns = []
    if not facts:
        for i, slide in enumerate(cache.get("visual_slides") or []):
            title = str((slide or {}).get("title") or f"slide[{i}]")
            unknowns.append(f"no_structured_fact:{title}")
    return {"facts": facts, "unknowns": unknowns, "origin": origin}


def fact_from_semantic_number(number, segment=None) -> dict:
    """planner SemanticNumber dict -> Fact（衍生，同源對照用）。"""
    n = number or {}
    segment = segment or {}
    entity = str(n.get("context_zh") or "").strip() or UNKNOWN
    # context 常是「貝萊德ETF流出」這類標籤；含已知實體時收斂主體
    for canonical in ENTITY_ALIASES:
        if canonical in entity:
            entity = canonical
            break
    return _norm_fact({
        "value": n.get("value"), "entity": entity,
        "period": n.get("period") or UNKNOWN,
        "source": segment.get("source_note") or UNKNOWN,
        "unit": n.get("unit") or "", "kind": n.get("kind") or ""})


def claims_from_chart_spec(spec, narration: str = "") -> list[dict]:
    claims = []
    for row in (spec or {}).get("series") or []:
        if not isinstance(row, dict) or row.get("value") is None:
            continue
        claims.append({"label": str(row.get("label") or ""),
                       "display": str(row.get("display") or ""),
                       "value": row.get("value"),
                       "narration": narration})
    return claims


def report_for_chart_spec(spec, numbers=None, segment=None,
                          narration: str = "") -> dict:
    """planner series 產出時跑 report（blocking=False，零阻擋）。

    配對：segment explicit facts 優先，否則 SemanticNumber 衍生；
    以數值相等配 claim，配不到的 claim 計入 unpaired 不硬湊。
    """
    segment = segment or {}
    explicit = segment.get("facts") or []
    if isinstance(explicit, list) and explicit:
        facts = [_norm_fact(f) for f in explicit if isinstance(f, dict)]
        origin = "explicit_facts"
    else:
        facts = [fact_from_semantic_number(n, segment)
                 for n in (numbers or [])]
        origin = "semantic_numbers" if facts else "none"
    pairs, unpaired = [], 0
    used = set()
    for claim in claims_from_chart_spec(spec, narration):
        match = None
        for i, fact in enumerate(facts):
            if i in used:
                continue
            fv, cv = fact.get("value"), claim.get("value")
            if isinstance(fv, (int, float)) and \
                    isinstance(cv, (int, float)) and \
                    abs(float(fv) - float(cv)) <= 1e-9:
                match = i
                break
        if match is None:
            unpaired += 1
        else:
            used.add(match)
            pairs.append((facts[match], claim))
    report = fact_consistency_report(pairs)
    report["origin"] = origin
    report["unpaired_claims"] = unpaired
    report["unknown_fields"] = sum(
        1 for fact in facts
        for key in ("entity", "period", "source")
        if fact.get(key) == UNKNOWN)
    return report
