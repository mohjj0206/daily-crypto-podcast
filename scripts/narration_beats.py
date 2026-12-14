"""口播重點擷取與時間對齊（純函式）。

本模組只做「摘錄」與「對齊」：
- 從已核准的口播逐字稿中挑出最能代表該段內容的句子／子句；
- 依 TTS 實際句長估算該句被念到的時間；
- 把編輯撰寫的投影片重點對齊到真正提到它的口播位置。

不改寫、不新增事實、不呼叫任何生成式模型，也不會回頭修改口播內容。
"""
from __future__ import annotations

import re

_EMOTION_TAG = re.compile(r"\[[A-Za-z_ -]{2,24}\]")
_SENTENCE_END = "。！？!?；;"
_CLOSERS = "」』）)”’》〉】"
_CLAUSE_DELIMITERS = "，,；;：:"
_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]+")
_LATIN = re.compile(r"[A-Za-z][A-Za-z0-9\-]*|\d+(?:[.,]\d+)*")
_NUMBER = re.compile(
    r"\d|[一二三四五六七八九十百千萬億兩]+(?:年|月|日|倍|成|％|%|枚|億|萬|美元|元|家|個百分點)"
)
_QUESTION = re.compile(r"[？?]|嗎$|呢$|為什麼|是不是|會不會|能不能|要怎麼|怎麼辦")
_BANTER = re.compile(
    r"本汪|本喵|歡迎回到|下集見|訂閱|哈哈|耳朵|保證今天|謝謝|我們下次|這裡是比特汪|以太喵，|比特汪，"
)
# 表示定義、因果、轉折與結論的標記詞；出現越多，越可能是該段真正的重點句。
_KEY_MARKERS = (
    "代表", "意味", "關鍵", "重點", "核心", "本質", "結論", "真正", "必須", "不等於",
    "不代表", "不是", "而是", "因為", "導致", "取決於", "風險", "成本", "門檻", "差異",
    "原因", "問題", "優點", "缺點", "限制", "才能", "才是", "最重要", "前提", "區分",
)
# 只在後面緊接標點時才移除的單字語氣詞，避免把「那些」「先行」誤切。
_LEAD_WITH_PUNCT = re.compile(r"^(?:對|好|嗯|是的|沒錯|不是|那|但|先|再)[，,：:、]\s*")
_LEAD_CONNECTIVE = re.compile(
    r"^(?:所以|因此|但是|不過|然而|而且|並且|另外|此外|同時|其實|也就是說|換句話說|"
    r"簡單來說|簡單說|正是如此|完全正確|接著|接下來|首先|其次|最後|再來|還有|可是|"
    r"但(?![丁書凡願])|而(?![是且已後今言不非沒無]))[，,：:、]?\s*"
)
# 片段若以這些詞開頭，代表它承接前一個子句，單獨放上投影片會語意不完整。
_DANGLING_START = re.compile(
    r"^(?:而是|而不是|而且|而|也不|也|卻|但|就|才|並且|並|還|又|則|是|讓|使|把|以及|和|或|"
    r"甚至|尤其是|例如|比如|包括|涵蓋|其中|接著|再|所以|因此|因為|如果|即使|雖然|只要|"
    r"都|意思就是|意思是|提醒|這些|這個|這種|這樣|這|它們|它|那)"
)
_CONTEXT_PRONOUN_START = re.compile(
    r"^(?:這[一二三四五六七八九十兩幾]?[個種些項點段類]|這樣|它們|它|這也|這就|這不|這是|這跟|這比|這一段)"
)
_DANGLING_END = re.compile(
    r"(?:是|就是|在於|包括|例如|比如|因為|所以|但是|而且|以及|和|或|的|與|把|讓|對|跟|來說|而言|"
    r"之外|以外|之後|之前|之間|的時候|時)$"
)
_CONDITIONAL_START = re.compile(r"^(?:就算|如果|假如|即使|雖然|只要|一旦|若|當|除非|無論|不管)")
_OPENERS = "「『（(“《〈【"
_PAIRED_CLOSERS = "」』）)”》〉】"
MIN_BEAT_SCORE = 0.3


