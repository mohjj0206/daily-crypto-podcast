"""預算實測／生成指令技巧閘門（Mo 2027-01-01 18:25 指示學習）。

來源影片：可波 AI 白話《AI 影片第一名 Meta Muse，免費到底給多少？
實際做到上限，老實告訴你》https://youtu.be/KdjZRGIBYyA（10:06，
2026-12-25 發布；2027-01-01 查核約 28,271 觀看、訂閱約 14,700，
觀看/訂閱比約 1.9）。人工字幕逐字稿 277 句全讀＋分鏡圖取樣＋
縮圖實際看過；影片檔下載受限，未逐幀聽完整片，版型參數不臆測。
只學結構手法，內容、台詞、素材一律自創查證（模仿風格、內容自創；
營利真實性 Hub §18 不變）。與 §22 技巧 61-67 互補：61-67 管實測
教學證明方式，本模組管「有限預算下實測＋生成指令工程」。

學到的技巧（TECHNIQUES 登錄 68-74，技巧庫只增不刪）：
68. 預算存款帳本貫穿：把有限額度講成一筆存款（每週約 120 秒），
    每做完一支就扣一筆、畫面秀餘額（120→110→80→38），重做成本
    一起扣；先講清楚計算邊界（練習丟掉的用了兩個帳號、只算成品
    那一輪）。抽象額度變成觀眾跟得住的帳，留存靠「還剩多少」。
69. 上限實測法：官方沒公布的數字不猜，做到上限為止（第 23 支跳
    「已達到每週影片生成上限」、總計 121 秒），秀上限畫面、標明
    是自己量出來的、與他人實測交叉對照；並警告官方用量儀表會
    誤導（被擋時顯示才用六成多，因聊天做圖混算），教觀眾自己記帳。
70. 秒數分鏡指令：生成指令照秒數寫（0-2/2-4/4-7/7-10 秒），
    一小段只放一件大事，最想要的畫面寫最細；抽象形容詞（很帥）
    等於讓模型自己猜，禁用。
71. 先圖後片＋改圖先寫不動：貴的生成（影片）前先用便宜的（圖）
    迭代到滿意；改圖先寫哪裡不要動（臉/髮型/衣服/姿勢保持不變）、
    再寫哪裡要改；多張參考圖逐張指派管什麼（人與畫風照海報、
    商品照另外兩張）。
72. 一句台詞一鏡頭＋連戲三顧：對話拆成一句一鏡（七支接成一支），
    哪句不好只重做那句；連戲顧長相（角色圖＋前鏡截圖附上）、
    眼神（寫頭轉向畫面左/右，不寫看著不在畫面裡的人）、語氣與
    聲音規格每鏡重寫（中年大叔、偏低沙啞、講完閉嘴）。
73. 失敗版公開對照＋取捨判決：主動秀丟掉的版本（草莓連葉包進
    大福、眼神看錯邊、借錢用吼的），逐條寫哪幾秒哪裡不對、
    怎麼改；做不到位但畫面順、看得懂就接受省預算給下一支，
    取捨理由講明，不假裝一次到位。
74. 情境錨定取代抽象形容＋用途分流收尾：語氣不用「自然一點」，
    給具體情境（很隨口很小聲、像跟朋友要一根菸）；結尾依用途
    分流三條公式（熱鬧照秒數寫／賣東西先改圖／講故事一句一鏡）
    ＋同指令 A/B 換家實測建議，不總結全部。

不學/不適合（寫明理由，防誤學）：
- 開頭 33 秒後「先幫我按個訂閱」：訂閱 CTA 定版不變（長片在
  第一個小回報兌現後、扣主題自然帶），不學先要訂閱。
- 結尾按讚訂閱罐頭＋接著看導流佔尾段：維持 CTA 定版與只選
  一個收尾（48）。
- 官方/他人示範片段（飛鼠裝、假訪談）佔比：可用並標來源，
  原創實測須過半（§18 第 3 條）；假訪談式 AI 人物不得冒充真人，
  本頻道人物一律標示 AI/合成。
- 價格換算（669 元起）無日期來源標示：報價須附查核日期與
  方案邊界（65/66 延伸），官方未公布額度不得推測付費額度。

各線套用（不混型態）：
- 比特汪/喵懂/新手/好書（教學解說型）：68-74 整套適用，
  下一支起證據附 budget_test_evidence。
- 防詐：69 上限實測＝判別步驟做到哪一步會被擋、73 失敗版
  對照＝詐騙畫面 vs 官方畫面逐條對照、74 情境錨定判別句。
- 週報/底部/名人/Shorts：選用，附證據就驗；68 預算帳本適用
  任何「有限資源」題（額度/次數/時間），69 適用官方未公布
  數字時（標實測、秀證據、不猜）。

證據 schema（quality_gate budget_test_evidence 物件）：
{"line": "bitdog|meow|book|beginner|anti_scam|weekly|bottom|celebrity|shorts",
 "budget_ledger": {"total": 120, "unit": "秒",
   "entries": [{"label": "動作片", "cost": 10, "balance_after": 110},
               {"label": "廣告含重做", "cost": 30, "balance_after": 80}],
   "counting_boundary": "只算成品那一輪，練習用了兩個帳號先講明",
   "redo_cost_included": true},
 "limit_test": {"official_undisclosed": true,
   "measured_total": 121, "limit_screen_shown": true,
   "labelled_as_measured": true, "cross_check": "他人實測差不多",
   "meter_warning": "官方用量混算會誤導，自己記帳"},
 "limit_test_exemption": "無上限實測題豁免理由（與 limit_test 擇一）",
 "second_by_second": [{"range": "0-2秒", "event": "閃過第一拳踢飛"},
                      {"range": "2-4秒", "event": "過肩摔"}],
 "image_first": {"cheap_first": "先做圖改到滿意再做影片",
   "preserve_list": ["臉", "髮型", "衣服", "姿勢"],
   "change_list": ["背景條紋", "補紅豆沙"],
   "reference_roles": [{"image": "海報", "controls": "人與畫風"},
                       {"image": "商品照", "controls": "商品長相"}]},
 "one_line_one_shot": {"shots": 7, "character_refs": true,
   "gaze_screen_direction": true, "voice_spec_repeated": true,
   "mouth_close": true},
 "one_line_exemption": "無對話題豁免理由（與 one_line_one_shot 擇一）",
 "failure_showcase": [{"discarded": "草莓連葉包進大福",
   "pinpoint": "哪幾秒哪裡不對逐條寫", "fix": "第二支怎麼改",
   "tradeoff_verdict": "接受或重做與理由"}],
 "scenario_anchor": {"abstract_banned": "自然一點",
   "scenario": "很隨口很小聲，像跟朋友要一根菸"},
 "use_case_ending": [{"use": "想做熱鬧畫面", "formula": "照秒數寫"},
                     {"use": "想賣東西", "formula": "先把圖改到滿意"},
                     {"use": "想講故事", "formula": "一句台詞一鏡頭"}]}
長片 failure_showcase>=2、use_case_ending>=2、second_by_second>=3；
Shorts 各 >=1。budget_ledger 帳目須算術正確（total-累計cost=
balance_after）。缺項 fail-closed 擋公開（附證據時複驗）。
"""

