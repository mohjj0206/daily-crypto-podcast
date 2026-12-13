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


def test_real_path_adjacent_jumps_within_2st_on_real_script():
    """真實劇本走完整 TTS 路徑：相鄰句 SSML 跳變一律 ≤2.0st（新預算）。"""
    from scripts.voice_text import MAX_ADJACENT_PITCH_JUMP_ST

    assert MAX_ADJACENT_PITCH_JUMP_ST == 2.0
    pitches = _real_path_pitches(_real_script_dialogues())
    assert len(pitches) >= 90, f"子句太少：{len(pitches)}"
    jumps = _adjacent_jumps(pitches)
    assert max(jumps) <= 2.0 + 1e-9, (
        f"相鄰跳變最大 {max(jumps):.2f}st 超過 2.0st 預算："
        f"{sorted(jumps, reverse=True)[:5]}"
    )
    # 對比沒有被壓平成機器人：全片仍用 ≥4 種音高、跨度 ≥2.0st，
    # 且語速／停頓的情緒對比還在（見 test_emotion_table_keeps_contrast）。
    assert max(pitches) - min(pitches) >= 2.0, f"音高跨度被壓平：{pitches}"
    assert len(set(pitches)) >= 4, f"音高種類太少：{sorted(set(pitches))}"


def test_plan_matches_pronounced_build_end_pitch():
    """plan 的模擬必須與真實 build 的結尾音高一致（逐句對話）。

    Round-3 的 bug：plan 用原文模擬，build 收到的是 pronounce 後的讀法
    （數字轉中文），data 句會改判 analytical（本劇本 8 句翻轉、種子誤差
    1.5st）。本輪 plan 也在讀法後的子句上模擬，兩邊結尾音高必須一致。
    """
    from scripts.voice_text import build_ssml_inner, plan_dialogue_pitches, pronounce_for_tts

    dialogues = _real_script_dialogues()
    # 尾端加一句 dummy，讓最後一句對話的 plan 結尾音高也可觀測。
    plan = plan_dialogue_pitches(list(dialogues) + [("男", "謝謝收看。")])
    for index, ((_role, text), seed) in enumerate(zip(dialogues, plan)):
        spoken = pronounce_for_tts(text)
        pitches = _pitches(build_ssml_inner(spoken, prev_pitch_st=seed))
        assert pitches, f"對話 {index} 沒有產生音高"
        next_prev, next_prev2 = plan[index + 1]
        assert abs(next_prev - pitches[-1]) <= 0.05, (
            f"對話 {index} plan 結尾 {next_prev:+.1f}st ≠ "
            f"實際 build 結尾 {pitches[-1]:+.1f}st：{text[:40]!r}"
        )
        # 第五輪：種子是 (prev, prev2) 二元組，prev2 必須等於該對話倒數第二個音高；
        # 單子句對話則等於上一句對話的結尾音高（狀態機跨對話連續）。
        # 全片第一句若只有一個子句，prev2 仍是 None（狀態機只走過一個音高）。
        if next_prev2 is None:
            assert len(pitches) == 1 and seed[0] is None, (
                f"對話 {index} prev2 不應為 None：{pitches}"
            )
            continue
        if len(pitches) >= 2:
            expected_prev2 = pitches[-2]
        elif seed[0] is not None:
            expected_prev2 = seed[0]
        else:
            expected_prev2 = pitches[-1]
        assert abs(next_prev2 - expected_prev2) <= 0.05, (
            f"對話 {index} plan prev2 {next_prev2:+.1f}st ≠ "
            f"實際 build 倒數第二音高 {expected_prev2:+.1f}st：{text[:40]!r}"
        )


def test_explicit_tag_alternation_stays_within_budget_through_real_path():
    """[excited]/[serious] 交錯＋數字句，走 pronounce 後仍 ≤2.0st。"""
    dialogues = [
        ("女", "[excited]比特幣ETF終結六週流出！"),
        ("男", "[serious]但是風險還在，槓桿部位要小心。"),
        ("女", "比特幣現價47,795美元，24小時上漲2.82%。"),
        ("男", "[serious]六週總共流出77.8億美元之後，終於轉正。"),
        ("女", "[excited]資金真的回來了！"),
        ("男", "你知道這代表什麼嗎？"),
    ]
    pitches = _real_path_pitches(dialogues)
    jumps = _adjacent_jumps(pitches)
    assert jumps, "沒有產生相鄰跳變可驗"
    assert max(jumps) <= 2.0 + 1e-9, f"最大跳變 {max(jumps):.2f}st 超過 2.0st"


