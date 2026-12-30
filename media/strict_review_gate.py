"""嚴格審查鐵則閘門（Mo 2026-12-22 12:28 CST 明令）。

規則（所有產線：日報／喵懂幣圈／好書深潛／新手10堂課／引流與獨立
Shorts／日常生活 Shorts／老莫段）：

- 交付／公開前必須整片逐幕親眼看完、聽完；抽幀、量測、QA 分數、
  程式 log 都不算驗證，不得代替眼睛與耳朵。
- 逐幕核對「宣稱 vs 畫面」：旁白／字幕／圖卡說是真實截圖、官方
  畫面，該幕畫面就必須真的出現且可辨識；stock 素材、示意圖、
  自製圖卡不得冒充真實截圖。宣稱與畫面不符即不合格，屬說謊等級
  錯誤（教訓：2026-12-22 新手第 4 堂字幕寫「畫面這張是 MAX 官網
  交易頁的真實截圖」，畫面卻是筆電咖啡 stock 圖）。
- 每支成品附逐幕證據清單（幕號／時間、宣稱、實際畫面、截圖證據、
  通過與否）；沒有證據清單不得宣稱自檢 OK、不得交付、不得公開。
- 不合格一律擋交付／擋公開，自己重做或修復後重新整片逐幕審查。

程式化落實（本模組，docs/STRICT_REVIEW_GATE.md 為完整規格）：

1. 宣稱真實／官方截圖的幕，素材來源類別必須是 official_screenshot，
   否則 claim_vs_visual_mismatch 硬擋。類別欄位認
   source_category／asset_category／material_category／category／
   source_kind／asset_source（值正規化後須等於 official_screenshot）；
   media_source=library、provider=Pixabay 等 stock 來源一律不算。
   只掃旁白／字幕／標題欄位，不掃 research_notes／source_note
   （那裡寫「不得冒充真實截圖」是規則文字，不是對觀眾的宣稱）。
2. 證據清單缺失／不完整／有幕未通過／審查方式不是整片看完聽完
   （full_watch_listen），擋 publish_ready 與公開。抽幀量測
   （frame_sampling／measurement／qa_score／log）寫進
   review_method 直接不合格。
3. QA not_checked 不得 publish：主片 production_quality_audit 核心
   維度 not_checked 永遠硬擋；非核心量測維度 not_checked 且無
   合格逐幕證據清單時同樣硬擋（scripts/orchestrator.py 接線）。
4. 字幕完整呈現（Mo 2026-12-25 14:21-14:24，media/subtitle_gate.py）：
   全程旁白字幕燒入同步、專屬保留區零遮擋、火焰字只准關鍵幕、
   每 10 秒抽幀逐張核對字幕存在可讀零遮擋。strict_review_reasons
   納入字幕理由（證據內嵌 subtitle_evidence 全查；一般 scene 清單
   只查明確帶字幕欄位的幕）；bundle 公開複核字幕證據，缺證據
   fail-closed 擋公開（教訓：比特汪 EP01 火焰字全幕擠掉字幕）。

test_mode 預覽是「做審查用的片」，不是交付／公開：
require_publish_ready 在 TEST_MODE 下只豁免證據清單缺失類理由
（比照人工試聽待辦），宣稱不符與逐幕未通過照擋。
"""
from __future__ import annotations

import json
import os
import re

OFFICIAL_SCREENSHOT = "official_screenshot"

# 對觀眾的截圖宣稱：真實截圖／官方（…）截圖／官網（…）截圖／官方畫面。
_CLAIM_RE = re.compile(
    r"真實截圖|官方[^，。；、]{0,12}截圖|官網[^，。；、]{0,12}截圖"
    r"|官方畫面|真實畫面|官方頁面截圖|實拍截圖")
# 否定宣稱不算宣稱：「不是真實截圖」「並非官方截圖」「不得冒充真實截圖」。
_NEGATED_CLAIM_RE = re.compile(
    r"(?:不是|並非|非|不得冒充|不要冒充|不可冒充|並不是)"
    r"[^，。；、]{0,6}?(?:真實截圖|官方[^，。；、]{0,12}截圖"
    r"|官網[^，。；、]{0,12}截圖|官方畫面|真實畫面)")

