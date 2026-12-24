"""二創每日一篇 scaffold：Muse 備 spec.json（題目/劇本/素材參數/事實護欄），程式建 episode 目錄。
版型固定三種：I 訪談節錄（原片全幅+白字翻譯+評論黃字穿插）、E 以太喵大隻評論（左資訊右主播）、C 圖表（數字才用）。
比例：評論 >> 訪談 > 圖卡。縮圖公式：左2行超大粗字白/黃/紅+紅橫幅疑問句+右單一主體半幅+黃箭頭+深色圖表底。
用法: python scripts/erchuang_scaffold.py spec.json  -> episodes/erchuang-<slug>/ (scenes.py + guardrails.md)
spec: {slug,title,guardrails:[...],scenes:[[id,kind,chapter,keyword,narration,extra],...]}
"""
import json,os,sys
def scaffold(spec,out_root="episodes"):
    assert spec.get("guardrails"),"事實護欄必填：數字歸屬/日期時區/因果未證明標示"
    kinds=[s[1] for s in spec["scenes"]]
    assert kinds.count("I")>=1,"須含真實訪談節錄，不得證據卡冒充"
    assert kinds.count("C")<=max(1,len(kinds)//3),"圖卡最少：C 幕不得超過三分之一"
    d=os.path.join(out_root,"erchuang-"+spec["slug"]);os.makedirs(d,exist_ok=True)
    with open(os.path.join(d,"scenes.py"),"w") as f:
        f.write("# -*- coding: utf-8 -*-\nSCENES="+repr([tuple(s) for s in spec["scenes"]])+"\n")
    with open(os.path.join(d,"guardrails.md"),"w") as f:
        f.write("# 事實護欄\n"+"
".join("- "+g for g in spec["guardrails"])+"
")
    return d
if __name__=="__main__":
    print(scaffold(json.load(open(sys.argv[1]))))

# 版型策略（Mo 20:19）：先 2-3 種固定共用，OK 再增加；主題邏輯選版型，同版型不連續重複。
LAYOUTS={"A":"訪談全幅+底部評論穿插","B":"以太喵大隻評論+背景素材","C":"圖卡數字（低頻）"}
def choose_layout(scene,prev=None):
    kind,kw,text=scene[1],str(scene[3]),str(scene[4])
    if kind=="I": want="A"
    elif kind=="C" or any(k in kw+text for k in ["億","%","美元","筆","頁"]): want="C"
    else: want="B"
    if want==prev and want!="A": want="B" if prev!="B" else "C"
    return want
