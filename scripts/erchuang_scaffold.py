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
        subs = sc[5][2]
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

BANNED_WORDS = ["拆解", "我們沒這麼偉大", "沒這麼偉大"]  # Mo 23:55分享討論;12-25討論用語零外露
CARD_FPS = 30  # 圖卡動畫30fps連續不跳格
def validate_style(scenes):
    # 言選解讀融合: 開場->判斷一/二...編號章節->這些說法能信嗎查核->結尾
    chapters = [str(s[2]) for s in scenes]
    assert any(c.startswith("判斷一") for c in chapters), "判斷式編號章節必填"
    assert any("能信嗎" in c for c in chapters), "結尾前須有「這些說法能信嗎」查核段"
    for s in scenes:
        for w in BANNED_WORDS:
            assert w not in str(s), f"禁用措辭 {w} in {s[0]}"
    # Mo 12-25: 訪談前先講重點, 評論引用關鍵句回應, 字幕逐句連續對位
    for i, s in enumerate(scenes):
        if s[1] == "I":
            assert i > 0 and "先聽重點" in str(scenes[i-1][2]), f"{s[0]} 訪談前須有先聽重點幕"
            assert "「" in str(s[5][3]), f"{s[0]} 評論須引用他剛說的關鍵句"
            subs = s[5][2]
            assert all(abs(subs[j+1][0] - subs[j][1]) < 0.01 for j in range(len(subs)-1)), f"{s[0]} 字幕須逐句連續對位"
    return True
