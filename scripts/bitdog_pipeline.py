#!/usr/bin/env python3
"""比特汪正式集參數化管線（腦洞大開 sample3 版型一般化，2026-12-25）。

版型（layout-spec.md 量測，1280x720）：
- 主持/素材交替全幅，禁止左右分割/黑字幕帶/數字卡/圖卡（場景類型只准三種）。
- 主持約 10%、素材約 90%（正式集以時長占比閘門）。
- 素材幕動態影片 >=70%、靜態 <=30%，靜態無縮放（無 zoompan），同片素材不重複。
- 字幕白字黑描邊、底部單行短句、阿拉伯數字、行首不標點。
- Credit 左上小字、右下小圓汪 logo、火焰大字出現時不與字幕共存。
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
FLAME_FONT_SIZE, FLAME_MAX_WIDTH = 72, 1160
LOGO_CX, LOGO_CY, LOGO_R = 1232, 672, 34  # 右下小圓 logo，安全區完整不裁切
SUB_SAFE_MAX_WIDTH = 1040  # 字幕安全寬：置中右緣 <=1160，避開 logo（x>=1198）
SUB_ZONE_Y = (620, 692)  # 字幕專屬保留區（底部，避開主播臉/Credit）
FLAME_MAX_RATIO = 0.25  # subtitle_mode=full 時火焰字只准關鍵幕
SCENE_TYPES = {"host_full", "material_full", "material_static"}
FORMAL_MIN_SEC, FORMAL_MAX_SEC = 900, 1200
DYNAMIC_MIN_RATIO = 0.70
HOST_RATIO_RANGE = (0.04, 0.20)      # 正式集主持時長占比（目標約 10%）
HOST_RATIO_WARN = (0.07, 0.15)
EST_CHARS_PER_MIN = 360              # YunJhe 1.2x 實測（EP01：4793字/785秒≈366字/分，含段間停頓）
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
    "鉤子", "hook", "衝突開場", "逗哏", "捧哏", "小樣", "版型", "素材",
    "分割", "圖卡", "數字卡", "字幕帶", "拆解", "腦洞大開", "逐幕",
    "證據清單", "嚴格審查", "引流", "訂閱率", "點閱率", "CTR",
]
# 中文數字檢查的非數字慣用詞白名單（先移除再檢查，避免「一起/一般」誤殺）
CN_NUM_ALLOW = ["一起", "一直", "一樣", "一般", "一下", "一邊", "一旦",
                "萬一", "一開始", "一方面", "另一方面", "第一時間"]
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
        "flame": raw.get("flame"),
        "claim": raw.get("claim", ""),
        "chunks": [
            {"subtitle": c.get("subtitle"), "narration": c.get("narration", "")}
            if isinstance(c, dict) else {"subtitle": c[0], "narration": c[1]}
            for c in raw.get("chunks", [])
        ],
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
def split_subtitles(text, max_chars=20):
    """旁白切成單行字幕短句（依標點切、合併至 <=max_chars）。"""
    parts = re.split(r"(?<=[。！？；：，、])", text)
    out, cur = [], ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        while len(part) > max_chars:
            if cur:
                out.append(cur); cur = ""
            cut = max_chars
            # 不切斷數字/英文詞（2.15億、Chris Markay）：切點退到詞首
            while cut > 8 and (
                    (part[cut - 1].isascii() and part[cut].isascii()
                     and (part[cut - 1].isalnum() or part[cut - 1] in ".,")
                     and (part[cut].isalnum() or part[cut] in ".,"))
                    or (part[cut] in "億萬元歲顆名筆個年月日時分秒%多"
                        and (part[cut - 1].isdigit()
                             or part[cut - 1] in "一二三四五六七八九十百千萬億兩"))):
                cut -= 1
            out.append(part[:cut]); part = part[cut:]
        if cur and len(cur) + len(part) > max_chars:
            out.append(cur); cur = part
        else:
            cur += part
    if cur:
        out.append(cur)
    return [re.sub(r"[。，、；：]+$", "", x.lstrip("。，、；：！？")) for x in out if x.strip("。，、；：！？")]


def _box_overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def layout_boxes(credit, subtitle, flame):
    """回傳各元素 bbox (x0,y0,x1,y1)，供遮擋檢查（字幕最上層、專屬保留區）。"""
    boxes = {"logo": (LOGO_CX - LOGO_R, LOGO_CY - LOGO_R,
                      LOGO_CX + LOGO_R, LOGO_CY + LOGO_R)}
    if credit:
        cf = _font(FONT_CANDIDATES, CREDIT_FONT_SIZE)
        boxes["credit"] = (10, 8, 10 + cf.getlength(credit), 8 + CREDIT_FONT_SIZE)
    if flame:
        ff = _font(FONTB_CANDIDATES, FLAME_FONT_SIZE)
        w = ff.getlength(flame)
        x = min((W - w) / 2, LOGO_CX - LOGO_R - 10 - w)  # 右緣避開 logo
        y = H - SUB_BOTTOM - 84
        boxes["flame"] = (x, y, x + w, y + FLAME_FONT_SIZE)
    if subtitle:
        sf = sub_font()
        w = sf.getlength(subtitle)
        x = (W - w) / 2
        y = H - SUB_BOTTOM - SUB_FONT_SIZE - 8
        boxes["subtitle"] = (x, y, x + w, y + SUB_FONT_SIZE)
    return boxes


def _cn_numeral_hit(text):
    t = text
    for w in CN_NUM_ALLOW:
        t = t.replace(w, "")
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


    if ep.get("subtitle_mode") == "full":
        flame_scenes = [i for i, s in enumerate(scenes, 1) if s["flame"]]
        if len(flame_scenes) > max(1, int(len(scenes) * FLAME_MAX_RATIO)):
            errors.append(f"火焰字幕數 {len(flame_scenes)} 超過關鍵幕上限 "
                          f"{FLAME_MAX_RATIO:.0%}（全程字幕模式火焰字只准關鍵幕）")
        for i, s in enumerate(scenes, 1):
            credit = s["credit"] if s["type"] != "host_full" else ""
            if s["flame"]:
                boxes = layout_boxes(credit, None, s["flame"])
                for other in ("logo", "credit"):
                    if other in boxes and _box_overlap(boxes["flame"], boxes[other]):
                        errors.append(f"幕{i} 火焰字與 {other} 座標重疊（遮擋）")
                continue
            pieces = []
            for c in s["chunks"]:
                pieces += [c["subtitle"]] if c["subtitle"] else split_subtitles(c["narration"])
            if not pieces:
                errors.append(f"幕{i} 全程字幕模式缺字幕（無火焰字也無字幕）")
            for piece in pieces:
                boxes = layout_boxes(credit, piece, None)
                sb = boxes["subtitle"]
                if sb[2] - sb[0] > SUB_SAFE_MAX_WIDTH:
                    errors.append(f"幕{i} 字幕過寬 {sb[2]-sb[0]:.0f}px>{SUB_SAFE_MAX_WIDTH}（避開 logo）：{piece}")
                if not (SUB_ZONE_Y[0] <= sb[1] and sb[3] <= SUB_ZONE_Y[1]):
                    errors.append(f"幕{i} 字幕超出專屬保留區 {SUB_ZONE_Y}：{piece}")
                for other in ("logo", "credit"):
                    if other in boxes and _box_overlap(sb, boxes[other]):
                        errors.append(f"幕{i} 字幕與 {other} 座標重疊（遮擋）：{piece}")
                if piece and piece[0] in LINE_START_PUNCT:
                    errors.append(f"幕{i} 字幕行首標點：{piece}")

    total_chars = 0
    subscribe_mentions = 0
    for i, s in enumerate(scenes, 1):
        if s["flame"]:
            if any(c["subtitle"] for c in s["chunks"]):
                errors.append(f"幕{i} 火焰大字與字幕共存（火焰字須取代字幕）")
            if ff.getlength(s["flame"]) > FLAME_MAX_WIDTH:
                errors.append(f"幕{i} 火焰字過寬：{s['flame']}")
            if _cn_numeral_hit(s["flame"]):
                errors.append(f"幕{i} 火焰字含中文數字（須阿拉伯數字）：{s['flame']}")
        if not s["chunks"] or not any(c["narration"].strip() for c in s["chunks"]):
            errors.append(f"幕{i} 缺旁白 chunks")
        for c in s["chunks"]:
            sub, narr = c["subtitle"], c["narration"]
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
        provider = (ep.get("tts") or {}).get("provider", "azure")
        if provider != "azure":
            errors.append(f"正式集 TTS provider 須 azure（YunJhe 1.2x），現為 {provider}")
    else:
        if subscribe_mentions == 0:
            warnings.append("無訂閱 CTA（正式集須 2-3 處）")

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

    stats = {
        "scenes": len(scenes), "host_scenes": types.count("host_full"),
        "material_scenes": len(mat), "dynamic_scenes": len(dyn),
        "static_scenes": len(mat) - len(dyn),
        "dynamic_ratio_scenes": round(len(dyn) / len(mat), 4) if mat else 0,
        "narration_chars": total_chars, "estimated_seconds": round(est_sec, 1),
        "subscribe_mentions": subscribe_mentions,
        "subtitle_mode": ep.get("subtitle_mode"),
        "flame_scenes": sum(1 for s in scenes if s["flame"]),
        "subtitle_scenes": sum(1 for s in scenes if not s["flame"]),
    }
    return errors, warnings, stats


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
def make_overlay(path, credit, subtitle, flame, logo_image=None):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # 底層：右下小圓汪 logo（先畫，字幕/火焰字在最上層不被擋）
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
    if credit:
        size = CREDIT_FONT_SIZE
        cf = _font(FONT_CANDIDATES, size)
        while cf.getlength(credit) > CREDIT_MAX_WIDTH and size > 16:
            size -= 2
            cf = _font(FONT_CANDIDATES, size)
        d.text((10, 8), credit, font=cf, fill="white", stroke_width=2, stroke_fill="black")
    # 最上層：火焰字（關鍵幕取代字幕）或字幕（白字黑描邊、底部置中單行、專屬保留區）
    if flame:
        ff = _font(FONTB_CANDIDATES, FLAME_FONT_SIZE)
        w = ff.getlength(flame)
        x = min((W - w) / 2, LOGO_CX - LOGO_R - 10 - w)
        d.text((x, H - SUB_BOTTOM - 84), flame, font=ff, fill=(255, 190, 0),
               stroke_width=8, stroke_fill=(160, 30, 0))
    elif subtitle:
        size = SUB_FONT_SIZE
        sf = _font(FONTB_CANDIDATES, size)
        while sf.getlength(subtitle) > SUB_SAFE_MAX_WIDTH and size > 28:
            size -= 2
            sf = _font(FONTB_CANDIDATES, size)
        x = (W - sf.getlength(subtitle)) / 2
        y = H - SUB_BOTTOM - SUB_FONT_SIZE - 8
        assert SUB_ZONE_Y[0] <= y and y + SUB_FONT_SIZE <= SUB_ZONE_Y[1], "字幕超出專屬保留區"
        d.text((x, y), subtitle, font=sf, fill="white", stroke_width=3, stroke_fill="black")
    img.save(path)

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
def render_scene(idx, scene, ep, tts: TTSEngine, work: Path):
    seg_dir = work / "seg"
    seg_dir.mkdir(parents=True, exist_ok=True)
    groups = group_chunks(scene["chunks"], tts.max_chars)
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
            if ep.get("subtitle_mode") == "full" and not scene["flame"] and not c["subtitle"]:
                pieces = split_subtitles(c["narration"]) or [None]
                pw = [max(len(x or ""), 1) for x in pieces]
                pacc = acc
                for pi, piece in enumerate(pieces):
                    pspan = span * pw[pi] / sum(pw)
                    windows.append((piece, pacc, pacc + pspan + (tail if pi == len(pieces) - 1 else 0)))
                    pacc += pspan
            else:
                windows.append((c["subtitle"], acc, acc + span + tail))
            acc += span
        t += total_dur
    scene_dur = t

    alist = seg_dir / f"s{idx:03d}_alist.txt"
    alist.write_text("\n".join(f"file '{p.resolve()}'" for p in audio_parts))
    audio = seg_dir / f"s{idx:03d}_audio.wav"
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
         "-i", str(alist), "-c", "copy", str(audio)])

    logo_image = resolve(ep["_dir"], ep.get("logo_image")) if ep.get("logo_image") else None
    ov_inputs, ov_filters = [], []
    for wi, (sub, start, end) in enumerate(windows):
        ov = seg_dir / f"s{idx:03d}_ov{wi}.png"
        # 火焰字全幕顯示（擴寫 chunk 也不消失；閘門已保證火焰幕無字幕）
        make_overlay(ov, scene["credit"] if scene["type"] != "host_full" else "",
                     None if scene["flame"] else sub,
                     scene["flame"], logo_image)
        ov_inputs += ["-loop", "1", "-framerate", "30", "-i", str(ov)]
        ov_filters.append(f"[{2 + wi}:v]format=rgba[ov{wi}]")

    looped = False
    if scene["type"] == "host_full":
        base = host_clip_path(ep, scene["host"])
        base_in = ["-stream_loop", "-1", "-i", str(base)]
        base_fc = "[0:v]scale=1280:720,fps=30[base]"
        looped = dur_of(base) < scene_dur
        source_label = f"host:{scene['host']} ({base.name})"
    elif scene["type"] == "material_full":
        base = fetch_material(scene, work / "downloads")
        clip_dur = dur_of(base)
        looped = clip_dur - scene["start"] < scene_dur
        base_in = ["-ss", str(scene["start"]), "-stream_loop", "-1", "-i", str(base)]
        # 全幅 cover；竪屏兩側同素材模糊填充（原片做法）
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
    fc += f"[1:a]apad,atrim=0:{scene_dur:.3f},asetpts=PTS-STARTPTS[aout];"
    chain = "[base]"
    for wi, (sub, start, end) in enumerate(windows):
        out_lbl = f"[v{wi}]" if wi < len(windows) - 1 else "[v]"
        fc += f"{chain}[ov{wi}]overlay=0:0:enable='between(t,{start:.3f},{end:.3f})'{out_lbl};"
        chain = f"[v{wi}]"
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
            "subtitles": [c["subtitle"] for c in scene["chunks"]],
            "duration": round(scene_dur, 3), "looped": looped,
            "tts_providers": sorted(providers), "file": str(out)}


# ---------------------------------------------------------------- 縮圖
def make_thumbnail(ep, out_path: Path):
    """右側主持大隻、左側素材邊緣漸淡 + 大字高對比衝突疑問句（sample3 縮圖做法，
    不去背：主持圖全幅底圖，素材圖左側 alpha 漸層疊加）。"""
    thumb = ep.get("thumbnail") or {}
    host_img = resolve(ep["_dir"], thumb.get("host_image")) if thumb.get("host_image") else None
    bg_img = resolve(ep["_dir"], thumb.get("background_image")) if thumb.get("background_image") else None
    if host_img and host_img.exists():
        img = Image.open(host_img).convert("RGB")
        img = img.resize((W, int(img.height * W / img.width)))
        img = img.crop((0, 0, W, H)) if img.height >= H else img.resize((W, H))
    else:
        img = Image.new("RGB", (W, H), (30, 40, 70))
    if bg_img and bg_img.exists():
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
        final_cmd += ["-af", loud]
    final_cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "160k", str(video)]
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
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration",
         "-of", "csv", str(video)], text=True)
    stream_durs = {}
    for line in probe.strip().splitlines():
        parts = line.split(",")
        if len(parts) == 3 and parts[2] not in ("N/A", ""):
            stream_durs[parts[1]] = float(parts[2])
    av_diff = abs(stream_durs.get("audio", 0) - stream_durs.get("video", 0))
    gates["av_duration_diff"] = round(av_diff, 3)
    post_errors = []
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
    extract_scene_frames(video, results, out_dir / "evidence_frames")
    report = {
        "episode_id": ep.get("episode_id"), "title": ep.get("title"), "formal": formal,
        "video": str(video), "thumbnail": str(thumb),
        "total_duration": round(total, 2),
        "host_ratio_duration": round(host_dur / total, 4),
        "dynamic_ratio_scenes": stats["dynamic_ratio_scenes"],
        "dynamic_ratio_duration": round(dyn_dur / mat_dur, 4) if mat_dur else 0,
        "check_frames": len(check_frames),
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


def main():
    ap = argparse.ArgumentParser(description="比特汪正式集參數化管線")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("validate", "render"):
        p = sub.add_parser(name)
        p.add_argument("episode", help="episode JSON 路徑")
        if name == "render":
            p.add_argument("--out", required=True, help="輸出目錄")
            p.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    ep = load_episode(args.episode)
    if args.cmd == "validate":
        errors, warnings, stats = validate(ep)
        print(json.dumps({"errors": errors, "warnings": warnings, "stats": stats},
                         ensure_ascii=False, indent=1))
        raise SystemExit(1 if errors else 0)
    render(ep, Path(args.out), workers=args.workers)


if __name__ == "__main__":
    main()
