"""B-roll 獨立技巧閘門（Hub §30，Mo 2027-01-02）。

學腦洞大開 B-roll：不求 100% 完美對位，但須與旁白有一點真相關、
看起來不反感、不搶戲。把「相關」程式化，不靠感覺：
相關性 0-5 由四維算出（不信自評分單獨宣稱）：
  subject 主體對位 0-2（旁白主體標籤與素材主體交集）
  action  動作/情境 0-1（旁白動作標籤與素材動作交集）
  emotion 情緒氛圍 0-1（情緒標籤交集）
  context 場景脈絡 0-1（場景標籤交集）
每切 >=3、全片平均 >=3.5、弱相關（=3）占比 <=40%；
<3 一律換素材（寧缺勿濫：改主播/大字卡/證據幕，不拿無關片段湊）。
節奏：一句旁白一畫面、單切 2-6 秒、中位 2.5-4.5 秒；
同一 asset 全片只用一次、相鄰不重複主體、動態占比 >=70%。
標示沿用 §29 四分法：借用 Credit+示意、AI 標 AI示意、stock 標來源；
B-roll 永遠不是證據（evidence_claim 必須 False），證據幕走證據截圖。
素材池接線：pick_broll_candidates 從 material_pool 帳本挑選
（入池檢查+14天冷卻+相關性排序），record 沿用 material_pool.record_use。
證據 schema：{"line":"...","cuts":[{"scene":1,"asset_id":"pool-001",
 "duration_s":3.5,"dynamic":true,"kind":"stock|cited_clip|ai_generated|
 illustrative_video|own","label":"畫面標示","source":"來源","license":"授權",
 "evidence_claim":false,
 "narration":{"subject":["戒指"],"action":["回收"],"emotion":["驚訝"],"context":["店面"]},
 "material":{"subject":["戒指"],"action":["回收"],"emotion":["驚訝"],"context":["店面"]}}]}
"""
from __future__ import annotations
import statistics
from datetime import date

MIN_CUT_SCORE=3.0; MIN_AVG_SCORE=3.5; MAX_WEAK_RATIO=0.40
CUT_S=(2.0,6.0); MEDIAN_S=(2.5,4.5); MIN_DYNAMIC=0.70
DIMS=(("subject",2.0),("action",1.0),("emotion",1.0),("context",1.0))

def _tags(v):
    # 同義詞/多語正規化（戒指=ring=指輪）＋泛用標籤不計分（§30-103/104）
    try:
        from scripts.broll_skill import canonical_tags
    except ImportError:
        try:
            from broll_skill import canonical_tags
        except ImportError:
            return {str(t).strip() for t in (v or []) if str(t).strip()}
    return canonical_tags(v)

def relevance_score(narration, material):
    """回傳 (總分0-5, 各維得分 dict)。主體交集1個得1分、>=2個得2分；
    主體0命中總分封頂2（無關湊幕必擋，情緒/場景再對也不放行）。"""
    n=narration or {}; m=material or {}; parts={}
    for dim,cap in DIMS:
        hit=len(_tags(n.get(dim)) & _tags(m.get(dim)))
        parts[dim]=min(cap,float(hit)) if dim=="subject" else (cap if hit else 0.0)
    total=sum(parts.values())
    if parts["subject"]==0: total=min(total,2.0)
    return total,parts

def pick_broll_candidates(ledger,narration,*,today=None,exclude_ids=(),limit=5):
    """素材池接線：帳本條目須過 material_pool 入池檢查、14天冷卻外，
    以相關性分排序（同分用次數少優先）；<3 分不回傳。"""
    try:
        from scripts.material_pool import pool_entry_reasons,COOLDOWN_DAYS
    except ImportError:
        from material_pool import pool_entry_reasons,COOLDOWN_DAYS
    today=today or date.today(); out=[]
    for e in (ledger or {}).get("entries",[]):
        if e.get("id") in set(exclude_ids) or pool_entry_reasons(e): continue
        last=e.get("last_used")
        if last:
            try:
                if (today-date.fromisoformat(str(last))).days<COOLDOWN_DAYS: continue
            except ValueError: continue
        mat={"subject":e.get("subjects") or e.get("semantic_tags"),
             "action":e.get("actions") or e.get("semantic_tags"),
             "emotion":e.get("emotions") or ([e["emotion"]] if e.get("emotion") else []),
             "context":e.get("contexts") or e.get("semantic_tags")}
        score,parts=relevance_score(narration,mat)
        if score>=MIN_CUT_SCORE: out.append((score,parts,e))
    out.sort(key=lambda x:(-x[0],x[2].get("use_count",0),str(x[2].get("id"))))
    return out[:limit]

