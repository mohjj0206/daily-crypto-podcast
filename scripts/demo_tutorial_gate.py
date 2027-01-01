"""實測教學／解說技巧閘門（Mo 2027-01-01 14:54 指示學習）。

來源影片：科技兔《【AI教學】Muse Video 2 完整攻略：給我12分鐘，
讓你完全搞懂 Meta AI 影片生成模型 Muse Video 2 是什麼、怎麼用！》
https://youtu.be/S2zprmrzxXs（11:19，2026-12-19 發布；2027-01-01
查核時約 80,202 觀看、訂閱約 7,850）。人工字幕逐字稿 272 句＋
每約 60 秒抽幀＋縮圖實際看過。只學結構手法，內容、台詞、素材
一律自創查證（模仿風格、內容自創；營利真實性 Hub §18 不變）。

學到的技巧（TECHNIQUES 登錄 61-67，技巧庫只增不刪；41-48 管
判決/成本、49-55 管案例敘事、56-60 管神話崩塌，本模組管實測
教學/解說型的證明方式）：
61. 成品先行＋矛盾問句：0-10 秒先秀成品/結果（AI 夜市全幅），
    立刻揭露它怎麼來的（中文打字一分鐘生成、不是實拍），
    35 秒內丟矛盾（兩榜第一卻只有 720p）收成核心問句，
    60 秒內給議程地圖。先給證據再講原理，不先講定義。
62. 議程地圖＋進度指示：開頭列 3-6 個問句型議程（是什麼/
    怎麼用/限制/比較），每章畫面右上進度膠囊標示目前第幾項，
    章節標題用問句。長片觀眾隨時知道看到哪、還剩什麼。
63. 主張-實測-瑕疵三段：每個大主張後立刻自己實測（改圍裙
    藍色），並主動揭露瑕疵（招牌位置/長相都變了＝其實是
    重做一支很像的；小招牌錯字、地瓜球方塊）。素材標來源
    （官方示範/自己實測）。只講好處不講瑕疵＝業配感，不合格。
64. 口訣公式＋立即套用＋結尾重述：把方法收成 3-6 格口訣
    （誰、在哪裡、做什麼、鏡頭怎麼動、聽到什麼），立刻用
    自己的例子逐格套一遍，結尾逐字重述。觀眾帶走的是一句
    能直接用的公式，不是散列知識。
65. 排名/數據方法邊界：引用排行榜/評分時同時講方法（盲測
    二選一）、樣本（比的是 10 秒影片）、日期與暫定性
    （12 月中、分數暫定、名次會變）。只報名次不報方法＝
    誤導，違反事實查證。
66. 比較表只留決策列＋未知明標：跟競品比只列觀眾決策需要
    的列（一次最長/固定角色/改影片），做不到明標、查不到
    明寫未知（Kling 不在排行榜上、贏不贏還不知道），不得
    留白或填 0 假裝有數據；附來源與日期。
67. 個人判斷標籤分離＋時間承諾兌現：事實與個人理解分開標
    （「我個人理解是…」「我自己覺得最有意思的是…」），
    判斷放在證據之後；標題若承諾時間（給我 12 分鐘），
    實際片長不得超過承諾（11:19 兌現），承諾即合約。

不學/不適合（寫明理由，防誤學）：
- 說明欄開頭業配連結（Edimakor 下載/買一送一）排在內容
  說明之前：本頻道說明欄第一行留主片/來源，合作/推廣
  須揭露且不得喧賓奪主（§18）。
- 「完全搞懂」式絕對承諾：標題可學時間承諾，絕對化保證
  與 §18 防煽情衝突，改衝突數字＋判決（41）。
- 官方示範素材佔大比例：教學片可用官方示範並標來源，
  但本頻道原創評論須過半（§18 第 3 條），實測比例要高於
  轉述官方。
- 結尾按讚訂閱罐頭：維持訂閱 CTA 定版（自然帶、扣主題）。

各線套用（不混型態）：
- 比特汪開講/喵懂/新手/好書（教學解說型）：61-67 整套適用，
  下一支起證據附 demo_tutorial_evidence。
- 防詐：61 成品先行＝真截圖先行、63 主張-實測-瑕疵＝判別
  步驟實測＋邊界、64 口訣＝判別口訣；62/65/66 視題目。
- 週報/底部/名人/Shorts：選用，附證據就驗；65 排名方法
  邊界凡引用排名/評分一律適用（底部六燈、ETF 排名同理）。

證據 schema（quality_gate demo_tutorial_evidence 物件）：
{"line": "bitdog|meow|book|beginner|anti_scam|weekly|bottom|celebrity|shorts",
 "title": "標題", "duration_sec": 679,
 "demo_open": {"result_first_sec": 3, "how_made_reveal": "怎麼來的揭露句",
   "paradox_question": "矛盾核心問句？", "paradox_at_sec": 27,
   "agenda_at_sec": 35},
 "agenda": {"items": ["是什麼？", "怎麼用？", "有什麼限制？"],
   "progress_tracker": true, "chapters_question_form": true},
 "claim_tests": [{"claim": "大主張", "test": "自己實測怎麼做",
   "flaw_or_limit": "主動揭露的瑕疵/限制", "source_label": "自己實測"}],
 "mnemonic": {"formula": "誰、在哪裡、做什麼、鏡頭怎麼動、聽到什麼",
   "slots": ["誰", "在哪裡", "做什麼", "鏡頭怎麼動", "聽到什麼"],
   "applied_example": "逐格套用自己的例子一句",
   "repeated_at_end": true},
 "mnemonic_exemption": "無口訣題目豁免理由（與 mnemonic 擇一）",
 "ranking_claim": true,
 "ranking_method": {"method": "盲測二選一", "sample": "10秒影片",
   "date": "2026-12", "boundary": "分數暫定、名次會變"},
 "comparison_claim": true,
 "comparison": {"rows": [{"criterion": "一次最長",
     "values": {"A": "30秒", "B": "未知"}}],
   "source_date": "官方規格 2026-12-19 查核"},
 "verdict_label": {"personal_verdict": "我個人理解是…",
   "labelled_as_opinion": true, "after_evidence": true}}
長片 claim_tests>=3、Shorts>=1；agenda 3-6 項且問句型；
mnemonic slots 3-6 且每格出現在 formula 與 applied_example。
ranking_claim/comparison_claim 為 true 時對應物件必填。
標題含「N分鐘」承諾時 duration_sec <= N*60。
缺項 fail-closed 擋公開（附證據時複驗）。
"""
import re

