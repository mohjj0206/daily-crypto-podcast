"""Daily 修正第五輪（2026-12-13）QA 誠實化測試。

對照 run 49108840641 的 VERDICT（5/14）：pipeline 自評 technical_status
passed、publish_ready=true、hard_failures=[]，但警告清單比上輪更長——
同樣的成品，上輪會被 QA gate 擋下，本輪卻被放行。每一項都測真正的
呼叫路徑（update_production_qa_report／require_publish_ready／
audit_audio_qa／attach_output_validation），不只測 helper；並以
git stash 對照舊程式：舊程式跑這些測試必須失敗、新程式必須通過。

執行：PYTHONPATH=. /home/hatch/.venv-test/bin/pytest tests/test_daily_round5_qa_honesty.py -q
"""
import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))



# 嚴格審查鐵則（Mo 2026-12-22 12:28）：publish_ready 必須附逐幕
# 證據清單，乾淨 fixture 也要帶，缺了就擋。
STRICT_REVIEW_EVIDENCE = {
    "schema_version": 1, "reviewer": "test",
    "review_method": "full_watch_listen",
    "watched_entire_video": True, "listened_entire_video": True,
    "scenes": [{"scene": 1, "time": "00:00-00:10", "claim": "開場宣稱",
                "actual_visual": "畫面與宣稱一致",
                "screenshot_evidence": "evidence/scene01.png",
                "passed": True}],
}

