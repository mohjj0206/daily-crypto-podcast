"""Shared editorial beat planning for independently edited vertical Shorts."""
import re


# 引流 Shorts 硬上限（2026-12-19 連續三跑 46.3/47.4/55.7s 超標後定版）：
# 成片 ≤45 秒＝旁白 ≤40 秒＋品牌片尾 1.8 秒＋緩衝。旁白字數依實測語速
# 換算（250 字≈53.9s → 約 4.6 字/秒），硬上限 185 字、目標 170 字。
# 注意：SHORT_TARGET/CTA/BRAND_OUTRO 是喵懂・好書引流線共用規格
# （60s／CTA 10s），不得改動；日報 ≤45s 用下方 SHORT_MAX_* 專屬上限。
SHORT_TARGET_SECONDS = 60.0
SHORT_CTA_SECONDS = 10.0
SHORT_BRAND_OUTRO_SECONDS = 3.0
SHORT_MAX_TOTAL_SECONDS = 45.0
SHORT_MAX_NARRATION_SECONDS = 40.0
SHORT_TARGET_CHARS = 170
SHORT_MAX_NARRATION_CHARS = 185
SHORT_CHARS_PER_SECOND = 4.6
SHORT_DURATION_GATE_MARKER = "SHORTS_DURATION_GATE_SKIPPED"


def short_script_char_count(script):
    """口播字數：去掉主持人標記與空白後計數（與 TTS 實際唸的接近）。"""
    text = re.sub(r"(?m)^\s*(?:男|女)\s*[：:]\s*", "", str(script or ""))
    return len(re.sub(r"\s+", "", text))


def estimate_short_narration_seconds(script):
    """依實測語速預估旁白秒數（生成後、TTS 前的縮稿判定）。"""
    return short_script_char_count(script) / SHORT_CHARS_PER_SECOND


def short_script_within_budget(script):
    return (
        short_script_char_count(script) <= SHORT_MAX_NARRATION_CHARS
        and estimate_short_narration_seconds(script)
        <= SHORT_MAX_NARRATION_SECONDS
    )


_CONFLICT_NUMBER_RE = re.compile(
    r"[-+－＋]?\d[\d,，]*(?:\.\d+)?\s*"
    # 複合單位在前：「561萬顆」不得截成「561萬」（2026-12-23）
    r"(?:%|％|億美元|萬美元|萬顆|億顆|萬枚|億枚|億|萬|倍|顆|枚|家|天|小時|週|年)?"
)


def extract_conflict_number(*texts):
    """第一幀大衝突數字：優先帶正負號／百分比／單位者，其次一般數字。

    只從既有稿件文字取（不編造）；找不到回空字串，呼叫端不顯示假數字。
    純年份（19xx/20xx 無單位）不算衝突數字。
    """
    candidates = []
    for idx, text in enumerate(texts):
        for match in _CONFLICT_NUMBER_RE.finditer(str(text or "")):
            token = re.sub(r"\s+", "", match.group(0))
            digits = re.sub(r"[^\d.]", "", token)
            if not digits or digits == ".":
                continue
            has_sign = token[0] in "-+－＋"
            has_unit = bool(re.search(r"[%％億萬倍顆枚家天週年]|小時", token))
            if re.fullmatch(r"(?:19|20)\d{2}", digits):
                continue  # 年份（含「2026年」）不是衝突數字
            # 來源優先（呼叫端把主片領題數字放前面）＋複合單位加分，
            # 避免次要數字（減少160萬顆）搶走領題（561萬顆暴露）
            compound = bool(re.search(r"(?:萬|億)(?:顆|枚|美元)$", token))
            score = ((len(texts) - idx) * 3 + (2 if has_sign else 0)
                     + (2 if has_unit else 0) + (2 if compound else 0))
            candidates.append((score, token.replace("－", "-").replace("＋", "+")))
    if not candidates:
        return ""
    candidates.sort(key=lambda item: -item[0])
    return candidates[0][1]

# P0：Shorts 直式面板的安全區預算。1080 寬的畫面上一支短片最多 3 個重點，
# 每個重點顯示文案最多 36 字（約 3 行 × 11 單位），避免 4 個重點把面板撐爆；
# 顯示字體下限 28px，低於這個尺寸在手機上不可讀，寧可截短文案也不要縮字硬塞。
SHORT_MAX_BEATS = 3
SHORT_MAX_BEAT_CHARS = 36
SHORT_MIN_BEAT_FONT_PX = 28


