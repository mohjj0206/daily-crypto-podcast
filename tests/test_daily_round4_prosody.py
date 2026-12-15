"""Daily 修正第四輪：語調跳變（prosody）。

驗收標準（2026-12-13 新自然度準則，取代舊 ≥2.8st 門檻）：相鄰句 pitch
跳變 ≤3.0st 且聽感自然；measured std 只作參考。

Round-3 的診斷是錯的：夾限其實有走到真實 TTS 路徑——同一份 2026-12-13
劇本走完整路徑（normalize→pronounce→切段→帶種子 SSML）實測 SSML 跳變
最大正好 3.00st、0 句超標。真正的惡化機制是夾限值本身：SSML pitch 只是
基頻偏移，Wavenet 自身的句內起伏還會再疊 ±1–2st；17% 的 SSML 跳變正好
卡在 3.0st 邊緣，量測到的窗中位數跳變就衝破 3.0st（run 49093969374：
13.6% 超標、最大 8.03st）。所以本輪反向收緊 SSML 側預算：情緒表跨度
5.5→3.5st、相鄰夾限 3.0→2.0st，給自然起伏留 1.0st 餘量；對比改由語速
（92%–100%）與停頓（90–360ms）承擔。

這裡的測試一律走真正的 SSML 產生路徑（plan → pronounce → 帶種子
build_ssml_inner，長對話再走 media/tts.py 的切段與接續種子），不只測
helper——round-3 的測試只測了 plan＋原文字 build，沒走 pronounce，
所以模擬全過、真實 render 反而更差。
"""
import json
import math
import os
import re

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_LAST_SCRIPT = os.path.join(REPO_ROOT, "cache_last_script.json")

PITCH_RE = re.compile(r'pitch="([+-]?\d+(?:\.\d+)?)st"')


def _pitches(ssml):
    return [float(m) for m in PITCH_RE.findall(ssml or "")]


def _adjacent_jumps(pitches):
    return [abs(b - a) for a, b in zip(pitches, pitches[1:])]


def _real_script_dialogues():
    """與 main_renderer 同一路徑抽出的真實 2026-12-13 劇本對話。"""
    from media.timeline import extract_dialogues_and_slide_anchors

    with open(CACHE_LAST_SCRIPT, encoding="utf-8") as handle:
        sdata = json.load(handle)
    slides = sdata.get("visual_slides") or []
    dialogues, _ = extract_dialogues_and_slide_anchors(
        sdata["full_script"], len(slides) or 14, visual_slides=slides
    )
    assert len(dialogues) >= 40, f"劇本對話不足：{len(dialogues)}"
    return dialogues


def _real_path_pitches(dialogues):
    """走真正的 TTS 路徑：plan（原文）→ pronounce → 帶種子 SSML。"""
    from scripts.voice_text import build_ssml_inner, plan_dialogue_pitches, pronounce_for_tts

    plan = plan_dialogue_pitches(dialogues)
    assert len(plan) == len(dialogues)
    all_pitches = []
    for (_role, text), seed in zip(dialogues, plan):
        spoken = pronounce_for_tts(text)
        all_pitches.extend(_pitches(build_ssml_inner(spoken, prev_pitch_st=seed)))
    return all_pitches


def test_real_script_ssml_has_no_pitch_or_rate():
    """Mo 2026-12-15：真實劇本走完整 TTS 路徑，SSML 不含 pitch/rate。"""
    from scripts.voice_text import build_ssml_inner, plan_dialogue_pitches, pronounce_for_tts
    dialogues=_real_script_dialogues()
    plan=plan_dialogue_pitches(dialogues)
    for (_r,text),seed in zip(dialogues,plan):
        ssml=build_ssml_inner(pronounce_for_tts(text), prev_pitch_st=seed)
        assert "pitch=" not in ssml and "rate=" not in ssml and "<emphasis" not in ssml