TECHNIQUES = (
    (68, "預算存款帳本貫穿"),
    (69, "上限實測法"),
    (70, "秒數分鏡指令"),
    (71, "先圖後片＋改圖先寫不動"),
    (72, "一句台詞一鏡頭＋連戲三顧"),
    (73, "失敗版公開對照＋取捨判決"),
    (74, "情境錨定取代抽象形容＋用途分流收尾"),
)


def _text(v):
    return str(v or "").strip()


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def budget_test_reasons(evidence, line=""):
    if not isinstance(evidence, dict):
        return ["缺預算實測證據 budget_test_evidence（技巧68-74）"]
    reasons = []
    eff_line = _text(line) or _text(evidence.get("line"))
    is_short = eff_line == "shorts"

    # 68 預算存款帳本
    ledger = evidence.get("budget_ledger") or {}
    if not isinstance(ledger, dict):
        ledger = {}
    total = _num(ledger.get("total"))
    entries = ledger.get("entries") or []
    if total is None or total <= 0:
        reasons.append("預算帳本缺 total：有限額度先講總量（68）")
    if not _text(ledger.get("unit")):
        reasons.append("預算帳本缺 unit（秒/次/元）（68）")
    if len(entries) < (1 if is_short else 2):
        reasons.append("預算帳本 entries 須逐支扣帳秀餘額（68）")
    if total is not None:
        running = total
        for idx, e in enumerate(entries):
            if not isinstance(e, dict):
                reasons.append(f"budget_ledger.entries[{idx}] 須為物件（68）")
                continue
            cost = _num(e.get("cost"))
            bal = _num(e.get("balance_after"))
            if cost is None or bal is None or not _text(e.get("label")):
                reasons.append(
                    f"budget_ledger.entries[{idx}] 缺 label/cost/balance_after（68）")
                continue
            running -= cost
            if abs(running - bal) > 0.01:
                reasons.append(
                    f"預算帳本算術錯誤 entries[{idx}]：餘額應為 {running:g} 非 {bal:g}（68）")
    if not _text(ledger.get("counting_boundary")):
        reasons.append("預算帳本缺 counting_boundary：先講清楚算哪一輪、練習成本（68）")
    if ledger.get("redo_cost_included") is not True:
        reasons.append("重做成本須一起扣 redo_cost_included（68）")

    # 69 上限實測法
    limit = evidence.get("limit_test")
    if limit is None:
        if not _text(evidence.get("limit_test_exemption")):
            reasons.append("缺上限實測 limit_test 或豁免理由 limit_test_exemption（69）")
    elif isinstance(limit, dict):
        if limit.get("official_undisclosed") is not True:
            reasons.append("上限實測須明示官方未公布 official_undisclosed，不猜數字（69）")
        if _num(limit.get("measured_total")) is None:
            reasons.append("上限實測缺 measured_total 自己量出的總量（69）")
        if limit.get("limit_screen_shown") is not True:
            reasons.append("上限實測須秀上限畫面 limit_screen_shown（69）")
        if limit.get("labelled_as_measured") is not True:
            reasons.append("實測數字須標明是自己量出來的 labelled_as_measured（69）")
        if not _text(limit.get("cross_check")):
            reasons.append("上限實測缺 cross_check 與他人/他源交叉對照（69）")
        if not _text(limit.get("meter_warning")):
            reasons.append("缺 meter_warning：官方用量儀表誤導警告與自己記帳（69）")
    else:
        reasons.append("limit_test 須為物件（69）")

    # 70 秒數分鏡指令
    beats = evidence.get("second_by_second") or []
    if len(beats) < (1 if is_short else 3):
        reasons.append("秒數分鏡 second_by_second 須逐段列秒數範圍（70）")
    for idx, b in enumerate(beats):
        if not isinstance(b, dict) or not _text(b.get("range")) \
                or not _text(b.get("event")):
            reasons.append(f"second_by_second[{idx}] 缺 range/event，一段一件大事（70）")

    # 71 先圖後片＋改圖先寫不動
    img = evidence.get("image_first") or {}
    if not isinstance(img, dict):
        img = {}
    if not _text(img.get("cheap_first")):
        reasons.append("缺 cheap_first：貴生成前先用便宜媒介迭代（71）")
    if len(img.get("preserve_list") or []) < 2:
        reasons.append("改圖先寫不動 preserve_list 須 >=2 項（71）")
    if not (img.get("change_list") or []):
        reasons.append("改圖缺 change_list 要改哪裡（71）")
    roles = img.get("reference_roles") or []
    if len(roles) < 2:
        reasons.append("多參考圖須逐張指派 reference_roles >=2（71）")
    for idx, r in enumerate(roles):
        if not isinstance(r, dict) or not _text(r.get("image")) \
                or not _text(r.get("controls")):
            reasons.append(f"reference_roles[{idx}] 缺 image/controls（71）")

    # 72 一句台詞一鏡頭＋連戲三顧
    shots = evidence.get("one_line_one_shot")
    if shots is None:
        if not _text(evidence.get("one_line_exemption")):
            reasons.append("缺一句一鏡 one_line_one_shot 或豁免理由 one_line_exemption（72）")
    elif isinstance(shots, dict):
        if (_num(shots.get("shots")) or 0) < 2:
            reasons.append("一句一鏡 shots 須 >=2 鏡拆分（72）")
        for key, label in (("character_refs", "角色圖＋前鏡截圖連戲"),
                           ("gaze_screen_direction", "眼神寫畫面左右方向"),
                           ("voice_spec_repeated", "聲音規格每鏡重寫"),
                           ("mouth_close", "講完閉嘴")):
            if shots.get(key) is not True:
                reasons.append(f"連戲缺 {key}（{label}）（72）")
    else:
        reasons.append("one_line_one_shot 須為物件（72）")

    # 73 失敗版公開對照＋取捨判決
    fails = evidence.get("failure_showcase") or []
    if len(fails) < (1 if is_short else 2):
        reasons.append("失敗版公開對照 failure_showcase 長片須 >=2 組（73）")
    for idx, f in enumerate(fails):
        if not isinstance(f, dict):
            reasons.append(f"failure_showcase[{idx}] 須為物件（73）")
            continue
        for key in ("discarded", "pinpoint", "fix", "tradeoff_verdict"):
            if not _text(f.get(key)):
                reasons.append(f"failure_showcase[{idx}] 缺 {key}（73 丟掉版/逐條定位/改法/取捨）")

    # 74 情境錨定＋用途分流收尾
    anchor = evidence.get("scenario_anchor") or {}
    if not isinstance(anchor, dict):
        anchor = {}
    if not _text(anchor.get("abstract_banned")) \
            or not _text(anchor.get("scenario")):
        reasons.append("缺情境錨定 scenario_anchor：抽象形容禁用詞＋具體情境（74）")
    ending = evidence.get("use_case_ending") or []
    if len(ending) < (1 if is_short else 2):
        reasons.append("用途分流收尾 use_case_ending 長片須 >=2 條公式（74）")
    for idx, u in enumerate(ending):
        if not isinstance(u, dict) or not _text(u.get("use")) \
                or not _text(u.get("formula")):
            reasons.append(f"use_case_ending[{idx}] 缺 use/formula（74）")

    return reasons


def assert_budget_test(evidence, line=""):
    reasons = budget_test_reasons(evidence, line=line)
    if reasons:
        raise ValueError("預算實測閘門未通過：" + "；".join(reasons))
    return True