# 分句連詞（長詞在前）：shorten 在此之前斷開，留下完整分句。
_SHORT_BEAT_CLAUSE_CONNECTORS = (
    "並且", "而且", "但是", "所以", "同時", "不過", "然而", "接著",
    "然後", "以及", "並於", "並", "而", "且", "但", "與",
)
# 句尾懸空的虛詞／連詞：出現在切口末尾時表示分句沒寫完，剝掉。
_SHORT_BEAT_DANGLING_ENDINGS = "並於的了在向對和與是被把為以及或由從到"


def shorten_short_beat_text(text, max_chars=SHORT_MAX_BEAT_CHARS):
    """把 Shorts 單一重點截短到顯示預算內，優先在句讀處斷句不斷詞。

    超長改寫而非硬截（run 49131675876：beat 01／02 以「……並於」
    「……並」收尾，都是 36 字硬切落在連詞上）：沒有句讀時，在分句連詞
    之前斷開，留下完整分句；還沒有斷點時，剝掉尾巴懸空的虛詞／連詞。
    """
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    cut = cleaned[:max_chars]
    for boundary in ("，", "。", "！", "？", "、", "；", "："):
        index = cut.rfind(boundary)
        if index >= 8:
            return cut[: index + 1].rstrip("，。！？、；： ")
    # 沒有句讀：在分句連詞之前斷開（長連詞先找，避免「而且」被拆成「而」）。
    for connector in _SHORT_BEAT_CLAUSE_CONNECTORS:
        index = cut.rfind(connector)
        if index >= 8:
            return cut[:index].rstrip("，。！？、；： ")
    # 還是沒有斷點：剝掉尾巴懸空的虛詞／連詞（「……並於」→ 剝兩字），
    # 至少保留 8 字，否則寧可保留原切，不把卡片文案削到只剩幾個字。
    stripped = cut.rstrip(_SHORT_BEAT_DANGLING_ENDINGS)
    if len(stripped) >= 8:
        return stripped.rstrip("，。！？、；： ")
    return cut.rstrip("，。！？、；： ")


def short_topic_headline(sdata, clean_slide_title=None):
    """Shorts 主題：與口播 headline 同一來源。

    run 49131675876：標題取 slide_news_details[0]（Hylo），口播 headline
    取 editorial_lead／core_conflict（RSI 極度超賣），三者文不對題。
    標題改跟口播走（選項 b）：本集核心主軸才是 Shorts 預告的主題，第
    一張投影片只是新聞排序；口播改 Hylo（選項 a）等於放棄核心預告設計，
    且 Gemini 仍可能漂移。標題（youtube_uploader.build_daily_short_title）
    與口播（media/short_renderer.render_short_video）共用此函式，結構上
    保證同一主題；劇本缺主軸時才退回第一張投影片標題。
    """
    data = sdata or {}
    raw = data.get("editorial_lead") or data.get("core_conflict") or ""
    if not raw:
        details = data.get("slide_news_details") or []
        if details and isinstance(details[0], dict):
            raw = details[0].get("slide_title") or ""
    if not raw:
        raw = data.get("ai_title") or data.get("video_title") or ""
    clean = clean_slide_title or (
        lambda value: re.sub(r"\s+", " ", str(value or "")).strip()
    )
    return str(clean(str(raw) or "")).strip()


def trim_short_beats(beats, max_beats=SHORT_MAX_BEATS):
    """把 Shorts 視覺重點壓到上限以內：先捨棄 context，只留鉤子、矛盾與行動呼籲。"""
    ordered = list(beats or [])
    if len(ordered) <= max_beats:
        return ordered
    keep = [beat for beat in ordered if beat.get("role") != "context"]
    if len(keep) > max_beats:
        keep = keep[: max_beats - 1] + [keep[-1]] if keep[-1].get("role") == "call_to_action" else keep[:max_beats]
    return keep[:max_beats]


def short_highlight_budget(
    target_seconds=SHORT_TARGET_SECONDS,
    cta_seconds=SHORT_CTA_SECONDS,
    outro_seconds=SHORT_BRAND_OUTRO_SECONDS,
):
    """重點摘要可用的口播秒數。最後 10 秒與品牌片尾不佔這段預算。"""
    return max(12.0, float(target_seconds) - float(cta_seconds) - float(outro_seconds))


