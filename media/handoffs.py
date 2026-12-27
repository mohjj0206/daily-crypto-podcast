"""段落交接台詞（Mo 2026-12-16 15:50 定版）。

影片跟影片之間的交接不管台詞或節奏都要平滑，不可硬切：
1. 片頭→簡報：片頭結束主持接話平滑進簡報，字幕不突兀。
2. 老莫分析已移除（Mo 2026-12-27）：全節目以太喵×比特汪正常播報，
   正片結束正常收束進固定片尾。告別句只准真正片尾，段落中間禁止。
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


