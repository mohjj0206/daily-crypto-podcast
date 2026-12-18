"""Daily 修正第三輪（2026-12-13）小測試。

對照 run 49065438435 的 VERDICT（5/14）逐項修復。每一項都測真正的呼叫路徑／
整合接縫，不只測 helper——上一輪只測 helper 漏掉 media_engine 包裝器致命 bug 的教訓。

執行：PYTHONPATH=. /home/hatch/.venv-test/bin/pytest tests/test_daily_round3_fixes.py -q
"""
import json
import os
import re
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CACHE_LAST_SCRIPT = os.path.join(REPO_ROOT, "cache_last_script.json")


def _make_test_video(path, duration=2, with_audio=True):
    """做一支小測試影片（黑底＋440Hz 正弦音）。"""
    cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=0x090d16:s=320x180:d={duration}"]
    if with_audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}", "-shortest"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if with_audio:
        cmd += ["-c:a", "aac"]
    cmd += [str(path)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)


# ---------------------------------------------------------------- 項目 1：mastering
def test_item1_master_final_video_audio_real_video(tmp_path):
    """master_final_video_audio 在真實小影片上跑通（修 NameError: tempfile）。
    驗響度達標（-14 LUFS ±1.5）且字幕軌真的嵌進去。"""
    from media.audio import has_embedded_subtitle_track, master_final_video_audio

    src = tmp_path / "src.mp4"
    _make_test_video(src, duration=2, with_audio=True)
    out = tmp_path / "out.mp4"
    events = [{"start_seconds": 0.2, "end_seconds": 1.8, "text": "測試字幕"}]
    report = master_final_video_audio(str(src), subtitle_events=events, output_path=str(out))
    assert report.get("status") == "ok", f"mastering 失敗：{report}"
    assert os.path.isfile(out), "輸出影片不存在"
    assert has_embedded_subtitle_track(str(out)) is True, "字幕軌未嵌進 mp4"
    loudness = report.get("integrated_loudness_lufs")
    assert loudness is not None, f"未量到響度：{report}"
    assert abs(loudness - (-14.0)) <= 1.5, f"響度 {loudness} LUFS 未達 -14 ±1.5"


def test_item1_master_inplace_cross_device(tmp_path, monkeypatch):
    """就地覆蓋模式（output_path=None，產線實際路徑）遇跨裝置時不拋 Errno 18。
    run 49078296790：/tmp 與工作目錄不同分割區，os.replace 拋 Errno 18，
    主片與 Shorts 皆在母帶收尾失敗。修法：改用 shutil.move。
    測試把 os.replace 釘成拋 EXDEV——舊程式碼會直接炸掉，新程式碼走
    shutil.move，完全不經過 os.replace。"""
    import errno

    from media.audio import has_embedded_subtitle_track, master_final_video_audio

    src = tmp_path / "src.mp4"
    _make_test_video(src, duration=2, with_audio=True)
    events = [{"start_seconds": 0.2, "end_seconds": 1.8, "text": "測試字幕"}]

    def _raise_exdev(*args, **kwargs):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr("media.audio.os.replace", _raise_exdev)
    report = master_final_video_audio(str(src), subtitle_events=events)
    assert report.get("status") == "ok", f"母帶就地覆蓋失敗：{report}"
    assert has_embedded_subtitle_track(str(src)) is True, "字幕軌未嵌進 mp4"
    loudness = report.get("integrated_loudness_lufs")
    assert loudness is not None and abs(loudness - (-14.0)) <= 1.5, f"響度 {loudness} LUFS 未達 -14 ±1.5"


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)


