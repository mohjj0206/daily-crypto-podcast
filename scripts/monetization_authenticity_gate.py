"""營利審核／原創真實性閘門（Mo 2026-12-31 明令，凌駕排程與量產）。

背景：Mo 2026-12-31 21:51 CST 給影片 https://youtu.be/Z5EMl1k-5F4
（si 參數略）並明令「這很重要，請務必記在所有規則裡面，製作影片
務必遵守」「因為誤踩我們的頻道就完蛋了」。本閘門把該次指示的
七條寫成 fail-closed 程式檢查，Hub 見
docs/CHANNEL_SOUL_RULES_HUB.md §18。政策敘述本身也須標日期與來源：
本檔規則來源＝Mo 2026-12-31 指示＋上述影片連結；YouTube 官方政策
原文引用時另依 policy_refs 標官方來源、發布/更新日期與查核日期，
不得憑記憶轉述政策、不得把二手影片講法當官方原文。

七條（缺一擋公開）：
1. 營利審核看整個頻道：不是單支過關就好；公開前須做頻道級檢視
   （近集整體是否量產化、每集是否有獨立價值），證據須含檢視集數。
2. 量產太像＝重複內容：與近期集劇本/標題高度相似、內容結構連續
   照抄同一模板，只換數字/名詞，擋。品牌版型固定可以，內容不行。
3. 有授權無轉化不行：第三方素材有授權/可商用仍不夠，必須有實質
   轉化（原創解說、分析、查核、重組敘事）；原創評論占比須過半，
   純搬運/合輯/朗讀他人內容擋。
4. 嚇人煽情、假專家＝高風險：保證獲利、恐慌煽情、未查證專家
   背書擋；引用專家須附可查證身分/來源，免責聲明不能洗白。
5. AI 內容須有原創聲音：自創劇本＋頻道自己的觀點/立場/判別，
   不是單一來源改寫或 AI 量產套版；來源須多元或一手來源＋原創分析。
6. 保留製作證據：劇本、來源、授權、shot plan/專案、逐幕審查證據
   須留存可查（申訴/審核時拿得出來），缺證據擋公開。
7. 政策標日期來源：凡引用平台政策/法規/官方規定，須標來源與
   日期及查核日期；過期未複查（>90 天）擋。
"""
import re
from datetime import date

# 高風險煽情/假專家詞（窄清單：防詐正常警示詞如「詐騙」不擋）
SENSATIONAL_PHRASES = (
    "保證賺", "穩賺不賠", "保證獲利", "必漲", "必賺", "暴富機會",
    "最後機會", "錯過就沒了", "內幕消息", "獨家內幕", "專家保證",
    "保證翻倍", "零風險獲利", "躺著賺", "崩盤倒數", "全完了",
    "你的錢全沒了", "再不跑就來不及",
)
FAKE_EXPERT_RE = re.compile(
    r"(專家|分析師|醫生|律師|教授|大師)(都)?(說|保證|預測|警告|證實)")
SCRIPT_SIMILARITY_MAX = 0.70
TITLE_SIMILARITY_MAX = 0.85
ORIGINAL_COMMENTARY_MIN = 0.50
POLICY_RECHECK_DAYS = 90
CHANNEL_REVIEW_MIN_EPISODES = 5


def _bigrams(text):
    t = re.sub(r"\s+", "", str(text or ""))
    return {t[i:i + 2] for i in range(len(t) - 1)} or ({t} if t else set())


def text_similarity(a, b):
    """字元 bigram Jaccard，0~1。"""
    A, B = _bigrams(a), _bigrams(b)
    if not A or not B:
        return 0.0
    return len(A & B) / len(A | B)


