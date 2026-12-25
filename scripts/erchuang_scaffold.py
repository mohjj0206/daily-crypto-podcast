# 二創每日一篇 scaffold: Muse 備 spec.json, 程式建 episode 目錄。
# 版型 A 訪談全幅+底部評論穿插 / B 以太喵大隻評論+背景素材 / C 圖卡數字(低頻)
import json, os, sys
LAYOUTS = {"A": "訪談全幅+底部評論穿插", "B": "以太喵右下角小隻評論+背景素材", "C": "圖卡數字(低頻)"}
SUBTITLE_FONT_FLOOR = {"SubOrig": 58, "SubCmt": 56}  # 1280x720 手機可讀下限 (Mo 2026-12-24 23:03)
def validate_scenes(scenes):
    assert scenes and str(scenes[0][2]).startswith("開場"), "開場說明必填: 第一幕 chapter 須以開場開頭"
    assert str(scenes[-1][2]).startswith("結尾"), "結尾必填: 最後一幕 chapter 須以結尾開頭"
    for sc in scenes:
        if sc[1] != "I":
            continue
        subs = sc[5][3]  # v6: (clip,start,end,subs,src)
        assert subs, f"{sc[0]} 訪談翻譯字幕必填"
        assert subs[0][0] <= 1.0, f"{sc[0]} 訪談字幕須從段首開始"
        cov = sum(y - x for x, y, _ in subs) / (subs[-1][1] - subs[0][0])
        assert cov >= 0.95, f"{sc[0]} 訪談翻譯覆蓋 {cov:.2f} < 0.95 (漏句)"
        assert all(subs[i+1][0] - subs[i][1] <= 2.0 for i in range(len(subs)-1)), f"{sc[0]} 訪談字幕間隔 >2s"
    return True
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
    validate_scenes(spec["scenes"]); validate_style(spec["scenes"])
    _fonts = spec.get("subtitle_fonts") or SUBTITLE_FONT_FLOOR
    assert all(_fonts.get(k, 0) >= v for k, v in SUBTITLE_FONT_FLOOR.items()), "字幕字級低於下限"
    kinds = [s[1] for s in spec["scenes"]]
    assert kinds.count("I") >= 3, "訪談須多段貫穿"
    _iv=spec.get("interview_seconds"); _tot=spec.get("total_seconds")
    assert _iv and _tot and _iv/_tot<=0.25, "原片段印證為主,佔整片<=25%（Mo 2026-12-25 言選節奏）"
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

BANNED_WORDS = ["拆解", "我們沒這麼偉大", "沒這麼偉大", '先講重點','講到關鍵處','播原片','播幾秒','讓你聽','讓你親耳聽','接下來看片段','看片段','注意聽','先聽她問','先聽他','聽到了嗎','配合原文一起看','等一下會看到','逐句對照','做法很簡單','再進重點','回顧一下','主線問題','先介紹人物','先認識']  # Mo 12-25 08:03 meta製作話術零外露
CARD_FPS = 30  # 圖卡動畫30fps連續不跳格
def validate_style(scenes):
    # 言選解讀融合: 開場->判斷一/二...編號章節->這些說法能信嗎查核->結尾
    chapters = [str(s[2]) for s in scenes]
    assert any(c.startswith("判斷一") for c in chapters), "判斷式編號章節必填"
    assert any("能信嗎" in c for c in chapters), "結尾前須有「這些說法能信嗎」查核段"
    for s in scenes:
        for w in BANNED_WORDS:
            assert w not in str(s), f"禁用措辭 {w} in {s[0]}"
    # Mo 12-25 07:43 開頭先介紹訪問人與被訪問人背景(名字秀出)再進重點
    _pre = scenes[:next((i for i, x in enumerate(scenes) if x[1] == "I"), len(scenes))]
    _txt = " ".join(str(x[2]) + str(x[3]) + str(x[4]) + str(x[5]) for x in _pre)
    assert "主持人" in _txt and ("被訪" in _txt or "主角" in _txt), "開頭須介紹訪問人與被訪問人背景"
    # Mo 12-25 07:41 言選節奏: 旁白解釋為主,原片只插幾秒印證,不做圖表,播原片以太喵不出現
    for i, s in enumerate(scenes):
        assert s[1] in ("N", "I"), f"{s[0]} 不做圖表/圖卡幕"
        if s[1] == "I":
            assert s[5][2] - s[5][1] <= 12, f"{s[0]} 原片段須<=12秒,不要長放訪談"
            subs = s[5][3]
            assert all(abs(subs[j+1][0] - subs[j][1]) < 0.01 for j in range(len(subs)-1)), f"{s[0]} 字幕須逐句連續對位"
    return True
