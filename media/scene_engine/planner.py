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
"""
from __future__ import annotations

from . import presentation as _presentation
from .library import Library
from .numbers import (
    ASSET_ZH, KIND_AMOUNT_USD, KIND_COUNT, KIND_DATE_PRICE, KIND_INDEX,
    KIND_PERCENT_CHANGE, KIND_PRICE_USD, KIND_VOTE, SemanticNumber,
    extract_numbers,
)

REAL_SCENE_TYPES = ("video", "photo")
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
        elif n.kind == KIND_AMOUNT_USD:
            groups.setdefault("amount", []).append(n)
        elif n.kind == KIND_VOTE:
            groups.setdefault("vote", []).append(n)
        elif n.kind == KIND_COUNT:
            groups.setdefault(f"count:{n.unit}", []).append(n)
    return {k: v for k, v in groups.items() if len(v) >= 2}


def _chart_spec(numbers: list[SemanticNumber], segment: dict) -> dict | None:
    """由語意數字組 chart_spec；組不出來回 None（降級，不編數字）。"""
    source_note = audience_source_note(segment)
    index_nums = [n for n in numbers if n.kind == KIND_INDEX]
    if index_nums:
        n = index_nums[0]
        return {"chart_type": "index_gauge",
                "title_zh": n.context_zh or "指數",
                "series": [{"label": n.context_zh or "指數", "value": n.value,
                            "display": n.label_zh, "highlight": True}],
                "source_note": source_note}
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
            label = ASSET_ZH.get(price.asset, price.asset or "價格")
            series.append({"label": label, "value": price.value,
                           "display": price.label_zh, "pct": pct.value,
                           "pct_display": pct.label_zh,
                           "highlight": i == 0})
        period = _PERIOD_ZH.get(paired[0][1].period or "", "")
        return {"chart_type": "price_change",
                "title_zh": f"{period}價格與漲跌".strip(),
                "series": series, "source_note": source_note}
    if "percent" in groups:
        series = [{"label": ASSET_ZH.get(n.asset, n.asset or "漲跌幅"),
                   "value": n.value, "display": n.label_zh,
                   "highlight": i == 0}
                  for i, n in enumerate(groups["percent"][:3])]
        period = _PERIOD_ZH.get(groups["percent"][0].period or "", "")
        return {"chart_type": "bar_compare",
                "title_zh": f"{period}漲跌幅比較".strip(),
                "series": series, "source_note": source_note}
    if "amount" in groups:
        series = [{"label": (n.context_zh or n.subject
                             or ("淨流入" if "流入" in segment.get("text", "")
                                 else "淨流出" if "流出" in segment.get("text", "")
                                 else ASSET_ZH.get(n.asset, n.asset or "金額"))),
                   "value": n.value, "display": n.label_zh,
                   "highlight": i == 0}
                  for i, n in enumerate(groups["amount"][:3])]
        return {"chart_type": "amount_compare", "title_zh": "金額對比",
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
            series = [{"label": ASSET_ZH.get(n.asset, n.asset or "數量"),
                       "value": n.value, "display": n.label_zh,
                       "highlight": i == 0}
                      for i, n in enumerate(group[:3])]
            return {"chart_type": "bar_compare", "title_zh": "數量比較",
                    "series": series, "source_note": source_note}
    if len(prices) >= 2:
        series = [{"label": ASSET_ZH.get(n.asset, n.asset or "價格"),
                   "value": n.value, "display": n.label_zh,
                   "highlight": i == 0}
                  for i, n in enumerate(prices[:3])]
        return {"chart_type": "price_change", "title_zh": "價格比較",
                "series": series, "source_note": source_note}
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
    return False


def _bignum_spec(n: SemanticNumber, segment: dict) -> dict:
    asset_zh = ASSET_ZH.get(n.asset, "") if n.asset else ""
    if n.kind == KIND_INDEX and n.context_zh:
        title = n.context_zh
    else:
        title = f"{asset_zh} {_KIND_ZH.get(n.kind, '')}".strip() or "關鍵數字"
    sub_parts = []
    if n.period and n.period in _PERIOD_ZH:
        sub_parts.append(_PERIOD_ZH[n.period])
    if n.kind == KIND_PERCENT_CHANGE and n.subject == "volume":
        sub_parts.append("成交量變化")
    return {"title_zh": title, "display": n.label_zh, "value": n.value,
            "sub_zh": "・".join(sub_parts),
            "number": n.to_dict(),
            "source_note": audience_source_note(segment)}


def _estimate_duration(segment: dict) -> float:
    duration = segment.get("duration_sec")
    if duration:
        return float(duration)
    return max(2.0, len(str(segment.get("text") or "")) / 4.0)


def plan_episode(segments: list[dict], library: Library | None, *,
                 min_real_ratio: float = 0.6,
                 max_reuse: int = 1,
                 presentation_history: list[dict] | None = None,
                 asset_history: list[dict] | None = None) -> dict:
    """回傳 {scenes, stats, violations}。scenes 為幕計畫 list[dict]。"""
    segments = list(segments or [])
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
    for age, entry in enumerate(reversed((asset_history or [])[-3:])):
        weight = (3.0, 2.0, 1.0)[age]
        for aid in entry.get("asset_ids") or []:
            recent_penalty[aid] = recent_penalty.get(aid, 0.0) + weight

    def rank_matches(matches):
        """依相關分數扣跨集重用懲罰排序（決定性，同輸入同輸出）。"""
        return sorted(
            matches,
            key=lambda m: (-(m.score - 3.0 * recent_penalty.get(m.item.id, 0.0)),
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
                   *, allow_weak: bool = False):
        if library is None or len(library) == 0:
            return None
        exclude = {aid for aid, count in usage.items() if count >= max_reuse}
        if prev_asset_id:
            exclude.add(prev_asset_id)
        matches = library.match(_match_text(text), exclude_ids=exclude,
                                limit=12,
                                min_score=3 if allow_weak else 6)
        if not matches:
            return None
        matches = rank_matches(matches)
        # 實體命中優先；否則分數接近時偏好影片（動態素材為主體）
        entity = [m for m in matches if m.has_entity_hit]
        if entity:
            return entity[0]
        best = matches[0]
        videos = [m for m in matches if m.item.type == "video"]
        if videos and videos[0].score >= best.score - 2:
            return videos[0]
        return best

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
            "_numbers_obj": numbers, "_segment": segment,
            "_chart_density": 0,
        }
        spec = _chart_spec(numbers, segment)
        groups = _comparable_groups(numbers)
        density = max([len(g) for g in groups.values()], default=0)
        if any(n.kind == KIND_INDEX for n in numbers):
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
                density >= 3 or not match or match.score < 6
                or spec["chart_type"] == "index_gauge"):
            # 數據幕優先真實素材＋數字 overlay（Mo：真實素材為主體，
            # 圖表只在數據真的密集/配不到素材/指數儀表時上）。同一素材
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
            weak = pick_match(text, prev_asset_id, allow_weak=True)
            if not weak:
                topic_text = slide_texts.get(segment.get("slide"), "")
                if topic_text and topic_text != text:
                    weak = pick_match(topic_text, prev_asset_id,
                                      allow_weak=True)
            if weak:
                assign_material(
                    scene, weak,
                    f"downgrade_weak_match:{','.join(weak.reasons)}")
            else:
                primary = max(numbers, key=lambda n: n.confidence)
                scene["scene_type"] = "bignum"
                scene["bignum_spec"] = _bignum_spec(primary, segment)
                scene["reason"] = "no_material_match:downgrade_bignum"
        else:
            weak = pick_match(text, prev_asset_id, allow_weak=True)
            if not weak:
                topic_text = slide_texts.get(segment.get("slide"), "")
                if topic_text and topic_text != text:
                    weak = pick_match(topic_text, prev_asset_id,
                                      allow_weak=True)
                    if weak:
                        assign_material(
                            scene, weak,
                            f"topic_inherit:{','.join(weak.reasons)}")
                        scenes.append(scene)
                        continue
            if weak:
                assign_material(scene, weak,
                                f"downgrade_weak_match:{','.join(weak.reasons)}")
            else:
                scene["scene_type"] = "photo"
                scene["needs_material"] = True
                scene["reason"] = "no_material_match:downgrade_photo_needs_material"
        scenes.append(scene)

    violations: list[str] = []

    def is_real(scene: dict) -> bool:
        return scene["scene_type"] in REAL_SCENE_TYPES and bool(scene["asset_id"])

    def real_ratio() -> float:
        total = sum(s["duration_sec"] for s in scenes)
        if total <= 0:
            return 0.0
        return sum(s["duration_sec"] for s in scenes if is_real(s)) / total

    def convert_to_material(scene: dict, why: str, allow_weak: bool = False) -> bool:
        """把圖表／bignum 幕改回素材幕（尊重不連續重用與重用上限）。"""
        idx = scene["index"]
        neighbors = {scenes[j]["asset_id"] for j in (idx - 1, idx + 1)
                     if 0 <= j < len(scenes) and scenes[j]["asset_id"]}
        if library is None or len(library) == 0:
            return False
        exclude = {aid for aid, c in usage.items() if c >= max_reuse} | neighbors
        matches = library.match(_match_text(scene["text"]),
                                exclude_ids=exclude, limit=12,
                                min_score=3 if allow_weak else 6)
        if not matches:
            topic = slide_texts.get(scene["_segment"].get("slide"), "")
            if topic:
                matches = library.match(_match_text(topic),
                                        exclude_ids=exclude, limit=12,
                                        min_score=6)
        if not matches:
            return False
        best = rank_matches(matches)[0]
        release_material(scene)
        assign_material(scene, best,
                        f"{why}:converted_to_material:{','.join(best.reasons)}")
        return True

    def convert_to_bignum_or_photo(scene: dict, why: str) -> None:
        release_material(scene)
        scene["chart_spec"] = None
        numbers = scene["_numbers_obj"]
        if numbers:
            primary = max(numbers, key=lambda n: n.confidence)
            scene["scene_type"] = "bignum"
            scene["bignum_spec"] = _bignum_spec(primary, scene["_segment"])
        else:
            scene["scene_type"] = "photo"
            scene["needs_material"] = True
        scene["reason"] = f"{why}:{scene['reason']}"

    # ---- 約束 1：第一幕必須真實素材 ----
    if scenes and not is_real(scenes[0]):
        if not convert_to_material(scenes[0], "first_scene_must_be_real", allow_weak=True):
            violations.append("first_scene_not_real:no_matching_material")

    # ---- 約束 2：圖表不連續（保留數據較密集者） ----
    for i in range(1, len(scenes)):
        if scenes[i]["scene_type"] in ("chart", "bignum") and scenes[i - 1]["scene_type"] in ("chart", "bignum"):
            victim = (scenes[i] if scenes[i]["_chart_density"]
                      <= scenes[i - 1]["_chart_density"] else scenes[i - 1])
            if not convert_to_material(victim, "no_consecutive_charts", allow_weak=True):
                convert_to_bignum_or_photo(victim, "no_consecutive_charts")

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

    # ---- 呈現輪替（Mo 2026-12-14 19:52）：圖表/bignum 幕依數據性質
    # 選呈現、避開近 14 集與同集已用組合；真實素材幕不套圖表呈現。
    used_combos: list[str] = []
    for scene in scenes:
        scene["presentation"] = None
        spec = None
        if scene["scene_type"] == "chart" and scene.get("chart_spec"):
            spec = scene["chart_spec"]
        elif scene["scene_type"] == "bignum" and scene.get("bignum_spec"):
            b = scene["bignum_spec"]
            if b.get("value") is not None:
                spec = {"chart_type": "bignum", "title_zh": b.get("title_zh"),
                        "series": [{"label": b.get("title_zh") or "關鍵數字",
                                    "value": b.get("value"),
                                    "display": b.get("display"),
                                    "highlight": True}],
                        "source_note": b.get("source_note")}
        if spec:
            pres = _presentation.choose_presentation(
                spec, presentation_history or [], used_combos)
            scene["presentation"] = pres
            scene["presentation_spec"] = spec
            used_combos.append(pres["combo"])
            scene["reason"] = (scene.get("reason") or "") + \
                f";presentation:{pres['combo']}"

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
        "duplicate_asset_ids": duplicates,
        "presentation_combos": used_combos,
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
                asset_history: list[dict] | None = None) -> list[dict]:
    """幕計畫 list[dict]（需要 stats/violations 時用 plan_episode）。"""
    return plan_episode(segments, library, min_real_ratio=min_real_ratio,
                        max_reuse=max_reuse,
                        presentation_history=presentation_history,
                        asset_history=asset_history)["scenes"]
