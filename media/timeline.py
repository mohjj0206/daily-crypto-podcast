"""旁白對話錨點與投影片時間軸計算。"""

import re


def normalize_speaker_key(role):
    """將節目角色名稱統一映射至 F（以太喵）或 M（比特汪）。"""
    value = str(role or "").strip().lower()
    if value in ("女", "f", "female", "cat", "以太喵"):
        return "F"
    if value in ("男", "m", "male", "dog", "比特汪"):
        return "M"
    raise ValueError(f"Unknown podcast speaker role: {role!r}")


def append_speaker_interval(intervals, role, start, end, *, merge_adjacent=True, tolerance=1e-6):
    """把單句 TTS 的說話區間寫入共用時間軸，並合併相鄰同主持人區間。"""
    speaker = normalize_speaker_key(role)
    start, end = float(start), float(end)
    if start < 0 or end <= start:
        raise ValueError(f"Invalid speaker interval: {start:.6f}s–{end:.6f}s")
    bucket = intervals.setdefault(speaker, [])
    if merge_adjacent and bucket and abs(float(bucket[-1][1]) - start) <= tolerance:
        bucket[-1] = (float(bucket[-1][0]), end)
    else:
        bucket.append((start, end))
    return bucket[-1]



class NarrationTimeline:
    """跨節目共用的旁白時鐘；同時維護絕對時間、經過時間與主持人區間。"""

    def __init__(self, start_time=0.0):
        self.start_time = float(start_time)
        if self.start_time < 0:
            raise ValueError("Narration timeline start time cannot be negative.")
        self.cursor = self.start_time
        self.speaker_intervals = {"F": [], "M": []}

    @property
    def elapsed(self):
        return self.cursor - self.start_time

    def advance(self, duration):
        """推進沒有主持人標記的音訊／字幕片段，仍使用同一權威時鐘。"""
        duration = float(duration)
        if duration <= 0:
            raise ValueError(f"Narration segment duration must be positive: {duration}")
        start = self.cursor
        end = start + duration
        self.cursor = end
        return start, end

    def append_group(self, segments):
        """將一個頁面／卡片的多句旁白作為原子群組加入共用時鐘。

        segments 為 (speaker_role, tts_duration) 序列。先完整驗證輸入，
        再寫入區間，避免卡片資料錯誤時留下半套時間軸。
        回傳絕對起訖秒數及每句的 (start, end)。
        """
        normalized = []
        for role, duration in segments:
            speaker = normalize_speaker_key(role)
            duration = float(duration)
            if duration <= 0:
                raise ValueError(
                    f"Narration segment duration must be positive: {duration}"
                )
            normalized.append((speaker, duration))
        if not normalized:
            raise ValueError("Narration group must contain at least one segment.")

        group_start = self.cursor
        ranges = [
            self.append(speaker, duration)
            for speaker, duration in normalized
        ]
        return {
            "start": group_start,
            "end": self.cursor,
            "segments": ranges,
        }

    def append(self, role, duration):
        """推進口播片段並同步記錄主持人說話區間。"""
        start, end = self.advance(duration)
        append_speaker_interval(self.speaker_intervals, role, start, end)
        return start, end


def rebase_speaker_intervals(
    intervals, source_start, source_end, target_offset=0.0, *, tolerance=1e-6
):
    """裁切來源時間窗並平移到新片段時間軸，供 Shorts／章節拼接共用。"""
    source_start = float(source_start)
    source_end = float(source_end)
    target_offset = float(target_offset)
    if source_end <= source_start:
        return {"F": [], "M": []}
    rebased = {"F": [], "M": []}
    for role in ("F", "M"):
        for start, end in (intervals or {}).get(role, []):
            clipped_start = max(source_start, float(start))
            clipped_end = min(source_end, float(end))
            if clipped_end - clipped_start <= tolerance:
                continue
            append_speaker_interval(
                rebased,
                role,
                target_offset + clipped_start - source_start,
                target_offset + clipped_end - source_start,
                tolerance=tolerance,
            )
    return rebased


def speaker_interval_expression(intervals):
    """將說話區間轉成 FFmpeg enable 表達式；無區間時安全回傳 0。"""
    return "+".join(
        f"between(t,{float(start):.6f},{float(end):.6f})"
        for start, end in (intervals or [])
        if float(end) > float(start)
    ) or "0"


# ── 投影片時間與對話提取 ──────────────────────────────────────────