def test_item1_orchestrator_hard_fail_on_mastering_failed(tmp_path):
    """orchestrator 讀到 mastering failed 的 integrity report 時，
    technical_status 必須是 failed、publish_ready 必須是 False，且有 hard_failures。
    這是真正的呼叫路徑：update_production_qa_report(manifest, integrity)。"""
    from scripts.orchestrator import update_production_qa_report

    manifest_path = tmp_path / "manifest.json"
    integrity_path = tmp_path / "integrity.json"
    output_path = tmp_path / "qa_report.json"
    _write_json(manifest_path, {
        "pipeline": "daily",
        "output_validation": {"main": {"status": "passed"}},
    })
    _write_json(integrity_path, {
        "schema_version": 2,
        "pipeline": "daily",
        "stages": {
            "spoken_chars": 1000,
            "final_audio_mastering": {
                "status": "failed",
                "reason": "final_audio_master_error:NameError",
                "subtitle_track": False,
            },
        },
        "slides": [{"spoken_chars": 1000}],
    })
    update_production_qa_report(
        str(manifest_path), output_path=str(output_path), integrity_path=str(integrity_path)
    )
    with open(output_path, encoding="utf-8") as handle:
        updated = json.load(handle)
    assert updated["technical_status"] == "failed", "mastering 失敗卻仍報 passed"
    assert updated["publish_ready"] is False, "mastering 失敗卻仍 publish_ready"
    assert updated.get("hard_failures"), "沒有 hard_failures 記錄"
    codes = [f.get("code") for f in updated["hard_failures"]]
    assert "final_audio_mastering_failed" in codes, f"hard_failures 未含 mastering：{codes}"


def test_item1_orchestrator_subtitle_missing_is_hard_fail(tmp_path):
    """mastering ok 但成片無字幕軌時，自評也必須是 failed（不是 advisory 放行）。"""
    from scripts.orchestrator import update_production_qa_report

    src = tmp_path / "no_sub.mp4"
    _make_test_video(src, duration=1, with_audio=False)
    manifest_path = tmp_path / "manifest.json"
    integrity_path = tmp_path / "integrity.json"
    output_path = tmp_path / "qa_report.json"
    _write_json(manifest_path, {
        "pipeline": "daily",
        "output_validation": {"main": {"status": "passed", "path": str(src)}},
    })
    _write_json(integrity_path, {
        "schema_version": 2,
        "pipeline": "daily",
        "stages": {
            "spoken_chars": 1000,
            "final_audio_mastering": {"status": "ok", "subtitle_track": False},
        },
        "slides": [{"spoken_chars": 1000}],
    })
    update_production_qa_report(
        str(manifest_path), output_path=str(output_path), integrity_path=str(integrity_path)
    )
    with open(output_path, encoding="utf-8") as handle:
        updated = json.load(handle)
    assert updated["technical_status"] == "failed", "無字幕軌卻仍報 passed"
    assert updated["publish_ready"] is False
    codes = [f.get("code") for f in updated.get("hard_failures", [])]
    assert "subtitle_track_missing" in codes, f"hard_failures 未含字幕缺失：{codes}"


# ---------------------------------------------------------------- 項目 2：縮圖
def test_item2_thumb_full_title_no_truncation(tmp_path):
    """完整標題「比特幣ETF終結六週流出」在 1280x720 縮圖上不截斷、≤2 行，
    且 360px 預覽驗收通過。走真正的繪製路徑（media_engine 包裝器）。"""
    import numpy as np
    from PIL import Image

    import media_engine
    from media.thumbnails import (
        build_daily_thumb_bottom_stats,
        thumb_title_fits,
        validate_thumb_mobile_readability,
    )

    hook = "比特幣ETF終結六週流出"
    font_path = media_engine.get_system_font_path()
    fits, _size, lines = thumb_title_fits(hook, font_path, max_width=1280, max_lines=2)
    assert fits is True, f"標題塞不進兩行：{lines}"
    assert len(lines) <= 2, f"標題超過兩行：{lines}"
    assert "".join(lines) == hook, "標題被截斷"

    out = tmp_path / "thumb.jpg"
    stats = build_daily_thumb_bottom_stats("BTC $47,795", "+2.82%", 7)
    t_img = Image.new("RGB", (1280, 720), "#070b14")
    media_engine._draw_impact_thumb(t_img, hook, [], None, bottom_stats=stats)
    t_img.save(out, "JPEG", quality=92)
    assert os.path.isfile(out)
    im = Image.open(out).convert("RGB")
    assert im.size == (1280, 720)
    result = validate_thumb_mobile_readability(im, hook)
    assert result.get("ok") is True, f"360px 驗收未過：{result}"
    assert result.get("hook_chars") == len(hook)
    # 360px 預覽：標題區仍可讀（有亮色文字像素）。
    preview = im.resize((360, 202))
    arr = np.asarray(preview)
    bright = (arr.mean(axis=2) > 150).sum()
    assert bright > 500, "360px 預覽中標題幾乎不可見"