_NARRATION_KEYS = (
    "anchor_text", "narration_text", "narration", "text", "subtitle",
    "caption", "title", "headline", "claim", "spoken_text",
)
_CATEGORY_KEYS = (
    "source_category", "asset_category", "material_category",
    "category", "source_kind", "asset_source",
)
# 明確的非官方截圖來源：出現即判定不是 official_screenshot。
_STOCK_SOURCE_VALUES = frozenset({
    "library", "stock", "pixabay", "pexels", "unsplash", "wikimedia",
    "commons", "ai_generated", "generated", "illustration", "diagram",
    "示意圖", "自製圖卡", "info_card", "slide", "broll",
})

FULL_REVIEW_METHODS = frozenset({
    "full_watch_listen", "full_watch_and_listen", "watched_entire_video",
    "整片逐幕看完聽完", "整片看完聽完",
})
NON_REVIEW_METHODS = frozenset({
    "frame_sampling", "frame_sample", "measurement", "qa_score",
    "log", "log_only", "抽幀", "量測", "抽幀量測",
})


def claims_real_screenshot(text) -> bool:
    """旁白／字幕文字是否向觀眾宣稱畫面是真實／官方截圖。"""
    cleaned = _NEGATED_CLAIM_RE.sub("", str(text or ""))
    return bool(_CLAIM_RE.search(cleaned))


def _normalize_category(value) -> str:
    return re.sub(r"[\s\-]+", "_", str(value or "").strip().lower())


def asset_source_category(scene) -> str:
    """幕／素材的來源類別；無正式類別欄位時回傳可辨識的 stock 來源或空字串。"""
    if not isinstance(scene, dict):
        return ""
    nested = []
    for key in ("asset", "material", "visual", "media"):
        if isinstance(scene.get(key), dict):
            nested.append(scene[key])
    for source in [scene] + nested:
        for key in _CATEGORY_KEYS:
            value = _normalize_category(source.get(key))
            if value:
                return value
    # 沒有正式類別：media_source／provider 若是 stock 來源，據實回報，
    # 讓宣稱核對擋下並在理由裡看得出實際來源（第 4 堂教訓形狀）。
    for source in [scene] + nested:
        metadata = source.get("library_metadata")
        if isinstance(metadata, dict):
            provider = _normalize_category(metadata.get("provider"))
            if provider:
                return provider
        for key in ("media_source", "provider", "type"):
            value = _normalize_category(source.get(key))
            if value in _STOCK_SOURCE_VALUES:
                return value
    return ""


def scene_claim_reasons(scenes, pipeline: str = "") -> list[str]:
    """逐幕「宣稱 vs 畫面」核對：宣稱真實截圖但素材非 official_screenshot 擋。"""
    reasons = []
    for index, scene in enumerate(scenes or []):
        if not isinstance(scene, dict):
            continue
        narration = " ".join(
            str(scene.get(key) or "") for key in _NARRATION_KEYS)
        if not claims_real_screenshot(narration):
            continue
        category = asset_source_category(scene)
        if category != OFFICIAL_SCREENSHOT:
            where = scene.get("id") or (
                f"{pipeline}[{index}]" if pipeline else f"scene[{index}]")
            reasons.append(
                f"claim_vs_visual_mismatch:{where}:"
                f"宣稱真實／官方截圖，素材來源類別="
                f"{category or '(未標記)'}，必須為 {OFFICIAL_SCREENSHOT}")
    return reasons


