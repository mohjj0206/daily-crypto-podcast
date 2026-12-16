"""段落交接台詞（Mo 2026-12-16 15:50 定版）。

影片跟影片之間的交接不管台詞或節奏都要平滑，不可硬切：
1. 片頭→簡報：片頭結束主持接話平滑進簡報，字幕不突兀。
2. 簡報→老莫：貓狗丟話給老莫，畫面轉場進老莫房間，
   老莫接話不重複自介。
3. 老莫→結尾：老莫段落結尾不說「下次見」（講到下次見就是
   影片要結束，後面不能還有內容），改交棒句，貓狗接回收束
   ＋CTA＋片尾；下次見只在真正片尾出現。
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
    ("男", "數據看完了，老莫，你怎麼看？"),
    ("女", "喵，數字攤完了，換老莫下判斷。"),
    ("男", "汪，我看得頭暈，老莫幫我們抓重點。"),
    ("女", "簡報到這裡，老莫，換你說說看法。"),
    ("男", "好，證據都在桌上了，老莫你來判。"),
    ("女", "喵，查帳查完了，老莫，結論交給你。"),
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