# ---------------------------------------------------------------- 項目 3：價格同步
def test_item3_script_market_numbers_real_cache():
    """用真實 cache_last_script.json：script_market_numbers 應回劇本裡
    寫的數字（不是渲染時現價）。cache 每集更新，斷言改為不變量：
    回傳的現價／漲幅／恐貪都必須實際出現在劇本文本中，不得硬編碼
    某一集的舊值（舊版寫死 47795/2.82/7，cache 換集即誤報）。"""
    from media.main_renderer import script_market_numbers

    with open(CACHE_LAST_SCRIPT, encoding="utf-8") as handle:
        sdata = json.load(handle)
    price, pct, fng = script_market_numbers(sdata)
    text = json.dumps(sdata, ensure_ascii=False)
    numbers = {
        float(token.replace(",", ""))
        for token in re.findall(r"\d[\d,]*(?:\.\d+)?", text)
    }
    assert price is not None and price in numbers, f"現價 {price} 不在劇本中"
    assert pct is not None and abs(pct) in numbers, f"漲幅 {pct} 不在劇本中"
    assert fng is not None and float(fng) in numbers, f"恐貪 {fng} 不在劇本中"


def test_item3_script_market_numbers_chinese_phrasing():
    """無 BTC 前綴的中文寫法（比特幣站回47,795美元）也要抓得到。"""
    from media.main_renderer import script_market_numbers

    sdata = {
        "visual_slides": [
            {"title": "比特幣站回47,795美元", "body": "比特幣站回47,795美元，漲幅2.82%，恐慌貪婪指數7。"},
        ],
        "full_script": "比特幣站回47,795美元。",
    }
    price, pct, fng = script_market_numbers(sdata)
    assert price == 47795.0, f"中文寫法抓不到現價：{price}"
    assert pct == 2.82, f"中文寫法抓不到漲幅：{pct}"
    assert fng == 7, f"中文寫法抓不到恐貪：{fng}"


def test_item3_script_market_numbers_raises_when_missing():
    """劇本無價時要大聲失敗（raise），不再靜默退回渲染時現價。"""
    from media.main_renderer import script_market_numbers

    sdata = {"slides": [{"title": "市場平靜", "body": "今天沒有什麼大事。"}], "full_script": ""}
    with pytest.raises(RuntimeError):
        script_market_numbers(sdata)


def test_item3_engagement_comment_no_dca():
    """首評論兩分支都不含定投／DCA 字眼，且用劇本數字（$47,795 或 +2.82% 或 恐貪 7），
    絕不用渲染時數字（+0.90%）。評論模板兩分支印的數字不同（DCA 分支印現價，
    非 DCA 分支印漲幅），所以驗「含任一劇本數字」而非「兩者皆有」。"""
    from youtube_uploader import _build_engagement_comment

    for show_dca in (True, False):
        comment = _build_engagement_comment(47795.0, 2.82, 7, show_dca)
        for banned in ("定投", "DCA", "定期定額", "紀律定投"):
            assert banned not in comment, f"首評論仍含 {banned}：{comment}"
        assert "+0.90%" not in comment, f"首評論仍用渲染時漲幅：{comment}"
        assert ("$47,795" in comment or "+2.82%" in comment or "7" in comment), (
            f"首評論未用劇本數字：{comment}"
        )


# ---------------------------------------------------------------- 項目 4：投影片斷字／錯字
def test_item4_condense_no_mid_token_cut():
    """condense_slide_line 不把 ETF／數字切在半截（「美國比特幣現貨E」不得出現）。"""
    from presentation import condense_slide_line

    line = "美國比特幣現貨ETF上週淨流入5.709億美元，終結連續六週流出"
    condensed = condense_slide_line(line)
    assert "現貨E" not in condensed, f"ETF 被切斷：{condensed}"
    assert "5.70" not in condensed or "5.709" in condensed, f"數字被切斷：{condensed}"


def test_item4_weekday_numerals_not_converted():
    """「週四週五」不變「週4週5」。"""
    from scripts.voice_text import normalize_chinese_numerals

    assert normalize_chinese_numerals("錢週一到週三進、週四週五出") == "錢週一到週三進、週四週五出"
    assert normalize_chinese_numerals("週四") == "週四"
    # 數量詞仍轉換（四週 → 4週）。
    assert normalize_chinese_numerals("連續四週流出") == "連續4週流出"