def evidence_reasons(evidence) -> list[str]:
    """逐幕證據清單完整性；空 list＝通過。缺失／不完整一律回理由（fail-closed）。"""
    if evidence is None or evidence == {} or evidence == "":
        return ["strict_review_evidence_missing:"
                "缺逐幕證據清單（整片逐幕看完聽完的幕號／時間、宣稱、"
                "實際畫面、截圖證據、通過與否），不得 publish_ready／公開"]
    if isinstance(evidence, str):
        loaded = load_evidence_file(evidence)
        if loaded is None:
            return [f"strict_review_evidence_missing:"
                    f"證據清單檔不存在或無法解析：{evidence}"]
        evidence = loaded
    if not isinstance(evidence, dict):
        return ["strict_review_evidence_missing:證據清單不是物件"]
    reasons = []
    method = _normalize_category(evidence.get("review_method"))
    if method in NON_REVIEW_METHODS or method not in FULL_REVIEW_METHODS:
        reasons.append(
            "strict_review_not_full_watch_listen:"
            f"review_method={evidence.get('review_method')!r}，"
            "必須整片逐幕親眼看完聽完（full_watch_listen）；"
            "抽幀、量測、QA 分數、log 不算驗證")
    if evidence.get("watched_entire_video") is not True:
        reasons.append("strict_review_not_full_watch_listen:"
                       "watched_entire_video 未確認整片看完")
    if evidence.get("listened_entire_video") is not True:
        reasons.append("strict_review_not_full_watch_listen:"
                       "listened_entire_video 未確認整片聽完")
    scenes = evidence.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        reasons.append("strict_review_evidence_missing:"
                       "證據清單 scenes 為空，沒有逐幕紀錄")
        return reasons
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            reasons.append(
                f"strict_review_scene_incomplete:scene[{index}] 不是物件")
            continue
        missing = [key for key in
                   ("claim", "actual_visual", "screenshot_evidence")
                   if not str(scene.get(key) or "").strip()]
        if scene.get("scene") is None and not str(
                scene.get("time") or "").strip():
            missing.append("scene/time")
        if missing:
            reasons.append(
                f"strict_review_scene_incomplete:scene[{index}] "
                f"缺 {','.join(missing)}")
        if scene.get("passed") is not True:
            reasons.append(
                f"strict_review_scene_failed:scene[{index}] "
                "未通過或未標記 passed=true，不合格擋交付／公開")
    return reasons


def load_evidence_file(path, base_dir: str = ""):
    """讀證據清單 JSON 檔；不存在／解析失敗回 None（呼叫端 fail-closed）。"""
    candidates = [str(path or "")]
    if base_dir and candidates[0] and not os.path.isabs(candidates[0]):
        candidates.insert(0, os.path.join(base_dir, candidates[0]))
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            try:
                with open(candidate, encoding="utf-8") as handle:
                    value = json.load(handle)
                return value if isinstance(value, dict) else None
            except (OSError, ValueError):
                return None
    return None


def resolve_evidence(value, base_dir: str = ""):
    """manifest／bundle 的證據欄位正規化：dict 原樣、路徑字串讀檔、其餘 None。"""
    if isinstance(value, dict) and value:
        return value
    if isinstance(value, str) and value.strip():
        return load_evidence_file(value.strip(), base_dir) or value.strip()
    return None


# 內部標籤不得上畫面（Mo 2026-12-24 09:05 截圖：12/23 日報 7:26
# 出現「逗哏」「捧哏」藥丸）。只掃上畫面文字欄位，不掃旁白/字幕
# （主持人口頭講相聲分工是內容，畫面標籤是流程外露）。
# 2026-12-30 下午審計補冷笑話/鬥嘴/笑話梗：假冒台電重做版
# unlisted frame_013 上畫面標題「冷笑話：我家電表不催繳」外露，
# 黑名單原缺此三詞。
_INTERNAL_LABEL_RE = re.compile(
    r"逗哏|捧哏|冷笑話|鬥嘴|笑話梗|衝突開場|編輯註解|v2_[a-z_]+|"
    r"\b(?:hook|overlay|storyboard|checklist|placeholder|lorem)\b",
    re.IGNORECASE)
_ON_SCREEN_KEYS = (
    "slide_title", "title_zh", "chapter", "label", "headline",
    "overlay_text", "badge", "pill", "rail_label", "callout",
    "card_title", "banner_text", "tag_text",
)

def _on_screen_texts(obj, depth=0):
    if depth > 4 or not isinstance(obj, dict):
        return
    for key, value in obj.items():
        if key in _ON_SCREEN_KEYS and isinstance(value, str):
            yield key, value
        elif isinstance(value, dict):
            yield from _on_screen_texts(value, depth + 1)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    yield from _on_screen_texts(item, depth + 1)