def extract_dialogues_and_slide_anchors(script, slide_count, normalize_dialogue=None):
    dialogues = []
    first_anchor_dialogue_indexes = {}
    slide_anchor_pattern = re.compile(r"\[SLIDE_(\d+)\]")
    for line in script.splitlines():
        match = re.match(r"^(男|女)[：:]\s*(.+)", line.strip())
        if not match:
            continue
        raw_dialogue_text = match.group(2).strip()
        # 腳本模型偶爾會把下一位主持人的「女：／男：」接在同一行，
        # 造成前一位 TTS 把角色標記一起唸出、字幕也把標記顯示出來。
        # 在 TTS 合成前先切回真正的逐句雙主持人片段，讓語音、字幕與嘴型
        # 共用正確的 speaker timeline，而不是只在字幕端隱藏標籤。
        inline_speaker_pattern = re.compile(
            r"(?<=[。！？!?；;，,、\s])(男|女)[：:]"
        )
        inline_markers = list(inline_speaker_pattern.finditer(raw_dialogue_text))
        dialogue_parts = [(match.group(1), raw_dialogue_text[:inline_markers[0].start()].strip())] if inline_markers else [(match.group(1), raw_dialogue_text)]
        for marker_index, marker in enumerate(inline_markers):
            part_end = inline_markers[marker_index + 1].start() if marker_index + 1 < len(inline_markers) else len(raw_dialogue_text)
            dialogue_parts.append((marker.group(1), raw_dialogue_text[marker.end():part_end].strip()))

        for role, raw_part in dialogue_parts:
            marker_matches = list(slide_anchor_pattern.finditer(raw_part))
            dialogue_text = slide_anchor_pattern.sub("", raw_part).strip()
            if normalize_dialogue is not None:
                dialogue_text = normalize_dialogue(dialogue_text)
            if not dialogue_text:
                continue

            for marker_match in marker_matches:
                slide_number = int(marker_match.group(1))
                if 1 <= slide_number <= slide_count:
                    first_anchor_dialogue_indexes.setdefault(
                        slide_number, len(dialogues)
                    )
                    break
            dialogues.append((role, dialogue_text))

    ordered_anchor_points = []
    last_dialogue_index = -1
    for slide_number in range(1, slide_count + 1):
        dialogue_index = first_anchor_dialogue_indexes.get(slide_number)
        if dialogue_index is not None and dialogue_index > last_dialogue_index:
            ordered_anchor_points.append((slide_number, float(dialogue_index)))
            last_dialogue_index = dialogue_index

    if not dialogues:
        return dialogues, {}

    anchor_points = {1: 0.0, slide_count: float(len(dialogues))}
    anchor_points.update(ordered_anchor_points)
    known_slides = sorted(anchor_points)
    positions = {}
    for slide_number in range(1, slide_count + 1):
        if slide_number in anchor_points:
            positions[slide_number] = anchor_points[slide_number]
            continue

        previous_slide = max(
            known for known in known_slides if known < slide_number
        )
        next_slide = min(
            known for known in known_slides if known > slide_number
        )
        previous_index = anchor_points[previous_slide]
        next_index = anchor_points[next_slide]
        fraction = (slide_number - previous_slide) / (next_slide - previous_slide)
        positions[slide_number] = previous_index + fraction * (
            next_index - previous_index
        )

    min_gap = len(dialogues) / (slide_count * 1000)
    ordered_positions = [
        min(max(positions[slide_number], 0.0), float(len(dialogues)) - min_gap)
        for slide_number in range(1, slide_count + 1)
    ]
    for index in range(1, slide_count):
        ordered_positions[index] = max(
            ordered_positions[index], ordered_positions[index - 1] + min_gap
        )
    for index in range(slide_count - 2, -1, -1):
        ordered_positions[index] = min(
            ordered_positions[index], ordered_positions[index + 1] - min_gap
        )

    slide_anchor_positions = {
        slide_number: ordered_positions[slide_number - 1]
        for slide_number in range(1, slide_count + 1)
    }
    return dialogues, slide_anchor_positions


def calculate_slide_durations(slide_start_times, speech_duration, video_intro_duration, slide_count, outro_pause):
    expected_slides = set(range(1, slide_count + 1))
    if set(slide_start_times) != expected_slides:
        raise RuntimeError(
            "Slide timing requires one start time for every slide; received "
            f"{sorted(slide_start_times)}."
        )

    durations = []
    for slide_number in range(1, slide_count + 1):
        start_time = slide_start_times[slide_number]
        end_time = (
            slide_start_times[slide_number + 1]
            if slide_number < slide_count
            else video_intro_duration + speech_duration + outro_pause
        )
        duration = end_time - start_time
        if duration <= 0:
            raise RuntimeError(
                f"Slide {slide_number} has invalid anchor timing: "
                f"{start_time:.3f}s to {end_time:.3f}s."
            )
        durations.append(duration)
    return durations


