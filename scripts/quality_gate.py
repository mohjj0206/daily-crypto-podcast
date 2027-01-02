"""全線品質門檻閘門（Mo 2026-12-31 23:25 定版，95 分，取代 90）。

所有影片（含 Shorts）自評 >=95 才可過關上線，無例外分級。
評分從嚴（Mo 2026-12-31）：與上一版/上一集的變化度佔大分，
只換配色/左右位置不算變化；版型結構、素材真實度、呈現方式
微乎其微者不得給高分（Mo 評此類不到 60），閘門全過不等於高分。
公開路徑（翻公開、公開上傳）須附品質證據 JSON：
{"self_score": 95, "line": "daily|shorts|anti_scam|...",
 "checks": {"fact": true, "claim_picture": true, "subtitle": true,
            "audio_stereo": true, "voice": true, "speech_rate": true,
            "thumbnail": true, "joke_cta": true, "material": true,
            "no_internal_terms": true, "audience_fit": true,
            "memory_point": true}}
缺證據、缺檢查項、分數 <95 一律 fail-closed 擋公開。
audience_fit＝對照主要觀眾（台灣剛入幣圈、怕被騙、長期持有）選題講法；
memory_point＝每片一個記憶點（判別句/鬥嘴梗/關鍵數字擇一突出）；
thumbnail_bottom_bar＝防詐縮圖底部定版（Mo 2026-12-31）：雙頭像+以太喵×比特汪+黃字內容行且與劇本一致，缺/錯擋公開。
opening_no_preamble＝開頭不鋪陳（Mo 2026-12-31）：第一句情境/衝突、
標題承諾開頭兌現，scripts.narration_rules.check_opening_no_preamble 通過。
script_fluency＝劇本通順自檢（Mo 2026-12-31）：製片前查2-3遍重複/贅詞/通順，
scripts.narration_rules.check_script_fluency 通過，判別句全片至多3次。
dual_host_qa＝雙主持一問一答（Mo 2026-12-31）：雙主持線（bottom/weekly/
daily/book/anti_scam）證據必含，check_dual_host_qa 通過，缺項擋公開；
單人線不適用。分稿念（無提問/連念/答非所問）不得公開。
monetization_authenticity＝營利審核/原創真實性（Mo 2026-12-31 21:51，
Hub §18）：全線必含，scripts.monetization_authenticity_gate 通過；
證據另附 monetization_evidence 物件時本閘門直接複驗，缺/不過擋公開。
storytelling_presentation＝敘述簡報主題技巧（Mo 2027-01-01 01:27，
Hub §19，學 mTKxHp2ychA）：全線必含，scripts.storytelling_
presentation_gate 通過（一句主題判準、標題衝突+判決、每段三級
判決章/親測標示/生活場景/成本帳/就地注意事項、負面清單、只選
一個收尾、量化句、長片反轉句）；附 storytelling_evidence 物件
時直接複驗，缺/不過擋公開。
narrative_case＝案例敘事技巧（Mo 2027-01-01 12:47，Hub §20，
學 pYCCmzcsFVo）：全線必含，scripts.narrative_case_gate 通過
（冷開場今昔對照＋核心問句、貫穿人物線或豁免理由、單品算帳
算術驗證、公平邊界句、二選一留言題前後呼應、結尾小測試）；
附 narrative_evidence 物件時直接複驗，缺/不過擋公開。
demo_tutorial＝實測教學/解說技巧（Mo 2027-01-01 14:54，Hub §22，
學 S2zprmrzxXs，技巧61-67）：教學解說線（比特汪/喵懂/新手/好書）
下一支起必附 demo_tutorial_evidence；為不干擾製作中與已排程影片，
本項不列 REQUIRED_CHECKS，附物件時直接複驗、缺項由逐幕證據清單
把關，不過擋公開。
progress_bar＝無意義進度條/假比例條（Mo 2027-01-02，Hub §26 L64）：
進度條只准真比例（分子+分母/百分比+單位+來源，填滿驗算一致）；
計數/步驟/層數禁用進度條，單值禁柱圖、無共同尺度禁比長短。
宣告 checks.progress_bar/bar_chart 必附 progress_bar_evidence 複驗。
material_label＝素材標示四分法（Mo 2027-01-02，Hub §29 技巧88）：
Credit出處/示意影片圖片/AI示意影片/證據截圖意義不同不得互換，
AI與示意素材不得當真實證據宣稱。宣告 checks.material_label
必附 material_label_evidence 逐幕複驗。
broll＝B-roll獨立技巧（Mo 2027-01-02，Hub §30 技巧96-102）：
相關性四維評分每切>=3平均>=3.5、節奏中位2.5-4.5秒、標示四分法、
永不當證據、同素材一次、素材池帳本挑選冷卻。宣告 checks.broll
必附 broll_evidence 逐切複驗，任何影片線適用。
layout_occlusion＝版面遮擋（Mo 2027-01-02，Hub §34）：素材全幅、簡報卡覆蓋<=25%不蓋中央/字幕區；宣告 checks.layout_occlusion 必附 layout_evidence 複驗。
budget_test＝預算實測/生成指令技巧（Mo 2027-01-01 18:25，Hub §24，
學 KdjZRGIBYyA，技巧68-74）：教學解說線下一支起必附
budget_test_evidence；不列 REQUIRED_CHECKS 避免干擾製作中
（MAX/加盟修復）與已排程影片，附物件時直接複驗，不過擋公開。
"""
MIN_SCORE = 95
REQUIRED_CHECKS = (
    "fact", "claim_picture", "subtitle", "audio_stereo", "voice",
    "speech_rate", "thumbnail", "joke_cta", "material",
    "no_internal_terms", "audience_fit", "memory_point",
    "opening_no_preamble", "script_fluency", "monetization_authenticity",
    "storytelling_presentation", "narrative_case",
)

