"""防詐騙宣導分鏡與 ASS 字幕（學 GROK 首集，2026-12-28）。

來源：grokbot repo feat/vtuber-30fps-engine-v2 commit f0b3be2，
video_engine_v2/episodes/anti_scam_ep01/（19 檔已 copy 回本 repo 同路徑）。
學到的做法寫成程式，不是只存參考檔：
- 分鏡：每 beat -> shots，kind 限 host/broll/evidence/steps/pip；
  broll 與 evidence 背景素材同片只用一次；host-only 只留開場/鬥嘴/
  章節轉折/結尾，其餘用真實 broll＋VTuber 子母畫面（pip）。
- evidence：真實截圖 panels（crop/bright/caption），紅框 boxes 帶
  出現延遲 delay 依旁白逐個亮起，label 說明破綻。
- steps：步驟卡 cols 欄，逐步揭示。
- 字幕：ASS 單一樣式 Sub（Noto Sans CJK TC 粗體、不透明底框
  BorderStyle=3、底部置中 Alignment=2）；主片 1920x1080 字級 54
  MarginL/R=110 MarginV=48；Shorts 1080x1920 字級 60 MarginL=60
  MarginR=150 MarginV=420（避 Shorts UI）。逐字稿依標點切短句
  （split_lines，學 burn_main.py），逐句對齊時間、100% 逐字燒入。
"""
from __future__ import annotations

import re

SHOT_KINDS = ("host", "broll", "evidence", "steps", "pip")
# host-only 允許的章節（其餘章節 host-only 占比受限，見 validate）
HOST_ONLY_CHAPTERS = ("cold_open", "intro_talk", "banter", "chapter_turn", "close", "outro")
MAX_HOST_ONLY_RATIO = 0.35

ASS_STYLES = {
    "main": dict(play_res=(1920, 1080), fontsize=54, margin_l=110, margin_r=110, margin_v=48,
                 back_colour="&HC0050B16"),
    "shorts": dict(play_res=(1080, 1920), fontsize=60, margin_l=60, margin_r=150, margin_v=420,
                   back_colour="&HC8050B16"),
}
MAX_LINE_UNITS = 19.0


# ---- 分鏡建構子（鏡像 GROK shot_plan.py H/B/P/EV/ST）----
def H(clip, kicker="", headline=""):
    return dict(kind="host", clip=clip, kicker=kicker, headline=headline)


def B(src, kicker="", headline="", ss=0.5):
    return dict(kind="broll", src=src, kicker=kicker, headline=headline, ss=ss)


def P(src, clip, kicker="", headline="", ss=0.4, side="right"):
    return dict(kind="pip", src=src, clip=clip, kicker=kicker, headline=headline, ss=ss, side=side)


def EV(bg, panels, kicker="", title="", note=None, ss=0.5):
    return dict(kind="evidence", bg=bg, panels=panels, kicker=kicker, title=title,
                note=note or [], ss=ss)


def ST(bg, kicker, title, steps, cols=1, ss=0.5):
    return dict(kind="steps", bg=bg, kicker=kicker, title=title, steps=steps, cols=cols, ss=ss)


def validate_shot_plan(plan: dict, beats: list) -> list:
    """plan: {beat_id: [shot,...]}；beats: [{id, chapter, speaker, emotion, tts}]。
    回傳錯誤清單，空清單才可渲染。"""
    errors = []
    plan = plan or {}
    beats = beats or []
    beat_ids = [b.get("id") for b in beats]
    if len(beat_ids) != len(set(beat_ids)):
        errors.append("beat id 重複")
    for bid in beat_ids:
        if not plan.get(bid):
            errors.append(f"beat {bid} 缺分鏡 shots")
    for bid in plan:
        if bid not in beat_ids:
            errors.append(f"分鏡有不存在的 beat {bid}")

    used_bg = {}
    host_only = 0
    for b in beats:
        shots = plan.get(b.get("id")) or []
        if shots and all(s.get("kind") == "host" for s in shots):
            host_only += 1
            if b.get("chapter") not in HOST_ONLY_CHAPTERS and b.get("emotion") not in ("joke", "roast"):
                pass  # 占比閘門統一擋，單幕不硬擋（章節命名各集可擴充）
        for s in shots:
            kind = s.get("kind")
            if kind not in SHOT_KINDS:
                errors.append(f"beat {b.get('id')} shot kind 不合法：{kind}")
                continue
            bg = s.get("src") if kind in ("broll", "pip") else s.get("bg") if kind in ("evidence", "steps") else None
            if kind in ("broll", "pip", "evidence", "steps"):
                if not bg:
                    errors.append(f"beat {b.get('id')} {kind} 缺素材 src/bg")
                elif bg in used_bg:
                    errors.append(f"素材 {bg} 同片重複使用（beat {used_bg[bg]} 與 {b.get('id')}），同片素材不重複")
                else:
                    used_bg[bg] = b.get("id")
            if kind == "host" and not s.get("clip"):
                errors.append(f"beat {b.get('id')} host 缺 clip（逐句鎖定情緒素材）")
            if kind == "pip" and not s.get("clip"):
                errors.append(f"beat {b.get('id')} pip 缺 host clip")
            if kind == "steps" and not s.get("steps"):
                errors.append(f"beat {b.get('id')} steps 缺步驟內容")
            if kind == "evidence":
                panels = s.get("panels") or []
                if not panels:
                    errors.append(f"beat {b.get('id')} evidence 缺截圖 panels")
                for p in panels:
                    if not p.get("img"):
                        errors.append(f"beat {b.get('id')} evidence panel 缺 img（真實截圖）")
                    crop = p.get("crop")
                    if crop and (len(crop) != 4 or crop[2] <= crop[0] or crop[3] <= crop[1]):
                        errors.append(f"beat {b.get('id')} evidence crop 不合法：{crop}")
                    delays = []
                    for box in p.get("boxes") or []:
                        if len(box) < 5 or box[2] <= box[0] or box[3] <= box[1]:
                            errors.append(f"beat {b.get('id')} 紅框座標不合法：{box}")
                        else:
                            delays.append(float(box[4]))
                    if delays != sorted(delays):
                        errors.append(f"beat {b.get('id')} 紅框 delay 須依旁白遞增逐個亮起")
    if beats and host_only / len(beats) > MAX_HOST_ONLY_RATIO:
        errors.append(f"host-only 幕占比 {host_only}/{len(beats)} 超過 {MAX_HOST_ONLY_RATIO:.0%}："
                      "host-only 只留開場/鬥嘴/章節轉折/結尾，其餘用 broll/pip/evidence/steps")
    return errors