def test_item4_quote_slide_uses_original_short_sentence():
    """引言版型 body ≤40 字時用原文短句，不用自動壓縮。
    走真正的 fill_slide_bodies_from_narration（錨點＋口播解析）。"""
    from presentation import fill_slide_bodies_from_narration

    slides = [{"title": "引言", "body": "", "layout_type": "quote_impact"}]
    full_script = "[SLIDE_1]\n男：開場白先說一句話，比特幣不是投機工具而是長期儲值手段。"
    filled = fill_slide_bodies_from_narration(slides, full_script)
    body = filled[0].get("body", "")
    assert body == "比特幣不是投機工具而是長期儲值手段", f"引言未用原文短句：{body}"


def test_item4_integrity_checker_catches_mid_token_cut():
    """condensed_line_is_intact 回傳問題清單：斷詞時非空，完整時為空。"""
    from presentation import condensed_line_is_intact

    issues = condensed_line_is_intact("美國比特幣現貨E", "美國比特幣現貨ETF上週淨流入")
    assert issues, "斷詞「現貨E」未被抓出"
    assert condensed_line_is_intact("美國比特幣現貨ETF", "美國比特幣現貨ETF上週淨流入") == []


# ---------------------------------------------------------------- 項目 5：全幅 B-roll 不再蓋文字
def test_item5_full_bleed_broll_renders_before_slide_text():
    """episode.tsx：全幅 B-roll 在場景開頭先渲染，晚期蓋住文字的區塊已刪除。"""
    tsx = os.path.join(REPO_ROOT, "revideo_engine", "src", "scenes", "episode.tsx")
    with open(tsx, encoding="utf-8") as handle:
        source = handle.read()
    assert "!isFullBleedBroll" not in source, "早期分支仍排除全幅 B-roll"
    assert "fullBleedClip" not in source, "晚期全幅 B-roll 區塊仍在"
    broll_pos = source.find("B-roll（含全幅）一律在這裡先渲染")
    assert broll_pos > 0, "找不到全幅 B-roll 先渲染的註解"
    # 投影片標題 Txt（ref={titleRef}）的 view.add 應在 B-roll 之後。
    title_pos = source.find("ref={titleRef}", broll_pos)
    assert title_pos > broll_pos, "B-roll 未在投影片標題之前渲染"


# ---------------------------------------------------------------- 項目 6：Shorts
def test_item6_short_progress_bar_outside_panel():
    """Shorts 進度條 top:10.5%，在 panel（top:14%）上方，不劃穿標題。
    （2026-12-16 面板上移修空白：舊 21%/25% 已廢，frame_check 同步 0.105。）"""
    renderer = os.path.join(REPO_ROOT, "media", "short_renderer.py")
    with open(renderer, encoding="utf-8") as handle:
        source = handle.read()
    progress = source[source.find(".short-beat-progress {{"):]
    progress = progress[:progress.find("}}", progress.find("top:")) + 2]
    assert "top:10.5%" in progress, f"進度條未移到 10.5%：{progress[:200]}"
    assert "top:31%" not in source, "進度條仍在 31%（會劃穿標題）"
    assert "top:21%" not in progress, "進度條仍在舊位置 21%"
    assert "top:14% !important" in source, "面板 top:14% 規則遺失"


def test_item6_crop_broll_to_vertical_real_video(tmp_path):
    """crop_broll_to_vertical 把真實橫式 mp4 裁成 1080x1920 直式。"""
    from media.short_renderer import crop_broll_to_vertical

    src = tmp_path / "h.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=red:s=1920x1080:d=1",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src)],
        check=True, capture_output=True, text=True,
    )
    out = crop_broll_to_vertical(str(src))
    assert out is not None, "橫式裁直式失敗"
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=p=0", out],
        check=True, capture_output=True, text=True,
    )
    width, height = probe.stdout.strip().split(",")
    assert (int(width), int(height)) == (1080, 1920), f"裁出尺寸錯誤：{width}x{height}"


