"""Editorial planning, show-format rotation, and DCA narrative guidance."""

import json
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from presentation import format_usd, sanitize_text
from scripts.text import clean_slide_title, silence_gap_leaks


TITLE_FRAGMENT_ENDING = re.compile(r"(?:的|和|與|以及|但|而|因為|所以|如果|當|在|從|讓|將|是|為|對|把|向|比|或|及|：|，|、)$")
BANNED_SLIDE_TITLES = (
    "開場｜盤勢觀察與投資風險提醒",
    "開場與風險提醒",
    "盤勢觀察與投資風險提醒",
)
CATCHPHRASE_CATEGORIES = (
    "opening_reactions",
    "analytical_transitions",
    "skeptical_pushback",
    "closing_encouragement",
    "banter_pairs",
)


def load_show_angle():
    """從至少 10 種視角裡避開近 7 天用過的切入點，並抽出術語供本次 prompt 使用。"""
    base = "knowledge_base"
    with open(os.path.join(base, "script_angles.json"), encoding="utf-8") as handle:
        angles = json.load(handle)["angles"]
    with open(os.path.join(base, "vocab_db.json"), encoding="utf-8") as handle:
        terms = json.load(handle)["terms"]
    log_path = os.path.join(base, "recent_topics_log.json")
    try:
        with open(log_path, encoding="utf-8") as handle:
            entries = json.load(handle).get("entries", [])
    except (OSError, ValueError, json.JSONDecodeError):
        entries = []
    today = datetime.now(ZoneInfo("Asia/Taipei")).date()
    fresh = []
    for entry in entries:
        try:
            used = datetime.fromisoformat(entry["date"]).date()
        except (TypeError, ValueError, KeyError):
            continue
        if (today - used).days < 7:
            fresh.append(entry)
    used_ids = {entry.get("angle_id") for entry in fresh}
    try:
        with open("learning_insights.json", encoding="utf-8") as handle:
            avoid_ids = set(json.load(handle).get("avoid_angle_ids") or [])
    except (OSError, ValueError, json.JSONDecodeError):
        avoid_ids = set()
    used_ids |= avoid_ids
    chosen = next((angle for angle in angles if angle["id"] not in used_ids), angles[0])
    fresh.append({"date": today.isoformat(), "angle_id": chosen["id"], "angle": chosen["title"]})
    with open(log_path, "w", encoding="utf-8") as handle:
        json.dump({"entries": fresh[-7:]}, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    offset = today.toordinal() % len(terms)
    sample = [terms[(offset + index) % len(terms)] for index in range(6)]
    vocab = "；".join(f"{item['term']}：{item['gloss']}" for item in sample)
    recent = "、".join(entry.get("angle") or entry.get("angle_id", "") for entry in fresh[:-1]) or "無"
    return chosen["title"], vocab, recent, chosen["id"]


def _learning_prompt_line():
    """讀本地 learning_insights.json，不另外呼叫模型。"""
    try:
        with open("learning_insights.json", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, json.JSONDecodeError):
        return "尚無近 7 日主軸，依今日數據開題即可。禁止使用「開場｜盤勢觀察與投資風險提醒」。"
    avoid = "、".join(data.get("avoid_angles") or []) or "無"
    keywords = "、".join(data.get("recent_title_keywords") or []) or "無"
    warnings = "；".join(data.get("previous_warnings") or []) or "無"
    leads = "；".join(data.get("recent_editorial_leads") or []) or "無"
    conflicts = "；".join(data.get("recent_core_conflicts") or []) or "無"
    hooks = "；".join(data.get("recent_opening_hooks") or []) or "無"
    titles = "；".join(data.get("recent_slide_titles") or []) or "無"
    return (
        f"今日避開這些切入角度：{avoid}。"
        f"近 7 日已經用過的主軸，今天禁止再用相似視角或句型：{leads}。"
        f"近 7 日核心矛盾，今天必須換一個真正不同的市場問題：{conflicts}。"
        f"近 7 日開場鉤子，禁止沿用同樣句型：{hooks}。"
        f"近 7 日投影片標題，禁止再用相似標題結構：{titles}。"
        f"近 7 日標題已用過的關鍵詞不要再當主標：{keywords}。"
        f"上一集品質警告：{warnings}。"
        "禁止出現「開場｜盤勢觀察與投資風險提醒」。"
    )


def _clean_dynamic_title(title, fallback):
    cleaned = clean_slide_title(silence_gap_leaks(sanitize_text(title)))
    if (not cleaned or len(cleaned) < 5 or TITLE_FRAGMENT_ENDING.search(cleaned)
            or any(banned in cleaned for banned in BANNED_SLIDE_TITLES)):
        cleaned = clean_slide_title(fallback)
    if (not cleaned or len(cleaned) < 5 or TITLE_FRAGMENT_ENDING.search(cleaned)
            or any(banned in cleaned for banned in BANNED_SLIDE_TITLES)):
        cleaned = "今天先看這組衝突數字"
    return cleaned[:36]


def suggest_editorial_lead(mdata):
    """從今日漲跌、恐慌與均線裡挑波動最大的一條當主軸提示。"""
    mdata = mdata or {}
    scored = []
    fear = mdata.get("fng_num")
    if isinstance(fear, (int, float)):
        scored.append((max(0, 50 - fear), f"恐慌指數 {int(fear)} 和價格是否背離"))
    btc_pct = mdata.get("btc_pct")
    eth_pct = mdata.get("eth_pct")
    if isinstance(btc_pct, (int, float)) and isinstance(eth_pct, (int, float)) and abs(btc_pct - eth_pct) >= 2:
        scored.append((abs(btc_pct - eth_pct) + 3, f"比特幣 {btc_pct:+.1f}% 與以太坊 {eth_pct:+.1f}% 不同步"))
    if isinstance(btc_pct, (int, float)) and abs(btc_pct) >= 3:
        scored.append((abs(btc_pct) + 2, f"比特幣 24 小時 {btc_pct:+.1f}%"))
    for name, payload in (mdata.get("cdata") or {}).items():
        if not isinstance(payload, (list, tuple)) or len(payload) < 2:
            continue
        pct = payload[1]
        if isinstance(pct, (int, float)) and abs(pct) >= 3:
            scored.append((abs(pct), f"{name} 24 小時 {pct:+.1f}%"))
    try:
        if float(str(mdata.get("cur_p")).replace(",", "")) < float(str(mdata.get("ma200d")).replace(",", "")):
            scored.append((8, f"比特幣 {format_usd(mdata.get('cur_p'))} 仍在 200 日均線下方"))
    except (TypeError, ValueError):
        pass
    if not scored:
        return "今天已取得數據裡最反常的那一項"
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[0][1]


def fallback_slide_titles(mdata, show_dca, news_details, week_lines):
    """沒有模型標題時，用今日數字組標題，不用固定公版。"""
    mdata = mdata or {}
    price = format_usd(mdata.get("cur_p")) if mdata.get("cur_p") not in (None, "") else "比特幣"
    pct = mdata.get("btc_pct")
    move = f"{float(pct):+.1f}%" if isinstance(pct, (int, float)) else "今天的波動"
    fear = mdata.get("fng_num")
    fear_title = (
        f"恐慌指數 {int(fear)}，價格有跟著怕嗎？"
        if isinstance(fear, (int, float)) else "情緒和價格今天站在哪一邊？"
    )
    titles = [f"比特幣 {price} {move}，盤面先看這組衝突"]
    if show_dca:
        titles.append(f"模擬帳本對上 {price}，成本還守得住嗎？")
    titles.extend([
        fear_title,
        f"均線與 RSI：{price} 是跌深還是半山腰？",
        "以太坊今天是跟著走，還是被甩開？",
    ])
    details = list(news_details or [])
    for index in range(3):
        raw = details[index].get("slide_title") if index < len(details) and isinstance(details[index], dict) else ""
        titles.append(_clean_dynamic_title(raw, f"這則消息，{price} 有沒有跟著走？"))
    titles.extend([
        f"六幣掃描：{move} 裡誰才是今天的主角？",
        "24 小時漲跌，資金站在誰那邊？",
        f"攻防價位：{price} 先測支撐還是壓力？",
    ])
    weeks = [str(item) for item in (week_lines or [])]
    for index in range(3):
        raw = weeks[index] if index < len(weeks) else ""
        titles.append(_clean_dynamic_title(raw, f"未來 24 小時先核對條件 {index + 1}"))
    titles.append(f"收束：{price} 先驗證，再談動作")
    return [_clean_dynamic_title(title, f"今日數字 {index + 1}") for index, title in enumerate(titles)]


def align_slide_titles(raw_titles, mdata, show_dca=None, news_details=None, week_lines=None):
    if isinstance(mdata, list):
        fallback = mdata
    else:
        fallback = fallback_slide_titles(mdata, show_dca, news_details, week_lines)
    raw = list(raw_titles or [])
    return [
        _clean_dynamic_title(raw[index] if index < len(raw) else "", backup)
        for index, backup in enumerate(fallback)
    ]


def _opening_hook(part1):
    for line in str(part1 or "").splitlines():
        match = re.match(r"^(?:男|女)[：:]\s*(.+)", line.strip())
        if not match:
            continue
        text = re.sub(r"^\[(?:excited|serious|analytical|debate)\]\s*", "", match.group(1)).strip()
        if text:
            return text[:80]
    return ""


def sample_host_catchphrases():
    """從 host_catchphrases.json 抽樣，並避開昨天與今天已用過的句子。"""
    path = os.path.join("knowledge_base", "host_catchphrases.json")
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, json.JSONDecodeError):
        return "口頭禪資料庫暫時讀不到，仍用比特汪與以太喵的既有性格說話。", []
    blocked = set()
    try:
        with open("learning_insights.json", encoding="utf-8") as handle:
            insights = json.load(handle)
        blocked = {str(item) for item in (insights.get("recent_catchphrases") or [])}
    except (OSError, ValueError, json.JSONDecodeError):
        blocked = set()
    hosts = data.get("hosts") if isinstance(data.get("hosts"), dict) else data
    seed = datetime.now(ZoneInfo("Asia/Taipei")).toordinal()
    picked = []
    lines = []
    for host in ("以太喵", "比特汪"):
        block = hosts.get(host) if isinstance(hosts, dict) and isinstance(hosts.get(host), dict) else {}
        for category in CATCHPHRASE_CATEGORIES:
            options = [str(item).strip() for item in (block.get(category) or []) if str(item).strip()]
            if not options:
                continue
            start = seed % len(options)
            ordered = options[start:] + options[:start]
            choice = next((item for item in ordered if item not in blocked and item not in picked), ordered[0])
            picked.append(choice)
            lines.append(f"{host}／{category}：{choice}")
    if not lines:
        lines = ["口頭禪資料庫沒有可用句子，仍用比特汪與以太喵的既有性格說話。"]
    stance_path = "CHANNEL_STANCE.md"
    try:
        with open(stance_path, encoding="utf-8") as handle:
            stance = handle.read().strip()
    except OSError:
        stance = ""
    guidance = "本次可自然穿插的口頭禪，不要每句都用，也不要連續重複：\n" + "\n".join(lines)
    if stance:
        guidance += (
            "\n\n【頻道核心立場｜必須依本集相關性自然融入，不可硬塞口號】\n"
            + stance
            + "\n\n請將文件中的立場轉化為一般觀眾聽得懂的口語；每集通常自然表達 1 次，"
              "長篇專題最多 2 次。只有在比特幣長期價值、熊市、重大危機、安全威脅或長期持有"
              "與本集主題有實質關聯時才帶入。堅定支持比特幣長期發展，但不得保證獲利、"
              "保證危機很快消失或保證必定於特定時間創新高；必須同時保留證據、限制與反方。"
              "不得揭露頻道主理人的個人持倉與買賣細節。"
        )
    persona_path = "HOST_PERSONA_BIBLE.md"
    try:
        with open(persona_path, encoding="utf-8") as handle:
            persona = handle.read().strip()
    except OSError:
        persona = ""
    if persona:
        guidance += (
            "\n\n【主持人角色設定聖經｜必須遵守】\n"
            + persona
            + "\n\n請讓以太喵與比特汪透過提問、追問、反應和彼此接話展現個性；"
              "不要只在台詞加喵／汪。至少安排一處有意義的追問或觀點交鋒，"
              "但不得為了角色互動犧牲證據或捏造個人經歷。"
        )
    return guidance, picked


