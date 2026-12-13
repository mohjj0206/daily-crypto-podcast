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


def test_real_script_three_clause_drift_capped():
    """真實劇本走完整 TTS 路徑：任連續三句跨度 ≤2.5st（動量煞車）。

    舊程式在結尾連走 3.5st（−1.5→+0.5→+2.0、+2.0→0.0→−1.5），
    本測試在舊程式上失敗、新程式上通過；單步夾限仍維持 ≤2.0st。
    """
    from scripts.voice_text import MAX_PITCH_DRIFT_3_CLAUSES_ST

    assert MAX_PITCH_DRIFT_3_CLAUSES_ST == 2.5
    pitches = _real_path_pitches(_real_script_dialogues())
    assert len(pitches) >= 90, f"子句太少：{len(pitches)}"
    assert max(_adjacent_jumps(pitches)) <= 2.0 + 1e-9
    drifts = _three_clause_drifts(pitches)
    assert max(drifts) <= 2.5 + 1e-9, (
        f"三句跨度最大 {max(drifts):.2f}st 超過 2.5st 煞車上限："
        f"{sorted(drifts, reverse=True)[:5]}"
    )


def test_real_script_contrast_not_flattened():
    """煞車沒有把聲音壓平：情緒表跨度 3.5st 還在、每性別子句音高標準差
    與舊程式相當（舊：男 0.84／女 0.79；新：男 0.82／女 0.79，誤差 0.02
    內），不是靠全域收緊換來的。"""
    from scripts.voice_text import _EMOTION

    pitches = _real_path_pitches(_real_script_dialogues())
    assert max(pitches) - min(pitches) >= 3.0, f"音高跨度被壓平：{pitches}"
    assert len(set(pitches)) >= 6, f"音高種類太少：{sorted(set(pitches))}"
    table_span = max(
        float(v["pitch"].removesuffix("st")) for v in _EMOTION.values()
    ) - min(float(v["pitch"].removesuffix("st")) for v in _EMOTION.values())
    assert table_span == pytest.approx(3.5)
    dialogues = _real_script_dialogues()
    from scripts.voice_text import build_ssml_inner, plan_dialogue_pitches, pronounce_for_tts

    plan = plan_dialogue_pitches(dialogues)
    per_role = {"男": [], "女": []}
    for (role, text), seed in zip(dialogues, plan):
        spoken = pronounce_for_tts(text)
        per_role[role].extend(_pitches(build_ssml_inner(spoken, prev_pitch_st=seed)))
    import statistics

    assert statistics.pstdev(per_role["男"]) >= 0.75, (
        f"男聲子句音高標準差崩掉：{statistics.pstdev(per_role['男']):.2f}"
    )
    assert statistics.pstdev(per_role["女"]) >= 0.70, (
        f"女聲子句音高標準差崩掉：{statistics.pstdev(per_role['女']):.2f}"
    )


def test_real_script_ssml_window_jumps():
    """SSML 側 3 秒窗代理量測（與量測工具同一窗法）：相鄰窗跳變一律 ≤2.0st、
    0 對超過 3.0st。回歸守門：舊程式此項也通過（樓梯跨數秒、窗抓不到），
    真正擋樓梯的是 test_real_script_three_clause_drift_capped。"""
    from scripts.voice_text import (
        _iter_ssml_clauses,
        build_ssml_inner,
        plan_dialogue_pitches,
        pronounce_for_tts,
    )

    dialogues = _real_script_dialogues()
    plan = plan_dialogue_pitches(dialogues)
    spans = []
    t = 0.0
    for (_role, text), seed in zip(dialogues, plan):
        spoken = pronounce_for_tts(text)
        pitches = _pitches(build_ssml_inner(spoken, prev_pitch_st=seed))
        clauses = [c for c, _ in _iter_ssml_clauses(spoken)]
        assert len(clauses) == len(pitches)
        for clause, pitch in zip(clauses, pitches):
            dur = max(len(clause.strip()), 1) / CHARS_PER_SEC
            spans.append((t, t + dur, pitch))
            t += dur
    total_dur = t

    def window_median(t0):
        vals = []
        for s0, s1, pitch in spans:
            overlap = max(0.0, min(t0 + 3.0, s1) - max(t0, s0))
            if overlap > 0:
                vals.append((pitch, overlap))
        if not vals:
            return None
        vals.sort()
        acc, total = 0.0, sum(w for _, w in vals)
        for pitch, w in vals:
            acc += w
            if acc >= total / 2:
                return pitch
        return vals[-1][0]

    medians = []
    t0 = 0.0
    while t0 + 3.0 <= total_dur:
        median = window_median(t0)
        if median is not None:
            medians.append(median)
        t0 += 1.5
    jumps = _adjacent_jumps(medians)
    assert jumps, "沒有產生窗跳變可驗"
    assert max(jumps) <= 2.0 + 1e-9, f"SSML 側窗跳變最大 {max(jumps):.2f}st 超過 2.0st"
    assert sum(1 for j in jumps if j > 3.0) == 0, "SSML 側窗跳變不應有超過 3.0st 的對"


