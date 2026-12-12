"""Shared layout constants for YouTube Shorts' mobile UI-safe composition."""
import re


SHORTS_SUBTITLE_BASELINE_RATIO = 0.78

# L-R5：Mini Story Shorts 專用字幕 baseline。共用 0.78（y≈1498）時，
# 燒錄字幕會貼著資訊卡下緣（卡片底約 1430–1452）。Mini Story 的
# .copy 區改為 bottom:460px（底緣 1460）後，字幕 baseline 移到
# 1560（ratio 0.8125）：字幕頂約 1496，與卡片底至少留 36px；字幕
# 底 1560 與主持人頭像頂 1573 仍有 13px。Daily／教學 Shorts 不動，
# 仍用共用 0.78。
MINI_STORY_SHORTS_SUBTITLE_BASELINE_RATIO = 0.8125

# 這些詞要整組換行，避免「簽／章」、「量子電／腦」這類單字斷行。
_KEEP_TOGETHER = (
    "橢圓曲線簽章",
    "橢圓曲線",
    "量子電腦",
    "量子威脅",
    "ECDSA",
    "Schnorr",
    "Shor",
)


def shorts_subtitle_baseline_y(frame_height):
    """Place captions above the lower platform-control overlay area."""
    height = int(frame_height)
    if height <= 0:
        raise ValueError("Shorts frame height must be positive.")
    return int(round(height * SHORTS_SUBTITLE_BASELINE_RATIO))


def mini_story_shorts_subtitle_baseline_y(frame_height):
    """Mini Story Shorts subtitle baseline (L-R5); see the constant above."""
    height = int(frame_height)
    if height <= 0:
        raise ValueError("Shorts frame height must be positive.")
    return int(round(height * MINI_STORY_SHORTS_SUBTITLE_BASELINE_RATIO))


def _char_units(ch):
    if ch.isspace():
        return 0.35
    if ord(ch) < 128:
        return 0.55
    return 1.0


def _units(text):
    return sum(_char_units(ch) for ch in text)


def wrap_short_display_lines(text, max_units, max_lines=2):
    """把直式標題與資訊卡拆成均衡行，不在詞中間留下單字。

    中文約 1 個單位，英文約 0.55。優先在標點、空白，以及橢圓曲線、
    量子電腦、ECDSA 這類專名之前斷行。
    """
    raw = re.sub(r"\s+", " ", str(text or "")).strip()
    if not raw:
        return []
    max_units = float(max_units)
    max_lines = max(1, int(max_lines))
    if max_units <= 0 or max_lines == 1 or _units(raw) <= max_units + 0.01:
        return [raw]

    protected_starts = set()
    for token in _KEEP_TOGETHER:
        start = 0
        while True:
            found = raw.find(token, start)
            if found < 0:
                break
            if found > 0:
                protected_starts.add(found)
            start = found + max(1, len(token))

    def rank(index):
        if index <= 0 or index >= len(raw):
            return 0
        if raw[index] in "，。！？、；：":
            return 0
        if index in protected_starts:
            return 8
        prev = raw[index - 1]
        if prev in "，。！？、；：":
            return 7
        if prev in "／/":
            return 6
        if prev == " " or raw[index] == " ":
            return 5
        return 1

    lines = []
    cursor = 0
    while cursor < len(raw) and len(lines) < max_lines - 1:
        remaining = raw[cursor:]
        if _units(remaining) <= max_units + 0.01:
            lines.append(remaining.strip())
            cursor = len(raw)
            break
        best_index = None
        best_key = None
        acc = 0.0
        for offset in range(1, len(remaining)):
            acc += _char_units(remaining[offset - 1])
            if acc > max_units + 0.01:
                # 行尾標點懸掛：下一行不能以收尾標點開頭（rank 會把該斷點判 0 分），
                # 寧可本行多出一個全形字寬，把「，」留在行尾，也不要為了避開標點
                # 把「溫度計」拆成「溫度／計」。只允許多出的那一個字是收尾標點。
                if remaining[offset - 1] in "，。！？、；：）」』》〉】…" and acc <= max_units + 1.01:
                    score = rank(cursor + offset)
                    if score > 0:
                        left = remaining[:offset].strip()
                        right = remaining[offset:].strip()
                        if _units(left) >= 1.6 and _units(right) >= 1.6:
                            key = (score, acc, offset)
                            if best_key is None or key > best_key:
                                best_key = key
                                best_index = offset
                break
            score = rank(cursor + offset)
            if score <= 0:
                continue
            left = remaining[:offset].strip()
            right = remaining[offset:].strip()
            if _units(left) < 1.6 or _units(right) < 1.6:
                continue
            key = (score, acc, offset)
            if best_key is None or key > best_key:
                best_key = key
                best_index = offset
        if best_index is None:
            acc = 0.0
            best_index = 1
            for offset in range(1, len(remaining)):
                acc += _char_units(remaining[offset - 1])
                right_units = _units(remaining[offset:].strip())
                if acc <= max_units + 0.01 and right_units >= 1.6:
                    best_index = offset
                elif acc > max_units + 0.01:
                    break
        left = remaining[:best_index].strip()
        if not left:
            break
        lines.append(left)
        cursor += best_index
        while cursor < len(raw) and raw[cursor].isspace():
            cursor += 1
    if cursor < len(raw):
        tail = raw[cursor:].strip()
        if tail:
            lines.append(tail)
    lines = _pull_orphan_onto_previous_break(lines)
    return lines or [raw]


def _pull_orphan_onto_previous_break(lines):
    """最後一行若只剩一個字，就從上一行移一個字下來。"""
    if len(lines) < 2:
        return lines
    adjusted = list(lines)
    while len(adjusted) >= 2 and _units(adjusted[-1]) < 1.6 and _units(adjusted[-2]) > 2.4:
        previous = adjusted[-2]
        moved = previous[-1]
        adjusted[-2] = previous[:-1].rstrip()
        adjusted[-1] = (moved + adjusted[-1]).lstrip()
        if not adjusted[-2]:
            adjusted.pop(-2)
            break
    return [line for line in adjusted if line]