def compute_slide_reveal_timestamps(results, slide_anchor_positions, slide_count, visual_slides=None):
    """以 TTS 句錨點計算揭示時間，並限制在各頁實際口播區間內。"""
    ordered = sorted(results, key=lambda item: item[0])
    durations = {idx: max(0.0, float(dur)) for idx, _fn, _line, dur in ordered}
    starts = {}
    cursor = 0.0
    for idx, _fn, _line, dur in ordered:
        starts[idx] = cursor
        cursor += max(0.0, float(dur))

    def absolute_anchor(position):
        position = max(0.0, float(position))
        dialogue_index = int(position)
        fraction = position - dialogue_index
        absolute = starts.get(dialogue_index, cursor)
        if dialogue_index in durations:
            absolute += durations[dialogue_index] * fraction
        return min(cursor, max(0.0, absolute))

    reveal_map = {}
    visual_slides = visual_slides or []
    for slide_number in range(1, slide_count + 1):
        anchor = slide_anchor_positions.get(slide_number)
        if anchor is None:
            reveal_map[slide_number] = []
            continue

        page_start = absolute_anchor(anchor)
        next_anchor = slide_anchor_positions.get(slide_number + 1)
        page_end = absolute_anchor(next_anchor) if next_anchor is not None else cursor
        page_duration = max(0.0, page_end - page_start)

        slide = visual_slides[slide_number - 1] if slide_number <= len(visual_slides) else {}
        timeline = slide.get("_body_timeline") or []
        stamps = []
        for item in timeline:
            try:
                dialogue_index = int(item["dialogue_index"])
                fragment_index = int(item.get("fragment_index", 0))
                fragment_count = max(1, int(item.get("fragment_count", 1)))
                duration = durations[dialogue_index]
                dialogue_start = starts[dialogue_index]
            except (KeyError, TypeError, ValueError):
                continue
            fraction = min(0.95, max(0.0, fragment_index / fragment_count))
            absolute_time = dialogue_start + duration * fraction
            stamps.append(min(page_duration, max(0.0, absolute_time - page_start)))

        # 第一個重點在頁面切入時顯示；其餘重點不得晚於本頁口播結束。
        if stamps:
            stamps[0] = 0.0
            min_gap = min(0.05, page_duration / max(1, len(stamps) - 1))
            stamps = [round(value, 3) for value in stamps]
            for index in range(1, len(stamps)):
                latest = page_duration - min_gap * (len(stamps) - 1 - index)
                stamps[index] = round(
                    min(latest, max(stamps[index], stamps[index - 1] + min_gap)),
                    3,
                )
        reveal_map[slide_number] = stamps

    return reveal_map

def distribute_reveal_timestamps(n_lines, total_dur, dialogue_segments=None):
    """依實際 TTS 句長與文字長度安排重點揭示時間。"""
    if n_lines <= 0:
        return []
    total = max(0.0, float(total_dur))
    if total <= 0:
        return []
    segments = []
    for item in dialogue_segments or []:
        try:
            spoken = str(item[0] or "").strip()
            duration = max(0.0, float(item[1]))
        except (TypeError, ValueError, IndexError):
            continue
        if spoken and duration > 0:
            segments.append((len(spoken), duration))
    if not segments:
        # 缺少逐句資料時保留安全退化路徑；這不是語意級同步。
        return [round(total * (i + 1) / n_lines, 3) for i in range(n_lines)]

    total_chars = sum(chars for chars, _duration in segments)
    anchors = []
    for i in range(n_lines):
        target = total_chars * (i + 0.5) / n_lines
        consumed_chars = 0
        elapsed = 0.0
        anchor = total
        for chars, duration in segments:
            if consumed_chars + chars >= target:
                fraction = (target - consumed_chars) / max(1, chars)
                anchor = elapsed + duration * max(0.0, min(1.0, fraction))
                break
            consumed_chars += chars
            elapsed += duration
        anchors.append(round(max(0.05, min(total, anchor)), 3))

    # 確保時間嚴格遞增，避免多個短重點在同一影格同時觸發。
    for i in range(1, len(anchors)):
        anchors[i] = max(anchors[i], round(anchors[i - 1] + 0.08, 3))
    return [min(total, value) for value in anchors]



