"""段落交接台詞（Mo 2026-12-16 15:50 定版）。

影片跟影片之間的交接不管台詞或節奏都要平滑，不可硬切：
1. 片頭→簡報：片頭結束主持接話平滑進簡報，字幕不突兀。
2. 老莫非常駐（Mo 2026-12-16 16:03 定版，取代每集固定段落）：
   只有幣價劇烈震盪或市場爭議分歧點才加入，位置放影片最後面：
   正片結束→老莫分析→固定片尾→結束。分析完直接接片尾，
   老莫「下次見」在此成立。
3. 正片結束台詞依後面有無老莫決定：有老莫時貓狗用交棒句
   （「最後，請老莫來看一下」），無老莫時正常收束進片尾。
   告別句只准真正片尾，段落中間禁止。
所有交接台詞依當集主題輪替（seed 決定性選擇，同集重跑同句、
跨集不罐頭），管線自動插入，劇本作者不需自己寫。
"""
import hashlib

# ── 片頭→簡報接話 ──────────────────────────────────────────────
RESUME_LINES = (
    ("女", "好，回到{topic}，數字一項一項拆。"),
    ("男", "汪，片頭播完，{topic}我們接著查。"),
    ("女", "喵，回到正題，{topic}的證據攤開來看。"),
    ("男", "好，{topic}這條線，我們從第一個數字看起。"),
    ("女", "那就接著看，{topic}到底卡在哪裡。"),
    ("男", "回來了，{topic}的帳還沒查完。"),
    ("女", "好，懸念還在，{topic}我們繼續往下拆。"),
    ("男", "汪，坐好，{topic}的細節來了。"),
)
RESUME_FALLBACKS = (
    ("女", "好，回到今天的數字，一項一項拆。"),
    ("男", "汪，片頭播完，我們接著查帳。"),
    ("女", "喵，回到正題，證據攤開來看。"),
    ("男", "好，這條線我們從第一個數字看起。"),
    ("女", "那就接著看，到底卡在哪裡。"),
    ("男", "回來了，帳還沒查完。"),
)

# ── 簡報→老莫丟話（貓狗）＋老莫接話（不重複自介） ─────────────
LAOMO_TOSS_LINES = (
    ("男", "最後，請老莫來看一下。"),
    ("女", "喵，正片到這裡，最後請老莫下判斷。"),
    ("男", "汪，今天吵成這樣，最後聽老莫怎麼看。"),
    ("女", "好，收尾前請老莫來看一下。"),
    ("男", "最後一段，交給老莫。"),
    ("女", "喵，數字看完了，最後請老莫判一下。"),
)
LAOMO_OPENING_LINES = (
    "嗯，數據我都看了。",
    "好，我直接講我的看法。",
    "這個嘛，先看資金怎麼走。",
    "嗯，我把三圈數據對了一下。",
    "好，不繞圈子。",
    "嗯，先講結論方向。",
)

# ── 老莫→結尾交棒（禁止下次見）＋貓狗接回 ────────────────────
LAOMO_HANDOFF_BACK_LINES = (
    "我的看法就到這，交回給你們。",
    "好，我這邊講完了，換你們收尾。",
    "嗯，判斷放這裡了，你們接著。",
    "我的觀察到這，交棒。",
    "好，剩下的交給貓狗。",
    "嗯，我先退場，結尾你們來。",
)
CATDOG_TAKEBACK_LINES = (
    ("女", "喵，收到。老莫的判斷放這裡，我們來收尾。"),
    ("男", "汪，謝啦老莫。最後幫大家整理一句。"),
    ("女", "好，判斷聽完了，我們把重點收回來。"),
    ("男", "汪，老莫講完，換我們結尾。"),
    ("女", "喵，接棒成功，最後提醒一句。"),
    ("男", "好，謝謝老莫，我們來做結論。"),
)

# 只准出現在真正片尾的告別句；段落中間出現＝交接錯誤。
FINAL_ONLY_PHRASES = (
    "下次見", "下集見", "明天見", "我們下次", "今天就到這裡",
    "今天就看到這裡", "就先到這裡", "先到這裡",
)


def _pick(pool, seed_text, avoid_role=""):
    candidates = [line for line in pool if line[0] != avoid_role] \
        if avoid_role else list(pool)
    if not candidates:
        candidates = list(pool)
    digest = hashlib.sha256(str(seed_text or "").encode("utf-8")).hexdigest()
    return candidates[int(digest[:8], 16) % len(candidates)]