TECHNIQUES = (
    (61, "成品先行＋矛盾問句"),
    (62, "議程地圖＋進度指示"),
    (63, "主張-實測-瑕疵三段"),
    (64, "口訣公式＋立即套用＋結尾重述"),
    (65, "排名/數據方法邊界"),
    (66, "比較表只留決策列＋未知明標"),
    (67, "個人判斷標籤分離＋時間承諾兌現"),
)

_LONG_LINES = ("bitdog", "meow", "book", "beginner", "anti_scam",
               "weekly", "bottom", "celebrity", "daily")


def _text(v):
    return str(v or "").strip()


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def demo_tutorial_reasons(evidence, line=""):
    if not isinstance(evidence, dict):
        return ["缺實測教學證據 demo_tutorial_evidence（技巧61-67）"]
    reasons = []
    eff_line = _text(line) or _text(evidence.get("line"))
    is_short = eff_line == "shorts"

    # 61 成品先行＋矛盾問句
    demo = evidence.get("demo_open") or {}
    if not isinstance(demo, dict):
        demo = {}
    first = _num(demo.get("result_first_sec"))
    if first is None or first > 10:
        reasons.append("成品先行缺失：result_first_sec 須 <=10 秒先秀成品/結果（61）")
    if not _text(demo.get("how_made_reveal")):
        reasons.append("成品先行缺 how_made_reveal：揭露成品怎麼來的（61）")
    if "？" not in _text(demo.get("paradox_question")) and "?" not in _text(demo.get("paradox_question")):
        reasons.append("矛盾核心問句 paradox_question 須為問句（61）")
    paradox_at = _num(demo.get("paradox_at_sec"))
    if paradox_at is None or paradox_at > 35:
        reasons.append("矛盾問句須在 35 秒內出現 paradox_at_sec（61）")
    agenda_at = _num(demo.get("agenda_at_sec"))
    if not is_short and (agenda_at is None or agenda_at > 60):
        reasons.append("議程地圖須在 60 秒內出現 agenda_at_sec（61/62）")

    # 62 議程地圖＋進度指示
    agenda = evidence.get("agenda") or {}
    if not isinstance(agenda, dict):
        agenda = {}
    items = agenda.get("items") or []
    if not is_short:
        if not (3 <= len(items) <= 6):
            reasons.append("議程地圖 items 須 3-6 項（62）")
        if items and not all(("？" in _text(i) or "?" in _text(i)) for i in items):
            reasons.append("議程項目須為問句型（62）")
        if agenda.get("progress_tracker") is not True:
            reasons.append("缺進度指示 progress_tracker：每章標示目前第幾項（62）")
        if agenda.get("chapters_question_form") is not True:
            reasons.append("章節標題須問句型 chapters_question_form（62）")

    # 63 主張-實測-瑕疵三段
    tests = evidence.get("claim_tests") or []
    need = 1 if is_short else 3
    if len(tests) < need:
        reasons.append(f"主張-實測-瑕疵 claim_tests 須 >={need} 組（63）")
    for idx, t in enumerate(tests):
        if not isinstance(t, dict):
            reasons.append(f"claim_tests[{idx}] 須為物件（63）")
            continue
        for key in ("claim", "test", "flaw_or_limit", "source_label"):
            if not _text(t.get(key)):
                reasons.append(f"claim_tests[{idx}] 缺 {key}（63 主張/實測/瑕疵/來源標示）")

    # 64 口訣公式
    mnemonic = evidence.get("mnemonic")
    if mnemonic is None:
        if not _text(evidence.get("mnemonic_exemption")):
            reasons.append("缺口訣公式 mnemonic 或豁免理由 mnemonic_exemption（64）")
    elif isinstance(mnemonic, dict):
        formula = _text(mnemonic.get("formula"))
        slots = mnemonic.get("slots") or []
        applied = _text(mnemonic.get("applied_example"))
        if not (3 <= len(slots) <= 6):
            reasons.append("口訣 slots 須 3-6 格（64）")
        for s in slots:
            if _text(s) not in formula:
                reasons.append(f"口訣格「{_text(s)}」未出現在 formula（64）")
            if _text(s) not in applied:
                reasons.append(f"口訣格「{_text(s)}」未在 applied_example 逐格套用（64）")
        if mnemonic.get("repeated_at_end") is not True:
            reasons.append("口訣須結尾逐字重述 repeated_at_end（64）")
    else:
        reasons.append("mnemonic 須為物件（64）")

    # 65 排名/數據方法邊界
    if evidence.get("ranking_claim") is True:
        rm = evidence.get("ranking_method") or {}
        if not isinstance(rm, dict):
            rm = {}
        for key in ("method", "sample", "date", "boundary"):
            if not _text(rm.get(key)):
                reasons.append(f"引用排名須附 ranking_method.{key}（65 方法/樣本/日期/邊界）")
    elif evidence.get("ranking_claim") is not False:
        reasons.append("須明示 ranking_claim true/false，不得空白跳過（65）")

    # 66 比較表決策列＋未知明標
    if evidence.get("comparison_claim") is True:
        comp = evidence.get("comparison") or {}
        if not isinstance(comp, dict):
            comp = {}
        rows = comp.get("rows") or []
        if not rows:
            reasons.append("比較表 rows 不得為空（66）")
        for idx, row in enumerate(rows):
            if not isinstance(row, dict) or not _text(row.get("criterion")):
                reasons.append(f"comparison.rows[{idx}] 缺決策列 criterion（66）")
                continue
            values = row.get("values") or {}
            if not isinstance(values, dict) or len(values) < 2:
                reasons.append(f"comparison.rows[{idx}] values 須 >=2 個對象（66）")
                continue
            for name, val in values.items():
                if not _text(val):
                    reasons.append(
                        f"comparison.rows[{idx}]「{name}」不得留白，查不到明寫未知（66）")
        if not _text(comp.get("source_date")):
            reasons.append("比較表須附 source_date 來源與查核日期（66）")
    elif evidence.get("comparison_claim") is not False:
        reasons.append("須明示 comparison_claim true/false，不得空白跳過（66）")

    # 67 個人判斷標籤＋時間承諾
    verdict = evidence.get("verdict_label") or {}
    if not isinstance(verdict, dict):
        verdict = {}
    if not _text(verdict.get("personal_verdict")):
        reasons.append("缺個人判斷 personal_verdict（67）")
    if verdict.get("labelled_as_opinion") is not True:
        reasons.append("個人判斷須標籤為個人理解/覺得，與事實分離（67）")
    if verdict.get("after_evidence") is not True:
        reasons.append("個人判斷須放在證據之後 after_evidence（67）")
    title = _text(evidence.get("title"))
    m = re.search(r"(\d+(?:\.\d+)?)\s*分鐘", title)
    if m:
        promised = float(m.group(1)) * 60
        duration = _num(evidence.get("duration_sec"))
        if duration is None:
            reasons.append("標題有時間承諾，證據須附 duration_sec 驗兌現（67）")
        elif duration > promised:
            reasons.append(
                f"標題承諾 {m.group(1)} 分鐘但片長 {duration:g} 秒超承諾（67）")
    return reasons


def assert_demo_tutorial(evidence, line=""):
    reasons = demo_tutorial_reasons(evidence, line=line)
    if reasons:
        raise RuntimeError("[Demo Tutorial Gate] " + "；".join(reasons))
