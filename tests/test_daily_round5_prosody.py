"""Daily 修正第五輪：語調跳變（prosody）——動量煞車＋Shorts 種子。

驗收標準不變（2026-12-13 新自然度準則：相鄰句跳變 ≤3.0st 且聽感自然；
量測的標準差只作參考，舊 ≥2.8st 門檻已廢棄）。

本輪先以真實音訊定位落差來源（證據見 scripts/voice_text.py 頂部註解與
tests 外的分析紀錄）：SSML 側最大跳變 2.0st，但實測最大 7.77st——45 個
超標對中 38 個是 3 秒窗橫跨對話邊界（窗內混了男女兩把聲音，中位數不是
任何一把聲音的音高）、14 個在單一 SSML 音高內（零 SSML 變化，純 Wavenet
聲調起伏，句內漂移可達 4.03st）。全域收緊 2.0→1.0st 的反事實量測只把
實測超標從 45/382 降到 42/382、最大 7.77→7.75st，所以本輪不動夾限值、
不動情緒表，只修 SSML 側真正失控的兩件事：
  1. 三句動量煞車：任連續三句子句跨度 ≤2.5st（舊程式在真實劇本結尾連走
     −1.5→+0.5→+2.0、+2.0→0.0→−1.5，兩處跨度 3.5st）。
  2. Shorts 傳 prev_pitch_st：主片第四輪已修，Shorts 呼叫端一直沒傳，
     對話邊界跳變可達全表跨度 3.5st。

這裡的測試一律走真正的 SSML 產生路徑（plan → pronounce → 帶種子
build_ssml_inner），不用 helper 拼湊。舊程式對照：git stash 後本檔
test_real_script_three_clause_drift_capped 與
test_shorts_dialogues_clamped_with_plan_seeds 失敗（舊值 3.5st），
其餘測試通過。
"""
import json
import math
import os
import re

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_LAST_SCRIPT = os.path.join(REPO_ROOT, "cache_last_script.json")

PITCH_RE = re.compile(r'pitch="([+-]?\d+(?:\.\d+)?)st"')
# 真實劇本的實測語速（audit：3447 字／641.64 秒），僅供 SSML 側 3 秒窗
# 代理量測估算子句時長；窗跳變測試是回歸守門，不是精確音訊預測。
CHARS_PER_SEC = 3447 / 641.64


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
    """走真正的 TTS 路徑：plan → pronounce → 帶種子 SSML，攤平為子句音高序列。"""
    from scripts.voice_text import build_ssml_inner, plan_dialogue_pitches, pronounce_for_tts

    plan = plan_dialogue_pitches(dialogues)
    assert len(plan) == len(dialogues)
    all_pitches = []
    for (_role, text), seed in zip(dialogues, plan):
        spoken = pronounce_for_tts(text)
        all_pitches.extend(_pitches(build_ssml_inner(spoken, prev_pitch_st=seed)))
    return all_pitches


def _three_clause_drifts(pitches):
    return [
        max(pitches[i:i + 3]) - min(pitches[i:i + 3])
        for i in range(len(pitches) - 2)
    ]


def test_real_script_ssml_natural_pitch():
    """Mo 2026-12-15：不改變音調，SSML 無 pitch/rate/emphasis。"""
    from scripts.voice_text import build_ssml_inner
    for _r,text in _real_script_dialogues():
        ssml=build_ssml_inner(text)
        assert "pitch=" not in ssml and "rate=" not in ssml and "<emphasis" not in ssml