def ensure_short_channel_stance(script, bitcoin_topic):
    """Ensure Bitcoin-led Shorts express the channel's long-term position without price promises."""
    text = str(script or "").strip()
    if not bitcoin_topic:
        return text
    stance_pattern = (
        r"長期相信比特幣|支持比特幣.{0,12}長期|比特幣.{0,12}(長期價值|長期發展)|"
        r"長期持有.{0,10}比特幣|比特幣.{0,10}長期持有|"
        r"頻道.{0,8}支持比特幣.{0,8}長期"
    )
    if re.search(stance_pattern, text):
        return text
    line = "男：本汪支持比特幣長期發展，也鼓勵理性長期持有；風險仍要看證據。"
    return (text + "\n" + line).strip() if text else line

def build_short_beats(hook, conflict, context, call_to_action, *, total_duration=60.0, cta_seconds=10.0):
    """Build timed, non-overlapping visual beats for a short-form story.

    預設 60 秒規格（喵懂・好書線）；日報傳入實際旁白長度＋CTA 6 秒。
    短於 16 秒的測試片段仍平均分配，避免引導卡吃掉整個鉤子。
    """
    candidates = [("hook", hook), ("conflict", conflict), ("context", context),
                  ("call_to_action", call_to_action)]
    beats, seen = [], set()
    for role, raw in candidates:
        text = re.sub(r"\s+", " ", str(raw or "")).strip()
        if not text:
            continue
        # 顯示預算：單一重點最多 36 字，超過就先截短再排版，不要把整段塞進面板。
        text = shorten_short_beat_text(text)
        key = re.sub(r"[\W_]+", "", text.lower())
        # 包含去重：beat 只是重述標題（利多：<標題>）不算新重點，
        # 2026-12-23 Shorts 三卡兩卡同題的根因。
        if not key or key in seen:
            continue
        if role != "call_to_action" and any(
                key in prev or prev in key for prev in seen):
            continue
        seen.add(key)
        beats.append({"role": role, "text": text})
    if len(beats) < 3:
        # 去重後只剩一卡會整支靜止同卡（2026-12-23）：從 conflict/context
        # 分句補相異重點，不編造新事實。
        for raw in (conflict, context, hook):
            for clause in re.split(r"[，。；！？]", str(raw or "")):
                clause = shorten_short_beat_text(clause.strip())
                key = re.sub(r"[\W_]+", "", clause.lower())
                if len(clause) >= 6 and key and not any(key in prev or prev in key for prev in seen):
                    seen.add(key); beats.insert(len(beats)-1 if beats and beats[-1]["role"]=="call_to_action" else len(beats), {"role":"context","text":clause})
                if len(beats) >= 3: break
            if len(beats) >= 3: break
    beats = trim_short_beats(beats)
    if not beats:
        return []
    duration = max(4.0, float(total_duration or 60.0))
    use_fixed_cta = (
        beats[-1]["role"] == "call_to_action"
        and len(beats) > 1
        and duration >= 16.0
    )
    if use_fixed_cta:
        minimum_body = 4.0 * (len(beats) - 1)
        # CTA 不得吃掉整支 Shorts：上限為總長的 30%（且至少 4 秒、至多
        # cta_seconds）。固定 10 秒在 18 秒測試片會讓 CTA 佔 55%、靜止
        # 持有約 10 秒（2026-12-13）；60 秒正片仍可用滿 10 秒。
        cta_cap = max(4.0, min(float(cta_seconds), duration * 0.30))
        cta_len = min(float(cta_seconds), max(4.0, duration - minimum_body), cta_cap)
        body = duration - cta_len
        slot = body / (len(beats) - 1)
        for index, beat in enumerate(beats[:-1]):
            beat["start_seconds"] = round(index * slot, 3)
            beat["end_seconds"] = round((index + 1) * slot, 3)
            beat["delay_seconds"] = beat["start_seconds"]
        beats[-1]["start_seconds"] = round(body, 3)
        beats[-1]["end_seconds"] = round(duration, 3)
        beats[-1]["delay_seconds"] = beats[-1]["start_seconds"]
        return beats
    slot = duration / len(beats)
    for index, beat in enumerate(beats):
        beat["start_seconds"] = round(index * slot, 3)
        beat["end_seconds"] = round(duration if index == len(beats) - 1 else (index + 1) * slot, 3)
        beat["delay_seconds"] = beat["start_seconds"]
    return beats