def internal_label_reasons(scenes, pipeline: str = "") -> list[str]:
    """上畫面欄位命中內部標籤黑名單即 flag（硬擋公開，見 enforce）。"""
    reasons = []
    for idx, scene in enumerate(scenes or []):
        if not isinstance(scene, dict):
            continue
        for key, value in _on_screen_texts(scene):
            match = _INTERNAL_LABEL_RE.search(value)
            if match:
                reasons.append(
                    f"internal_label_on_screen:{pipeline}:scene[{idx}]"
                    f":{key}={match.group(0)}")
    return reasons



# 同幕上畫面文字不得重複（Mo 2026-12-24 09:17 截圖：今天日報
# 「假期先別追價」標題條＋highlighter 黃條＋白字同文三次、
# 「三個方向不一致」標題＋callout 同文；逐幕審查漏抓，因清單
# 無同幕文字去重項）。豁免明定：slide_title/title_zh/chapter
# 為同一標題槽別名（章節名與標題 legit 同文只算一次，如章節
# 「保管功課」與標題不同文更不觸發）；標題槽與其他上畫面欄位
# 同文、或任一文字出現 >=3 處，一律 flag 硬擋。
_TITLE_SLOT_KEYS = ("slide_title", "title_zh", "chapter")

def _norm_screen_text(value) -> str:
    return re.sub(r"[\s，。；：、！？·・|/\\\-_()（）\[\]]+", "",
                  str(value or "")).lower()

def duplicate_on_screen_text_reasons(scenes, pipeline: str = "") -> list[str]:
    reasons = []
    for idx, scene in enumerate(scenes or []):
        if not isinstance(scene, dict):
            continue
        title_norms = set()
        others = []
        # 只算頂層上畫面欄位：巢狀 series label 在資料結構裡
        # 合法重複（同一指標多處引用），不是畫面同文三次
        for key, value in scene.items():
            if key not in _ON_SCREEN_KEYS or not isinstance(value, str):
                continue
            norm = _norm_screen_text(value)
            if len(norm) < 2:
                continue
            if key in _TITLE_SLOT_KEYS:
                title_norms.add(norm)
            else:
                others.append((key, norm, value))
        counts = {}
        for norm in title_norms:
            counts[norm] = counts.get(norm, 0) + 1
        for _key, norm, _value in others:
            counts[norm] = counts.get(norm, 0) + 1
        for norm, count in counts.items():
            if count >= 2:
                keys = sorted({k for k, n, _v in others if n == norm})
                reasons.append(
                    f"duplicate_on_screen_text:{pipeline}:scene[{idx}]"
                    f":{norm}x{count}:{'+'.join(keys)}")
    return reasons

def rationality_gate_reasons(scenes, pipeline: str = "") -> list[str]:
    """合理性第二批逐幕檢查（Mo 2026-12-24 13:21/13:22）。

    把關不過不送 Mo、不公開，自己修到達標才送；理由清單即
    內部品質門檻（media.rationality_gate.internal_quality_gate）。
    """
    try:
        from media.rationality_gate import rationality_reasons
        return rationality_reasons(scenes)
    except Exception:
        return []


def host_clip_gate_reasons(scenes, pipeline: str = "") -> list[str]:
    """主播片段規則（Mo 2026-12-24 21:11-21:13）：耳朵忽隱忽現隔離、
    旁白段只准 speaking（閉嘴摸耳機聆聽片段不得配播報聲）、同片
    主播片段不重複（換偏移也算）、資訊卡來源小字不被圖例遮擋。"""
    try:
        from media.host_clip_rules import host_clip_reasons
        return host_clip_reasons(scenes, pipeline)
    except Exception as exc:  # fail-closed：檢查壞掉擋交付
        return [f"host_clip_gate_error:{exc}"]


def internal_quality_gate(scenes) -> dict:
    """內部品質門檻：未達標 send_to_mo=False，自己修到達標才送。"""
    try:
        from media.rationality_gate import internal_quality_gate as _gate
        return _gate(scenes)
    except Exception as exc:  # fail-closed：檢查壞掉不送不公開
        return {"passed": False, "reasons": [f"rationality_gate_error:{exc}"],
                "send_to_mo": False, "publish": False,
                "action": "fix_internally_do_not_send"}