def _brackets_balanced(text):
    return all(
        text.count(opener) == text.count(closer)
        for opener, closer in zip(_OPENERS, _PAIRED_CLOSERS)
    )


def clean_spoken(text):
    """移除情緒標籤與多餘空白；不更動任何實際口播用字。"""
    return re.sub(r"\s+", " ", _EMOTION_TAG.sub("", str(text or ""))).strip()


# 數字後面緊接的單位：切斷時必須把整個「數字＋單位」留在同一側，
# 絕不在「7」與「月」之間切開（否則「7月」變成孤數字「7」上屏）。
_NUMBER_UNIT_PREFIXES = (
    "億美元", "萬美元", "億元", "萬元", "萬枚", "億枚",
    "美元", "美金", "季度", "小時", "分鐘",
    "%", "％", "萬", "億", "兆", "元", "枚", "顆", "倍", "點",
    "年", "月", "週", "周", "日", "天", "秒", "季",
)


def truncate_at_token_boundary(text, limit):
    """把 text 截到最多 limit 字，但絕不在一個詞／數字／數字＋單位中間切斷。

    切點若落在連續 ASCII 字母／數字串（ETF、BTC、V2、47,795）內、數字
    （千分位逗點／小數點）中間，或數字與其單位（「7月」的「月」、
    「5.71億美元」的「億美元」）之間，一律退回該串／該數字的開頭。
    回傳的字串可能比 limit 短，但永遠是完整詞（presentation.py 的
    _truncate_at_token_boundary 與此同一邏輯，改寫時兩邊同步）。
    """
    text = str(text or "")
    if len(text) <= limit or limit <= 0:
        return text[:max(0, limit)]
    cut = limit
    # ASCII 連續串內：退回該串開頭。
    if (
        cut < len(text)
        and text[cut - 1].isascii() and text[cut - 1].isalnum()
        and text[cut].isascii() and text[cut].isalnum()
    ):
        while cut > 0 and text[cut - 1].isascii() and text[cut - 1].isalnum():
            cut -= 1
    # 數字中間（千分位／小數點）：退回該數字開頭。
    if (
        cut > 0 and cut < len(text)
        and (text[cut - 1].isdigit() or text[cut - 1] in ",.")
        and text[cut].isdigit()
    ):
        while cut > 0 and (text[cut - 1].isdigit() or text[cut - 1] in ",."):
            cut -= 1
    # 數字與單位之間（「7」與「月」之間）：退回該數字開頭。
    if cut > 0 and cut < len(text) and text[cut - 1].isdigit():
        rest = text[cut:]
        if any(rest.startswith(unit) for unit in _NUMBER_UNIT_PREFIXES):
            while cut > 0 and (text[cut - 1].isdigit() or text[cut - 1] in ",."):
                cut -= 1
    return text[:cut].rstrip(" ，、；：, ")


def _terms(text):
    """相似度用詞彙：中日韓連續字的雙字組，加上小寫英數詞。"""
    text = clean_spoken(text)
    terms = set()
    for run in _CJK.findall(text):
        if len(run) == 1:
            terms.add(run)
        for index in range(len(run) - 1):
            terms.add(run[index:index + 2])
    for token in _LATIN.findall(text):
        token = token.lower()
        if len(token) >= 2 or token.isdigit():
            terms.add(token)
    return terms


def _containment(needle_terms, haystack_terms):
    if not needle_terms or not haystack_terms:
        return 0.0
    return len(needle_terms & haystack_terms) / float(len(needle_terms))


