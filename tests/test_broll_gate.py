try:
    from scripts.broll_gate import broll_reasons,relevance_score,pick_broll_candidates
except ImportError:
    from broll_gate import broll_reasons,relevance_score,pick_broll_candidates
def cut(n,aid,score_tags,dur=3.5,**kw):
 c={"scene":n,"asset_id":aid,"duration_s":dur,"dynamic":True,"kind":"stock",
 "label":"示意影片","source":"Pexels","license":"Pexels License","evidence_claim":False,
 "narration":{"subject":["戒指","鑽石"],"action":["回收"],"emotion":["驚訝"],"context":["店面"]},
 "material":score_tags}; c.update(kw); return c
good={"subject":["戒指","鑽石"],"action":["回收"],"emotion":["驚訝"],"context":["店面"]}
weak={"subject":["戒指"],"action":["回收"],"emotion":[],"context":["店面"]}  # 3分
bad={"subject":["湖景"],"action":["游泳"],"emotion":[],"context":["山區"]}     # 0分
assert relevance_score({"subject":["a","b"],"action":["x"],"emotion":[],"context":[]},
 {"subject":["a","b"],"action":["x"],"emotion":[],"context":[]})[0]==3
good2=dict(good,subject=["櫃台","鑽石"])
assert broll_reasons({"cuts":[cut(1,"a",good),cut(2,"b",good2)]})==[]
assert any("相關性" in r for r in broll_reasons({"cuts":[cut(1,"a",bad)]}))
assert any("重複" in r for r in broll_reasons({"cuts":[cut(1,"a",good),cut(2,"a",good2)]}))
assert any("證據" in r for r in broll_reasons({"cuts":[cut(1,"a",good,evidence_claim=True)]}))
assert any("Credit" in r for r in broll_reasons({"cuts":[cut(1,"a",good,kind="cited_clip",label="")]}))
assert any("弱相關" in r for r in broll_reasons({"cuts":[cut(i,f"a{i}",weak) for i in range(1,4)]}))
ledger={"entries":[{"id":"p1","duration_s":20,"semantic_tags":["戒指","回收"],
 "subjects":["戒指","鑽石"],"actions":["回收"],"emotions":["驚訝"],"contexts":["店面"],
 "source":"Pexels","license":"x","dynamic":True,"use_count":0,"last_used":None},
 {"id":"p2","duration_s":20,"semantic_tags":["湖","山"],"source":"x","license":"x",
 "dynamic":True,"use_count":0,"last_used":None}]}
cands=pick_broll_candidates(ledger,{"subject":["戒指","鑽石"],"action":["回收"],
 "emotion":["驚訝"],"context":["店面"]})
assert [c[2]["id"] for c in cands]==["p1"] and cands[0][0]==5,cands
print("broll gate tests OK")