def test_emotion_table_neutral():
    from scripts.voice_text import _EMOTION
    assert all(v["rate"]=="100%" and v["pitch"]=="+0.0st" for v in _EMOTION.values())

def test_question_no_lift():
    from scripts.voice_text import build_ssml_inner
    assert "pitch=" not in build_ssml_inner("[serious]這項風險不能忽略。你知道這代表什麼嗎？")

def test_clamp_limit_is_live_not_frozen_at_definition():
    """改 MAX 常數必須真的改行為（舊寫法把常數綁在預設參數上，改了也沒用）。"""
    from scripts.voice_text import MAX_ADJACENT_PITCH_JUMP_ST, clamp_adjacent_pitch

    assert MAX_ADJACENT_PITCH_JUMP_ST == 2.0
    assert clamp_adjacent_pitch(5.0, 0.0) == 2.0
    assert clamp_adjacent_pitch(-5.0, 0.0) == -2.0
    assert clamp_adjacent_pitch(5.0, 2.0) == 4.0
    assert clamp_adjacent_pitch(5.0, 0.0, limit=3.0) == 3.0
    assert clamp_adjacent_pitch(1.0, None) == 1.0


def test_single_chunk_seed_unchanged():
    """單段對話：plan_chunk_seeds 只回傳 [prev_pitch_st]，行為與舊版一致。"""
    from media.tts import plan_chunk_seeds
    from scripts.voice_text import build_ssml_inner

    assert plan_chunk_seeds(["比特幣站回47,795美元。"], build_ssml_inner, 0.5) == [0.5]
    assert plan_chunk_seeds(["比特幣站回47,795美元。"], build_ssml_inner, None) == [None]
    assert plan_chunk_seeds([], build_ssml_inner, 0.5) == []


def test_tts_cache_key_includes_pitch_seed():
    """TTS 快取鍵必須含 prev_pitch_st：同一句話在不同對話位置帶不同
    種子時，舊鍵會誤命中別處的舊音檔。"""
    from media.tts import _tts_cache_key

    base = dict(
        role="女", spoken_text="比特幣站回四萬七千七百九十五美元。",
        chunks=["比特幣站回四萬七千七百九十五美元。"],
        settings={"speaking_rate": 1.2},
        engine_hash="e" * 64, voice_text_hash="v" * 64,
    )
    key_a = _tts_cache_key(prev_pitch_st=-1.5, **base)
    key_b = _tts_cache_key(prev_pitch_st=2.0, **base)
    key_a2 = _tts_cache_key(prev_pitch_st=-1.5, **base)
    assert key_a != key_b, "不同起始音高必須產生不同快取鍵"
    assert key_a == key_a2, "相同輸入必須產生相同快取鍵"


def test_adjacent_window_jumps_helper():
    """量測工具的新指標：同性別相鄰窗跳變，跨性別對跳過不算。"""
    from scripts.measure_narration_prosody import adjacent_window_pitch_jumps

    # 女聲 200→220Hz（+1.65st）、220→200Hz（−1.65st），再切男聲 120Hz
    #（跨性別對跳過）、男聲 120→150Hz（+3.86st，超標）。
    f0 = [200.0, 220.0, 200.0, 120.0, 150.0]
    genders = ["女聲", "女聲", "女聲", "男聲", "男聲"]
    jumps = adjacent_window_pitch_jumps(f0, genders)
    assert len(jumps) == 3, f"應有 3 個同性別相鄰對，得到 {len(jumps)}"
    assert jumps[0] == pytest.approx(12 * math.log2(220 / 200))
    assert jumps[1] == pytest.approx(12 * math.log2(220 / 200))
    assert jumps[2] == pytest.approx(12 * math.log2(150 / 120))
    assert sum(1 for j in jumps if j > 3.0) == 1
    assert adjacent_window_pitch_jumps([200.0, 120.0], ["女聲", "男聲"]) == []
    assert adjacent_window_pitch_jumps([], []) == []