def normalize_segments(segments):
    """把 (文字, 秒數) 或 dict 形式的逐句資料整理成含起始秒數的清單。"""
    rows = []
    cursor = 0.0
    for item in segments or []:
        if isinstance(item, dict):
            text, duration, start = item.get("text"), item.get("duration"), item.get("start")
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            text, duration, start = item[0], item[1], None
        else:
            continue
        try:
            duration = float(duration)
        except (TypeError, ValueError):
            continue
        if duration != duration or duration <= 0:
            continue
        try:
            start = float(start) if start is not None else cursor
        except (TypeError, ValueError):
            start = cursor
        text = clean_spoken(text)
        cursor = start + duration
        if not text:
            continue
        rows.append({"text": text, "start": round(start, 3), "duration": round(duration, 3)})
    return rows


def split_sentences(text):
    """依句末標點切句，回傳 (句子, 在原文中的起始字元位置)。"""
    text = clean_spoken(text)
    rows = []
    start = 0
    index = 0
    length = len(text)
    while index < length:
        if text[index] in _SENTENCE_END:
            end = index + 1
            while end < length and (text[end] in _CLOSERS or text[end] in _SENTENCE_END):
                end += 1
            piece = text[start:end]
            stripped = piece.strip()
            if stripped:
                rows.append((stripped, start + (len(piece) - len(piece.lstrip()))))
            start = end
            index = end
            continue
        index += 1
    tail = text[start:]
    if tail.strip():
        rows.append((tail.strip(), start + (len(tail) - len(tail.lstrip()))))
    return rows


def _strip_edges(text):
    text = str(text or "").strip()
    # 去掉句末標點，但成對的引號／括號要保留：「數位黃金」不能變成「數位黃金。
    trailing = ""
    while True:
        stripped = text.rstrip(_SENTENCE_END + "，,、：: ")
        if stripped and stripped[-1] in _CLOSERS:
            trailing = stripped[-1] + trailing
            text = stripped[:-1]
            continue
        text = stripped
        break
    for closer in trailing:
        position = _PAIRED_CLOSERS.find(closer)
        if position >= 0 and text.count(_OPENERS[position]) > text.count(closer):
            text += closer
    previous = None
    while previous != text:
        previous = text
        text = _LEAD_WITH_PUNCT.sub("", text)
        text = _LEAD_CONNECTIVE.sub("", text)
    return text.strip("，,、：: ")


def _phrase_score(text):
    score = 0.0
    if _NUMBER.search(text):
        score += 1.2
    latin = {token.lower() for token in _LATIN.findall(text) if not token.isdigit() and len(token) >= 2}
    score += min(1.5, 0.6 * len(latin))
    score += min(2.4, 0.8 * sum(1 for marker in _KEY_MARKERS if marker in text))
    if _QUESTION.search(text):
        score -= 2.2
    if _BANTER.search(text):
        # 主持人串場、玩笑與招呼語不是內容重點。
        score -= 3.0
    return score


def score_sentence(sentence, *, title_terms=None, is_last=False):
    """估計一句口播是否值得放上投影片；只用於排序，不改變文字。"""
    text = clean_spoken(sentence)
    length = len(text)
    score = _phrase_score(text)
    if length < 10:
        score -= 3.0
    elif length <= 70:
        score += 0.6
    elif length > 110:
        score -= 0.6
    if title_terms:
        score += min(1.5, 3.0 * _containment(title_terms, _terms(text)))
    if is_last:
        score += 0.4
    if _CONTEXT_PRONOUN_START.match(_strip_edges(text)):
        # 以「這些／它」開頭的句子離開上下文後不易理解，降低優先順序。
        score -= 0.6
    return round(score, 3)