RED_BOX_MISALIGN_PENALTY = 50  # Mo 2026-12-30：紅框歪一處扣50分
RED_BOX_MISALIGN_CAP = 50      # 歪框時最高50分，永遠不到95擋交付

def apply_red_box_penalty(score, misaligned_count):
    """紅框歪一處直接扣50分且封頂50；對準（0處）不扣此項，
    其他項目照評、95門檻不變，不是紅框過就滿分。"""
    try:
        n = int(misaligned_count or 0)
    except (TypeError, ValueError):
        n = 1
    if n <= 0:
        return score
    return min(RED_BOX_MISALIGN_CAP, score - RED_BOX_MISALIGN_PENALTY)

def quality_gate_reasons(evidence):
    if not isinstance(evidence, dict):
        return [f"缺品質證據（self_score>={MIN_SCORE}＋逐項檢查）"]
    reasons = []
    try:
        score = float(evidence.get("self_score"))
    except (TypeError, ValueError):
        return ["品質證據缺 self_score"]
    if score < MIN_SCORE:
        reasons.append(f"自評 {score:g} 未達 {MIN_SCORE} 分門檻，不得公開")
    checks = evidence.get("checks") or {}
    # 紅框項（Mo 2026-12-30）：歪一處扣50分、最高50分擋交付；
    # 防詐線必須附 red_box_alignment 檢查（像素閘門+zoom逐框核對），缺項 fail-closed。
    misaligned = evidence.get("red_box_misaligned", 0)
    if checks.get("red_box_alignment") is False:
        misaligned = max(int(misaligned or 0), 1)
    if evidence.get("line") == "anti_scam" and checks.get("thumbnail_bottom_bar") is not True:
        reasons.append("防詐品質證據缺縮圖底部定版檢查 thumbnail_bottom_bar（雙頭像+頻道名+內容行與劇本一致）")
    if evidence.get("line") in ("bottom", "weekly", "daily", "book", "anti_scam") and checks.get("dual_host_qa") is not True:
        reasons.append("雙主持品質證據缺一問一答檢查 dual_host_qa（提問/數據回答/追問，非分稿念）")
    if evidence.get("line") == "anti_scam" and checks.get("red_box_alignment") is not True:
        reasons.append("防詐品質證據缺紅框對位檢查 red_box_alignment（像素閘門+zoom逐框核對）")
    if misaligned:
        capped = apply_red_box_penalty(score, misaligned)
        reasons.append(
            f"紅框歪 {misaligned} 處直接扣50分：自評 {score:g} -> {capped:g} 分"
            f"（最高{RED_BOX_MISALIGN_CAP}分），未達 {MIN_SCORE} 分門檻擋交付")
    # 營利審核/原創真實性（Hub §18）：附物件證據時直接複驗，不只信勾選
    if "monetization_evidence" in evidence:
        try:
            from scripts.monetization_authenticity_gate import monetization_reasons
        except ImportError:
            from monetization_authenticity_gate import monetization_reasons
        reasons.extend(monetization_reasons(
            evidence.get("monetization_evidence"),
            title=str(evidence.get("title") or ""),
            script=str(evidence.get("script_text") or "")))
    # 敘述簡報主題技巧（Hub §19）：附物件證據時直接複驗
    if "storytelling_evidence" in evidence:
        try:
            from scripts.storytelling_presentation_gate import storytelling_reasons
        except ImportError:
            from storytelling_presentation_gate import storytelling_reasons
        reasons.extend(storytelling_reasons(
            evidence.get("storytelling_evidence"),
            line=str(evidence.get("line") or "")))
    # 案例敘事技巧（Hub §20）：附物件證據時直接複驗
    if "narrative_evidence" in evidence:
        try:
            from scripts.narrative_case_gate import narrative_case_reasons
        except ImportError:
            from narrative_case_gate import narrative_case_reasons
        reasons.extend(narrative_case_reasons(
            evidence.get("narrative_evidence"),
            line=str(evidence.get("line") or "")))
    # 實測教學/解說技巧（Hub §22）：附物件證據時直接複驗
    if "demo_tutorial_evidence" in evidence:
        try:
            from scripts.demo_tutorial_gate import demo_tutorial_reasons
        except ImportError:
            from demo_tutorial_gate import demo_tutorial_reasons
        reasons.extend(demo_tutorial_reasons(
            evidence.get("demo_tutorial_evidence"),
            line=str(evidence.get("line") or "")))
    # 長片段素材池/短切組裝（Hub §23，Mo 2027-01-01 比特汪雜談試行）：
    # 附物件證據時直接複驗；不列 REQUIRED_CHECKS，避免干擾製作中
    # （MAX）與已排程影片，比特汪雜談線下一支起必附
    # material_pool_evidence，缺證據由逐幕證據清單把關。
    if "material_pool_evidence" in evidence:
        try:
            from scripts.material_pool import material_pool_reasons
        except ImportError:
            from material_pool import material_pool_reasons
        reasons.extend(material_pool_reasons(
            evidence.get("material_pool_evidence"),
            line=str(evidence.get("line") or "")))
    # 預算實測/生成指令技巧（Hub §24）：附物件證據時直接複驗
    if "budget_test_evidence" in evidence:
        try:
            from scripts.budget_test_gate import budget_test_reasons
        except ImportError:
            from budget_test_gate import budget_test_reasons
        reasons.extend(budget_test_reasons(
            evidence.get("budget_test_evidence"),
            line=str(evidence.get("line") or "")))
    # 折線圖呈現技巧（Hub §25）：附物件證據時直接複驗；宣告
    # 用了折線（checks.line_chart）卻沒附證據不得繞過（2027-01-02
    # 早上審計：只查附物件者，沒附就全過）
    if checks.get("line_chart") is True and \
            "line_chart_evidence" not in evidence:
        reasons.append("宣告使用折線圖但缺 line_chart_evidence（技巧75-81）")
    if "line_chart_evidence" in evidence:
        try:
            from scripts.line_chart_gate import line_chart_reasons
        except ImportError:
            from line_chart_gate import line_chart_reasons
        reasons.extend(line_chart_reasons(
            evidence.get("line_chart_evidence"),
            line=str(evidence.get("line") or "")))
    # 無意義進度條/假比例條（Hub §26 L64，Mo 2027-01-02 iOS Shorts
    # 「2層防護/2步觸發」進度條教訓）：宣告用進度條/柱圖卻沒附
    # 證據不得繞過；附物件直接複驗，非比例數據用 bar/progress 擋。
    if (checks.get("progress_bar") is True or
            checks.get("bar_chart") is True) and \
            "progress_bar_evidence" not in evidence:
        reasons.append("宣告使用進度條/柱圖但缺 progress_bar_evidence（§26 L64）")
    if "progress_bar_evidence" in evidence:
        try:
            from scripts.progress_bar_gate import progress_bar_reasons
        except ImportError:
            from progress_bar_gate import progress_bar_reasons
        reasons.extend(progress_bar_reasons(
            evidence.get("progress_bar_evidence"),
            line=str(evidence.get("line") or "")))
    # 素材標示四分法（Hub §29 技巧88）：宣告卻沒附證據不得繞過
    if checks.get("material_label") is True and \
            "material_label_evidence" not in evidence:
        reasons.append("宣告素材標示檢查但缺 material_label_evidence（§29）")
    if "material_label_evidence" in evidence:
        try:
            from scripts.material_label_gate import material_label_reasons
        except ImportError:
            from material_label_gate import material_label_reasons
        reasons.extend(material_label_reasons(
            evidence.get("material_label_evidence"),
            line=str(evidence.get("line") or "")))
    # B-roll獨立技巧（Hub §30）：宣告卻沒附證據不得繞過
    if checks.get("broll") is True and "broll_evidence" not in evidence:
        reasons.append("宣告B-roll檢查但缺 broll_evidence（§30）")
    if "broll_evidence" in evidence:
        try:
            from scripts.broll_gate import broll_reasons
        except ImportError:
            from broll_gate import broll_reasons
        reasons.extend(broll_reasons(
            evidence.get("broll_evidence"),
            line=str(evidence.get("line") or "")))
    # 敘事技巧（Hub §32）：宣告卻沒附證據不得繞過
    if checks.get("gap_narrative") is True and "gap_narrative_evidence" not in evidence:
        reasons.append("宣告敘事檢查但缺 gap_narrative_evidence（§32）")
    if "gap_narrative_evidence" in evidence:
        try:
            from scripts.narrative_gate import narrative_reasons
        except ImportError:
            from narrative_gate import narrative_reasons
        reasons.extend(narrative_reasons(
            evidence.get("gap_narrative_evidence"),
            line=str(evidence.get("line") or "")))
    # 說故事技巧（Hub §33）：宣告卻沒附證據不得繞過
    if checks.get("story") is True and "story_evidence" not in evidence:
        reasons.append("宣告說故事檢查但缺 story_evidence（§33）")
    if "story_evidence" in evidence:
        try:
            from scripts.story_gate import story_reasons
        except ImportError:
            from story_gate import story_reasons
        reasons.extend(story_reasons(
            evidence.get("story_evidence"),
            line=str(evidence.get("line") or "")))
    if checks.get("layout_occlusion") is True and "layout_evidence" not in evidence:
        reasons.append("宣告版面遮擋檢查但缺 layout_evidence（§34）")
    if "layout_evidence" in evidence:
        try:
            from scripts.layout_occlusion_gate import layout_occlusion_reasons
        except ImportError:
            from layout_occlusion_gate import layout_occlusion_reasons
        reasons.extend(layout_occlusion_reasons(evidence.get("layout_evidence"), line=str(evidence.get("line") or "")))
    missing = [k for k in REQUIRED_CHECKS if checks.get(k) is not True]
    if missing:
        reasons.append("品質檢查未全過：" + ",".join(missing))
    return reasons

def assert_quality(evidence):
    reasons = quality_gate_reasons(evidence)
    if reasons:
        raise RuntimeError("[Quality Gate] " + "；".join(reasons))