def _make_test_video(path, duration=6, with_audio=True, color="0x090d16",
                   volume_db=None):
    """做一支小測試影片（純色底＋440Hz 正弦音）。"""
    cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i",
           f"color=c={color}:s=320x180:d={duration}"]
    if with_audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
                "-shortest"]
    if volume_db is not None:
        cmd += ["-af", f"volume={volume_db}dB"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if with_audio:
        cmd += ["-c:a", "aac"]
    cmd += [str(path)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def _subtitle_events(start=5.0, count=3, step=2.0):
    return [
        {"start_seconds": start + i * step, "end_seconds": start + i * step + 1.5,
         "text": f"測試字幕第{i + 1}句"}
        for i in range(count)
    ]


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)


def _mastered_video(tmp_path, name="main.mp4", *, color="0xE8E8E8",
                    duration=12, events=None):
    """響度已母帶到 −14 LUFS、字幕軌已對位嵌進的真實成片。"""
    from media.audio import master_final_video_audio

    src = tmp_path / ("src_" + name)
    _make_test_video(src, duration=duration, with_audio=True, color=color)
    out = tmp_path / name
    report = master_final_video_audio(
        str(src), subtitle_events=events, subtitle_time_offset=0.0,
        output_path=str(out),
    )
    assert report.get("status") == "ok", f"母帶失敗：{report}"
    assert report.get("within_target") is True, f"母帶未達標：{report}"
    return out


def _base_manifest(*, main_path=None, main_extra=None, shorts=None,
                   subtitle_timeline=None, narration_start=None):
    manifest = {
        "pipeline": "daily",
        "strict_review_evidence": STRICT_REVIEW_EVIDENCE,
        "output_validation": {"main": {"status": "passed"}},
    }
    if main_path is not None:
        manifest["output_validation"]["main"]["path"] = str(main_path)
    if main_extra:
        manifest["output_validation"]["main"].update(main_extra)
    if subtitle_timeline is not None:
        manifest["subtitle_timeline"] = subtitle_timeline
    if narration_start is not None:
        manifest["subtitle_timeline_summary"] = {
            "event_count": len(subtitle_timeline or []),
            "narration_start_seconds": narration_start,
            "status": "ok",
            "warning_count": 0,
        }
    if shorts is not None:
        manifest["shorts"] = shorts
    return manifest


def _run_qa(tmp_path, manifest, *, integrity=None):
    from scripts.orchestrator import update_production_qa_report

    manifest_path = tmp_path / "manifest.json"
    integrity_path = tmp_path / "integrity.json"
    output_path = tmp_path / "qa_report.json"
    _write_json(manifest_path, manifest)
    _write_json(integrity_path, integrity if integrity is not None else {
        "schema_version": 2, "pipeline": "daily",
        "stages": {
            "spoken_chars": 1000,
            "final_audio_mastering": {"status": "ok", "subtitle_track": True},
        },
        "slides": [{"spoken_chars": 1000}],
    })
    report = update_production_qa_report(
        str(manifest_path), output_path=str(output_path),
        integrity_path=str(integrity_path),
    )
    return report, output_path


def _hard_codes(report):
    return [item.get("code") for item in report.get("hard_failures") or []]


# ---------------------------------------------------------------- 亮度
def test_brightness_dark_main_is_hard_failure(tmp_path, monkeypatch):
    """平均亮度 <40 的主片必須是 hard failure（run 49108840641：36.98
    卻只列警告就放行）。走真實路徑：analyze_rendered_video 實測亮度 →
    manifest → update_production_qa_report → require_publish_ready。"""
    from media.visual_qa import analyze_rendered_video
    from scripts.orchestrator import require_publish_ready

    monkeypatch.setenv("MANUAL_AUDIO_REVIEW_COMPLETED", "1")
    events = _subtitle_events(start=5.0, count=3, step=2.0)
    video = _mastered_video(tmp_path, color="0x090d16", duration=12, events=events)
    frame_qa = analyze_rendered_video(str(video), 12.0, pipeline="daily", label="main")
    assert frame_qa["average_luma"] < 40.0, f"暗片亮度應 <40：{frame_qa}"
    assert any(w.get("code") == "low_average_luma" for w in frame_qa["warnings"])

    report, report_path = _run_qa(tmp_path, _base_manifest(
        main_path=video,
        main_extra={
            "duration_seconds": 12.0,
            "rendered_visual_qa": frame_qa,
            "rendered_scene_relevance_qa": {"status": "ok", "rejected": 0, "accepted": 3},
        },
        shorts={"shorts_produced": True, "safety_check": {"passed": True}},
        subtitle_timeline=events, narration_start=5.0,
    ))
    assert report["technical_status"] == "failed", "亮度不足卻仍報 passed"
    assert report["publish_ready"] is False, "亮度不足卻仍 publish_ready"
    assert "low_average_luma" in _hard_codes(report), f"缺亮度 hard failure：{report['hard_failures']}"
    with pytest.raises(RuntimeError, match="low_average_luma"):
        require_publish_ready(str(report_path), pipeline="daily")


def test_brightness_bright_main_passes_gate(tmp_path, monkeypatch):
    """亮度合格的同一流程必須放行（對照組：證明 gate 不是亂擋）。"""
    from media.visual_qa import analyze_rendered_video
    from scripts.orchestrator import require_publish_ready

    monkeypatch.setenv("MANUAL_AUDIO_REVIEW_COMPLETED", "1")
    events = _subtitle_events(start=5.0, count=3, step=2.0)
    video = _mastered_video(tmp_path, color="0xE8E8E8", duration=12, events=events)
    frame_qa = analyze_rendered_video(str(video), 12.0, pipeline="daily", label="main")
    assert frame_qa["average_luma"] >= 40.0, f"亮片亮度應 ≥40：{frame_qa}"

    report, report_path = _run_qa(tmp_path, _base_manifest(
        main_path=video,
        main_extra={
            "duration_seconds": 12.0,
            "rendered_visual_qa": frame_qa,
            "rendered_scene_relevance_qa": {"status": "ok", "rejected": 0, "accepted": 3},
        },
        shorts={"shorts_produced": True, "safety_check": {"passed": True}},
        subtitle_timeline=events, narration_start=5.0,
    ))
    assert report["technical_status"] == "passed", f"亮度合格卻被擋：{report['hard_failures']}"
    assert report["publish_ready"] is True
    require_publish_ready(str(report_path), pipeline="daily")


# ---------------------------------------------------------------- 相關性
@pytest.mark.parametrize("rejected,blocked", [(0, False), (2, False), (3, True), (5, True)])
def test_relevance_rejection_limit(tmp_path, rejected, blocked):
    """相關性被拒 >2 次即 hard failure；2 次（含）以下仍是 advisory
    （與既有 Mini Story 測試一致：rejected=2 不擋）。"""
    from scripts.orchestrator import require_publish_ready

    report, report_path = _run_qa(tmp_path, _base_manifest(
        main_extra={
            "rendered_scene_relevance_qa": {
                "status": "warning" if rejected else "ok",
                "rejected": rejected, "accepted": 7, "unavailable": 0,
            },
        },
    ))
    codes = _hard_codes(report)
    if blocked:
        assert report["technical_status"] == "failed"
        assert report["publish_ready"] is False
        assert "scene_relevance_rejected" in codes, f"缺相關性 hard failure：{codes}"
        with pytest.raises(RuntimeError, match="scene_relevance_rejected"):
            require_publish_ready(str(report_path), pipeline="daily")
    else:
        assert "scene_relevance_rejected" not in codes, f"不應誤擋：{codes}"
        assert report["publish_ready"] is True


# ---------------------------------------------------------------- Shorts
@pytest.mark.parametrize("shorts,code", [
    ({"shorts_produced": False, "render_status": "failed",
      "reason": "safety check rejected"}, "shorts_not_produced"),
    ({"shorts_produced": True, "safety_check": {"passed": False,
      "reason": "progress bar out of safe area"}}, "shorts_safety_check_failed"),
    ({"shorts_produced": False, "safety_check": {"passed": False}}, "shorts_not_produced"),
])
def test_shorts_not_produced_is_hard_failure(tmp_path, shorts, code):
    """Shorts 無產出／安全區驗收失敗時 run 必須失敗（run 49108840641：
    short_visual 僅 6.43s 無音軌，publishable_short_file=false，
    但 run 結論仍是 success）。"""
    from scripts.orchestrator import require_publish_ready

    report, report_path = _run_qa(tmp_path, _base_manifest(shorts=shorts))
    assert report["technical_status"] == "failed", "Shorts 無產出卻仍報 passed"
    assert report["publish_ready"] is False
    assert code in _hard_codes(report), f"缺 Shorts hard failure：{report['hard_failures']}"
    with pytest.raises(RuntimeError, match=code):
        require_publish_ready(str(report_path), pipeline="daily")


def test_shorts_failed_output_entry_is_hard_failure(tmp_path):
    """outputs 裡 short 項目驗收未通過，同樣是 hard failure。"""
    from scripts.orchestrator import require_publish_ready

    manifest = _base_manifest()
    manifest["output_validation"]["short"] = {"status": "failed", "duration_seconds": 6.43}
    report, report_path = _run_qa(tmp_path, manifest)
    assert "short_output_failed" in _hard_codes(report)
    assert report["publish_ready"] is False
    with pytest.raises(RuntimeError, match="short_output_failed"):
        require_publish_ready(str(report_path), pipeline="daily")


def test_shorts_produced_passes_gate(tmp_path):
    """Shorts 有產出且安全區通過時不擋（對照組）。"""
    report, _ = _run_qa(tmp_path, _base_manifest(
        shorts={"shorts_produced": True, "safety_check": {"passed": True}},
    ))
    assert "shorts_not_produced" not in _hard_codes(report)
    assert "shorts_safety_check_failed" not in _hard_codes(report)
    assert report["publish_ready"] is True


def test_shorts_status_threaded_through_audit_outputs(tmp_path, monkeypatch):
    """shorts_status 從 production_core.audit_outputs 一路寫進 manifest、
    再進 QA 報告：Shorts 無產出時整條鏈必須讓 run 失敗，不只在
    daily_shorts_status.json 裡留一筆紀錄。"""
    import json

    from media.production_core import ProductionCore
    from scripts.orchestrator import require_publish_ready

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MANUAL_AUDIO_REVIEW_COMPLETED", "1")
    video = tmp_path / "main.mp4"
    _make_test_video(video, duration=6, with_audio=True, color="0xE8E8E8")
    manifest_path = tmp_path / "main_broll_manifest.json"
    _write_json(manifest_path, {"pipeline": "daily", "visual_timeline": []})
    core = ProductionCore("daily")
    core.audit_outputs(
        str(manifest_path),
        {"main": {"path": str(video), "tolerance": 1.25}},
        shorts_status={"shorts_produced": False, "render_status": "failed",
                       "reason": "No short_video_path returned"},
    )
    with open(manifest_path, encoding="utf-8") as handle:
        manifest = json.load(handle)
    assert manifest.get("shorts", {}).get("shorts_produced") is False, "shorts 狀態沒寫進 manifest"
    qa_path = tmp_path / "production_qa_report.json"
    assert qa_path.is_file(), "audit_outputs 應觸發 QA 報告 ingestion"
    with open(qa_path, encoding="utf-8") as handle:
        report = json.load(handle)
    assert "shorts_not_produced" in _hard_codes(report), f"鏈路斷了：{report.get('hard_failures')}"
    assert report["publish_ready"] is False
    with pytest.raises(RuntimeError, match="shorts_not_produced"):
        require_publish_ready(str(qa_path), pipeline="daily")


# ---------------------------------------------------------------- 人工試聽
def test_manual_listen_pending_blocks_and_completion_unblocks(tmp_path, monkeypatch):
    """人工試聽待辦未完成必須擋下（不是只列警告）；完成訊號進來後才放行。
    其餘條件全部乾淨（母帶達標、字幕對位、亮度合格、Shorts 有產出），
    隔離出人工試聽這一項。"""
    from scripts.orchestrator import require_publish_ready

    monkeypatch.delenv("MANUAL_AUDIO_REVIEW_COMPLETED", raising=False)
    events = _subtitle_events(start=5.0, count=3, step=2.0)
    video = _mastered_video(tmp_path, color="0xE8E8E8", duration=12, events=events)
    manifest = _base_manifest(
        main_path=video,
        main_extra={
            "duration_seconds": 12.0,
            "rendered_scene_relevance_qa": {"status": "ok", "rejected": 0, "accepted": 3},
        },
        shorts={"shorts_produced": True, "safety_check": {"passed": True}},
        subtitle_timeline=events, narration_start=5.0,
    )
    report, report_path = _run_qa(tmp_path, manifest)
    assert "manual_audio_review_pending" in _hard_codes(report), (
        f"人工試聽待辦應擋下：{report['hard_failures']}"
    )
    assert report["publish_ready"] is False
    with pytest.raises(RuntimeError, match="manual_audio_review_pending"):
        require_publish_ready(str(report_path), pipeline="daily")

    # 同一份 run、同一份成片：完成訊號進來後放行。
    monkeypatch.setenv("MANUAL_AUDIO_REVIEW_COMPLETED", "1")
    report2, _ = _run_qa(tmp_path, manifest)
    assert "manual_audio_review_pending" not in _hard_codes(report2), (
        f"完成訊號應放行：{report2['hard_failures']}"
    )
    assert report2["publish_ready"] is True
    require_publish_ready(str(report_path), pipeline="daily")


# ---------------------------------------------------------------- 字幕軌假陰性
def test_subtitle_track_reports_real_embedded_track(tmp_path):
    """audit_audio_qa 沒傳字幕檔時，subtitle_track 必須是成片 mov_text 軌
    的真實檢查結果，不再寫 not_checked（run 49108840641 的假陰性）。"""
    from media.audio import audit_audio_qa

    events = _subtitle_events(start=5.0, count=3, step=2.0)
    with_subs = _mastered_video(tmp_path, name="with_subs.mp4", events=events)
    qa = audit_audio_qa(str(with_subs), duration_seconds=12.0,
                        expected_subtitle_events=events)
    track = qa["subtitle_track"]
    assert track["status"] == "ok", f"有軌成片應報 ok：{track}"
    assert track["source"] == "embedded"
    assert track["event_count"] == 3
    assert abs(track["first_start_seconds"] - 5.0) <= 1.0
    assert abs(track["last_end_seconds"] - 10.5) <= 1.0
    assert qa["embedded_subtitle_track"]["present"] is True
    codes = {item.get("code") for item in qa.get("findings") or []}
    assert "embedded_subtitle_track_misaligned" not in codes

    src = tmp_path / "src.mp4"
    _make_test_video(src, duration=12, with_audio=True)
    qa_no_subs = audit_audio_qa(str(src), duration_seconds=12.0)
    assert qa_no_subs["subtitle_track"]["status"] == "missing", (
        f"無軌成片不得再寫 not_checked：{qa_no_subs['subtitle_track']}"
    )
    assert qa_no_subs["subtitle_track"]["reason"] == "no_embedded_subtitle_track"
    codes_no_subs = {item.get("code") for item in qa_no_subs.get("findings") or []}
    assert "embedded_subtitle_track_missing" in codes_no_subs


def test_subtitle_track_catches_shifted_track(tmp_path, monkeypatch):
    """整體偏移 +5s 的內嵌軌必須被抓到：subtitle_track 報 warning、
    finding 報 misaligned、orchestrator 列 hard failure。
    這是 run 49093969374（+19.56s）同一類錯誤的重演。"""
    from media.audio import audit_audio_qa, mux_subtitle_track, write_subtitle_srt

    monkeypatch.setenv("MANUAL_AUDIO_REVIEW_COMPLETED", "1")
    events = _subtitle_events(start=5.0, count=3, step=2.0)
    src = tmp_path / "src.mp4"
    _make_test_video(src, duration=12, with_audio=True)
    shifted = [
        {**event, "start_seconds": event["start_seconds"] + 5.0,
         "end_seconds": event["end_seconds"] + 5.0}
        for event in events
    ]
    srt_path = tmp_path / "shifted.srt"
    write_subtitle_srt(shifted, str(srt_path), time_offset=0.0)
    muxed = tmp_path / "shifted.mp4"
    result = mux_subtitle_track(str(src), str(srt_path), str(muxed))
    assert result.get("status") == "ok", f"mux 失敗：{result}"

    qa = audit_audio_qa(str(muxed), duration_seconds=12.0,
                        expected_subtitle_events=events)
    assert qa["subtitle_track"]["status"] == "warning", f"偏移軌應報 warning：{qa['subtitle_track']}"
    codes = {item.get("code") for item in qa.get("findings") or []}
    assert "embedded_subtitle_track_misaligned" in codes, f"應抓到錯位：{qa['findings']}"
    finding = next(item for item in qa["findings"]
                   if item.get("code") == "embedded_subtitle_track_misaligned")
    assert abs(finding["offset_seconds"] - 5.0) <= 1.0, f"偏移量應約 +5s：{finding}"

    # 只有口播窗口、沒有預期事件時，首條對 narration_start 也要抓到。
    qa_window = audit_audio_qa(str(muxed), duration_seconds=12.0,
                               narration_start_seconds=5.0)
    window_codes = {item.get("code") for item in qa_window.get("findings") or []}
    assert "embedded_subtitle_track_misaligned" in window_codes

    # 同一份偏移成片進 orchestrator：必須是 hard failure。
    report, _ = _run_qa(tmp_path, _base_manifest(
        main_path=muxed,
        main_extra={"duration_seconds": 12.0},
        subtitle_timeline=events, narration_start=5.0,
    ))
    assert "embedded_subtitle_track_misaligned" in _hard_codes(report), (
        f"偏移軌應列 hard failure：{report['hard_failures']}"
    )
    assert report["publish_ready"] is False


# ---------------------------------------------------------------- 舊報告重算
def test_require_publish_ready_rejects_stale_passing_report(tmp_path):
    """舊版自評寫著 passed／publish_ready=true 的報告，只要內容本身有硬傷
    （亮度／Shorts），gate 重算時也必須擋下，不能讓舊自評背書。"""
    from scripts.orchestrator import require_publish_ready

    report_path = tmp_path / "qa.json"
    _write_json(report_path, {
        "pipeline": "daily",
        "technical_status": "passed",
        "publish_ready": True,
        "outputs": {"main": {
            "status": "passed",
            "rendered_visual_qa": {
                "status": "warning",
                "average_luma": 36.98,
                "warnings": [{"code": "low_average_luma",
                              "average_luma": 36.98, "floor": 40.0}],
            },
        }},
        "shorts": {"shorts_produced": False, "reason": "No short_video_path returned"},
    })
    with pytest.raises(RuntimeError, match="low_average_luma|shorts_not_produced"):
        require_publish_ready(str(report_path), pipeline="daily")


def test_require_publish_ready_passes_clean_stale_report(tmp_path):
    """內容乾淨的舊報告仍放行（對照組：重算不是亂擋）。"""
    from scripts.orchestrator import require_publish_ready

    report_path = tmp_path / "qa.json"
    _write_json(report_path, {
        "pipeline": "daily",
        "technical_status": "passed",
        "publish_ready": True,
        "strict_review_evidence": STRICT_REVIEW_EVIDENCE,
        "outputs": {"main": {"status": "passed"}},
        "shorts": {"shorts_produced": True, "safety_check": {"passed": True}},
        "audio_qa": {"status": "passed", "findings": [],
                     "manual_listen_status": "completed",
                     "manual_review_required": []},
    })
    require_publish_ready(str(report_path), pipeline="daily")


# ---------------------------------------------------------------- True peak
def test_true_peak_alone_is_hard_failure():
    """單獨 true peak 超標必須是 hard failure（整合補漏：第四輪把
    loudness_out_of_range 拆成響度與 true peak 分開報之後，
    true_peak_out_of_range 沒有回到 hard failure 代碼集——run 49093969374
    唯一 hard failure 就是 true peak −0.39 dBTP，拆開後 gate 反而擋不住）。
    只放 true peak 一項 finding、其餘全乾淨：舊程式無 hard failure。"""
    from scripts.orchestrator import _collect_hard_failures

    failures = _collect_hard_failures(
        main_output={},
        outputs={},
        shorts=None,
        audio_qa={"findings": [{
            "code": "true_peak_out_of_range",
            "message": "true peak -0.39 dBTP 超出上限 -1.0 dBTP（響度 -14.15 LUFS 合格）",
            "integrated_loudness_lufs": -14.15,
            "true_peak_dbfs": -0.39,
        }]},
        mastering_summary={"status": "ok"},
    )
    codes = [item.get("code") for item in failures]
    assert "true_peak_out_of_range" in codes, f"true peak 超標卻不是 hard failure：{failures}"


def test_true_peak_over_limit_blocks_publish_gate(tmp_path, monkeypatch):
    """真實過載音訊走完整路徑必須被 gate 擋下：audit_audio_qa 量出
    true_peak_out_of_range → update_production_qa_report → require_publish_ready。
    正弦音量 +18dB（實測 −4.19 LUFS／+0.53 dBTP）。"""
    from media.audio import audit_audio_qa
    from scripts.orchestrator import require_publish_ready

    monkeypatch.setenv("MANUAL_AUDIO_REVIEW_COMPLETED", "1")
    loud = tmp_path / "loud.mp4"
    _make_test_video(loud, duration=6, color="0xE8E8E8", volume_db=18)
    qa = audit_audio_qa(str(loud), duration_seconds=6.0)
    assert any(f.get("code") == "true_peak_out_of_range" for f in qa.get("findings") or []), (
        f"過載音訊應量出 true peak 超標：{qa.get('findings')}")

    report, report_path = _run_qa(tmp_path, _base_manifest(
        main_path=loud,
        main_extra={"duration_seconds": 6.0},
        shorts={"shorts_produced": True, "safety_check": {"passed": True}},
    ))
    assert report["technical_status"] == "failed", "true peak 超標卻仍報 passed"
    assert report["publish_ready"] is False, "true peak 超標卻仍 publish_ready"
    assert "true_peak_out_of_range" in _hard_codes(report), (
        f"缺 true peak hard failure：{report['hard_failures']}")
    with pytest.raises(RuntimeError, match="true_peak_out_of_range"):
        require_publish_ready(str(report_path), pipeline="daily")