def key_phrase(sentence, max_chars=30):
    """從一句口播摘出不超過 max_chars 的連續原文片段。"""
    max_chars = max(8, int(max_chars))
    text = _strip_edges(clean_spoken(sentence))
    if not text:
        return ""
    if len(text) <= max_chars:
        return text
    spans = []
    start = 0
    for index, char in enumerate(text):
        if char in _CLAUSE_DELIMITERS:
            if text[start:index].strip():
                spans.append((start, index))
            start = index + 1
    if text[start:].strip():
        spans.append((start, len(text)))
    best = None
    for first in range(len(spans)):
        # 前一個子句若是「……的結論是：」這類引言，本子句才是真正的重點內容。
        introduced = first > 0 and bool(
            _DANGLING_END.search(text[spans[first - 1][0]:spans[first - 1][1]].strip())
        )
        for last in range(first, min(len(spans), first + 3)):
            window = _strip_edges(text[spans[first][0]:spans[last][1]])
            if len(window) > max_chars or len(window) < 6:
                continue
            score = _phrase_score(window) + 0.03 * len(window)
            if introduced:
                score += 1.2
            elif first == 0:
                # 從句首開始的片段保有主詞，語意最完整。
                score += 0.8
            elif _DANGLING_START.match(window):
                score -= 1.6
            if last == len(spans) - 1:
                score += 0.4
            if _DANGLING_END.search(window):
                # 以「……的是」「因為」收尾代表話只說了一半。
                score -= 3.0
            if last == first and _CONDITIONAL_START.match(window):
                # 只有條件子句、沒有結果子句，單獨呈現沒有意義。
                score -= 2.0
            if len(window) < 10:
                score -= 0.6
            if not _brackets_balanced(window):
                # 引號只出現一半的片段不能單獨呈現。
                score -= 6.0
            if best is None or score > best[0]:
                best = (score, window)
    if best is not None:
        return best[1]
    clause = max(
        (_strip_edges(text[begin:end]) for begin, end in spans),
        key=lambda value: (_phrase_score(value), -abs(len(value) - max_chars)),
        default=text,
    ) or text
    if len(clause) <= max_chars:
        return clause
    cut = clause[:max_chars - 1]
    for boundary in ("、", " "):
        position = cut.rfind(boundary)
        if position >= max_chars - 9:
            cut = cut[:position]
            break
    return cut.rstrip("，,、：:；; ") + "…"


def _timed_sentences(segments, title_terms=None):
    rows = []
    for segment_index, segment in enumerate(segments):
        text = segment["text"]
        total = max(1, len(text))
        sentences = split_sentences(text)
        for sentence_index, (sentence, offset) in enumerate(sentences):
            rows.append({
                "text": sentence,
                "segment": segment_index,
                "start": segment["start"] + segment["duration"] * offset / total,
                "is_last": sentence_index == len(sentences) - 1,
                "score": score_sentence(
                    sentence, title_terms=title_terms,
                    is_last=sentence_index == len(sentences) - 1 and len(sentences) > 1,
                ),
            })
    return rows


def _presentation_penalty(phrase):
    """片段單獨放上畫面時的可讀性扣分：承接詞開頭、只有條件句、被截斷、過短、引號不成對。"""
    penalty = 0.0
    if _DANGLING_START.match(phrase) or _CONDITIONAL_START.match(phrase):
        penalty += 1.6
    if _DANGLING_END.search(phrase.rstrip("…")):
        penalty += 1.6
    if phrase.endswith("…"):
        penalty += 1.4
    if len(phrase) < 10:
        penalty += 0.8
    if not _brackets_balanced(phrase):
        penalty += 3.0
    return penalty


def _is_near_duplicate(phrase, others):
    terms = _terms(phrase)
    if not terms:
        return True
    for other in others:
        other_terms = _terms(other)
        if not other_terms:
            continue
        smaller = min(len(terms), len(other_terms))
        if smaller and len(terms & other_terms) / float(smaller) >= 0.8:
            return True
    return False