def test_item6_cta_capped_by_duration():
    """18 秒總長 CTA ≤5.4 秒（30%），60 秒仍可 10 秒。"""
    from media.short_strategy import build_short_beats

    beats_18 = build_short_beats(
        "比特幣ETF終結六週流出", "市場還在害怕", "資金真的回來了", "完整分析請看正片",
        total_duration=18.0, cta_seconds=10.0,
    )
    cta_18 = [b for b in beats_18 if b.get("role") == "call_to_action"]
    assert len(cta_18) == 1, f"18 秒片應有 1 個 CTA beat：{beats_18}"
    cta_len_18 = cta_18[0]["end_seconds"] - cta_18[0]["start_seconds"]
    assert cta_len_18 <= 5.4 + 0.01, f"18 秒片 CTA {cta_len_18}s 超過 5.4s 上限"
    beats_60 = build_short_beats(
        "比特幣ETF終結六週流出", "市場還在害怕", "資金真的回來了", "完整分析請看正片",
        total_duration=60.0, cta_seconds=10.0,
    )
    cta_60 = [b for b in beats_60 if b.get("role") == "call_to_action"][0]
    cta_len_60 = cta_60["end_seconds"] - cta_60["start_seconds"]
    assert cta_len_60 >= 9.9, f"60 秒片 CTA 應為 10s，得到 {cta_len_60}s"


# ---------------------------------------------------------------- 項目 7：語調
def test_item7_pitch_plan_clamps_adjacent_jumps():
    """Mo 2026-12-15 定版：禁逐句 pitch/rate 情緒標記、統一語速，
    只留自然停頓。excited→serious 交錯的對話，SSML 不得出現任何
    pitch/rate 變化（舊測試要求逐句音高夾限，已與現行規則相反）。"""
    from scripts.voice_text import build_ssml_inner, plan_dialogue_pitches

    dialogues = [
        ("F", "[excited]比特幣ETF終結六週流出！"),
        ("M", "[serious]但是風險還在，槓桿部位要小心。"),
        ("F", "[excited]資金真的回來了！"),
        ("M", "[serious]我們要冷靜看待這個數據。"),
        ("F", "[excited]市場終於轉向！"),
        ("M", "[serious]不過監管的不確定性仍在。"),
    ]
    plan = plan_dialogue_pitches(dialogues)
    assert len(plan) == len(dialogues), "pitch plan 長度不符"
    for (_role, text), start_pitch in zip(dialogues, plan):
        ssml = build_ssml_inner(text, prev_pitch_st=start_pitch)
        assert "pitch=" not in ssml, f"SSML 仍含逐句音高：{ssml[:200]}"
        assert "rate=" not in ssml, f"SSML 仍含逐句語速：{ssml[:200]}"
        assert "<break" in ssml, f"自然停頓遺失：{ssml[:200]}"


def test_item7_ssml_seed_applies_first_sentence_pitch():
    """Mo 2026-12-15：即使帶 prev_pitch_st 種子，excited 第一句也不得
    產生 pitch 標記（統一音高／語速，只留停頓）。"""
    from scripts.voice_text import build_ssml_inner

    ssml = build_ssml_inner("[excited]比特幣ETF終結六週流出！", prev_pitch_st=2.5)
    assert "pitch=" not in ssml, f"excited 仍產生音高標記：{ssml[:300]}"
    assert "rate=" not in ssml, f"excited 仍產生語速標記：{ssml[:300]}"


# ---------------------------------------------------------------- 項目 8：版型多樣
def test_item8_layout_variety_real_script():
    """用真實 2026-12-13 劇本的 14 張投影片跑版型解析＋_layout()，
    相鄰不重複且至少 3 種版型（不再全是 impact_quote）。"""
    from media.revideo_renderer import _layout
    from presentation import alternate_daily_layout, assign_daily_layout

    with open(CACHE_LAST_SCRIPT, encoding="utf-8") as handle:
        sdata = json.load(handle)
    slides = sdata.get("visual_slides") or sdata.get("slides") or []
    assert len(slides) >= 10, f"劇本投影片不足：{len(slides)}"
    layouts = []
    prev = None
    for slide in slides:
        content_layout = assign_daily_layout(slide)
        # 模擬 main_renderer 的 anti-repeat guard：任何版型連續重複都改選。
        if content_layout == prev:
            content_layout = alternate_daily_layout(slide, prev)
        scene = {
            "layout": content_layout,
            "layout_type": content_layout,
            "visual_direction": {"layout": "impact_quote"},
        }
        resolved = _layout(scene)
        layouts.append(resolved)
        prev = resolved
    assert layouts.count("impact_quote") < len(layouts), f"仍全是 impact_quote：{layouts}"
    assert len(set(layouts)) >= 3, f"版型少於 3 種：{layouts}"
    for a, b in zip(layouts, layouts[1:]):
        assert a != b, f"相鄰版型重複：{layouts}"


