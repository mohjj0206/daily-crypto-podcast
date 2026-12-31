"""敘述／簡報／主題突顯技巧閘門（Mo 2027-01-01 01:27 指示）。

來源影片：便便Master《51 萬顆星我叫你別裝？2026 GitHub 最紅 30 個
新專案，只有 9 個值得先裝》https://youtu.be/mTKxHp2ychA （34:05，
2026-12-31 發布）。只學敘述結構與簡報手法，不抄內容、台詞、專案清單；
畫面版型未逐幀取樣，不臆測其視覺參數。Mo 原話大意：技巧包含內容
陳述、簡報技巧、如何突顯主題，能學的都學，尤其敘述故事的技巧；
點閱率高一定有道理。

學到的八個技巧（TECHNIQUES 登錄，技巧庫只增不刪）：
41. 標題衝突數字＋反直覺判決＋範圍/兌現數（51萬顆星 vs 別裝、
    30 個裡只有 9 個）：好奇缺口被量化，標題本身就是結論預告。
42. 三級判決章（先裝／玩玩看／先放著）：每段給明確判決而非資訊
    羅列，作者是過濾器不是搬運工；微型兌現迴圈撐長片續看。
43. 排名反轉敘事（前 5 名 4 個先放著、值得的反而排名靠後）：
    倒數/反轉製造「越看越意外」，開頭先顛覆觀眾預設判準。
44. 親測標示（17 個親自跑過、13 個沒有）：逐段標示親自查證或
    僅引用，誠實邊界本身是信任與點閱理由。
45. 每段固定節拍（是什麼→生活場景→代價→注意事項→判決章）：
    節奏可預期、認知負荷低，章節標籤讓長片可跳看。
46. 成本帳＋負面清單（時間/錢/毅力/證據強度逐項算、「哪些錢
    不用花」、每天省 10 分鐘＝一年約 60 小時）：好處與代價都量化。
47. 一次一個＋重疊只留一個（決策規則而非清單堆疊）：給觀眾
    執行順序與取捨規則，不給選擇過載。
48. 只選一個收尾（依觀眾類型分流的強制選擇）：結尾不總結全部，
    給「只做一件事」的記憶點與行動。

套用到本頻道（各線取適用子集，不混型態）：
- 週報：新聞三級判決（跟你錢包有關／先觀察／不用理）、最大條
  新聞反而最不重要的反轉開頭、只記一件事收尾。
- 底部訊號：六燈本就是判決章，補親測標示（數據親自查證日期）、
  成本帳（分批的資金/時間代價）、只看一顆燈收尾。
- 防詐：判別句即判決章，補負面清單（不用點、不用回、不用裝）、
  生活場景錨定、注意事項就地講不放附錄。
- 好書/喵懂/比特汪：每章固定節拍、親測/僅引用標示、成本帳。
- Shorts：標題衝突數字＋反直覺判決、單一判決章、只記一件事。

證據 schema（quality_gate storytelling_evidence 物件）：
{"thesis": "一句主題判準（<=40字，全片每段用它判決）",
 "title": {"conflict": "衝突數字/事實", "verdict": "反直覺判決",
           "scope": 30, "payoff": 9},
 "segments": [{"name": "...", "verdict": "先做|先觀察|先跳過",
   "tested": "親自查證|僅引用", "scene": "生活場景一句",
   "cost": "時間/錢/風險代價（含數字）", "caveat": "就地注意事項"}],
 "negative_list": ["不用做什麼", ...],
 "single_choice": {"audience": "觀眾類型", "pick": "只做這一件",
                   "reason": "為什麼"},
 "quantified": "好處或代價的量化句（含數字）",
 "inversion": "反轉句（最大/最熱門反而…）或 null（Shorts 可免）"}
長片 segments>=3 且判決至少兩級（全同級＝沒有過濾，不合格）；
Shorts segments>=1。缺項 fail-closed 擋公開。
"""
import re

VERDICTS = ("先做", "先觀察", "先跳過",
            "先裝", "玩玩看", "先放著",
            "跟你有關", "不用理", "值得注意", "先別碰")
TESTED_LABELS = ("親自查證", "親自跑過", "親自試過", "僅引用", "未親測")