def _parse_date(v):
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def monetization_reasons(evidence, title="", script="", today=None):
    """回傳擋公開理由清單；空清單＝通過。evidence schema 見 Hub §18。"""
    today = today or date.today()
    if not isinstance(evidence, dict) or not evidence:
        return ["缺營利審核/原創真實性證據（頻道級檢視+原創+轉化+製作證據，Hub §18）"]
    r = []

    # 1. 頻道級檢視（營利審核看整個頻道）
    ch = evidence.get("channel_review") or {}
    try:
        n = int(ch.get("reviewed_episode_count") or 0)
    except (TypeError, ValueError):
        n = 0
    if n < CHANNEL_REVIEW_MIN_EPISODES and ch.get("reviewed_all_existing") is not True:
        r.append(f"頻道級檢視不足：須檢視近期至少 {CHANNEL_REVIEW_MIN_EPISODES} 集整體"
                 "（或全頻道既有集），營利審核看整個頻道不是單支")
    if ch.get("distinct_value_confirmed") is not True:
        r.append("頻道級檢視未確認每集獨立價值（distinct_value_confirmed）")
    if str(ch.get("mass_production_risk") or "").lower() not in ("low", "none"):
        r.append("量產化風險未判定為 low/none（太像的量產內容擋公開）")

    # 2. 與近期集相似度（量產太像＝重複內容）
    sim = evidence.get("similarity") or {}
    for prev in sim.get("recent_scripts") or []:
        s = text_similarity(script, prev)
        if script and s >= SCRIPT_SIMILARITY_MAX:
            r.append(f"劇本與近期集相似度 {s:.2f} ≥ {SCRIPT_SIMILARITY_MAX}，"
                     "屬重複/量產內容，須重寫角度與結構")
            break
    for prev in sim.get("recent_titles") or []:
        s = text_similarity(title, prev)
        if title and s >= TITLE_SIMILARITY_MAX:
            r.append(f"標題與近期集相似度 {s:.2f} ≥ {TITLE_SIMILARITY_MAX}，須換題/換角度")
            break
    try:
        repeated = int(sim.get("content_structure_repeated_count") or 0)
    except (TypeError, ValueError):
        repeated = 0
    if repeated >= 3:
        r.append("內容結構連續 3 集以上照抄同一模板（品牌版型可固定，內容結構須變化）")

    # 3. 授權＋轉化（有授權無轉化不行）
    tr = evidence.get("transformation") or {}
    if tr.get("uses_third_party") is True:
        if not str(tr.get("license_or_permission") or "").strip():
            r.append("使用第三方素材未附授權/許可證據")
        if not str(tr.get("transformation") or "").strip():
            r.append("第三方素材未說明實質轉化（有授權無轉化不行：須原創解說/分析/查核/重組）")
        try:
            ratio = float(tr.get("original_commentary_ratio"))
        except (TypeError, ValueError):
            ratio = 0.0
        if ratio < ORIGINAL_COMMENTARY_MIN:
            r.append(f"原創評論占比 {ratio:.2f} < {ORIGINAL_COMMENTARY_MIN}，"
                     "轉化不足（純搬運/合輯/朗讀擋公開）")
    elif tr.get("uses_third_party") is not False:
        r.append("未宣告是否使用第三方素材（transformation.uses_third_party）")

    # 4. 煽情/假專家掃描（標題+劇本）
    text = f"{title}\n{script}"
    hits = [p for p in SENSATIONAL_PHRASES if p in text]
    if hits:
        r.append("嚇人煽情/保證獲利高風險詞：" + "、".join(hits))
    if FAKE_EXPERT_RE.search(text) and not str(
            evidence.get("expert_credential_source") or "").strip():
        r.append("引用專家說法未附可查證身分/來源（假專家高風險，免責聲明不能洗白）")

    # 5. AI 原創聲音
    og = evidence.get("originality") or {}
    if og.get("original_script") is not True:
        r.append("未確認自創劇本（AI 內容須有原創聲音，非改寫/套版）")
    if not str(og.get("own_viewpoint") or "").strip():
        r.append("缺頻道自己的觀點/立場/判別（own_viewpoint）")
    if og.get("single_source_paraphrase") is True:
        r.append("單一來源改寫擋公開（須多元來源或一手來源＋原創分析）")
    try:
        sources = int(og.get("source_count") or 0)
    except (TypeError, ValueError):
        sources = 0
    if sources < 2 and og.get("primary_source_plus_analysis") is not True:
        r.append("來源不足：須 ≥2 個來源，或一手來源＋原創分析")

    # 6. 製作證據保留
    pe = evidence.get("production_evidence") or {}
    for key, label in (("script", "劇本"), ("sources", "來源清單"),
                       ("shot_plan_or_project", "shot plan/製作專案"),
                       ("review_evidence", "逐幕審查證據")):
        if not str(pe.get(key) or "").strip():
            r.append(f"製作證據缺{label}（{key}，須留存可查供審核/申訴）")
    if pe.get("retained") is not True:
        r.append("製作證據未確認留存（retained）")

    # 7. 政策標日期來源
    refs = evidence.get("policy_refs")
    if refs:
        for ref in refs:
            if not isinstance(ref, dict) or not str(ref.get("source") or "").strip():
                r.append("政策引用缺來源（policy_refs.source）")
                continue
            d = _parse_date(ref.get("date"))
            checked = _parse_date(ref.get("checked_at"))
            if d is None:
                r.append("政策引用缺日期（policy_refs.date，標日期來源）")
            if checked is None:
                r.append("政策引用缺查核日期（policy_refs.checked_at）")
            elif (today - checked).days > POLICY_RECHECK_DAYS:
                r.append(f"政策查核已過 {POLICY_RECHECK_DAYS} 天，須複查最新官方原文")
    elif evidence.get("policy_claims_none") is not True:
        r.append("未宣告政策引用（有引用附 policy_refs 日期來源，無引用宣告 policy_claims_none）")
    return r


def assert_monetization(evidence, title="", script="", today=None):
    reasons = monetization_reasons(evidence, title, script, today)
    if reasons:
        raise RuntimeError("[Monetization/Authenticity Gate] " + "；".join(reasons))