# ---- 字幕切句（學 GROK burn_main.py split_lines）----
def _units(s):
    return sum(0.55 if ord(ch) < 128 else 1.0 for ch in s)


def split_lines(text, max_units=MAX_LINE_UNITS):
    """依標點切短句，長句在虛詞後斷，短尾併回前句；不切開英數詞。"""
    text = re.sub(r"\s+", " ", (text or "").strip())
    clauses = [c.strip() for c in re.split(r"(?<=[，。！？；：、])", text) if c.strip()]
    merged = []
    for c in clauses:
        if merged and re.fullmatch(r"[」』）》\"'，。！？；：、—]+", c):
            merged[-1] += c
        else:
            merged.append(c)
    break_after = set("的了在把被讓從到與和卻竟才就都也已為是於中後前內上下而或但，。！？；：、 ")
    lines = []
    for cl in merged:
        if _units(cl) <= max_units:
            lines.append(cl)
            continue
        toks, buf = [], ""
        for ch in cl:
            buf += ch
            if ch in break_after:
                toks.append(buf)
                buf = ""
        if buf:
            toks.append(buf)
        cur = ""
        for tok in toks:
            if cur and _units(cur + tok) > max_units:
                lines.append(cur.strip())
                cur = tok
            else:
                cur += tok
        if cur.strip():
            lines.append(cur.strip())
    compact = []
    for ln in lines:
        if compact and _units(ln) < 4.0 and _units(compact[-1] + ln) <= max_units + 3.2:
            compact[-1] += ln
        else:
            compact.append(ln)
    return [ln for ln in compact if ln]


def _ass_time(sec):
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int(sec % 3600 // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build_ass(events, kind="main"):
    """events: [(start_sec, end_sec, text)] -> ASS 全文（GROK 首集樣式）。"""
    st = ASS_STYLES[kind]
    w, h = st["play_res"]
    head = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Sub,Noto Sans CJK TC,{st['fontsize']},&H00FFFFFF,&H0000FFFF,&H0008111E,"
        f"{st['back_colour']},-1,0,0,0,100,100,1,0,3,3,0,2,"
        f"{st['margin_l']},{st['margin_r']},{st['margin_v']},1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    body = [f"Dialogue: 0,{_ass_time(a)},{_ass_time(b)},Sub,,0,0,0,,{t.replace(chr(10), ' ')}"
            for a, b, t in events]
    return "\n".join(head + body) + "\n"


def parse_ass_events(text):
    events = []
    for line in (text or "").splitlines():
        if line.startswith("Dialogue:"):
            parts = line.split(",", 9)
            if len(parts) == 10:
                events.append((parts[1].strip(), parts[2].strip(), parts[9]))
    return events


def _parse_time(t):
    h, m, s = t.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def validate_ass(text, kind="main", script_text=""):
    """驗 ASS 樣式參數、時間單調不重疊、行寬；給 script_text 時驗逐字覆蓋。"""
    errors = []
    st = ASS_STYLES[kind]
    w, h = st["play_res"]
    if f"PlayResX: {w}" not in text or f"PlayResY: {h}" not in text:
        errors.append(f"ASS PlayRes 須為 {w}x{h}")
    style = next((ln for ln in text.splitlines() if ln.startswith("Style: Sub,")), "")
    if not style:
        errors.append("ASS 缺 Sub 樣式")
    else:
        f = style.split(",")
        # Name,Font,Size,...,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV
        try:
            if int(f[2]) != st["fontsize"]:
                errors.append(f"字幕字級須 {st['fontsize']}")
            if f[15] != "3" or f[18] != "2":
                errors.append("字幕須 BorderStyle=3 不透明底框、Alignment=2 底部置中")
            if (int(f[19]), int(f[20]), int(f[21])) != (st["margin_l"], st["margin_r"], st["margin_v"]):
                errors.append("字幕邊距與 GROK 首集定版不符（專屬保留區、Shorts 避 UI）")
        except (IndexError, ValueError):
            errors.append("ASS Sub 樣式欄位不完整")
    prev_end = 0.0
    spoken = []
    for start, end, txt in parse_ass_events(text):
        a, b = _parse_time(start), _parse_time(end)
        if b <= a:
            errors.append(f"字幕時間不合法 {start}-{end}")
        if a < prev_end - 0.011:
            errors.append(f"字幕時間重疊 {start}")
        if _units(txt) > MAX_LINE_UNITS + 5.0:  # GROK 首集實測最長 23 units
            errors.append(f"字幕單行過長：{txt}")
        prev_end = max(prev_end, b)
        spoken.append(txt)
    if not spoken:
        errors.append("ASS 無字幕事件")
    if script_text:
        norm = lambda s: re.sub(r"[\s，。！？；：、,.!?;:「」『』（）()\"']", "", s or "")
        if norm("".join(spoken)) != norm(script_text):
            errors.append("字幕未 100% 逐字覆蓋旁白")
    return errors