def test_brake_caps_staircase_only():
    """動量煞車只收樓梯第三句，不動單步對比。

    serious −1.5 → analytical +0.5（單步 +2.0，合法）→ excited +2.0
    會連走 3.5st；煞車把第三句收在 +1.0st（跨度正好 2.5st）。
    反向樓梯亦同。單步 serious→excited 仍可走滿 2.0st。
    """
    from scripts.voice_text import build_ssml_inner, plan_dialogue_pitches, pronounce_for_tts

    up = [
        ("男", "[serious]風險還在，部位要小心。"),
        ("女", "[analytical]數據顯示資金正在回流。"),
        ("男", "[excited]資金真的回來了！"),
    ]
    assert _real_path_pitches(up) == pytest.approx([-1.5, 0.5, 1.0])
    down = [
        ("女", "[excited]資金真的回來了！"),
        ("男", "[analytical]數據顯示資金正在回流。"),
        ("女", "[serious]風險還在，部位要小心。"),
    ]
    assert _real_path_pitches(down) == pytest.approx([2.0, 0.5, -0.5])
    single = [
        ("男", "[serious]風險還在，部位要小心。"),
        ("女", "[excited]資金真的回來了！"),
    ]
    pitches = _real_path_pitches(single)
    assert pitches == pytest.approx([-1.5, 0.5]), f"單步對比被煞車吃掉：{pitches}"
    assert abs(pitches[1] - pitches[0]) == pytest.approx(2.0)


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


def test_chunk_seeds_chain_with_tuple_seed():
    """長對話切 chunk 後，二元組種子不斷線（media/tts.py 真實 helper）。

    舊行為（浮點數種子）仍保留：單段回傳 [prev_pitch_st] 原值。
    二元組種子：第二段的種子必須等於第一段 SSML 的（最後、倒數第二）音高。
    """
    from media.tts import _split_tts_text, plan_chunk_seeds
    from scripts.voice_text import build_ssml_inner

    paragraph = (
        "[serious]這項風險不能忽略，市場可能面臨大幅回調。"
        "[excited]比特幣現貨ETF終結六週流出，資金回來了！"
        "比特幣現價47,795美元，24小時上漲2.82%，一週漲了大約13.6%。"
        "六週總共流出77.8億美元之後，這一週終於止血。"
    )
    long_text = " ".join([paragraph] * 20)
    assert len(build_ssml_inner(long_text).encode("utf-8")) > 4500

    def seeded_builder(value, uniform_audio_rate=False):
        return build_ssml_inner(
            value, uniform_audio_rate=uniform_audio_rate, prev_pitch_st=(-1.5, -1.5)
        )

    chunks = _split_tts_text(long_text, seeded_builder)
    assert len(chunks) >= 2, f"長對話應切成多段，只得到 {len(chunks)} 段"
    seeds = plan_chunk_seeds(chunks, build_ssml_inner, (-1.5, -1.5))
    assert len(seeds) == len(chunks)
    assert seeds[0] == (-1.5, -1.5)
    first_pitches = _pitches(build_ssml_inner(chunks[0], prev_pitch_st=seeds[0]))
    assert first_pitches, "第一段沒有產生音高"
    assert seeds[1][0] == pytest.approx(first_pitches[-1])
    assert seeds[1][1] == pytest.approx(
        first_pitches[-2] if len(first_pitches) >= 2 else first_pitches[-1]
    )
    all_pitches = []
    for chunk, seed in zip(chunks, seeds):
        all_pitches.extend(_pitches(build_ssml_inner(chunk, prev_pitch_st=seed)))
    assert all_pitches, "沒有產生任何音高"
    assert max(_adjacent_jumps(all_pitches)) <= 2.0 + 1e-9
    assert max(_three_clause_drifts(all_pitches)) <= 2.5 + 1e-9
    # 浮點數種子舊語義不變。
    assert plan_chunk_seeds(["比特幣站回47,795美元。"], build_ssml_inner, 0.5) == [0.5]
    assert plan_chunk_seeds(["比特幣站回47,795美元。"], build_ssml_inner, None) == [None]


def test_shorts_dialogues_clamped_with_plan_seeds():
    """Shorts 對話：不帶種子時對話邊界跳變可達全表跨度 3.5st（本輪修前的
    Shorts 行為）；帶 plan 種子後一律 ≤2.0st、三句跨度 ≤2.5st。"""
    from scripts.voice_text import build_ssml_inner, plan_dialogue_pitches, pronounce_for_tts

    short_dialogues = [
        ("男", "[serious]但是風險還在，槓桿部位要小心。"),
        ("女", "[analytical]數據顯示資金正在回流。"),
        ("男", "[excited]資金真的回來了！"),
        ("女", "[serious]我們要冷靜看待這個數據。"),
        ("男", "[excited]市場終於轉向！"),
    ]
    # 舊行為：每句對話從 None 重置，邊界跳變 3.5st。
    unseeded = []
    for _role, text in short_dialogues:
        spoken = pronounce_for_tts(text)
        unseeded.extend(_pitches(build_ssml_inner(spoken)))
    assert max(_adjacent_jumps(unseeded)) == pytest.approx(3.5), (
        f"不帶種子的 Shorts 邊界跳變應為 3.5st，得到 {unseeded}"
    )
    # 新行為：plan 種子串起所有對話（前三句正是樓梯：−1.5→+0.5→+2.0）。
    seeded = _real_path_pitches(short_dialogues)
    assert seeded == pytest.approx([-1.5, 0.5, 1.0, -1.0, 1.0]), f"帶種子後音高應為煞車後序列：{seeded}"
    assert max(_adjacent_jumps(seeded)) <= 2.0 + 1e-9, f"帶種子後仍超 2.0st：{seeded}"
    assert max(_three_clause_drifts(seeded)) <= 2.5 + 1e-9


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
