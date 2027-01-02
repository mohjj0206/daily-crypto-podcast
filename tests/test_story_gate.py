import sys; sys.path.insert(0,"scripts")
from story_gate import story_reasons
good={"format":"long","mystery_question":"人到底去哪了？","normal_baseline":"平靜小鎮日常","rupture":"空車被發現","timestamps":["15:30","16:10","19:30","隔日07:00"],"characters":[{"name":"甲","role":"司機"},{"name":"乙","role":"學生"}],"spatial_explainer":"地洞剖面圖","dual_track":{"inside":"受困者視角","outside":"搜救視角"},"aftermath":"多年後影響","callback":"回到校車"}
assert story_reasons(good)==[], story_reasons(good)
bad=dict(good); bad["timestamps"]=["15:30"]; bad["dual_track"]={}
assert len(story_reasons(bad))>=2
assert story_reasons({}) 
print("story gate tests ok")
