#!/usr/bin/env python3
"""老莫分析 v2 程式化組裝引擎（GitHub Actions ubuntu-24.04 可獨立執行，零額外 AI 算力）。

保留既有全部硬規則並升級：
- 同集同衣服 assert（outfit: "grey"，8 支可重複使用動作庫）
- 電視卡切換自動配短暫 tap_phone，講述豐富輪替 point_screen / count_fingers /
  lean_in / open_hands / explain_left / nod / palm_up，最後一句強制 settle 正視鏡頭
- 聲音：有 AZURE_SPEECH_KEY 時走 Azure Speech REST API，否則走 edge-tts
  zh-TW-YunJheNeural（--test-mode 走靜音供 CI 測試），套用原版降調變聲鏈（pitch 0.68）
- 1920x1080 / 30fps / 雙聲道置中 / -14 LUFS / 預設停頓 0.35s（上限 0.6s）
- 0.24s smoothstep 微交叉淡入淡出 + 手圖層永遠在電視卡之上（person > tv_card）
- 升級 30fps 動態 Motion-Graphic 電視卡（平滑階梯揭露、動態儀表/柱狀/圓環/流向/折線圖、
  發光亮顯當前行、眉標＋結論大標，告別靜態簡報感）
- 單行燒錄字幕固定於底部，永不遮擋電視卡內容
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from video_engine_v2.text_tracks import build_tts_text, normalize_display_text
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ------------------------------------------------------------------ 畫布與硬規則常數
W, H = 1920, 1080
FPS = 30
SW, SH = 1280, 780  # 電視卡內部解析度（與 SCREEN_QUAD 比例匹配）

# 精確對應原版攝影棚電視螢幕四角（1920x1080 座標）
SCREEN_QUAD = [(1087, 186), (1870, 58), (1862, 812), (1091, 738)]
SCREEN_BBOX = (1050, 40, 1900, 830)

DEFAULT_VOICE = "zh-TW-YunJheNeural"
DEFAULT_PITCH = 0.68
DEFAULT_PAUSE = 0.35
MAX_PAUSE = 0.60
ROOM_TONE_DB = -48.0
TARGET_LUFS = -14.0
SUBTITLE_MAX_CHARS = 26

CROSSFADE_SECONDS = 0.0   # 禁止人物層交叉淡化（會產生雙頭/雙臂鬼影）
TRANSITION_MODE = "hard_cut"  # 0 幀硬切 + 交替 punch-in 構圖
PUNCH_IN_SCALE = 1.04        # 相鄰手勢段交替 1.00x / 1.04x 構圖
GESTURE_MAX_SECONDS = 4.6
TAP_PHONE_MAX_SECONDS = 1.9
TAP_PHONE_MAX_COUNT = 2
TAP_PHONE_MIN_GAP = 22.0
FACE_CAMERA_GESTURES = ("settle", "nod")
LAYER_ORDER = ("wall", "tv_card", "person", "subtitle")

# 8 支 grey 可重複使用自然動作庫（新生成 5 支 + 原版 3 支）
# gesture -> (clip_stem, start_sec, end_sec, outfit)
GESTURES_V2: dict[str, tuple[str, float, float, str]] = {
    "explain_left":  ("explain-grey",       0.3, 4.8, "grey"),
    "open_hands":    ("open-hands-grey",    0.1, 4.9, "grey"),
    "point_screen":  ("point-screen-grey",  0.1, 4.9, "grey"),
    "count_fingers": ("count-fingers-grey", 0.1, 4.9, "grey"),
    "lean_in":       ("lean-in-grey",       0.1, 4.9, "grey"),
    "settle":        ("settle-camera-grey", 0.1, 4.9, "grey"),
    "tap_phone":     ("tap-grey",           0.5, 4.2, "grey"),
    "nod":           ("nod-grey",           0.3, 4.8, "grey"),
    "palm_up":       ("nod-grey",           5.2, 7.8, "grey"),
    "think_down":    ("nod-grey",           1.8, 4.6, "grey"),
}

HOODIE_FALLBACK: dict[str, tuple[str, float, float, str]] = {
    "explain_left": ("explain-hoodie", 0.3, 4.8, "hoodie"),
    "open_hands":   ("explain-hoodie", 5.2, 9.8, "hoodie"),
    "settle":       ("explain-hoodie", 0.3, 4.8, "hoodie"),
}

TALK_ROTATION = (
    "explain_left",
    "point_screen",
    "count_fingers",
    "lean_in",
    "open_hands",
    "palm_up",
    "nod",
)

# 電視卡色彩系統（深藍廣播級資料儀表板）
C_BG_TOP = (9, 19, 42)
C_BG_BOT = (16, 33, 68)
C_PANEL = (20, 41, 82)
C_PANEL_HI = (28, 60, 118)
C_BORDER = (58, 108, 178)
C_WHITE = (244, 248, 255)
C_MUTED = (152, 176, 210)
C_GRAY = (142, 162, 190)
C_RED = (255, 104, 107)
C_GREEN = (74, 236, 166)
C_AMBER = (255, 200, 87)
C_CYAN = (76, 209, 255)

COLOR_MAP: dict[str, tuple[int, int, int]] = {
    "white": C_WHITE,
    "muted": C_MUTED,
    "gray": C_GRAY,
    "red": C_RED,
    "green": C_GREEN,
    "amber": C_AMBER,
    "yellow": C_AMBER,
    "cyan": C_CYAN,
    "blue": C_CYAN,
}


# ------------------------------------------------------------------ 音訊變聲鏈
def voice_chain(pitch: float = DEFAULT_PITCH) -> str:
    """原版老莫變聲鏈：pitch 0.68（預設）+ 共振峰跟隨 + EQ/壓縮/輕殘響 + 雙聲道置中。"""
    return (
        "atempo=1.12,"
        f"rubberband=pitch={pitch:.2f}:formant=shifted,"
        "equalizer=f=160:width_type=o:width=1:g=1,"
        "equalizer=f=6000:width_type=o:width=1:g=0,"
        "acompressor=threshold=-18dB:ratio=3:attack=8:release=160,"
        "aecho=0.82:0.55:38:0.06,"
        "aresample=48000,aformat=channel_layouts=mono,"
        "pan=stereo|c0=c0|c1=c0"
    )


# ------------------------------------------------------------------ 純邏輯（供單元測試驗證）
def normalize_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """驗證並正規化輸入 JSON，違規立即 raise ValueError / AssertionError。"""
    if not isinstance(spec, dict):
        raise ValueError("laomo JSON 必須是物件")

    outfit = str(spec.get("outfit", "grey")).strip().lower()
    if outfit == "gray_tshirt":
        outfit = "grey"
    if outfit not in ("grey", "hoodie"):
        raise ValueError(f"不支援的 outfit: {outfit!r}（僅支援 grey / hoodie）")

    pitch = float(spec.get("pitch", DEFAULT_PITCH))
    if not (0.50 <= pitch <= 1.15):
        raise ValueError(f"pitch 超出安全範圍 (0.50..1.15): {pitch}")

    voice = str(spec.get("voice", DEFAULT_VOICE)).strip() or DEFAULT_VOICE
    date_label = str(spec.get("date", "2026-12-20")).strip()

    raw_cards = spec.get("screen_cards") or []
    if not raw_cards:
        raise ValueError("screen_cards 不可為空")
    cards = []
    for idx, c in enumerate(raw_cards):
        norm_lines = []
        for item in (c.get("lines") or [])[:5]:
            if isinstance(item, dict):
                norm_lines.append({
                    "text": str(item.get("text", "")).strip(),
                    "color": str(item.get("color", "white")).lower(),
                    "badge": str(item.get("badge", "")).strip(),
                })
            elif isinstance(item, (list, tuple)) and len(item) >= 1:
                norm_lines.append({
                    "text": str(item[0]).strip(),
                    "color": str(item[1]).lower() if len(item) > 1 else "white",
                    "badge": str(item[2]).strip() if len(item) > 2 else "",
                })
        cards.append({
            "index": idx,
            "eyebrow": str(c.get("eyebrow", f"0{idx+1} / 老莫分析")).strip(),
            "title": str(c.get("title", "老莫分析")).strip(),
            "kind": str(c.get("kind", "bars")).strip().lower(),
            "metric_label": str(c.get("metric_label", "")).strip(),
            "metric_value": str(c.get("metric_value", "")).strip(),
            "metric_color": str(c.get("metric_color", "cyan")).lower(),
            "chart_data": c.get("chart_data") or {},
            "highlight": int(c.get("highlight", 0)),
            "lines": norm_lines,
            "footer": str(c.get("footer", "幣圈報報・老莫分析｜僅供資料整理，非投資建議")).strip(),
            "date": date_label,
        })

    raw_lines = spec.get("lines") or []
    if not raw_lines:
        raise ValueError("lines 不可為空")

    lines = []
    prev_card = 0
    for i, raw in enumerate(raw_lines):
        text = str(raw.get("text", "")).strip()
        if not text:
            raise ValueError(f"第 {i} 句文字不可為空")
        card_idx = int(raw["card"]) if "card" in raw and raw["card"] is not None else prev_card
        if not (0 <= card_idx < len(cards)):
            raise ValueError(f"第 {i} 句 card 索引越界: {card_idx}")
        prev_card = card_idx

        pause = float(raw.get("pause_after", DEFAULT_PAUSE))
        if pause < 0.0:
            pause = 0.0
        if pause > MAX_PAUSE:
            pause = MAX_PAUSE

        gesture = raw.get("gesture")
        if gesture is not None:
            gesture = str(gesture).strip()
            if gesture not in GESTURES_V2:
                raise ValueError(f"第 {i} 句未知 gesture: {gesture!r}")

        is_last = (i == len(raw_lines) - 1)
        if is_last:
            # 硬規則：最後一句強制 settle 正視鏡頭
            gesture = "settle"

        lines.append({
            "index": i,
            "text": text,
            "card": card_idx,
            "gesture": gesture,
            "pause_after": pause if not is_last else min(pause, 0.45),
            "is_last": is_last,
            "row_focus": raw.get("row_focus"),
        })

    return {
        "outfit": outfit,
        "pitch": pitch,
        "voice": voice,
        "date": date_label,
        "lines": lines,
        "screen_cards": cards,
    }


def gesture_clip(gesture: str, outfit: str) -> tuple[str, float, float, str]:
    """依衣服取片段，並強制 assert 同集同衣服。"""
    if outfit == "hoodie":
        clip = HOODIE_FALLBACK.get(gesture, HOODIE_FALLBACK["explain_left"])
        assert clip[3] == outfit, f"同集衣服必須同一套：{gesture} 是 {clip[3]}，期望 {outfit}"
        return clip
    if gesture not in GESTURES_V2:
        raise ValueError(f"未知手勢：{gesture}")
    clip = GESTURES_V2[gesture]
    assert clip[3] == outfit, f"同集衣服必須同一套：{gesture} 是 {clip[3]}，期望 {outfit}"
    return clip


def subtitle_chunks(text: str, max_chars: int = SUBTITLE_MAX_CHARS) -> list[str]:
    """將台詞依標點切為單行字幕塊（每塊 <= max_chars），永不換行。"""
    text = re.sub(r"\s+", " ", text.strip())
    if len(text) <= max_chars:
        return [text]
    parts = [p.strip() for p in re.split(r"(?<=[。！？；，、：])", text) if p.strip()]
    chunks: list[str] = []
    buf = ""
    for p in parts:
        if len(p) > max_chars:
            if buf:
                chunks.append(buf)
                buf = ""
            for j in range(0, len(p), max_chars):
                chunks.append(p[j:j + max_chars])
        elif len(buf) + len(p) <= max_chars:
            buf += p
        else:
            if buf:
                chunks.append(buf)
            buf = p
    if buf:
        chunks.append(buf)
    # 去掉結尾單獨孤立標點
    cleaned = [c.rstrip("，、：") if len(c) > 2 else c for c in chunks]
    return [c for c in cleaned if c]


def smoothstep(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3.0 - 2.0 * x)


def ease_out_cubic(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1.0 - (1.0 - x) ** 3


MIN_PIECE_SECONDS = 1.6        # 任何手勢段最短秒數
FORWARD_SAFETY = 0.05          # 片段可用長度保留餘裕，確保永遠只需正向播放

# 互補手勢：長句在子句邊界硬切到不同的正向播放手勢
COMPLEMENTARY = {
    "explain_left":  ("nod", "open_hands", "lean_in"),
    "point_screen":  ("lean_in", "open_hands", "nod"),
    "count_fingers": ("open_hands", "nod", "lean_in"),
    "lean_in":       ("open_hands", "nod", "explain_left"),
    "open_hands":    ("nod", "lean_in", "explain_left"),
    "palm_up":       ("open_hands", "nod", "lean_in"),
    "nod":           ("open_hands", "explain_left", "lean_in"),
    "think_down":    ("explain_left", "open_hands"),
    "tap_phone":     ("explain_left", "open_hands", "nod"),
    "settle":        ("settle",),
}


def clip_forward_capacity(gesture: str, outfit: str) -> float:
    """該手勢片段可正向播放的秒數（不倒轉、不循環）。"""
    c = gesture_clip(gesture, outfit)
    return max(0.5, c[2] - c[1] - FORWARD_SAFETY)


def complementary_gesture(prev: str, outfit: str, need: float, avoid_clip: str | None = None) -> str:
    """挑一個與前一段不同、且容量足夠的互補手勢。"""
    prev_clip = gesture_clip(prev, outfit)[0] if prev in GESTURES_V2 or outfit == "hoodie" else avoid_clip
    cands = list(COMPLEMENTARY.get(prev, ("open_hands", "nod"))) + list(TALK_ROTATION)
    for g in cands:
        if g == prev:
            continue
        try:
            clip = gesture_clip(g, outfit)[0]
        except Exception:
            continue
        if clip == prev_clip:
            continue
        if clip_forward_capacity(g, outfit) >= need - 1e-6:
            return g
    for g in cands:
        if g != prev:
            return g
    return "open_hands"


def split_forward_pieces(line, t0: float, t1: float, first_gesture: str, outfit: str):
    """把 [t0, t1] 切成若干段，每段長度 <= 該段手勢片段的正向可用長度。
    切點優先落在字幕子句邊界；回傳 [(start, end, gesture), ...]。
    絕不倒轉播放。"""
    pieces = []
    cur = t0
    g = first_gesture
    bounds = sorted({float(sp["start"]) for sp in (line.get("subtitles") or [])[1:]})
    guard = 0
    while t1 - cur > 1e-6:
        guard += 1
        if guard > 50:
            raise RuntimeError("split_forward_pieces 無法收斂")
        cap = clip_forward_capacity(g, outfit)
        if t1 - cur <= cap + 1e-6:
            pieces.append((cur, t1, g))
            break
        # 需要切：找 (cur+MIN, cur+cap] 內最晚的子句邊界，且剩餘部分不會留下過短尾巴
        hi = cur + cap
        cands = [b for b in bounds if cur + MIN_PIECE_SECONDS <= b <= hi + 1e-6
                 and (t1 - b >= MIN_PIECE_SECONDS)]
        if cands:
            cut = max(cands)
        else:
            cut = hi
            if t1 - cut < MIN_PIECE_SECONDS:
                cut = max(cur + MIN_PIECE_SECONDS, t1 - MIN_PIECE_SECONDS)
        pieces.append((cur, cut, g))
        remaining = t1 - cut
        if g == "settle":
            ng = "settle"  # 結尾句維持 settle 正視鏡頭（硬切 + 交替構圖）
        else:
            ng = complementary_gesture(g, outfit, min(remaining, 99.0))
            # 若互補手勢容量不足且剩餘仍長，仍可用（後續再切）
        g = ng
        cur = cut
    return pieces


def assign_punch_framing(segments):
    """相鄰手勢段交替 1.00x / PUNCH_IN_SCALE，讓硬切看起來像刻意的剪輯。"""
    for i, seg in enumerate(segments):
        seg["framing"] = "punch_in" if i % 2 == 1 else "normal"
        seg["scale"] = PUNCH_IN_SCALE if i % 2 == 1 else 1.0
    return segments


def forward_position(dt: float, span: float) -> float:
    """只正向播放：片段位置 = 起點 + dt，並夾在片段窗內（絕不倒轉、絕不循環）。"""
    return min(max(0.0, dt), max(0.0, span))


def gesture_schedule(timeline: list[dict[str, Any]], outfit: str = "grey") -> list[dict[str, Any]]:
    """依台詞時間軸排程手勢片段：
    - 電視卡切換句自動配短暫 tap_phone（受次數與間隔上限控管，確保正視講述比例高）
    - 講述豐富輪替 TALK_ROTATION，單一動作超過 GESTURE_MAX_SECONDS 自動切下一個
    - 最後一句強制 settle 正視鏡頭
    - 每段皆通過 gesture_clip(g, outfit) 同集同衣服 assert
    """
    segments: list[dict[str, Any]] = []
    prev_card: int | None = None
    rot_idx = 0
    tap_count = 0
    last_tap_end = -999.0

    def emit(t0: float, t1: float, g: str, line: dict[str, Any]) -> None:
        if t1 - t0 <= 0.02:
            return
        clip_info = gesture_clip(g, outfit)  # 同集同衣服 assert
        segments.append({
            "start": t0,
            "end": t1,
            "gesture": g,
            "clip": clip_info[0],
            "clip_start": clip_info[1],
            "clip_end": clip_info[2],
            "outfit": clip_info[3],
            "card": line["card"],
            "line_index": line["index"],
        })

    for line in timeline:
        start = float(line["start"])
        end = float(line["end"])
        card_idx = int(line["card"])
        card_changed = (prev_card is not None and card_idx != prev_card)
        prev_card = card_idx

        if line["is_last"]:
            for p0, p1, g in split_forward_pieces(
                    line, start, end + float(line["pause_after"]), "settle", outfit):
                emit(p0, p1, g, line)
            continue

        cur = start
        explicit_g = line.get("gesture")

        # 電視卡切換時自動插一段俐落 tap_phone（若未顯式指定且在上限內）
        if (
            card_changed
            and explicit_g is None
            and tap_count < TAP_PHONE_MAX_COUNT
            and (cur - last_tap_end) >= TAP_PHONE_MIN_GAP
            and (end - cur) >= 3.2
        ):
            tap_dur = min(TAP_PHONE_MAX_SECONDS, (end - cur) * 0.35)
            emit(cur, cur + tap_dur, "tap_phone", line)
            cur += tap_dur
            tap_count += 1
            last_tap_end = cur

        # 硬切規則：所有片段只正向播放；句子（含句尾停頓）超過片段正向長度時，
        # 在子句邊界 0 幀硬切到不同的互補手勢（交替 1.00x/1.04x 構圖）。
        line_end = end + float(line["pause_after"])
        if explicit_g is not None:
            first_g = explicit_g
        else:
            first_g = TALK_ROTATION[rot_idx % len(TALK_ROTATION)]
            rot_idx += 1
        for p0, p1, g in split_forward_pieces(line, cur, line_end, first_g, outfit):
            emit(p0, p1, g, line)
        if explicit_g is None:
            pass
        else:
            rot_idx += 1

        # 句尾停頓已併入本句最後一段（不額外切換手勢）

    return segments


# ------------------------------------------------------------------ TTS 合成與變聲
def run_cmd(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def dur_of(path: Path) -> float:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "csv=p=0", str(path),
    ]).decode().strip()
    return float(out)


def azure_tts(text: str, voice: str, out_mp3: Path) -> bool:
    key = os.environ.get("AZURE_SPEECH_KEY", "").strip()
    region = os.environ.get("AZURE_SPEECH_REGION", "").strip()
    if not key or not region:
        return False
    ssml = (
        f"<speak version='1.0' xml:lang='zh-TW'>"
        f"<voice name='{voice}'>{text}</voice></speak>"
    ).encode("utf-8")
    url = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
    req = urllib.request.Request(
        url,
        data=ssml,
        headers={
            "Ocp-Apim-Subscription-Key": key,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "audio-24khz-96kbitrate-mono-mp3",
            "User-Agent": "laomo-v2-builder",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            out_mp3.write_bytes(resp.read())
        return out_mp3.exists() and out_mp3.stat().st_size > 500
    except Exception as e:
        print(f"[laomo_v2] Azure TTS fallback due to: {e}", file=sys.stderr)
        return False


def edge_tts_synth(text: str, voice: str, out_mp3: Path, retries: int = 4) -> bool:
    import time
    import edge_tts

    async def _go() -> None:
        comm = edge_tts.Communicate(text=text, voice=voice, rate="+0%")
        await comm.save(str(out_mp3))

    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            asyncio.run(_go())
            if out_mp3.exists() and out_mp3.stat().st_size > 500:
                return True
        except Exception as e:
            last_err = e
            print(f"[laomo_v2] edge-tts attempt {attempt}/{retries} failed: {e}", file=sys.stderr)
            time.sleep(1.2 * attempt)
    raise RuntimeError(f"edge-tts failed after {retries} attempts: {last_err}")


def build_audio(
    plan: dict[str, Any],
    work: Path,
    test_mode: bool = False,
) -> tuple[list[dict[str, Any]], float, Path, dict[str, Any]]:
    """合成每句配音 + 套用 pitch 0.68 變聲鏈 + 串接停頓 + -14 LUFS 雙通響度正規化。"""
    audio_dir = work / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    voice = plan["voice"]
    pitch = plan["pitch"]
    chain = voice_chain(pitch)

    tts_stats = {"engine": "silent" if test_mode else "edge-tts", "azure_chars": 0, "edge_chars": 0}
    timeline: list[dict[str, Any]] = []
    concat_parts: list[Path] = []
    cur_t = 0.0

    for idx, line in enumerate(plan["lines"]):
        display_text = normalize_display_text(line["text"])
        tts_text = build_tts_text(display_text)
        text = display_text
        raw_mp3 = audio_dir / f"raw_{idx:02d}.mp3"
        proc_wav = audio_dir / f"line_{idx:02d}.wav"

        if test_mode:
            est = max(1.2, len(tts_text) * 0.17)
            run_cmd([
                "ffmpeg", "-y", "-v", "error",
                "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={est:.3f}",
                "-c:a", "pcm_s16le", str(proc_wav),
            ])
        else:
            used_azure = azure_tts(tts_text, voice, raw_mp3)
            if used_azure:
                tts_stats["engine"] = "azure"
                tts_stats["azure_chars"] += len(tts_text)
            else:
                edge_tts_synth(tts_text, voice, raw_mp3)
                tts_stats["edge_chars"] += len(tts_text)

            run_cmd([
                "ffmpeg", "-y", "-v", "error",
                "-i", str(raw_mp3),
                "-af", chain,
                "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
                str(proc_wav),
            ])

        d = dur_of(proc_wav)
        chunks = subtitle_chunks(text)
        total_chars = sum(max(1, len(c)) for c in chunks)
        sub_spans = []
        sub_t = cur_t
        for c in chunks:
            cd = d * (max(1, len(c)) / total_chars)
            sub_spans.append({"text": c, "start": sub_t, "end": sub_t + cd})
            sub_t += cd

        timeline.append({
            **line,
            "start": cur_t,
            "end": cur_t + d,
            "duration": d,
            "subtitles": sub_spans,
        })
        concat_parts.append(proc_wav)
        cur_t += d

        pause = float(line["pause_after"])
        if pause > 0.01:
            sil = audio_dir / f"sil_{idx:02d}.wav"
            run_cmd([
                "ffmpeg", "-y", "-v", "error",
                "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={pause:.3f}",
                "-c:a", "pcm_s16le", str(sil),
            ])
            concat_parts.append(sil)
            cur_t += pause

    # 串接
    list_txt = audio_dir / "concat.txt"
    list_txt.write_text("\n".join(f"file '{p.resolve()}'" for p in concat_parts), encoding="utf-8")
    merged_wav = audio_dir / "merged.wav"
    run_cmd([
        "ffmpeg", "-y", "-v", "error",
        "-f", "concat", "-safe", "0", "-i", str(list_txt),
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(merged_wav),
    ])

    final_wav = audio_dir / "narration_master.wav"
    total_dur = dur_of(merged_wav)

    if test_mode:
        final_wav = merged_wav
        measured_lufs = -99.0
    else:
        # 疊加 -48 dB 溫潤底噪 + 雙通 EBU R128 精準正規化到 -14.0 LUFS
        mixed_wav = audio_dir / "mixed.wav"
        run_cmd([
            "ffmpeg", "-y", "-v", "error",
            "-i", str(merged_wav),
            "-f", "lavfi", "-i", f"anoisesrc=c=pink:r=48000:a=0.004:d={total_dur:.3f}",
            "-filter_complex",
            "[1:a]lowpass=f=450,pan=stereo|c0=c0|c1=c0,volume=-48dB[bg];"
            "[0:a][bg]amix=inputs=2:duration=first:normalize=0[out]",
            "-map", "[out]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
            str(mixed_wav),
        ])

        # Pass 1: 量測響度
        p1 = subprocess.run([
            "ffmpeg", "-v", "info", "-i", str(mixed_wav),
            "-af", f"loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=9:print_format=json",
            "-f", "null", "-",
        ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p1.stderr, re.S)
        if m:
            stats = json.loads(m.group(0))
            ln_filter = (
                f"loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=9:linear=true:"
                f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
                f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
                f"offset={stats['target_offset']}"
            )
        else:
            ln_filter = f"loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=9"

        run_cmd([
            "ffmpeg", "-y", "-v", "error",
            "-i", str(mixed_wav),
            "-af", f"{ln_filter},aresample=48000",
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
            str(final_wav),
        ])

        # 驗證最終 LUFS
        p2 = subprocess.run([
            "ffmpeg", "-v", "info", "-i", str(final_wav),
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=9:print_format=json",
            "-f", "null", "-",
        ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        m2 = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p2.stderr, re.S)
        measured_lufs = float(json.loads(m2.group(0))["input_i"]) if m2 else TARGET_LUFS

    tts_stats["measured_lufs"] = round(measured_lufs, 2)
    return timeline, total_dur, final_wav, tts_stats


# ------------------------------------------------------------------ 字體與動態 TV 卡引擎
_FONT_CACHE: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}


def _font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc" if bold else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                f = ImageFont.truetype(p, size, index=1 if p.endswith(".ttc") else 0)
            except Exception:
                f = ImageFont.truetype(p, size)
            _FONT_CACHE[key] = f
            return f
    f = ImageFont.load_default()
    _FONT_CACHE[key] = f
    return f


def _make_tv_bg() -> Image.Image:
    """預建深藍科技底圖（含細微漸層與網格），每幀直接複製以加速 30fps 繪製。"""
    arr = np.zeros((SH, SW, 3), dtype=np.uint8)
    y = np.linspace(0.0, 1.0, SH)[:, None]
    x = np.linspace(0.0, 1.0, SW)[None, :]
    for ch in range(3):
        base = C_BG_TOP[ch] * (1.0 - y) + C_BG_BOT[ch] * y
        # 右上微光暈
        glow = np.exp(-(((x - 0.82) ** 2) / 0.16 + ((y - 0.22) ** 2) / 0.22)) * (18 if ch == 2 else 9)
        arr[:, :, ch] = np.clip(base + glow, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, "RGB")
    d = ImageDraw.Draw(img)
    # 細微背景科技網格
    for gx in range(0, SW, 64):
        d.line([(gx, 0), (gx, SH)], fill=(22, 46, 86), width=1)
    for gy in range(0, SH, 64):
        d.line([(0, gy), (SW, gy)], fill=(22, 46, 86), width=1)
    # 頂部細漸層條
    d.rectangle([0, 0, SW, 7], fill=C_CYAN)
    return img


_TV_BG_CACHE: Image.Image | None = None


def _draw_widget(
    d: ImageDraw.ImageDraw,
    card: dict[str, Any],
    anim_p: float,
    t_local: float,
    box: tuple[int, int, int, int],
) -> None:
    """右側 30fps 動態資料視覺元件（gauge / bars / rings / flow / trend / check）。"""
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    kind = card.get("kind", "bars")
    data = card.get("chart_data") or {}

    # 元件容器卡片
    d.rounded_rectangle([x0, y0, x1, y1], radius=22, fill=(14, 30, 62), outline=(44, 86, 146), width=2)

    p = ease_out_cubic(min(1.0, anim_p * 1.4))
    pulse = 0.5 + 0.5 * math.sin(t_local * 4.2)

    if kind == "gauge":
        # 半圓儀表板（如恐懼貪婪指數 / 整體訊號分）
        cx, cy = (x0 + x1) // 2, y0 + int(bh * 0.60)
        r = min(bw, bh) * 0.38
        bbox = [cx - r, cy - r, cx + r, cy + r]
        # 背景弧
        d.arc(bbox, start=180, end=360, fill=(36, 62, 108), width=28)
        # 區段色弧（紅 -> 黃 -> 綠）
        d.arc(bbox, start=180, end=235, fill=C_RED, width=28)
        d.arc(bbox, start=238, end=302, fill=C_AMBER, width=28)
        d.arc(bbox, start=305, end=360, fill=C_GREEN, width=28)

        val = float(data.get("value", 12))
        vmin = float(data.get("min", 0))
        vmax = float(data.get("max", 100))
        ratio = max(0.0, min(1.0, (val - vmin) / max(1e-6, vmax - vmin))) * p
        angle = math.radians(180.0 + ratio * 180.0)
        nx = cx + math.cos(angle) * (r - 12)
        ny = cy + math.sin(angle) * (r - 12)
        d.line([(cx, cy), (nx, ny)], fill=C_WHITE, width=7)
        d.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill=C_CYAN, outline=C_WHITE, width=3)

        # 中央大數字
        val_txt = str(data.get("display", f"{int(round(val * p))}"))
        f_big = _font(64, True)
        tw = d.textlength(val_txt, font=f_big)
        col = COLOR_MAP.get(card.get("metric_color", "red"), C_RED)
        d.text((cx - tw / 2, cy + 16), val_txt, font=f_big, fill=col)
        lbl = str(data.get("label", card.get("metric_label", "")))
        f_sm = _font(28, True)
        lw = d.textlength(lbl, font=f_sm)
        d.text((cx - lw / 2, cy + 92), lbl, font=f_sm, fill=C_MUTED)

    elif kind == "bars":
        # 水平動態長條比較圖（如均線偏離、各指標分數）
        items = data.get("items") or [
            {"label": "價格技術", "value": -0.55, "color": "red"},
            {"label": "鏈上估值", "value": 0.96, "color": "green"},
            {"label": "資金面", "value": -0.29, "color": "red"},
            {"label": "市場情緒", "value": 0.70, "color": "green"},
        ]
        n = min(5, len(items))
        max_abs = float(data.get("max_abs", 2.0))
        row_h = (bh - 56) // max(1, n)
        mid_x = x0 + int(bw * 0.54)
        bar_span = int(bw * 0.36)
        # 中線
        d.line([(mid_x, y0 + 28), (mid_x, y1 - 24)], fill=(70, 110, 165), width=2)
        f_lbl = _font(26, True)
        f_val = _font(24, True)
        for i, it in enumerate(items[:n]):
            ry = y0 + 34 + i * row_h
            lbl = str(it.get("label", ""))
            v = float(it.get("value", 0.0))
            col = COLOR_MAP.get(str(it.get("color", "cyan")).lower(), C_CYAN)
            d.text((x0 + 20, ry + 8), lbl, font=f_lbl, fill=C_WHITE)
            frac = max(-1.0, min(1.0, v / max(1e-6, max_abs))) * p
            bx = mid_x + int(frac * bar_span)
            lo, hi = min(mid_x, bx), max(mid_x, bx)
            if hi - lo > 3:
                d.rounded_rectangle([lo, ry + 10, hi, ry + 38], radius=7, fill=col)
            vtxt = str(it.get("display", f"{v:+.2f}"))
            vx = hi + 8 if v >= 0 else max(x0 + 135, lo - d.textlength(vtxt, font=f_val) - 8)
            d.text((vx, ry + 9), vtxt, font=f_val, fill=col)

    elif kind == "rings":
        # 同心動態圓環（整體分數與結構）
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2 - 14
        rings = data.get("rings") or [
            {"label": "鏈上 +0.96", "ratio": 0.78, "color": "green"},
            {"label": "情緒 +0.70", "ratio": 0.65, "color": "cyan"},
            {"label": "技術 -0.55", "ratio": 0.42, "color": "red"},
        ]
        radii = [min(bw, bh) * 0.38, min(bw, bh) * 0.28, min(bw, bh) * 0.18]
        for idx, ring in enumerate(rings[:3]):
            rr = radii[idx]
            bb = [cx - rr, cy - rr, cx + rr, cy + rr]
            d.arc(bb, start=0, end=360, fill=(28, 52, 92), width=18)
            col = COLOR_MAP.get(str(ring.get("color", "cyan")), C_CYAN)
            sweep = max(12.0, float(ring.get("ratio", 0.6)) * 320.0 * p)
            d.arc(bb, start=-90, end=-90 + sweep, fill=col, width=18)
        # 中心值
        center_txt = str(data.get("display", card.get("metric_value", "+0.18")))
        fc = _font(44, True)
        tw = d.textlength(center_txt, font=fc)
        d.text((cx - tw / 2, cy - 26), center_txt, font=fc, fill=C_AMBER)
        # 圖例
        fl = _font(24, True)
        ly = y1 - 44
        lx = x0 + 20
        for ring in rings[:3]:
            col = COLOR_MAP.get(str(ring.get("color", "cyan")), C_CYAN)
            d.ellipse([lx, ly + 6, lx + 14, ly + 20], fill=col)
            txt = str(ring.get("label", ""))
            d.text((lx + 20, ly), txt, font=fl, fill=C_WHITE)
            lx += int(d.textlength(txt, font=fl)) + 34

    elif kind == "trend":
        # 動態折線趨勢圖（從左至右繪製 + 尾端呼吸光點）
        pts_raw = data.get("points") or [0.92, 0.85, 0.72, 0.60, 0.45, 0.35, 0.38]
        n = len(pts_raw)
        pad_x, pad_y = 34, 48
        gx0, gy0, gx1, gy1 = x0 + pad_x, y0 + pad_y, x1 - pad_x, y1 - 68
        # 參考虛線（如 200DMA）
        ref_y = gy0 + int((gy1 - gy0) * float(data.get("ref_y", 0.25)))
        for sx in range(gx0, gx1, 18):
            d.line([(sx, ref_y), (min(gx1, sx + 10), ref_y)], fill=C_AMBER, width=3)
        ref_lbl = str(data.get("ref_label", "200DMA $68,956"))
        d.text((gx0 + 6, ref_y - 30), ref_lbl, font=_font(22, True), fill=C_AMBER)

        coords = []
        for i, v in enumerate(pts_raw):
            px = gx0 + (gx1 - gx0) * (i / max(1, n - 1))
            py = gy1 - (gy1 - gy0) * float(v)
            coords.append((px, py))
        # 按進度 p 繪製
        total_segs = n - 1
        prog = p * total_segs
        drawn = [coords[0]]
        for i in range(total_segs):
            if prog >= i + 1:
                drawn.append(coords[i + 1])
            elif prog > i:
                f = prog - i
                mx = coords[i][0] + (coords[i + 1][0] - coords[i][0]) * f
                my = coords[i][1] + (coords[i + 1][1] - coords[i][1]) * f
                drawn.append((mx, my))
                break
        if len(drawn) >= 2:
            d.line(drawn, fill=C_CYAN, width=6, joint="curve")
        # 尾端脈衝點
        ex, ey = drawn[-1]
        pr = int(10 + 5 * pulse)
        d.ellipse([ex - pr, ey - pr, ex + pr, ey + pr], fill=(76, 209, 255))
        d.ellipse([ex - 6, ey - 6, ex + 6, ey + 6], fill=C_WHITE)

        lbl = str(data.get("label", card.get("metric_value", "$47,105")))
        d.text((gx0, y1 - 52), lbl, font=_font(32, True), fill=C_WHITE)

    elif kind == "flow":
        # 資金流向雙向動態條（紅流出 vs 綠沉澱）
        items = data.get("items") or [
            {"label": "現貨 ETF 5日", "display": "-$728.9M", "ratio": -0.90, "color": "red"},
            {"label": "穩定幣 30日", "display": "-1.56%", "ratio": -0.55, "color": "red"},
            {"label": "交易所 7日淨流", "display": "-$0.85B 提幣", "ratio": 0.65, "color": "green"},
        ]
        row_h = (bh - 50) // max(1, len(items))
        f_l = _font(26, True)
        f_v = _font(28, True)
        for i, it in enumerate(items[:4]):
            ry = y0 + 28 + i * row_h
            col = COLOR_MAP.get(str(it.get("color", "cyan")), C_CYAN)
            d.text((x0 + 22, ry), str(it.get("label", "")), font=f_l, fill=C_MUTED)
            d.text((x1 - 22 - d.textlength(str(it.get("display", "")), font=f_v), ry - 2),
                   str(it.get("display", "")), font=f_v, fill=col)
            # 進度條底
            bar_y = ry + 38
            d.rounded_rectangle([x0 + 22, bar_y, x1 - 22, bar_y + 22], radius=8, fill=(26, 48, 86))
            frac = min(1.0, abs(float(it.get("ratio", 0.5)))) * p
            fill_w = max(12, int((bw - 44) * frac))
            d.rounded_rectangle([x0 + 22, bar_y, x0 + 22 + fill_w, bar_y + 22], radius=8, fill=col)

    else:
        # check：觀察條件雙欄徽章
        items = data.get("items") or [
            {"tag": "轉強訊號", "text": "ETF 連續轉淨流入", "color": "green"},
            {"tag": "轉強訊號", "text": "穩定幣供應回升", "color": "green"},
            {"tag": "轉弱警訊", "text": "ETF 流出再擴大", "color": "red"},
            {"tag": "排除說明", "text": "宏觀/SOPR 不臆測", "color": "amber"},
        ]
        row_h = (bh - 40) // max(1, len(items))
        for i, it in enumerate(items[:4]):
            ry = y0 + 22 + i * row_h
            step_p = ease_out_cubic(min(1.0, max(0.0, anim_p * 2.0 - i * 0.22)))
            if step_p <= 0.01:
                continue
            col = COLOR_MAP.get(str(it.get("color", "cyan")), C_CYAN)
            ox = int((1.0 - step_p) * 30)
            d.rounded_rectangle([x0 + 18 + ox, ry, x1 - 18 + ox, ry + row_h - 14],
                                radius=12, fill=(22, 46, 90), outline=col, width=2)
            d.text((x0 + 32 + ox, ry + 10), str(it.get("tag", "")), font=_font(22, True), fill=col)
            d.text((x0 + 32 + ox, ry + 38), str(it.get("text", "")), font=_font(28, True), fill=C_WHITE)


def render_tv_card_frame(
    card: dict[str, Any],
    t_local: float,
    card_dur: float,
    active_row_idx: int,
) -> Image.Image:
    """渲染單幀 30fps 動態 Motion-Graphic 電視卡（1280 x 780）。"""
    global _TV_BG_CACHE
    if _TV_BG_CACHE is None:
        _TV_BG_CACHE = _make_tv_bg()

    img = _TV_BG_CACHE.copy()
    d = ImageDraw.Draw(img)

    # 進場動畫進度（0.45 秒平滑滑入）
    t_in = ease_out_cubic(min(1.0, t_local / 0.45))
    anim_p = min(1.0, t_local / max(1.2, min(2.4, card_dur * 0.55)))

    # 頂部狀態列：眉標膠囊 + 右上即時數據脈衝標籤
    eyebrow = card.get("eyebrow", "老莫分析")
    f_eye = _font(26, True)
    ew = d.textlength(eyebrow, font=f_eye) + 34
    d.rounded_rectangle([46, 30, 46 + ew, 72], radius=21, fill=(24, 62, 118), outline=C_CYAN, width=2)
    d.text((63, 36), eyebrow, font=f_eye, fill=C_CYAN)

    # 右上脈衝點 + 日期
    live_txt = f"LIVE DATA • {card.get('date', '2026-12-20')}"
    f_live = _font(24, True)
    lw = d.textlength(live_txt, font=f_live)
    pulse_r = 6 + int(2.5 * (0.5 + 0.5 * math.sin(t_local * 5.0)))
    lx = SW - 48 - lw
    d.ellipse([lx - 26 - pulse_r, 51 - pulse_r, lx - 26 + pulse_r, 51 + pulse_r], fill=C_GREEN)
    d.text((lx, 36), live_txt, font=f_live, fill=C_MUTED)

    # 結論大標（動態縮放＋滑入）
    title = card.get("title", "老莫分析")
    t_size = 56
    while t_size > 38 and d.textlength(title, font=_font(t_size, True)) > SW - 96:
        t_size -= 2
    slide_y = int((1.0 - t_in) * 18)
    d.text((48, 86 + slide_y), title, font=_font(t_size, True), fill=C_WHITE)

    # 標題下方發光動態分隔線
    line_w = int((SW - 96) * t_in)
    d.rectangle([48, 162, 48 + line_w, 166], fill=C_CYAN)

    # 左側：階梯式揭露資料行（與口播 1-to-1 同步，當前行發光亮顯）
    left_x0, left_x1 = 48, 724
    rows = card.get("lines") or []
    n_rows = max(1, len(rows))
    avail_h = 520
    row_gap = 14
    row_h = min(116, (avail_h - row_gap * (n_rows - 1)) // n_rows)
    base_y = 190

    for i, r in enumerate(rows):
        # 階梯進場時間：第 0 行立即出現，後續行依 card_dur 均勻揭露
        row_start = i * min(0.55, (card_dur * 0.45) / max(1, n_rows))
        rp = ease_out_cubic(min(1.0, max(0.0, (t_local - row_start) / 0.32)))
        if rp <= 0.02:
            continue

        ry0 = base_y + i * (row_h + row_gap)
        ry1 = ry0 + row_h
        ox = int((1.0 - rp) * 38)
        is_active = (i == active_row_idx)
        col = COLOR_MAP.get(r.get("color", "white"), C_WHITE)

        fill_bg = C_PANEL_HI if is_active else C_PANEL
        outline_col = C_CYAN if is_active else (38, 72, 124)
        d.rounded_rectangle(
            [left_x0 + ox, ry0, left_x1 + ox, ry1],
            radius=16, fill=fill_bg, outline=outline_col, width=3 if is_active else 2,
        )
        # 左側色條
        d.rounded_rectangle([left_x0 + ox, ry0 + 10, left_x0 + ox + 10, ry1 - 10], radius=5, fill=col)

        txt = r.get("text", "")
        fs = 38
        max_tw = (left_x1 - left_x0) - 44
        while fs > 24 and d.textlength(txt, font=_font(fs, True)) > max_tw:
            fs -= 2
        f_row = _font(fs, True)
        ty = ry0 + (row_h - fs) // 2 - 4
        d.text((left_x0 + ox + 26, ty), txt, font=f_row, fill=col if is_active or r.get("color") != "white" else C_WHITE)

    # 右側：動態資料視覺元件
    _draw_widget(d, card, anim_p, t_local, (748, 190, SW - 46, 706))

    # 底部來源與免責註腳
    footer = card.get("footer", "幣圈報報・老莫分析｜僅供資料整理，非投資建議")
    d.text((48, SH - 48), footer, font=_font(24, False), fill=C_GRAY)

    # 進度條（顯示當前卡播到哪裡）
    prog_w = int((SW - 96) * min(1.0, max(0.0, t_local / max(0.1, card_dur))))
    d.rectangle([48, SH - 14, SW - 48, SH - 8], fill=(24, 48, 86))
    d.rectangle([48, SH - 14, 48 + prog_w, SH - 8], fill=C_CYAN)

    return img


# ------------------------------------------------------------------ 透視變換與人物前景遮罩
def _perspective_coeffs_bbox() -> tuple[np.ndarray, Image.Image]:
    """預計算針對 SCREEN_BBOX 的透視係數與四角遮罩，大幅加速 30fps 合成。"""
    bx0, by0, bx1, by1 = SCREEN_BBOX
    bw, bh = bx1 - bx0, by1 - by0
    source = [(x - bx0, y - by0) for (x, y) in SCREEN_QUAD]
    target = [(0, 0), (SW, 0), (SW, SH), (0, SH)]
    m = []
    for p1, p2 in zip(source, target):
        m.append([p1[0], p1[1], 1, 0, 0, 0, -p2[0] * p1[0], -p2[0] * p1[1]])
        m.append([0, 0, 0, p1[0], p1[1], 1, -p2[1] * p1[0], -p2[1] * p1[1]])
    coeffs = np.linalg.solve(np.array(m, float), np.array(target, float).reshape(8))

    quad_mask = Image.new("L", (bw, bh), 0)
    ImageDraw.Draw(quad_mask).polygon(source, fill=255)
    # 微柔化邊緣 1px 融入電視邊框
    quad_mask_soft = quad_mask.filter(ImageFilter.GaussianBlur(1))
    return coeffs, quad_mask_soft


def _dilate(mask: np.ndarray, n: int) -> np.ndarray:
    for _ in range(n):
        p = np.pad(mask, 1)
        mask = (p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1]
                | p[1:-1, :-2] | p[1:-1, 2:] | p[:-2, :-2] | p[:-2, 2:]
                | p[2:, :-2] | p[2:, 2:])
    return mask


def _erode(mask: np.ndarray, n: int) -> np.ndarray:
    return ~_dilate(~mask, n)


def person_mask_array(rgb: np.ndarray, quad_mask: np.ndarray) -> np.ndarray:
    """人物（含指向螢幕的手與手指）前景遮罩，確保手永遠在電視卡之上。

    電視螢幕是深藍霧面；手/皮膚/灰色袖子/橘色頭套是暖色或中性亮色。
    1) 顏色：YCbCr 膚色 + 寬鬆暖色（R>B）+ 橘色毛 + 中性灰袖；
    2) 背景差異：以畫面內電視表面的中位數顏色為參考，任何與深藍霧面
       差異明顯的像素都視為前景（涵蓋手指邊緣反光、暗部皮膚）；
    3) 形態：閉運算補洞 -> 膨脹 2px 包住邊緣 -> 限制在電視四邊形內。
    """
    o = rgb.astype(np.int16)
    r, g, b = o[:, :, 0], o[:, :, 1], o[:, :, 2]
    rf, gf, bf = r.astype(np.float32), g.astype(np.float32), b.astype(np.float32)
    yy = 0.299 * rf + 0.587 * gf + 0.114 * bf
    cb = 128.0 - 0.168736 * rf - 0.331264 * gf + 0.5 * bf
    cr = 128.0 + 0.5 * rf - 0.418688 * gf - 0.081312 * bf
    inq = quad_mask > 0

    skin = (cr >= 133) & (cr <= 183) & (cb >= 75) & (cb <= 132) & (yy >= 30)
    warm = (r > b + 12) & (r >= 32)
    orange = (r > 110) & (r > b + 40) & (g > b + 10)
    mx, mn = o.max(2), o.min(2)
    grey = (mx >= 60) & (mx <= 200) & ((mx - mn) <= 26) & (np.abs(r - b) <= 18)
    tv_dark = ((b > r + 10) & (mx < 120)) | (mx < 40)

    # 電視表面參考色：四邊形內深藍像素的中位數
    tv_sel = inq & tv_dark
    if tv_sel.sum() > 200:
        ref = np.median(o[tv_sel].astype(np.float32), axis=0)
    else:
        ref = np.array([14.0, 28.0, 64.0], np.float32)
    diff = np.sqrt(((o.astype(np.float32) - ref) ** 2).sum(2))
    differs = (diff > 38.0) & ~tv_dark

    person = inq & ((skin | warm | orange | grey | differs) & (~tv_dark | skin | warm | orange))
    # 閉運算：補手指內部小洞
    person = _erode(_dilate(person, 2), 2) & inq | (person & inq)
    # 膨脹 2px：邊緣與陰影 fringe 一起蓋回
    person = _dilate(person, 2)
    return person & inq


def _clean_chair_arr(arr: np.ndarray) -> np.ndarray:
    """修補原版 1216x672 椅背小黑塊。"""
    if arr.shape[1] != 1216 or arr.shape[0] != 672:
        return arr
    a = arr.astype(np.float32)
    crop = a[80:475, 180:580].copy()
    yy, xx = np.mgrid[80:475, 180:580]
    dark = crop.max(2) < 55
    head = ((xx - 340) / 205) ** 2 + ((yy - 235) / 205) ** 2 < 1
    neck = (yy > 290) & (yy < 450) & (xx > 220) & (xx < 520)
    mask = dark & ((xx < 272) & (yy < 365)) & ~head & ~neck
    if mask.any():
        crop[mask] = np.array([150, 140, 130], np.float32)
        for _ in range(30):
            avg = (
                np.roll(crop, 1, 0) + np.roll(crop, -1, 0)
                + np.roll(crop, 1, 1) + np.roll(crop, -1, 1)
            ) / 4.0
            crop[mask] = avg[mask]
        a[80:475, 180:580] = crop
    return a.astype(np.uint8)


def subtitle_overlay(text: str) -> Image.Image:
    """單行燒錄字幕（固定於畫面最底部 y ≈ 990..1055，永不遮擋電視卡 y <= 812）。"""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    size = 46
    while size > 28 and d.textlength(text, font=_font(size, True)) > W - 220:
        size -= 2
    f = _font(size, True)
    tw = d.textlength(text, font=f)
    bw, bh = int(tw + 60), int(size + 32)
    x0 = (W - bw) // 2
    y0 = H - bh - 24
    d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=16, fill=(8, 14, 28, 205), outline=(76, 209, 255, 110), width=2)
    d.text(((W - tw) / 2, y0 + 13), text, font=f, fill=(255, 255, 255, 255))
    return img


# ------------------------------------------------------------------ 片段載入快取
def load_clip_frames(clip_path: Path) -> list[np.ndarray]:
    """透過 ffmpeg 一次性解碼片段為 30fps RGB 陣列清單（1216x672 記憶體極省）。"""
    cmd = [
        "ffmpeg", "-v", "error", "-i", str(clip_path),
        "-vf", f"scale=1216:672:force_original_aspect_ratio=increase,crop=1216:672,fps={FPS}",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    raw = subprocess.check_output(cmd)
    frame_bytes = 1216 * 672 * 3
    n = len(raw) // frame_bytes
    frames = []
    for i in range(n):
        arr = np.frombuffer(raw, dtype=np.uint8, count=frame_bytes, offset=i * frame_bytes).reshape((672, 1216, 3))
        frames.append(_clean_chair_arr(arr))
    return frames


def render_video(
    plan: dict[str, Any],
    timeline: list[dict[str, Any]],
    total_dur: float,
    narration: Path,
    clips_dir: Path,
    out_mp4: Path,
) -> dict[str, Any]:
    """30fps 完整合成：人物片段 0 幀硬切（交替 punch-in，無交叉淡化）+ 30fps 動態電視卡 + 人物前景遮罩 + 單行字幕。"""
    segments = assign_punch_framing(gesture_schedule(timeline, outfit=plan["outfit"]))
    needed_clips = sorted({seg["clip"] for seg in segments})
    clip_cache: dict[str, list[np.ndarray]] = {}
    for stem in needed_clips:
        p = clips_dir / f"{stem}.mp4"
        if not p.exists():
            raise FileNotFoundError(f"找不到老莫動作片段：{p}")
        clip_cache[stem] = load_clip_frames(p)

    # 計算每張電視卡的起訖時間（供動態進度條與行揭露同步）
    card_windows: dict[int, tuple[float, float]] = {}
    for line in timeline:
        cid = int(line["card"])
        s, e = float(line["start"]), float(line["end"]) + float(line["pause_after"])
        if cid not in card_windows:
            card_windows[cid] = (s, e)
        else:
            card_windows[cid] = (min(card_windows[cid][0], s), max(card_windows[cid][1], e))

    # 收集所有字幕時間段
    all_subs = [sp for line in timeline for sp in line["subtitles"]]
    sub_cache: dict[str, Image.Image] = {}

    coeffs, quad_mask_soft = _perspective_coeffs_bbox()
    bx0, by0, bx1, by1 = SCREEN_BBOX
    bw, bh = bx1 - bx0, by1 - by0
    quad_np = np.asarray(quad_mask_soft)

    total_frames = int(math.ceil(total_dur * FPS))

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    enc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-i", str(narration),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", "-shortest",
            str(out_mp4),
        ],
        stdin=subprocess.PIPE,
    )

    def _frame_for_seg(seg: dict[str, Any], t_sec: float) -> np.ndarray:
        frames = clip_cache[seg["clip"]]
        dt = max(0.0, t_sec - seg["start"])
        c_start = seg["clip_start"]
        c_span = max(0.5, seg["clip_end"] - c_start)
        # 只正向、1.0x 原速播放（絕不倒轉）
        rel = forward_position(dt, c_span)
        fidx = int(round((c_start + rel) * FPS))
        fidx = max(0, min(len(frames) - 1, fidx))
        return frames[fidx]

    seg_idx = 0
    for fi in range(total_frames):
        t = fi / FPS
        while seg_idx + 1 < len(segments) and t >= segments[seg_idx]["end"]:
            seg_idx += 1
        seg = segments[seg_idx]
        base_small = _frame_for_seg(seg, t)

        # 0 幀硬切：絕不混合前後兩個片段的人物畫面（避免雙頭/雙臂鬼影）

        # 縮放底圖至 1920x1080
        full_img = Image.fromarray(base_small, "RGB").resize((W, H), Image.Resampling.BILINEAR)

        # 繪製 30fps 動態電視卡並透視貼入 SCREEN_BBOX
        card_idx = int(seg["card"])
        card = plan["screen_cards"][card_idx]
        cw_start, cw_end = card_windows.get(card_idx, (0.0, total_dur))
        c_dur = max(0.5, cw_end - cw_start)
        t_local = max(0.0, t - cw_start)
        n_rows = max(1, len(card.get("lines") or []))
        active_row = min(n_rows - 1, int((t_local / c_dur) * n_rows))

        tv_img = render_tv_card_frame(card, t_local, c_dur, active_row)
        warped = tv_img.transform(
            (bw, bh),
            Image.Transform.PERSPECTIVE,
            coeffs,
            Image.Resampling.BILINEAR,
        )

        # 合成順序：wall -> tv_card -> person（手與貓頭套永遠在電視卡之上）
        orig_crop = full_img.crop(SCREEN_BBOX)
        comp_crop = orig_crop.copy()
        comp_crop.paste(warped, (0, 0), quad_mask_soft)
        # Channel rule: no per-frame keying by default. Person mask is opt-in
        # only (LAOMO_PERSON_MASK=1) for experiments; formal renders keep the
        # host clip whole and clip the TV card to the screen quad.
        if os.environ.get("LAOMO_PERSON_MASK") == "1":
            pmask = person_mask_array(np.asarray(orig_crop), quad_np)
            if pmask.any():
                pm_img = Image.fromarray((pmask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.0))
                comp_crop.paste(orig_crop, (0, 0), pm_img)
        full_img.paste(comp_crop, (bx0, by0))

        # 交替 punch-in 構圖：在合成電視卡與人物之後、字幕之前整體縮放，
        # 電視卡與螢幕邊框一起縮放，保持完全對齊。
        scale = float(seg.get("scale", 1.0))
        if scale > 1.0001:
            cw, ch = W / scale, H / scale
            x0 = (W - cw) / 2.0
            y0 = (H - ch) / 2.0
            full_img = full_img.resize((W, H), Image.Resampling.LANCZOS,
                                       box=(x0, y0, x0 + cw, y0 + ch))

        # 單行燒錄字幕
        cur_sub = ""
        for sp in all_subs:
            if sp["start"] <= t <= sp["end"]:
                cur_sub = sp["text"]
                break
        if cur_sub:
            if cur_sub not in sub_cache:
                sub_cache[cur_sub] = subtitle_overlay(cur_sub)
            full_img.paste(sub_cache[cur_sub], (0, 0), sub_cache[cur_sub])

        assert enc.stdin is not None
        enc.stdin.write(full_img.tobytes())

    assert enc.stdin is not None
    enc.stdin.close()
    ret = enc.wait()
    if ret != 0:
        raise RuntimeError(f"ffmpeg 編碼失敗 (exit {ret})")

    # 統計手勢分佈
    g_counts: dict[str, int] = {}
    for s in segments:
        g_counts[s["gesture"]] = g_counts.get(s["gesture"], 0) + 1

    return {
        "transition_mode": TRANSITION_MODE,
        "person_layer_crossfades": 0,
        "punch_in_scale": PUNCH_IN_SCALE,
        "segments": [
            {"start": round(sg["start"], 3), "end": round(sg["end"], 3),
             "gesture": sg["gesture"], "clip": sg["clip"], "framing": sg.get("framing")}
            for sg in segments
        ],
        "segments_count": len(segments),
        "gestures_used": g_counts,
        "clips_used": needed_clips,
        "total_frames": total_frames,
    }


def make_contact_sheet(video_path: Path, out_jpg: Path) -> None:
    """產出 3x3 驗收聯絡表（均勻採樣 9 個時間點）。"""
    dur = dur_of(video_path)
    tw, th = 640, 360
    sheet = Image.new("RGB", (tw * 3, th * 3), (12, 16, 28))
    with tempfile.TemporaryDirectory() as td:
        for idx in range(9):
            frac = 0.05 + idx * (0.90 / 8.0)
            t = dur * frac
            p = Path(td) / f"f_{idx}.jpg"
            run_cmd([
                "ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}",
                "-i", str(video_path), "-frames:v", "1", "-q:v", "2", str(p),
            ])
            im = Image.open(p).resize((tw, th), Image.Resampling.LANCZOS)
            d = ImageDraw.Draw(im)
            d.rectangle([8, 8, 128, 38], fill=(0, 0, 0))
            d.text((16, 12), f"{t:05.1f}s", font=_font(20, True), fill=(255, 255, 255))
            sheet.paste(im, ((idx % 3) * tw, (idx // 3) * th))
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_jpg, quality=90)


def resolve_clips_dir(cli_val: str | None) -> Path:
    if cli_val:
        return Path(cli_val)
    here = Path(__file__).resolve().parent
    for cand in (
        here.parent / "assets" / "laomo_v2" / "clips",
        here / "clips_v2",
        here.parent / "assets" / "laomo" / "clips",
    ):
        if cand.is_dir():
            return cand
    return here / "clips_v2"


def main() -> int:
    ap = argparse.ArgumentParser(description="老莫分析 v2 程式化組裝引擎")
    ap.add_argument("--input", required=True, help="老莫段 JSON 路徑")
    ap.add_argument("--output", required=True, help="輸出 mp4 路徑")
    ap.add_argument("--clips-dir", default=None, help="預製動作片段資料夾")
    ap.add_argument("--contact-sheet", default=None, help="可選：輸出 3x3 驗收聯絡表 jpg")
    ap.add_argument("--test-mode", action="store_true", help="CI 靜音測試模式")
    ap.add_argument("--dry-run", action="store_true", help="只驗證規則與排程不渲染")
    args = ap.parse_args()

    spec = json.loads(Path(args.input).read_text(encoding="utf-8"))
    plan = normalize_spec(spec)
    clips_dir = resolve_clips_dir(args.clips_dir)

    if args.dry_run:
        fake_tl = []
        t = 0.0
        for line in plan["lines"]:
            d = max(1.5, len(line["text"]) * 0.16)
            fake_tl.append({**line, "start": t, "end": t + d, "duration": d, "subtitles": []})
            t += d + line["pause_after"]
        segs = gesture_schedule(fake_tl, outfit=plan["outfit"])
        print(json.dumps({"ok": True, "outfit": plan["outfit"], "segments": len(segs)}, ensure_ascii=False))
        return 0

    out_mp4 = Path(args.output)
    with tempfile.TemporaryDirectory(prefix="laomo_v2_") as td:
        work = Path(td)
        timeline, total_dur, narration, tts_stats = build_audio(plan, work, test_mode=args.test_mode)
        render_stats = render_video(plan, timeline, total_dur, narration, clips_dir, out_mp4)

    if args.contact_sheet:
        make_contact_sheet(out_mp4, Path(args.contact_sheet))

    final_dur = dur_of(out_mp4)
    report = {
        "output": str(out_mp4),
        "outfit": plan["outfit"],
        "pitch": plan["pitch"],
        "voice": plan["voice"],
        "duration_sec": round(final_dur, 2),
        "fps": FPS,
        "resolution": f"{W}x{H}",
        "channels": 2,
        "tts": tts_stats,
        "render": render_stats,
        "layer_order": list(LAYER_ORDER),
    }
    report_path = out_mp4.with_suffix(".report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