def choose_show_format():
    """10 種節目形式輪替，避開最近 5 集用過的模式。"""
    path = os.path.join("knowledge_base", "show_formats.json")
    with open(path, encoding="utf-8") as handle:
        formats = json.load(handle)["formats"]
    used = []
    try:
        with open("learning_insights.json", encoding="utf-8") as handle:
            used = [str(item) for item in (json.load(handle).get("recent_format_ids") or []) if str(item).strip()]
    except (OSError, ValueError, json.JSONDecodeError):
        used = []
    # 10 種節目形式，至少隔 5 集才允許回到相同敘事形式。
    # 從所有合格形式中依台灣日期輪換，避免永遠拿 JSON 第一筆當預設。
    blocked = set(used[-5:])
    candidates = [item for item in formats if item.get("id") not in blocked]
    if not candidates:
        candidates = formats
    today = datetime.now(ZoneInfo("Asia/Taipei")).date()
    return candidates[today.toordinal() % len(candidates)]


def dca_performance_guidance(unrealized_pnl_usd):
    if unrealized_pnl_usd < 0:
        return (
            "浮虧",
            "目前帳本是以美元計價的未實現浮虧。比特汪要冷靜看待當期損益："
            "只有買進價低於既有美元均價時，新增投入才會拉低平均成本。"
            "以太喵可解釋低檔持續投入、未來若價格回升時資產可能受益的情境，"
            "但不得說成必然的微笑曲線或保證翻正。可溫和提醒，恐慌時匆忙賣出可能鎖定損失，"
            "但尊重不同人的風險承受度；BTC仍可能續跌，甚至長期無法回到買入成本。",
            "浮虧期間，低於均價的買入才可能拉低平均成本；未來價格與報酬仍不確定。",
        )
    if unrealized_pnl_usd > 0:
        return (
            "帳面獲利",
            "目前帳本為美元計價的帳面獲利。比特汪與以太喵可指出，這是截至今日市價高於累積成本"
            "的結果，先前定期投入讓持倉參與了這段價格變化；不得把它說成時間複利必然"
            "或未來報酬保證。提醒觀眾勿因短期浮盈追高、急著加碼或使用槓桿；是否繼續"
            "定投應依原有計畫、預算與風險承受度檢視。",
            "目前帳面獲利仍會隨價格波動；避免因短期上漲追高或加槓桿。",
        )
    return (
        "接近損益兩平",
        "目前帳本接近損益兩平。兩位主持人應平實說明當期結果，不把短期持平解讀成"
        "未來必漲或必跌；定期投入的成本與結果會隨價格變化，無法保證翻正。",
        "帳面接近損益兩平；單期結果不代表未來，定投仍須符合個人預算與風險。",
    )


# ── 逐字稿結構提取與對齊 ──────────────────────────────────────────
