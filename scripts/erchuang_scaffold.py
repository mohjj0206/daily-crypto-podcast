# 二創每日一篇 scaffold: Muse 備 spec.json, 程式建 episode 目錄。
# 版型 A 訪談全幅+底部評論穿插 / B 以太喵大隻評論+背景素材 / C 圖卡數字(低頻)
import json, os, sys
LAYOUTS = {"A": "訪談全幅+底部評論穿插", "B": "以太喵大隻評論+背景素材", "C": "圖卡數字(低頻)"}
def choose_layout(scene, prev=None):
    kind, kw, text = scene[1], str(scene[3]), str(scene[4])
    if kind == "I":
        want = "A"
    elif kind == "C" or any(k in kw + text for k in ["億", "%", "美元", "筆", "頁"]):
        want = "C"
    else:
        want = "B"
    if want == prev and want != "A":
        want = "B" if prev != "B" else "C"
    return want
def scaffold(spec, out_root="episodes"):
    assert spec.get("guardrails"), "事實護欄必填"
    imp=spec.get("impact") or {}
    assert all(imp.get(k) for k in ("benefit","harm","actual_impact","verified_numbers")), "影響分析必填: 好處/壞處/實際影響/查證數字"
    assert "causality_proven" in imp, "因果證明標示必填"
    kinds = [s[1] for s in spec["scenes"]]
    assert kinds.count("I") >= 3, "訪談須多段貫穿"
    _iv=spec.get("interview_seconds"); _tot=spec.get("total_seconds")
    assert _iv and _tot and _iv/_tot>=0.50, "訪談佔整片須>=50%（Mo 2026-12-24）"
    assert kinds.count("C") <= max(1, len(kinds) // 3), "圖卡最少"
    d = os.path.join(out_root, "erchuang-" + spec["slug"])
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "scenes.py"), "w") as f:
        f.write("# -*- coding: utf-8 -*-\nSCENES=" + repr([tuple(s) for s in spec["scenes"]]) + "\n")
    with open(os.path.join(d, "guardrails.md"), "w") as f:
        f.write("# guardrails\n" + "\n".join("- " + g for g in spec["guardrails"]) + "\n")
    return d
if __name__ == "__main__":
    print(scaffold(json.load(open(sys.argv[1]))))
