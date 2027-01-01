#!/usr/bin/env python3
"""比特汪正式集參數化管線（腦洞大開 sample3 版型一般化，2026-12-25）。

版型（layout-spec.md 量測，1280x720）：
- 主持/素材交替全幅，禁止左右分割/黑字幕帶/數字卡/圖卡（場景類型只准三種）。
- 主持約 10%、素材約 90%（正式集以時長占比閘門）。
- 素材幕動態影片 >=70%、靜態 <=30%，靜態無縮放（無 zoompan），同片素材不重複。
- 字幕白字黑描邊、底部單行短句、阿拉伯數字、行首不標點。全程字幕為預設
  （不需 subtitle_mode 開關）：chunk 無字幕或既有字幕覆蓋率 <95% 時，程式
  自動把旁白切成單行字幕句，時窗依旁白字數比例同步。
- 字幕不被擋、也不擋人：字幕圖層最上層（overlay 最後合成），專屬字幕區
  (64,620)-(1190,684) 內不放 logo/Credit/火焰字；字幕 bbox 與 logo/Credit/
  火焰字 bbox 不重疊、寬 <=1040px 安全寬（<=1120 上限）、左右安全邊距、
  單行完整不裁切，validate/render 閘門逐項斷言。
- 火焰大字只准關鍵幕（<=15% 幕數，超標 validate 擋下並列幕號）；與
  sample3 一致：火焰字取代該幕第一個字幕窗（約 2-3 秒，位置在字幕區
  上方不入字幕區），其餘窗照常字幕；每幕至少一窗字幕。
- 正式集片長 900-1200 秒（15-20 分鐘）；Azure YunJhe 1.2 倍速（rate +20%）。

輸入 episode JSON，輸出 mp4 + 縮圖 + 每 10 秒檢查圖 + 逐幕證據清單（md/json）。
用法見 episodes/bitdog/README.md；GitHub Actions 入口 .github/workflows/bitdog.yml。
主持片段用 repo 既有 assets/vtuber_speaker_bound_clips/dog_solo_*.mp4（5 支，
與 sample3 本地檔 blob sha 相同，不重複入庫）。素材用 JSON url 在 workflow 內
下載，不進 git。金鑰只讀環境變數（GitHub Actions Secrets 注入），
本程式不印出、不寫入任何金鑰。
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------- 版型常數
W, H = 1280, 720
SUB_FONT_SIZE, SUB_BOTTOM, SUB_MAX_WIDTH = 42, 36, 1120
CREDIT_FONT_SIZE, CREDIT_MAX_WIDTH = 24, 1100
FLAME_FONT_SIZE, FLAME_MAX_WIDTH = 72, 1100  # 右緣避開 logo、左緣留安全邊距
LOGO_CX, LOGO_CY, LOGO_R = 1232, 672, 34  # 右下小圓 logo，安全區完整不裁切
SUB_SAFE_MAX_WIDTH = 1040  # 字幕安全寬：置中右緣 <=1160，避開 logo（x>=1198）
SUB_ZONE = (64, 620, 1190, 684)  # 專屬字幕區 (x0,y0,x1,y1)：底邊距 36px，
# 右界 1190 在 logo 左緣 1198 之外；區內不放 logo/Credit/火焰字
SUB_ZONE_Y = (SUB_ZONE[1], SUB_ZONE[3])
FLAME_Y = 508  # 火焰字頂邊：實測 alpha 底約 607，在字幕區上方，不入字幕區
SUB_Y = 620  # 字幕文字頂邊：實測 alpha 約 629-677（含！？下降部），完整落在字幕區
FLAME_MAX_RATIO = 0.15  # 火焰字只准關鍵幕：<=15% 幕數，超標擋渲染
FLAME_WINDOW_MAX_SEC = 3.0  # 火焰字只取代第一個字幕窗，約 2-3 秒
SUB_COVERAGE_MIN = 0.95  # 每 chunk 有效字幕覆蓋率下限
OVERLAY_LAYER_ORDER = ("credit", "logo", "flame", "subtitle")  # 字幕最後合成=最上層
SCENE_TYPES = {"host_full", "material_full", "material_static"}
FORMAL_MIN_SEC, FORMAL_MAX_SEC = 900, 1200
DYNAMIC_MIN_RATIO = 0.70
HOST_RATIO_RANGE = (0.04, 0.20)      # 正式集主持時長占比（目標約 10%）
HOST_RATIO_WARN = (0.07, 0.15)
EST_CHARS_PER_MIN = 310              # YunJhe 1.2x 實測校正：加盟集5610字/1100秒≈307字/分（數字多、停頓多）；舊360高估致18:20
AZURE_VOICE = "zh-TW-YunJheNeural"
AZURE_RATE_PERCENT = 20              # 1.2 倍速
AZURE_MIN_REQUEST_GAP = 3.2          # Free F0 20 requests/60s 節流（repo media/tts.py 同值）
GOOGLE_FALLBACK_VOICE = "cmn-TW-Wavenet-B"

FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
]
FONTB_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
]

# 內部製作術語黑名單：不得出現在旁白/字幕/火焰字/標題（AGENTS.md 討論話語零外露）
BANNED_TERMS = [
    "鉤子", "hook", "衝突開場", "逗哏", "捧哏", "鬥嘴", "冷笑話", "笑話梗", "小樣", "版型", "素材",
    "分割", "圖卡", "數字卡", "字幕帶", "拆解", "腦洞大開", "逐幕",
    "證據清單", "嚴格審查", "引流", "訂閱率", "點閱率", "CTR",
]
# 笑話梗計數標記（Mo 2026-12-26 單人線每集 >=2 處；與
# scripts/narration_rules.JOKE_MARKERS 同步，本檔獨立執行不 import 套件）。
# 標記加在笑話梗句尾，載入時計數後剝除，不得進字幕/TTS/畫面。
JOKE_GAG_MARKER = "[[笑話梗]]"
JOKE_MARKERS_ALL = ("[[鬥嘴]]", "[[冷笑話]]", "[[笑話梗]]")
SOLO_JOKE_GAGS_MIN = 2


def _strip_joke_markers(text):
    body = str(text or "")
    for marker in JOKE_MARKERS_ALL:
        body = body.replace(marker, "")
    return body


# 中文數字檢查的非數字慣用詞白名單（先移除再檢查，避免「一起/一般」誤殺）
CN_NUM_ALLOW = ["一起", "一直", "一樣", "一般", "一下", "一邊", "一旦",
                "萬一", "一開始", "一方面", "另一方面", "第一時間"]
# 非數量慣用詞：轉阿拉伯數字與中文數字檢查都先保護，避免「零件/這一點」誤轉誤殺
CN_PROTECT = CN_NUM_ALLOW + [
    "這一點", "一點", "重點", "單點", "端點", "弱點", "時間點", "小數點",
    "節點", "賣點", "地點", "終點", "原點", "盤點", "零件", "零頭",
    "兩邊", "兩者", "統一", "唯一", "萬萬", "一共", "一向", "一律",
    "一再", "一旁", "一身", "一口氣",
]
CN_VAGUE = re.compile(r"[幾數][十百千萬億]+")  # 幾十億/數十萬：模糊量，非確切數字
CN_NUM = re.compile(r"[零一二三四五六七八九十百千萬億]")
LINE_START_PUNCT = "，。、；：！？,.!?;:）)」』"


def _font(candidates, size):
    for p in candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    raise FileNotFoundError(f"Noto CJK 字型不存在，請安裝 fonts-noto-cjk：{candidates}")


def sub_font():
    return _font(FONTB_CANDIDATES, SUB_FONT_SIZE)


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode:
        raise RuntimeError(f"{cmd}\n{r.stderr[-2500:]}")
    return r


def dur_of(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)], text=True)
    return float(out.strip())


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------------------------------------------------------------- episode 載入
def resolve(ep_dir: Path, p):
    """相對路徑先以 episode JSON 目錄為基準；不存在時再以 cwd（repo 根目錄，
    GitHub Actions 工作目錄）為基準，讓 episode JSON 可直接寫
    assets/vtuber_speaker_bound_clips 這類 repo 內路徑。"""
    if not p:
        return None
    p = Path(os.path.expanduser(str(p)))
    if p.is_absolute():
        return p
    by_episode = (ep_dir / p).resolve()
    if by_episode.exists():
        return by_episode
    by_cwd = (Path.cwd() / p).resolve()
    return by_cwd if by_cwd.exists() else by_episode


def normalize_scene(raw, ep_dir):
    """接受兩種寫法：巢狀 material{} 或扁平 source/credit/start。"""
    mat = raw.get("material") or {}
    return {
        "type": raw.get("type"),
        "host": raw.get("host") or raw.get("source") if raw.get("type") == "host_full" else raw.get("host"),
        "material_path": resolve(ep_dir, mat.get("path") or (raw.get("source") if raw.get("type") != "host_full" else None)),
        "material_url": mat.get("url") or raw.get("url"),
        "material_id": mat.get("id") or raw.get("material_id") or mat.get("source_url") or raw.get("source_url"),
        "credit": mat.get("credit") or raw.get("credit") or "",
        "start": float(mat.get("start", raw.get("start", 0)) or 0),
        "allow_loop": bool(mat.get("allow_loop", raw.get("allow_loop", False))),
        "subcuts": mat.get("subcuts") or raw.get("subcuts") or [],
        "flame": raw.get("flame"),
        "claim": raw.get("claim", ""),
        "chunks": [
            {"subtitle": _strip_joke_markers(c.get("subtitle")) or None,
             "subtitles": ([_strip_joke_markers(x) for x in c["subtitles"]]
                           if c.get("subtitles") else None),
             "narration": _strip_joke_markers(c.get("narration", ""))}
            if isinstance(c, dict) else {
                "subtitle": _strip_joke_markers(c[0]) or None,
                "subtitles": None,
                "narration": _strip_joke_markers(c[1])}
            for c in raw.get("chunks", [])
        ],
        # 笑話梗計數在剝除標記前取得（validate 正式集閘門用）。
        "joke_gags": sum(
            str(c.get("narration", "") if isinstance(c, dict) else c[1])
            .count(JOKE_GAG_MARKER)
            for c in raw.get("chunks", [])),
    }


def load_episode(path):
    path = Path(path).resolve()
    ep = json.loads(path.read_text(encoding="utf-8"))
    ep["_dir"] = path.parent
    ep["scenes"] = [normalize_scene(s, path.parent) for s in ep["scenes"]]
    ep.setdefault("formal", True)
    ep.setdefault("tts", {})
    return ep


def host_clip_path(ep, name):
    clips = ep.get("host_clips") or {}
    if name in clips:
        return resolve(ep["_dir"], clips[name])
    if ep.get("host_clip_dir"):
        pattern = ep.get("host_clip_pattern", "dog_solo_{name}.mp4")
        return resolve(ep["_dir"], str(Path(ep["host_clip_dir"]) / pattern.format(name=name)))
    return None


# ---------------------------------------------------------------- 閘門（渲染前）
# ---------------------------------------------------------------- 字幕引擎
_CN_DIGITS = {"零": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4,
              "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000, "萬": 10000, "億": 100000000}


def _parse_cn_number(text):
    """中文數字 -> 數值（八千=8000、十一=11、二零二五=2025、二點五=2.5）。"""
    if "點" in text:
        whole, frac = text.split("點", 1)
        return _parse_cn_number(whole) + sum(
            _CN_DIGITS[c] / 10 ** (i + 1) for i, c in enumerate(frac))
    if len(text) >= 2 and all(c in _CN_DIGITS for c in text):
        return int("".join(str(_CN_DIGITS[c]) for c in text))  # 年份逐字讀法
    total, section, digit = 0, 0, 0
    for c in text:
        if c in _CN_DIGITS:
            digit = _CN_DIGITS[c]
        elif c in ("十", "百", "千"):
            section += (digit or 1) * _CN_UNITS[c]
            digit = 0
        elif c in ("萬", "億"):
            section = (section + digit) * _CN_UNITS[c]
            total += section
            section, digit = 0, 0
    return total + section + digit


def _fmt_number(value, comma=False):
    if float(value) == int(value):
        return f"{int(value):,}" if comma or abs(value) >= 10000 else str(int(value))
    return f"{value:.4f}".rstrip("0").rstrip(".")


def cn_to_arabic(text):
    """字幕數字一律阿拉伯數字：中文數字轉換、阿拉伯+萬/億展開
    （9,110億 -> 911,000,000,000、7.6萬 -> 76,000、百分之一 -> 1%）；
    慣用詞（一起/這一點/零件）與模糊量（幾十億）保護不轉。"""
    protected = []

    def protect(m):
        protected.append(m.group(0))
        return f"\ue000{len(protected) - 1}\ue001"

    t = text
    for phrase in sorted(CN_PROTECT, key=len, reverse=True):
        t = t.replace(phrase, protect(type("M", (), {"group": lambda self, i=0, p=phrase: p})()))
    t = CN_VAGUE.sub(protect, t)
    t = re.sub(r"百分之([零一二兩三四五六七八九十點]+)",
               lambda m: _fmt_number(_parse_cn_number(m.group(1))) + "%", t)
    t = re.sub(r"(\d[\d,]*(?:\.\d+)?)(多?)([萬億千百])",
               lambda m: _fmt_number(float(m.group(1).replace(",", ""))
                                     * _CN_UNITS[m.group(3)], comma=True) + m.group(2), t)
    t = re.sub(r"[零一二兩三四五六七八九十百千萬億]+(?:點[零一二三四五六七八九]+)?",
               lambda m: _fmt_number(_parse_cn_number(m.group(0)),
                                     comma=any(u in m.group(0) for u in "千萬億")), t)
    for i, phrase in enumerate(protected):
        t = t.replace(f"\ue000{i}\ue001", phrase)
    return t


def normalize_for_coverage(text):
    """覆蓋率比對正規化：數字轉阿拉伯、去標點空白、英文字母小寫。"""
    t = cn_to_arabic(text or "")
    return re.sub(r"[^0-9A-Za-z%\u4e00-\u9fff]", "", t).lower()


def subtitle_coverage(subtitles, narration):
    """有效字幕總字數 vs 旁白字數（正規化後），上限 1.0。"""
    narr = normalize_for_coverage(narration)
    if not narr:
        return 1.0
    sub = "".join(normalize_for_coverage(x) for x in subtitles if x)
    return min(len(sub) / len(narr), 1.0)


def _display_subtitle(narration_slice):
    t = cn_to_arabic(narration_slice).strip()
    t = t.lstrip("，。、；：,.!?;:）)」』 ")
    return t.rstrip("。，、；：,.").strip()


def _display_len(disp):
    """顯示長度：CJK=1、ASCII=0.55（長數字不因字數被迫切開）。"""
    return sum(0.55 if ord(ch) < 128 else 1.0 for ch in disp)


_ATOMIC_TOKEN = re.compile(
    r"\d[\d,]*(?:\.\d+)?多?[萬億兆千百]?|[零一二兩三四五六七八九十百千萬億兆]+"
    r"|[A-Za-z][A-Za-z0-9]*")


def _hard_split(segment, max_chars, font):
    """長段硬切：不超顯示長/安全寬、不切開數字表達式與英數 token、行首不標點。"""
    spans = [(m.start(), m.end()) for m in _ATOMIC_TOKEN.finditer(segment)]
    pieces, start, i = [], 0, 0
    while i < len(segment):
        ch = segment[i]
        cand = segment[start:i + 1]
        disp = _display_subtitle(cand)
        too_long = (_display_len(disp) > max_chars
                    or font.getlength(disp) > SUB_SAFE_MAX_WIDTH)
        if i > start and too_long and ch not in "，。、；：！？,.!?;:%）」』":
            break_pos = i
            for a, b in spans:  # 切點落在數字/英數 token 內 -> 退到 token 開頭
                if a < break_pos < b and a > start:
                    break_pos = a
                    break
            pieces.append(segment[start:break_pos])
            start = break_pos
            continue  # 不消耗 ch，重新評估新段
        i += 1
    tail = segment[start:]
    if tail.strip("，。、；：！？ "):
        pieces.append(tail)
    elif pieces:
        pieces[-1] += tail
    return pieces


def split_narration(narration, max_chars=20):
    """旁白自動切單行字幕句：依標點分段合併至 <=max_chars 且寬<=安全寬；
    回傳 [{subtitle, narration}]，narration 切片拼回原文（時窗依字數同步）。"""
    font = sub_font()
    segments = [m.group(0) for m in re.finditer(
        r"[^。！？；：，、…]+[。！？；：，、…]*", narration or "") if m.group(0).strip()]
    pieces, cur = [], ""
    for seg in segments:
        cand = cur + seg
        disp = _display_subtitle(cand)
        if cur and (_display_len(disp) > max_chars
                    or font.getlength(disp) > SUB_SAFE_MAX_WIDTH):
            pieces.append(cur)
            cur = seg
        else:
            cur = cand
        if _display_len(_display_subtitle(cur)) > max_chars or \
                font.getlength(_display_subtitle(cur)) > SUB_SAFE_MAX_WIDTH:
            pieces.extend(_hard_split(cur, max_chars, font))
            cur = ""
    if cur:
        pieces.append(cur)
    out = []
    for piece in pieces:
        disp = _display_subtitle(piece)
        if not disp:
            if out:
                out[-1]["narration"] += piece
            continue
        out.append({"subtitle": disp, "narration": piece})
    return out


def split_subtitles(text, max_chars=20):
    """相容舊 API：旁白切成單行字幕短句（阿拉伯數字、行首不標點）。"""
    return [p["subtitle"] for p in split_narration(text, max_chars)]


def effective_pieces(chunk):
    """chunk 的有效字幕窗：既有字幕覆蓋率 >=95% 且版型合格才沿用；
    無字幕或覆蓋不足（摘要式字幕）一律由旁白自動補切，保證全程同步。"""
    sub, narr = chunk.get("subtitle"), chunk.get("narration", "")
    subs_list = [x for x in (chunk.get("subtitles") or []) if x]
    if subs_list and subtitle_coverage(subs_list, narr) >= SUB_COVERAGE_MIN \
            and all(sub_font().getlength(x) <= SUB_SAFE_MAX_WIDTH
                    and not _cn_numeral_hit(x)
                    and x[0] not in LINE_START_PUNCT for x in subs_list):
        weights = [max(len(normalize_for_coverage(x)), 1) for x in subs_list]
        pieces, pos = [], 0
        for k, x in enumerate(subs_list):
            end = len(narr) if k == len(subs_list) - 1 else \
                pos + round(len(narr) * weights[k] / sum(weights))
            pieces.append({"subtitle": x, "narration": narr[pos:end],
                           "source": "explicit"})
            pos = end
        return pieces
    if sub:
        import difflib
        sim = difflib.SequenceMatcher(
            None, normalize_for_coverage(sub),
            normalize_for_coverage(narr)).ratio()
        if (subtitle_coverage([sub], narr) >= SUB_COVERAGE_MIN and sim >= 0.85
                and "\n" not in sub and sub[0] not in LINE_START_PUNCT
                and not _cn_numeral_hit(sub)
                and sub_font().getlength(sub) <= SUB_SAFE_MAX_WIDTH):
            return [{"subtitle": sub, "narration": narr, "source": "explicit"}]
    return [{**p, "source": "auto"} for p in split_narration(narr)]


def expand_scene_chunks(scene):
    """整幕展開成有效字幕窗 chunks（渲染時窗與 subfix 共用）。"""
    out = []
    for c in scene["chunks"]:
        out.extend(effective_pieces(c))
    return out


def build_display_windows(windows, flame):
    """火焰字只取代第一個字幕窗（約 2-3 秒，與 sample3 一致），其餘窗照常
    字幕；第一窗過長或全幕只有一窗時，火焰字上限 3 秒後同窗字幕接上，
    保證每幕至少一窗字幕、旁白文字不消失。windows=[{subtitle,start,end}]"""
    out = [dict(w, flame=None) for w in windows]
    if not flame or not out:
        return out
    first = out[0]
    dur = first["end"] - first["start"]
    if len(out) > 1 and dur <= FLAME_WINDOW_MAX_SEC:
        first["flame"] = flame
        first["subtitle"] = None
        return out
    flame_dur = min(FLAME_WINDOW_MAX_SEC, dur * 0.6) if len(out) == 1 \
        else FLAME_WINDOW_MAX_SEC
    flame_win = dict(first, subtitle=None, flame=flame,
                     end=first["start"] + flame_dur)
    first["start"] = first["start"] + flame_dur
    return [flame_win] + out


def _box_overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _credit_font_size(credit):
    size = CREDIT_FONT_SIZE
    cf = _font(FONT_CANDIDATES, size)
    while cf.getlength(credit) > CREDIT_MAX_WIDTH and size > 16:
        size -= 2
        cf = _font(FONT_CANDIDATES, size)
    return size, cf


def layout_boxes(credit, subtitle, flame):
    """各元素 bbox (x0,y0,x1,y1)（含描邊）：字幕在專屬區、火焰字在字幕區
    上方、logo 在字幕區右界之外、Credit 在左上，互不重疊供閘門斷言。"""
    boxes = {"logo": (LOGO_CX - LOGO_R, LOGO_CY - LOGO_R,
                      LOGO_CX + LOGO_R, LOGO_CY + LOGO_R)}
    if credit:
        size, cf = _credit_font_size(credit)
        boxes["credit"] = (8, 6, 12 + cf.getlength(credit), 10 + size)
    if flame:
        ff = _font(FONTB_CANDIDATES, FLAME_FONT_SIZE)
        w = ff.getlength(flame)
        x = min((W - w) / 2, SUB_ZONE[2] - w)
        boxes["flame"] = (x - 8, FLAME_Y - 8, x + w + 8, FLAME_Y + 100)
    if subtitle:
        sf = sub_font()
        w = sf.getlength(subtitle)
        x = (W - w) / 2
        boxes["subtitle"] = (x - 3, SUB_Y + 6, x + w + 3, SUB_Y + 60)
    return boxes


def layout_errors(credit, subtitle, flame):
    """遮擋閘門：字幕不被擋、也不擋人（bbox 不重疊/安全邊距/專屬區）。"""
    errs = []
    boxes = layout_boxes(credit, subtitle, flame)
    if subtitle:
        sb = boxes["subtitle"]
        if sb[2] - sb[0] > SUB_MAX_WIDTH:
            errs.append(f"字幕過寬 {sb[2]-sb[0]:.0f}px>{SUB_MAX_WIDTH}：{subtitle}")
        if sb[2] - sb[0] > SUB_SAFE_MAX_WIDTH + 6:
            errs.append(f"字幕超過安全寬 {SUB_SAFE_MAX_WIDTH}px（避開 logo）：{subtitle}")
        if not (SUB_ZONE[0] <= sb[0] and sb[2] <= SUB_ZONE[2]
                and SUB_ZONE[1] <= sb[1] and sb[3] <= SUB_ZONE[3]):
            errs.append(f"字幕超出專屬字幕區 {SUB_ZONE}（裁切/遮擋風險）：{subtitle}")
        for other in ("logo", "credit", "flame"):
            if other in boxes and _box_overlap(sb, boxes[other]):
                errs.append(f"字幕與 {other} bbox 重疊（遮擋）：{subtitle}")
    if flame:
        fb = boxes["flame"]
        if fb[3] > SUB_ZONE[1]:
            errs.append(f"火焰字侵入字幕區（底 {fb[3]:.0f}>{SUB_ZONE[1]}）：{flame}")
        for other in ("logo", "credit"):
            if other in boxes and _box_overlap(fb, boxes[other]):
                errs.append(f"火焰字與 {other} bbox 重疊（遮擋）：{flame}")
        if fb[0] < 8 or fb[2] > W - 8:
            errs.append(f"火焰字超出左右安全邊距：{flame}")
    return errs


def _cn_numeral_hit(text):
    t = text
    for w in sorted(CN_PROTECT, key=len, reverse=True):
        t = t.replace(w, "")
    t = CN_VAGUE.sub("", t)
    return CN_NUM.search(t)


def validate(ep, check_files=True):
    """回傳 (errors, warnings, stats)。errors 非空即擋渲染。"""
    errors, warnings = [], []
    formal = bool(ep.get("formal", True))
    scenes = ep["scenes"]
    sf = sub_font()
    ff = _font(FONTB_CANDIDATES, FLAME_FONT_SIZE)

    assert LOGO_CX + LOGO_R <= W - 8 and LOGO_CY + LOGO_R <= H - 8, "logo 超出安全區"

    if not ep.get("title"):
        errors.append("缺 title")
    for term in BANNED_TERMS:
        if term.lower() in str(ep.get("title", "")).lower():
            errors.append(f"標題含內部術語：{term}")

    types = [s["type"] for s in scenes]
    bad = set(types) - SCENE_TYPES
    if bad:
        errors.append(f"非法場景類型 {bad}（只准 {sorted(SCENE_TYPES)}；禁分割/圖卡/數字卡）")
    mat = [s for s in scenes if s["type"] and s["type"].startswith("material")]
    dyn = [s for s in mat if s["type"] == "material_full"]
    if not mat:
        errors.append("沒有素材幕")
    elif len(dyn) / len(mat) < DYNAMIC_MIN_RATIO:
        errors.append(f"動態素材幕占比 {len(dyn)}/{len(mat)}={len(dyn)/len(mat):.1%} < 70%（靜態須 <=30%）")
    if formal and len(mat) < 60:
        warnings.append(f"正式集素材幕僅 {len(mat)} 幕，15-20 分鐘通常需 120 幕以上，請確認劇本長度")

    # 素材不重複：路徑 + 內容 hash + material_id 三重
    seen_path, seen_hash, seen_id = {}, {}, {}
    for i, s in enumerate(scenes, 1):
        if s["type"] == "host_full":
            p = host_clip_path(ep, s["host"])
            if not s["host"]:
                errors.append(f"幕{i} host_full 缺 host 名稱")
            elif check_files and (p is None or not p.exists()):
                errors.append(f"幕{i} 主持片段不存在：{s['host']} -> {p}")
            if s["credit"]:
                warnings.append(f"幕{i} 主持幕帶 credit（通常不需）")
            continue
        if not s["credit"]:
            errors.append(f"幕{i} 素材幕缺 Credit")
        else:
            cf = _font(FONT_CANDIDATES, CREDIT_FONT_SIZE)
            if cf.getlength(s["credit"]) > CREDIT_MAX_WIDTH:
                warnings.append(f"幕{i} Credit 過長，渲染時自動縮字")
        key = str(s["material_path"]) if s["material_path"] else s["material_url"]
        if not key:
            errors.append(f"幕{i} 素材幕缺 material.path/url")
        elif key in seen_path:
            errors.append(f"幕{i} 素材與幕{seen_path[key]} 重複（同片素材不重複）：{key}")
        else:
            seen_path[key] = i
        # slate/片頭黑幀閘門（Mo 2027-01-01 加盟v5第一幀Commons黑底metadata）：
        # 素材subcut不得從0秒取（slate/fade風險），第一幕須跳過>=5秒取真實景。
        _starts=[float(c.get("start_s",0)) for c in (s.get("subcuts") or [])] or [float(s.get("start",0))]
        if min(_starts) < 1.0:
            errors.append(f"幕{i} 素材subcut起始{min(_starts)}s<1.0s，slate/黑幀風險，須跳過片頭")
        if i==1 and min(_starts) < 5.0:
            errors.append(f"第一幕素材起始{min(_starts)}s<5.0s，第一幀須真實景衝擊畫面，禁黑底metadata slate")
        if s["material_id"]:
            if s["material_id"] in seen_id:
                errors.append(f"幕{i} material_id 與幕{seen_id[s['material_id']]} 重複：{s['material_id']}")
            seen_id[s["material_id"]] = i
        if check_files and s["material_path"]:
            if not s["material_path"].exists():
                errors.append(f"幕{i} 素材檔不存在：{s['material_path']}")
            else:
                h = sha256_file(s["material_path"])
                if h in seen_hash:
                    errors.append(f"幕{i} 素材內容與幕{seen_hash[h]} 相同（hash 重複）")
                seen_hash[h] = i


    # 全程字幕閘門（預設開啟，不需 subtitle_mode）：火焰字 <=15% 關鍵幕、
    # 每 chunk 有效字幕覆蓋率 >=95%、每幕至少一窗字幕、bbox 不遮擋。
    flame_scenes = [i for i, s in enumerate(scenes, 1) if s["flame"]]
    flame_max = max(1, int(len(scenes) * FLAME_MAX_RATIO))
    if len(flame_scenes) > flame_max:
        errors.append(
            f"火焰字 {len(flame_scenes)} 幕超過關鍵幕上限 {flame_max} 幕"
            f"（{FLAME_MAX_RATIO:.0%}，共 {len(scenes)} 幕）；火焰幕號："
            f"{flame_scenes}（請用 subfix 自動降級多餘火焰字）")
    subtitle_windows_total = 0
    min_coverage = 1.0
    raw_sub_chunks = auto_sub_chunks = 0
    for i, s in enumerate(scenes, 1):
        credit = s["credit"] if s["type"] != "host_full" else ""
        scene_pieces = []
        for c in s["chunks"]:
            pieces = effective_pieces(c)
            scene_pieces.extend(pieces)
            if c.get("subtitle") or c.get("subtitles"):
                raw_sub_chunks += 1
            if any(p["source"] == "auto" for p in pieces):
                auto_sub_chunks += 1
            cov = subtitle_coverage([p["subtitle"] for p in pieces],
                                    c["narration"])
            min_coverage = min(min_coverage, cov)
            if cov < SUB_COVERAGE_MIN:
                errors.append(
                    f"幕{i} 字幕覆蓋率 {cov:.1%} < {SUB_COVERAGE_MIN:.0%}"
                    f"（旁白：{c['narration'][:40]}）")
        display = build_display_windows(
            [{"subtitle": p["subtitle"], "start": float(k), "end": float(k + 1)}
             for k, p in enumerate(scene_pieces)], s["flame"])
        sub_windows = [w for w in display if w["subtitle"]]
        subtitle_windows_total += len(sub_windows)
        if not sub_windows:
            errors.append(f"幕{i} 無字幕窗（每幕至少一窗字幕，火焰字不得吃掉整幕）")
        for p in scene_pieces:
            piece = p["subtitle"]
            if "\n" in piece or piece[0] in LINE_START_PUNCT:
                errors.append(f"幕{i} 有效字幕非單行/行首標點：{piece}")
            if _cn_numeral_hit(piece):
                errors.append(f"幕{i} 有效字幕含中文數字（須阿拉伯數字）：{piece}")
            for e in layout_errors(credit, piece, None):
                errors.append(f"幕{i} {e}")
        if s["flame"]:
            for e in layout_errors(credit, None, s["flame"]):
                errors.append(f"幕{i} {e}")

    total_chars = 0
    subscribe_mentions = 0
    for i, s in enumerate(scenes, 1):
        if s["flame"]:
            # 火焰字與字幕同幕合法：火焰字只取代第一窗，其餘窗照常字幕
            if ff.getlength(s["flame"]) > FLAME_MAX_WIDTH:
                errors.append(f"幕{i} 火焰字過寬：{s['flame']}")
            if _cn_numeral_hit(s["flame"]):
                errors.append(f"幕{i} 火焰字含中文數字（須阿拉伯數字）：{s['flame']}")
        if not s["chunks"] or not any(c.get("narration", "").strip() for c in s["chunks"]):
            errors.append(f"幕{i} 缺旁白 chunks")
        for c in s["chunks"]:
            sub, narr = c.get("subtitle"), c.get("narration", "")
            total_chars += len(narr)
            subscribe_mentions += narr.count("訂閱")
            for term in BANNED_TERMS:
                if term.lower() in narr.lower() or (sub and term.lower() in sub.lower()):
                    errors.append(f"幕{i} 含內部術語「{term}」：{sub or narr}")
            if sub:
                if "\n" in sub:
                    errors.append(f"幕{i} 字幕含換行（須單行）：{sub!r}")
                if sf.getlength(sub) > SUB_MAX_WIDTH:
                    errors.append(f"幕{i} 字幕過寬 {sf.getlength(sub):.0f}px>{SUB_MAX_WIDTH}（拆短句）：{sub}")
                if sub[0] in LINE_START_PUNCT:
                    errors.append(f"幕{i} 字幕行首標點：{sub}")
                if _cn_numeral_hit(sub):
                    errors.append(f"幕{i} 字幕含中文數字（須阿拉伯數字）：{sub}")

    est_sec = total_chars / EST_CHARS_PER_MIN * 60
    if formal:
        if est_sec < FORMAL_MIN_SEC - 60 or est_sec > FORMAL_MAX_SEC + 60:
            errors.append(f"旁白 {total_chars} 字估算片長 {est_sec:.0f} 秒，正式集須 900-1200 秒"
                          f"（約 {FORMAL_MIN_SEC*EST_CHARS_PER_MIN//60}-{FORMAL_MAX_SEC*EST_CHARS_PER_MIN//60} 字）")
        elif not (FORMAL_MIN_SEC <= est_sec <= FORMAL_MAX_SEC):
            warnings.append(f"估算片長 {est_sec:.0f} 秒接近邊界，實際以 TTS 後閘門為準")
        if not (2 <= subscribe_mentions <= 3):
            errors.append(f"訂閱 CTA 出現 {subscribe_mentions} 次，長片須 2-3 處自然帶到")
        # 笑話梗閘門（Mo 2026-12-26 單人線每集 >=2 處，開頭/轉折＋
        # 結尾收梗；2026-12-28 早上審計接線）：標記計數，缺了擋渲染重寫。
        joke_gags = sum(int(s.get("joke_gags") or 0) for s in scenes)
        if joke_gags < SOLO_JOKE_GAGS_MIN:
            errors.append(
                f"笑話梗 {joke_gags} 處，單人線正式集須 >={SOLO_JOKE_GAGS_MIN} 處"
                f"（句尾加 {JOKE_GAG_MARKER} 標記計數，缺了擋下重寫劇本）")
        # 開頭不鋪陳閘門（Mo 2026-12-31）：第一幕第一句情境/衝突、
        # 標題承諾開頭兌現，正式集擋渲染重寫。
        try:
            try:
                from scripts.narration_rules import check_opening_no_preamble
            except ImportError:
                from narration_rules import check_opening_no_preamble
            _first = scenes[0]["chunks"][0].get("narration", "") if scenes and scenes[0].get("chunks") else ""
            _opening = check_opening_no_preamble(
                _first, ep.get("title") or (ep.get("publish") or {}).get("title", ""))
            if not _opening["ok"]:
                errors.append("開頭不鋪陳閘門（比特汪）：" + _opening["reason"])
        except ImportError:
            errors.append("開頭不鋪陳閘門無法載入 narration_rules，擋渲染")
        provider = (ep.get("tts") or {}).get("provider", "azure")
        if provider != "azure":
            errors.append(f"正式集 TTS provider 須 azure（YunJhe 1.2x），現為 {provider}")
    else:
        if subscribe_mentions == 0:
            warnings.append("無訂閱 CTA（正式集須 2-3 處）")
        if sum(int(s.get("joke_gags") or 0) for s in scenes) < SOLO_JOKE_GAGS_MIN:
            warnings.append("笑話梗不足 2 處（正式集須 >=2 處）")

    thumb = ep.get("thumbnail") or {}
    if formal and not thumb.get("lines"):
        errors.append("正式集缺 thumbnail.lines（小樣/正式交付必附縮圖）")
    for line in thumb.get("lines", []):
        text = line["text"] if isinstance(line, dict) else line
        for term in BANNED_TERMS:
            if term.lower() in text.lower():
                errors.append(f"縮圖文字含內部術語「{term}」：{text}")
        if _cn_numeral_hit(text):
            errors.append(f"縮圖文字含中文數字：{text}")

    # 上傳 metadata（publish 區塊，選填）：公開文字同樣掃內部術語，
    # 且不得帶 GitHub/短網址（頻道公開文字規則）。
    publish = ep.get("publish") or {}
    publish_texts = [publish.get("title") or "", publish.get("description") or ""]
    publish_texts += [str(t) for t in (publish.get("tags") or [])]
    for text in publish_texts:
        for term in BANNED_TERMS:
            if term.lower() in text.lower():
                errors.append(f"publish metadata 含內部術語「{term}」：{text[:60]}")
        for bad_url in ("github.com", "bit.ly", "tinyurl.com", "reurl.cc"):
            if bad_url in text.lower():
                errors.append(f"publish metadata 不得含 {bad_url} 連結：{text[:60]}")
    if publish.get("description_file"):
        desc_path = resolve(ep["_dir"], publish["description_file"])
        if check_files and not desc_path.exists():
            errors.append(f"publish.description_file 不存在：{desc_path}")

    if ep.get("material_pool_evidence"):
        try:
            try:
                from scripts.material_pool import material_pool_reasons
            except ImportError:
                from material_pool import material_pool_reasons
            for r in material_pool_reasons(ep["material_pool_evidence"]):
                errors.append("素材池閘門：" + r)
        except ImportError:
            errors.append("素材池閘門無法載入 material_pool，擋渲染")
    stats = {
        "scenes": len(scenes), "host_scenes": types.count("host_full"),
        "material_scenes": len(mat), "dynamic_scenes": len(dyn),
        "static_scenes": len(mat) - len(dyn),
        "dynamic_ratio_scenes": round(len(dyn) / len(mat), 4) if mat else 0,
        "narration_chars": total_chars, "estimated_seconds": round(est_sec, 1),
        "subscribe_mentions": subscribe_mentions,
        "joke_gags": sum(int(s.get("joke_gags") or 0) for s in scenes),
        "subtitle_mode": ep.get("subtitle_mode") or "full",
        "flame_scenes": len(flame_scenes),
        "flame_ratio": round(len(flame_scenes) / len(scenes), 4) if scenes else 0,
        "flame_max_allowed": flame_max,
        "subtitle_windows": subtitle_windows_total,
        "min_chunk_subtitle_coverage": round(min_coverage, 4),
        "raw_subtitle_chunks": raw_sub_chunks,
        "auto_subtitle_chunks": auto_sub_chunks,
    }
    return errors, warnings, stats


overlay_overlap_errors = layout_errors  # 相容別名（repo 測試/其他呼叫端）


# ---------------------------------------------------------------- TTS
class TTSEngine:
    """逐段 cache（hash: provider+voice+rate+text）；Azure 節流/429 退避/連續失敗停用，
    比照 repo media/tts.py + media/azure_budget.py 紀律。用量記 jsonl + 帳本 md。"""

    def __init__(self, ep, cache_dir: Path, out_dir: Path):
        cfg = ep.get("tts") or {}
        self.provider = cfg.get("provider", "azure")
        self.voice = cfg.get("voice", AZURE_VOICE)
        self.rate_percent = int(cfg.get("rate_percent", AZURE_RATE_PERCENT))
        self.max_chars = int(cfg.get("max_chars_per_request", 48))  # 0=逐 chunk
        self.allow_fallback = bool(cfg.get("allow_fallback", False))
        self.piper_bin = os.path.expanduser(cfg.get("piper_bin", "~/.venvs/muse-video/bin/piper"))
        self.piper_model = os.path.expanduser(cfg.get(
            "piper_model", "~/workspace/goals/goal/hidden_files/piper-voices/zh_CN-huayan-medium.onnx"))
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.usage_jsonl = out_dir / "azure_usage.jsonl"
        # GitHub Actions 以 actions/cache 跨 run 保存的用量帳本（render.yml 同慣例）
        self.shared_usage_jsonl = os.environ.get("AZURE_USAGE_LEDGER") or None
        self.ledger_md = cfg.get("usage_ledger_md") or str(
            Path.home() / "workspace/goals/goal/hidden_files/azure-tts-usage.md")
        self.episode_id = ep.get("episode_id", "bitdog")
        self.azure_chars_synthesized = 0
        self.cache_hits = 0
        self.providers_used = {}
        self._lock = threading.Lock()
        self._last_request_at = 0.0
        self._consecutive_failures = 0
        self._azure_disabled = None

    def _cache_path(self, text, provider):
        key = hashlib.sha256(json.dumps(
            {"p": provider, "v": self.voice, "r": self.rate_percent, "t": text},
            ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        return self.cache_dir / f"{key}.mp3"

    def synthesize(self, text):
        """回傳 (mp3_path, provider_used)。"""
        cached = self._cache_path(text, self.provider)
        if cached.exists() and cached.stat().st_size > 0:
            with self._lock:
                self.cache_hits += 1
                self.providers_used[self.provider + "(cache)"] = \
                    self.providers_used.get(self.provider + "(cache)", 0) + 1
            return cached, self.provider
        provider = self.provider
        try:
            audio = self._synthesize_uncached(text, provider)
        except Exception as exc:
            if provider == "azure" and self.allow_fallback:
                print(f"[tts] Azure 失敗（{exc}），依 allow_fallback 切 Google", file=sys.stderr)
                provider = "google"
                cached = self._cache_path(text, provider)
                if cached.exists() and cached.stat().st_size > 0:
                    return cached, provider
                audio = self._synthesize_uncached(text, provider)
            else:
                raise
        tmp = cached.with_suffix(".tmp.mp3")
        tmp.write_bytes(audio)
        tmp.replace(cached)
        with self._lock:
            self.providers_used[provider] = self.providers_used.get(provider, 0) + 1
            if provider == "azure":
                self.azure_chars_synthesized += len(text)
                line = json.dumps({"date": date.today().isoformat(),
                                   "chars": len(text), "purpose": self.episode_id,
                                   "engine": "azure"}, ensure_ascii=False) + "\n"
                with open(self.usage_jsonl, "a", encoding="utf-8") as fh:
                    fh.write(line)
                if self.shared_usage_jsonl:
                    with open(self.shared_usage_jsonl, "a", encoding="utf-8") as fh:
                        fh.write(line)
        return cached, provider

    def _synthesize_uncached(self, text, provider):
        if provider == "piper":  # 本機小樣/測試聲，正式集閘門禁止
            wav = self.cache_dir / f"piper_{hashlib.sha256(text.encode()).hexdigest()[:16]}.wav"
            # length-scale 0.83 約 1.2 倍速（sample3 同參數）
            r = subprocess.run([self.piper_bin, "-m", self.piper_model,
                                "--length-scale", "0.83", "-f", str(wav)],
                               input=text.encode(), capture_output=True)
            if r.returncode:
                raise RuntimeError(r.stderr.decode()[-1000:])
            mp3 = wav.with_suffix(".mp3")
            run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), str(mp3)])
            data = mp3.read_bytes()
            wav.unlink(missing_ok=True)
            mp3.unlink(missing_ok=True)
            return data
        if provider == "azure":
            return self._azure(text)
        if provider == "google":
            return self._google(text)
        raise ValueError(f"未知 TTS provider：{provider}")

    def _azure(self, text):
        key = os.environ.get("AZURE_SPEECH_KEY", "").strip()
        region = os.environ.get("AZURE_SPEECH_REGION", "eastasia").strip() or "eastasia"
        if not key:
            raise RuntimeError("AZURE_SPEECH_KEY 未設定（只在 GitHub Actions Secrets；本機不索取金鑰）")
        if self._azure_disabled:
            raise RuntimeError(f"Azure 本集已停用：{self._azure_disabled}")
        ssml = (f"<speak version='1.0' xml:lang='zh-TW'>"
                f"<voice name='{self.voice}'>"
                f"<prosody rate='{self.rate_percent:+d}%'>{xml_escape(text)}</prosody>"
                f"</voice></speak>")
        url = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
        for attempt in range(2):  # 429 單段最多重試 1 次
            with self._lock:  # 全域節流 3.2s（F0 20 req/60s）
                wait = AZURE_MIN_REQUEST_GAP - (time.monotonic() - self._last_request_at)
                if wait > 0:
                    time.sleep(wait)
                self._last_request_at = time.monotonic()
            req = urllib.request.Request(url, data=ssml.encode("utf-8"), method="POST", headers={
                "Ocp-Apim-Subscription-Key": key,
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": "audio-24khz-96kbitrate-mono-mp3",
                "User-Agent": "bitdog-pipeline",
            })
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    audio = resp.read()
                if not audio:
                    raise RuntimeError("Azure 回傳空音訊")
                self._consecutive_failures = 0
                return audio
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 1:
                    time.sleep(10)
                    continue
                self._record_azure_failure(f"HTTP {e.code}")
                raise RuntimeError(f"Azure TTS HTTP {e.code}") from e
            except Exception as e:
                self._record_azure_failure(str(e))
                raise
        raise RuntimeError("Azure TTS 重試後仍失敗")

    def _record_azure_failure(self, reason):
        self._consecutive_failures += 1
        if self._consecutive_failures >= 2:
            self._azure_disabled = reason

    def _google(self, text):
        key = os.environ.get("GOOGLE_TTS_KEY", "").strip()
        if not key:
            raise RuntimeError("GOOGLE_TTS_KEY 未設定，無法 fallback")
        body = json.dumps({
            "input": {"text": text},
            "voice": {"languageCode": "cmn-TW", "name": GOOGLE_FALLBACK_VOICE},
            "audioConfig": {"audioEncoding": "MP3", "speakingRate": 1.2},
        }).encode()
        req = urllib.request.Request(
            f"https://texttospeech.googleapis.com/v1/text:synthesize?key={key}",
            data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            return base64.b64decode(json.loads(resp.read())["audioContent"])

    def flush_ledger(self):
        """Azure 實際合成字數寫入用量帳本 md（cache 命中不計）。"""
        if self.azure_chars_synthesized <= 0:
            return None
        line = (f"- {date.today().isoformat()} 比特汪 {self.episode_id} Azure YunJhe "
                f"+{self.rate_percent}% 合成 {self.azure_chars_synthesized} 字"
                f"（cache 命中 {self.cache_hits} 段不計；剩餘額度以帳本累計估算為準）。\n")
        p = Path(os.path.expanduser(self.ledger_md))
        if p.parent.exists():
            with open(p, "a", encoding="utf-8") as fh:
                fh.write(line)
            return str(p)
        return None


def group_chunks(chunks, max_chars):
    """把連續短句併成 <=max_chars 的 TTS 請求（降 Azure F0 節流總時間）；
    字幕時窗在組內依旁白字數比例分配。max_chars=0 逐 chunk（時窗最準）。"""
    if not max_chars:
        return [[c] for c in chunks]
    groups, cur, cur_len = [], [], 0
    for c in chunks:
        n = len(c["narration"])
        if cur and cur_len + n > max_chars:
            groups.append(cur)
            cur, cur_len = [], 0
        cur.append(c)
        cur_len += n
    if cur:
        groups.append(cur)
    return groups


# ---------------------------------------------------------------- 畫面疊加
def _draw_logo(img, d, logo_image=None):
    if logo_image and Path(logo_image).exists():
        logo = Image.open(logo_image).convert("RGBA").resize((LOGO_R * 2, LOGO_R * 2))
        mask = Image.new("L", logo.size, 0)
        ImageDraw.Draw(mask).ellipse([0, 0, LOGO_R * 2, LOGO_R * 2], fill=255)
        img.paste(logo, (LOGO_CX - LOGO_R, LOGO_CY - LOGO_R), mask)
        d.ellipse([LOGO_CX - LOGO_R, LOGO_CY - LOGO_R, LOGO_CX + LOGO_R, LOGO_CY + LOGO_R],
                  outline=(160, 30, 0, 255), width=3)
    else:
        d.ellipse([LOGO_CX - LOGO_R, LOGO_CY - LOGO_R, LOGO_CX + LOGO_R, LOGO_CY + LOGO_R],
                  fill=(255, 170, 0, 255), outline=(160, 30, 0, 255), width=3)
        lf = _font(FONTB_CANDIDATES, 38)
        d.text((LOGO_CX - lf.getlength("汪") / 2, LOGO_CY - 27), "汪", font=lf,
               fill="white", stroke_width=2, stroke_fill=(160, 30, 0))


def _draw_credit(d, credit):
    if credit:
        size, cf = _credit_font_size(credit)
        d.text((10, 8), credit, font=cf, fill="white", stroke_width=2, stroke_fill="black")


def _draw_flame(d, flame):
    if flame:
        ff = _font(FONTB_CANDIDATES, FLAME_FONT_SIZE)
        w = ff.getlength(flame)
        x = min((W - w) / 2, SUB_ZONE[2] - w)  # 右緣避開 logo，底在字幕區上方
        d.text((x, FLAME_Y), flame, font=ff, fill=(255, 190, 0),
               stroke_width=8, stroke_fill=(160, 30, 0))


def _draw_subtitle(d, subtitle):
    if subtitle:
        sf = sub_font()  # 固定 42px，不縮字（寬度由閘門保證 <=安全寬）
        assert sf.getlength(subtitle) <= SUB_SAFE_MAX_WIDTH, \
            f"字幕過寬 {sf.getlength(subtitle):.0f}px：{subtitle}"
        x = (W - sf.getlength(subtitle)) / 2
        assert SUB_ZONE[1] <= SUB_Y + 6 and SUB_Y + 60 <= SUB_ZONE[3], \
            "字幕超出專屬字幕區"
        d.text((x, SUB_Y), subtitle, font=sf, fill="white", stroke_width=3, stroke_fill="black")


def make_base_overlay(path, credit, flame, logo_image=None):
    """底層 overlay：Credit -> logo -> 火焰字。不得有像素侵入字幕區。"""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    _draw_credit(d, credit)
    _draw_logo(img, d, logo_image)
    _draw_flame(d, flame)
    img.save(path)
    return path


def make_subtitle_overlay(path, subtitle):
    """最上層 overlay：只有字幕，ffmpeg 合成順序最後，誰都壓不到它。"""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    _draw_subtitle(ImageDraw.Draw(img), subtitle)
    img.save(path)
    return path


def make_overlay(path, credit, subtitle, flame, logo_image=None):
    """相容舊 API：單張 overlay 依 OVERLAY_LAYER_ORDER 繪製，字幕最後畫。"""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    drawers = {"credit": lambda: _draw_credit(d, credit),
               "logo": lambda: _draw_logo(img, d, logo_image),
               "flame": lambda: _draw_flame(d, flame),
               "subtitle": lambda: _draw_subtitle(d, subtitle)}
    for layer in OVERLAY_LAYER_ORDER:
        drawers[layer]()
    img.save(path)
    return path


def _alpha_pixels(img, box):
    crop = img.crop(box)
    return sum(1 for px in crop.getdata() if px[3] > 0)


def check_overlay_pixels(records):
    """render 後像素閘門：底層不得侵入字幕區、字幕層像素只在字幕區且
    非空、火焰窗字幕層為空、overlay 檔存在且非空。回傳 errors。"""
    errors = []
    for r in records:
        for key in ("base_overlay", "subtitle_overlay"):
            f = Path(r[key])
            if not f.exists() or f.stat().st_size == 0:
                errors.append(f"幕{r['scene']} 窗{r['window']} {key} 不存在/空檔：{f}")
        if errors:
            continue
        base = Image.open(r["base_overlay"]).convert("RGBA")
        sub_img = Image.open(r["subtitle_overlay"]).convert("RGBA")
        invade = _alpha_pixels(base, SUB_ZONE)
        if invade:
            errors.append(f"幕{r['scene']} 窗{r['window']} 底層侵入字幕區 {invade}px"
                          "（logo/Credit/火焰字不得進字幕區）")
        in_zone = _alpha_pixels(sub_img, SUB_ZONE)
        total_alpha = _alpha_pixels(sub_img, (0, 0, W, H))
        if r["subtitle"]:
            if in_zone < 200:
                errors.append(f"幕{r['scene']} 窗{r['window']} 字幕像素不足 {in_zone}px："
                              f"{r['subtitle']}")
            if total_alpha != in_zone:
                errors.append(f"幕{r['scene']} 窗{r['window']} 字幕像素超出字幕區"
                              f"（區外 {total_alpha - in_zone}px）：{r['subtitle']}")
        elif total_alpha:
            errors.append(f"幕{r['scene']} 窗{r['window']} 火焰窗字幕層非空 {total_alpha}px")
    return errors


def check_frame_subtitles(frames, scenes_report):
    """每 10 秒截圖逐張像素檢查：依時間軸判定該幀應有字幕或火焰字，
    字幕區白字像素/火焰區橘黃像素不足即不合格。frames=[(t,path)]。"""
    timeline = []
    offset = 0.0
    for sc in scenes_report:
        for w in sc.get("windows", []):
            timeline.append((offset + w["start"], offset + w["end"], w))
        offset += sc["duration"]
    results = []
    for t, path in frames:
        win = next((w for a, b, w in timeline if a <= t < b), None)
        if win is None and timeline:
            win = min(timeline, key=lambda x: min(abs(t - x[0]), abs(t - x[1])))[2]
        img = Image.open(path).convert("RGB")
        zone = img.crop(SUB_ZONE)
        white = sum(1 for r, g, b in zone.getdata() if r > 200 and g > 200 and b > 200)
        flame_zone = img.crop((SUB_ZONE[0], FLAME_Y - 8, SUB_ZONE[2], SUB_ZONE[1]))
        orange = sum(1 for r, g, b in flame_zone.getdata()
                     if r > 200 and 100 < g < 230 and b < 130)
        if win and win.get("flame") and not win.get("subtitle"):
            expected, ok = "flame", orange >= 200
            text = win["flame"]
        else:
            expected, ok = "subtitle", white >= 120
            text = win.get("subtitle") if win else None
        results.append({"t": round(t, 1), "frame": str(path), "expected": expected,
                        "text": text, "white_pixels": white,
                        "flame_pixels": orange, "ok": bool(ok)})
    return results


# 素材下載限流：Wikimedia 對並發大檔下載回 429（2026-12-25 EP01 首跑
# run 51722766115，4 workers 同時抓 upload.wikimedia.org 被擋）。
# 最多 2 並發 + 429/5xx 退避重試（尊重 Retry-After），UA 依 Wikimedia
# 政策帶工具名與聯絡頁。
_DOWNLOAD_SEM = threading.Semaphore(2)
_DOWNLOAD_UA = ("MeowWoofCrypto-bitdog/1.0 "
                "(https://www.youtube.com/@MeowWoofCrypto) python-urllib")


def fetch_material(scene, download_dir: Path):
    """material.url 時下載到 cache（正式集素材不進 git，workflow 內抓取）。"""
    if scene["material_path"]:
        return scene["material_path"]
    url = scene["material_url"]
    download_dir.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(url.encode()).hexdigest()[:16] + Path(url.split("?")[0]).suffix
    dest = download_dir / name
    if not str(url).lower().startswith(("https://", "http://")):
        raise ValueError(f"素材 url 只准 http/https：{url}")
    if not dest.exists() or dest.stat().st_size == 0:
        tmp = dest.with_suffix(dest.suffix + ".part")
        last_exc = None
        for attempt in range(6):
            try:
                with _DOWNLOAD_SEM:
                    req = urllib.request.Request(
                        url, headers={"User-Agent": _DOWNLOAD_UA})
                    with urllib.request.urlopen(req, timeout=300) as resp, \
                            open(tmp, "wb") as fh:
                        shutil.copyfileobj(resp, fh, length=1 << 20)
                break
            except urllib.error.HTTPError as exc:
                last_exc = exc
                if exc.code not in (429, 500, 502, 503, 504) or attempt == 5:
                    raise
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                wait = min(int(retry_after), 180) if str(retry_after).isdigit() \
                    else min(10 * (2 ** attempt), 120)
                print(f"[fetch] HTTP {exc.code}，{wait}s 後重試 "
                      f"({attempt + 1}/6)：{url[:90]}", file=sys.stderr)
                time.sleep(wait)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                last_exc = exc
                if attempt == 5:
                    raise
                wait = min(10 * (2 ** attempt), 120)
                print(f"[fetch] {exc}，{wait}s 後重試 ({attempt + 1}/6)",
                      file=sys.stderr)
                time.sleep(wait)
        else:
            raise RuntimeError(f"素材下載重試耗盡：{url}（{last_exc}）")
        tmp.replace(dest)
    scene["material_path"] = dest
    return dest


# ---------------------------------------------------------------- 單幕渲染
def check_material_urls(ep, timeout=30):
    """渲染前素材 URL 預檢（2027-01-01 鑽石試作教訓：猜錯的 Commons
    thumb 路徑 404，TTS 全合成完才在 render 炸掉，浪費 14 分鐘）。
    逐幕 HEAD（不支援 HEAD 的伺服器退 Range GET 前 1KB），
    回傳錯誤清單（幕號＋url＋狀態），空清單才可渲染。"""
    errors = []
    seen = {}
    for idx, scene in enumerate(ep.get("scenes", []), 1):
        url = scene.get("material_url") or (scene.get("material") or {}).get("url")
        if not url:
            continue
        if url in seen:
            if seen[url]:
                errors.append(f"第{idx}幕素材 URL 不可用（{seen[url]}）：{url}")
            continue
        status = None
        for method, headers in (("HEAD", {}),
                                ("GET", {"Range": "bytes=0-1023"})):
            try:
                req = urllib.request.Request(
                    url, method=method,
                    headers={"User-Agent": _DOWNLOAD_UA, **headers})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    status = resp.status
                    if method == "GET":
                        resp.read(1024)
                break
            except urllib.error.HTTPError as exc:
                status = exc.code
                if method == "HEAD" and exc.code in (403, 405, 501):
                    continue
                break
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                status = f"連線失敗 {exc}"
                break
        bad = None if status in (200, 206) else f"HTTP {status}"
        seen[url] = bad
        if bad:
            errors.append(f"第{idx}幕素材 URL 不可用（{bad}）：{url}")
    return errors


def render_scene(idx, scene, ep, tts: TTSEngine, work: Path):
    seg_dir = work / "seg"
    seg_dir.mkdir(parents=True, exist_ok=True)
    groups = group_chunks(expand_scene_chunks(scene), tts.max_chars)
    windows = []  # (subtitle, start, end)
    audio_parts = []
    t = 0.0
    providers = set()
    for gi, group in enumerate(groups):
        text = "".join(c["narration"] for c in group)
        mp3, provider = tts.synthesize(text)
        providers.add(provider)
        speech_dur = dur_of(mp3)
        total_dur = speech_dur + 0.25
        part = seg_dir / f"s{idx:03d}_a{gi}.wav"
        # PCM 中間格式：AAC priming 逐段累積會讓音訊比影像長數秒
        # （EP01 v2 音訊 1013.8s vs 影像 1007.5s，尾句播到畫面外）。
        run(["ffmpeg", "-v", "error", "-y", "-i", str(mp3),
             "-af", "apad=pad_dur=0.25", "-t", f"{total_dur:.3f}",
             "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(part)])
        audio_parts.append(part)
        weights = [max(len(c["narration"]), 1) for c in group]
        acc = t
        for c, wgt in zip(group, weights):
            span = speech_dur * wgt / sum(weights)
            tail = 0.25 if c is group[-1] else 0
            windows.append({"subtitle": c["subtitle"],
                            "narration": c["narration"], "start": acc,
                            "end": acc + span + tail})
            acc += span
        t += total_dur
    scene_dur = t

    alist = seg_dir / f"s{idx:03d}_alist.txt"
    alist.write_text("\n".join(f"file '{p.resolve()}'" for p in audio_parts))
    audio = seg_dir / f"s{idx:03d}_audio.wav"
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
         "-i", str(alist), "-c", "copy", str(audio)])

    logo_image = resolve(ep["_dir"], ep.get("logo_image")) if ep.get("logo_image") else None
    display_windows = build_display_windows(windows, scene["flame"])
    assert any(w["subtitle"] for w in display_windows), f"幕{idx} 無字幕窗"
    credit = scene["credit"] if scene["type"] != "host_full" else ""
    _n_base = len(scene.get("subcuts") or []) if scene["type"] == "material_full" and scene.get("subcuts") else 1
    _audio_idx = _n_base
    ov_inputs, ov_filters, overlay_ops, overlay_records = [], [], [], []
    for wi, win in enumerate(display_windows):
        base_ov = seg_dir / f"s{idx:03d}_ov{wi}_base.png"
        sub_ov = seg_dir / f"s{idx:03d}_ov{wi}_sub.png"
        make_base_overlay(base_ov, credit, win["flame"], logo_image)
        make_subtitle_overlay(sub_ov, win["subtitle"])
        for layer, ov in (("base", base_ov), ("subtitle", sub_ov)):
            input_idx = _audio_idx + 1 + len(overlay_ops)
            ov_inputs += ["-loop", "1", "-framerate", "30", "-i", str(ov)]
            ov_filters.append(f"[{input_idx}:v]format=rgba[ov{len(overlay_ops)}]")
            overlay_ops.append({"window": wi, "layer": layer,
                                "start": win["start"], "end": win["end"]})
        overlay_records.append({
            "scene": idx, "window": wi, "subtitle": win["subtitle"],
            "narration": win.get("narration", ""),
            "flame": win["flame"], "start": round(win["start"], 3),
            "end": round(win["end"], 3),
            "base_overlay": str(base_ov), "subtitle_overlay": str(sub_ov),
            "bboxes": {k: [round(v, 1) for v in box] for k, box in
                       layout_boxes(credit, win["subtitle"], win["flame"]).items()},
        })
    # 合成順序斷言：每窗底層在前、字幕層在後（最上層），最後一個 op 是字幕
    for wi in range(len(display_windows)):
        layers = [op["layer"] for op in overlay_ops if op["window"] == wi]
        assert layers == ["base", "subtitle"], f"幕{idx} 窗{wi} overlay 順序 {layers}"
    assert overlay_ops[-1]["layer"] == "subtitle", "字幕必須最後合成（最上層）"
    pixel_errors = check_overlay_pixels(overlay_records)
    if pixel_errors:
        raise RuntimeError("overlay 像素閘門擋下：" + "；".join(pixel_errors))

    looped = False
    if scene["type"] == "host_full":
        base = host_clip_path(ep, scene["host"])
        base_in = ["-stream_loop", "-1", "-i", str(base)]
        base_fc = "[0:v]scale=1280:720,fps=30[base]"
        looped = dur_of(base) < scene_dur
        source_label = f"host:{scene['host']} ({base.name})"
    elif scene["type"] == "material_full" and scene.get("subcuts"):
        base = fetch_material(scene, work / "downloads")
        clip_dur = dur_of(base)
        cuts = scene["subcuts"]
        total_cut = sum(float(c["duration_s"]) for c in cuts) or scene_dur
        base_in, parts = [], []
        for ci, c in enumerate(cuts):
            scaled = scene_dur * float(c["duration_s"]) / total_cut
            start = float(c["start_s"])
            if start + scaled > clip_dur + 0.05:
                raise RuntimeError(f"幕{idx} 短切視窗超出素材長度：{start}+{scaled:.2f}>{clip_dur}")
            base_in += ["-ss", f"{start:.3f}", "-t", f"{scaled:.3f}", "-i", str(base)]
            parts.append(
                f"[{ci}:v]split[a{ci}][b{ci}];"
                f"[a{ci}]scale=320:180:force_original_aspect_ratio=increase,crop=320:180,"
                f"gblur=sigma=12,scale=1280:720[bg{ci}];"
                f"[b{ci}]scale=1280:720:force_original_aspect_ratio=decrease[fg{ci}];"
                f"[bg{ci}][fg{ci}]overlay=(W-w)/2:(H-h)/2,fps=30,"
                f"trim=duration={scaled:.3f},setpts=PTS-STARTPTS[cut{ci}]")
        base_fc = ";".join(parts) + ";" + "".join(f"[cut{ci}]" for ci in range(len(cuts))) + f"concat=n={len(cuts)}:v=1:a=0,trim=duration={scene_dur:.3f},setpts=PTS-STARTPTS[base]"
        looped = False
        source_label = str(base) + f" subcuts={len(cuts)}"
    elif scene["type"] == "material_full":
        base = fetch_material(scene, work / "downloads")
        clip_dur = dur_of(base)
        looped = clip_dur - scene["start"] < scene_dur
        base_in = ["-ss", str(scene["start"]), "-stream_loop", "-1", "-i", str(base)]
        base_fc = ("[0:v]split[a][b];"
                   "[a]scale=320:180:force_original_aspect_ratio=increase,crop=320:180,"
                   "gblur=sigma=12,scale=1280:720[bg];"
                   "[b]scale=1280:720:force_original_aspect_ratio=decrease[fg];"
                   "[bg][fg]overlay=(W-w)/2:(H-h)/2,fps=30[base]")
        source_label = str(base)
    else:  # material_static：證據幕靜態呈現，禁止無意義縮放（無 zoompan）
        base = fetch_material(scene, work / "downloads")
        base_in = ["-loop", "1", "-framerate", "30", "-i", str(base)]
        base_fc = "[0:v]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,fps=30[base]"
        source_label = str(base)
    assert "zoompan" not in base_fc

    # 影音精確對齊 scene_dur：AAC frame 與 30fps frame 捨入會逐幕累積
    # 漂移（EP01 首版影音差 3.3 秒）；影片補尾幀、音訊補靜音後裁切。
    assert base_fc.endswith("[base]")
    base_fc = base_fc[:-len("[base]")] + (
        f",tpad=stop_mode=clone:stop_duration=1,"
        f"trim=duration={scene_dur:.3f},setpts=PTS-STARTPTS[base]")
    fc = base_fc + ";" + ";".join(ov_filters) + ";"
    fc += f"[{_audio_idx}:a]apad,atrim=0:{scene_dur:.3f},asetpts=PTS-STARTPTS[aout];"
    chain = "[base]"
    for oi, op in enumerate(overlay_ops):
        out_lbl = f"[v{oi}]" if oi < len(overlay_ops) - 1 else "[v]"
        fc += (f"{chain}[ov{oi}]overlay=0:0:"
               f"enable='between(t,{op['start']:.3f},{op['end']:.3f})'{out_lbl};")
        chain = f"[v{oi}]"
    fc = fc.rstrip(";")

    preset = (ep.get("render") or {}).get("preset", "veryfast")
    crf = str((ep.get("render") or {}).get("crf", 20))
    out = seg_dir / f"s{idx:03d}.mov"
    run(["ffmpeg", "-v", "error", "-y", *base_in, "-i", str(audio), *ov_inputs,
         "-filter_complex", fc, "-map", "[v]", "-map", "[aout]",
         "-t", f"{scene_dur:.3f}", "-r", "30", "-c:v", "libx264", "-preset", preset,
         "-crf", crf, "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", str(out)])
    return {"index": idx, "type": scene["type"], "source": source_label,
            "credit": scene["credit"], "flame": scene["flame"], "claim": scene["claim"],
            "subtitles": [w["subtitle"] for w in display_windows if w["subtitle"]],
            "windows": overlay_records,
            "overlay_layer_order": list(OVERLAY_LAYER_ORDER),
            "duration": round(scene_dur, 3), "looped": looped,
            "tts_providers": sorted(providers), "file": str(out)}


# ---------------------------------------------------------------- 縮圖
def make_thumbnail(ep, out_path: Path):
    """右側主持大隻、左側素材邊緣漸淡 + 大字高對比衝突疑問句（sample3 縮圖做法，
    不去背：主持圖全幅底圖，素材圖左側 alpha 漸層疊加）。"""
    thumb = ep.get("thumbnail") or {}
    host_img = resolve(ep["_dir"], thumb.get("host_image")) if thumb.get("host_image") else None
    bg_img = resolve(ep["_dir"], thumb.get("background_image")) if thumb.get("background_image") else None
    if (not bg_img or not bg_img.exists()) and thumb.get("background_image_url"):
        try:
            bg_img = fetch_material({"material_path": None, "material_url": thumb["background_image_url"]}, out_path.parent / "downloads")
            if str(bg_img).lower().endswith((".mp4", ".webm", ".mov")):
                frame = out_path.parent / "thumbnail_bg_frame.jpg"
                subprocess.run(["ffmpeg", "-y", "-ss", "2", "-i", str(bg_img), "-frames:v", "1", str(frame)], check=True, capture_output=True)
                bg_img = frame
        except Exception:
            bg_img = None
    real_full = thumb.get("layout") == "real_scene_full_host_small"
    if real_full and bg_img and bg_img.exists():
        # 實景全幅底圖（販賣機實景明顯），主持小圖右下合成，不遮實景主體
        bg0 = Image.open(bg_img).convert("RGB")
        scale = max(W / bg0.width, H / bg0.height)
        bg0 = bg0.resize((int(bg0.width * scale), int(bg0.height * scale)))
        x0 = (bg0.width - W) // 2; y0 = (bg0.height - H) // 2
        img = bg0.crop((x0, y0, x0 + W, y0 + H))
        if host_img and host_img.exists():
            hi = Image.open(host_img).convert("RGB")
            hw = 360; hi = hi.resize((hw, int(hi.height * hw / hi.width)))
            hi = hi.crop((0, 0, hw, min(hi.height, 300)))
            img.paste(hi, (W - hw - 24, H - hi.height - 24))
            ImageDraw.Draw(img).rectangle([W-hw-24, H-hi.height-24, W-24, H-24], outline=(255,210,0), width=6)
    elif host_img and host_img.exists():
        img = Image.open(host_img).convert("RGB")
        img = img.resize((W, int(img.height * W / img.width)))
        img = img.crop((0, 0, W, H)) if img.height >= H else img.resize((W, H))
    else:
        img = Image.new("RGB", (W, H), (30, 40, 70))
    if not real_full and bg_img and bg_img.exists():
        bg = Image.open(bg_img).convert("RGB")
        bg = bg.resize((int(bg.width * H / bg.height), H))
        if bg.width > 760:
            bg = bg.crop((0, 0, 760, H))
        grad = Image.new("L", (bg.width, H), 0)
        gd = ImageDraw.Draw(grad)
        for x in range(bg.width):
            alpha = int(235 * max(0.0, 1 - x / bg.width) ** 1.2)
            gd.line([(x, 0), (x, H)], fill=alpha)
        img.paste(bg, (0, 0), grad)
    # 左側壓暗保文字可讀
    shade = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(shade)
    for x in range(820):
        sd.line([(x, 0), (x, H)], fill=int(110 * (1 - x / 820)))
    img = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), img, shade)

    d = ImageDraw.Draw(img)
    lines = thumb.get("lines", [])
    colors = [(255, 210, 0), (255, 255, 255), (255, 120, 0)]
    y = 120
    for li, line in enumerate(lines[:3]):
        text = line["text"] if isinstance(line, dict) else line
        color = tuple(line["color"]) if isinstance(line, dict) and line.get("color") \
            else colors[li % len(colors)]
        size = 108
        font = _font(FONTB_CANDIDATES, size)
        while font.getlength(text) > 800 and size > 48:
            size -= 6
            font = _font(FONTB_CANDIDATES, size)
        d.text((36, y), text, font=font, fill=color, stroke_width=10, stroke_fill=(0, 0, 0))
        y += size + 42
    img.save(out_path, quality=90)
    return out_path


# ---------------------------------------------------------------- 檢查圖/證據
def extract_check_frames(video: Path, out_dir: Path, total_dur: float, step=10):
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    t = step / 2
    while t < total_dur - 1.5:
        p = out_dir / f"check_{int(t):04d}s.jpg"
        # 音訊尾巴可能比影像長，接近片尾的 seek 抓不到幀時退 1 秒重試，
        # 仍失敗就跳過該格，不得讓檢查圖弄垮已完成的渲染。
        for seek in (t, t - 1.0):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{seek:.1f}",
                            "-i", str(video), "-frames:v", "1", "-q:v", "3",
                            str(p)], capture_output=True)
            if p.exists() and p.stat().st_size > 0:
                frames.append((t, p))
                break
        else:
            print(f"[check] {t:.0f}s 抓幀失敗，跳過", file=sys.stderr)
        t += step
    # contact sheet（每格標秒數）
    if frames:
        cols = 6
        tw, th = 320, 180
        rows = (len(frames) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * tw, rows * (th + 22)), (20, 20, 20))
        d = ImageDraw.Draw(sheet)
        font = _font(FONT_CANDIDATES, 18)
        for n, (t, p) in enumerate(frames):
            im = Image.open(p).resize((tw, th))
            x, y = (n % cols) * tw, (n // cols) * (th + 22)
            sheet.paste(im, (x, y))
            d.text((x + 6, y + th + 2), f"{t:.0f}s", font=font, fill=(255, 255, 0))
        sheet.save(out_dir / "check-sheet.jpg", quality=88)
    return frames


def extract_scene_frames(video: Path, scenes_report, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    t = 0.0
    for s in scenes_report:
        mid = t + s["duration"] / 2
        p = out_dir / f"scene{s['index']:03d}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{mid:.2f}",
                        "-i", str(video), "-frames:v", "1", "-q:v", "3",
                        str(p)], capture_output=True)
        s["start_sec"] = round(t, 2)
        s["end_sec"] = round(t + s["duration"], 2)
        s["evidence_frame"] = str(p)
        t += s["duration"]


def write_evidence(ep, report, out_dir: Path):
    lines = [f"# 逐幕證據清單：{ep.get('title','')}",
             "",
             f"- 片長 {report['total_duration']:.1f} 秒（正式集閘門 900-1200："
             f"{'通過' if report['gates']['duration_ok'] else '未通過/非正式集'}）",
             f"- 主持時長占比 {report['host_ratio_duration']:.1%}（目標約 10%）",
             f"- 素材幕動態占比 {report['dynamic_ratio_scenes']:.1%}（幕數）/"
             f"{report['dynamic_ratio_duration']:.1%}（素材時長）",
             f"- TTS：{report['tts']}",
             "- 人工整片逐幕看完/聽完：☐ 未完成（程式證據不代替人眼人耳，嚴格審查鐵則）",
             "",
             "| 幕 | 時間 | 類型 | 素材來源 | Credit | 宣稱 | 字幕/火焰字 | 截圖 | 自動閘門 | 人工 |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for s in report["scenes"]:
        subs = " / ".join(x for x in s["subtitles"] if x) or (f"火焰字：{s['flame']}" if s["flame"] else "")
        gate = "通過" + ("（素材循環警告）" if s["looped"] and s["type"] == "material_full" else "")
        lines.append(
            f"| {s['index']} | {s['start_sec']:.1f}-{s['end_sec']:.1f}s | {s['type']} "
            f"| {Path(s['source']).name} | {s['credit'] or '-'} | {s['claim'] or '-'} "
            f"| {subs} | {Path(s['evidence_frame']).name} | {gate} | ☐ |")
    # 字幕證據共用格式（Mo 2026-12-25，media/subtitle_evidence.py）：
    # 逐窗攤平（火焰窗 emphasis、其餘字幕窗），旁白逐窗對位、
    # bbox/occluders 取實際 layout_boxes；frame_checks 三欄留
    # null 待逐張親眼填（像素 ok 只當輔助欄，不代填），未填
    # 公開 fail-closed。另寫 subtitle_evidence.json 供上傳複核。
    import sys as _sys
    _sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from media.subtitle_evidence import write_subtitle_evidence
    _sub_scenes = []
    for _scene in report["scenes"]:
        for _win in _scene.get("windows") or []:
            _boxes = _win.get("bboxes") or {}
            _sub_scenes.append({
                "scene": _scene["index"],
                "start_seconds": round(
                    _scene.get("start_sec", 0) + _win["start"], 3),
                "end_seconds": round(
                    _scene.get("start_sec", 0) + _win["end"], 3),
                "narration_text": _win.get("narration", ""),
                "subtitle_text": _win.get("subtitle") or "",
                "emphasis": bool(_win.get("flame")),
                "emphasis_text": _win.get("flame") or "",
                "subtitle_bbox": _boxes.get("subtitle"),
                "font_size_px": SUB_FONT_SIZE,
                "line_count": 1,
                "occluders": {k: v for k, v in _boxes.items()
                              if k in ("logo", "credit", "flame")},
            })
    _frame_checks = [{
        "time_seconds": c["t"], "frame": c.get("frame", ""),
        "subtitle_visible": None, "subtitle_readable": None,
        "subtitle_occluded": None, "pixel_ok": c.get("ok"),
    } for c in report.get("frame_subtitle_checks") or []]
    _sub_evidence, _sub_reasons = write_subtitle_evidence(
        str(out_dir / "subtitle_evidence.json"), _sub_scenes,
        duration_seconds=report["total_duration"],
        layout_preset="bitdog_720p", pipeline="bitdog",
        frame_checks=_frame_checks or None)
    report["subtitle_evidence"] = _sub_evidence
    report["subtitle_evidence_path"] = str(
        out_dir / "subtitle_evidence.json")
    report["subtitle_gate_reasons"] = _sub_reasons
    (out_dir / "evidence.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out_dir / "evidence.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- 主渲染
def render(ep, out_dir: Path, workers=4):
    errors, warnings, stats = validate(ep)
    for w in warnings:
        print(f"[warn] {w}", file=sys.stderr)
    if errors:
        for e in errors:
            print(f"[gate] {e}", file=sys.stderr)
        raise SystemExit(f"閘門擋下：{len(errors)} 項錯誤（見上）")
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = Path(os.path.expanduser(
        (ep.get("tts") or {}).get("cache_dir", str(out_dir / "tts_cache"))))
    tts = TTSEngine(ep, cache_dir, out_dir)

    scenes = ep["scenes"]
    results = [None] * len(scenes)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(render_scene, i + 1, s, ep, tts, out_dir): i
                   for i, s in enumerate(scenes)}
        for fut in futures:
            results[futures[fut]] = fut.result()
    ledger = tts.flush_ledger()

    list_file = out_dir / "seg" / "list.txt"
    list_file.write_text("\n".join(f"file '{Path(r['file']).resolve()}'" for r in results))
    video = out_dir / f"{ep.get('episode_id', 'bitdog')}.mp4"
    final_cmd = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
                 "-i", str(list_file)]
    # 雙聲道平衡（Mo 2026-12-29）：TTS 單聲道置中複製左右聲道，
    # 成片一律 stereo 48kHz；mono 成片由下方 post gate 擋下。
    audio_filters = ["aresample=48000", "pan=stereo|c0=c0|c1=c0", "apad"]
    if (ep.get("audio") or {}).get("loudnorm"):
        # 兩段式 loudnorm：單段 dynamic 實測只到 -16.6 LUFS（目標 -14），
        # 先量測再帶 measured 參數套用；量測失敗退回單段。
        # 目標 I=-11.5/TP=-1.5：raw -23.1 LUFS、TP -4.1，I=-14 兩段式實測只到 -16.9
        loud = "loudnorm=I=-11.5:TP=-1.5:LRA=11"
        meas = subprocess.run(
            ["ffmpeg", "-v", "info", "-f", "concat", "-safe", "0",
             "-i", str(list_file), "-vn", "-af", loud + ":print_format=json",
             "-f", "null", "-"], capture_output=True, text=True)
        m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", meas.stderr, re.S)
        if m:
            try:
                d = json.loads(m.group(0))
                loud += (f":measured_I={d['input_i']}:measured_TP={d['input_tp']}"
                         f":measured_LRA={d['input_lra']}"
                         f":measured_thresh={d['input_thresh']}"
                         f":offset={d['target_offset']}:linear=false")
                print(f"[loudnorm] measured I={d['input_i']} TP={d['input_tp']}",
                      file=sys.stderr)
            except (ValueError, KeyError) as exc:
                print(f"[loudnorm] 量測解析失敗，退回單段：{exc}", file=sys.stderr)
        audio_filters.append(loud)
    final_cmd += ["-af", ",".join(audio_filters),
                  "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ac", "2",
                  "-ar", "48000", "-shortest", str(video)]
    run(final_cmd)

    total = dur_of(video)
    host_dur = sum(r["duration"] for r in results if r["type"] == "host_full")
    mat_dur = sum(r["duration"] for r in results if r["type"].startswith("material"))
    dyn_dur = sum(r["duration"] for r in results if r["type"] == "material_full")
    formal = bool(ep.get("formal", True))
    gates = {
        "duration_ok": (FORMAL_MIN_SEC <= total <= FORMAL_MAX_SEC) if formal else None,
        "host_ratio_ok": (HOST_RATIO_RANGE[0] <= host_dur / total <= HOST_RATIO_RANGE[1]) if formal else None,
        "dynamic_scenes_ok": stats["dynamic_ratio_scenes"] >= DYNAMIC_MIN_RATIO,
        "material_loop_scenes": [r["index"] for r in results
                                 if r["looped"] and r["type"] == "material_full"],
    }
    # 音畫長度差閘門：差 >1 秒代表漂移累積，尾句會播到畫面外。
    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,duration,channels",
         "-of", "json", str(video)], text=True)
    stream_durs = {}
    audio_channels = 0
    for stream in json.loads(probe).get("streams", []):
        if stream.get("duration") not in (None, "N/A"):
            stream_durs[stream["codec_type"]] = float(stream["duration"])
        if stream.get("codec_type") == "audio":
            audio_channels = int(stream.get("channels") or 0)
    gates["audio_channels"] = audio_channels
    av_diff = abs(stream_durs.get("audio", 0) - stream_durs.get("video", 0))
    gates["av_duration_diff"] = round(av_diff, 3)
    post_errors = []
    if audio_channels != 2:
        post_errors.append(f"音訊聲道數 {audio_channels} != 2（雙聲道平衡鐵則）")
    if av_diff > 1.0:
        post_errors.append(f"音畫長度差 {av_diff:.2f} 秒 > 1 秒（漂移累積）")
    if formal and not gates["duration_ok"]:
        post_errors.append(f"片長 {total:.1f} 秒不在正式集 900-1200 秒")
    if formal and not gates["host_ratio_ok"]:
        post_errors.append(f"主持時長占比 {host_dur/total:.1%} 超出 {HOST_RATIO_RANGE}（目標約 10%）")
    if formal and gates["material_loop_scenes"] and not all(
            scenes[i - 1]["allow_loop"] for i in gates["material_loop_scenes"]):
        post_errors.append(f"素材幕循環重播（片段短於幕長）：幕 {gates['material_loop_scenes']}"
                           "，請換長片段或縮短該幕旁白（或該幕 allow_loop=true 明示接受）")

    thumb = make_thumbnail(ep, out_dir / "thumbnail.jpg")
    check_frames = extract_check_frames(video, out_dir / "check", total)
    frame_checks = check_frame_subtitles(check_frames, results)
    gates["subtitle_frames_ok"] = all(c["ok"] for c in frame_checks)
    gates["overlay_pixels_ok"] = True  # render_scene 內已逐窗像素閘門
    bad_frames = [c for c in frame_checks if not c["ok"]]
    if bad_frames:
        post_errors.append(
            "每10秒截圖字幕像素檢查不合格："
            + "；".join(f"{c['t']}s 應有{c['expected']}「{c['text']}」"
                        f"白字{c['white_pixels']}px/火焰{c['flame_pixels']}px"
                        for c in bad_frames))
    extract_scene_frames(video, results, out_dir / "evidence_frames")
    report = {
        "episode_id": ep.get("episode_id"), "title": ep.get("title"), "formal": formal,
        "video": str(video), "thumbnail": str(thumb),
        "total_duration": round(total, 2),
        "host_ratio_duration": round(host_dur / total, 4),
        "dynamic_ratio_scenes": stats["dynamic_ratio_scenes"],
        "dynamic_ratio_duration": round(dyn_dur / mat_dur, 4) if mat_dur else 0,
        "check_frames": len(check_frames),
        "frame_subtitle_checks": frame_checks,
        "tts": {"provider": tts.provider, "voice": tts.voice,
                "rate_percent": tts.rate_percent,
                "azure_chars_synthesized": tts.azure_chars_synthesized,
                "cache_hits": tts.cache_hits, "providers_used": tts.providers_used,
                "ledger_md_appended": ledger},
        "gates": gates, "post_errors": post_errors, "warnings": warnings,
        "stats": stats, "scenes": results,
    }
    write_evidence(ep, report, out_dir)
    print(json.dumps({k: report[k] for k in
                      ("video", "thumbnail", "total_duration", "host_ratio_duration",
                       "dynamic_ratio_scenes", "dynamic_ratio_duration",
                       "check_frames", "tts", "gates", "post_errors")},
                     ensure_ascii=False, indent=1))
    if post_errors:
        raise SystemExit("成片閘門擋下：" + "；".join(post_errors))
    return report


# ---------------------------------------------------------------- subfix
_FLAME_KEYWORDS = ["開場", "總結", "結尾", "判決", "法院", "懸賞", "通緝",
                   "不是", "丟", "判", "凍結", "駁回", "藐視"]


def select_flame_keep(scenes, max_keep=None):
    """火焰字降級選幕：保留關鍵幕（開場/結尾/claim 關鍵字/數字/問號加權），
    其餘降級為一般字幕幕。回傳保留的幕 index（0-based）集合。"""
    if max_keep is None:
        max_keep = max(1, int(len(scenes) * FLAME_MAX_RATIO))
    candidates = [i for i, s in enumerate(scenes) if s.get("flame")]
    if len(candidates) <= max_keep:
        return set(candidates)

    def score(i):
        s = scenes[i]
        v = 0
        if i == candidates[0]:
            v += 100
        if i == candidates[-1]:
            v += 90
        claim = s.get("claim", "")
        v += 10 * sum(k in claim for k in _FLAME_KEYWORDS)
        if any(ch.isdigit() for ch in s["flame"]):
            v += 5
        if "？" in s["flame"] or "！" in s["flame"]:
            v += 5
        return v

    ranked = sorted(candidates, key=lambda i: (-score(i), i))
    return set(ranked[:max_keep])


def make_subfix(raw_ep):
    """產出修正版 episode dict（不覆蓋原檔）：火焰字降級至 <=15% 關鍵幕、
    chunks 展開為有效字幕窗（每窗 subtitle+narraton 切片）、subtitle_mode=full。"""
    import copy
    ep = copy.deepcopy(raw_ep)
    ep["subtitle_mode"] = "full"
    keep = select_flame_keep(ep["scenes"])
    for i, scene in enumerate(ep["scenes"]):
        if scene.get("flame") and i not in keep:
            scene["flame_removed"] = scene["flame"]
            scene["flame"] = None
        chunks = [{"subtitle": c.get("subtitle"), "narration": c.get("narration", "")}
                  if isinstance(c, dict) else {"subtitle": c[0], "narration": c[1]}
                  for c in scene.get("chunks", [])]
        scene["chunks"] = [
            {"subtitle": p["subtitle"], "narration": p["narration"]}
            for c in chunks for p in effective_pieces(c)]
    return ep


def main():
    ap = argparse.ArgumentParser(description="比特汪正式集參數化管線")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("validate", "render", "subfix"):
        p = sub.add_parser(name)
        p.add_argument("episode", help="episode JSON 路徑")
        if name == "validate":
            p.add_argument("--check-material-urls", action="store_true",
                           help="逐幕預檢素材 URL 可用性（渲染前、TTS 花費前）")
        if name == "render":
            p.add_argument("--out", required=True, help="輸出目錄")
            p.add_argument("--workers", type=int, default=4)
        if name == "subfix":
            p.add_argument("--out", required=True, help="修正版 JSON 輸出路徑（不覆蓋原檔）")
    args = ap.parse_args()
    if args.cmd == "subfix":
        raw = json.loads(Path(args.episode).read_text(encoding="utf-8"))
        fixed = make_subfix(raw)
        Path(args.out).write_text(
            json.dumps(fixed, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"out": args.out, "scenes": len(fixed["scenes"]),
                          "flame_scenes": sum(1 for s in fixed["scenes"] if s.get("flame")),
                          "chunks": sum(len(s["chunks"]) for s in fixed["scenes"])},
                         ensure_ascii=False))
        return
    ep = load_episode(args.episode)
    if args.cmd == "validate":
        errors, warnings, stats = validate(ep)
        if getattr(args, "check_material_urls", False):
            url_errors = check_material_urls(ep)
            errors = errors + url_errors
            stats["material_urls_checked"] = True
            stats["material_url_errors"] = len(url_errors)
        print(json.dumps({"errors": errors, "warnings": warnings, "stats": stats},
                         ensure_ascii=False, indent=1))
        raise SystemExit(1 if errors else 0)
    render(ep, Path(args.out), workers=args.workers)


if __name__ == "__main__":
    main()