def test_clamp_limit_is_live_not_frozen_at_definition():
    """改 MAX 常數必須真的改行為（舊寫法把常數綁在預設參數上，改了也沒用）。"""
    from scripts.voice_text import MAX_ADJACENT_PITCH_JUMP_ST, clamp_adjacent_pitch

    assert MAX_ADJACENT_PITCH_JUMP_ST == 2.0
    assert clamp_adjacent_pitch(5.0, 0.0) == 2.0
    assert clamp_adjacent_pitch(-5.0, 0.0) == -2.0
    assert clamp_adjacent_pitch(5.0, 2.0) == 4.0
    assert clamp_adjacent_pitch(5.0, 0.0, limit=3.0) == 3.0
    assert clamp_adjacent_pitch(1.0, None) == 1.0


def test_emotion_table_keeps_contrast():
    """情緒表收緊但沒壓平：跨度 3.5st、五種情緒音高各不相同，
    語速 92%–100% 與停頓 90–360ms 的對比完整保留。"""
    from scripts.voice_text import _EMOTION

    pitches = [float(v["pitch"].removesuffix("st")) for v in _EMOTION.values()]
    assert max(pitches) - min(pitches) == pytest.approx(3.5)
    assert len(set(pitches)) == len(pitches) == 5
    rates = sorted(int(v["rate"].removesuffix("%")) for v in _EMOTION.values())
    assert rates[0] == 92 and rates[-1] == 100
    breaks = sorted(int(v["break"].removesuffix("ms")) for v in _EMOTION.values())
    assert breaks[0] == 90 and breaks[-1] == 360


def test_question_lift_within_budget():
    """問句抬升（+1.0st）接在嚴肅句後，跳變仍 ≤2.0st。"""
    from scripts.voice_text import build_ssml_inner

    ssml = build_ssml_inner("[serious]這項風險不能忽略。你知道這代表什麼嗎？")
    pitches = _pitches(ssml)
    assert len(pitches) >= 2
    assert max(_adjacent_jumps(pitches)) <= 2.0 + 1e-9


def test_chunk_seeds_chain_across_split():
    """長對話切成多段 TTS chunk 後，接續種子不斷線（media/tts.py 真實 helper）。

    舊行為：每段 chunk 都帶同一顆對話起始種子，第二段從頭重算，
    chunk 邊界跳變不受夾限。本輪：plan_chunk_seeds 用 build_ssml_inner
    本身探測上一段結尾音高，串成下一段的種子。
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
            value, uniform_audio_rate=uniform_audio_rate, prev_pitch_st=-1.5
        )

    chunks = _split_tts_text(long_text, seeded_builder)
    assert len(chunks) >= 2, f"長對話應切成多段，只得到 {len(chunks)} 段"
    seeds = plan_chunk_seeds(chunks, build_ssml_inner, -1.5)
    assert len(seeds) == len(chunks)
    assert seeds[0] == -1.5
    # 第二段的種子必須等於第一段 SSML 的最後一個音高（接續，不是重算）。
    first_pitches = _pitches(build_ssml_inner(chunks[0], prev_pitch_st=seeds[0]))
    assert first_pitches, "第一段沒有產生音高"
    assert seeds[1] == pytest.approx(first_pitches[-1])
    # 全部 chunk 串起來的音高序列，相鄰跳變一律 ≤2.0st。
    all_pitches = []
    for chunk, seed in zip(chunks, seeds):
        all_pitches.extend(_pitches(build_ssml_inner(chunk, prev_pitch_st=seed)))
    assert all_pitches, "沒有產生任何音高"
    assert max(_adjacent_jumps(all_pitches)) <= 2.0 + 1e-9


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
