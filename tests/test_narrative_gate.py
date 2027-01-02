import sys; sys.path.insert(0,"/tmp/narr"); sys.path.insert(0,".")
from scripts.narrative_gate import narrative_reasons
def good():
 L=[{"question":f"q{i}？","case":"案例","number":"1","source":"官方","mechanism":"機制","verdict":f"判決{i}"} for i in range(4)]
 return {"format":"long","opening":{"gap_a":"表演陶醉","gap_b":"買家翻車","seconds":40},
 "paradox_question":"難吃憑什麼賣破百萬？","layers":L,"verdict_line":"套路判決",
 "takeaway":"先看誰做的","closing_question":"你買過嗎？"}
assert narrative_reasons(good())==[]
bad=good(); bad["opening"]={"gap_a":"歡迎收看","gap_b":"歡迎收看","seconds":90}
assert len(narrative_reasons(bad))>=2
bad2=good(); bad2["layers"]=bad2["layers"][:1]; bad2["paradox_question"]="陳述"
assert narrative_reasons(bad2)
bad3=good(); bad3["layers"][0]["source"]=""
assert any("來源" in x for x in narrative_reasons(bad3))
print("narrative gate tests pass")