def broll_reasons(evidence,line=""):
    if not isinstance(evidence,dict) or not evidence.get("cuts"):
        return ["broll_evidence 缺 cuts（Hub §30，fail-closed）"]
    reasons=[]; cuts=evidence["cuts"]; scores=[]; durs=[]; seen=set(); prev_subject=set(); dyn=0.0; total=0.0
    for c in cuts:
        n=c.get("scene","?"); dur=c.get("duration_s")
        if not isinstance(dur,(int,float)) or not (CUT_S[0]<=dur<=CUT_S[1]):
            reasons.append(f"幕{n} B-roll 單切 {dur} 秒不在 {CUT_S[0]}-{CUT_S[1]} 秒（一句一畫面節奏）"); continue
        durs.append(float(dur)); total+=dur
        if c.get("dynamic") is True: dyn+=dur
        aid=str(c.get("asset_id") or "").strip()
        if not aid: reasons.append(f"幕{n} B-roll 缺 asset_id（素材池帳本對位）")
        elif aid in seen: reasons.append(f"素材 {aid} 全片重複使用（同素材只用一次）")
        seen.add(aid)
        if not str(c.get("source") or "").strip(): reasons.append(f"幕{n} B-roll 缺 source")
        if not str(c.get("license") or "").strip(): reasons.append(f"幕{n} B-roll 缺 license（未授權不得用）")
        if c.get("evidence_claim") is True:
            reasons.append(f"幕{n} B-roll 不得當證據宣稱（證據走真截圖，§29）")
        kind=str(c.get("kind") or ""); label=str(c.get("label") or "")
        if kind=="cited_clip" and ("Credit" not in label or "示意" not in label):
            reasons.append(f"幕{n} 借用片段須左上Credit+右上示意影片同時標")
        elif kind=="ai_generated" and "AI" not in label:
            reasons.append(f"幕{n} AI生成B-roll缺 AI示意影片 標示")
        elif kind=="illustrative_video" and "示意" not in label:
            reasons.append(f"幕{n} 示意影片缺標示")
        elif kind not in ("stock","own","cited_clip","ai_generated","illustrative_video"):
            reasons.append(f"幕{n} 未知 B-roll kind：{kind or '空'}")
        score,parts=relevance_score(c.get("narration"),c.get("material"))
        scores.append(score)
        if score<MIN_CUT_SCORE:
            reasons.append(f"幕{n} B-roll 相關性 {score:g}/5 <3（{parts}），無關片段湊幕，換素材或改主播/大字卡")
        subj=_tags((c.get("material") or {}).get("subject"))
        if subj and subj==prev_subject:
            reasons.append(f"幕{n} 與前幕主體完全相同，相鄰不重複主體")
        prev_subject=subj
    if scores:
        avg=sum(scores)/len(scores)
        if avg<MIN_AVG_SCORE: reasons.append(f"B-roll 平均相關性 {avg:.2f}/5 <{MIN_AVG_SCORE}")
        weak=sum(1 for s in scores if s<MIN_CUT_SCORE+0.5)/len(scores)
        if weak>MAX_WEAK_RATIO: reasons.append(f"B-roll 弱相關占比 {weak:.0%} >40%（一點相關可以，整片都弱不行）")
    if durs:
        med=statistics.median(durs)
        if not (MEDIAN_S[0]<=med<=MEDIAN_S[1]):
            reasons.append(f"B-roll 中位鏡頭 {med:g} 秒不在 {MEDIAN_S[0]}-{MEDIAN_S[1]} 秒")
    if total and dyn/total<MIN_DYNAMIC:
        reasons.append(f"B-roll 動態占比 {dyn/total:.0%} <70%（靜態不假裝動態）")
    return reasons
