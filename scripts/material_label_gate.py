"""素材標示閘門（Hub §29，2027-01-02 深學腦洞大開 yxu5dxrsYZs 逐幕實看）。

畫面標示四種意義不同、不得互換：
- Credit:帳號＝引用他人片段的出處（左上），只證明「這段是誰拍的」，
  不證明旁白宣稱就是這段畫面發生的事。
- 示意影片／示意圖片＝借用畫面僅供理解情境（右上），不是該事件／
  該人物／該數字的證據；旁白不得講成「畫面這位就是…」。
- AI示意影片／AI生成＝AI 生成畫面（右上），不是真實事件，
  絕不得當證據、不得配真實人物宣稱。
- 證據截圖＝真實截圖當證據用，須標資料來源＋日期、紅框對準，
  不得標示意（標了就自承不是證據），也不得拿示意圖冒充。
證據格式：{"scenes":[{"scene":1,"kind":"cited_clip|evidence_screenshot|
ai_generated|illustrative_video|illustrative_image|stock|own|cartoon_meme",
"label":"畫面上實際標示文字","source":"來源","evidence_claim":bool}]}
evidence_claim=True 表示旁白／字幕把該幕講成真實證據。
"""
ILLUSTRATIVE_KINDS = {"ai_generated", "illustrative_video",
                      "illustrative_image", "cartoon_meme", "stock"}

def material_label_reasons(evidence, line=""):
    reasons = []
    if not isinstance(evidence, dict) or not evidence.get("scenes"):
        return ["material_label_evidence 缺 scenes（Hub §29）"]
    for sc in evidence["scenes"]:
        n = sc.get("scene", "?")
        kind = str(sc.get("kind") or "")
        label = str(sc.get("label") or "")
        source = str(sc.get("source") or "")
        claim = sc.get("evidence_claim") is True
        if kind == "cited_clip":
            if "Credit" not in label:
                reasons.append(f"幕{n} 引用片段缺 Credit 出處標示")
            if not source:
                reasons.append(f"幕{n} 引用片段缺 source")
            if not claim and "示意" not in label:
                reasons.append(f"幕{n} 引用片段非證據用途須同時標示意影片")
        elif kind == "evidence_screenshot":
            if not source:
                reasons.append(f"幕{n} 證據截圖缺資料來源")
            if "示意" in label:
                reasons.append(f"幕{n} 證據截圖不得標示意（自承非證據）")
            if "來源" not in label and "Credit" not in label:
                reasons.append(f"幕{n} 證據截圖畫面須標資料來源")
        elif kind == "ai_generated":
            if "AI" not in label:
                reasons.append(f"幕{n} AI生成畫面缺 AI示意影片標示")
        elif kind == "illustrative_video":
            if "示意影片" not in label:
                reasons.append(f"幕{n} 示意影片缺標示")
        elif kind == "illustrative_image":
            if "示意圖片" not in label and "示意圖" not in label:
                reasons.append(f"幕{n} 示意圖片缺標示")
        elif kind == "stock":
            if "示意" not in label and not source:
                reasons.append(f"幕{n} stock 素材須標示意或來源")
        elif kind in ("own", "cartoon_meme"):
            pass
        else:
            reasons.append(f"幕{n} 未知 material kind：{kind or '空'}")
        if claim and kind in ILLUSTRATIVE_KINDS:
            reasons.append(
                f"幕{n} {kind} 不得當真實證據宣稱（宣稱vs畫面）")
    return reasons