def pick_resume_line(seed_text="", topic="", avoid_role=""):
    """片頭→簡報接話，回傳 (role, text)。avoid_role 避開剛說話者。"""
    topic = str(topic or "").strip(" ：:，,。！？!?")
    if 0 < len(topic) <= 8:
        role, template = _pick(RESUME_LINES, f"{seed_text}|resume|{topic}",
                               avoid_role)
        return role, template.format(topic=topic)
    return _pick(RESUME_FALLBACKS, f"{seed_text}|resume", avoid_role)


def pick_laomo_toss(seed_text=""):
    """簡報→老莫：貓狗丟話，回傳 (role, text)。"""
    return _pick(LAOMO_TOSS_LINES, f"{seed_text}|laomo-toss")


def pick_laomo_opening(seed_text=""):
    """老莫接話（不重複自介），回傳 text。"""
    digest = hashlib.sha256(
        f"{seed_text}|laomo-open".encode("utf-8")).hexdigest()
    return LAOMO_OPENING_LINES[int(digest[:8], 16) % len(LAOMO_OPENING_LINES)]


def pick_laomo_handoff_back(seed_text=""):
    """老莫交棒句（禁止下次見），回傳 text。"""
    digest = hashlib.sha256(
        f"{seed_text}|laomo-back".encode("utf-8")).hexdigest()
    return LAOMO_HANDOFF_BACK_LINES[
        int(digest[:8], 16) % len(LAOMO_HANDOFF_BACK_LINES)]


def pick_catdog_takeback(seed_text="", avoid_role=""):
    """貓狗接回收束，回傳 (role, text)。"""
    return _pick(CATDOG_TAKEBACK_LINES, f"{seed_text}|takeback", avoid_role)


def find_premature_farewells(text):
    """回傳文字中出現的片尾告別句清單（段落中間不准出現）。"""
    body = str(text or "")
    return [p for p in FINAL_ONLY_PHRASES if p in body]


def check_no_premature_farewell(text, *, is_final_segment=False):
    """非片尾段落出現告別句＝不合格（Mo：講到下次見就是要結束）。"""
    found = [] if is_final_segment else find_premature_farewells(text)
    return {
        "ok": not found,
        "found": found,
        "reason": "" if not found else
        "非片尾段落出現告別句：" + "、".join(found),
    }


# ── 老莫出場觸發（程式化判定，Muse 判斷為輔） ─────────────────
# 任一成立即加入：單日劇烈震盪、週線大波動、恐懼貪婪極端、
# ETF 大額流向、大額爆倉、或劇本標記市場爭議分歧點
# （熊市底部到了沒／牛市頂部到了沒等）。
LAOMO_TRIGGER_THRESHOLDS = {
    "btc_24h_abs_pct": 5.0,
    "btc_7d_abs_pct": 15.0,
    "fear_greed_low": 10,
    "fear_greed_high": 90,
    "etf_flow_abs_usd": 500_000_000,
    "liquidations_24h_usd": 500_000_000,
}


def should_include_laomo(metrics=None, *, controversy=False):
    """回傳 (是否加入老莫, 理由清單)。metrics 缺值不觸發。"""
    m = metrics or {}
    t = LAOMO_TRIGGER_THRESHOLDS
    reasons = []
    if abs(float(m.get("btc_24h_pct") or 0)) >= t["btc_24h_abs_pct"]:
        reasons.append("單日劇烈震盪")
    if abs(float(m.get("btc_7d_pct") or 0)) >= t["btc_7d_abs_pct"]:
        reasons.append("週線大波動")
    fng = m.get("fear_greed")
    if fng is not None and (float(fng) <= t["fear_greed_low"]
                            or float(fng) >= t["fear_greed_high"]):
        reasons.append("恐懼貪婪極端值")
    if abs(float(m.get("etf_flow_usd") or 0)) >= t["etf_flow_abs_usd"]:
        reasons.append("ETF大額流向")
    if float(m.get("liquidations_24h_usd") or 0) >= \
            t["liquidations_24h_usd"]:
        reasons.append("大額爆倉")
    if controversy:
        reasons.append("市場爭議分歧點")
    return bool(reasons), reasons
