"""Shared layout constants for YouTube Shorts' mobile UI-safe composition."""
import re


SHORTS_SUBTITLE_BASELINE_RATIO = 0.78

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


# 直式版型變體（Mo 2026-12-18：Shorts 版型禁止固定一種）。
# 依內容性質給可用清單，再選近集最少用者（決定性輪替）。
SHORTS_LAYOUT_VARIANTS = {
    "data": ("data_card_bottom", "data_card_center", "vs_split",
             "ranking_stack", "big_number_top"),
    "news": ("headline_top", "quote_center", "timeline_vertical",
             "checklist_stack"),
    "story": ("full_bleed_caption", "split_host_card", "card_array_2x2",
              "big_number_top"),
}


def choose_shorts_layout(kind: str, history=None,
                         used_this_episode=None) -> str:
    """依內容性質輪替直式版型：近集用過加重避開、同集不重複。"""
    options = SHORTS_LAYOUT_VARIANTS.get(kind) or \
        SHORTS_LAYOUT_VARIANTS["data"]
    used = list(used_this_episode or [])
    score = {}
    for age, entry in enumerate(reversed(history or [])):
        weight = 1.0 / (age + 1)
        for combo in entry.get("combos") or []:
            # 版型以 layout:<name>/shorts 記入歷史（2026-12-22 早上
            # 審計 C1：舊版讀技巧 combo 名，罰分恆 0 永遠選第一個）
            raw = str(combo)
            name = (raw[len("layout:"):].split("/")[0]
                    if raw.startswith("layout:")
                    else raw.split("/")[0])
            score[name] = score.get(name, 0.0) + weight
    ranked = sorted(
        options,
        key=lambda name: (1000 if name in used else 0)
        + score.get(name, 0.0) * 10 + options.index(name) * 0.1)
    return ranked[0]