# ---------------------------------------------------------------- 項目 9：黑名單＋本地優先
def test_item9_rejected_coffee_clip_blacklisted():
    """被拒的喝咖啡片段（Pixabay ID 1797135822607）在黑名單裡。"""
    import broll_engine

    broll_engine._load_history()
    assert broll_engine.is_broll_rejected("1797135822607") is True
    assert broll_engine.is_broll_rejected("reel_horizontal_1797135822607_5.mp4") is True
    assert broll_engine.is_broll_rejected("1797135426860") is False, "不相關的 ID 被誤判"


def test_item9_record_rejected_persists(tmp_path, monkeypatch):
    """record_broll_rejected 寫入後重載仍在黑名單（種子也仍在）。"""
    import broll_engine

    history_path = tmp_path / "broll_history.json"
    monkeypatch.setattr(broll_engine, "_history_file", lambda: str(history_path))
    monkeypatch.setattr(broll_engine, "_history_rejected_ids", set())
    broll_engine.record_broll_rejected("9999999999", "test_reject")
    assert broll_engine.is_broll_rejected("9999999999") is True
    broll_engine._load_history()
    assert broll_engine.is_broll_rejected("9999999999") is True
    assert broll_engine.is_broll_rejected("1797135822607") is True


def test_item9_local_only_flag(monkeypatch):
    """BROLL_LOCAL_ONLY 環境旗標開關正確。"""
    import broll_engine

    monkeypatch.setenv("BROLL_LOCAL_ONLY", "1")
    assert broll_engine.broll_local_only_enabled() is True
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "0")
    assert broll_engine.broll_local_only_enabled() is False
    monkeypatch.setenv("BROLL_LOCAL_ONLY", "yes")
    assert broll_engine.broll_local_only_enabled() is True


# ---------------------------------------------------------------- 項目 10：章節／Hook 卡／片尾
def test_item10_embed_chapters_real_video(tmp_path):
    """embed_chapters_into_mp4 把章節寫進真實 mp4，ffprobe 讀得到。"""
    from media.audio import embed_chapters_into_mp4

    src = tmp_path / "ch.mp4"
    _make_test_video(src, duration=30, with_audio=False)
    chapters = [(0.0, "主題動畫片頭"), (5.0, "本集主題導讀"), (15.0, "比特幣ETF終結六週流出")]
    result = embed_chapters_into_mp4(str(src), chapters)
    assert result.get("status") == "ok", f"章節內嵌失敗：{result}"
    assert result.get("chapter_count") == 3
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_chapters", "-of", "json", str(src)],
        check=True, capture_output=True, text=True,
    )
    data = json.loads(probe.stdout)
    assert len(data.get("chapters", [])) == 3, f"ffprobe 章節數不符：{data}"
    titles = [c.get("tags", {}).get("title") for c in data["chapters"]]
    assert "比特幣ETF終結六週流出" in titles