def extract_narration_beats(
    segments, *, title="", max_chars=30, seconds_per_beat=16.0, min_gap=7.0, max_beats=60,
):
    """依口播逐句時間產生「重點節拍」：每段口播挑出最關鍵的句子與其出現時間。

    回傳 [{"text": 摘錄片段, "start": 頁內秒數, "score": 分數, "segment": 口播段落索引}]。
    """
    rows = normalize_segments(segments)
    if not rows:
        return []
    title_terms = _terms(title)
    sentences = _timed_sentences(rows, title_terms)
    for item in sentences:
        # 以「實際會顯示的片段」評分：離開上下文就讀不懂的片段不上畫面。
        item["phrase"] = key_phrase(item["text"], max_chars)
        item["score"] = round(item["score"] - _presentation_penalty(item["phrase"]), 3)
    chosen = []
    for segment_index, segment in enumerate(rows):
        candidates = [item for item in sentences if item["segment"] == segment_index]
        quota = max(1, min(3, int(round(segment["duration"] / max(1.0, float(seconds_per_beat))))))
        ranked = sorted(candidates, key=lambda item: (-item["score"], item["start"]))
        chosen.extend(item for item in ranked[:quota] if item["score"] >= MIN_BEAT_SCORE)
    chosen.sort(key=lambda item: item["start"])
    beats = []
    for item in chosen:
        phrase = item["phrase"]
        if len(phrase) < 6:
            continue
        if _is_near_duplicate(phrase, [title] + [beat["text"] for beat in beats]):
            continue
        beat = {
            "text": phrase, "start": round(max(0.0, item["start"]), 3),
            "score": item["score"], "segment": item["segment"],
        }
        if beats and beat["start"] - beats[-1]["start"] < float(min_gap):
            # 兩個重點太接近時只保留分數較高者，避免文字在觀眾讀完前就被換掉。
            if beat["score"] > beats[-1]["score"] + 0.5 and (
                len(beats) < 2 or beat["start"] - beats[-2]["start"] >= float(min_gap)
            ):
                beats[-1] = beat
            continue
        beats.append(beat)
    max_beats = max(1, int(max_beats))
    while len(beats) > max_beats:
        weakest = min(range(len(beats)), key=lambda index: (beats[index]["score"], -index))
        beats.pop(weakest)
    return beats


def align_points_to_narration(points, segments, duration, *, min_gap=1.5, min_similarity=0.18):
    """把編輯撰寫的重點對齊到口播真正提到它的時間。

    以「重點詞彙被口播句子涵蓋的比例」計分，並要求時間順序與重點順序一致；
    找不到足夠相似句子的重點，改以前後已對齊的重點內插。
    回傳 {"times": [...], "matched": [...], "similarity": [...]}。
    """
    texts = [clean_spoken(point) for point in points or []]
    count = len(texts)
    try:
        total = max(0.0, float(duration))
    except (TypeError, ValueError):
        total = 0.0
    if count == 0:
        return {"times": [], "matched": [], "similarity": []}
    fallback = [round(total * (index + 0.5) / count, 3) for index in range(count)]
    rows = normalize_segments(segments)
    sentences = _timed_sentences(rows) if rows else []
    if not sentences or total <= 0:
        return {"times": _enforce_order(fallback, total, min_gap), "matched": [False] * count,
                "similarity": [0.0] * count}
    sentence_terms = [_terms(item["text"]) for item in sentences]
    similarity = [
        [_containment(_terms(text), terms) for terms in sentence_terms]
        for text in texts
    ]
    # 動態規劃：重點 i 對應句子 j，且句子索引不可倒退。
    sentence_count = len(sentences)
    negative = float("-inf")
    best = [[negative] * sentence_count for _ in range(count)]
    back = [[-1] * sentence_count for _ in range(count)]
    for column in range(sentence_count):
        best[0][column] = similarity[0][column]
    for row in range(1, count):
        running, running_index = negative, -1
        for column in range(sentence_count):
            # 允許相同句子（column）對應連續兩個重點，後續再以最小間隔拉開。
            if best[row - 1][column] > running:
                running, running_index = best[row - 1][column], column
            if running > negative:
                best[row][column] = running + similarity[row][column]
                back[row][column] = running_index
    column = max(range(sentence_count), key=lambda index: (best[count - 1][index], -index))
    assignment = [0] * count
    for row in range(count - 1, -1, -1):
        assignment[row] = column
        column = back[row][column] if row > 0 else column
    scores = [similarity[row][assignment[row]] for row in range(count)]
    matched = [score >= float(min_similarity) for score in scores]
    times = [
        float(sentences[assignment[row]]["start"]) if matched[row] else None
        for row in range(count)
    ]
    for row in range(count):
        if times[row] is not None:
            continue
        previous = next((index for index in range(row - 1, -1, -1) if times[index] is not None), None)
        following = next((index for index in range(row + 1, count) if matched[index]), None)
        low = times[previous] if previous is not None else 0.0
        high = float(sentences[assignment[following]]["start"]) if following is not None else total
        low_index = previous if previous is not None else -1
        high_index = following if following is not None else count
        times[row] = low + (high - low) * (row - low_index) / float(high_index - low_index)
    return {
        "times": _enforce_order(times, total, min_gap),
        "matched": matched,
        "similarity": [round(score, 3) for score in scores],
    }


