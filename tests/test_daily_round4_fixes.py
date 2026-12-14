"""Daily 修正第四輪（2026-12-13）小測試。

對照 run 49093969374 的 VERDICT（6/14）逐項修復。每一項都測真正的呼叫路徑／
整合接縫，不只測 helper。修好的 6 項（Hook、縮圖、亮度、章節、時長、品牌）
不能被本輪改動弄壞：改動音訊、字幕、Shorts、投影片、版型、素材時，
同步檢查主片＋Shorts 的對應路徑。

執行：PYTHONPATH=. /home/hatch/.venv-test/bin/pytest tests/test_daily_round4_fixes.py -q
"""
import json
import math
import os
import struct
import subprocess
import sys
import wave

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _make_peaky_speech_wav(path, duration=3, sample_rate=48000):
    """現實口播訊號：安靜正弦 + 每 0.5s 一次 50ms 1kHz 突波（升餘弦包絡）。

    峰值比平均響度高約 12 dB，模擬口播＋音效的瞬態；舊 limiter 目標 −1.0
    在這種訊號上編碼後 true peak 會衝到 −0.91 dBTP（超限），新目標 −2.0
    應落在 −1.84 左右。
    """
    frames = []
    for i in range(sample_rate * duration):
        t = i / sample_rate
        v = 0.12 * math.sin(2 * math.pi * 440 * t)
        pos = i % (sample_rate // 2)
        if pos < int(sample_rate * 0.05):
            env = 0.5 * (1 - math.cos(2 * math.pi * pos / (sample_rate * 0.05)))
            v += 0.6 * env * math.sin(2 * math.pi * 1000 * t)
        v = max(-1.0, min(1.0, v))
        frames.append(int(v * 32767))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(b"".join(struct.pack("<h", f) for f in frames))


def _make_test_video_with_audio(path, wav_path, duration=3):
    cmd = [
        "ffmpeg", "-y", "-f", "lavfi", "-i",
        f"color=c=0x090d16:s=320x180:d={duration}",
        "-i", str(wav_path), "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest", str(path),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)


# ---------------------------------------------------------------- 項目 1：true peak
def test_item1_mastering_true_peak_within_ceiling(tmp_path):
    """master_final_audio 以 −2.0 dBTP 為 limiter 目標，編碼後 true peak ≤ −1.0。

    run 49093969374：舊目標 −1.0 編碼後實測 −0.39 dBTP（唯一 hard failure）。
    同一訊號用舊目標必須超限（證明測試抓得到 bug），新目標必須通過且響度
    仍在 −14±1 LUFS。
    """
    from media.audio import master_final_audio

    wav = tmp_path / "speech.wav"
    _make_peaky_speech_wav(wav)
    src = tmp_path / "src.mp4"
    _make_test_video_with_audio(src, wav)

    old = master_final_audio(str(src), str(tmp_path / "old.m4a"), mastering_peak_target=-1.0)
    assert old.get("status") == "ok", f"舊目標母帶失敗：{old}"
    assert old["true_peak_dbfs"] > -1.0, (
        f"舊目標應超限以證明測試有效，實測 {old['true_peak_dbfs']} dBTP"
    )

    new = master_final_audio(str(src), str(tmp_path / "new.m4a"))
    assert new.get("status") == "ok", f"新目標母帶失敗：{new}"
    assert new["true_peak_dbfs"] <= -1.0, (
        f"新目標 true peak {new['true_peak_dbfs']} dBTP 仍超過 −1.0 上限"
    )
    assert abs(new["integrated_loudness_lufs"] - (-14.0)) <= 1.0, (
        f"響度 {new['integrated_loudness_lufs']} LUFS 不在 −14±1 內"
    )
    assert new.get("within_target") is True


def test_item1_qa_splits_loudness_and_true_peak_messages(tmp_path):
    """audit_audio_qa 響度與 true peak 分開報：響度合格、true peak 超限時，
    訊息只能提 true peak，不能寫成響度也壞了（run 49093969374 的誤導訊息）。"""
    from media.audio import audit_audio_qa, master_final_audio

    wav = tmp_path / "speech.wav"
    _make_peaky_speech_wav(wav)
    src = tmp_path / "src.mp4"
    _make_test_video_with_audio(src, wav)
    # 舊目標產出「響度合格、true peak 超限」的成品，專門測 QA 訊息。
    out = tmp_path / "old_target.m4a"
    master_final_audio(str(src), str(out), mastering_peak_target=-1.0)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         "color=c=0x090d16:s=320x180:d=3", "-i", str(out),
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "copy",
         "-shortest", str(tmp_path / "qa.mp4")],
        check=True, capture_output=True, text=True,
    )
    result = audit_audio_qa(str(tmp_path / "qa.mp4"), duration_seconds=3.0)
    codes = {item.get("code") for item in result.get("findings") or []}
    assert "true_peak_out_of_range" in codes, f"應報 true peak 超限：{result['findings']}"
    assert "loudness_out_of_range" not in codes, (
        f"響度合格時不應報 loudness_out_of_range：{result['findings']}"
    )