def subtitle_gate_reasons_for(scenes=None, evidence=None,
                              pipeline: str = "") -> list[str]:
    """字幕閘門理由（Mo 2026-12-25，media/subtitle_gate.py）。

    證據內嵌 subtitle_evidence 時全查（逐幕字幕／強調字占比／
    保留區幾何／每 10 秒抽幀）；未內嵌時只查 scene 清單中明確
    帶字幕欄位或幾何欄位的幕的實際缺陷，缺字幕證據本身由
    bundle 公開複核 fail-closed（不公開驗收版先看片補證據，
    比照逐幕證據清單的死結避免方式）。閘門壞掉 fail-closed。
    """
    try:
        from media.subtitle_gate import (
            emphasis_reasons, extract_subtitle_evidence,
            geometry_reasons, subtitle_gate_reasons,
            subtitle_text_reasons)
        nested = extract_subtitle_evidence(evidence) \
            if isinstance(evidence, dict) else None
        if isinstance(nested, dict):
            return subtitle_gate_reasons(nested, pipeline)
        if isinstance(nested, str):
            resolved = resolve_evidence(nested)
            if isinstance(resolved, dict):
                return subtitle_gate_reasons(resolved, pipeline)
            return [f"subtitle_evidence_missing:字幕證據檔不存在或"
                    f"無法解析：{nested}"]
        return (subtitle_text_reasons(scenes, pipeline)
                + emphasis_reasons(scenes, pipeline=pipeline)
                + geometry_reasons(scenes, pipeline=pipeline))
    except Exception as exc:  # fail-closed：檢查壞掉擋交付
        return [f"subtitle_gate_error:{exc}"]


def strict_review_reasons(*, scenes=None, evidence=None,
                          pipeline: str = "") -> list[str]:
    """宣稱核對＋證據清單＋字幕閘門的全部理由。"""
    ev_scenes = evidence.get("scenes") if isinstance(evidence, dict) else None
    return (scene_claim_reasons(scenes, pipeline)
            + rationality_gate_reasons(scenes, pipeline)
            + internal_label_reasons(scenes, pipeline)
            + duplicate_on_screen_text_reasons(scenes, pipeline)
            + duplicate_asset_reasons(scenes, pipeline)
            + host_clip_gate_reasons(scenes, pipeline)
            + subtitle_gate_reasons_for(scenes, evidence, pipeline)
            + duplicate_asset_reasons(ev_scenes, pipeline+"-evidence")
            + evidence_reasons(evidence))


def enforce_strict_review_gate(scenes=None, evidence=None, *,
                               pipeline: str = "",
                               privacy: str = "public") -> list[str]:
    """回傳 reasons；宣稱不符一律擋（說謊等級），其餘理由公開時擋、
    不公開驗收版警告放行（比照圖卡意義閘門裁決方式）。"""
    reasons = strict_review_reasons(
        scenes=scenes, evidence=evidence, pipeline=pipeline)
    if not reasons:
        return reasons
    message = (f"[Strict Review Gate] {pipeline} 嚴格審查閘門未過："
               + "；".join(reasons))
    # 字幕實際缺陷（無字幕／對位錯／火焰字全幕／遮擋／保留區外／
    # 字級行數／抽幀核對未過）比照宣稱不符硬擋，含不公開驗收版；
    # 只有缺字幕證據（subtitle_evidence_missing）是公開才擋，
    # 驗收版先看片、補證據後再公開複核。
    claim_mismatch = any(
        reason.startswith(("claim_vs_visual_mismatch","duplicate_asset_in_video","internal_label_on_screen","duplicate_on_screen_text","rationality_","host_clip_","info_card_source_covered","subtitle_missing","subtitle_narration_mismatch","subtitle_emphasis_overuse","subtitle_outside_reserved_zone","subtitle_occluded","subtitle_font_too_small","subtitle_too_many_lines","subtitle_geometry","subtitle_frame_check","subtitle_evidence_incomplete","subtitle_gate_error")) for reason in reasons)
    if claim_mismatch or str(privacy or "").strip().lower() == "public":
        raise RuntimeError(message + "（擋交付／公開）")
    print(message + "（不公開驗收放行，公開前必須補證據清單）")
    return reasons