def _enforce_order(times, total, min_gap):
    """確保時間遞增、彼此至少相隔 min_gap，且不晚於本頁口播結束。"""
    count = len(times)
    if not count:
        return []
    gap = min(float(min_gap), total / float(count + 1)) if total > 0 else 0.0
    result = []
    for index, value in enumerate(times):
        value = max(0.0, float(value or 0.0))
        if result:
            value = max(value, result[-1] + gap)
        result.append(value)
    latest = max(0.0, total - gap)
    for index in range(count - 1, -1, -1):
        limit = latest - gap * (count - 1 - index)
        result[index] = max(0.0, min(result[index], limit))
    return [round(value, 3) for value in result]


def derive_key_points(dialogue_texts, *, title="", count=3, max_chars=28):
    """從一整幕口播依前、中、後段各摘出一個重點，作為投影片的章節重點。"""
    texts = [clean_spoken(text) for text in dialogue_texts or []]
    segments = [(text, max(1.0, len(text) / 4.5)) for text in texts if text]
    rows = normalize_segments(segments)
    if not rows:
        return []
    count = max(1, int(count))
    sentences = [
        item for item in _timed_sentences(rows, _terms(title))
        if item["score"] >= MIN_BEAT_SCORE
    ]
    if not sentences:
        return []
    total = rows[-1]["start"] + rows[-1]["duration"]
    for item in sentences:
        phrase = key_phrase(item["text"], max_chars)
        item["phrase"] = phrase
        # 章節重點會長時間停留在畫面上，必須脫離上下文也讀得懂：
        # 以承接詞或代名詞開頭、或被截斷的片段都往後排。
        item["rank"] = item["score"] - _presentation_penalty(phrase)
    chosen = []
    for bucket in range(count):
        low, high = total * bucket / count, total * (bucket + 1) / count
        candidates = sorted(
            (item for item in sentences if low <= item["start"] < high and item not in chosen),
            key=lambda item: (-item["rank"], item["start"]),
        )
        for item in candidates:
            phrase = item["phrase"]
            if len(phrase) < 6 or _is_near_duplicate(
                phrase, [title] + [row["phrase"] for row in chosen]
            ):
                continue
            chosen.append(item)
            break
    if len(chosen) < count:
        for item in sorted(sentences, key=lambda row: (-row["rank"], row["start"])):
            if len(chosen) >= count:
                break
            if item in chosen:
                continue
            phrase = item["phrase"]
            if len(phrase) < 6 or _is_near_duplicate(
                phrase, [title] + [row["phrase"] for row in chosen]
            ):
                continue
            chosen.append(item)
    # 依口播出現順序排列，讓投影片上的重點順序與講述順序一致。
    chosen.sort(key=lambda item: item["start"])
    return [item["phrase"] for item in chosen[:count]]