# ---------------------------------------------------------------- 項目 3：字幕軌對位
def _subtitle_events(start=5.0, count=3, step=2.0):
    return [
        {"start_seconds": start + i * step, "end_seconds": start + i * step + 1.5,
         "text": f"測試字幕第{i + 1}句"}
        for i in range(count)
    ]


def test_item3_mastered_subtitle_track_aligned(tmp_path):
    """master_final_video_audio 內嵌字幕軌與預期事件對位（成片時間軸）。

    run 49093969374：字幕事件已是成片時間軸（首條 19.56s），SRT 寫入時
    又加一次片頭偏移，軌整體偏移 +19.56s。offset=0 時首條必須在 5.0s；
    舊行為 offset=5.0 時必須被對位驗證擋下（status failed）。
    """
    from media.audio import (
        extract_embedded_subtitle_events,
        master_final_video_audio,
    )

    wav = tmp_path / "speech.wav"
    _make_peaky_speech_wav(wav, duration=12)
    src = tmp_path / "src.mp4"
    _make_test_video_with_audio(src, wav, duration=12)
    events = _subtitle_events(start=5.0, count=3, step=2.0)

    good = master_final_video_audio(
        str(src), subtitle_events=events, subtitle_time_offset=0.0,
        output_path=str(tmp_path / "good.mp4"),
    )
    assert good.get("status") == "ok", f"對位正確的母帶失敗：{good}"
    assert good.get("subtitle_track") is True
    embedded = extract_embedded_subtitle_events(str(tmp_path / "good.mp4"))
    assert embedded, "抽不出內嵌字幕事件"
    assert abs(min(e["start_seconds"] for e in embedded) - 5.0) <= 1.0, (
        f"內嵌字幕首條應在 5.0s，實測 {embedded}"
    )
    assert abs(max(e["end_seconds"] for e in embedded) - 10.5) <= 1.0, (
        f"內嵌字幕末條應在 10.5s，實測 {embedded}"
    )

    # 舊行為：又加一次片頭偏移 → 對位驗證必須擋下。
    bad = master_final_video_audio(
        str(src), subtitle_events=events, subtitle_time_offset=5.0,
        output_path=str(tmp_path / "bad.mp4"),
    )
    assert bad.get("status") == "failed", f"雙重偏移應被擋下：{bad}"
    assert "misaligned" in str(bad.get("reason") or ""), f"失敗原因應指明錯位：{bad}"