TECHNIQUES = (
    {"id": 41, "name": "標題衝突數字＋反直覺判決＋範圍兌現數",
     "how": "標題同時給衝突數字、與常識相反的判決、總範圍與兌現數",
     "lines": ("weekly", "bottom", "anti_scam", "book", "shorts", "meow", "bitdog")},
    {"id": 42, "name": "三級判決章",
     "how": "每段結尾給明確判決（先做/先觀察/先跳過），不只羅列資訊",
     "lines": ("weekly", "bottom", "anti_scam", "book", "shorts")},
    {"id": 43, "name": "排名反轉敘事",
     "how": "最熱門/最大條反而先跳過、值得的在後面，顛覆預設判準",
     "lines": ("weekly", "bottom", "book", "meow", "bitdog")},
    {"id": 44, "name": "親測標示",
     "how": "逐段標示親自查證或僅引用，未親測明說",
     "lines": ("weekly", "bottom", "anti_scam", "book", "meow", "bitdog", "shorts")},
    {"id": 45, "name": "每段固定節拍",
     "how": "是什麼→生活場景→代價→注意事項→判決章，章節標籤可跳看",
     "lines": ("weekly", "bottom", "anti_scam", "book", "meow", "bitdog")},
    {"id": 46, "name": "成本帳＋負面清單",
     "how": "時間/錢/風險逐項算並量化好處，明列不用做什麼",
     "lines": ("weekly", "bottom", "anti_scam", "book", "shorts")},
    {"id": 47, "name": "一次一個＋重疊只留一個",
     "how": "給執行順序與取捨規則，不堆清單造成選擇過載",
     "lines": ("weekly", "anti_scam", "book", "meow")},
    {"id": 48, "name": "只選一個收尾",
     "how": "依觀眾類型分流，結尾只給一件要做的事當記憶點",
     "lines": ("weekly", "bottom", "anti_scam", "book", "shorts", "meow", "bitdog")},
)

STORYTELLING_RULE = (
    "敘述簡報主題技巧（學 mTKxHp2ychA，Hub §19）：標題衝突數字＋"
    "反直覺判決＋範圍/兌現數；全片一句主題判準，每段用它判決；"
    "每段固定節拍（是什麼→生活場景→代價→注意事項就地講→三級"
    "判決章先做/先觀察/先跳過）；逐段標示親自查證或僅引用；"
    "成本帳量化＋負面清單（不用做什麼）；長片要有反轉（最大條"
    "反而先跳過之類）；結尾只選一個（依觀眾類型只給一件事）。"
    "只學結構手法，內容台詞一律自創。"
)


def _has_number(text):
    return bool(re.search(r"\d", str(text or "")))


def storytelling_reasons(evidence, line=""):
    """回傳不合格理由清單；空清單＝通過。evidence 見模組 docstring。"""
    if not isinstance(evidence, dict) or not evidence:
        return ["缺敘述技巧證據 storytelling_evidence（Hub §19）"]
    reasons = []
    thesis = str(evidence.get("thesis") or "").strip()
    if not thesis:
        reasons.append("缺一句主題判準 thesis（全片每段用它判決）")
    elif len(thesis) > 40:
        reasons.append("主題判準 thesis 超過 40 字，不夠一句話")
    title = evidence.get("title") or {}
    if not isinstance(title, dict) or not str(title.get("conflict") or "").strip():
        reasons.append("標題缺衝突數字/事實 conflict")
    if not isinstance(title, dict) or not str(title.get("verdict") or "").strip():
        reasons.append("標題缺反直覺判決 verdict（只描述不判決不合格）")
    is_shorts = line == "shorts" or evidence.get("line") == "shorts"
    segments = evidence.get("segments") or []
    if not isinstance(segments, list) or len(segments) < (1 if is_shorts else 3):
        reasons.append("段落 segments 不足（長片>=3、Shorts>=1）")
        segments = segments if isinstance(segments, list) else []
    verdicts = []
    for i, seg in enumerate(segments, 1):
        if not isinstance(seg, dict):
            reasons.append(f"第{i}段不是物件")
            continue
        v = str(seg.get("verdict") or "").strip()
        if v not in VERDICTS:
            reasons.append(f"第{i}段缺三級判決章 verdict（先做/先觀察/先跳過）")
        else:
            verdicts.append(v)
        if str(seg.get("tested") or "").strip() not in TESTED_LABELS:
            reasons.append(f"第{i}段缺親測標示 tested（親自查證/僅引用）")
        if not str(seg.get("scene") or "").strip():
            reasons.append(f"第{i}段缺生活場景錨定 scene")
        if not _has_number(seg.get("cost")):
            reasons.append(f"第{i}段成本帳 cost 缺數字（時間/錢/風險量化）")
        if not str(seg.get("caveat") or "").strip():
            reasons.append(f"第{i}段缺就地注意事項 caveat")
    if not is_shorts and len(set(verdicts)) < 2:
        reasons.append("判決全同級＝沒有過濾（至少兩級，先做與先跳過並存）")
    neg = evidence.get("negative_list") or []
    if not isinstance(neg, list) or not [x for x in neg if str(x).strip()]:
        reasons.append("缺負面清單 negative_list（明列不用做什麼）")
    sc = evidence.get("single_choice") or {}
    if not isinstance(sc, dict) or not str(sc.get("pick") or "").strip():
        reasons.append("缺只選一個收尾 single_choice.pick")
    if not _has_number(evidence.get("quantified")):
        reasons.append("缺量化句 quantified（好處/代價換算成數字）")
    if not is_shorts and not str(evidence.get("inversion") or "").strip():
        reasons.append("長片缺反轉句 inversion（最大/最熱門反而…）")
    return reasons


def assert_storytelling(evidence, line=""):
    reasons = storytelling_reasons(evidence, line=line)
    if reasons:
        raise RuntimeError("[Storytelling Gate] " + "；".join(reasons))
