"""Shorts 生產程式：GROK 原程式參數化版（Mo 2026-12-25 13:33-13:36 定版）。

版型範本 = Solana Shorts https://youtube.com/shorts/v4Rr5apHPCE，
原始程式 video_engine_v2/build_sol_ep02_shorts.py（950 行，FPS=30）。
本檔由該原程式逐行參數化而來：版型幾何／配色／字級／主播位置大小／
面板／字幕／動畫曲線與時長／fps=30 全部原封不動（常數不改值）；
只允許換內容參數——標題文字、劇本（beats display/tts）、面板數字與
文字、素材圖、配音（beat wav 或 TTS）。任何版型參數改動 = 不合格。

Episode 內容寫在 JSON（schema 見 validate_episode / EPISODE_SCHEMA），
範例（原片內容逐值）：video_engine_v2/episodes/shorts_grok_sol_ep02.json

Usage:
  python video_engine_v2/build_shorts_grok.py \
      --episode video_engine_v2/episodes/<episode>.json \
      --out /path/to/shorts.mp4 --contact-sheet /path/to/sheet.jpg
  python video_engine_v2/build_shorts_grok.py --episode <ep>.json \
      --validate-episode-only
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from video_engine_v2.book_visuals import ease_out_cubic, ease_out_quart  # noqa: E402
from video_engine_v2.speaker_vtuber import apply_focus_np, resolve_vtuber_clip  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
TEMPLATE_SOURCE = "v4Rr5apHPCE"  # https://youtube.com/shorts/v4Rr5apHPCE
assert FPS == 30, "Shorts fps 鎖定 30（原片值），不得改"
# 連續動畫規則（原程式 render 迴圈本就如此，寫死防回歸）：
# host/card 每幀以 t = i / FPS（i = frame index，即 t*30 取樣）連續計算；
# 禁止 20fps 取幀、progress 量化成 20 階、重複幀湊 30。
# 揭示後持續微動畫來自原程式本身：count-up/bar 連續進度、Ken Burns、
# CTA bob、主播 30fps 片段逐幀 ping-pong；靜止幀比例門檻見
# media/shorts_fps_gate.py（<=25%，原片實測 17%）。
CONTINUOUS_ANIMATION = dict(sample_fps=30, forbid_quantize_fps=20,
                            forbid_duplicate_frame_padding=True,
                            static_frame_ratio_max=0.25)
MCI_CLIP_DIR = REPO_ROOT / "assets" / "mci30_vtuber_clips"
DEFAULT_ASSET_DIR = REPO_ROOT / "assets" / "sol_ep02_long"
FONT_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FONT_REG = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"

# Solana + 幣圈報報 studio palette
SOL_PURPLE = (153, 69, 255)
SOL_MINT = (20, 241, 149)
SOL_CYAN = (0, 194, 255)
WARN_RED = (255, 92, 108)
GOLD = (255, 209, 102)
CAT = (135, 128, 255)
DOG = (255, 195, 75)

SPEAKER_STYLE = {
    "cat": {"label": "以太喵", "bg": (91, 82, 229, 245), "border": (170, 165, 255, 255), "fg": (255, 255, 255, 255)},
    "dog": {"label": "比特汪", "bg": (245, 166, 35, 245), "border": (255, 214, 130, 255), "fg": (20, 18, 12, 255)},
}
VOICES = {
    "cat": ("zh-TW-HsiaoChenNeural", "+14%", "+0Hz"),
    "dog": ("zh-TW-YunJheNeural", "+14%", "+0Hz"),
}

# MCI clips opt-in only: ear position not verified one-front-one-back; do not replace formal hosts
MCI_CLIP_MAP: dict[tuple[str, str, str], str] = {
    ("cat", "solo", "shocked"): "cat_solo_shocked_mci30.mp4",
    ("dog", "solo", "deadpan"): "dog_solo_deadpan_mci30.mp4",
    ("cat", "dual", "roast"): "dual_cat_talks_roast_mci30.mp4",
    ("dog", "dual", "excited"): "dual_dog_talks_excited_mci30.mp4",
}

# YouTube Shorts safe zone: right action rail ~x>930 below y~1000, bottom caption ~y>1560
SAFE_RIGHT = 900
SAFE_BOTTOM = 1540
SUB_CENTER_X = 480

LEAD = 0.04
PAUSE = 0.10

# ---------------------------------------------------------------- episode config
# 只允許換內容參數。visual 只能用原程式七種面板（版型/動畫邏輯固定），
# panel 內只放文字與數字；配色/字級/座標不在 schema 內，無法由 episode 改。
VISUAL_TYPES = ("hook_crash", "doubt_card", "paradox_split", "etf_bars",
                "alpenglow_speed", "risks_panel", "cta_ep02")
EPISODE_SCHEMA = {
    "banner_label": "str, banner 紫 pill 文字（原片: 加密貨幣深入介紹 EP02）",
    "channel_text": "str, banner 右側頻道文字（原片: 幣圈報報｜以太喵 × 比特汪）",
    "title": "str, mint 54 字單行標題（fit_font 自動縮至寬 980）",
    "asset_dir": "str, 素材圖目錄（相對 repo root 或絕對路徑）",
    "beats": [{
        "id": "str", "speaker": "cat|dog", "framing": "solo|dual",
        "emotion": "str, speaker_vtuber registry 情緒（或給 clip 路徑覆蓋）",
        "clip": "str?, 主播片段路徑（相對 repo root/絕對）；缺省照原程式 MCI/registry 解析",
        "visual": " | ".join(VISUAL_TYPES),
        "asset": "str?, 素材圖檔名（asset_dir 下）或路徑；全片不得重複",
        "sfx": "impact|tick|whoosh|chime|warn|ding|null",
        "display": "str, 字幕文字（\\n 分兩行）",
        "tts": "str, 配音稿（給 wav 時可缺）",
        "wav": "str?, 預錄配音 wav 路徑（Azure 等）；缺省 edge-tts 照原程式",
        "panel": "dict, 該 visual 的文字/數字（見各 draw_* 讀取欄位）",
    }],
}
# panel 欄位（缺欄位 = 用原片 Solana 值，範例 JSON 逐值寫明）：
# hook_crash: badge_text, price_from, price_to, price_from_decimals,
#   drop_pct, drop_label_prefix, footer_text
# doubt_card: heading, items[{tag, desc}]（最多 3，配色照原程式順序）
# paradox_split: left{heading, main, quote, metric_text},
#   right{heading, main, quote, countup_prefix, countup_value,
#   countup_decimals, countup_suffix}
# etf_bars: badge_text, bars[{label, value, decimals, prefix, suffix,
#   bar_fraction}]（2 條，配色/延遲照原程式）
# alpenglow_speed: badge_text, top{label, value_text, bar_fraction},
#   bottom{label, from_value, to_value, unit, bar_fraction}, footnote
# risks_panel: heading, items[{num, title, sub}]（最多 4，配色照原程式順序）
# cta_ep02: cta_text

_LAYOUT_KEYS_FORBIDDEN = {
    "fps", "width", "height", "canvas", "geometry", "color", "colors",
    "palette", "font", "font_size", "panel_box", "stage", "subtitle_y",
    "banner_box", "radius", "outline", "animation", "ease", "duration_s",
}


def _reject_layout_keys(obj: Any, path: str = "episode") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in _LAYOUT_KEYS_FORBIDDEN:
                raise ValueError(
                    f"{path}.{k}: 版型參數禁止由 episode 改動"
                    "（100% 套用 v4Rr5apHPCE 原值）")
            _reject_layout_keys(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _reject_layout_keys(v, f"{path}[{i}]")


# 笑話梗內容詞（2026-12-30 下午審計）：早上閘門只數 [[笑話梗]] 標記，
# 今日中午 ctkPtSKRcNA s6 標記旁白是正經句「誠實的人反而被一起罰」、
# 梗只在 panel badge「貓被冤枉還要賠罐罐？」，標記充數照樣通過——
# 與 12-27 鬥嘴標記充數同型。標記 beat 的旁白（tts/display）必須含
# 貓狗/生活梗詞才計數，panel 梗不算旁白梗；無詞的冷笑話改寫成
# 貓狗/生活比喻（頻道靈魂）再標記。
JOKE_CUES = ("貓", "狗", "汪", "喵", "罐罐", "魚乾", "骨頭", "肉乾",
             "牽繩", "貓砂", "尾巴", "爪子", "明牌", "跳水", "洗澡",
             "罰單", "搬家", "下班", "碎屑", "雷射", "敲門", "帳單",
             "電費", "年終", "薪水", "餐廳", "電梯", "薄冰", "熟客",
             "會員卡", "禮物", "錢包先", "先下班")
SHORTS_HISTORY_PATH = REPO_ROOT / "assets" / "shorts_grok_episode_history.json"


def _gag_clause(text: str) -> str:
    """取笑話梗所在子句（最後一個逗號後）供跨集重複比對。"""
    import re as _re
    parts = [t for t in _re.split(r"[，。！？、；：\n]", text) if t.strip()]
    return parts[-1].strip() if parts else text.strip()


def episode_history_reasons(beats: list, gag_texts: list,
                            history: list) -> list:
    """跨集防複製（2026-12-30 下午審計）：今日中午 Shorts 與昨晚
    visual+sfx 逐幕序列 14/14 完全相同（複製上一集骨架換文案），
    且 s13「罐罐先分開放」與昨晚「罐罐分開放」同梗重複。
    與近 3 集任一集同長且 visual/sfx 逐幕相同率皆 >=0.8 擋下；
    笑話子句與近集相似度 >=0.5 擋下（同一梗不重複，Mo 2026-12-26）。
    """
    import difflib
    reasons = []
    visuals = [b.get("visual") for b in beats if isinstance(b, dict)]
    sfxs = [b.get("sfx") for b in beats if isinstance(b, dict)]
    for prev in (history or [])[-3:]:
        pv, ps = prev.get("visuals") or [], prev.get("sfx") or []
        if len(pv) == len(visuals) and len(visuals) >= 6:
            v_same = sum(a == b for a, b in zip(visuals, pv)) / len(visuals)
            s_same = (sum(a == b for a, b in zip(sfxs, ps)) / len(sfxs)
                      if len(ps) == len(sfxs) else 0.0)
            if v_same >= 0.8 and s_same >= 0.8:
                reasons.append(
                    f"visual+sfx 序列與近集 {prev.get('label', '?')} "
                    f"逐幕相同率 visual {v_same:.0%}/sfx {s_same:.0%}"
                    "（複製上一集骨架）：依本集內容重選面板順序與音效，"
                    "技巧依數據形狀匹配、歷史罰分真輪替，不得整集複製")
        for cur in gag_texts:
            for old in prev.get("gag_texts") or []:
                ratio = difflib.SequenceMatcher(
                    None, _gag_clause(cur), _gag_clause(old)).ratio()
                if ratio >= 0.5:
                    reasons.append(
                        f"笑話梗與近集 {prev.get('label', '?')} 重複"
                        f"（{_gag_clause(cur)!r} vs {_gag_clause(old)!r}，"
                        f"相似度 {ratio:.2f}）：同一梗不重複，換新梗扣主題")
    return reasons


def load_shorts_history(path=None) -> list:
    p = Path(path) if path else SHORTS_HISTORY_PATH
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def record_episode_history(ep: dict, label: str = "", path=None) -> dict:
    """build 成功後寫回歷史（本地檔＋成片旁 entry 供生產者批次 commit）。"""
    entry = {"label": label or ep.get("title", ""),
             "title": ep.get("title", ""),
             "visuals": [b.get("visual") for b in ep["beats"]],
             "sfx": [b.get("sfx") for b in ep["beats"]],
             "gag_texts": ep.get("_gag_texts") or []}
    p = Path(path) if path else SHORTS_HISTORY_PATH
    history = merge_history_entry(load_shorts_history(p), entry)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(history, ensure_ascii=False, indent=2),
                 encoding="utf-8")
    return entry


def merge_history_entry(history: list, entry: dict) -> list:
    """合併一筆歷史 entry；身分是標題+序列，不是 label。

    2026-12-31 早上審計：昨晚 f9_cgdwNomY build 成功只寫 runner 本機檔，
    main 歷史仍只有 2 筆，下一集複製昨晚序列也擋不到。
    2027-01-01 下午審計：label 是輸出目錄名、生產載體目錄跨集重用，
    舊去重以 label 判同集——12-31 晚 AETS9Maj0tg 與中午同 label 被
    already-recorded 吞掉、main 歷史根本沒有該集；今日中午
    a7PBbbUgUk0 歷史裡是舊草稿序列，final 版同 label 也寫不進去，
    防複製閘門比對的是錯的上一集。改判：同標題同序列才去重；
    同標題不同序列 = 同集草稿被 final 取代（原位更新）；同 label
    不同標題 = 不同集，照常新增。"""
    out = [h for h in (history or []) if isinstance(h, dict)]
    for i, h in enumerate(out):
        same_seq = (h.get("visuals") == entry.get("visuals")
                    and h.get("sfx") == entry.get("sfx")
                    and h.get("gag_texts") == entry.get("gag_texts"))
        if h.get("title") and h.get("title") == entry.get("title"):
            if same_seq:
                return out[-30:]
            out[i] = entry  # 同集 final 取代草稿，位置不變
            return out[-30:]
        if same_seq and h.get("label") == entry.get("label"):
            return out[-30:]
    out.append(entry)
    return out[-30:]


def visual_share_reasons(beats: list) -> list:
    """集內面板最高頻占比（第三階段成品分布，2027-01-01 下午審計）。

    跨集序列閘門只管整集複製，不管集內單一面板洗版：12-31 晚
    AETS9Maj0tg doubt_card 6/12=50% 照樣公開，今午 a7PBbbUgUk0
    paradox_split 4/11=36%（不含 CTA）為正常輪替。正式集 >=8 beats
    時，單一 visual（不含 cta_ep02）占比 >40% 擋在燒 TTS 前，
    依數據形狀改選其他面板（技巧×數據匹配在前、輪替在後）。"""
    from collections import Counter
    visuals = [b.get("visual") for b in (beats or [])
               if isinstance(b, dict) and b.get("visual") != "cta_ep02"]
    if len(visuals) < 8:
        return []
    top, count = Counter(visuals).most_common(1)[0]
    if count / len(visuals) > 0.40:
        return [f"visual {top} 佔 {count}/{len(visuals)}"
                f"（{count / len(visuals):.0%}）> 40%：單一面板洗版，"
                "依各幕數據形狀改選其他面板真輪替，不得整集同一種卡"]
    return []


# --- panel 完整性閘門（2027-01-02 下午審計）---
# draw_* 缺欄位時靜默畫範本集（Solana EP02）舊數字/舊文案：
# hook_crash 預設 $295.40→$60、etf_bars 預設 +$6.24億、doubt_card
# 預設「社群最常罵 Solana 的三件事」等。validate 過去不查 panel，
# 漏填一格就把別集的查證數字畫上本集畫面，屬事實級寫死。
# production 每 beat 必填該 visual 的內容欄位，缺欄位擋在燒 TTS 前；
# 非 production（範本重現）維持原預設，不影響範本對照。
_PANEL_REQUIRED = {
    "hook_crash": ("badge_text", "price_from", "price_to", "drop_pct",
                   "footer_text"),
    "doubt_card": ("heading", "items"),
    "paradox_split": ("left", "right"),
    "etf_bars": ("badge_text", "bars"),
    "alpenglow_speed": ("badge_text", "top", "bottom", "footnote"),
    "risks_panel": ("heading", "items"),
    "cta_ep02": ("cta_text",),
}
_PANEL_NESTED = {
    "paradox_split": (("left", ("heading", "main", "quote",
                                "metric_text")),
                      ("right", ("heading", "main", "quote",
                                 "countup_value", "countup_suffix"))),
    "alpenglow_speed": (("top", ("label", "value_text",
                                 "bar_fraction")),
                        ("bottom", ("label", "from_value", "to_value",
                                    "unit", "bar_fraction"))),
}
_PANEL_ITEMS = {  # visual -> (每項必填, 最少, 最多)
    "doubt_card": (("tag", "desc"), 1, 3),
    "risks_panel": (("title", "sub"), 1, 4),
    "etf_bars": (("label", "value", "bar_fraction"), 2, 2),
}


def _panel_missing(spec, keys):
    return [k for k in keys
            if spec.get(k) is None or spec.get(k) == ""]


def panel_completeness_reasons(beats: list) -> list:
    """production panel 必填欄位檢查；缺欄位=會畫範本集舊資料。"""
    reasons = []
    for b in beats or []:
        if not isinstance(b, dict):
            continue
        visual = b.get("visual")
        required = _PANEL_REQUIRED.get(visual)
        if required is None:
            continue  # 未知 visual 由 validate 本體擋
        spec = b.get("panel") if isinstance(b.get("panel"), dict) else {}
        missing = _panel_missing(spec, required)
        for parent, keys in _PANEL_NESTED.get(visual, ()):
            sub = spec.get(parent)
            if isinstance(sub, dict):
                missing += [f"{parent}.{k}"
                            for k in _panel_missing(sub, keys)]
        item_rule = _PANEL_ITEMS.get(visual)
        if item_rule:
            keys, lo, hi = item_rule
            field = "bars" if visual == "etf_bars" else "items"
            items = spec.get(field)
            if isinstance(items, list):
                if not lo <= len(items) <= hi:
                    reasons.append(
                        f"beat {b.get('id')} {visual} {field} "
                        f"{len(items)} 項，須 {lo}-{hi} 項"
                        "（超出面板版面會溢出/重複畫同一條）")
                for i, it in enumerate(items):
                    if isinstance(it, dict):
                        missing += [f"{field}[{i}].{k}" for k in
                                    _panel_missing(it, keys)]
                    else:
                        missing.append(f"{field}[{i}]")
        if missing:
            reasons.append(
                f"beat {b.get('id')} {visual} panel 缺 "
                + "、".join(missing)
                + "：缺欄位會靜默畫範本集舊數字/舊文案，"
                "逐格填本集查證內容")
    return reasons


def commit_history_entry_to_github(entry: dict) -> str:
    """Actions 內用 GITHUB_TOKEN 把 entry 寫回 main 歷史檔（Contents API）。
    本機/無 token 回傳 skipped；API 失敗回傳 failed:<status>，由呼叫端出聲。
    不改 workflow（App 無 workflows 權限），寫回在程式內完成。"""
    import base64 as _b64
    import os as _os
    import urllib.request as _rq
    token = _os.environ.get("GITHUB_TOKEN") or ""
    repo = _os.environ.get("GITHUB_REPOSITORY") or ""
    if not token or not repo:
        return "skipped:no-token"
    path = "assets/shorts_grok_episode_history.json"
    api = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {"Authorization": f"Bearer {token}",
               "Accept": "application/vnd.github+json",
               "User-Agent": "shorts-history-writeback"}
    for _attempt in range(2):
        try:
            req = _rq.Request(api + "?ref=main", headers=headers)
            with _rq.urlopen(req, timeout=30) as resp:
                cur = json.loads(resp.read().decode())
            remote = json.loads(_b64.b64decode(cur["content"]).decode())
            merged = merge_history_entry(remote, entry)
            if merged == remote:
                return "already-recorded"
            body = json.dumps({
                "message": "chore(shorts): record episode history "
                           f"{entry.get('label', '')} [skip ci]",
                "content": _b64.b64encode(
                    (json.dumps(merged, ensure_ascii=False, indent=2)
                     + "\n").encode()).decode(),
                "sha": cur["sha"], "branch": "main"}).encode()
            req = _rq.Request(api, data=body, method="PUT",
                              headers={**headers,
                                       "Content-Type": "application/json"})
            with _rq.urlopen(req, timeout=30) as resp:
                return f"committed:{resp.status}"
        except Exception as exc:  # 409 競爭重試一次，其餘出聲不吞
            code = getattr(exc, "code", None)
            if code == 409 and _attempt == 0:
                continue
            return f"failed:{code or type(exc).__name__}"
    return "failed:409"


# --- 首幀數字跨層計數閘門（2026-12-31 自我優化規則、2027-01-01 早上審計接線）---
# 昨晚 f9_cgdwNomY 首幀同一數字標題行/面板/字幕三層重複（660x3、六成x3），
# 今午 Qq72CP4a5Bo 同病（六成x3），自評卻通過——規則沒進程式等於不存在。
# 首幀 = 畫面標題行（ep.title）+ 第一 beat 面板全部文字 + 第一 beat 字幕
# （display）；每個查證數字全幀只出現一次，>=2 次擋在燒 TTS/渲染之前。
# YouTube 標題 metadata 不在此計（不在畫面上）。日期（年月日）與小整數
# （<10，如「兩則」）不計，避免誤擋；百分比與「X成」視為同一數字；
# 萬/億縮放正規化（660萬 == 六百六十萬 == 6600000）。
_CN_DIGITS = {"零": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4,
              "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000}


def _cn_number_value(text: str) -> float | None:
    """中文數字轉值（支援十百千萬億與點小數）；無法解析回 None。"""
    if "點" in text:
        whole, _, frac = text.partition("點")
        scale = 1.0
        if frac.endswith(("萬", "億")):
            scale = 10 ** 4 if frac.endswith("萬") else 10 ** 8
            frac = frac[:-1]
        base = _cn_number_value(whole) if whole else 0.0
        if base is None or not frac or any(c not in _CN_DIGITS for c in frac):
            return None
        return (base + sum(_CN_DIGITS[c] * 10 ** -(i + 1)
                           for i, c in enumerate(frac))) * scale
    total, section, digit = 0.0, 0.0, None
    for ch in text:
        if ch in _CN_DIGITS:
            digit = _CN_DIGITS[ch]
        elif ch in _CN_UNITS:
            section += (digit if digit is not None else 1) * _CN_UNITS[ch]
            digit = None
        elif ch in ("萬", "億"):
            section = (section + (digit or 0)) * (10 ** 4 if ch == "萬" else 10 ** 8)
            total += section
            section, digit = 0.0, None
        else:
            return None
    return total + section + (digit or 0)


def _first_frame_number_tokens(text: str) -> list[str]:
    tokens: list[str] = []
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", text or ""):
        nxt = text[m.end():m.end() + 1]
        if nxt in ("年", "月", "日"):
            continue  # 日期不計
        raw = m.group(0).replace(",", "")
        value = float(raw)
        if nxt in ("%", "％"):
            tokens.append(f"pct:{value:g}")
        elif nxt in ("萬", "億", "兆"):
            scale = {"萬": 10 ** 4, "億": 10 ** 8, "兆": 10 ** 12}[nxt]
            tokens.append(f"n:{value * scale:g}")
        elif value >= 10 or "." in raw:
            if 1900 <= value <= 2099 and "." not in raw:
                continue  # 年份不計
            tokens.append(f"n:{value:g}")
    for m in re.finditer(
            r"[零一二兩三四五六七八九十百千萬億]+(?:點[零一二三四五六七八九]+[萬億]?)?",
            text or ""):
        raw, nxt = m.group(0), text[m.end():m.end() + 1]
        if nxt in ("年", "月", "日"):
            continue
        if nxt == "成" and len(raw) == 1 and raw in _CN_DIGITS:
            tokens.append(f"pct:{_CN_DIGITS[raw] * 10:g}")
            continue
        if not any(c in raw for c in "十百千萬億點"):
            continue  # 單一小數字（兩則/三天）不計
        value = _cn_number_value(raw)
        if value is not None and value >= 10:
            tokens.append(f"n:{value:g}")
    return tokens


def _panel_texts(panel: Any) -> list[str]:
    texts: list[str] = []
    if isinstance(panel, dict):
        for k, v in panel.items():
            if k in ("num", "index", "id"):
                continue  # 條目編號不是查證數字
            texts.extend(_panel_texts(v))
    elif isinstance(panel, (list, tuple)):
        for v in panel:
            texts.extend(_panel_texts(v))
    elif isinstance(panel, str):
        texts.append(panel)
    return texts


def first_frame_number_reasons(ep: dict[str, Any]) -> list[str]:
    """首幀數字跨層重複 + 部分/整體誤用 VS 的理由清單（空 = 通過）。"""
    beats = ep.get("beats") or []
    if not beats or not isinstance(beats[0], dict):
        return []
    first = beats[0]
    layers = {"標題行": [str(ep.get("title") or "")],
              "面板": _panel_texts(first.get("panel") or {}),
              "字幕": [str(first.get("display") or "")]}
    counts: dict[str, list[str]] = {}
    for layer, texts in layers.items():
        for text in texts:
            for tok in _first_frame_number_tokens(text):
                counts.setdefault(tok, []).append(layer)
    reasons = []
    for tok, where in sorted(counts.items()):
        if len(where) >= 2:
            _v = float(tok.split(":", 1)[1])
            shown = (f"{_v:,.0f}" if _v >= 10000 else f"{_v:g}") + (
                "%" if tok.startswith("pct:") else "")
            reasons.append(
                f"首幀數字 {shown} 出現 {len(where)} 次"
                f"（{'/'.join(where)}）：同一數字首幀只出現一次，"
                "標題行只給個人後果句、數字只進面板單一焦點、"
                "字幕首句只丟問題不重唸數字（2026-12-31 規則）")
    if first.get("visual") == "paradox_split" and any(
            tok.startswith("pct:") for tok in counts):
        reasons.append(
            "首幀部分/整體（百分比/幾成）用 paradox_split VS 雙框畫成對立："
            "改佔比條或時間線，VS 只給真對立兩值（2026-12-31 規則）")
    return reasons


def validate_episode(ep: dict[str, Any], *,
                     production: bool = False,
                     history: list | None = None) -> dict[str, Any]:
    """驗證 episode 只含內容參數；回傳正規化後的 episode（不改版型值）。

    production=True（正式 build 路徑）：display 是實際燒入字幕，
    必須逐字覆蓋 tts 旁白 >= 0.70（Mo 2026-12-25 全程旁白字幕；
    2026-12-29 下午審計：重點句濃縮字幕逐幕覆蓋 0.22-0.55 仍公開，
    擋在燒 TTS/渲染之前）。範例集等非生產驗證不套此閘門。
    """
    if not isinstance(ep, dict):
        raise ValueError("episode 必須是 JSON object")
    _reject_layout_keys(ep)
    for key in ("banner_label", "channel_text", "title", "beats"):
        if not ep.get(key):
            raise ValueError(f"episode 缺必填內容欄位: {key}")
    beats = ep["beats"]
    if not isinstance(beats, list) or not beats:
        raise ValueError("episode.beats 必須是非空 list")
    # 笑話梗閘門（Mo 2026-12-26 單人線 >=2 處；2026-12-30 早上審計接線）：
    # 2026-12-29 中午/晚間 Shorts 旁白明確笑話梗各僅 1 處、紀錄卻寫
    # 2 處，validate_episode 不查笑話是根因。正式集（>=6 beats）須在
    # 至少 2 個不同 beat 的 tts/display 句尾標 [[笑話梗]]；計數後剝除，
    # 標記不進字幕/TTS；panel 帶標記 = 內部術語上畫面，直接擋。
    # 範例集等非生產驗證不套門檻，但標記一律剝除防外露。
    from scripts.narration_rules import JOKE_MARKERS, strip_joke_markers
    gag_marker = JOKE_MARKERS["gag"]
    gag_beats = 0
    gag_texts: list[str] = []
    invalid_gag_beats: list[str] = []
    for b in beats:
        if not isinstance(b, dict):
            continue
        if gag_marker in json.dumps(b.get("panel") or {},
                                    ensure_ascii=False):
            raise ValueError(
                f"beat {b.get('id')} panel 含笑話梗標記：內部製作術語"
                "不得出現在畫面，標記只加在 tts/display 句尾")
        narration = (str(b.get("tts") or "") + str(b.get("display") or ""))
        if gag_marker in narration:
            # 標記充數防線（2026-12-30 下午）：旁白須含貓狗/生活梗詞，
            # 梗只在 panel badge、正經句掛標記不計數。
            clean = strip_joke_markers(str(b.get("tts") or
                                               b.get("display") or ""))
            if any(cue in clean for cue in JOKE_CUES):
                gag_beats += 1
                gag_texts.append(clean)
            else:
                invalid_gag_beats.append(str(b.get("id")))
        for key in ("tts", "display"):
            if isinstance(b.get(key), str):
                b[key] = strip_joke_markers(b[key])
    ep["_gag_texts"] = gag_texts
    if production and len(beats) >= 6 and gag_beats < 2:
        raise ValueError(
            f"笑話梗不足（shorts）：有效標記 {gag_beats} 處、須至少 2 處"
            "不同 beat（Mo 2026-12-26 單人線 >=2，開頭或轉折一處、"
            "結尾收梗一處，扣主題不硬塞）；在笑話梗句尾 tts/display "
            "加 [[笑話梗]] 標記（計數後自動剝除、不進字幕配音），"
            + (f"標記充數 beat {invalid_gag_beats} 旁白無貓狗/生活梗詞"
               "不計數（梗只在 panel 不算旁白梗），改寫旁白笑話句；"
               if invalid_gag_beats else "")
            + "擋在燒 TTS/渲染之前重寫劇本")
    if production and len(beats) >= 6:
        # 開頭不鋪陳閘門（Mo 2026-12-31）：前2 beat 直接情境/衝突、
        # 標題承諾立刻兌現，鋪陳擋在燒 TTS/渲染之前重寫。
        from scripts.narration_rules import check_opening_no_preamble
        _opening_text = "".join(
            str(b.get("tts") or b.get("display") or "")
            for b in beats[:2] if isinstance(b, dict))
        _opening = check_opening_no_preamble(
            _opening_text, ep.get("title", ""), is_shorts=True)
        if not _opening["ok"]:
            raise ValueError("開頭不鋪陳閘門（shorts）：" + _opening["reason"])
        _ff_reasons = first_frame_number_reasons(ep)
        if _ff_reasons:
            raise ValueError("首幀數字閘門（shorts）："
                             + "；".join(_ff_reasons)
                             + "；擋在燒 TTS/渲染之前重寫首幀")
        _share_reasons = visual_share_reasons(beats)
        if _share_reasons:
            raise ValueError("面板分布閘門（shorts）："
                             + "；".join(_share_reasons)
                             + "；擋在燒 TTS/渲染之前重選面板")
        _history = history if history is not None else load_shorts_history()
        _hist_reasons = episode_history_reasons(beats, gag_texts, _history)
        if _hist_reasons:
            raise ValueError("跨集複製擋下（shorts）："
                             + "；".join(_hist_reasons))
    if production:
        # panel 完整性不限 beats 數：短集缺欄位一樣會畫範本舊數字。
        _panel_reasons = panel_completeness_reasons(beats)
        if _panel_reasons:
            raise ValueError("panel 完整性閘門（shorts）："
                             + "；".join(_panel_reasons)
                             + "；擋在燒 TTS/渲染之前補齊")
    seen_ids: set[str] = set()
    for b in beats:
        for key in ("id", "speaker", "framing", "visual", "display"):
            if not b.get(key):
                raise ValueError(f"beat 缺必填欄位 {key}: {b!r}")
        if b["id"] in seen_ids:
            raise ValueError(f"beat id 重複: {b['id']}")
        seen_ids.add(b["id"])
        if b["speaker"] not in SPEAKER_STYLE:
            raise ValueError(f"speaker 必須 cat/dog: {b['speaker']}")
        if b["framing"] not in ("solo", "dual"):
            raise ValueError(f"framing 必須 solo/dual: {b['framing']}")
        if b["visual"] not in VISUAL_TYPES:
            raise ValueError(
                f"visual 只能用原程式七種面板 {VISUAL_TYPES}: {b['visual']}")
        # sfx kind 驗證（2026-12-30 早上審計）：synth_sfx 未知 kind
        # 靜默退 tick，打錯字等於音效被換掉沒人知道；明確擋下。
        if b.get("sfx") not in (None, "impact", "tick", "whoosh",
                                "chime", "warn", "ding"):
            raise ValueError(
                f"beat {b['id']} sfx 未知 kind: {b['sfx']!r}"
                "（只能 impact|tick|whoosh|chime|warn|ding|null）")
        if not b.get("tts") and not b.get("wav"):
            raise ValueError(f"beat {b['id']} 需 tts 或 wav（配音內容）")
        if not b.get("clip") and not b.get("emotion"):
            raise ValueError(f"beat {b['id']} 需 emotion 或 clip（主播內容）")
        if production and b.get("tts"):
            from media.subtitle_gate import (
                MIN_VERBATIM_COVERAGE, verbatim_coverage)
            coverage = verbatim_coverage(
                str(b["display"]).replace("\n", ""), str(b["tts"]))
            if coverage < MIN_VERBATIM_COVERAGE:
                raise ValueError(
                    f"beat {b['id']} display 字幕逐字覆蓋旁白 "
                    f"{coverage:.2f} < {MIN_VERBATIM_COVERAGE}：重點句"
                    "濃縮字幕不得取代全程旁白字幕（Mo 2026-12-25）；"
                    "display 改逐字（數字可寫阿拉伯數字）或拆短 beat")
        b.setdefault("asset", None)
        b.setdefault("sfx", None)
        b.setdefault("panel", {})
    ep.setdefault("asset_dir", str(DEFAULT_ASSET_DIR.relative_to(REPO_ROOT)))
    return ep


def load_episode(path: str | Path, *,
                 production: bool = False) -> dict[str, Any]:
    ep = json.loads(Path(path).read_text(encoding="utf-8"))
    return validate_episode(ep, production=production)


def _resolve_path(p: str | Path) -> Path:
    p = Path(p)
    return p if p.is_absolute() else REPO_ROOT / p


def asset_path(ep: dict[str, Any], beat: dict[str, Any]) -> Path | None:
    a = beat.get("asset")
    if not a:
        return None
    p = Path(a)
    if p.is_absolute() or "/" in a:
        return _resolve_path(p)
    return _resolve_path(ep["asset_dir"]) / a

_FONTS: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}


def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    key = (size, bold)
    if key not in _FONTS:
        _FONTS[key] = ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)
    return _FONTS[key]


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def verify_unique_assets(ep: dict[str, Any]) -> list[str]:
    """Enforce zero duplicate B-roll/photo assets across the entire Shorts."""
    used: list[str] = []
    seen: set[str] = set()
    for b in ep["beats"]:
        p = asset_path(ep, b)
        if p is not None:
            if str(p) in seen:
                raise RuntimeError(f"Duplicate B-roll/photo asset detected: {p}")
            if not p.exists():
                raise FileNotFoundError(f"Missing asset: {p}")
            seen.add(str(p))
            used.append(str(p))
    return used


def resolve_clip_prefer_mci(speaker: str, framing: str, emotion: str,
                            clip: str | None = None) -> Path:
    if clip:
        p = _resolve_path(clip)
        if not p.exists():
            raise FileNotFoundError(f"Host clip missing: {p}")
        return p
    mci_name = MCI_CLIP_MAP.get((speaker, framing, emotion))
    if mci_name:
        p = MCI_CLIP_DIR / mci_name
        if p.exists():
            return p
    return resolve_vtuber_clip(speaker, framing, emotion)


# ---------------------------------------------------------------- audio & SFX
def trim_silence(wav_path: Path, thresh: float = 0.012, pad_ms: int = 22) -> float:
    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        arr = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    if len(arr) == 0:
        return 0.1
    win = max(1, int(sr * 0.01))
    rms = np.sqrt(np.convolve(arr * arr, np.ones(win) / win, mode="same"))
    idx = np.where(rms > thresh)[0]
    if len(idx):
        pad = int(sr * pad_ms / 1000)
        arr = arr[max(0, int(idx[0]) - pad): min(len(arr), int(idx[-1]) + pad)]
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(arr, -1, 1) * 32767).astype(np.int16).tobytes())
    return len(arr) / sr


async def synth_tts(beats: list[dict[str, Any]], tts_dir: Path) -> None:
    if any(not b.get("wav") for b in beats):
        import edge_tts  # noqa: F401  (預錄 wav 全覆蓋時不需要)

    tts_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(2)

    async def one(b: dict[str, Any]) -> None:
        wav = tts_dir / f"{b['id']}.wav"
        if b.get("wav"):  # 預錄配音（內容參數）：轉 48k mono 照原程式規格
            src_wav = _resolve_path(b["wav"])
            if not src_wav.exists():
                raise FileNotFoundError(f"Beat wav missing: {src_wav}")
            run(["ffmpeg", "-y", "-v", "error", "-i", str(src_wav),
                 "-ac", "1", "-ar", str(SR), str(wav)])
            trim_silence(wav)
            return
        if wav.exists():
            return
        mp3 = tts_dir / f"{b['id']}.mp3"
        voice, rate, pitch = VOICES[b["speaker"]]
        async with sem:
            for attempt in range(8):
                try:
                    await __import__('edge_tts').Communicate(b["tts"], voice, rate=rate, pitch=pitch).save(str(mp3))
                    break
                except Exception:
                    await asyncio.sleep(2.0 * (attempt + 1))
            else:
                raise RuntimeError(f"TTS failed: {b['id']}")
        run(["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", str(SR), str(wav)])
        trim_silence(wav)

    await asyncio.gather(*[one(b) for b in beats])


def build_timeline(beats: list[dict[str, Any]], tts_dir: Path) -> list[dict[str, Any]]:
    tl: list[dict[str, Any]] = []
    cur = 0.0
    for b in beats:
        wav = tts_dir / f"{b['id']}.wav"
        with wave.open(str(wav), "rb") as w:
            vd = w.getnframes() / w.getframerate()
        shot = vd + LEAD + PAUSE
        tl.append({**b, "wav": str(wav), "voice_dur": vd, "start": cur, "shot_dur": shot})
        cur += shot
    return tl


def synth_sfx(kind: str) -> np.ndarray:
    """Crisp procedural studio SFX accents."""
    rng = np.random.default_rng(42)
    if kind == "impact":
        dur = 0.35
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        freq = 135.0 * np.exp(-t * 9.0) + 42.0
        phase = 2.0 * np.pi * np.cumsum(freq) / SR
        env = np.exp(-t * 8.5)
        return (np.sin(phase) * env * 0.24).astype(np.float32)
    if kind == "whoosh":
        dur = 0.28
        n = int(SR * dur)
        t = np.arange(n, dtype=np.float32) / SR
        noise = rng.standard_normal(n).astype(np.float32)
        k = 18
        filt = np.convolve(noise, np.ones(k, dtype=np.float32) / k, mode="same")
        env = np.sin(np.pi * t / dur) ** 1.5
        return (filt * env * 0.14).astype(np.float32)
    if kind == "chime":
        dur = 0.42
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        sig = (
            np.sin(2 * np.pi * 659.25 * t) * np.exp(-t * 7.0)
            + 0.7 * np.sin(2 * np.pi * 987.77 * t) * np.exp(-np.maximum(0, t - 0.06) * 7.5) * (t >= 0.06)
        )
        return (sig * 0.11).astype(np.float32)
    if kind == "warn":
        dur = 0.30
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        sig = (np.sin(2 * np.pi * 190.0 * t) + 0.5 * np.sin(2 * np.pi * 285.0 * t)) * np.exp(-t * 9.0)
        return (sig * 0.15).astype(np.float32)
    if kind == "ding":
        dur = 0.50
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        sig = (np.sin(2 * np.pi * 880.0 * t) + 0.5 * np.sin(2 * np.pi * 1318.5 * t)) * np.exp(-t * 5.5)
        return (sig * 0.12).astype(np.float32)
    dur = 0.10
    t = np.arange(int(SR * dur), dtype=np.float32) / SR
    return (np.sin(2 * np.pi * 520.0 * t) * np.exp(-t * 28.0) * 0.10).astype(np.float32)


def master_audio(tl: list[dict[str, Any]], work: Path) -> Path:
    total = sum(b["shot_dur"] for b in tl)
    n = int(round(total * SR))
    voice_buf = np.zeros(n, dtype=np.float32)
    sfx_buf = np.zeros(n, dtype=np.float32)

    for b in tl:
        with wave.open(b["wav"], "rb") as w:
            a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        i0 = int(round((b["start"] + LEAD) * SR))
        i1 = min(n, i0 + len(a))
        voice_buf[i0:i1] += a[: i1 - i0]

        if b.get("sfx"):
            sx = synth_sfx(b["sfx"])
            s0 = int(round(b["start"] * SR))
            s1 = min(n, s0 + len(sx))
            sfx_buf[s0:s1] += sx[: s1 - s0]

    chords = [
        (220.0, 261.63, 329.63),
        (174.61, 220.0, 261.63),
        (130.81, 196.0, 261.63),
        (196.0, 246.94, 293.66),
    ]
    t = np.arange(n, dtype=np.float32) / SR
    pad = np.zeros(n, dtype=np.float32)
    step = 4.0
    for ci in range(int(math.ceil(total / step))):
        m = (t >= ci * step) & (t < (ci + 1) * step)
        pad[m] = sum(np.sin(2 * math.pi * f * t[m]) for f in chords[ci % 4]) / 3.0
    fade = np.minimum(1.0, t / 0.35) * np.minimum(1.0, (total - t) / 0.55)
    env = np.convolve(np.abs(voice_buf), np.ones(int(0.05 * SR)) / int(0.05 * SR), mode="same")
    duck = np.where(env > 0.015, 0.28, 0.80)

    buf = np.clip(voice_buf + sfx_buf + pad * fade * duck * 0.026, -0.98, 0.98)
    raw = work / "master_raw.wav"
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((buf * 32767).astype(np.int16).tobytes())

    meas = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(raw), "-af", "loudnorm=I=-14.0:TP=-1.5:LRA=9.0:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    st = json.loads(meas.stderr[meas.stderr.rfind("{"): meas.stderr.rfind("}") + 1])
    af = (
        f"loudnorm=I=-14.0:TP=-1.5:LRA=9.0:measured_I={st['input_i']}:measured_LRA={st['input_lra']}:"
        f"measured_TP={st['input_tp']}:measured_thresh={st['input_thresh']}:offset={st['target_offset']}:linear=true"
    )
    out = work / "master_norm.wav"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-af", af, "-ar", str(SR), "-ac", "2", str(out)])
    return out


# ---------------------------------------------------------------- drawing helpers
def text_shadow(d: ImageDraw.ImageDraw, xy, s, f, fill, anchor=None, shadow=(0, 0, 0, 195)) -> None:
    x, y = xy
    d.text((x + 3, y + 3), s, font=f, fill=shadow, anchor=anchor)
    d.text((x, y), s, font=f, fill=fill, anchor=anchor)


def fit_font(s: str, size: int, max_w: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    f = font(size, bold)
    while f.getlength(s) > max_w and size > 20:
        size -= 2
        f = font(size, bold)
    return f


def wrap(s: str, f: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    tokens = re.findall(r"[+-]?\$?\d[\d,.]*%?|SIMD-\d+|[A-Za-z]+|.", s)
    lines: list[str] = []
    cur = ""
    for tk in tokens:
        if f.getlength(cur + tk) > max_w and cur:
            if tk in "，。！？、：；」』）%":
                cur += tk
                lines.append(cur)
                cur = ""
                continue
            lines.append(cur)
            cur = tk.lstrip()
        else:
            cur += tk
    if cur:
        lines.append(cur)
    return lines


def rounded_panel(base: Image.Image, box, radius, fill, outline=None, width=2) -> None:
    ov = Image.new("RGBA", base.size, (0, 0, 0, 0))
    ImageDraw.Draw(ov).rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)
    base.alpha_composite(ov)


_BG: Image.Image | None = None
_IMG_CACHE: dict[str, Image.Image] = {}


def studio_bg() -> Image.Image:
    global _BG
    if _BG is None:
        im = Image.new("RGB", (W, H), (8, 12, 24))
        d = ImageDraw.Draw(im)
        for x in range(0, W, 72):
            d.line([(x, 0), (x, H)], fill=(19, 28, 52), width=1)
        for y in range(0, H, 72):
            d.line([(0, y), (W, y)], fill=(19, 28, 52), width=1)
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gd.ellipse([-180, -120, 520, 520], fill=(*SOL_PURPLE, 36))
        gd.ellipse([580, 120, 1260, 760], fill=(*SOL_MINT, 24))
        glow = glow.filter(ImageFilter.GaussianBlur(90))
        im_rgba = im.convert("RGBA")
        im_rgba.alpha_composite(glow)
        _BG = im_rgba.convert("RGB")
    return _BG.copy()


def load_image(path: str | Path) -> Image.Image:
    key = str(path)
    if key not in _IMG_CACHE:
        _IMG_CACHE[key] = Image.open(path).convert("RGB")
    return _IMG_CACHE[key]


def paste_kenburns_card(
    canvas: Image.Image,
    img_path: str | Path,
    box: tuple[int, int, int, int],
    t: float,
    dur: float,
    zoom_from: float = 1.0,
    zoom_to: float = 1.08,
    darken: float = 0.50,
    outline: tuple[int, int, int, int] = (*SOL_MINT, 210),
    radius: int = 24,
) -> None:
    x1, y1, x2, y2 = box
    bw, bh = x2 - x1, y2 - y1
    src = load_image(img_path)
    sw, sh = src.size
    prog = min(1.0, max(0.0, t / max(0.1, dur)))
    z = zoom_from + (zoom_to - zoom_from) * prog
    scale = max(bw / sw, bh / sh) * z
    nw, nh = int(sw * scale), int(sh * scale)
    resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
    cx = (nw - bw) // 2 + int((prog - 0.5) * 18)
    cy = (nh - bh) // 2
    cx = max(0, min(nw - bw, cx))
    cy = max(0, min(nh - bh, cy))
    crop = resized.crop((cx, cy, cx + bw, cy + bh))
    crop = ImageEnhance.Brightness(crop).enhance(darken)
    mask = Image.new("L", (bw, bh), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, bw - 1, bh - 1], radius=radius, fill=255)
    canvas.paste(crop, (x1, y1), mask)
    ImageDraw.Draw(canvas).rounded_rectangle([x1, y1, x2, y2], radius=radius, outline=outline, width=3)


def _probe_fps(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=r_frame_rate", "-of", "json", str(path)],
        text=True)
    rate = json.loads(out)["streams"][0]["r_frame_rate"]
    num, _, den = rate.partition("/")
    return float(num) / float(den or 1)


def decode_clip(path: Path) -> list[np.ndarray]:
    """主播片段逐幀以 30fps 取樣（原程式 ping-pong index 每幀前進）。

    來源 <30fps（如 20fps 取幀）禁止重複幀湊 30：一律 MCI 動態插幀到
    真 30fps（原片 MCI clips 做法）；來源 >=30fps 照原程式逐幀解碼，
    超過 30 以 fps filter 降採樣。畫面一律 scale 到原程式 1920x1080
    座標系，stage 幾何不變。
    """
    src_fps = _probe_fps(path)
    if src_fps < FPS - 0.5:
        vf = (f"minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:"
              f"me_mode=bidir:vsbmc=1,scale=1920:1080")
    elif src_fps > FPS + 0.5:
        vf = f"fps={FPS},scale=1920:1080"
    else:
        vf = "scale=1920:1080"
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vf", vf,
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=True,
    ).stdout
    fb = 1920 * 1080 * 3
    return [np.frombuffer(raw[i:i + fb], dtype=np.uint8).reshape(1080, 1920, 3) for i in range(0, len(raw) - fb + 1, fb)]


def pingpong_index(i: int, n: int) -> int:
    if n <= 1:
        return 0
    p = i % (2 * n - 2)
    return p if p < n else 2 * n - 2 - p


# ---------------------------------------------------------------- static overlays
def top_banner(label: str, channel_text: str, title: str) -> Image.Image:
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for y in range(270):
        d.line([(0, y), (W, y)], fill=(6, 9, 20, int(220 * (1 - y / 270) ** 1.25)))
    for x in range(W):
        r = int(SOL_PURPLE[0] + (SOL_MINT[0] - SOL_PURPLE[0]) * (x / W))
        g = int(SOL_PURPLE[1] + (SOL_MINT[1] - SOL_PURPLE[1]) * (x / W))
        b = int(SOL_PURPLE[2] + (SOL_MINT[2] - SOL_PURPLE[2]) * (x / W))
        d.line([(x, 0), (x, 10)], fill=(r, g, b, 255))

    f = font(38)
    lw = int(f.getlength(label))
    d.rounded_rectangle([48, 52, 48 + lw + 48, 118], radius=16, fill=(*SOL_PURPLE, 240), outline=(*SOL_MINT, 255), width=2)
    d.text((72, 60), label, font=f, fill=(255, 255, 255, 255))
    d.text((48 + lw + 70, 64), channel_text, font=font(34), fill=(220, 228, 248, 255))
    ft = fit_font(title, 54, 980)
    text_shadow(d, (48, 142), title, ft, (*SOL_MINT, 255))
    return ov


def subtitle_overlay(speaker: str, text: str) -> Image.Image:
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    st = SPEAKER_STYLE[speaker]
    fp = font(38)
    pill_w = int(fp.getlength(st["label"])) + 44
    pill_h = 60
    fs = font(48)
    max_text_w = SAFE_RIGHT - 44 - 30 - pill_w - 22 - 30
    lines = text.split("\n") if "\n" in text else wrap(text, fs, max_text_w)
    while (len(lines) > 2 or max(fs.getlength(ln) for ln in lines) > max_text_w) and fs.size > 32:
        fs = font(fs.size - 2)
        if "\n" not in text:
            lines = wrap(text, fs, max_text_w)
    lh = fs.size + 14
    text_w = max(fs.getlength(ln) for ln in lines)
    box_w = 30 + pill_w + 22 + int(text_w) + 30
    box_h = max(pill_h + 32, lh * len(lines) + 28)
    x1 = SUB_CENTER_X - box_w // 2
    x1 = max(36, min(x1, SAFE_RIGHT - box_w))
    y2 = SAFE_BOTTOM - 6
    y1 = y2 - box_h
    d.rounded_rectangle([x1, y1, x1 + box_w, y2], radius=24, fill=(8, 12, 24, 238), outline=st["border"][:3] + (210,), width=3)
    px = x1 + 30
    py = y1 + (box_h - pill_h) // 2
    d.rounded_rectangle([px, py, px + pill_w, py + pill_h], radius=14, fill=st["bg"], outline=st["border"], width=2)
    d.text((px + pill_w / 2, py + pill_h / 2 - 2), st["label"], font=fp, fill=st["fg"], anchor="mm")
    tx = px + pill_w + 22
    ty = y1 + (box_h - lh * len(lines)) // 2
    for ln in lines:
        d.text((tx + 2, ty + 2), ln, font=fs, fill=(0, 0, 0, 190))
        d.text((tx, ty), ln, font=fs, fill=(255, 255, 255, 255))
        ty += lh
    return ov


# ---------------------------------------------------------------- 30fps visual panels (y=245..835)
def draw_hook_crash(img: Image.Image, t: float, dur: float,
                    spec: dict[str, Any], asset: Path | None) -> None:
    paste_kenburns_card(
        img, asset, (48, 248, 1032, 825), t, dur,
        zoom_from=1.02, zoom_to=1.10, darken=0.42, outline=(*WARN_RED, 220),
    )
    p = ease_out_quart(min(1.0, t / 0.85))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([76, 276, 510, 340], radius=14, fill=(195, 42, 62, 235), outline=(255, 190, 190, 255), width=2)
    d.text((293, 308), spec.get("badge_text", "極度恐慌指數：11 – 13"), font=font(34), fill=(255, 255, 255, 255), anchor="mm")

    price_from = float(spec.get("price_from", 295.40))
    price_to = float(spec.get("price_to", 60.0))
    cur_price = price_from - (price_from - price_to) * p
    drop_pct = int(round(float(spec.get("drop_pct", 80)) * p))
    from_dec = int(spec.get("price_from_decimals", 2))
    price_str = f"${price_from:.{from_dec}f} → $" + f"{cur_price:.0f}"
    text_shadow(d, (540, 465), price_str, font(92), (255, 255, 255, 255), anchor="mm")
    drop_prefix = spec.get("drop_label_prefix", "暴跌 -")
    text_shadow(d, (540, 590), f"{drop_prefix}{drop_pct}%", font(118), (*WARN_RED, 255), anchor="mm")

    bx1, bx2, by = 110, 970, 710
    d.rounded_rectangle([bx1, by, bx2, by + 26], radius=13, fill=(32, 40, 68, 230))
    fill_w = max(24, int((bx2 - bx1) * (1.0 - float(spec.get("drop_pct", 80)) / 100.0 * p)))
    d.rounded_rectangle([bx1, by, bx1 + fill_w, by + 26], radius=13, fill=(*WARN_RED, 245))
    d.text((540, 772), spec.get("footer_text", "SOLANA 歷史高點回撤實況（2026）"), font=font(32), fill=(225, 232, 248, 235), anchor="mm")


def draw_doubt_card(img: Image.Image, t: float,
                    spec: dict[str, Any]) -> None:
    rounded_panel(img, [48, 252, 1032, 825], 26, (16, 22, 44, 242), (*WARN_RED, 200), 3)
    d = ImageDraw.Draw(img)
    text_shadow(d, (540, 316), spec.get("heading", "社群最常罵 Solana 的三件事"), font(48), (*GOLD, 255), anchor="mm")
    _item_colors = [WARN_RED, (255, 165, 92), (255, 120, 180)]
    _default_items = [
        {"tag": "2022 FTX 崩盤", "desc": "$260 → $8（-97%）差點歸零"},
        {"tag": "停機黑歷史", "desc": "早年多次中斷被封「停機鏈」"},
        {"tag": "迷因幣賭場", "desc": "Pump.fun 98% 新幣最終歸零"},
    ]
    items = [(it["tag"], it["desc"], _item_colors[i % len(_item_colors)])
             for i, it in enumerate(spec.get("items") or _default_items)]
    for i, (tag, desc, col) in enumerate(items):
        p = ease_out_quart(max(0.0, min(1.0, (t - i * 0.35) / 0.65)))
        if p <= 0.01:
            continue
        dx = int((1.0 - p) * 60)
        y = 382 + i * 140
        ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        a = int(255 * p)
        od.rounded_rectangle([84 + dx, y, 996 + dx, y + 116], radius=20, fill=(26, 34, 62, int(235 * p)), outline=(*col, int(220 * p)), width=3)
        od.rounded_rectangle([108 + dx, y + 26, 360 + dx, y + 90], radius=12, fill=(*col, int(230 * p)))
        od.text((234 + dx, y + 58), tag, font=font(34), fill=(18, 16, 24, a), anchor="mm")
        od.text((386 + dx, y + 58), desc, font=fit_font(desc, 38, 580), fill=(255, 255, 255, a), anchor="lm")
        img.alpha_composite(ov)


def draw_paradox_split(img: Image.Image, t: float,
                       spec: dict[str, Any]) -> None:
    p = ease_out_quart(min(1.0, t / 0.8))
    rounded_panel(img, [48, 258, 522, 820], 24, (44, 18, 30, 238), (*WARN_RED, 220), 3)
    rounded_panel(img, [558, 258, 1032, 820], 24, (14, 42, 42, 238), (*SOL_MINT, 220), 3)
    d = ImageDraw.Draw(img)
    left = spec.get("left") or {}
    text_shadow(d, (285, 345), left.get("heading", "散戶社群"), font(52), (*WARN_RED, 255), anchor="mm")
    text_shadow(d, (285, 470), left.get("main", "恐慌砍倉"), font(66), (255, 255, 255, 255), anchor="mm")
    d.text((285, 585), left.get("quote", "「這條鏈又完蛋了」"), font=font(36), fill=(255, 195, 200, 240), anchor="mm")
    d.text((285, 680), left.get("metric_text", "極度恐慌 11"), font=font(42), fill=(*WARN_RED, 255), anchor="mm")

    right = spec.get("right") or {}
    text_shadow(d, (795, 345), right.get("heading", "華爾街資金"), font(52), (*SOL_MINT, 255), anchor="mm")
    text_shadow(d, (795, 470), right.get("main", "逆勢買進"), font(66), (255, 255, 255, 255), anchor="mm")
    d.text((795, 585), right.get("quote", "「現貨 ETF 持續吸金」"), font=font(36), fill=(195, 255, 230, 240), anchor="mm")
    etf_str = (right.get("countup_prefix", "+$")
               + f"{float(right.get('countup_value', 6.24)) * p:.{int(right.get('countup_decimals', 2))}f}"
               + right.get("countup_suffix", " 億"))
    d.text((795, 680), etf_str, font=font(50), fill=(*SOL_MINT, 255), anchor="mm")

    r = int(56 * (0.85 + 0.15 * p))
    d.ellipse([540 - r, 535 - r, 540 + r, 535 + r], fill=(*SOL_PURPLE, 250), outline=(255, 255, 255, 255), width=4)
    d.text((540, 535), "VS", font=font(46), fill=(255, 255, 255, 255), anchor="mm")


def draw_etf_bars(img: Image.Image, t: float,
                  spec: dict[str, Any]) -> None:
    rounded_panel(img, [48, 250, 1032, 825], 26, (14, 22, 44, 244), (*SOL_MINT, 220), 3)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([82, 276, 560, 334], radius=12, fill=(*SOL_PURPLE, 235))
    d.text((321, 305), spec.get("badge_text", "美國現貨 SOL ETF 真實數據"), font=font(32), fill=(255, 255, 255, 255), anchor="mm")

    k1 = ease_out_quart(min(1.0, t / 1.4))
    k2 = ease_out_quart(max(0.0, min(1.0, (t - 0.5) / 1.5)))

    bars = spec.get("bars") or [
        {"label": "2026 熊市全年淨流入", "value": 6.24, "decimals": 2,
         "prefix": "+$", "suffix": " 億", "bar_fraction": 0.68},
        {"label": "上線至今累計淨流入（2025/10 起）", "value": 13.9,
         "decimals": 1, "prefix": "$", "suffix": " 億", "bar_fraction": 0.96},
    ]
    bar1 = bars[0]
    rounded_panel(img, [82, 360, 998, 568], 20, (20, 34, 62, 240), (*SOL_MINT, 200), 2)
    d = ImageDraw.Draw(img)
    d.text((112, 382), bar1["label"], font=font(36), fill=(195, 248, 228, 255))
    d.text((112, 432), bar1.get("prefix", "+$") + f"{float(bar1['value']) * k1:.{int(bar1.get('decimals', 2))}f}" + bar1.get("suffix", " 億"), font=font(72), fill=(*SOL_MINT, 255))
    bw1 = max(16, int(840 * float(bar1.get("bar_fraction", 0.68)) * k1))
    d.rounded_rectangle([112, 536, 952, 550], radius=7, fill=(40, 54, 86, 255))
    d.rounded_rectangle([112, 536, 112 + bw1, 550], radius=7, fill=(*SOL_MINT, 255))

    bar2 = bars[1] if len(bars) > 1 else bar1
    rounded_panel(img, [82, 592, 998, 798], 20, (20, 34, 62, 240), (*SOL_CYAN, 200), 2)
    d = ImageDraw.Draw(img)
    d.text((112, 614), bar2["label"], font=font(36), fill=(195, 232, 255, 255))
    d.text((112, 664), bar2.get("prefix", "$") + f"{float(bar2['value']) * k2:.{int(bar2.get('decimals', 1))}f}" + bar2.get("suffix", " 億"), font=font(72), fill=(*SOL_CYAN, 255))
    bw2 = max(16, int(840 * float(bar2.get("bar_fraction", 0.96)) * k2))
    d.rounded_rectangle([112, 768, 952, 782], radius=7, fill=(40, 54, 86, 255))
    d.rounded_rectangle([112, 768, 112 + bw2, 782], radius=7, fill=(*SOL_CYAN, 255))


def draw_alpenglow_speed(img: Image.Image, tg: float, group_dur: float,
                         spec: dict[str, Any], asset: Path | None) -> None:
    paste_kenburns_card(
        img, asset, (48, 248, 1032, 825), tg, group_dur,
        zoom_from=1.0, zoom_to=1.09, darken=0.38, outline=(*SOL_CYAN, 225),
    )
    p = ease_out_quart(min(1.0, tg / 1.5))
    p2 = ease_out_cubic(max(0.0, min(1.0, (tg - 1.2) / 1.4)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([82, 276, 610, 336], radius=14, fill=(*SOL_PURPLE, 240), outline=(*SOL_CYAN, 255), width=2)
    d.text((346, 306), spec.get("badge_text", "Firedancer ＋ Alpenglow 升級"), font=font(34), fill=(255, 255, 255, 255), anchor="mm")

    rounded_panel(img, [82, 366, 998, 550], 20, (16, 22, 46, 225), (*GOLD, 190), 2)
    d = ImageDraw.Draw(img)
    top = spec.get("top") or {}
    d.text((112, 386), top.get("label", "人類眨一次眼睛"), font=font(38), fill=(255, 232, 175, 255))
    d.text((966, 386), top.get("value_text", "300 ms"), font=font(54), fill=(*GOLD, 255), anchor="rt")
    d.rounded_rectangle([112, 480, 966, 514], radius=14, fill=(44, 52, 80, 235))
    d.rounded_rectangle([112, 480, 112 + max(20, int(854 * float(top.get("bar_fraction", 0.90)) * p)), 514], radius=14, fill=(*GOLD, 245))

    rounded_panel(img, [82, 576, 998, 796], 20, (12, 32, 48, 235), (*SOL_MINT, 230), 3)
    d = ImageDraw.Draw(img)
    bottom = spec.get("bottom") or {}
    d.text((112, 598), bottom.get("label", "Solana Alpenglow 終局性"), font=font(38), fill=(195, 255, 230, 255))
    _from = float(bottom.get("from_value", 12800))
    _to = float(bottom.get("to_value", 150))
    val_ms = int(round(_from - (_from - _to) * p)) if p < 0.95 else int(_to)
    d.text((966, 592), f"{val_ms} {bottom.get('unit', 'ms')}", font=font(66), fill=(*SOL_MINT, 255), anchor="rt")
    d.rounded_rectangle([112, 690, 966, 724], radius=14, fill=(44, 52, 80, 235))
    d.rounded_rectangle([112, 690, 112 + max(20, int(854 * float(bottom.get("bar_fraction", 0.45)) * p)), 724], radius=14, fill=(*SOL_MINT, 255))
    if p2 > 0.05:
        d.text((540, 760), spec.get("footnote", "比眨眼快 2 倍！（12.8 秒 → 150 毫秒）"), font=font(36), fill=(255, 255, 255, int(255 * p2)), anchor="mm")


def draw_risks_panel(img: Image.Image, tg: float, group_dur: float,
                     spec: dict[str, Any], asset: Path | None) -> None:
    paste_kenburns_card(
        img, asset, (48, 248, 1032, 825), tg, group_dur,
        zoom_from=1.0, zoom_to=1.08, darken=0.30, outline=(*WARN_RED, 225),
    )
    d = ImageDraw.Draw(img)
    text_shadow(d, (540, 302), spec.get("heading", "進場前必看！Solana 四大硬傷"), font(46), (*WARN_RED, 255), anchor="mm")
    _risk_colors = [WARN_RED, (255, 165, 92), GOLD, (255, 120, 190)]
    _default_risks = [
        {"num": "01", "title": "驗證者縮減至 659 家", "sub": "節點硬體與投票成本高"},
        {"num": "02", "title": "SIMD-0228 闖關失敗", "sub": "通膨降溫爭議仍未解決"},
        {"num": "03", "title": "迷因幣賭場依賴", "sub": "熱潮退去恐衝擊鏈上收入"},
        {"num": "04", "title": "熊市波動極大", "sub": "$60 仍可能面臨再腰斬"},
    ]
    risks = [(it.get("num", f"{i + 1:02d}"), it["title"], it["sub"],
              _risk_colors[i % len(_risk_colors)])
             for i, it in enumerate(spec.get("items") or _default_risks)]
    for i, (num, title, sub, col) in enumerate(risks):
        p = ease_out_quart(max(0.0, min(1.0, (tg - i * 0.75) / 0.65)))
        if p <= 0.01:
            continue
        row, cidx = divmod(i, 2)
        x1 = 76 + cidx * 474
        y1 = 356 + row * 224
        x2, y2 = x1 + 454, y1 + 204
        ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        a = int(255 * p)
        od.rounded_rectangle([x1, y1, x2, y2], radius=20, fill=(14, 18, 36, int(235 * p)), outline=(*col, int(230 * p)), width=3)
        od.rounded_rectangle([x1 + 18, y1 + 18, x1 + 88, y1 + 66], radius=10, fill=(*col, int(235 * p)))
        od.text((x1 + 53, y1 + 42), num, font=font(30), fill=(18, 16, 24, a), anchor="mm")
        od.text((x1 + 18, y1 + 84), title, font=fit_font(title, 36, 418), fill=(255, 255, 255, a))
        od.text((x1 + 18, y1 + 142), sub, font=font(28, False), fill=(210, 218, 240, a))
        img.alpha_composite(ov)


def draw_cta_ep02(img: Image.Image, t: float, dur: float,
                  spec: dict[str, Any], asset: Path | None) -> None:
    p = ease_out_quart(min(1.0, t / 0.65))
    rounded_panel(img, [48, 248, 1032, 825], 26, (14, 20, 42, 244), (*SOL_MINT, 235), 3)
    paste_kenburns_card(
        img, asset, (180, 272, 900, 676), t, dur,
        zoom_from=1.0, zoom_to=1.04, darken=1.0, outline=(*SOL_PURPLE, 245), radius=20,
    )
    d = ImageDraw.Draw(img)
    bob = int(7 * math.sin(t * 2 * math.pi * 1.1))
    a = int(255 * p)
    d.rounded_rectangle([120, 700 + bob, 960, 796 + bob], radius=22, fill=(*SOL_MINT, int(245 * p)), outline=(255, 255, 255, a), width=3)
    cta_txt = spec.get("cta_text", "▼ 點下方「相關影片」看完整 35 分鐘 EP02")
    d.text((540, 748 + bob), cta_txt, font=fit_font(cta_txt, 40, 800), fill=(12, 18, 28, a), anchor="mm")


# ---------------------------------------------------------------- stage placement
def stage_geometry(b: dict[str, Any]) -> tuple[str, tuple[int, int, int, int]]:
    if b["framing"] == "dual":
        return "dual", (28, 846, 1024, 558)
    return "solo", (255, 846, 570, 560)


def compose_stage(canvas: Image.Image, frame: np.ndarray, b: dict[str, Any]) -> None:
    mode, (x, y, w, h) = stage_geometry(b)
    fr = apply_focus_np(frame, b["speaker"], b["framing"])
    im = Image.fromarray(fr)
    if mode == "solo":
        cw = min(1920, int(1080 * w / h))
        x0 = 420 + (1080 - cw) // 2 if cw <= 1080 else (1920 - cw) // 2
        im = im.crop((x0, 0, x0 + cw, 1080))
    im = im.resize((w, h), Image.Resampling.LANCZOS)
    accent = CAT if b["speaker"] == "cat" else DOG
    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([x + 8, y + 12, x + w + 8, y + h + 12], radius=26, fill=(0, 0, 0, 175))
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(14)))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=24, fill=255)
    canvas.paste(im, (x, y), mask)
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=24, outline=(*accent, 255), width=6)
    if b["framing"] == "dual":
        st = SPEAKER_STYLE[b["speaker"]]
        f = font(32)
        tw = int(f.getlength(st["label"])) + 34
        tx = x + 22 if b["speaker"] == "cat" else x + w - 22 - tw
        d.rounded_rectangle([tx, y + 18, tx + tw, y + 66], radius=12, fill=st["bg"], outline=st["border"], width=2)
        d.text((tx + tw / 2, y + 41), st["label"], font=f, fill=st["fg"], anchor="mm")


def measure_lufs(path: Path) -> float:
    eb = subprocess.run(["ffmpeg", "-v", "info", "-i", str(path), "-af", "ebur128", "-vn", "-f", "null", "-"], capture_output=True, text=True)
    for ln in reversed(eb.stderr.splitlines()):
        if "I:" in ln and "LUFS" in ln:
            return float(ln.split("I:")[1].split("LUFS")[0])
    raise RuntimeError("LUFS not measured")


def render(ep: dict[str, Any], tl: list[dict[str, Any]], audio: Path,
           out: Path, work: Path) -> list[str]:
    clips: dict[str, list[np.ndarray]] = {}
    used_clips: list[str] = []
    banner = top_banner(ep["banner_label"], ep["channel_text"], ep["title"])
    silent = work / "video_only.mp4"
    enc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-c:v", "libx264", "-profile:v", "high", "-preset", "medium",
            "-crf", "18", "-pix_fmt", "yuv420p", str(silent),
        ],
        stdin=subprocess.PIPE,
    )
    assert enc.stdin is not None
    fi_global = 0
    for b in tl:
        clip_path = resolve_clip_prefer_mci(b["speaker"], b["framing"],
                                            b.get("emotion", ""), b.get("clip"))
        if clip_path.name not in clips:
            clips[clip_path.name] = decode_clip(clip_path)
            try:
                used_clips.append(str(clip_path.relative_to(REPO_ROOT)))
            except ValueError:
                used_clips.append(str(clip_path))
        frames = clips[clip_path.name]
        n = max(1, int(round((b["start"] + b["shot_dur"]) * FPS)) - fi_global)
        sub = subtitle_overlay(b["speaker"], b["display"])
        v = b["visual"]
        spec = b.get("panel") or {}
        asset = asset_path(ep, b)
        if asset is None and v in ("alpenglow_speed", "risks_panel"):
            for prev in reversed(tl[: tl.index(b)]):
                if prev["visual"] != v:
                    break
                asset = asset_path(ep, prev)
                if asset is not None:
                    break
        g_start = b["group_start"]
        g_dur = b["group_dur"]
        for i in range(n):
            t = i / FPS
            tg = (fi_global + i) / FPS - g_start
            canvas = studio_bg().convert("RGBA")
            compose_stage(canvas, frames[pingpong_index(i, len(frames))], b)
            if v == "hook_crash":
                draw_hook_crash(canvas, t, b["shot_dur"], spec, asset)
            elif v == "doubt_card":
                draw_doubt_card(canvas, t, spec)
            elif v == "paradox_split":
                draw_paradox_split(canvas, t, spec)
            elif v == "etf_bars":
                draw_etf_bars(canvas, t, spec)
            elif v == "alpenglow_speed":
                draw_alpenglow_speed(canvas, tg, g_dur, spec, asset)
            elif v == "risks_panel":
                draw_risks_panel(canvas, tg, g_dur, spec, asset)
            elif v == "cta_ep02":
                draw_cta_ep02(canvas, t, b["shot_dur"], spec, asset)
            canvas.alpha_composite(banner)
            canvas.alpha_composite(sub)
            enc.stdin.write(canvas.convert("RGB").tobytes())
        fi_global += n
    enc.stdin.close()
    if enc.wait() != 0:
        raise RuntimeError("video encode failed")

    audio_fixed = work / "master_gain.wav"
    cur = measure_lufs(audio)
    run([
        "ffmpeg", "-y", "-v", "error", "-i", str(audio),
        "-af", f"volume={-14.0 - cur:.2f}dB,alimiter=limit=0.84:level=disabled",
        "-ar", str(SR), str(audio_fixed),
    ])
    run([
        "ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(audio_fixed),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
        "-movflags", "+faststart", "-shortest", str(out),
    ])
    return used_clips


def qa(out: Path, sheet: Path | None, frames_dir: Path | None, unique_assets: list[str], used_clips: list[str]) -> dict[str, Any]:
    pr = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name,profile,pix_fmt,width,height,r_frame_rate,sample_rate,channels", "-of", "json", str(out)],
        text=True,
    ))
    vs = next(s for s in pr["streams"] if s["codec_type"] == "video")
    aus = next(s for s in pr["streams"] if s["codec_type"] == "audio")
    dur = float(pr["format"]["duration"])
    bd = subprocess.run(["ffmpeg", "-v", "info", "-i", str(out), "-vf", "blackdetect=d=0.05:pix_th=0.10", "-an", "-f", "null", "-"], capture_output=True, text=True)
    blacks = [ln for ln in bd.stderr.splitlines() if "black_start" in ln]
    lufs = measure_lufs(out)

    if frames_dir:
        frames_dir.mkdir(parents=True, exist_ok=True)
        for k in range(9):
            ts = dur * (k + 0.5) / 9
            run(["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(out), "-frames:v", "1", str(frames_dir / f"kf_{k+1:02d}_{ts:.1f}s.png")])

    if sheet:
        sheet.parent.mkdir(parents=True, exist_ok=True)
        tw, th = 360, 640
        cs = Image.new("RGB", (tw * 3, th * 3), (8, 12, 24))
        for k in range(9):
            ts = dur * (k + 0.5) / 9
            tmp = out.parent / f"_scs_{k}.png"
            run(["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(out), "-frames:v", "1", "-vf", f"scale={tw}:{th}", str(tmp)])
            im = Image.open(tmp).convert("RGB")
            ImageDraw.Draw(im).text((10, 8), f"#{k+1} {ts:.1f}s", font=font(24), fill=(255, 255, 0))
            cs.paste(im, ((k % 3) * tw, (k // 3) * th))
            tmp.unlink(missing_ok=True)
        cs.save(sheet, quality=92)

    head = out.read_bytes()[:8192]
    gate: dict[str, Any] = {}
    try:
        from media.shorts_fps_gate import check_shorts_fps
        gate = check_shorts_fps(out)
    except Exception as exc:  # gate 缺席不得掩蓋原 QA，但要明說
        gate = {"ok": False, "error": f"shorts_fps_gate unavailable: {exc}"}
    return {
        "path": str(out),
        "duration_sec": round(dur, 2),
        "width": vs["width"],
        "height": vs["height"],
        "fps": vs["r_frame_rate"],
        "video_codec": f"{vs.get('codec_name')} {vs.get('profile')} {vs.get('pix_fmt')}",
        "audio_codec": f"{aus.get('codec_name')} {aus.get('sample_rate')}Hz {aus.get('channels')}ch",
        "black_segments": len(blacks),
        "lufs": round(lufs, 2),
        "faststart": b"moov" in head,
        # 獨立時事 Shorts 實產 55-80 秒；舊 30-45 是引流型上限，
        # 套在這支 builder 上永遠 false、無人讀，等於假判定
        # （2027-01-02 下午審計）。區間對齊獨立型真實產出。
        "duration_ok": 40.0 <= dur <= 90.0,
        "duration_target_sec": [40.0, 90.0],
        "lufs_ok": -14.5 <= lufs <= -13.5,
        "duplicate_assets": 0,
        "template_source": TEMPLATE_SOURCE,
        "fps_ok": gate.get("fps") == FPS,
        "static_frame_ratio": gate.get("static_frame_ratio"),
        "static_frame_ratio_max": CONTINUOUS_ANIMATION["static_frame_ratio_max"],
        "fps_gate_ok": bool(gate.get("ok")),
        "fps_gate": gate,
        "unique_assets": unique_assets,
        "unique_sol_assets": unique_assets,
        "vtuber_clips_used": used_clips,
    }



def validate_broll_declaration(payload):
    """Hub §30-107/§31：builder 引用 B-roll skill，episode 帶
    broll_evidence{cuts,line} 或 broll_cuts 時即時複驗，壞切當場擋。
    無宣告回傳 None（預製片不回溯；新製作必附，quality_gate 兜底）。"""
    if not isinstance(payload, dict):
        return None
    ev = payload.get("broll_evidence") or {}
    cuts = ev.get("cuts") if isinstance(ev, dict) else None
    cuts = cuts or payload.get("broll_cuts")
    if not cuts:
        return None
    line = (ev.get("line") if isinstance(ev, dict) else "") or payload.get("broll_line", "")
    from scripts.broll_skill import declare_broll
    result = declare_broll({}, cuts, line)
    if payload.get("layout_evidence"):
        from scripts.layout_occlusion_gate import declare_layout
        declare_layout(payload["layout_evidence"])
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode", required=True,
                    help="episode JSON（只含內容參數，見 EPISODE_SCHEMA）")
    ap.add_argument("--out", default=None)
    ap.add_argument("--contact-sheet", default=None)
    ap.add_argument("--frames-dir", default=None)
    ap.add_argument("--work", default=None)
    ap.add_argument("--validate-episode-only", action="store_true")
    args = ap.parse_args()

    ep = load_episode(args.episode, production=True)
    _broll_evidence = validate_broll_declaration(ep)  # Hub §31
    if args.validate_episode_only:
        print(json.dumps({"episode_ok": True, "template_source": TEMPLATE_SOURCE,
                          "fps": FPS, "beats": len(ep["beats"]),
                          "visuals": [b["visual"] for b in ep["beats"]]},
                         ensure_ascii=False, indent=2))
        return
    if not args.out:
        ap.error("--out is required unless --validate-episode-only")
    # 生產載體新鮮度（2026-12-29 下午審計）：舊集分支落後 main
    # 245 commit、沒有最新閘門仍產出公開 Shorts。燒 TTS 前先擋。
    from media.production_freshness import head_freshness_reasons
    _fresh_reasons, _fresh_checked = head_freshness_reasons()
    if _fresh_reasons:
        raise SystemExit("[Freshness Gate] " + "；".join(_fresh_reasons))
    print(f"[Freshness Gate] checked={_fresh_checked} behind_ok=True")
    unique_assets = verify_unique_assets(ep)
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(args.work) if args.work else out.parent / "work"
    work.mkdir(parents=True, exist_ok=True)

    asyncio.run(synth_tts(ep["beats"], work / "tts"))
    tl = build_timeline(ep["beats"], work / "tts")

    i = 0
    while i < len(tl):
        j = i
        while j + 1 < len(tl) and tl[j + 1]["visual"] == tl[i]["visual"]:
            j += 1
        g_start = tl[i]["start"]
        g_dur = sum(tl[k]["shot_dur"] for k in range(i, j + 1))
        for k in range(i, j + 1):
            tl[k]["group_start"] = g_start
            tl[k]["group_dur"] = g_dur
        i = j + 1

    (work / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False, indent=2), encoding="utf-8")
    audio = master_audio(tl, work)
    used_clips = render(ep, tl, audio, out, work)
    rep = qa(
        out,
        Path(args.contact_sheet) if args.contact_sheet else None,
        Path(args.frames_dir) if args.frames_dir else None,
        unique_assets,
        used_clips,
    )
    # 字幕證據生產端（Mo 2026-12-25）：beats 的 display 是實際
    # 燒入字幕、tts 是旁白，組共用 subtitle_evidence.json 放
    # 成片旁（上傳端 SUBTITLE_EVIDENCE_PATH 指它）；frame_checks
    # 未逐張親眼填寫前 reasons 非空，公開 fail-closed。
    sys.path.insert(0, str(REPO_ROOT))
    from media.subtitle_evidence import write_subtitle_evidence
    _sub_scenes = [{
        "scene": b["id"],
        "start_seconds": b["start"],
        "end_seconds": b["start"] + b["shot_dur"],
        "narration_text": b.get("tts") or b["display"].replace("\n", ""),
        "subtitle_text": b["display"].replace("\n", ""),
        "line_count": b["display"].count("\n") + 1,
    } for b in tl]
    _sub_evidence, _sub_reasons = write_subtitle_evidence(
        str(out.parent / "subtitle_evidence.json"), _sub_scenes,
        duration_seconds=rep.get("duration_sec")
        or sum(b["shot_dur"] for b in tl),
        layout_preset="shorts_grok_1080x1920", pipeline="shorts")
    rep["subtitle_evidence_path"] = str(
        out.parent / "subtitle_evidence.json")
    rep["subtitle_gate_reasons"] = _sub_reasons
    if _broll_evidence:
        (out.parent / "broll_evidence.json").write_text(
            json.dumps(_broll_evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        rep["broll_evidence_path"] = str(out.parent / "broll_evidence.json")
    (out.parent / "qa_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    # 跨集歷史寫回（2026-12-30 下午）：本地歷史檔＋成片旁 entry，
    # 生產者批次 commit entry 進 assets/shorts_grok_episode_history.json，
    # 下一集 validate 才能比對防複製（未 commit 則閘門只比到舊歷史）。
    try:
        _entry = record_episode_history(ep, label=out.parent.name)
        (out.parent / "shorts_history_entry.json").write_text(
            json.dumps(_entry, ensure_ascii=False, indent=2),
            encoding="utf-8")
        print(f"[ShortsHistory] recorded visuals={_entry['visuals']}")
        _wb = commit_history_entry_to_github(_entry)
        print(f"[ShortsHistory] writeback_to_main={_wb}")
        if _wb.startswith("failed:"):
            raise RuntimeError(
                f"Shorts 歷史寫回 main 失敗（{_wb}）：成片已產出但"
                "下一集防複製閘門比不到本集，先修 token/權限再上傳")
    except RuntimeError:
        raise  # 寫回 main 失敗必須讓 build 紅燈，不可吞掉假裝完成
    except Exception as _e:  # 本地記錄失敗出聲
        print(f"[ShortsHistory] record failed: {_e}")
    print(json.dumps({
        "timeline": [(b["id"], b["speaker"], b["framing"], b["visual"], round(b["start"], 2), round(b["shot_dur"], 2)) for b in tl],
        "qa": rep,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