def densify_reveal_timestamps(anchors, total_dur, max_gap=8.0):
    """J-R4: insert focus timestamps so no gap exceeds max_gap.

    Gaps are measured against the scene boundaries (0 and total_dur) as
    well as between consecutive anchors, so the returned list "covers"
    the whole scene: sorted([0] + result + [total_dur]) has max gap
    <= max_gap. Anchors at exactly total_dur are kept (a card revealed
    at the last frame is still a reveal); 0 is never returned.
    """
    total = max(0.0, float(total_dur))
    if total <= 0:
        return []
    gap = max(0.5, float(max_gap))
    points = sorted({
        round(float(a), 3)
        for a in (anchors or [])
        if _is_finite_number(a) and 0 < float(a) <= total
    })
    if not points:
        if total > gap:
            points = [round(total / 2, 3)]
        else:
            return []
    changed = True
    while changed:
        changed = False
        bounds = [0.0] + [p for p in points if p < total] + [total]
        for index in range(len(bounds) - 1):
            if bounds[index + 1] - bounds[index] > gap + 1e-9:
                mid = round((bounds[index] + bounds[index + 1]) / 2, 3)
                if 0 < mid < total and mid not in points:
                    points.append(mid)
                    points.sort()
                    changed = True
                    break
    return points


def _is_finite_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return number == number and number not in (float("inf"), float("-inf"))


_SENTENCE_END_CHARS = "。！？!?；;"


def _split_text_into_sentences(text):
    """Split narration text at sentence-end punctuation (mirrors
    scripts/narration_beats.split_sentences, without importing scripts)."""
    text = str(text or "")
    rows = []
    start = 0
    index = 0
    length = len(text)
    while index < length:
        if text[index] in _SENTENCE_END_CHARS:
            end = index + 1
            while end < length and text[end] in "」』）)”’》〉】":
                end += 1
            piece = text[start:end].strip()
            if piece:
                rows.append(piece)
            start = end
            index = end
            continue
        index += 1
    tail = text[start:].strip()
    if tail:
        rows.append(tail)
    return rows


def split_dialogue_into_beats(segments, max_sentences=3, max_seconds=20.0):
    """J-R4: split narration segments into beats of <= max_sentences and <= max_seconds.

    Segments may be (text, duration) tuples or {"text": ..., "duration": ...}
    dicts (the normalized _narration_segments form). A single sentence
    longer than max_seconds stays alone in its beat: sentences are never
    cut in the middle.

    P 輪（O 輪第 14 項）：一段超過 max_seconds 的「單一 segment」以前整段
    留在同一個 beat——Mini Story 的 segment 是一整組對話（一個主持人
    一次發言），O 輪公式幕就這樣出現 29.376 秒單一 beat、同一張公式圖
    靜止 24 秒以上。現在先把這種長 segment 在句末標點處拆成句子，秒數
    按字數比例分攤（總秒數不變），再按既有規則分 beat：拆完每個 beat
    各拿自己的圖表態／版型／鏡頭運動，長幕內部就有可見的視覺事件。
    只有「單一句子」本身超過 max_seconds 時才無法再拆，仍獨佔一個 beat
    （那是草稿層要拆句的問題，見 split 呼叫端的 unfixable 回報）。
    """
    expanded = []
    for item in segments or []:
        if isinstance(item, dict):
            text, duration = item.get("text", ""), item.get("duration", 0)
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            text, duration = item[0], item[1]
        else:
            continue
        try:
            duration = float(duration)
        except (TypeError, ValueError):
            continue
        if duration <= 0 or not str(text or "").strip():
            continue
        text = str(text)
        if duration > float(max_seconds):
            sentences = _split_text_into_sentences(text)
            if len(sentences) > 1:
                total_chars = sum(len(sentence) for sentence in sentences)
                allotted = []
                used = 0.0
                for position, sentence in enumerate(sentences):
                    if position == len(sentences) - 1:
                        share = round(duration - used, 3)
                    else:
                        share = round(duration * len(sentence) / total_chars, 3) if total_chars else 0.0
                        used += share
                    allotted.append((sentence, max(0.0, share)))
                expanded.extend(allotted)
                continue
        expanded.append((text, duration))
    beats = []
    current = []
    current_dur = 0.0
    for text, duration in expanded:
        if current and (len(current) >= max_sentences or current_dur + duration > max_seconds):
            beats.append(current)
            current, current_dur = [], 0.0
        current.append((str(text), duration))
        current_dur += duration
    if current:
        beats.append(current)
    return beats
