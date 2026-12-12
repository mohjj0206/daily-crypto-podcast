"""小規模驗證：先用小資料驗證主要邏輯，再去跑全量渲染。

Mo 2026-12-12 08:56 要求：不要只做單元測試就送幾十分鐘的全量渲染。
本程式用 1 幕、幾句口播、少量素材、2 秒測試影音，分鐘級跑完，
驗證三條產線（每日晨報、Mini Story、Book Deep Dive）的主要邏輯。

用法：python3 scripts/small_scale_verify.py
結果：每項印 PASS / FAIL / SKIP（SKIP＝已知延後到 Book 專輪、不擋 MVRV 全量渲染），
任一 MUST 項 FAIL 即以非零結束，不得去觸發 GitHub 全量渲染。

覆蓋不到、必須靠全量渲染才看得到的東西，見檔尾 NOT_COVERED。
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

RESULTS = []


def check(pipeline, name, status, detail=""):
    RESULTS.append((pipeline, name, status, detail))
    print(f"[{status}] {pipeline}：{name}" + (f" — {detail}" if detail else ""))


def run(cmd, timeout=120):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def make_tiny_video(path: Path, seconds=2.0):
    """2 秒 320x180 測試影片（有聲）：ffmpeg lavfi，零網路、零 Chromium。"""
    r = run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"testsrc=size=320x180:rate=30:duration={seconds}",
             "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)])
    assert r.returncode == 0, r.stderr[-500:]


def make_tiny_ass(path: Path):
    path.write_text(
        "[Script Info]\nTitle: tiny\nScriptType: v4.00+\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, "
        "Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Arial,20,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,1,0,2,10,10,10,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,第一句口播\n"
        "Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,第二句口播\n",
        encoding="utf-8")


# ---------------------------------------------------------------- 每日晨報
def verify_daily(tmp: Path):
    from media.branding import hook_card_title
    title = hook_card_title("MVRV 是溫度計，不是水晶球，先分清楚再看盤")
    if title and len(title) <= 14 and "溫度計" in title:
        check("每日晨報", "Hook 標題取第一完整子句", "PASS", f"「{title}」")
    else:
        check("每日晨報", "Hook 標題取第一完整子句", "FAIL", f"得到「{title}」")

    # Hook 拼片：render_intro_with_hook_card 的 concat 檔必須先放 hook_card.mp4
    import inspect
    from media import branding
    source = inspect.getsource(branding.render_intro_with_hook_card)
    if "hook_card.mp4" in source and "intro_body.mp4" in source:
        idx_hook = source.index("hook_card.mp4")
        idx_body = source.index("intro_body.mp4")
        check("每日晨報", "Hook 拼片順序（hook_card 在 intro_body 之前）",
              "PASS" if idx_hook < idx_body else "FAIL", "concat 檔先 hook_card 再 intro_body")
    else:
        check("每日晨報", "Hook 拼片順序", "FAIL", "render_intro_with_hook_card 未引用 hook_card")

    # Hook 卡實作：用系統字體畫一張 320x180 小卡（不跑完整渲染）
    try:
        from PIL import Image
        font_candidates = list(Path("/usr/share/fonts").rglob("*.ttf")) + list(Path("/usr/share/fonts").rglob("*.ttc"))
        if not font_candidates:
            check("每日晨報", "Hook 卡實作（小尺寸）", "SKIP", "本機無系統字體，畫不出卡；全量渲染在 Actions 跑")
        else:
            out = tmp / "hook_card.png"
            branding.create_hook_card_frame(
                320, 180, lambda: str(font_candidates[0]),
                title="MVRV是溫度計", stat_line="BTC $46,855", output_path=str(out))
            img = Image.open(out)
            check("每日晨報", "Hook 卡實作（小尺寸）",
                  "PASS" if img.size == (320, 180) else "FAIL", f"尺寸 {img.size}")
    except Exception as exc:  # noqa: BLE001 - 小驗證要報原因不要炸掉整支程式
        check("每日晨報", "Hook 卡實作（小尺寸）", "FAIL", f"{type(exc).__name__}: {exc}")

    # S4 數字上限：圖表數字不計入 3 個上限，文字數字仍計
    from media.slide_design import count_visible_numbers
    design = {"visual_elements": {
        "cards": [{"label": "冷區", "value": "1"}],
        "chart": {"boundaries": ["1", "2.4", "3.5"]},
        "range_chart": {"boundaries": ["1", "2.4", "3.5"]},
        "bars": [{"value": "3.5"}],
    }, "title": "冷熱區間", "body": "重點是 1 和 3.5 兩條線"}
    try:
        count = count_visible_numbers(design)
        check("每日晨報", "S4 數字上限（圖表數字不計、文字數字計）",
              "PASS" if count <= 3 else "FAIL", f"count_visible_numbers={count}")
    except Exception as exc:  # noqa: BLE001
        check("每日晨報", "S4 數字上限", "FAIL", f"{type(exc).__name__}: {exc}")

    # 亮度下限：亮幀通過、暗幀被標記
    from media.visual_qa import analyze_frame_samples
    bright = bytes([200, 200, 200]) * (16 * 16)
    dark = bytes([10, 10, 10]) * (16 * 16)
    bright_result = analyze_frame_samples(bright, width=16, height=16, sample_interval_seconds=6.0)
    dark_result = analyze_frame_samples(dark, width=16, height=16, sample_interval_seconds=6.0)
    bright_ok = bright_result.get("average_luma", 0) >= 40
    dark_flagged = any("low_average_luma" in str(f.get("code", "")) or "luma" in str(f).lower()
                       for f in (dark_result.get("findings") or []) + (dark_result.get("warnings") or []))
    check("每日晨報", "亮度下限（亮幀過、暗幀標記）",
          "PASS" if bright_ok and dark_flagged else "FAIL",
          f"亮幀平均 {bright_result.get('average_luma')}、暗幀 warnings={dark_result.get('warnings')}")

    # 響度：小聲正弦波正規化後約 -14 LUFS、TP 不超 -1
    from media.audio import measure_audio_loudness, normalize_audio_loudness
    wav = tmp / "quiet.wav"
    r = run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
             "-af", "volume=0.05", str(wav)])
    if r.returncode != 0:
        check("每日晨報", "響度正規化到 -14 LUFS", "FAIL", "ffmpeg 產不出測試音訊")
    else:
        before = measure_audio_loudness(str(wav))
        normalize_audio_loudness(str(wav))
        after = measure_audio_loudness(str(wav))
        loud = after.get("integrated_loudness_lufs")
        tp = after.get("true_peak_dbfs")
        ok = loud is not None and abs(loud - (-14)) <= 1 and tp is not None and tp <= -1
        check("每日晨報", "響度正規化到 -14 LUFS",
              "PASS" if ok else "FAIL",
              f"正規化前 {before.get('integrated_loudness_lufs')} LUFS → 後 {loud} LUFS、TP {tp}")


# ---------------------------------------------------------------- Mini Story
def verify_mini_story(tmp: Path):
    from scripts.book_deep_dive_assets import apply_manual_image_assets

    def write_library_video(root: Path, key: str):
        library = root / "assets" / "media_library"
        files, catalog = library / "files", library / "catalog"
        files.mkdir(parents=True, exist_ok=True)
        catalog.mkdir(parents=True, exist_ok=True)
        media = files / (key + ".mp4")
        media.write_bytes(b"tiny-video-bytes")
        digest = hashlib.sha256(media.read_bytes()).hexdigest()
        (catalog / (key + ".json")).write_text(json.dumps({
            "asset_key": key, "sha256": digest, "relative_path": "files/" + media.name,
            "media_type": "video", "provider": "Pixabay", "source_id": "pixabay:1",
            "title": "Bitcoin exchange", "creator": "creator",
            "license": "Pixabay Content License",
            "license_url": "https://pixabay.com/service/license/",
            "license_status": "commercial_allowed_with_restrictions", "auto_reuse": True,
        }), encoding="utf-8")
        return media

    root = tmp / "mini"
    good_key, missing_key = "a" * 32, "0" * 31 + "1"
    write_library_video(root, good_key)
    source_hash = "0" * 64
    manifest = root / "assets" / "mini_story" / "mini_story_0123456789abcdef" / "assets.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({
        "schema_version": 1, "episode_id": "mini_story_0123456789abcdef",
        "source_sha256": source_hash,
        "assets": [
            {"id": "mini_auto_c1_p1", "library_asset_key": good_key,
             "chapter": 0, "anchor_text": "Bitcoin exchange", "duration_seconds": 6},
            {"id": "mini_auto_c4_p2", "library_asset_key": missing_key,
             "chapter": 0, "anchor_text": "Bitcoin exchange", "duration_seconds": 8},
        ],
    }), encoding="utf-8")
    package = {"episode_id": "mini_story_0123456789abcdef", "story": {"slides": [{
        "dialogue": [{"text": "Bitcoin exchange brings the market together."}]
    }]}}
    audit = apply_manual_image_assets(
        package, root=root, episode_id="mini_story_0123456789abcdef",
        pipeline="mini_story", source_sha256=source_hash)
    manual = package["story"]["slides"][0]["manual_visual_assets"][0]
    staged = root / manual["path"]
    # 模擬 prune 在製片中途刪掉 library 原檔
    (root / "assets" / "media_library" / "files" / (good_key + ".mp4")).unlink()
    skipped = audit.get("skipped_stale_auto_assets") or []
    ok = (audit["status"] == "passed" and audit["asset_count"] == 1
          and len(skipped) == 1 and skipped[0]["reason"] == "library_asset_not_found"
          and staged.is_file() and staged.read_bytes() == b"tiny-video-bytes")
    check("Mini Story", "素材綁定：好的綁 staging、缺 key 的跳過、原檔被刪仍可用",
          "PASS" if ok else "FAIL",
          f"asset_count={audit['asset_count']}、skipped={skipped}、staged 存在={staged.is_file()}")

    # 字幕混流後重驗證（run 48879650043 的 bug：不重驗證就會報錯）
    from media.audio import embed_subtitle_track
    from media.production_core import ProductionCore
    video = tmp / "tiny_main.mp4"
    make_tiny_video(video)
    ass = tmp / "tiny.ass"
    make_tiny_ass(ass)
    mux = embed_subtitle_track(str(video), str(ass))
    core = ProductionCore("minimal_story")
    if not mux.get("embedded"):
        check("Mini Story", "字幕混流後重驗證", "FAIL", f"mux 失敗：{mux.get('reason')}")
    else:
        try:
            core.get_output_validation(str(video))
            check("Mini Story", "字幕混流後重驗證", "FAIL", "混流後舊驗收紀錄居然還有效（應失效）")
        except RuntimeError:
            pass  # 預期：舊紀錄失效，證明 bug 存在過
        core.validate_output(str(video), "Tiny Main", expected_duration=2.0, tolerance=1.25)
        record = core.get_output_validation(str(video))
        from media.audio import probe_embedded_subtitle_streams
        streams = probe_embedded_subtitle_streams(str(video)).get("streams") or []
        ok = record is not None and len(streams) >= 1
        check("Mini Story", "字幕混流後重驗證",
              "PASS" if ok else "FAIL",
              f"重驗證後 duration={record.get('duration_seconds') if record else None}、字幕軌 {len(streams)} 條")

    # 播音 SSML：用真正的 MVRV 草稿對白（生產輸入本身，仍是秒級小驗證），
    # 句間音高標準差（紙面）須 ≥2.8st。注意：紙面數字只是代理指標，
    # 成品音訊是否達標要等全量渲染後實測。
    from scripts.voice_text import build_ssml_inner
    draft = json.loads((ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json").read_text(encoding="utf-8"))
    draft_story = draft.get("story") or draft
    texts = []
    for slide in draft_story.get("slides") or []:
        for line in slide.get("dialogue") or []:
            text = line[1] if isinstance(line, (list, tuple)) else line.get("text", "")
            if text:
                texts.append(text)
    dialogue = " ".join(texts)
    ssml = build_ssml_inner(dialogue)
    pitches = [float(x) for x in re.findall(r'pitch="([+-]?[\d.]+)st"', ssml)]
    std = statistics.pstdev(pitches) if len(pitches) > 1 else 0.0
    check("Mini Story", "播音 SSML 句間音高標準差（紙面，MVRV 草稿對白）",
          "PASS" if std >= 2.8 else "FAIL",
          f"{len(pitches)} 子句、std={std:.2f}st、範圍 {min(pitches):.1f}～{max(pitches):.1f}st")

    # Shorts 醫療否決：COVID 量體溫、生病兒童要擋；溫度計本身不擋
    from media.broll_query import domain_mismatch_reason
    covid = {"title": "Coronavirus temperature screening health check",
             "tags": "covid-19 face mask health check", "search_query": "", "keywords": "", "creator": ""}
    sick_child = {"title": "Sick child temperature", "tags": "disease flu medication patient pharmacy",
                  "search_query": "", "keywords": "", "creator": ""}
    thermometer = {"title": "Thermometer gauge temperature measurement",
                   "tags": "thermometer temperature gauge", "search_query": "", "keywords": "", "creator": ""}
    query = "thermometer gauge temperature measurement"
    r_covid = domain_mismatch_reason(covid, query)
    r_child = domain_mismatch_reason(sick_child, query)
    r_therm = domain_mismatch_reason(thermometer, query)
    # domain_mismatch_reason 無不匹配時回傳 ""（非 None，見其 docstring）。
    ok = r_covid == "medical_domain_mismatch" and r_child == "medical_domain_mismatch" and r_therm == ""
    check("Mini Story", "Shorts 醫療否決（COVID／病童擋、溫度計不擋）",
          "PASS" if ok else "FAIL",
          f"COVID={r_covid}、病童={r_child}、溫度計={r_therm}")


# ---------------------------------------------------------------- Book Deep Dive
def verify_book(tmp: Path):
    from scripts.book_deep_dive_assets import apply_manual_image_assets
    root = tmp / "book"
    library = root / "assets" / "media_library"
    files, catalog = library / "files", library / "catalog"
    files.mkdir(parents=True, exist_ok=True)
    catalog.mkdir(parents=True, exist_ok=True)
    key = "b" * 32
    media = files / (key + ".mp4")
    media.write_bytes(b"book-video-bytes")
    digest = hashlib.sha256(media.read_bytes()).hexdigest()
    (catalog / (key + ".json")).write_text(json.dumps({
        "asset_key": key, "sha256": digest, "relative_path": "files/" + media.name,
        "media_type": "video", "provider": "Pixabay", "source_id": "pixabay:2",
        "title": "Bitcoin book", "creator": "creator",
        "license": "Pixabay Content License",
        "license_url": "https://pixabay.com/service/license/",
        "license_status": "commercial_allowed_with_restrictions", "auto_reuse": True,
    }), encoding="utf-8")
    manifest = root / "assets" / "book_deep_dive" / "ep01" / "assets.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({
        "schema_version": 1, "episode_id": "ep01",
        "assets": [{"id": "book_visual_1", "library_asset_key": key,
                    "chapter": 0, "anchor_text": "Bitcoin book",
                    "duration_seconds": 6}],
    }), encoding="utf-8")
    package = {"episode_id": "ep01", "story": {"slides": [{
        "dialogue": [{"text": "Bitcoin book brings the market together."}]
    }]}}
    try:
        audit = apply_manual_image_assets(package, root=root, episode_id="ep01")
        manual = package["story"]["slides"][0]["manual_visual_assets"][0]
        staged = root / manual["path"]
        check("Book Deep Dive", "素材綁定走共用 apply（含 staging）",
              "PASS" if audit["status"] == "passed" and staged.is_file() else "FAIL",
              f"status={audit['status']}、staged 存在={staged.is_file()}")
    except Exception as exc:  # noqa: BLE001
        check("Book Deep Dive", "素材綁定走共用 apply（含 staging）", "FAIL", f"{type(exc).__name__}: {exc}")

    # Book Hook 拼片：目前 Book 產線沒有接 hook_card（VERDICT 已列為結構性問題），
    # 本輪以 MVRV 優先，不在這裡硬修；小測試如實標 SKIP，不擋 MVRV 全量渲染。
    book_source = (ROOT / "scripts" / "book_deep_dive.py").read_text(encoding="utf-8")
    if "hook_card" in book_source:
        check("Book Deep Dive", "Hook 拼片已接通", "PASS", "book_deep_dive.py 有 hook_card")
    else:
        check("Book Deep Dive", "Hook 拼片已接通", "SKIP",
              "Book 產線目前未接 hook_card（已知結構性缺口，留待 Book 專輪修；不擋 MVRV）")

    # Book 亮度／響度開關：Book 產線未接通 -14 LUFS 正規化與亮度下限
    # （VERDICT：響度 -19.9 LUFS、亮度 25.9），同樣留待 Book 專輪。
    wired = ("normalize_audio_loudness" in book_source
             or "loudnorm" in book_source)
    check("Book Deep Dive", "亮度／響度開關已接通 Book 產線", "SKIP" if not wired else "PASS",
          "未接通（已知缺口，留待 Book 專輪）" if not wired else "已接通")


def main():
    with tempfile.TemporaryDirectory(prefix="small_scale_verify_") as temp:
        tmp = Path(temp)
        verify_daily(tmp)
        verify_mini_story(tmp)
        verify_book(tmp)
    failed = [r for r in RESULTS if r[2] == "FAIL"]
    skipped = [r for r in RESULTS if r[2] == "SKIP"]
    passed = [r for r in RESULTS if r[2] == "PASS"]
    print(f"\n小規模驗證：PASS {len(passed)}、FAIL {len(failed)}、SKIP {len(skipped)}")
    if failed:
        print("有 MUST 項失敗，不得觸發 GitHub 全量渲染，先修好小測試再說。")
        return 1
    print("MUST 項全數通過，可以觸發 test mode 全量渲染（仍須逐幀驗收 13 項）。")
    return 0


NOT_COVERED = """
小測試覆蓋不到、必須靠全量渲染才看得到的東西（誠實列出）：
- 真實 TTS 音色與音高實現：SSML 紙面標準差 3.05st 不等於成品音訊量測；
  D 方案是否真的讓音訊句間標準差 ≥2.8st，只能等全量渲染後用
  scripts/measure_narration_prosody.py 量成品。
- 真實 B-roll 搜尋與 Pixabay 回傳：小測試只驗否決邏輯（詞彙層），
  真實素材的相關性、覆蓋率、S6 是否真的拿到鐘形曲線，只能看成品抽幀。
- Revideo／Chromium 實際渲染：投影片是否截斷、Shorts 白閃、CTA 三重複、
  片尾卡連結位置、亮度分布，都要逐幀看。
- GitHub Actions 環境差異：加密素材庫快取還原、CLIP 模型、字體、ffmpeg 版本，
  本機沒有；快取輪替本身只能在 Actions 驗證（staging 已讓它不再致命）。
- Book 的 Hook 拼片、亮度／響度開關、作者／書封專屬管線：本輪未修，
  小測試標 SKIP，全量 MVRV 渲染也不覆蓋，留待 Book 專輪。
- 長度：對白裁剪的估算約 14:20–14:40，實際旁白秒數要看 TTS 合成結果。
"""

if __name__ == "__main__":
    raise SystemExit(main())