def test_item10_chapter_embed_revalidates_after_rewrite(tmp_path):
    """章節內嵌改寫 output.mp4 後重新驗收並更新登記（run 49090080339）。

    內嵌前登記的檔案大小/mtime 在內嵌後失效；若不重新驗收，
    get_output_validation 會拒絕（Validated output changed after acceptance）。
    輔助函式內嵌成功後必須重新驗收，讓 get_output_validation 通過。
    對照組只內嵌、不重新驗收，登記就失效——證明測試能抓到這個 bug。
    """
    from media.audio import embed_chapters_into_mp4
    from media.main_renderer import _embed_chapters_and_revalidate
    from media.production_core import ProductionCore

    chapters = [(0.0, "主題動畫片頭"), (1.0, "本集主題導讀")]

    # 對照組：只內嵌、不重新驗收，登記失效（重現 run 49090080339 的失敗）。
    src2 = tmp_path / "output2.mp4"
    _make_test_video(src2, duration=2, with_audio=True)
    core2 = ProductionCore(pipeline="daily")
    core2.validate_output(str(src2), "Daily Main", expected_duration=2.0)
    assert embed_chapters_into_mp4(str(src2), chapters).get("status") == "ok"
    with pytest.raises(RuntimeError, match="changed after acceptance"):
        core2.get_output_validation(str(src2))

    # 輔助函式：內嵌成功後重新驗收，登記更新為含章節的最終成品。
    src = tmp_path / "output.mp4"
    _make_test_video(src, duration=2, with_audio=True)
    core = ProductionCore(pipeline="daily")
    core.validate_output(str(src), "Daily Main", expected_duration=2.0)
    assert _embed_chapters_and_revalidate(core, str(src), chapters, 2.0) is True
    record = core.get_output_validation(str(src))
    assert abs(record["duration_seconds"] - 2.0) < 0.5, f"重新驗收長度不符：{record}"
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_chapters", "-of", "json", str(src)],
        check=True, capture_output=True, text=True,
    )
    assert len(json.loads(probe.stdout).get("chapters", [])) == 2


def test_item10_hook_card_bottom_lines_present(tmp_path):
    """Hook 卡 PNG 底部兩行（免責＋品牌）與底邊金框都在（像素檢查）。
    成片缺失的根因是 avatar_compositor 的底部裁切（見 test_item10_no_bottom_crop），
    這裡驗 PNG 本身正確。"""
    import numpy as np
    from PIL import Image

    import media_engine
    from media.branding import create_hook_card_frame

    out = tmp_path / "hook.png"
    create_hook_card_frame(
        1920, 1080, media_engine.get_system_font_path,
        title="比特幣ETF終結六週流出",
        stat_line="BTC $47,795 (+2.82%) • 恐慌貪婪 7",
        output_path=str(out),
    )
    a = np.asarray(Image.open(out).convert("RGB"))
    for y0, y1, name in [(900, 980, "免責行"), (980, 1060, "品牌行")]:
        region = a[y0:y1, :, :]
        bright = (region.mean(axis=2) > 120).sum()
        assert bright > 1000, f"Hook 卡{name}缺失（亮像素 {bright}）"
    row = a[1023, :, :]
    gold = ((row[:, 0] > 200) & (row[:, 1] > 150) & (row[:, 2] < 100)).sum()
    assert gold > 1500, f"Hook 卡底邊金框缺失（金像素 {gold}）"


def test_item10_no_bottom_crop():
    """avatar_compositor 不再裁切 base 影片底部 20%（Hook 卡底部消失的根因）。
    只查程式碼（註解不算）：裁切／補底色的濾鏡不得出現在可執行行。"""
    compositor = os.path.join(REPO_ROOT, "media", "avatar_compositor.py")
    with open(compositor, encoding="utf-8") as handle:
        lines = handle.readlines()
    code = "\n".join(
        line for line in lines
        if not line.lstrip().startswith("#")
    )
    assert "crop=iw:trunc(ih*0.8" not in code, "底部 20% 裁切仍在"
    assert "pad=iw:ih*1.25" not in code, "底部補底色仍在"


def test_item10_outro_top_border_intact(tmp_path):
    """片尾卡頂部金框完整：logo 下移後不再壓住金框（像素檢查）。"""
    import numpy as np
    from PIL import Image

    import media_engine
    from media.branding import create_outro_frame
    from media.subtitles import wrap_by_width

    out = tmp_path / "outro.png"
    create_outro_frame(
        1920, 1080, media_engine.get_system_font_path, wrap_by_width,
        output_path=str(out),
    )
    a = np.asarray(Image.open(out).convert("RGB"))
    row = a[30, :, :]
    gold = ((row[:, 0] > 200) & (row[:, 1] > 150) & (row[:, 2] < 100))
    # 金框應橫跨整個頂部（x=30–1890），缺口不得超過 10px。
    missing = (~gold[30:1890]).sum()
    assert missing <= 10, f"片尾頂部金框仍有缺口 {missing}px"
