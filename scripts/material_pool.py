"""長片段素材池＋短切組裝閘門（Mo 2027-01-01 16:18 比特汪線試行雜談模式）。

背景：鑽石試作 gvOmW1REFo0 誠實自評 84/100，未達 95。扣分主因是
切換密度約 10 秒/幕（參考頻道腦洞大開約 2.2 秒一換）、17 幕短片段
循環、約 8 幕素材語意弱（湖景/瀑布/超市與旁白無關）。Mo 決定比特汪
線試行雜談模式，第一步先升級素材池，讓雜談模式能過 95 分。

本模組把三件事程式化（Hub §23）：
1. 長片段素材池帳本：入池片段須 >=12 秒、帶語意標籤（semantic_tags）、
   主體（subjects）、情緒、鏡頭類型、授權與來源；帳本記錄使用次數與
   最近使用日，14 天冷卻、挑選時標籤對位計分（pick_assets）。
2. 每幕 2-3 短切組裝：plan_subcuts 從一支長片段切出 2-3 個不重疊、
   有間隔的短窗（每切 2.5-4.5 秒），同一幕畫面真的在換，不是同一
   短片段循環貼上。
3. 組裝閘門 material_pool_reasons（fail-closed）：切換密度（平均每切
   <=4 秒、單切 <=6 秒）、素材幕 2-3 切、同一素材視窗永不重複、
   同一素材全片最多出現 2 幕且須不同視窗、每切語意標籤須與該幕
   旁白標籤交集（或寫明對位理由）、動態幕占比 >=70%、入池片段
   >=12 秒（靜態證據幕豁免須寫理由）。

證據 schema（material_pool_evidence）：
{
  "line": "bitdog",
  "scenes": [
    {"scene": 1, "kind": "material",  # material|host|evidence|static
     "duration_s": 9.0,
     "narration_tags": ["鑽石", "戒指"],
     "cuts": [
       {"asset_id": "pool-001", "asset_duration_s": 20.0,
        "start_s": 0.0, "duration_s": 3.0, "dynamic": true,
        "tags": ["鑽石", "戒指"], "match_reason": "旁白講戒指回收價"},
       ... 2-3 切
     ]},
    {"scene": 2, "kind": "host", "duration_s": 8.0, "cuts": [...]},
    {"scene": 3, "kind": "evidence", "duration_s": 10.0,
     "exempt_reason": "官方截圖證據幕，靜態呈現",
     "cuts": [{"asset_id": "shot-1", "duration_s": 10.0,
               "dynamic": false, "tags": ["截圖"], ...}]}
  ]
}
kind=host/evidence/static 的幕不受 2-3 切與單切上限約束，但須寫
exempt_reason（host 幕可省略，理由即主持播報）；material 幕一律受約束。
閘門不取代逐幕親眼審查：標籤交集只是最低門檻，畫面是否真的對位
仍須逐幕證據清單親眼核對（嚴格審查鐵則不變）。
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

MIN_POOL_DURATION_S = 12.0
CUTS_PER_SCENE = (2, 3)
CUT_DURATION_S = (2.5, 4.5)
MAX_SINGLE_CUT_S = 6.0
MAX_AVG_CUT_INTERVAL_S = 4.0
MAX_ASSET_SCENES = 2
COOLDOWN_DAYS = 14
MIN_DYNAMIC_RATIO = 0.70
EXEMPT_KINDS = {"host", "evidence", "static"}


# ---------- 素材池帳本 ----------
def pool_entry_reasons(entry):
    """單一入池片段的入池檢查；回傳不合格理由清單（空=合格）。"""
    reasons = []
    if not isinstance(entry, dict):
        return ["素材池條目不是物件"]
    if not str(entry.get("id") or "").strip():
        reasons.append("素材池條目缺 id")
    dur = entry.get("duration_s")
    if not isinstance(dur, (int, float)) or dur < MIN_POOL_DURATION_S:
        reasons.append(
            f"素材 {entry.get('id')} 長度 {dur} 秒 < {MIN_POOL_DURATION_S} 秒，"
            "長片段池只收 >=12 秒（短片段循環是鑽石試作扣分主因）")
    tags = entry.get("semantic_tags") or []
    if len([t for t in tags if str(t).strip()]) < 2:
        reasons.append(f"素材 {entry.get('id')} 語意標籤少於 2 個，無法對位挑選")
    if not str(entry.get("source") or "").strip():
        reasons.append(f"素材 {entry.get('id')} 缺來源（source）")
    if not str(entry.get("license") or "").strip():
        reasons.append(f"素材 {entry.get('id')} 缺授權（license），未授權素材不得入池")
    if entry.get("dynamic") is not True:
        reasons.append(f"素材 {entry.get('id')} 不是動態影片，靜態圖不入長片段池")
    return reasons


def load_ledger(path):
    p = Path(path)
    if not p.exists():
        return {"version": 1, "entries": []}
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        raise ValueError(f"素材池帳本格式錯誤：{path}")
    return data


def save_ledger(path, ledger):
    Path(path).write_text(
        json.dumps(ledger, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")


def add_entry(ledger, entry):
    reasons = pool_entry_reasons(entry)
    if reasons:
        raise ValueError("；".join(reasons))
    if any(e.get("id") == entry["id"] for e in ledger["entries"]):
        raise ValueError(f"素材 id 重複：{entry['id']}")
    e = dict(entry)
    e.setdefault("use_count", 0)
    e.setdefault("last_used", None)
    ledger["entries"].append(e)
    return e


def pick_assets(ledger, narration_tags, *, today=None, exclude_ids=(),
                limit=5):
    """依語意標籤交集計分挑素材；14 天冷卻內與 exclude 的不挑。

    回傳 [(score, entry), ...] 由高到低；score=標籤交集數。
    無交集者不回傳（語意不對位寧可缺素材先補池，不拿弱相關湊幕）。
    """
    today = today or date.today()
    want = {str(t).strip() for t in narration_tags if str(t).strip()}
    scored = []
    for e in ledger.get("entries", []):
        if e.get("id") in set(exclude_ids):
            continue
        if pool_entry_reasons(e):
            continue
        last = e.get("last_used")
        if last:
            try:
                if (today - date.fromisoformat(str(last))).days < COOLDOWN_DAYS:
                    continue
            except ValueError:
                continue
        score = len(want & {str(t).strip() for t in e.get("semantic_tags", [])})
        if score:
            scored.append((score, e))
    scored.sort(key=lambda x: (-x[0], x[1].get("use_count", 0),
                               str(x[1].get("id"))))
    return scored[:limit]


def record_use(ledger, asset_ids, *, today=None):
    """組裝完成後回寫帳本：use_count+1、last_used=今天。無回寫擋交付。"""
    today = (today or date.today()).isoformat()
    by_id = {e.get("id"): e for e in ledger.get("entries", [])}
    missing = [a for a in asset_ids if a not in by_id]
    if missing:
        raise ValueError(f"帳本無此素材，無法回寫：{missing}")
    for a in dict.fromkeys(asset_ids):
        by_id[a]["use_count"] = by_id[a].get("use_count", 0) + 1
        by_id[a]["last_used"] = today
    return ledger


# ---------- 每幕 2-3 短切 ----------
def plan_subcuts(scene_duration_s, asset_duration_s, *, cuts=None):
    """從一支長片段規劃一幕的短切視窗。

    幕長 <=4.5 秒 1 切；<=9 秒 2 切；其餘 3 切（或指定 cuts 2-3）。
    視窗不重疊、間隔 >=1 秒、都在素材長度內；素材不夠長直接報錯，
    不准循環同一視窗湊切數。
    """
    if asset_duration_s < MIN_POOL_DURATION_S:
        raise ValueError(
            f"素材 {asset_duration_s} 秒 < {MIN_POOL_DURATION_S} 秒，不得短切組裝")
    if cuts is None:
        cuts = 1 if scene_duration_s <= 4.5 else (2 if scene_duration_s <= 8 else 3)
    if cuts not in (1, 2, 3):
        raise ValueError("每幕短切數須為 1-3（素材幕 2-3）")
    each = scene_duration_s / cuts
    if each > CUT_DURATION_S[1] and cuts < 3:
        raise ValueError("單切超過 4.5 秒，請增加切數或縮短幕長")
    gap = 1.0
    need = cuts * each + (cuts - 1) * gap
    if need > asset_duration_s:
        raise ValueError(
            f"素材長度 {asset_duration_s} 秒不足以切 {cuts} 個不重疊視窗"
            f"（需 {need:.1f} 秒），換更長素材或用兩支素材，禁止循環")
    windows, start = [], 0.0
    for _ in range(cuts):
        windows.append({"start_s": round(start, 2),
                        "duration_s": round(each, 2)})
        start += each + gap
    return windows


# ---------- 組裝閘門 ----------
def material_pool_reasons(evidence, *, line=""):
    reasons = []
    if not isinstance(evidence, dict):
        return ["material_pool_evidence 不是物件（fail-closed）"]
    scenes = evidence.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        return ["material_pool_evidence 缺 scenes（fail-closed）"]

    total_s = 0.0
    dynamic_s = 0.0
    cut_count = 0
    windows_seen = {}   # (asset_id, start_s) -> scene
    asset_scenes = {}   # asset_id -> {scene,...}
    for sc in scenes:
        if not isinstance(sc, dict):
            reasons.append("scene 不是物件")
            continue
        no = sc.get("scene")
        kind = str(sc.get("kind") or "material")
        dur = sc.get("duration_s")
        if not isinstance(dur, (int, float)) or dur <= 0:
            reasons.append(f"幕{no} 缺 duration_s")
            continue
        total_s += dur
        cuts = sc.get("cuts") or []
        if not cuts:
            reasons.append(f"幕{no} 缺 cuts 證據")
            continue
        if kind == "material":
            if not (CUTS_PER_SCENE[0] <= len(cuts) <= CUTS_PER_SCENE[1]):
                reasons.append(
                    f"幕{no} 素材幕 {len(cuts)} 切，不在 2-3 切"
                    "（10 秒一幕是鑽石試作 84 分卡點）")
        elif kind in EXEMPT_KINDS:
            if kind != "host" and not str(sc.get("exempt_reason") or "").strip():
                reasons.append(f"幕{no} {kind} 幕豁免短切須寫 exempt_reason")
        else:
            reasons.append(f"幕{no} kind={kind} 未知")
        want = {str(t).strip() for t in (sc.get("narration_tags") or [])
                if str(t).strip()}
        cut_sum = 0.0
        for c in cuts:
            if not isinstance(c, dict):
                reasons.append(f"幕{no} cut 不是物件")
                continue
            cd = c.get("duration_s")
            if not isinstance(cd, (int, float)) or cd <= 0:
                reasons.append(f"幕{no} cut 缺 duration_s")
                continue
            cut_sum += cd
            cut_count += 1
            if c.get("dynamic") is True:
                dynamic_s += cd
            if kind == "material" and cd > MAX_SINGLE_CUT_S:
                reasons.append(
                    f"幕{no} 單切 {cd} 秒 > {MAX_SINGLE_CUT_S} 秒，切換密度不足")
            aid = str(c.get("asset_id") or "").strip()
            if not aid:
                reasons.append(f"幕{no} cut 缺 asset_id（帳本對位）")
                continue
            asset_scenes.setdefault(aid, set()).add(no)
            start = c.get("start_s")
            if isinstance(start, (int, float)):
                key = (aid, round(float(start), 2))
                if key in windows_seen:
                    reasons.append(
                        f"素材 {aid} 視窗 {start}s 在幕{windows_seen[key]}與幕{no}"
                        "重複出現（循環/同素材兩次，禁止）")
                windows_seen[key] = no
            adur = c.get("asset_duration_s")
            if kind == "material":
                if not isinstance(adur, (int, float)) or adur < MIN_POOL_DURATION_S:
                    reasons.append(
                        f"幕{no} 素材 {aid} 原長 {adur} 秒 < {MIN_POOL_DURATION_S} 秒，"
                        "未入長片段池不得組裝雜談幕")
                tags = {str(t).strip() for t in (c.get("tags") or [])
                        if str(t).strip()}
                if want and not (want & tags) and not str(
                        c.get("match_reason") or "").strip():
                    reasons.append(
                        f"幕{no} 素材 {aid} 標籤 {sorted(tags)} 與旁白標籤 "
                        f"{sorted(want)} 無交集且無對位理由（語意弱素材）")
        if abs(cut_sum - dur) > 0.6:
            reasons.append(
                f"幕{no} cuts 總長 {cut_sum:.1f} 秒與幕長 {dur} 秒不符")
    for aid, used in asset_scenes.items():
        if len(used) > MAX_ASSET_SCENES:
            reasons.append(
                f"素材 {aid} 出現 {len(used)} 幕 > {MAX_ASSET_SCENES} 幕上限")
    if total_s > 0 and cut_count:
        avg = total_s / cut_count
        if avg > MAX_AVG_CUT_INTERVAL_S:
            reasons.append(
                f"全片平均每切 {avg:.1f} 秒 > {MAX_AVG_CUT_INTERVAL_S} 秒"
                "（參考約 2.2 秒，鑽石試作約 10 秒不合格）")
        ratio = dynamic_s / total_s
        if ratio < MIN_DYNAMIC_RATIO:
            reasons.append(
                f"動態幕占比 {ratio:.0%} < {MIN_DYNAMIC_RATIO:.0%}")
    return reasons


def assert_material_pool(evidence, *, line=""):
    reasons = material_pool_reasons(evidence, line=line)
    if reasons:
        raise RuntimeError("[Material Pool Gate] " + "；".join(reasons))
