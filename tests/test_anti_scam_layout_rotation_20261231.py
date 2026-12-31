"""防詐版型輪替回歸（Mo 2026-12-31）。"""
import sys,pathlib; sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'scripts'))
from anti_scam_rules import choose_layout_theme, validate_layout_rotation
hist=[{"theme":"navy_left"}]*8
assert choose_layout_theme(hist)["name"]=="teal_right"  # 下一集明顯不同:卡右/主播左/青綠
good=([{"visual":"host"}]*10+[{"visual":"steps"}]*5+
 [{"visual":"bignum","big_number":"9萬"},{"visual":"compare","compare":[["真",[]],["假",[]]]},
  {"visual":"timeline","steps":["a","b","c"]}]+[{"visual":"shot1"}]*5)
assert validate_layout_rotation(good,"teal_right",hist)==[]
assert validate_layout_rotation(good,"navy_left",hist)  # 同上一集擋
bad=[{"visual":"host"}]*20+[{"visual":"steps"}]*20
assert len(validate_layout_rotation(bad,"teal_right",hist))>=3
mismatch=good+[{"visual":"bignum"}]
assert any("big_number" in e for e in validate_layout_rotation(mismatch,"teal_right",hist))
# 連跑8集輪替不相鄰重複
h=list(hist); seq=[]
for _ in range(8):
 t=choose_layout_theme(h)["name"]; seq.append(t); h.append({"theme":t})
assert all(a!=b for a,b in zip(seq,seq[1:])), seq
print("tests ok, next8:",seq)