def test_item3_finalize_does_not_double_offset_subtitles(tmp_path, monkeypatch):
    """finalize_narrated_output 不再對成片時間軸字幕加第二次片頭偏移。

    run 49093969374：finalize 傳 subtitle_time_offset=speech_start，但
    四個管線的字幕事件已是成片時間軸（NarrationTimeline 從 intro 起算），
    軌整體偏移 +19.56s。這是真正的呼叫路徑測試：真實 mux（ffmpeg 複製）、
    真實母帶、真實驗收，speech_start=5.0、事件首條 5.0s，內嵌軌首條必須
    仍在 5.0s（不是 10.0s）。
    """
    import shutil

    from media.audio import extract_embedded_subtitle_events
    from media.production_core import ProductionCore

    monkeypatch.chdir(tmp_path)
    wav = tmp_path / "speech.wav"
    _make_peaky_speech_wav(wav, duration=12)
    base = tmp_path / "base.mp4"
    _make_test_video_with_audio(base, wav, duration=12)
    speech = tmp_path / "podcast.mp3"
    shutil.copyfile(wav, speech)

    def mix(speech_path, output_path, transitions):
        shutil.copyfile(speech_path, output_path)
        return []

    def mux(**kwargs):
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(base),
             "-c", "copy", kwargs["output_path"]],
            check=True, capture_output=True, text=True,
        )

    core = ProductionCore("daily")
    events = _subtitle_events(start=5.0, count=3, step=2.0)
    result = core.finalize_narrated_output(
        speech_path=str(speech),
        mixed_audio_path=str(tmp_path / "mixed.mp3"),
        transition_times=[],
        base_video_path=str(base),
        output_video_path=str(tmp_path / "output.mp4"),
        subtitle_path=str(tmp_path / "subs.ass"),
        speaker_intervals={"F": [(5.0, 10.5)], "M": []},
        speech_start=5.0,
        speech_end=10.5,
        expected_duration=12.0,
        mix_audio=mix,
        mux_video=mux,
        subtitle_events=events,
        reaction_report_path=str(tmp_path / "reactions.json"),
        output_label="Daily Main",
    )
    assert result["verified_duration"] == pytest.approx(12.0, abs=0.5)
    embedded = extract_embedded_subtitle_events(str(tmp_path / "output.mp4"))
    assert embedded, "抽不出內嵌字幕事件"
    assert abs(min(e["start_seconds"] for e in embedded) - 5.0) <= 1.0, (
        f"內嵌字幕首條應在 5.0s（未雙重偏移），實測 {embedded}"
    )


def test_item3_audit_audio_qa_checks_embedded_track(tmp_path):
    """audit_audio_qa 直接檢查成片的 mov_text 軌，不只看 sidecar 字幕檔。

    run 49093969374：audio_qa/subtitle_track 寫 not_checked（沒傳字幕檔），
    同時 subtitle_timeline_integrity 報 passed——兩處都沒抓到錯位。
    有軌的成片必須報 present；無軌的成片必須有 embedded_subtitle_track_missing。
    """
    from media.audio import audit_audio_qa, master_final_video_audio

    wav = tmp_path / "speech.wav"
    _make_peaky_speech_wav(wav, duration=12)
    src = tmp_path / "src.mp4"
    _make_test_video_with_audio(src, wav, duration=12)
    events = _subtitle_events(start=5.0, count=3, step=2.0)

    with_subs = master_final_video_audio(
        str(src), subtitle_events=events, subtitle_time_offset=0.0,
        output_path=str(tmp_path / "with_subs.mp4"),
    )
    assert with_subs.get("status") == "ok"
    qa = audit_audio_qa(str(tmp_path / "with_subs.mp4"), duration_seconds=12.0)
    assert qa["embedded_subtitle_track"]["present"] is True, f"應偵測到內嵌軌：{qa}"
    assert qa["embedded_subtitle_track"]["event_count"] == 3
    codes = {item.get("code") for item in qa.get("findings") or []}
    assert "embedded_subtitle_track_missing" not in codes

    qa_no_subs = audit_audio_qa(str(src), duration_seconds=12.0)
    assert qa_no_subs["embedded_subtitle_track"]["present"] is False
    codes_no_subs = {item.get("code") for item in qa_no_subs.get("findings") or []}
    assert "embedded_subtitle_track_missing" in codes_no_subs, (
        f"無軌成片應報 missing：{qa_no_subs['findings']}"
    )