def test_limiter_seed_forms():
    """PitchSlewLimiter 種子三種形狀：None 全新、浮點數單一前值、
    (prev, prev2) 二元組完整狀態；二元組的 prev2 決定煞車窗口。"""
    from scripts.voice_text import PitchSlewLimiter

    fresh = PitchSlewLimiter()
    assert fresh.clamp(2.0) == 2.0
    assert fresh.state() == (2.0, None)

    seeded = PitchSlewLimiter()
    seeded.seed(2.5)
    assert seeded.clamp(5.0) == 4.5  # 單步夾限 2.0st
    assert seeded.state() == (4.5, 2.5)

    paired = PitchSlewLimiter()
    paired.seed((0.5, -1.5))  # (prev, prev2)：上一句 +0.5、再上一句 −1.5
    # 窗口 (−1.5, +0.5, +2.0) 跨度 3.5 → 煞車收在 +1.0
    assert paired.clamp(2.0) == pytest.approx(1.0)
    assert paired.state() == pytest.approx((1.0, 0.5))

    none_pair = PitchSlewLimiter()
    none_pair.seed((None, None))
    assert none_pair.clamp(-1.5) == -1.5


def test_short_renderer_synthesizes_with_pitch_plan():
    """Shorts 接線：render_short_video 經 _synthesize_short_segments 呼叫
    synth 時，每句對話都帶入 plan 算好的起始狀態（不是 None）。

    用 recording double 代替 production_core／synth：只驗接線，不發 TTS、不碰影片。
    """
    from media import short_renderer
    from scripts.voice_text import plan_dialogue_pitches

    short_dialogues = [
        ("女", "[excited]比特幣ETF終結六週流出！"),
        ("男", "[serious]但是風險還在，槓桿部位要小心。"),
        ("女", "[excited]資金真的回來了！"),
    ]

    recorded = []

    class RecordingCore:
        def synthesize_segments(self, items, synthesize_one, *, max_workers=5, context=""):
            return [synthesize_one(item) for item in items]

    def recording_synth(item, file_prefix, voice_profile=None, prev_pitch_st=None):
        recorded.append((item[0], prev_pitch_st))
        return (item[0], f"{file_prefix}_{item[0]:04d}.mp3", "", 1.0)

    results = short_renderer._synthesize_short_segments(
        RecordingCore(), short_dialogues, recording_synth, short_renderer_presentation()
    )
    assert len(results) == 3
    expected_plan = plan_dialogue_pitches(short_dialogues)
    assert [seed for _idx, seed in recorded] == expected_plan, (
        f"Shorts 每句應帶 plan 種子：{recorded} vs {expected_plan}"
    )
    assert recorded[0][1] == (None, None), "首句種子應為 (None, None)"
    assert all(seed != (None, None) for _idx, seed in recorded[1:]), "後續對話不應重置種子"


def short_renderer_presentation():
    """Shorts 接線測試用的 presentation：沿用真實 plan_dialogue_pitches。"""
    import presentation

    return presentation


def test_measurement_skips_mixed_windows():
    """量測診斷：給了混合窗遮罩，相鄰對涉及混合窗就跳過；不給遮罩時
    行為與舊版完全一致（round-4 的 helper 測試仍覆蓋舊行為）。"""
    from scripts.measure_narration_prosody import (
        adjacent_window_pitch_jumps,
        windows_straddling_boundaries,
    )

    f0 = [200.0, 220.0, 200.0, 120.0, 150.0]
    genders = ["女聲", "女聲", "女聲", "男聲", "男聲"]
    assert len(adjacent_window_pitch_jumps(f0, genders)) == 3
    # 第 2 個窗是混合窗：第 1、2 個相鄰對被跳過，只剩男聲對。
    masked = adjacent_window_pitch_jumps(
        f0, genders, window_mixed=[False, True, False, False, False]
    )
    assert len(masked) == 1
    assert masked[0] == pytest.approx(12 * math.log2(150 / 120))

    boundaries = [[0.0, 10.0], [10.0, 20.0]]
    assert windows_straddling_boundaries([0.0, 7.0, 8.0], 3.0, boundaries) == [
        False, False, True,
    ]
    assert windows_straddling_boundaries([0.0, 7.0], 3.0, None) == [False, False]
    assert windows_straddling_boundaries([], 3.0, boundaries) == []
