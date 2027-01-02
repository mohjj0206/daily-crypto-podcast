try:
    from scripts.broll_skill import (decompose_keywords, build_multilingual_queries,
        precise_relevance, rank_external_hits, accumulate_pool, pool_stats, declare_broll)
    from scripts.broll_gate import relevance_score
except ImportError:
    from broll_skill import (decompose_keywords, build_multilingual_queries,
        precise_relevance, rank_external_hits, accumulate_pool, pool_stats, declare_broll)
    from broll_gate import relevance_score

# 關鍵字拆解：四維＋否定不找畫面
d = decompose_keywords("鑽戒指回收價跌到讓人驚訝，店面櫃台排隊，不用下載")
assert "戒指" in d["subject"] and "回收" in d["action"], d
assert "驚訝" in d["emotion"]
d2 = decompose_keywords("不用下載、不用安裝，手機登入被拿走")
assert "手機" in d2["subject"] and "登入" in d2["action"], d2

# 多語查詢分層：精確 en 主體+動作在前，含 zh/ja 與負面詞
qs = build_multilingual_queries(d)
assert qs and qs[0]["tier"] == 1 and qs[0]["lang"] == "en" and "ring" in qs[0]["query"], qs
assert {q["lang"] for q in qs} >= {"en","zh","ja"}, qs
assert all("cartoon" in q["negative"] for q in qs)

# 精確評分：多語同義詞命中、主體0封頂2、泛用標籤不計
s,parts,cov = precise_relevance(
    {"subject":["戒指","鑽石"],"action":["回收"],"emotion":["驚訝"],"context":["商店"]},
    {"subject":["ring","diamond"],"action":["buyback"],"emotion":["surprised"],"context":["store"]})
assert s == 5 and cov == 1, (s,parts,cov)
s2,_,_ = precise_relevance({"subject":["戒指"],"action":["回收"],"emotion":["驚訝"],"context":["商店"]},
    {"subject":["湖景"],"action":["回收"],"emotion":["驚訝"],"context":["商店"]})
assert s2 <= 2, s2
assert relevance_score({"subject":["戒指"],"action":[],"emotion":[],"context":[]},
                       {"subject":["指輪"],"action":[],"emotion":[],"context":[]})[0] == 1
assert relevance_score({"subject":["風景"],"action":[],"emotion":[],"context":[]},
                       {"subject":["風景"],"action":[],"emotion":[],"context":[]})[0] == 0

# 外找排序：相關在前、無關剔除
hits = [{"title":"lake scenery mountains","tags":["nature"]},
        {"title":"diamond ring buyback counter","tags":["ring","diamond"]}]
ranked = rank_external_hits(hits, d)
assert ranked and ranked[0][3]["title"].startswith("diamond"), ranked
assert all(r[0] >= 3 for r in ranked)

# 素材池累積：入池豐富化＋去重＋不合格明說
ledger = {"entries": []}
entry = {"id":"p1","duration_s":20,"semantic_tags":["ring","diamond"],
         "source":"Pexels","source_url":"https://example.com/v1",
         "license":"Pexels License","dynamic":True,"title":"ring"}
added, skipped = accumulate_pool(ledger, [entry, dict(entry, id="p2"),
    {"id":"bad","duration_s":3,"semantic_tags":[],"source":"","license":"","dynamic":False}])
assert len(added) == 1 and len(skipped) == 2, (added, skipped)
assert "戒指" in ledger["entries"][0]["subjects"]
assert "ring jewelry" in ledger["entries"][0]["search_keywords"]
st = pool_stats(ledger); assert st["total"] == 1 and "比特幣" in st["subject_gaps"]

# builder 宣告接線：好切寫入 evidence、壞切當場 raise
cut = {"scene":1,"asset_id":"p1","duration_s":3.5,"dynamic":True,"kind":"stock",
 "label":"示意影片","source":"Pexels","license":"x","evidence_claim":False,
 "narration":{"subject":["戒指","鑽石"],"action":["回收"],"emotion":["驚訝"],"context":["商店"]},
 "material":{"subject":["ring","diamond"],"action":["buyback"],"emotion":["surprised"],"context":["store"]}}
cut2 = dict(cut, scene=2, asset_id="p9",
            material=dict(cut["material"], subject=["櫃台","鑽石"]))
ev = declare_broll({}, [cut, cut2], "shorts")
assert ev["checks"]["broll"] is True and ev["broll_evidence"]["cuts"]
try:
    declare_broll({}, [dict(cut, material={"subject":["湖景"],"action":[],"emotion":[],"context":[]})])
    raise AssertionError("壞 B-roll 應被擋")
except ValueError:
    pass
print("broll skill tests OK")
