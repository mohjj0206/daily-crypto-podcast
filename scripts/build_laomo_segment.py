#!/usr/bin/env python3
"""老莫段產生器（程式化、可重現，GitHub Actions 執行）。

輸入 JSON，輸出老莫段 mp4（1920x1080 / 30fps / 燒錄單行字幕 /
雙聲道置中 / 約 -14 LUFS）。片段只從預製庫 assets/laomo/clips 取，
製片當下不即時生成人物動畫。

輸入 JSON 格式：
{
  "outfit": "grey",                    // 同集同衣服，整段 assert 把關
  "voice": "zh-TW-YunJheNeural",       // 可選，Azure 男聲
  "pitch": 0.86,                       // 可選，變聲 pitch
  "lines": [
    {"text": "我是老莫。", "pause_after": 0.35,
     "gesture": "explain_left", "card": 0},
    "純字串台詞也可以，參數用預設"
  ],
  "screen_cards": [
    {"title": "今天看三圈數據", "kind": "rings", "highlight": 0,
     "lines": ["原則：不聽喊話", {"text": "只判方向", "color": "cyan"}]}
  ]
}

規則（Mo 2026-12-16 定版，程式強制）：
- 圖層：白牆背景 -> 電視螢幕卡 -> 人物（含手，前層蓋電視）-> 字幕。
- 同集同衣服；動作調配（Mo 2026-12-17）：主姿勢正視前方＋手勢＋
  身體律動佔絕大多數（正視講述 ≥80%）；滑手機只偶爾一次，整段
  最多 TAP_PHONE_MAX_COUNT 次、每次 ≤TAP_PHONE_MAX_SECONDS 秒
  （≤10%），螢幕切換快不代表每次都滑——多數切換繼續講述或手勢
  指向螢幕；同一動作不連續重複；不後仰（庫內無後仰手勢）。
- 結尾最後一句正視鏡頭（settle/nod），「下次見」在此成立。
- 停頓自然減量：預設 0.35s、上限 0.6s，不做刻意 jump-cut 停頓。
- 字幕單行燒錄：長句依字數切塊、按比例分配顯示時間，永不雙行。
- 聲音：Azure 男聲（secrets AZURE_SPEECH_KEY / AZURE_SPEECH_REGION）
  套變聲鏈 pitch 約 0.86；Azure 不可用時 gTTS 備援並在 log 明示；
  test mode 預設不用 Azure（額度紀律），--use-azure 明確開啟才用。
- 記帳：stdout 與 <out>.report.json 輸出 azure_chars / gtts_chars。

用法：
  python3 scripts/build_laomo_segment.py --input laomo.json --out laomo.mp4
  python3 scripts/build_laomo_segment.py --input laomo.json --dry-run
  python3 scripts/build_laomo_segment.py --input laomo.json --tts silent  # CI 煙霧測試
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

W, H, FPS = 1920, 1080, 30
SW, SH = 1200, 700
NAVY = (13, 27, 56); CARD = (22, 42, 82); WHITE = (240, 244, 250)
MUTED = (160, 178, 205); RED = (255, 99, 99); GREEN = (94, 234, 160)
AMBER = (255, 196, 86); CYAN = (96, 200, 255)
COLORS = {"white": WHITE, "muted": MUTED, "red": RED,
          "green": GREEN, "amber": AMBER, "cyan": CYAN}
SCREEN_QUAD = [(1087, 186), (1870, 58), (1862, 812), (1091, 738)]
SCREEN_BBOX = (1050, 40, 1900, 830)
ROOM_TONE_DB = -48
DEFAULT_PITCH = 0.86  # Mo 2026-12-17：0.78 仍偏低沉，再調高一檔清晰優先
DEFAULT_VOICE = "zh-TW-YunJheNeural"  # zh-TW 沉穩男聲（雲哲）
PAUSE_DEFAULT, PAUSE_MAX = 0.35, 0.6
SUBTITLE_MAX_CHARS = 26

# 手勢庫：gesture -> (片段名, 起秒, 訖秒, 衣服)。grey 為完整庫；
# hoodie 目前只有 explain-hoodie 一支，缺的手勢以其子段代替並 log。
GESTURES = {
    "explain_left":  ("explain-grey", 0.3, 4.8, "grey"),
    "open_hands":    ("explain-grey", 5.2, 9.8, "grey"),
    "tap_phone":     ("tap-grey", 0.5, 5.5, "grey"),
    "point_screen":  ("tap-grey", 7.4, 9.9, "grey"),
    "nod":           ("nod-grey", 0.3, 4.8, "grey"),
    "palm_up":       ("nod-grey", 5.2, 7.8, "grey"),
    "settle":        ("nod-grey", 8.0, 9.9, "grey"),
    "think_down":    ("nod-grey", 1.8, 4.6, "grey"),
}
HOODIE_FALLBACK = {
    "explain_left": ("explain-hoodie", 0.3, 4.8, "hoodie"),
    "open_hands":   ("explain-hoodie", 5.2, 9.8, "hoodie"),
}
FACE_CAMERA_GESTURES = ("settle", "nod")  # 結尾正視鏡頭
TAP_PHONE_MAX_SECONDS = 2.2  # 滑手機單次上限（Mo 2026-12-17）
TAP_PHONE_MAX_COUNT = 2      # 整段最多 1-2 次，多數切卡不滑手機
TAP_PHONE_MIN_GAP = 40.0     # 兩次滑手機至少間隔秒數
FACE_TALK_MIN_RATIO = 0.80   # 正視講述佔比下限
TAP_PHONE_MAX_RATIO = 0.10   # 滑手機佔比上限
GESTURE_MAX_SECONDS = 4.8    # 單一動作上限，超過切下一個不循環重播
# 講述輪替：皆正視鏡頭（explain/open 臉朝鏡頭、palm_up 攤手講述、
# point_screen 指螢幕）；nod/think_down 會低頭，不進講述輪替。
TALK_ROTATION = ("explain_left", "palm_up", "open_hands", "point_screen")


def voice_chain(pitch: float) -> str:
    """變聲鏈：pitch 約 0.86 + 共振峰跟隨 + EQ/壓縮/輕殘響，
    最後強制雙聲道置中（mono 素材不得只出左聲道）。"""
    return (
        "atempo=1.15,"
        f"rubberband=pitch={pitch:.2f}:formant=shifted,"
        "equalizer=f=160:width_type=o:width=1:g=1,"
        "equalizer=f=6000:width_type=o:width=1:g=0,"
        "acompressor=threshold=-18dB:ratio=3:attack=8:release=160,"
        "aecho=0.82:0.55:38:0.06,"
        "aresample=48000,aformat=channel_layouts=mono,"
        "pan=stereo|c0=c0|c1=c0"
    )


# ---------------------------------------------------------------- 純邏輯（可單元測試）
def normalize_spec(spec: dict) -> dict:
    """驗證並正規化輸入 JSON，回傳含 plan 的 dict。違規直接 raise。"""
    if not isinstance(spec, dict):
        raise ValueError("laomo JSON 必須是物件")
    raw_lines = spec.get("lines") or []
    if not raw_lines:
        raise ValueError("lines 不可為空")
    cards = spec.get("screen_cards") or []
    outfit = str(spec.get("outfit") or "grey").strip().lower()
    # 別名正規化（2026-12-16 正式 JSON 用 gray_tshirt，run 49787111455 爆）：
    # 劇本端寫法不該讓組裝整支失敗，映射到庫內衣服名。
    outfit = {"gray": "grey", "gray_tshirt": "grey",
              "grey_tshirt": "grey", "tshirt": "grey"}.get(outfit, outfit)
    if outfit not in ("grey", "hoodie"):
        raise ValueError(f"outfit 只支援 grey/hoodie，收到 {outfit!r}")
    pitch = float(spec.get("pitch") or DEFAULT_PITCH)
    if not 0.5 <= pitch <= 0.9:
        raise ValueError(f"pitch 須在 0.5–0.9，收到 {pitch}")

    lines, prev_card = [], None
    for i, raw in enumerate(raw_lines):
        item = {"text": raw} if isinstance(raw, str) else dict(raw)
        text = str(item.get("text") or "").strip()
        if not text:
            raise ValueError(f"lines[{i}] text 不可為空")
        card = item.get("card", prev_card if prev_card is not None else 0)
        card = int(card)
        if cards and not 0 <= card < len(cards):
            raise ValueError(f"lines[{i}] card={card} 超出 screen_cards 範圍")
        card_switch = prev_card is not None and card != prev_card
        gesture = str(item.get("gesture") or "").strip() or None
        if gesture is not None and gesture not in GESTURES:
            raise ValueError(f"lines[{i}] 未知 gesture {gesture!r}（不開放後仰等庫外手勢）")
        # 滑手機只配螢幕切換：非切換句指定 tap_phone -> 改 nod
        if gesture == "tap_phone" and not card_switch:
            gesture = "nod"
        if gesture is None:
            gesture = "tap_phone" if card_switch else (
                "explain_left" if i % 2 == 0 else "palm_up")
        pause = float(item.get("pause_after", PAUSE_DEFAULT))
        pause = max(0.15, min(pause, PAUSE_MAX))  # 停頓自然減量
        lines.append({"text": text, "card": card, "card_switch": card_switch,
                      "gesture": gesture, "pause_after": pause})
        prev_card = card

    # 結尾正視鏡頭說下次見：最後一句強制 settle（面向鏡頭收束）
    lines[-1]["gesture"] = "settle"
    lines[-1]["pause_after"] = max(lines[-1]["pause_after"], 0.45)
    if "下次見" not in lines[-1]["text"]:
        print("[laomo] WARNING 最後一句無「下次見」，仍以正視鏡頭 settle 收尾",
              file=sys.stderr)

    norm_cards = []
    for ci, c in enumerate(cards):
        clines = []
        for ln in c.get("lines") or []:
            if isinstance(ln, str):
                clines.append({"text": ln, "color": "white"})
            elif isinstance(ln, (list, tuple)):
                # [text, color] 寫法（2026-12-16 正式 JSON）
                color = str(ln[1] if len(ln) > 1 else "white").lower()
                color = {"gray": "muted", "grey": "muted"}.get(color, color)
                if color not in COLORS:
                    raise ValueError(f"screen_cards[{ci}] 未知 color {color!r}")
                clines.append({"text": str(ln[0] if ln else ""),
                               "color": color})
            else:
                color = str(ln.get("color") or "white").lower()
                color = {"gray": "muted", "grey": "muted"}.get(color, color)
                if color not in COLORS:
                    raise ValueError(f"screen_cards[{ci}] 未知 color {color!r}")
                clines.append({"text": str(ln.get("text") or ""), "color": color})
        # 技巧庫接通（Mo 2026-12-16）：卡可帶 technique+spec，
        # 電視幕用 34 種技巧子集繪製數據幕（逐項揭示/count-up）。
        technique = str(c.get("technique") or "").strip() or None
        if technique:
            from media.presentation_capability import line_techniques
            if technique not in line_techniques("laomo"):
                raise ValueError(
                    f"screen_cards[{ci}] technique {technique!r} "
                    "不在老莫電視卡適合子集")
        # 新手友善：卡可帶 indicator {key,value}，電視卡必顯示
        # 判讀範圍條（經 spec 傳入 render_technique 共用路徑）。
        indicator = c.get("indicator")
        spec = dict(c.get("spec") or {})
        if indicator:
            from media.indicator_ranges import INDICATORS
            if indicator.get("key") not in INDICATORS:
                raise ValueError(
                    f"screen_cards[{ci}] 未知 indicator "
                    f"{indicator.get('key')!r}")
            spec.setdefault("indicator", indicator)
        norm_cards.append({"title": str(c.get("title") or "老莫分析"),
                           "kind": str(c.get("kind") or ""),
                           "highlight": int(c.get("highlight", -1)),
                           "technique": technique,
                           "spec": spec,
                           "lines": clines})
    if not norm_cards:
        norm_cards = [{"title": "老莫分析", "kind": "", "highlight": -1, "lines": []}]
        for ln in lines:
            ln["card"] = 0
    elif len(norm_cards) > 1:
        # 電視卡必須真的切換（2026-12-16 晚間日報 v1：lines 純字串
        # 無 card，全歸 card 0，7 張卡只上第 1 張）。有未被任何一句
        # 用到的卡＝JSON 漏標 card，直接 raise，不默默出片。
        used_cards = {ln["card"] for ln in lines}
        unused = [i for i in range(len(norm_cards)) if i not in used_cards]
        if unused:
            raise ValueError(
                f"screen_cards {unused} 未被任何 lines 使用："
                "每句 lines 須標 card 索引逐句切卡")
    return {"outfit": outfit, "pitch": pitch,
            "voice": str(spec.get("voice") or DEFAULT_VOICE),
            "lines": lines, "screen_cards": norm_cards}


def gesture_schedule(timeline) -> list:
    """逐字幕塊排動作（Mo 2026-12-17 滑手機重複根因修復）。

    舊版以「句」為單位配手勢：卡片切換句整句（約 20 秒）都是
    tap_phone，低頭滑手機片段循環重播。改以字幕塊為單位：
    - tap_phone 整段最多 TAP_PHONE_MAX_COUNT 次（間隔
      TAP_PHONE_MIN_GAP 秒以上），只在卡片切換的第一塊開頭短暫
      出現；其餘切卡不滑手機，繼續講述/指向螢幕；
    - 講述手勢依 TALK_ROTATION 輪替，同一動作不連續重複，
      單一動作不超過 GESTURE_MAX_SECONDS（不循環重播同一片段）；
    - 句末停頓正視鏡頭 settle，不低頭；最後一塊 settle 收尾。
    回傳 [(start, end, gesture, line_entry)]，line_entry 為字幕塊。
    """
    segments = []
    rot = 0
    prev_gesture = None
    tap_count = 0
    last_tap_start = -1e9

    def next_talk():
        nonlocal rot, prev_gesture
        for _ in range(len(TALK_ROTATION)):
            g = TALK_ROTATION[rot % len(TALK_ROTATION)]
            rot += 1
            if g != prev_gesture:
                return g
        return TALK_ROTATION[0]

    def emit(start, end, gesture, line):
        nonlocal prev_gesture
        if end - start <= 0.01:
            return
        segments.append((start, end, gesture, line))
        prev_gesture = gesture

    n = len(timeline)
    for idx, (start, end, line) in enumerate(timeline):
        gap = 0.0 if line.get("is_last_chunk", True) else 0.05
        seg_end = end + gap
        is_last = idx == n - 1
        t = start
        if line.get("card_switch") and line.get("chunk_index", 0) == 0 \
                and not is_last and tap_count < TAP_PHONE_MAX_COUNT \
                and start - last_tap_start >= TAP_PHONE_MIN_GAP:
            tap_end = min(seg_end, start + TAP_PHONE_MAX_SECONDS)
            emit(t, tap_end, "tap_phone", line)
            t = tap_end
            tap_count += 1
            last_tap_start = start
        if is_last:
            # 結尾正視鏡頭：settle 片段只有 1.9s，整塊用會循環到
            # 低頭畫面（v4 抽幀實測）。先講述輪替，最後 1.8s settle。
            settle_start = max(t, seg_end - 1.8)
            while t < settle_start - 0.01:
                g = next_talk()
                _c, cs, ce, _o = GESTURES[g]
                cap = min(GESTURE_MAX_SECONDS, ce - cs)
                piece_end = min(settle_start, t + cap)
                emit(t, piece_end, g, line)
                t = piece_end
            emit(settle_start, seg_end, "settle", line)
        else:
            while t < seg_end - 0.01:
                g = next_talk()
                _c, cs, ce, _o = GESTURES[g]
                cap = min(GESTURE_MAX_SECONDS, ce - cs)  # 不循環重播
                piece_end = min(seg_end, t + cap)
                emit(t, piece_end, g, line)
                t = piece_end
        if line.get("is_last_chunk", True) and line["pause_after"] > 0.05:
            emit(end, end + line["pause_after"], "settle", line)
    return segments


def gesture_clip(gesture: str, outfit: str):
    """依衣服取片段；同集同衣服 assert 把關。hoodie 缺段用 explain 子段。"""
    if outfit == "hoodie":
        clip = HOODIE_FALLBACK.get(gesture)
        if clip is None:
            print(f"[laomo] WARNING hoodie 庫缺 {gesture}，以 explain-hoodie 代替",
                  file=sys.stderr)
            clip = HOODIE_FALLBACK["explain_left"]
        assert clip[3] == outfit
        return clip
    clip = GESTURES[gesture]
    assert clip[3] == outfit, f"同集衣服必須同一套：{gesture} 是 {clip[3]}"
    return clip


def subtitle_chunks(text: str, max_chars: int = SUBTITLE_MAX_CHARS) -> list[str]:
    """單行字幕切塊：優先在標點處斷，永不超過 max_chars。"""
    text = text.strip()
    if len(text) <= max_chars:
        return [text]
    chunks, rest = [], text
    while len(rest) > max_chars:
        cut = max(rest.rfind(p, 0, max_chars + 1) for p in "，。；：、！？…")
        if cut < max_chars * 0.5:
            cut = max_chars - 1
        chunks.append(rest[:cut + 1].strip())
        rest = rest[cut + 1:].strip()
    if rest:
        chunks.append(rest)
    return chunks


def estimate_silent_duration(text: str) -> float:
    return max(1.2, len(text) / 4.2)  # 約 250 字/分


# ---------------------------------------------------------------- TTS
class TtsResult:
    def __init__(self):
        self.azure_chars = 0
        self.gtts_chars = 0
        self.silent_chars = 0
        self.engines: list[str] = []


def azure_tts(text: str, voice: str, out_mp3: Path) -> bool:
    key = os.environ.get("AZURE_SPEECH_KEY", "").strip()
    region = os.environ.get("AZURE_SPEECH_REGION", "eastasia").strip() or "eastasia"
    if not key:
        print("[laomo] Azure 不可用（無 AZURE_SPEECH_KEY），改用 gTTS 備援")
        return False
    ssml = ("<speak version='1.0' xml:lang='zh-TW'>"
            f"<voice name='{voice}'>"
            f"<prosody rate='-4%'>{html.escape(text, quote=False)}</prosody>"
            "</voice></speak>")
    req = urllib.request.Request(
        f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml.encode("utf-8"), method="POST",
        headers={"Ocp-Apim-Subscription-Key": key,
                 "Content-Type": "application/ssml+xml",
                 "X-Microsoft-OutputFormat": "audio-24khz-96kbitrate-mono-mp3",
                 "User-Agent": "daily-crypto-podcast-laomo"})
    for attempt in range(2):  # 429 最多重試 1 次（額度紀律）
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                audio = resp.read()
            if not audio:
                raise RuntimeError("Azure 回傳空音訊")
            out_mp3.write_bytes(audio)
            return True
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt == 0:
                print("[laomo] Azure 429，15s 後重試 1 次")
                time.sleep(15)
                continue
            print(f"[laomo] Azure 失敗 HTTP {e.code}，改用 gTTS 備援")
            return False
        except Exception as e:  # noqa: BLE001 - 備援路徑需攔全部
            print(f"[laomo] Azure 失敗（{type(e).__name__}），改用 gTTS 備援")
            return False
    return False


def gtts_tts(text: str, out_mp3: Path) -> bool:
    try:
        from gtts import gTTS
    except ImportError:
        print("[laomo] gTTS 未安裝（pip install gTTS），無法備援", file=sys.stderr)
        return False
    gTTS(text, lang="zh-TW").save(str(out_mp3))
    print(f"[laomo] gTTS 備援合成：{text[:24]}…")
    return True


def synth_line(text: str, plan: dict, mode: str, cache_dir: Path,
               result: TtsResult) -> Path:
    """逐句合成原始 mp3（快取 per text+voice+mode，避免重複扣額度）。"""
    digest = hashlib.sha256(f"{mode}|{plan['voice']}|{text}".encode()).hexdigest()[:16]
    raw = cache_dir / f"line-{digest}.mp3"
    if raw.exists() and raw.stat().st_size > 0:
        print(f"[laomo] TTS 快取命中：{text[:24]}…")
        return raw
    if mode == "silent":
        dur = estimate_silent_duration(text)
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", f"sine=frequency=110:duration={dur:.2f}",
             "-af", "volume=0.08", str(raw)])
        result.silent_chars += len(text)
        result.engines.append("silent")
        return raw
    if mode in ("auto", "azure") and azure_tts(text, plan["voice"], raw):
        result.azure_chars += len(text)
        result.engines.append("azure")
        time.sleep(3.2)  # Azure 全域節流（20 req/min 上限內）
        return raw
    if mode == "azure":
        raise RuntimeError("指定 --tts azure 但 Azure 不可用，不靜默切換")
    if gtts_tts(text, raw):
        result.gtts_chars += len(text)
        result.engines.append("gtts")
        return raw
    raise RuntimeError(f"TTS 全部失敗：{text[:40]}")


# ---------------------------------------------------------------- 影像（PIL/numpy 延遲載入）
def _font(sz: int, bold: bool = True):
    from PIL import ImageFont
    cands = ["/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc" if bold
             else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
             "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
             "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
    for c in cands:
        if Path(c).exists():
            return ImageFont.truetype(c, sz)
    raise FileNotFoundError("找不到 CJK 字型，請安裝 fonts-noto-cjk")


def screen_card_image(card: dict, reveal: float = 1.0):
    from PIL import Image, ImageDraw
    from media.presentation_capability import count_up_text
    img = Image.new("RGB", (SW, SH), NAVY)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, SW, 96], fill=(9, 18, 40))
    d.text((48, 24), card["title"], font=_font(46), fill=WHITE)
    d.text((SW - 300, 34), "幣圈報報整理", font=_font(26, False), fill=MUTED)
    if card.get("technique"):
        # 數據幕：技巧庫繪製（逐項揭示/count-up 由 emphasis 驅動），
        # 貼進標題下方電視區；reveal 完成後數字與查證值一致。
        from media.presentation_capability import render_technique
        spec = dict(card.get("spec") or {})
        spec.setdefault("title_zh", card["title"])
        spec.setdefault("source_note", "幣圈報報整理")
        tech_h = SH - 330 if card["lines"] else SH - 220
        tech = render_technique(
            spec, card["technique"], size=(SW - 72, tech_h),
            emphasis=0.3 + 0.7 * min(1.0, max(0.0, reveal)))
        img.paste(tech, (36, 116))
        d = ImageDraw.Draw(img)
    # 技巧卡行文字放圖下方不壓圖；純文字卡照原版面
    y = (116 + (SH - 330) + 24) if card.get("technique") else 150
    n = max(len(card["lines"]), 1)
    for i, ln in enumerate(card["lines"]):
        p = min(1.0, max(0.0, reveal * n - i))
        if p > 0:
            x = 48 + int((1 - p) * 60)
            if i == card["highlight"]:
                d.rounded_rectangle([36, y - 10, SW - 36, y + 72], 14, fill=CARD)
                d.rectangle([36, y - 10, 46, y + 72], fill=AMBER)
            # 數字 count-up（Mo 2026-12-16）：揭示中數字滾動，
            # p=1 時原文呈現，查證數字一字不差。
            d.text((x + 16, y), count_up_text(ln["text"], p),
                   font=_font(40), fill=COLORS[ln["color"]])
        y += 92
    gy = SH - 92
    kind = "" if card.get("technique") else card["kind"]
    if kind == "gauge":
        d.arc([60, gy - 40, 220, gy + 90], 180, 360, fill=RED, width=14)
        d.line([140, gy + 25, 86, gy - 18], fill=WHITE, width=8)
        d.text((250, gy - 6), "恐懼指數", font=_font(34), fill=RED)
    elif kind == "flow":
        d.text((60, gy - 6), "交易所", font=_font(34), fill=MUTED)
        d.line([230, gy + 16, 420, gy + 16], fill=GREEN, width=10)
        d.polygon([(420, gy + 2), (420, gy + 30), (452, gy + 16)], fill=GREEN)
        d.text((480, gy - 6), "冷錢包（囤幣）", font=_font(34), fill=GREEN)
    elif kind == "trend":
        d.line([(60, gy + 40), (200, gy + 10), (340, gy + 34), (480, gy + 22),
                (620, gy + 26)], fill=GREEN, width=8, joint="curve")
        d.text((660, gy - 6), "磨底 → 緩步修復", font=_font(34), fill=GREEN)
    elif kind == "rings":
        for r, c in [(52, CYAN), (36, AMBER), (20, GREEN)]:
            d.ellipse([140 - r, gy + 20 - r, 140 + r, gy + 20 + r],
                      outline=c, width=7)
        d.text((230, gy - 6), "內圈 · 中圈 · 外圈", font=_font(34), fill=MUTED)
    elif kind == "water":
        d.rectangle([60, gy - 30, 110, gy + 50], outline=MUTED, width=5)
        d.rectangle([64, gy + 8, 106, gy + 46], fill=CYAN)
        d.text((140, gy - 6), "穩定幣水位", font=_font(34), fill=CYAN)
    elif kind == "half":
        d.pieslice([60, gy - 44, 190, gy + 86], 90, 270, fill=AMBER)
        d.text((230, gy - 6), "主流解讀：只同意一半", font=_font(34), fill=AMBER)
    elif kind == "bars":
        for i, hgt in enumerate([46, 70, 34]):
            d.rectangle([60 + i * 70, gy + 50 - hgt, 104 + i * 70, gy + 50],
                        fill=[RED, RED, AMBER][i])
        d.text((300, gy - 6), "股跌 · 恐慌升 · 殖利率高", font=_font(34), fill=MUTED)
    elif kind == "check":
        d.text((60, gy - 14), "✓ 條件先講明，看到就調整", font=_font(36), fill=AMBER)
    glare = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    ImageDraw.Draw(glare).polygon(
        [(SW * 0.55, 0), (SW * 0.85, 0), (SW * 0.45, SH), (SW * 0.2, SH)],
        fill=(255, 255, 255, 14))
    return Image.alpha_composite(img.convert("RGBA"), glare).convert("RGB")


def subtitle_image(text: str):
    """單行字幕層（透明底）：字級依長度縮放，永不換行。"""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    size = 46
    while size > 30 and d.textlength(text, font=_font(size)) > W - 240:
        size -= 2
    f = _font(size)
    tw = d.textlength(text, font=f)
    bw, bh = tw + 56, size + 34
    x0, y0 = (W - bw) // 2, H - bh - 26
    d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], 16, fill=(0, 0, 0, 185))
    d.text(((W - tw) / 2, y0 + 15), text, font=f, fill=(255, 255, 255, 255))
    return img


def _perspective_coeffs():
    # PIL transform 用逆映射係數：輸出畫面座標 -> 卡片座標，
    # 故 source=螢幕四角、target=卡片四角（與 v7 find_coeffs 一致）。
    import numpy as np
    source = SCREEN_QUAD
    target = [(0, 0), (SW, 0), (SW, SH), (0, SH)]
    m = []
    for p1, p2 in zip(source, target):
        m.append([p1[0], p1[1], 1, 0, 0, 0, -p2[0] * p1[0], -p2[0] * p1[1]])
        m.append([0, 0, 0, p1[0], p1[1], 1, -p2[1] * p1[0], -p2[1] * p1[1]])
    return np.linalg.solve(np.array(m, float),
                           np.array(target, float).reshape(8))


def _clean_chair(frame_rgb):
    """椅背黑塊修補（原生 1216x672 座標，排除頭部與頸部）。"""
    import numpy as np
    from PIL import Image
    a = np.asarray(frame_rgb).astype(np.float32)
    if a.shape[1] != 1216 or a.shape[0] != 672:
        return frame_rgb
    crop = a[80:475, 180:580].copy()
    yy, xx = np.mgrid[80:475, 180:580]
    dark = crop.max(2) < 55
    head = ((xx - 340) / 205) ** 2 + ((yy - 235) / 205) ** 2 < 1
    neck = (yy > 290) & (yy < 450) & (xx > 220) & (xx < 520)
    mask = dark & ((xx < 272) & (yy < 365)) & ~head & ~neck
    if mask.any():
        crop[mask] = np.array([150, 140, 130], np.float32)
        for _ in range(60):
            avg = (np.roll(crop, 1, 0) + np.roll(crop, -1, 0)
                   + np.roll(crop, 1, 1) + np.roll(crop, -1, 1)) / 4
            crop[mask] = avg[mask]
        a[80:475, 180:580] = crop
    return Image.fromarray(a.astype(np.uint8))


def _person_over_screen(frame, original, screen_mask):
    """人物前層：把原片段進入螢幕區的人物像素蓋回電視卡上，羽化 2px。"""
    import numpy as np
    from PIL import Image, ImageFilter
    o = np.asarray(original.crop(SCREEN_BBOX)).astype(np.int16)
    tv = ((o[:, :, 2] > o[:, :, 0] + 12) & (o.max(2) < 95)) | (o.max(2) < 42)
    fg = np.asarray(screen_mask.crop(SCREEN_BBOX)) > 0
    m = Image.fromarray(((fg & ~tv) * 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(2))
    frame.paste(original.crop(SCREEN_BBOX), SCREEN_BBOX[:2], m)
    return frame


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def dur_of(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


# ---------------------------------------------------------------- 主流程
def build_audio(plan: dict, mode: str, work: Path, result: TtsResult):
    """逐句合成 -> 變聲 -> 停頓串接 -> 房間底噪 -> loudnorm -14 LUFS。
    回傳 (narration.wav, timeline[(start,end,line)], total)。"""
    work.mkdir(parents=True, exist_ok=True)
    parts, timeline, t = [], [], 0.0
    chain = voice_chain(plan["pitch"])
    # 逐字幕塊合成（Mo 2026-12-16 23:09 字幕連跳根因修復）：舊版整句合成、
    # 字幕按字數比例分配，長句後半漂移；停頓段更把整句字幕塊在 0.35s 內
    # 重播一輪（6:22/7:11 連跳）。改每塊獨立合成、時間軸逐塊實測對齊，
    # 停頓段只保留該句最後一塊字幕。
    for i, line in enumerate(plan["lines"]):
        chunks = subtitle_chunks(line["text"])
        for j, chunk in enumerate(chunks):
            raw = synth_line(chunk, plan, mode, work, result)
            wav = work / f"vc-{i:02d}-{j:02d}.wav"
            run(["ffmpeg", "-y", "-v", "error", "-i", str(raw),
                 "-af", chain, str(wav)])
            d = dur_of(wav)
            last = j == len(chunks) - 1
            entry = dict(line, text=chunk, chunk_index=j,
                         chunk_count=len(chunks), is_last_chunk=last)
            timeline.append((t, t + d, entry))
            gap = line["pause_after"] if last else 0.05
            parts.append((wav, gap))
            t += d + gap
    inputs, filt = [], []
    for i, (wav, pause) in enumerate(parts):
        inputs += ["-i", str(wav)]
        filt.append(f"[{i}:a]apad=pad_dur={pause:.2f}[a{i}]")
    filt.append("".join(f"[a{i}]" for i in range(len(parts)))
                + f"concat=n={len(parts)}:v=0:a=1[voice]")
    filt.append(f"anoisesrc=color=pink:duration={t:.2f}:amplitude=0.5,"
                f"volume={ROOM_TONE_DB}dB,aresample=48000,"
                "pan=stereo|c0=c0|c1=c0[room]")
    filt.append("[voice][room]amix=inputs=2:duration=first:normalize=0,"
                "loudnorm=I=-14:TP=-1.5:LRA=11,"
                "aresample=48000,aformat=channel_layouts=stereo[out]")
    out = work / "narration.wav"
    run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex",
         ";".join(filt), "-map", "[out]", str(out)])
    return out, timeline, t


def render_video(plan: dict, timeline, total: float, narration: Path,
                 clips_dir: Path, out_mp4: Path) -> None:
    from PIL import Image, ImageDraw, ImageFilter
    coeffs = _perspective_coeffs()
    screen_mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(screen_mask).polygon(SCREEN_QUAD, fill=255)
    vignette = Image.new("L", (W // 4, H // 4), 0)
    vd = ImageDraw.Draw(vignette)
    for i in range(60):
        vd.rectangle([i, i, W // 4 - i, H // 4 - i],
                     outline=int(46 * (i / 60) ** 2))
    vignette = vignette.resize((W, H)).filter(ImageFilter.GaussianBlur(60))
    vig_rgba = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    vig_rgba.putalpha(vignette)

    # 卡片出場時間（切換句起算，滑入 0.6s；首卡 1.1s 後滑入同 v7）
    card_start: dict[int, float] = {}
    for start, _end, line in timeline:
        card_start.setdefault(line["card"], start)

    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(narration),
         "-map", "0:v", "-map", "1:a",
         "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
         "-crf", "19", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-ar", "48000",
         "-shortest", "-movflags", "+faststart", str(out_mp4)],
        stdin=subprocess.PIPE)
    assert enc.stdin is not None
    card_cache: dict = {}
    sub_cache: dict = {}

    def warped_card(ci: int, slide_q: float, reveal_q: float):
        key = (ci, slide_q, reveal_q)
        if key not in card_cache:
            card = screen_card_image(plan["screen_cards"][ci], reveal_q)
            if slide_q < 1.0:
                off = int((1 - slide_q) * SW * 0.9)
                shifted = Image.new("RGB", (SW, SH), NAVY)
                shifted.paste(card, (off, 0))
                card = shifted
            card_cache[key] = card.transform((W, H), Image.PERSPECTIVE,
                                             coeffs, Image.BICUBIC)
            if len(card_cache) > 40:
                card_cache.pop(next(iter(card_cache)))
        return card_cache[key]

    # 逐字幕塊排動作：滑手機只在切卡瞬間短暫出現，其餘正視講述輪替
    segments = gesture_schedule(timeline)
    for s0, e0, g0, _ln in segments:
        print(f"[laomo] action {s0:7.2f}-{e0:7.2f} {g0}", flush=True)

    clip_pos: dict[str, float] = {}
    frame_bytes = 1216 * 672 * 3
    for start, end, gesture, line in segments:
        dur = end - start
        if dur <= 0:
            continue
        clip, cs, ce, _o = gesture_clip(gesture, plan["outfit"])
        clip_path = clips_dir / f"{clip}.mp4"
        if not clip_path.exists():
            raise FileNotFoundError(f"片段庫缺檔：{clip_path}")
        pos = clip_pos.get(gesture, cs)
        if pos + dur > ce:
            pos = cs
        if gesture == "settle" and dur >= 1.5:
            pos = cs  # 結尾正視段從片段起點播，不接停頓段進度
        clip_pos[gesture] = pos + dur
        speed = 0.75 if gesture == "think_down" else 1.0
        vf = f"fps={FPS},scale=1216:672" + (f",setpts=PTS/{speed}" if speed != 1 else "")
        dec = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-stream_loop", "-1",
             "-ss", str(pos), "-t", str(dur * speed + 0.5),
             "-i", str(clip_path), "-vf", vf,
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE)
        assert dec.stdout is not None
        # 字幕＝本塊文字（逐塊合成、時間軸實測對齊，不按字數估算）
        chunks = [line["text"]]
        bounds = [(start, end)]
        ci = line["card"]
        last = None
        for k in range(int(round(dur * FPS))):
            raw = dec.stdout.read(frame_bytes)
            if len(raw) >= frame_bytes:
                last = raw
            if last is None:
                break
            t_now = start + k / FPS
            local = t_now - card_start[ci]
            slide = min(1.0, max(0.0, (local - 0.2) / 0.6))
            slide = slide * slide * (3 - 2 * slide)
            # 逐項揭示 ≤2s（Mo 2026-12-16）：滑入後 1.6s smoothstep
            # 逐項出現＋數字 count-up，不再 6 秒慢慢浮現。
            _rp = min(1.0, max(0.0, (local - 0.5) / 1.6))
            reveal = _rp * _rp * (3 - 2 * _rp)
            native = _clean_chair(Image.frombytes("RGB", (1216, 672), last))
            original = native.resize((W, H), Image.BILINEAR)
            frame = original.copy()
            card_img = warped_card(ci, round(slide * 10) / 10,
                                   round(reveal * 16) / 16)
            frame.paste(card_img.crop(SCREEN_BBOX), SCREEN_BBOX[:2],
                        screen_mask.crop(SCREEN_BBOX))
            frame = _person_over_screen(frame, original, screen_mask).convert("RGBA")
            frame.alpha_composite(vig_rgba)
            sub_text = chunks[-1]
            for (a, b), chunk in zip(bounds, chunks):
                if a <= t_now < b:
                    sub_text = chunk
                    break
            if sub_text not in sub_cache:
                sub_cache[sub_text] = subtitle_image(sub_text)
            frame.alpha_composite(sub_cache[sub_text])
            if t_now > total - 0.8:  # 結尾輕淡出，接片尾不硬切
                f = max(0.0, (total - t_now) / 0.8)
                frame = Image.blend(Image.new("RGBA", (W, H), (0, 0, 0, 255)),
                                    frame, f)
            enc.stdin.write(frame.convert("RGB").tobytes())
        dec.kill()
        dec.wait()
        print(f"[laomo] seg {gesture} card={ci} {dur:.2f}s", flush=True)
    enc.stdin.close()
    if enc.wait() != 0:
        raise RuntimeError("ffmpeg 編碼老莫段失敗")


def main() -> int:
    ap = argparse.ArgumentParser(description="老莫段產生器")
    ap.add_argument("--input", required=True, help="laomo JSON 路徑")
    ap.add_argument("--out", default="laomo_segment.mp4")
    ap.add_argument("--clips-dir", default="assets/laomo/clips")
    ap.add_argument("--work-dir", default=".laomo_work")
    ap.add_argument("--tts", choices=["auto", "azure", "gtts", "silent"],
                    default="auto",
                    help="auto=Azure 優先、gTTS 備援；silent=CI 煙霧測試")
    ap.add_argument("--test-mode", action="store_true",
                    help="測試模式：預設不用 Azure（額度紀律）")
    ap.add_argument("--use-azure", action="store_true",
                    help="test mode 下明確指定用 Azure")
    ap.add_argument("--dry-run", action="store_true",
                    help="只驗證 JSON 並印出 plan，不合成")
    args = ap.parse_args()

    spec = json.loads(Path(args.input).read_text(encoding="utf-8"))
    plan = normalize_spec(spec)
    print("[laomo] plan outfit=%s pitch=%.2f voice=%s lines=%d cards=%d"
          % (plan["outfit"], plan["pitch"], plan["voice"],
             len(plan["lines"]), len(plan["screen_cards"])))
    for i, ln in enumerate(plan["lines"]):
        print(f"[laomo] line{i} card={ln['card']} gesture={ln['gesture']} "
              f"pause={ln['pause_after']:.2f} text={ln['text']}")
    if args.dry_run:
        print(json.dumps(plan, ensure_ascii=False, indent=1))
        return 0

    mode = args.tts
    if mode == "auto" and args.test_mode and not args.use_azure:
        mode = "gtts"
        print("[laomo] test mode 預設不用 Azure，改 gTTS（--use-azure 可開啟）")
    result = TtsResult()
    work = Path(args.work_dir)
    narration, timeline, total = build_audio(plan, mode, work, result)
    out_mp4 = Path(args.out)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    render_video(plan, timeline, total, narration,
                 Path(args.clips_dir), out_mp4)
    report = {
        "out": str(out_mp4), "duration_s": round(dur_of(out_mp4), 2),
        "width": W, "height": H, "fps": FPS, "outfit": plan["outfit"],
        "pitch": plan["pitch"], "voice": plan["voice"], "tts_mode": mode,
        "azure_chars": result.azure_chars, "gtts_chars": result.gtts_chars,
        "silent_chars": result.silent_chars,
        "engines": sorted(set(result.engines)),
        "lines": len(plan["lines"]),
    }
    Path(str(out_mp4) + ".report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("[laomo] done " + json.dumps(report, ensure_ascii=False))
    print(f"[laomo] Azure 用量記帳：{result.azure_chars} 字"
          f"（gTTS {result.gtts_chars} 字、silent {result.silent_chars} 字）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