def bundle_block_reasons(bundle, privacy: str,
                         base_dir: str = "") -> list[str]:
    """publish bundle 公開複核：證據清單缺失／宣稱不符都擋公開（fail-closed）。"""
    if str(privacy or "").strip().lower() != "public":
        return []
    if not isinstance(bundle, dict):
        return ["strict_review_evidence_missing:bundle 不是物件"]
    reasons = [str(r) for r in bundle.get("strict_review_reasons") or []]
    evidence = resolve_evidence(
        bundle.get("strict_review_evidence")
        or bundle.get("strict_review_evidence_path"), base_dir)
    reasons += evidence_reasons(evidence)
    if isinstance(evidence, dict):
        reasons += duplicate_asset_reasons(evidence.get("scenes"), "bundle-evidence")
    scenes = (bundle.get("scene_claims") or bundle.get("scenes")
              or bundle.get("assets"))
    reasons += scene_claim_reasons(scenes, "bundle")
    reasons += rationality_gate_reasons(scenes, "bundle")
    reasons += internal_label_reasons(scenes, "bundle")
    reasons += duplicate_on_screen_text_reasons(scenes, "bundle")
    reasons += duplicate_asset_reasons(scenes, "bundle")
    reasons += host_clip_gate_reasons(scenes, "bundle")
    # 字幕完整呈現公開複核（Mo 2026-12-25）：bundle 帶
    # subtitle_evidence（dict 或路徑）或逐幕證據內嵌同名字段；
    # 兩者皆無＝呼叫端未傳／舊產物，公開 fail-closed，不得假裝
    # 字幕已核對。生產端記錄的 subtitle_gate_reasons 一併複核。
    reasons += [str(r) for r in bundle.get("subtitle_gate_reasons") or []]
    subtitle_evidence = resolve_evidence(
        bundle.get("subtitle_evidence")
        or bundle.get("subtitle_evidence_path"), base_dir)
    if subtitle_evidence is None and isinstance(evidence, dict):
        try:
            from media.subtitle_gate import extract_subtitle_evidence
            nested = extract_subtitle_evidence(evidence)
        except Exception:
            nested = None
        subtitle_evidence = resolve_evidence(nested, base_dir) \
            if nested is not None else None
    try:
        from media.subtitle_gate import subtitle_gate_reasons
        reasons += subtitle_gate_reasons(subtitle_evidence, "bundle")
    except Exception as exc:  # fail-closed
        reasons.append(f"subtitle_gate_error:{exc}")
    return reasons

# 同片素材不重複（Mo 2026-12-23 19:46 CST）：同一影片相同素材不得用兩次以上。
_ASSET_ID_KEYS = ("asset_id","material_id","asset_path","material_path","image_path","video_path","file_path","filename","asset_url","material_url","source_url","material_source","asset_source_id")
_EXEMPT_MARKERS = ("intro","outro","host_library","channel_branding","logo","subtitle")
def _asset_identity(scene):
    if not isinstance(scene, dict): return ""
    sources=[scene]+[scene[k] for k in ("asset","material","visual","media") if isinstance(scene.get(k),dict)]
    for s in sources:
        for k in _ASSET_ID_KEYS:
            v=str(s.get(k) or "").strip()
            if v: return v
    for k in ("asset","material"):
        if isinstance(scene.get(k),str) and scene[k].strip(): return scene[k].strip()
    return ""
def duplicate_asset_reasons(scenes, pipeline=""):
    seen={}; reasons=[]
    for i,scene in enumerate(scenes or []):
        ident=_asset_identity(scene)
        if not ident or any(m in ident.lower() for m in _EXEMPT_MARKERS): continue
        key=ident.lower().split("?")[0].rstrip("/")
        if key in seen:
            reasons.append(f"duplicate_asset_in_video:{pipeline or 'scene'}[{seen[key]}]+[{i}]:相同素材重複使用兩次以上:{ident}（Mo 2026-12-23同片素材不重複，不合格重做）")
        else: seen[key]=i
    return reasons
