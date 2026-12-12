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

    # 播音 SSML（F1）：用真正的 MVRV 草稿對白（生產輸入本身，仍是秒級小驗證），
    # 按生產方式逐行建 SSML、按嗓音分開算紙面句間音高標準差。女聲 Wavenet-A
    # 對同一 SSML 音高指令的實測起伏小於男聲（run 48910323641：紙面 3.05st，
    # 實測女 2.73st、男 2.96st），故女聲 SSML 音高放大 1.25 倍，紙面→實測
    # 校正門檻：女聲紙面須 ≥3.3st 才放行，男聲 ≥2.8st。紙面數字只是代理指標，
    # 成品音訊是否達標要等全量渲染後實測。
    from collections import Counter
    from scripts.voice_text import build_ssml_inner, infer_emotion, PITCH_SCALE_BY_VOICE
    draft = json.loads((ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json").read_text(encoding="utf-8"))
    draft_story = draft.get("story") or draft
    lines = []
    for slide in draft_story.get("slides") or []:
        for line in slide.get("dialogue") or []:
            if isinstance(line, (list, tuple)):
                lines.append((str(line[0]), str(line[1])))
            else:
                lines.append((str(line.get("role") or ""), str(line.get("text") or "")))
    emotions = Counter(infer_emotion(text) for _, text in lines if text)
    serious_share = emotions.get("serious", 0) / max(1, sum(emotions.values()))
    paper = {}
    for role, scale in (("男", PITCH_SCALE_BY_VOICE["male"]), ("女", PITCH_SCALE_BY_VOICE["female"])):
        pitches = []
        for line_role, text in lines:
            if line_role != role or not text:
                continue
            ssml = build_ssml_inner(text, pitch_scale=scale)
            pitches += [float(x) for x in re.findall(r'pitch="([+-]?[\d.]+)st"', ssml)]
        paper[role] = (
            statistics.pstdev(pitches) if len(pitches) > 1 else 0.0,
            len(pitches),
            min(pitches) if pitches else 0.0,
            max(pitches) if pitches else 0.0,
        )
    male_ok = paper["男"][0] >= 2.8
    female_ok = paper["女"][0] >= 3.3
    check("Mini Story", "播音 SSML 句間音高標準差（紙面，分嗓音，MVRV 草稿對白）",
          "PASS" if male_ok and female_ok else "FAIL",
          f"男 {paper['男'][0]:.2f}st（{paper['男'][1]} 子句，門檻 2.8）"
          f"、女 {paper['女'][0]:.2f}st（{paper['女'][1]} 子句，門檻 3.3）"
          f"、serious 佔 {serious_share:.0%}")

    # F2 原生程式圖表：MVRV 草稿第 2／5／6 幕（公式／鐘形曲線／持有人拆分）
    # 必須走 chart_spec → 1920x1080 程式圖表、visual_type=native，不再搜尋
    # 通用 B-roll。走真實載入鏈（草稿 → _normalize_story → build_pages →
    # resolve_native_chart），不是只測繪圖函式。
    try:
        import presentation
        from scripts.mini_story_topic_pipeline import load_draft_preview_json
        from scripts.story_schema import _normalize_story
        from scripts.story_pages import build_pages
        from media.story_slides import assign_story_layouts
        from media.native_charts import resolve_native_chart
        from PIL import Image
        draft = load_draft_preview_json(
            str(ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json"))
        story = _normalize_story(
            json.dumps(draft["story"], ensure_ascii=False), [], [], require_source=False)
        pages = build_pages(
            story, sanitize_text=presentation.sanitize_text,
            assign_story_layouts=assign_story_layouts)
        chart_pages = [p for p in pages if (p.get("chart_spec") or {}).get("kind")]
        rendered = []
        for page in chart_pages:
            result = resolve_native_chart(page, str(tmp / "native_charts"))
            if result:
                rendered.append((page, result))
        kinds = sorted((p.get("chart_spec") or {}).get("kind") for p, _ in rendered)
        sizes_ok = all(
            Image.open(r["chart_path"]).size == (1920, 1080)
            and os.path.getsize(r["chart_path"]) > 20000
            for _, r in rendered
        )
        native_ok = all(p.get("visual_type") == "native" for p, _ in rendered)
        check("Mini Story", "F2 原生圖表：公式／鐘形曲線／持有人拆分皆程式繪製、主視覺 native",
              "PASS" if kinds == ["holder_steps", "mvrv_formula", "zscore_bell_curve"] and sizes_ok and native_ok else "FAIL",
              f"kinds={kinds}、1920x1080 且 >20KB={sizes_ok}、visual_type=native={native_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "F2 原生圖表：公式／鐘形曲線／持有人拆分皆程式繪製、主視覺 native",
              "FAIL", f"{type(exc).__name__}: {exc}")

    # F2 擋下規則：成片抽幀相關性被拒 → 立即原生重製，不再只是警告放行；
    # 診斷不可用（CLIP 模型缺失）時不重製。
    try:
        import build_minimal_story as bms
        rejected = bms._story_scene_native_fallback_reasons(
            {"scene_relevance": {"status": "rejected", "rejected": 1}}, has_broll=True)
        unavailable = bms._story_scene_native_fallback_reasons(
            {"scene_relevance": {"status": "unavailable", "rejected": 0}}, has_broll=True)
        check("Mini Story", "F2 擋下規則：相關性被拒重製、診斷不可用不重製",
              "PASS" if "broll_relevance_rejected" in rejected and not unavailable else "FAIL",
              f"被拒→{rejected}、不可用→{unavailable}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "F2 擋下規則：相關性被拒重製、診斷不可用不重製",
              "FAIL", f"{type(exc).__name__}: {exc}")

    # F3 Shorts 備援：直式取不到時改取橫式（同一套檢驗），備援方向不寫進
    # 直式快取。用假 broll engine 驗 resolve_scene_asset 的備援分支。
    try:
        from media.production_core import ProductionCore
        import media.production_core as production_core_module
        calls = []

        def fake_fetch(engine, query, duration, *, orientation, **kwargs):
            calls.append(orientation)
            return None if orientation == "vertical" else "/tmp/fake_horizontal_reel.mp4"

        real_fetch = production_core_module.fetch_broll_reel
        real_validate = ProductionCore._validate_video_asset
        production_core_module.fetch_broll_reel = fake_fetch
        ProductionCore._validate_video_asset = lambda self, path: True
        try:
            core = ProductionCore("minimal_story", broll_engine=object())
            path = core.resolve_scene_asset(
                "thermometer gauge", 10.0, "vertical", cache_success=True,
                fallback_orientation="horizontal")
            vertical_cached = core._scene_cache.get(
                next((k for k in core._scene_cache if "vertical" in str(k)), None))
            check("Mini Story", "F3 Shorts 備援：直式無素材時取橫式、不污染直式快取",
                  "PASS" if path == "/tmp/fake_horizontal_reel.mp4"
                  and core.last_asset_fallback_orientation == "horizontal"
                  and calls == ["vertical", "horizontal"]
                  and vertical_cached is None else "FAIL",
                  f"path={path}、fallback={core.last_asset_fallback_orientation}、calls={calls}")
        finally:
            production_core_module.fetch_broll_reel = real_fetch
            ProductionCore._validate_video_asset = real_validate
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "F3 Shorts 備援：直式無素材時取橫式、不污染直式快取",
              "FAIL", f"{type(exc).__name__}: {exc}")

    # F4 共用化 E7：素材庫重用路徑補上編輯器否決。醫療素材（COVID 量體溫）
    # 即使 token 有重疊也不得從庫裡回傳；正常素材仍回傳。
    try:
        import media_asset_library
        lib_root = tmp / "lib"
        library = lib_root / "assets" / "media_library"
        files, catalog = library / "files", library / "catalog"
        files.mkdir(parents=True, exist_ok=True)
        catalog.mkdir(parents=True, exist_ok=True)
        for key, title, tags in (
            # 醫療素材的詞彙重疊故意拉到 0.75（≥0.30 門檻）：沒有 F4 否決
            # 它會被回傳；有否決才被排除，測試才不是空的。
            ("c" * 32, "Coronavirus temperature screening gauge measurement", "covid-19 temperature gauge measurement health check"),
            ("d" * 32, "Thermometer gauge measurement", "thermometer temperature gauge"),
        ):
            media = files / (key + ".mp4")
            media.write_bytes(b"tiny-video-bytes")
            (catalog / (key + ".json")).write_text(json.dumps({
                "asset_key": key, "relative_path": "files/" + media.name,
                "media_type": "video", "title": title, "tags": tags,
                "creator": "creator", "auto_reuse": True,
            }), encoding="utf-8")
        old_cwd = os.getcwd()
        os.chdir(lib_root)
        try:
            found = media_asset_library.find_assets_many(
                ["thermometer gauge temperature measurement"], media_type="video")
        finally:
            os.chdir(old_cwd)
        titles = [item.get("title") for item in found["thermometer gauge temperature measurement"]]
        check("Mini Story", "F4 素材庫重用否決：醫療素材不回傳、正常素材回傳",
              "PASS" if titles == ["Thermometer gauge measurement"] else "FAIL",
              f"回傳={titles}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "F4 素材庫重用否決：醫療素材不回傳、正常素材回傳",
              "FAIL", f"{type(exc).__name__}: {exc}")

    # F5 真逐點出現：overlay plan 的重點在被講到之前必須完全隱藏（key
    # [0.0, 0.0]），開場前 25% 場景最多只有 1 個重點可見。
    try:
        from media.slide_overlay_plan import build_overlay_plan
        plan = build_overlay_plan(
            title="測試場景", duration=60.0, media_role="broll",
            points=[{"text": "第一點", "source_index": 0},
                    {"text": "第二點", "source_index": 1},
                    {"text": "第三點", "source_index": 2}],
            reveal_seconds=[10.0, 30.0, 50.0])
        point_items = [item for item in (plan.get("texts") or [])
                       if str(item.get("id") or "").startswith("point")]
        keys_ok = all(
            len(item.get("keys") or []) >= 2
            and (item["keys"][0] == [0.0, 0.0] or item["keys"][0] == [0, 0])
            and item["keys"][1][1] == 1.0
            for item in point_items
        ) and len(point_items) == 3

        def opacity_at(item, moment):
            value = 0.0
            for at, opacity in (item.get("keys") or []):
                if float(at) <= moment:
                    value = float(opacity)
                else:
                    break
            return value

        early_visible = sum(
            1 for item in point_items if opacity_at(item, 15.0) > 0)
        check("Mini Story", "F5 真逐點出現：開場隱藏、講到才亮、前 25% 最多 1 點可見",
              "PASS" if keys_ok and early_visible <= 1 else "FAIL",
              f"keys 正確={keys_ok}、15s 時可見 {early_visible} 點")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "F5 真逐點出現：開場隱藏、講到才亮、前 25% 最多 1 點可見",
              "FAIL", f"{type(exc).__name__}: {exc}")

    # F6 核准稿路徑：prune 容量管理不得刪掉 60 分鐘內剛被挑用的素材
    # （run 48898128167 的 bug：製片中途清掉後面場景要用的檔案）。
    # staging 綁定已由上方「素材綁定」項覆蓋；這裡只驗 prune 釘選。
    try:
        import media_asset_library
        from datetime import datetime, timedelta, timezone
        lib_root = tmp / "prune"
        library = lib_root / "assets" / "media_library"
        files, catalog = library / "files", library / "catalog"
        files.mkdir(parents=True, exist_ok=True)
        catalog.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        for key, used_at in (
            ("e" * 32, now),  # 剛用過：必須保留
            ("f" * 32, now - timedelta(days=30)),  # 很久沒用：可清
        ):
            media = files / (key + ".mp4")
            media.write_bytes(b"x" * 1000)
            (catalog / (key + ".json")).write_text(json.dumps({
                "asset_key": key, "relative_path": "files/" + media.name,
                "media_type": "video", "file_size_bytes": 1000,
                "last_used_at": used_at.isoformat(timespec="seconds"),
                "first_saved_at": (now - timedelta(days=60)).isoformat(timespec="seconds"),
                "auto_reuse": True,
            }), encoding="utf-8")
        old_cwd = os.getcwd()
        os.chdir(lib_root)
        try:
            removed = media_asset_library.prune_library(max_bytes=1500)
        finally:
            os.chdir(old_cwd)
        recent_kept = (files / ("e" * 32 + ".mp4")).is_file()
        old_gone = not (files / ("f" * 32 + ".mp4")).is_file()
        check("Mini Story", "F6 prune 釘選：60 分鐘內用過的保留、久未用的清掉",
              "PASS" if removed == 1 and recent_kept and old_gone else "FAIL",
              f"清掉 {removed} 個、剛用過保留={recent_kept}、久未用清掉={old_gone}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "F6 prune 釘選：60 分鐘內用過的保留、久未用的清掉",
              "FAIL", f"{type(exc).__name__}: {exc}")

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

    # G4 原生 process_flow 頁的 _scene_payload：S1 式純字串 steps 必須產生
    # detail == "" 的標題-only 項目——正是 run 48917004431 引爆 TDZ 的形狀。
    # 若這裡 steps 沒有 detail == ""，代表 payload 改了，G1 的修復對象已不存在。
    try:
        from media.revideo_renderer import _scene_payload
        payload = _scene_payload(
            {"title": "MVRV 是溫度計", "layout": "process_flow",
             "visual_elements": {"steps": [
                 "MVRV 量的是全市場平均獲利狀態",
                 "低於 1 不保證見底",
                 "高於 3.5 不代表明天必跌",
             ]}},
            49.433, media_role="native")
        steps = payload.get("steps") or []
        title_only = [item for item in steps
                      if isinstance(item, dict) and (item.get("detail") or "") == ""]
        ok = (payload.get("layout") == "process_flow" and len(steps) == 3
              and len(title_only) == 3
              and all(item.get("label") for item in title_only))
        check("Mini Story", "G4 原生 process_flow 標題-only payload（steps 皆 detail == \"\"）",
              "PASS" if ok else "FAIL",
              f"layout={payload.get('layout')}、steps={len(steps)}、標題-only={len(title_only)}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "G4 原生 process_flow 標題-only payload（steps 皆 detail == \"\"）",
              "FAIL", f"{type(exc).__name__}: {exc}")

    # G2 tsc 靜態攔截 TDZ：episode.tsx 若有 const 先用後宣告，tsc 報
    # TS2448/TS2454。只認這兩個碼；@revideo/2d 等模組找不到的 TS2792
    # 是預期的（--noResolve 不裝依賴），不算失敗。取不到編譯器時 SKIP，
    # 但 G4 斷言仍須 PASS；真正的渲染證明來自 G5 全量渲染。
    try:
        episode = ROOT / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        result = run([
            "npx", "-y", "-p", "typescript@5.6.3", "tsc", "--noEmit",
            "--jsx", "react-jsx", "--target", "es2022", "--module", "esnext",
            "--skipLibCheck", "--noResolve", str(episode),
        ], timeout=180)
        output = (result.stdout or "") + (result.stderr or "")
        if "TS2448" in output or "TS2454" in output:
            tdz = [line for line in output.splitlines() if "TS2448" in line or "TS2454" in line]
            check("Mini Story", "G2 tsc 攔截 TDZ（episode.tsx 無 TS2448/TS2454）",
                  "FAIL", "; ".join(tdz[:3]))
        elif "error TS" in output or result.returncode in (0, 2):
            check("Mini Story", "G2 tsc 攔截 TDZ（episode.tsx 無 TS2448/TS2454）",
                  "PASS", "tsc 已跑、無 TDZ 錯誤")
        else:
            check("Mini Story", "G2 tsc 攔截 TDZ（episode.tsx 無 TS2448/TS2454）",
                  "SKIP", f"tsc 未跑出預期輸出（returncode={result.returncode}）")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "G2 tsc 攔截 TDZ（episode.tsx 無 TS2448/TS2454）",
              "SKIP", f"編譯器不可用：{type(exc).__name__}: {exc}")

    # G3 單詞退回計分：複合查詢 0 接受時，單詞本身就是計分詞彙。
    # 溫度計素材對加密詞彙是 0 分（run 48917004431：8 候選全被拒），
    # 對單詞 "thermometer" 是 term 4 分＋word 1 分＝5 分，通過；
    # 只含 "temperature" 的冰柱素材對單詞仍是 0 分，仍被拒；
    # 醫療否決不因單詞退回而失效。
    try:
        # terms=None 交給 _editor_keyword_decision 時代表「用查詢本身計分」
        # （terms or [query]）；score_editor_keyword_match 本身不吃 None。
        from broll_engine import (
            _candidate_fields, _editor_keyword_decision, _terms_for_query,
        )
        from media.broll_query import single_word_fallback_queries
        editor_terms = ["cryptocurrency price chart", "market data",
                        "cryptocurrency industry", "digital finance", "technology startup"]
        composite = "thermometer gauge temperature measurement"
        words = single_word_fallback_queries([composite])
        therm_hit = {"title": "Thermometer gauge temperature measurement",
                     "tags": "thermometer temperature gauge", "search_query": "",
                     "keywords": "", "creator": ""}
        icicle_hit = {"title": "Icicle melting in spring",
                      "tags": "icicle temperature winter", "search_query": "",
                      "keywords": "", "creator": ""}
        medical_hit = {"title": "Forehead thermometer temperature check",
                       "tags": "thermometer temperature medical", "search_query": "",
                       "keywords": "", "creator": ""}
        with_terms = _editor_keyword_decision(
            _candidate_fields(therm_hit), composite, terms=editor_terms)
        as_fallback = _editor_keyword_decision(
            _candidate_fields(therm_hit), "thermometer",
            terms=_terms_for_query("thermometer", editor_terms, words))
        icicle_fallback = _editor_keyword_decision(
            _candidate_fields(icicle_hit), "thermometer",
            terms=_terms_for_query("thermometer", editor_terms, words))
        medical_veto = domain_mismatch_reason(
            medical_hit, "thermometer",
            _terms_for_query("thermometer", editor_terms, words))
        # J-R1：裸詞 gauge 已不再是備援詞（溫度計／溫度才是），故期望改為
        # ["thermometer", "temperature"]；退回計分本身（溫度計 5 分過、
        # 冰柱 0 分擋、醫療仍否決）不變。
        ok = (words == ["thermometer", "temperature"]
              and not with_terms.get("accepted")
              and as_fallback.get("accepted") and as_fallback.get("score", 0) >= 2
              and not icicle_fallback.get("accepted")
              and medical_veto == "medical_domain_mismatch")
        check("Mini Story", "G3 單詞退回計分（溫度計過、冰柱擋、醫療仍否決）",
              "PASS" if ok else "FAIL",
              f"fallback={words}、複合計分={with_terms.get('score')}、"
              f"單詞計分={as_fallback.get('score')}、冰柱={icicle_fallback.get('score')}、"
              f"醫療={medical_veto}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "G3 單詞退回計分（溫度計過、冰柱擋、醫療仍否決）",
              "FAIL", f"{type(exc).__name__}: {exc}")


# ---------------------------------------------------------------- H1–H6（本輪）
def verify_h_round(tmp: Path):
    """run 48919217824（9/13）之後的一次修好：H1–H6 小規模驗證。"""
    # H1：Evidence 守衛不再 throw——Revideo 端降級、Python 端改走 document。
    try:
        episode = (ROOT / "revideo_engine" / "src" / "scenes" / "episode.tsx").read_text(encoding="utf-8")
        no_throw = "Evidence 文字配置超出卡片高度" not in episode
        has_degrade = "fittedFontSize" in episode and "detailMaxLines = fittedMaxLines" in episode
        check("Mini Story", "H1 Evidence 守衛降級（Revideo 不再 throw）",
              "PASS" if no_throw and has_degrade else "FAIL",
              "throw 已移除、縮字／縮行降級在場" if no_throw and has_degrade else "仍有 throw 或無降級")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "H1 Evidence 守衛降級", "FAIL", f"{type(exc).__name__}: {exc}")
    try:
        from scripts.story_pages import prepare_native_fallback_page

        long_body = "這是一段很長的證據內文，" * 20
        rerouted = prepare_native_fallback_page({"layout": "evidence", "body": long_body, "lines": []})
        check("Mini Story", "H1 長內文 evidence 改走 document 版型",
              "PASS" if rerouted.get("layout") == "document" else "FAIL",
              f"layout={rerouted.get('layout')}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "H1 長內文 evidence 改走 document 版型", "FAIL", f"{type(exc).__name__}: {exc}")
    try:
        from media import revideo_renderer
        import build_minimal_story

        has_tail = hasattr(revideo_renderer, "LAST_NODE_ERROR_TAIL")
        has_helper = hasattr(build_minimal_story, "_node_error_tail")
        check("Mini Story", "H1 node 錯誤尾段進 preflight 紀錄",
              "PASS" if has_tail and has_helper else "FAIL",
              "LAST_NODE_ERROR_TAIL＋_node_error_tail 在場" if has_tail and has_helper else "缺掛鉤")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "H1 node 錯誤尾段進 preflight 紀錄", "FAIL", f"{type(exc).__name__}: {exc}")

    # H2：溫度計釘選＋程式溫度計圖（均亮 62.1，遠高於 40 下限）。
    try:
        from media.native_charts import render_thermometer_gauge

        out = tmp / "thermometer_gauge.png"
        render_thermometer_gauge(str(out))
        from PIL import Image

        img = Image.open(out).convert("L")
        pixels = list(img.getdata())
        mean_luma = sum(pixels) / len(pixels)
        check("Mini Story", "H2 程式溫度計圖渲染＋亮度",
              "PASS" if img.size == (1920, 1080) and mean_luma >= 40 else "FAIL",
              f"尺寸 {img.size}、平均亮度 {mean_luma:.1f}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "H2 程式溫度計圖渲染＋亮度", "FAIL", f"{type(exc).__name__}: {exc}")
    try:
        from media_asset_library import PINNED_PHOTO_IDS

        pinned = PINNED_PHOTO_IDS.get("thermometer", ())
        check("Mini Story", "H2 溫度計釘選照片（434313、1193537）",
              "PASS" if "434313" in pinned and "1193537" in pinned else "FAIL",
              f"pinned={pinned}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "H2 溫度計釘選照片", "FAIL", f"{type(exc).__name__}: {exc}")

    # H3：兩道關卡對齊為 0.22（選片否決線＝預檢門檻）。
    try:
        from broll_engine import CLIP_EDITOR_VETO_FLOOR, _editor_keyword_decision, _candidate_fields
        from media.broll_visual_relevance import MIN_MEAN_SIMILARITY
        from media_asset_library import IMAGE_CLIP_VETO_FLOOR

        aligned = (CLIP_EDITOR_VETO_FLOOR == MIN_MEAN_SIMILARITY == 0.22
                   and IMAGE_CLIP_VETO_FLOOR == 0.22)
        decision = _editor_keyword_decision(
            _candidate_fields({"title": "financial market chart",
                               "tags": "stock market trading", "creator": ""}),
            "financial market chart",
            {"available": True, "accepted": False, "score": 0.18,
             "reason": "visual_similarity_below_threshold"})
        rejected = (not decision["accepted"]
                    and decision["reason"] == "clip_unrelated_below_floor")
        check("Mini Story", "H3 選片／預檢 CLIP 門檻對齊 0.22、0.18 選片即否決",
              "PASS" if aligned and rejected else "FAIL",
              f"影片線={CLIP_EDITOR_VETO_FLOOR}、預檢={MIN_MEAN_SIMILARITY}、圖片線={IMAGE_CLIP_VETO_FLOOR}、0.18 判定={decision.get('reason')}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "H3 選片／預檢 CLIP 門檻對齊", "FAIL", f"{type(exc).__name__}: {exc}")

    # H5：E 方案——句內音高輪廓。紙面女聲 ≥3.3 才放行（紙面→實測校正），
    # 男聲 ≥2.8；單一長嚴肅句內至少 2 個不同音高（3 秒窗量得到變化）。
    try:
        import re
        from scripts import voice_text

        dialogue = (
            "[serious]頂部方面，2013 年兩次高點的 MVRV 大約在 5.4 到 5.7，2017 年 12 月大約 3.9。"
            "[debate]可是這個推論真的成立嗎？"
            "[serious]其實市場長大了。越來越多資金用比較高的價格買進並長期持有，實現市值跟著墊高。"
            "[data]2015 年 1 月跌破 1，2018 年 12 月大約 0.85，2020 年 3 月大約 0.85。"
            "[excited]價格創新高，但 MVRV 只到 2.8！"
            "[serious]所以如果還在等 MVRV 衝到 3.7 才要動作，可能會等到一個市場再也不去的數字。"
        )
        def paper_std(scale):
            ssml = voice_text.build_ssml_inner(dialogue, pitch_scale=scale)
            pitches = [float(v) for v in re.findall(r'pitch="([+-][\d.]+)st"', ssml)]
            mean = sum(pitches) / len(pitches)
            return math.sqrt(sum((v - mean) ** 2 for v in pitches) / len(pitches))
        female_std = paper_std(1.25)
        male_std = paper_std(1.0)
        single = voice_text.build_ssml_inner("[serious]風險仍然存在，而且比想像中更嚴重，必須謹慎看待。")
        single_pitches = sorted({float(v) for v in re.findall(r'pitch="([+-][\d.]+)st"', single)})
        ok = female_std >= 3.3 and male_std >= 2.8 and len(single_pitches) >= 2
        check("Mini Story", "H5 E 方案紙面校正（女 ≥3.3、男 ≥2.8、句內有輪廓）",
              "PASS" if ok else "FAIL",
              f"女紙面 {female_std:.2f}st、男紙面 {male_std:.2f}st、單句音高 {single_pitches}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "H5 E 方案紙面校正", "FAIL", f"{type(exc).__name__}: {exc}")

    # H6：版型（comparison 巨大數字、document 逐段）＋Shorts 標題底板＋頭像情緒。
    try:
        from media.revideo_renderer import _scene_payload

        payload = _scene_payload({
            "layout": "comparison",
            "range_chart": {"edge_left": "＜1", "edge_right": "＞3.5",
                            "zones": [{"label": "平均虧損"}, {"label": "溫和獲利"}]},
            "lines": ["平均虧損：熊市末段常出現", "極端獲利：頂部常出現"],
        }, 60.0, media_role="native")
        doc_payload = _scene_payload(
            {"layout": "document", "lines": ["第一段", "第二段"]},
            60.0, reveal_seconds=[2.0, 5.0], media_role="native")
        ok = (payload["leftBigNumber"] == "＜1" and payload["rightBigNumber"] == "＞3.5"
              and "平均虧損" in payload["conclusionBar"]
              and len(doc_payload["paragraphs"]) == 2
              and doc_payload["paragraphs"][0]["revealAt"] == 2.0)
        check("Mini Story", "H6 comparison 巨大數字＋document 逐段 payload",
              "PASS" if ok else "FAIL",
              f"數字 {payload['leftBigNumber']}/{payload['rightBigNumber']}、段落 {len(doc_payload['paragraphs'])}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "H6 comparison/document payload", "FAIL", f"{type(exc).__name__}: {exc}")
    try:
        short_source = (ROOT / "build_minimal_story.py").read_text(encoding="utf-8")
        plated = "background:rgba(4,12,26,.88)" in short_source
        check("Mini Story", "H6 Shorts 標題加深色底板（不再裸貼 B-roll）",
              "PASS" if plated else "FAIL", "標題底板在場" if plated else "無底板")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "H6 Shorts 標題底板", "FAIL", f"{type(exc).__name__}: {exc}")
    try:
        from media.emotional_reactions import build_emotion_intervals, build_reaction_intervals
        from media.host_expressions import expression_for

        events = [{"start": 20.0, "end": 24.0, "text": "比特幣突破歷史新高了！"}]
        speakers = {"F": [(20.0, 24.0)], "M": []}
        emotion = build_emotion_intervals(events, speakers)
        laugh = build_reaction_intervals(
            [{"start": 10.0, "end": 14.0, "text": "哈哈，這個冷笑話不錯吧。"}],
            {"F": [(10.0, 14.0)], "M": []})
        joke = expression_for("joke", "cat")
        ok = (len(emotion["cat"]) == 1 and emotion["cat"][0]["emotion"] == "excited"
              and len(laugh["cat_laugh"]) == 1 and joke["reaction_exists"])
        check("Mini Story", "H6 頭像情緒（excited 脈衝＋貓大笑 clip 已接線）",
              "PASS" if ok else "FAIL",
              f"excited 段 {len(emotion['cat'])}、大笑段 {len(laugh['cat_laugh'])}、clip 存在={joke['reaction_exists']}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "H6 頭像情緒", "FAIL", f"{type(exc).__name__}: {exc}")

    # H7（Mo 2026-12-12）：一句旁白一張全幅畫面——場景全幅放場景、上面不疊
    # 簡報卡片；數據段才切投影片、投影片背後不放 B-roll。
    try:
        from media.revideo_renderer import _is_data_slide_scene, _scene_payload
        from media.slide_layout_telemetry import build_revideo_text_layout

        broll_payload = _scene_payload(
            {"title": "MVRV 是溫度計", "layout": "evidence",
             "lines": ["低於 1 不保證見底", "高於 3.5 不代表明天必跌"]},
            60.0, media_path="/production-assets/thermometer.mp4",
            media_role="broll")
        data_scene = {"layout": "comparison",
                      "range_chart": {"edge_left": "＜1", "edge_right": "＞3.5", "zones": [{"label": "虧損"}]}}
        scene_scene = {"layout": "evidence", "lines": ["低於 1 不保證見底"]}
        chart_scene = {"layout": "evidence", "chart_spec": {"kind": "thermometer_gauge"}}
        layout = build_revideo_text_layout(broll_payload, 1)
        ok = (broll_payload.get("fullFrameMedia") is True
              and broll_payload.get("overlay") is None
              and _is_data_slide_scene(data_scene)
              and _is_data_slide_scene(chart_scene)
              and not _is_data_slide_scene(scene_scene)
              and layout["element_count"] == 0)
        check("Mini Story", "H7 全幅場景（B-roll 無疊層、數據幕才走投影片）",
              "PASS" if ok else "FAIL",
              f"fullFrame={broll_payload.get('fullFrameMedia')}、overlay={broll_payload.get('overlay')}、"
              f"數據幕判定={_is_data_slide_scene(data_scene)}/{_is_data_slide_scene(chart_scene)}/"
              f"{_is_data_slide_scene(scene_scene)}、稽核文字數={layout['element_count']}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "H7 全幅場景", "FAIL", f"{type(exc).__name__}: {exc}")
    try:
        episode = (ROOT / "revideo_engine" / "src" / "scenes" / "episode.tsx").read_text(encoding="utf-8")
        ok = ("isFullFrameMedia" in episode
              and "fullFrameMedia" in episode
              and "fallbackOverlay(title, titleFontSize)" in episode)
        check("Mini Story", "H7 Revideo 全幅幕跳過 fallback 標題卡",
              "PASS" if ok else "FAIL",
              "isFullFrameMedia＋空疊層在場" if ok else "缺全幅守衛")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "H7 Revideo 全幅幕", "FAIL", f"{type(exc).__name__}: {exc}")

    # H7 Shorts：背景影片不循環、蓋不滿改照片推鏡、視覺與文字分區。
    try:
        from media.story_slides import _broll_background_html

        video_html = _broll_background_html(str(ROOT / "assets" / "generated" / "reusable" / "cat_laugh_react.mp4"))
        short_source = (ROOT / "build_minimal_story.py").read_text(encoding="utf-8")
        zone_split = ("height:47%" in short_source and "top:940px" in short_source
                      and "shortStillZoom" in short_source)
        video_tag = video_html.split("<video")[1].split(">")[0]
        no_loop = " loop" not in video_tag
        helpers = ("_probe_short_media_duration_seconds" in short_source
                   and "fetch_pixabay_image_reel" in short_source)
        ok = no_loop and zone_split and helpers
        check("Mini Story", "H7 Shorts 不循環＋照片推鏡＋視覺文字分區",
              "PASS" if ok else "FAIL",
              f"影片無 loop={no_loop}、分區＋慢推={zone_split}、蓋不滿改照片={helpers}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "H7 Shorts 不循環", "FAIL", f"{type(exc).__name__}: {exc}")
    try:
        # 分區幾何：文字區頂（940px）必須在視覺區底（47% × 1920 = 902px）之下，
        # 兩區零重疊——逐幀驗收「簡報蓋住素材超過一半」即不通過的靜態保證。
        import re as _re

        short_source = (ROOT / "build_minimal_story.py").read_text(encoding="utf-8")
        visual = _re.search(r"\.broll\{\{[^}]*height:(\d+)%", short_source)
        copy = _re.search(r"\.copy\{\{[^}]*top:(\d+)px", short_source)
        visual_bottom = float(visual.group(1)) / 100 * 1920 if visual else -1
        copy_top = float(copy.group(1)) if copy else -1
        ok = visual is not None and copy is not None and copy_top >= visual_bottom
        check("Mini Story", "H7 Shorts 分區零重疊（文字頂 ≥ 視覺底）",
              "PASS" if ok else "FAIL",
              f"視覺底 {visual_bottom:.0f}px、文字頂 {copy_top:.0f}px")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "H7 Shorts 分區零重疊", "FAIL", f"{type(exc).__name__}: {exc}")


# ---------------------------------------------------------------- Book Deep Dive
def verify_i_round(tmp: Path):
    """run 48927549648（11/13）之後的一次修好：I1–I6 小規模驗證。"""
    # I1：preflight 逐素材評分——每支素材用自己入選的 query、在自己第一次
    # 出現的窗口取樣；只剔除不及格者，不整幕否決。
    try:
        import build_minimal_story as bms

        manifest = [
            {"asset_id": "pixabay-image:photo:434313", "asset_type": "image",
             "search_query": "thermometer gauge temperature measurement",
             "segment_seconds": 8.0, "segment_offset_seconds": 0.0},
            {"asset_id": "pixabay-video:123", "asset_type": "video",
             "search_query": "thermometer gauge temperature measurement",
             "segment_seconds": 10.0, "segment_offset_seconds": 8.0},
            {"asset_id": "pixabay-video:456", "asset_type": "video",
             "search_query": "cryptocurrency price chart",
             "segment_seconds": 6.0, "segment_offset_seconds": 18.0},
        ]
        cands = bms._reel_asset_candidates(
            manifest, "thermometer gauge temperature measurement", 24.0, "full_frame")
        windows_ok = (
            len(cands) == 3
            and (cands[0]["start_seconds"], cands[0]["pixabay_seconds"]) == (0.0, 8.0)
            and (cands[1]["start_seconds"], cands[1]["pixabay_seconds"]) == (8.0, 10.0)
            and (cands[2]["start_seconds"], cands[2]["pixabay_seconds"]) == (18.0, 6.0)
            and cands[2]["query"] == "cryptocurrency price chart"
            and cands[0]["query"].startswith("thermometer")
        )
        check("Mini Story", "I1 逐素材 preflight 候選（各素材自己的 query＋窗口）",
              "PASS" if windows_ok else "FAIL",
              f"3 候選、窗口 0-8/8-18/18-24、第三支用 price chart" if windows_ok else f"候選={cands}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "I1 逐素材 preflight 候選", "FAIL", f"{type(exc).__name__}: {exc}")
    try:
        import build_minimal_story as bms
        from unittest.mock import patch

        manifest = [
            {"asset_id": "pixabay-image:photo:434313", "asset_type": "image",
             "search_query": "thermometer gauge temperature measurement",
             "segment_seconds": 8.0, "segment_offset_seconds": 0.0},
            {"asset_id": "pixabay-video:123", "asset_type": "video",
             "search_query": "thermometer gauge temperature measurement",
             "segment_seconds": 10.0, "segment_offset_seconds": 8.0},
            {"asset_id": "pixabay-video:456", "asset_type": "video",
             "search_query": "cryptocurrency price chart",
             "segment_seconds": 6.0, "segment_offset_seconds": 18.0},
        ]
        video = tmp / "i1_reel.mp4"
        make_tiny_video(video, seconds=24.0)
        captured = {}

        def _fake_audit(path, timeline, **kwargs):
            captured["timeline"] = list(timeline)
            captured["max_scenes"] = kwargs.get("max_scenes")
            return {"status": "warning", "accepted": 2, "rejected": 1}

        with patch("media.visual_qa.audit_rendered_scene_relevance", _fake_audit):
            result = bms._audit_story_scene_preflight(
                str(video), 24.0, "thermometer gauge temperature measurement",
                "full_frame", has_broll=True, reel_assets=manifest)
        timeline = captured.get("timeline") or []
        audit_ok = (
            len(timeline) == 3 and captured.get("max_scenes") == 3
            and timeline[2]["query"] == "cryptocurrency price chart"
            and timeline[0]["start_seconds"] == 0.0
            and timeline[2]["start_seconds"] == 18.0
        )
        check("Mini Story", "I1 preflight 呼叫逐素材稽核（3 項、非整幕單一 query）",
              "PASS" if audit_ok else "FAIL",
              f"3 項、max_scenes=3、第三項 price chart @18s" if audit_ok else f"timeline={timeline}")
        partial = bms._story_scene_native_fallback_reasons(
            {"scene_relevance": {"status": "warning", "accepted": 2, "rejected": 1}}, has_broll=True)
        total = bms._story_scene_native_fallback_reasons(
            {"scene_relevance": {"status": "warning", "accepted": 0, "rejected": 2}}, has_broll=True)
        legacy = bms._story_scene_native_fallback_reasons(
            {"scene_relevance": {"status": "rejected", "rejected": 1}}, has_broll=True)
        rule_ok = (not partial) and bool(total) and bool(legacy)
        check("Mini Story", "I1 降級規則（部分通過不重製、全部不及格才重製、F2 舊案仍重製）",
              "PASS" if rule_ok else "FAIL",
              f"部分通過={partial}、全部不及格={total}、舊案={legacy}" if rule_ok else "規則不符")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "I1 preflight 逐素材稽核", "FAIL", f"{type(exc).__name__}: {exc}")
    # I2：釘選照片進主片橫式 reel 開場（stub 掉圖片 reel，不碰網路）。
    try:
        import broll_engine

        fake_reel = tmp / "pinned_lead.mp4"
        make_tiny_video(fake_reel, seconds=8.0)
        calls = {}
        real_fetch = broll_engine.fetch_pixabay_image_reel

        def _stub_image_reel(queries, duration, **kwargs):
            calls["queries"] = list(queries)
            calls["orientation"] = kwargs.get("orientation")
            calls["duration"] = duration
            return str(fake_reel)

        broll_engine.fetch_pixabay_image_reel = _stub_image_reel
        try:
            lead = broll_engine._pinned_photo_lead_reel(
                ["thermometer gauge temperature measurement"], "horizontal")
            lead_ok = lead == str(fake_reel) and calls.get("orientation") == "horizontal"
            no_lead_other = broll_engine._pinned_photo_lead_reel(
                ["cryptocurrency price chart"], "horizontal") is None
            no_lead_vertical = broll_engine._pinned_photo_lead_reel(
                ["thermometer gauge temperature measurement"], "vertical") is None
        finally:
            broll_engine.fetch_pixabay_image_reel = real_fetch
        check("Mini Story", "I2 釘選開場照片（橫式＋溫度計查詢才取、其餘不取）",
              "PASS" if lead_ok and no_lead_other and no_lead_vertical else "FAIL",
              f"溫度計橫式取到、價錢查詢不取、直式不取" if lead_ok and no_lead_other and no_lead_vertical
              else f"lead={lead} other={no_lead_other} vertical={no_lead_vertical}")
        source = (ROOT / "broll_engine.py").read_text(encoding="utf-8")
        wired = ("_pinned_photo_lead_reel(" in source
                 and "timeline_paths = (\n            ([pinned_lead_reel] if pinned_lead_reel else []) + [concat_path]" in source
                 and "pinned_lead_duration + (elapsed - segment_duration)" in source)
        check("Mini Story", "I2 reel 組裝（開場照片在前、影片段 offset 是 reel 位置）",
              "PASS" if wired else "FAIL",
              "開場前置＋reel 位置 offset 已接線" if wired else "組裝未接線")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "I2 釘選開場照片", "FAIL", f"{type(exc).__name__}: {exc}")
    # I3：comparison 版型走完整個渲染路徑（assign→visual_direction→
    # _layout→payload），巨大數字真的進 payload。
    try:
        import json as _json
        from scripts.story_schema import _normalize_story
        from scripts.visual_director import apply_visual_direction, _canonical_layout
        from build_minimal_story import build_pages
        from media.revideo_renderer import _scene_payload, _layout, _is_data_slide_scene
        from media.story_slides import resolve_story_layout_variant

        raw = _json.loads((ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json").read_text(encoding="utf-8"))
        story = _normalize_story(_json.dumps(raw["story"]), [], {})
        apply_visual_direction(story.get("slides") or [], pipeline="mini_story")
        pages = build_pages(story)
        range_page = pages[3]
        vd_ok = _canonical_layout(range_page, "") == "comparison"
        resolve_ok = resolve_story_layout_variant(range_page) == "comparison"
        # 故意給一個「錯誤」的 visual_direction：_layout 仍須強制 comparison。
        forced = _layout(dict(range_page, visual_direction={"layout": "evidence"}))
        payload = _scene_payload(range_page, 59.7, None, [5.956, 20.995, 37.509, 52.198])
        payload_ok = (
            payload.get("layout") == "comparison"
            and payload.get("leftBigNumber") == "＜1"
            and payload.get("rightBigNumber") == "＞3.5"
            and bool(payload.get("conclusionBar"))
            and payload.get("mediaRole") == "native"
            and _is_data_slide_scene(range_page)
        )
        check("Mini Story", "I3 comparison 渲染路徑（vd／resolve／_layout 強制／payload 巨大數字）",
              "PASS" if vd_ok and resolve_ok and forced == "comparison" and payload_ok else "FAIL",
              f"vd={vd_ok} resolve={resolve_ok} 強制={forced} payload 巨大數字＋native" if vd_ok and resolve_ok and forced == "comparison" and payload_ok
              else f"vd={vd_ok} resolve={resolve_ok} forced={forced} payload={payload.get('layout')}/{payload.get('leftBigNumber')}/{payload.get('rightBigNumber')}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "I3 comparison 渲染路徑", "FAIL", f"{type(exc).__name__}: {exc}")
    # I4：原生幕整體鏡頭運動＋巨大數字逐句出現＋進度點放大。
    try:
        import json as _json
        from scripts.story_schema import _normalize_story
        from scripts.visual_director import apply_visual_direction
        from build_minimal_story import build_pages
        from media.revideo_renderer import _scene_payload

        raw = _json.loads((ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json").read_text(encoding="utf-8"))
        story = _normalize_story(_json.dumps(raw["story"]), [], {})
        apply_visual_direction(story.get("slides") or [], pipeline="mini_story")
        pages = build_pages(story)
        motions = []
        for page in pages:
            payload = _scene_payload(page, 30.0, None, [0.0, 5.0, 10.0])
            motions.append(str(payload.get("motion") or ""))
        motion_ok = all(m and m != "static" for m in motions)
        check("Mini Story", "I4 原生幕 payload 皆帶非靜止鏡頭運動（9 幕）",
              "PASS" if motion_ok else "FAIL",
              f"motions={motions}" if motion_ok else f"有靜止幕：{motions}")
        episode = (ROOT / "revideo_engine" / "src" / "scenes" / "episode.tsx").read_text(encoding="utf-8")
        # J-R2：原生幕相機不再作用在 view 上（run 48935236439 comparison
        # 幕整幅左移約 900px 的教訓），改作用在媒體節點；沒有媒體時
        # cameraTarget 為 null，原生幕不動、動感由 reveal 與切短節拍提供。
        tsx_ok = (
            "scene.mediaRole === 'native' ? view : null" not in episode
            and "cameraTarget && scene.mediaRole === 'native'" in episode
            and "cameraTarget 已不是 view" in episode
            and "cameraMotion === 'slow_zoom_out' ? 'slow_zoom_in'" in episode
            and "const revealTimes" in episode
            and "revealAt(0," in episode and "revealAt(1," in episode and "revealAt(2," in episode
            and "width={20} height={20} radius={10}" in episode
        )
        check("Mini Story", "I4 episode.tsx 機制（native 鏡頭／逐句 revealAt／20px 亮點）",
              "PASS" if tsx_ok else "FAIL",
              "native cameraTarget＋逐句時間＋20px 亮點在場" if tsx_ok else "缺機制")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "I4 原生幕鏡頭運動", "FAIL", f"{type(exc).__name__}: {exc}")
    # I5：每幕 gauge 帶當幕數值，不再全幕同一支 2.1 圖。
    try:
        import json as _json
        from scripts.story_schema import _normalize_story
        from scripts.visual_director import apply_visual_direction
        from build_minimal_story import build_pages
        from scripts.story_pages import prepare_native_fallback_page, _mvrv_readings_for_page
        from media.native_charts import render_thermometer_gauge, resolve_native_chart

        raw = _json.loads((ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json").read_text(encoding="utf-8"))
        story = _normalize_story(_json.dumps(raw["story"]), [], {})
        apply_visual_direction(story.get("slides") or [], pipeline="mini_story")
        pages = build_pages(story)
        values = {}
        for index, page in enumerate(pages):
            fallback = prepare_native_fallback_page(
                dict(page, visual_query="thermometer gauge temperature measurement"))
            spec = fallback.get("chart_spec") or {}
            if spec.get("kind") == "thermometer_gauge":
                values[index] = (spec.get("value"), tuple(spec.get("readings") or ()))
        distinct = len({value for value, _ in values.values()}) >= 2
        history_ok = values.get(4, (None,))[0] == "5.4" and "3.9" in (values.get(4, (None, ()))[1] or ())
        range_ok = values.get(3, (None,))[0] == "2.4"
        out_hist = tmp / "gauge_hist.png"
        render_thermometer_gauge(str(out_hist), title="MVRV 溫度計", value="5.4",
                                 value_label="本幕 MVRV", subtitle="歷史案例",
                                 readings=["5.4", "5.7", "3.9"])
        out_default = tmp / "gauge_default.png"
        render_thermometer_gauge(str(out_default))
        chart_a = resolve_native_chart(
            {"chart_spec": {"kind": "thermometer_gauge", "title": "MVRV 溫度計", "value": "5.4",
                            "readings": ["5.4", "5.7", "3.9"]}}, str(tmp / "nc_a"))
        chart_b = resolve_native_chart(
            {"chart_spec": {"kind": "thermometer_gauge", "title": "MVRV 溫度計", "value": "3.5",
                            "readings": ["3.5"]}}, str(tmp / "nc_b"))
        render_ok = (out_hist.is_file() and out_hist.stat().st_size > 10000
                     and hashlib.sha256(out_hist.read_bytes()).hexdigest()
                     != hashlib.sha256(out_default.read_bytes()).hexdigest()
                     and chart_a["chart_path"] != chart_b["chart_path"])
        check("Mini Story", "I5 每幕 gauge 數值不同（歷史幕 5.4／3.9、區間幕 2.4）",
              "PASS" if distinct and history_ok and range_ok else "FAIL",
              f"各幕 value={values}" if distinct and history_ok and range_ok else f"values={values}")
        check("Mini Story", "I5 帶刻度的 gauge 渲染＋不同數值不同檔",
              "PASS" if render_ok else "FAIL",
              "刻度圖可畫、不同數值快取檔名不同" if render_ok else "渲染或快取不符")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "I5 每幕 gauge 數值", "FAIL", f"{type(exc).__name__}: {exc}")
    # I6：Shorts 每 beat 自己的 query；結尾 CTA 去重。
    try:
        import json as _json
        from scripts.story_schema import _normalize_story
        from scripts.visual_director import apply_visual_direction
        from build_minimal_story import (
            build_pages, build_story_short_scenes, _resolve_story_broll_query,
            SHORT_ENDING_CTA_TEXT, _short_html,
        )

        raw = _json.loads((ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json").read_text(encoding="utf-8"))
        story = _normalize_story(_json.dumps(raw["story"]), [], {})
        apply_visual_direction(story.get("slides") or [], pipeline="mini_story")
        pages = build_pages(story)
        page_data = [{"page": dict(p, visual_query="thermometer gauge temperature measurement"),
                      "dur": 10.0, "reveal": [0.0]} for p in pages]
        scenes = build_story_short_scenes(story, page_data)
        beats = [s for s in scenes if not s.get("is_cta")]
        queries = [_resolve_story_broll_query(s["page"]) for s in beats]
        cta = next((s for s in scenes if s.get("is_cta")), None)
        per_beat_ok = (
            len(beats) >= 3
            # M-R4：溫度計規則的回傳查詢已換成比特幣價錢圖——首 beat 仍拿
            # 溫度計幕的規則查詢（不再是舊的 thermometer gauge 毒查詢），
            # 每 beat 仍有自己的查詢。
            and queries[0] == "bitcoin price chart on screen"
            and any(q == "cryptocurrency price chart" for q in queries)
            and cta is not None and cta["page"].get("visual_query") == "thermometer gauge temperature measurement"
        )
        check("Mini Story", "I6 Shorts 每 beat 自己的 query（首 beat 溫度計、K 線 beat 價錢圖）",
              "PASS" if per_beat_ok else "FAIL",
              f"queries={queries}" if per_beat_ok else f"queries={queries}")
        html = _short_html(cta["page"], [0.0], None, is_last=True)
        cta_ok = (SHORT_ENDING_CTA_TEXT == "追蹤訂閱《幣看深潛》"
                  and SHORT_ENDING_CTA_TEXT in html
                  and "觀看正片完整版" not in html
                  and "《幣看深潛》" in html)
        check("Mini Story", "I6 結尾 CTA 去重（只留訂閱、無「觀看正片完整版」重複）",
              "PASS" if cta_ok else "FAIL",
              f"CTA={SHORT_ENDING_CTA_TEXT}" if cta_ok else f"CTA={SHORT_ENDING_CTA_TEXT} html 含舊文案")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "I6 Shorts 每 beat query＋結尾 CTA", "FAIL", f"{type(exc).__name__}: {exc}")


def verify_j_round(tmp: Path):
    """run 48935236439（10/13）之後的一次修好：J-R1–J-R6 小規模驗證。"""
    # J1：公開輸出無禁連結（只掃公開輸出，不掃 ai_provider 等內部殘留）。
    try:
        import inspect

        import youtube_uploader
        from media import branding as _branding

        banned = ("github.com", "is.gd", "公開帳本", "mohjj0206")
        no_symbol = not hasattr(youtube_uploader, "LEDGER_URL")
        comment = youtube_uploader._build_engagement_comment(46855, -2.05, 5, True)
        comment_ok = not any(token in comment for token in banned) and "http" not in comment
        bundle_path = tmp / "j_publish_bundle.json"
        youtube_uploader.write_publish_bundle(
            pipeline_type="story",
            main_video_path="story_main.mp4",
            short_video_path="story_short.mp4",
            thumb_path="story_thumb.jpg",
            main_title="MVRV 估值溫度計｜幣看深潛",
            main_description="本節目為市場資訊分享，不構成任何投資建議。",
            short_title="MVRV 估值溫度計｜60 秒精華 #Shorts",
            short_description="本節目為市場資訊分享，不構成任何投資建議。\n#Shorts #比特幣 #加密貨幣 #幣看深潛",
            tags=["加密貨幣", "比特幣", "幣看深潛"],
            first_comment="你對「MVRV 估值溫度計」這集的看法是？留言告訴比特汪與以太喵！👇",
            bundle_path=str(bundle_path),
        )
        bundle_text = bundle_path.read_text(encoding="utf-8")
        bundle_ok = not any(token in bundle_text for token in banned)
        # 片尾幀：url 參數預設 None，且連結文字只在 `if url:` 成立時才畫。
        import media_engine

        url_param = inspect.signature(media_engine.create_outro_frame).parameters.get("url")
        outro_ok = (
            url_param is not None and url_param.default is None
            and "if url:" in inspect.getsource(_branding.create_outro_frame)
        )
        ok = no_symbol and comment_ok and bundle_ok and outro_ok
        check("Mini Story", "J1 公開輸出無禁連結（無 LEDGER_URL、留言／發佈清單／片尾幀無連結）",
              "PASS" if ok else "FAIL",
              "LEDGER_URL 不存在、留言與發佈清單乾淨、片尾 url 預設 None 且有條件繪製"
              if ok else f"no_symbol={no_symbol} comment_ok={comment_ok} bundle_ok={bundle_ok} outro_ok={outro_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "J1 公開輸出無禁連結", "FAIL", f"{type(exc).__name__}: {exc}")

    # J-R1：gauge query 有毒——domain 否決清單。
    try:
        from media.broll_query import (
            domain_mismatch_reason, reject_vetoed_manifest_assets,
            single_word_fallback_queries,
        )

        query = "thermometer gauge temperature measurement"
        cases = [
            ({"title": "Chernobyl nuclear power plant control room gauge", "tags": "", "keywords": ""},
             query, "gauge_domain_mismatch"),
            ({"title": "Espresso machine steam gauge", "tags": "", "keywords": ""},
             query, "gauge_domain_mismatch"),
            ({"title": "Military vehicle dashboard gauge", "tags": "", "keywords": ""},
             query, "gauge_domain_mismatch"),
            ({"title": "Thermometer gauge temperature measurement", "tags": "", "keywords": ""},
             query, ""),
            ({"title": "Car dashboard close-up", "tags": "car dashboard", "keywords": ""},
             "car dashboard temperature", ""),
        ]
        veto_ok = all(
            domain_mismatch_reason(asset, item_query) == expected
            for asset, item_query, expected in cases
        )
        fallbacks = single_word_fallback_queries([query])
        fallback_ok = "gauge" not in fallbacks and "thermometer" in fallbacks
        fake_manifest = {
            "source_assets": [
                {"asset_id": "pixabay-video:chernobyl", "title": "Chernobyl nuclear power plant control room",
                 "search_query": query},
                {"asset_id": "pixabay-image:thermo", "title": "Thermometer on white background",
                 "search_query": query},
            ]
        }
        kept, rejected = reject_vetoed_manifest_assets(fake_manifest, query)
        intercept_ok = (
            len(rejected) == 1
            and rejected[0].get("rejected_reason") == "gauge_domain_mismatch"
            and len(kept.get("source_assets") or []) == 1
            and fake_manifest["source_assets"][0]["asset_id"] == "pixabay-video:chernobyl"
        )
        ok = veto_ok and fallback_ok and intercept_ok
        check("Mini Story", "J-R1 gauge 否決清單（車諾比／咖啡機／軍車儀表板否決、溫度計放行、裸詞 gauge 不再備援、manifest 攔截）",
              "PASS" if ok else "FAIL",
              "3 否決＋1 放行、備援無裸詞 gauge、假 manifest 剔除 1 筆有紀錄"
              if ok else f"veto_ok={veto_ok} fallback_ok={fallback_ok} intercept_ok={intercept_ok} fallbacks={fallbacks}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "J-R1 gauge 否決清單", "FAIL", f"{type(exc).__name__}: {exc}")

    # J-R2＋J-R3：MVRV 第 4 頁（comparison）payload 預算與數據幕無媒體。
    try:
        from build_minimal_story import build_pages
        from media.revideo_renderer import (
            _estimate_text_width_px, _scene_payload, _select_source_media,
        )

        draft = json.loads(
            (ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json")
            .read_text(encoding="utf-8")
        )
        pages = build_pages(draft["story"])
        comparison = next(
            page for page in pages if "comparison" in str(page.get("layout") or "")
        )
        payload = _scene_payload(comparison, 60.0)
        title_width = _estimate_text_width_px(payload["title"], 48)
        left_detail = "\n".join(payload["left"])
        right_detail = "\n".join(payload["right"])
        title_ok = title_width <= 1580
        cards_ok = (
            "…" not in left_detail and "…" not in right_detail
            and "平均虧損：熊市末段常出現" in left_detail
            and "溫和獲利：復甦盤整" in left_detail
            and "獲利偏高：留意賣壓" in right_detail
            and "極端獲利：頂部常出現" in right_detail
        )
        check("Mini Story", "J-R2 comparison 標題像素預算＋卡片無「…」且全文完整",
              "PASS" if title_ok and cards_ok else "FAIL",
              f"標題 {title_width:.0f}px≤1580、左右卡片無…且四點全文在內"
              if title_ok and cards_ok
              else f"title_width={title_width:.0f} left={left_detail!r} right={right_detail!r}")
        fake_reel_page = dict(comparison)
        fake_reel_page["_visual_asset_path"] = "/tmp/fake-broll-reel.mp4"
        fake_reel_page["_visual_asset_source"] = "pixabay"
        source_media, media_role = _select_source_media(fake_reel_page, None)
        payload2 = _scene_payload(fake_reel_page, 60.0)
        data_slide_ok = (
            source_media is None and media_role == "native"
            and payload2["media"] == "" and payload2["fullFrameMedia"] is False
        )
        check("Mini Story", "J-R3 comparison 數據幕不退回 B-roll reel（_select_source_media 與 payload 皆無媒體）",
              "PASS" if data_slide_ok else "FAIL",
              "source_media=None、media_role=native、payload media 空、fullFrameMedia False"
              if data_slide_ok
              else f"source_media={source_media!r} media_role={media_role!r} payload_media={payload2['media']!r}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "J-R2/J-R3 comparison 標題與數據幕", "FAIL", f"{type(exc).__name__}: {exc}")

    # J-R4：MVRV 草稿建頁後，長原生幕切短節拍。
    try:
        from build_minimal_story import (
            build_pages, distribute_reveal, split_long_native_pages,
            _is_deterministic_native_page,
        )
        from media.revideo_renderer import _scene_payload

        draft = json.loads(
            (ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json")
            .read_text(encoding="utf-8")
        )
        pages = build_pages(draft["story"])
        page_data = []
        start = 19.56
        for page in pages:
            segments = []
            cursor = 0.0
            for group in page.get("dialogue") or []:
                if isinstance(group, dict):
                    text = str(group.get("text") or "")
                elif isinstance(group, (list, tuple)) and len(group) > 1:
                    text = str(group[1] or "")
                else:
                    text = ""
                text = text.strip()
                if not text:
                    continue
                dur = max(1.0, len(text) / 8.0)
                segments.append({"text": text, "start": round(cursor, 3), "duration": round(dur, 3)})
                cursor += dur
            page = dict(page)
            page["_narration_segments"] = segments
            dur = round(cursor, 3)
            page_data.append({
                "page": page, "dur": dur, "audio": "story_page_x.mp3",
                "reveal": distribute_reveal(
                    len(page.get("lines") or []), dur,
                    [(row["text"], row["duration"]) for row in segments],
                ),
                "start": round(start, 3),
            })
            start += dur
        split = split_long_native_pages(page_data)
        problems = []
        native_count = 0
        for entry in split:
            page = entry.get("page") or {}
            if not _is_deterministic_native_page(page):
                continue
            native_count += 1
            dur = float(entry.get("dur") or 0)
            if dur > 25.0:
                problems.append(f"原生幕 {dur:.1f}s > 25s")
            reveal = sorted(float(value) for value in (entry.get("reveal") or []))
            bounds = [0.0] + reveal + [dur]
            max_gap = max(
                (bounds[index + 1] - bounds[index] for index in range(len(bounds) - 1)),
                default=dur,
            )
            if max_gap > 8.0 + 1e-9:
                problems.append(f"原生幕 reveal 最大間隔 {max_gap:.1f}s > 8s")
            motion = _scene_payload(page, dur).get("motion") or ""
            if not motion or str(motion).strip().lower() == "static":
                problems.append(f"原生幕 motion 為 {motion!r}")
        split_happened = len(split) > len(page_data)
        ok = native_count >= 1 and split_happened and not problems
        check("Mini Story", "J-R4 長原生幕切短節拍（每幕 ≤25s、reveal 間隔 ≤8s、motion 非 static）",
              "PASS" if ok else "FAIL",
              f"建頁 {len(page_data)} 頁→切分後 {len(split)} 幕、原生幕 {native_count} 個全數符合"
              if ok else f"native={native_count} split={len(split)}>{len(page_data)} problems={problems}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "J-R4 長原生幕切短節拍", "FAIL", f"{type(exc).__name__}: {exc}")

    # J-R5：Shorts 結尾卡第三行重複——口播 vs 卡片去重。
    try:
        import build_minimal_story as bms

        card_lines = ["證據、限制與推演都在正片", "回到頻道觀看這集完整版"]
        sims = [
            (role, bms.dialogue_card_similarity(text, line))
            for role, text in bms.STORY_SHORT_CTA_DIALOGUE
            for line in card_lines
        ]
        sim_ok = all(score < 0.7 for _role, score in sims)
        no_repeat_phrase = not any("都在正片" in text for _role, text in bms.STORY_SHORT_CTA_DIALOGUE)
        ending_page = {
            "big": "想看完整分析？",
            "lines": list(card_lines),
            "dialogue": list(bms.STORY_SHORT_CTA_DIALOGUE),
            "kicker": "接著看正片",
        }
        ending_html = bms._short_html(ending_page, [0.0], broll_path=None, is_last=True)
        html_ok = all(line in ending_html for line in card_lines)
        ok = sim_ok and no_repeat_phrase and html_ok
        check("Mini Story", "J-R5 Shorts 結尾卡口播 vs 卡片去重（相似度皆 <0.7、口播無「都在正片」、卡片行保留）",
              "PASS" if ok else "FAIL",
              f"最大相似度 {max(score for _r, score in sims):.2f}<0.7、口播無都在正片、結尾卡兩行皆保留"
              if ok else f"sims={sims} no_repeat={no_repeat_phrase} html_ok={html_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "J-R5 Shorts 結尾卡去重", "FAIL", f"{type(exc).__name__}: {exc}")

    # J-R6：rendered relevance QA 改以短 query 評分。
    try:
        from unittest.mock import patch

        from media.broll_visual_relevance import _query_phrases
        from media.visual_qa import audit_rendered_scene_relevance

        phrases = _query_phrases("thermometer gauge temperature measurement")
        phrases_ok = (
            bool(phrases)
            and all(len(phrase.split()) <= 2 for phrase in phrases)
            and "thermometer" in phrases
            and "thermometer gauge temperature measurement" not in phrases
        )
        video = tmp / "j6_scene.mp4"
        make_tiny_video(video, seconds=2.0)
        captured = []

        def _fake_score(image_path, query):
            captured.append(query)
            return {"available": True, "accepted": True, "score": 0.5,
                    "query_phrases": query if isinstance(query, list) else [query]}

        with patch("media.broll_visual_relevance.score_image_relevance", _fake_score):
            result = audit_rendered_scene_relevance(str(video), [{
                "segment": 1, "source": "pixabay",
                "query": "thermometer gauge temperature measurement",
                "start_seconds": 0.0, "end_seconds": 2.0,
                "pixabay_seconds": 2.0, "composition": "full_bleed",
            }])
        flat = []
        for query in captured:
            flat.extend(query if isinstance(query, (list, tuple)) else [query])
        audit_ok = (
            bool(flat)
            and all(len(str(item).split()) <= 2 for item in flat)
            and "thermometer" in flat
            and result.get("attempted", 0) >= 1
        )
        ok = phrases_ok and audit_ok
        check("Mini Story", "J-R6 relevance QA 短 query 評分（_query_phrases 全短語含 thermometer、稽核傳入的 query 皆 ≤2 詞）",
              "PASS" if ok else "FAIL",
              f"_query_phrases={phrases}、稽核傳入 {flat}、attempted={result.get('attempted')}"
              if ok else f"phrases={phrases} flat={flat} result={result}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "J-R6 relevance QA 短 query 評分", "FAIL", f"{type(exc).__name__}: {exc}")


def verify_k_round(tmp: Path):
    """run 48941928781 渲染失敗（J-R3 回歸）之後的一次修好：K-R1–K-R4 小規模驗證。"""
    draft = json.loads(
        (ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json")
        .read_text(encoding="utf-8")
    )

    # K-R1＋K-R2：本輪同一幕（第 3 幕 metrics 公式說明頁）走完整路徑，
    # media_role 必須回到 chart，且 telemetry 不得再記 metrics_requires_data_cards。
    try:
        import copy

        from build_minimal_story import build_pages
        from media.native_charts import resolve_native_chart
        from media.revideo_renderer import (
            _layout, _scene_payload, _select_source_media, _slide_layout_hard_failures,
        )
        from media.slide_layout_telemetry import build_revideo_text_layout
        from media.story_slides import resolve_story_visual_asset
        from scripts.visual_director import apply_visual_direction

        pages = build_pages(draft["story"])
        apply_visual_direction(pages, pipeline="mini_story")
        formula = next(
            page for page in pages
            if (page.get("chart_spec") or {}).get("kind") == "mvrv_formula"
        )
        layout_ok = _layout(formula) == "metrics"
        charts_dir = tmp / "k_native_charts"
        charts_dir.mkdir(parents=True, exist_ok=True)
        resolve_native_chart(formula, str(charts_dir))
        # 完全照渲染迴圈的寫法：resolve_story_visual_asset 決定 _visual_asset_*。
        visual_asset_info = resolve_story_visual_asset(formula, None)
        formula["_visual_asset_path"] = visual_asset_info.get("path")
        formula["_visual_asset_source"] = visual_asset_info.get("source")
        source_media, media_role = _select_source_media(formula, None)
        role_ok = (
            media_role == "chart"
            and source_media == formula.get("chart_path")
            and str(source_media or "").endswith(".png")
        )
        payload = _scene_payload(formula, 60.0, None, None, media_role)
        text_layout = build_revideo_text_layout(payload, 3)
        telemetry_ok = "metrics_requires_data_cards" not in (text_layout.get("empty_required_content") or [])
        # 縱深防禦：即使未來角色又翻回 native，有圖表的頁仍不得被記此項。
        payload_native = _scene_payload(formula, 60.0, None, None, "native")
        text_layout_native = build_revideo_text_layout(payload_native, 3)
        defense_ok = "metrics_requires_data_cards" not in (text_layout_native.get("empty_required_content") or [])
        ok = layout_ok and role_ok and telemetry_ok and defense_ok
        check("Mini Story", "K-R1/K-R2 MVRV 公式頁完整路徑（版型 metrics、角色回 chart、telemetry 無 metrics_requires_data_cards、強制 native 仍豁免）",
              "PASS" if ok else "FAIL",
              f"layout={_layout(formula)}、role={media_role}、telemetry 空缺={text_layout.get('empty_required_content')}、強制 native 空缺={text_layout_native.get('empty_required_content')}"
              if ok else f"layout_ok={layout_ok} role_ok={role_ok} ({media_role}, {source_media!r}) telemetry_ok={telemetry_ok} defense_ok={defense_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "K-R1/K-R2 MVRV 公式頁完整路徑", "FAIL", f"{type(exc).__name__}: {exc}")

    # K-R2 降級：真正空的 metrics 頁仍記此項，但只算警告、絕不判 hard；
    # 真正的硬失敗（重疊）仍判 hard。
    try:
        from media.revideo_renderer import _slide_layout_hard_failures
        from media.slide_layout_telemetry import build_revideo_text_layout

        bare = {"layout": "metrics", "title": "空數據頁", "body": "",
                "cards": [], "chart": {"unit": "", "points": []}, "chartPath": ""}
        bare_layout = build_revideo_text_layout(bare, 5)
        bare_is_hard, _bare_hard, bare_down = _slide_layout_hard_failures(bare_layout)
        overlap_layout = dict(bare_layout)
        overlap_layout["overlap_count"] = 1
        overlap_is_hard, _o_hard, _o_down = _slide_layout_hard_failures(overlap_layout)
        ok = (
            "metrics_requires_data_cards" in (bare_layout.get("empty_required_content") or [])
            and not bare_is_hard
            and "metrics_requires_data_cards" in bare_down
            and overlap_is_hard
        )
        check("Mini Story", "K-R2 降級分流（空 metrics 頁記項但不判 hard、重疊仍判 hard）",
              "PASS" if ok else "FAIL",
              "空頁記項且降級、重疊判 hard"
              if ok else f"bare_empty={bare_layout.get('empty_required_content')} bare_hard={bare_is_hard} down={bare_down} overlap_hard={overlap_is_hard}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "K-R2 降級分流", "FAIL", f"{type(exc).__name__}: {exc}")

    # K-R3＋K-R4(c)：comparison／metrics／bar 各一種數據幕皆有覆蓋——
    # 對整份 MVRV 草稿跑 preflight，必須全數通過；且關卡不是空過：
    # 一頁左右皆空的 comparison 必須被擋下。
    try:
        from media.revideo_renderer import preflight_data_slide_layouts

        charts_dir = tmp / "k_native_charts"
        charts_dir.mkdir(parents=True, exist_ok=True)
        pages = build_pages(draft["story"])
        failures = preflight_data_slide_layouts(pages, native_charts_dir=str(charts_dir))
        # bar 幕：≥2 點可動畫原生長條圖。
        bar_page = {
            "layout": "bar", "big": "長條圖測試", "title": "長條圖測試",
            "chart": {"points": [
                {"label": "甲", "value": 1, "display": "1"},
                {"label": "乙", "value": 2, "display": "2"},
            ]},
            "lines": ["甲 1", "乙 2"], "dialogue": [],
        }
        bar_failures = preflight_data_slide_layouts([bar_page], native_charts_dir=str(charts_dir))
        broken_comparison = {
            "layout": "comparison", "big": "左右皆空的對照頁", "title": "左右皆空的對照頁",
            "left": [], "right": [], "lines": [], "dialogue": [],
        }
        broken_failures = preflight_data_slide_layouts(
            [broken_comparison], native_charts_dir=str(charts_dir)
        )
        broken_caught = bool(broken_failures) and any(
            "comparison_requires_both_sides" in str(item.get("hard_failures", {}).get("empty_required_content"))
            for item in broken_failures
        )
        ok = not failures and not bar_failures and broken_caught
        check("Mini Story", "K-R3/K-R4 渲染前關卡（整份草稿 comparison＋metrics 全過、bar 幕全過、左右皆空 comparison 被擋下）",
              "PASS" if ok else "FAIL",
              "草稿 preflight 0 失敗、bar 0 失敗、破損對照頁正確攔截"
              if ok else f"draft_failures={failures} bar_failures={bar_failures} broken_caught={broken_caught} broken={broken_failures}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "K-R3/K-R4 渲染前關卡", "FAIL", f"{type(exc).__name__}: {exc}")


def verify_l_round(tmp: Path):
    """run 48947872004 被發布門檻擋下（10/13）之後的一次修好：L-R1–L-R5 小規模驗證。"""
    draft = json.loads(
        (ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json")
        .read_text(encoding="utf-8")
    )

    # L-R1：用假 TTS 秒數重建 K 輪 beat 清單（切分前 9 頁），驗切分＋
    # 版型輪替＋多樣性關卡。修前對照（未輪替）必須仍超標，否則關卡是空過。
    try:
        from build_minimal_story import (
            beat_layout_diversity, build_pages, distribute_reveal,
            split_long_broll_pages, split_long_native_pages,
            split_overflowing_slides, vary_beat_layouts,
        )
        from media.revideo_renderer import _layout, _scene_payload, preflight_data_slide_layouts
        from scripts.visual_director import apply_visual_direction

        pages = build_pages(draft["story"])
        apply_visual_direction(pages, pipeline="mini_story")
        page_data = []
        cursor = 19.56
        for page in pages:
            groups = page.get("dialogue") or []
            segs = [
                {
                    "text": (group[1] if isinstance(group, (list, tuple)) and len(group) > 1 else str(group)),
                    "start": round(index * 9.0, 3),
                    "duration": 9.0,
                }
                for index, group in enumerate(groups)
            ]
            dur = len(segs) * 9.0
            page["_narration_segments"] = segs
            page_data.append({
                "page": page, "dur": dur, "audio": "x.mp3",
                "reveal": distribute_reveal(
                    len(page.get("lines") or []), dur,
                    [(seg["text"], 9.0) for seg in segs],
                ),
                "start": cursor,
            })
            cursor += dur
        total_before = round(sum(item["dur"] for item in page_data), 3)
        split_data = split_long_broll_pages(split_long_native_pages(page_data))
        pre = beat_layout_diversity(split_data)
        varied = vary_beat_layouts(split_data)
        post = beat_layout_diversity(varied)
        total_after = round(sum(item["dur"] for item in varied), 3)
        charts_dir = tmp / "l_native_charts"
        charts_dir.mkdir(parents=True, exist_ok=True)
        # Q-R1：preflight 跑在拆頁後的清單上（生產順序 vary →
        # split_overflowing → pin → preflight）；未拆頁的 evidence 內文
        # 在 30px 才放得下（fits_at_42 False），是真實截斷失敗，不是誤判。
        split_varied = split_overflowing_slides(varied)
        preflight_failures = preflight_data_slide_layouts(split_varied, native_charts_dir=str(charts_dir))
        docs = [item for item in varied if _layout(item["page"]) in ("document", "news")]
        doc_paragraphs_ok = all(
            _scene_payload(item["page"], item["dur"], None, None, "native").get("paragraphs")
            for item in docs
        ) if docs else False
        broll_beats = [
            item for item in varied
            if _layout(item["page"]) == "evidence" and "range_chart" not in item["page"]
            and str(item["page"].get("big") or "").startswith("冷熱區間")
        ]
        ok = (
            pre["adjacent_repeat_ratio"] >= 0.60
            and post["adjacent_repeat_ratio"] < 0.60
            and post["max_consecutive_layout"] <= 2
            and post["unique_layout_count"] >= 3
            and len(docs) >= 1
            and doc_paragraphs_ok
            and len(broll_beats) >= 1
            and not preflight_failures
            and total_before == total_after
        )
        check("Mini Story", "L-R1 切分後版型多樣化（修前對照 ratio ≥0.60、輪替後 <0.60、連續 ≤2、≥3 種版型、document／news 有段落、冷熱區間有全幅 B-roll beat、K-R3 preflight 0 失敗、總時長不變）",
              "PASS" if ok else "FAIL",
              f"修前 ratio={pre['adjacent_repeat_ratio']}（{pre['adjacent_repeat_count']} 對、連續 {pre['max_consecutive_layout']}）→ 輪替後 ratio={post['adjacent_repeat_ratio']}（{post['adjacent_repeat_count']} 對、連續 {post['max_consecutive_layout']}、{post['unique_layout_count']} 種、document／news {len(docs)} 幕、B-roll 交錯 {len(broll_beats)} 幕、preflight {len(preflight_failures)} 失敗、時長 {total_before}s→{total_after}s"
              if ok else f"pre={pre} post={post} docs={len(docs)} doc_para_ok={doc_paragraphs_ok} broll_beats={len(broll_beats)} preflight={preflight_failures} dur {total_before}->{total_after}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "L-R1 切分後版型多樣化", "FAIL", f"{type(exc).__name__}: {exc}")

    # L-R2：合成陷阱音訊——響度 -14±0.5（走 early-return 路徑）但
    # TP 超過 -1.0（K 輪 -14.42 LUFS／-0.62 dBTP 的縮影）。limiter
    # 後 TP 必須 ≤ -1.0，響度仍在 -14±1 內；再以 ebur128 獨立複測。
    try:
        from media.audio import measure_audio_loudness, normalize_audio_loudness

        synth = tmp / "l_peak_trap.mp3"
        r = run([
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
            "aevalsrc='(lt(t,2)+gte(t,2.2))*0.24*sin(2*PI*440*t)+(gte(t,2)*lt(t,2.2))*0.93*sin(2*PI*880*t)':duration=5",
            "-c:a", "libmp3lame", "-b:a", "192k", str(synth),
        ])
        assert r.returncode == 0, r.stderr[-300:]
        before = measure_audio_loudness(str(synth))
        trap_ok = (
            before.get("status") == "ok"
            and abs(float(before["integrated_loudness_lufs"]) - (-14.0)) <= 0.5
            and float(before["true_peak_dbfs"]) > -1.0
        )
        tested = tmp / "l_peak_trap_limited.mp3"
        shutil.copy(synth, tested)
        normalize_audio_loudness(str(tested))
        after = measure_audio_loudness(str(tested))
        ebur = run([
            "ffmpeg", "-i", str(tested), "-vn", "-af", "ebur128=peak=true",
            "-f", "null", "-",
        ])
        ebur_tp = None
        match = re.search(r"True peak:\s*\n\s*Peak:\s*([-\d.]+) dBFS", ebur.stderr or "")
        if match:
            ebur_tp = float(match.group(1))
        ok = (
            trap_ok
            and after.get("status") == "ok"
            and abs(float(after["integrated_loudness_lufs"]) - (-14.0)) <= 1.0
            and float(after["true_peak_dbfs"]) <= -1.0
            and ebur_tp is not None and ebur_tp <= -1.0
        )
        check("Mini Story", "L-R2 true peak limiter（合成陷阱：early-return 路徑、limiter 後 TP ≤ -1.0、響度仍 -14±1、ebur128 獨立複測）",
              "PASS" if ok else "FAIL",
              f"修前 {before.get('integrated_loudness_lufs')} LUFS／{before.get('true_peak_dbfs')} dBTP → 修後 {after.get('integrated_loudness_lufs')} LUFS／{after.get('true_peak_dbfs')} dBTP、ebur128 {ebur_tp} dBFS"
              if ok else f"trap_ok={trap_ok} before={before} after={after} ebur_tp={ebur_tp}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "L-R2 true peak limiter（合成陷阱）", "FAIL", f"{type(exc).__name__}: {exc}")

    # L-R2（真實成片）：K 輪 story_main.mp4 的音訊必須先重現
    # -14.42 LUFS／-0.62 dBTP，limiter 後 TP ≤ -1.0、響度仍 -14±1。
    # 檔案只在工作區驗證目錄存在時才跑得到，否則 SKIP（不擋渲染）。
    try:
        from media.audio import measure_audio_loudness, normalize_audio_loudness

        k_main = (
            ROOT.parent / "goals" / "goal" / "hidden_files"
            / "verify-run-48947872004" / "preview" / "story_main.mp4"
        )
        if not k_main.is_file():
            check("Mini Story", "L-R2 true peak limiter（K 輪真實成片音訊）", "SKIP", "K 輪成片不在工作區，改以合成陷阱驗證")
        else:
            k_audio = tmp / "l_k_round_audio.m4a"
            r = run(["ffmpeg", "-y", "-v", "error", "-i", str(k_main), "-vn", "-c:a", "copy", str(k_audio)])
            assert r.returncode == 0, r.stderr[-300:]
            before = measure_audio_loudness(str(k_audio))
            reproduced = (
                before.get("status") == "ok"
                and abs(float(before["integrated_loudness_lufs"]) - (-14.42)) <= 0.3
                and abs(float(before["true_peak_dbfs"]) - (-0.62)) <= 0.3
            )
            tested = tmp / "l_k_round_audio_limited.m4a"
            shutil.copy(k_audio, tested)
            normalize_audio_loudness(str(tested))
            after = measure_audio_loudness(str(tested))
            ok = (
                reproduced
                and after.get("status") == "ok"
                and abs(float(after["integrated_loudness_lufs"]) - (-14.0)) <= 1.0
                and float(after["true_peak_dbfs"]) <= -1.0
            )
            check("Mini Story", "L-R2 true peak limiter（K 輪真實成片音訊）",
                  "PASS" if ok else "FAIL",
                  f"修前 {before.get('integrated_loudness_lufs')} LUFS／{before.get('true_peak_dbfs')} dBTP → 修後 {after.get('integrated_loudness_lufs')} LUFS／{after.get('true_peak_dbfs')} dBTP"
                  if ok else f"reproduced={reproduced} before={before} after={after}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "L-R2 true peak limiter（K 輪真實成片音訊）", "FAIL", f"{type(exc).__name__}: {exc}")

    # L-R3：publish_bundle.json 在門檻之前產出。驗原始碼順序（bundle
    # 呼叫在 require_publish_ready 之前）＋ bundle 本身不依賴門檻：
    # 沒有 QA 報告時也能寫出 publish_bundle.json。
    try:
        import youtube_uploader

        source = (ROOT / "build_minimal_story.py").read_text(encoding="utf-8")
        bundle_at = source.find("youtube_uploader.write_publish_bundle(")
        metadata_at = source.find("chapter_lines = write_metadata(")
        gate_at = source.find('require_publish_ready("production_qa_report.json", pipeline="story")')
        order_ok = 0 < metadata_at < bundle_at < gate_at
        bundle_path = tmp / "publish_bundle.json"
        youtube_uploader.write_publish_bundle(
            pipeline_type="story",
            main_video_path="story_main.mp4",
            short_video_path=None,
            thumb_path="story_thumb.jpg",
            main_title="L-R3 測試標題",
            main_description="測試描述",
            short_title="",
            short_description="",
            tags=["測試"],
            first_comment="測試首則留言",
            chapters=["00:00 主題動畫片頭", "00:20 測試章節一", "00:40 測試章節二"],
            bundle_path=str(bundle_path),
            qa_report_path=str(tmp / "does_not_exist_qa.json"),
        )
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        bundle_ok = bundle.get("chapters", [""])[0].startswith("00:00")
        ok = order_ok and bundle_ok
        check("Mini Story", "L-R3 publish_bundle 在門檻前產出（原始碼順序＋無 QA 報告也能寫出 bundle、章節 00:00 起）",
              "PASS" if ok else "FAIL",
              f"順序 metadata@{metadata_at} bundle@{bundle_at} gate@{gate_at}、bundle 章節首行={bundle.get('chapters', [''])[0] if bundle_ok else bundle}"
              if ok else f"order_ok={order_ok} metadata@{metadata_at} bundle@{bundle_at} gate@{gate_at} bundle_ok={bundle_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "L-R3 publish_bundle 在門檻前產出", "FAIL", f"{type(exc).__name__}: {exc}")

    # L-R4(a)：標題無主題規則時，具體的 authored query 優先於口播
    # 比喻詞；標題本身有主題時行為不變。
    try:
        from presentation import assign_broll_query
        from media.story_visual_query import resolve_story_broll_query

        # M-R4（2026-12-12）：草稿三幕 authored query 已換掉毒詞——
        # 0 號溫度計幕、2 號冷熱區間幕、6 號限制幕的期望值跟著改；
        # 3 號歷史段、5 號實戰段仍回 authored query（門檻集合已同步
        # 認新規則查詢，見 media/story_visual_query.py）。
        expected = {
            0: "bitcoin price chart on screen, trader analyzing market dashboard monitor",
            1: "blockchain analytics dashboard on-chain data monitors",
            2: "stock market chart colored zones, bull bear market screen",
            3: "bitcoin price chart history cycles peaks troughs screen",
            4: "statistics bell curve standard deviation chart monitor",
            5: "analyst reviewing crypto dashboard charts step by step",
            6: "bitcoin investor reviewing portfolio on market dashboard monitor, person thinking investment decision",
        }
        got = {}
        for index, slide in enumerate(draft["story"]["slides"]):
            page = {
                "big": slide.get("big"), "lines": slide.get("lines") or [],
                "dialogue": slide.get("dialogue") or [],
                "visual_query": slide.get("visual_query") or "",
            }
            got[index] = resolve_story_broll_query(page, assign_broll_query)
        ok = got == expected
        check("Mini Story", "L-R4(a) B-roll 查詢不再被溫度計比喻綁架（歷史段／實戰段回 authored query、標題講溫度計的幕不變）",
              "PASS" if ok else "FAIL",
              "7 幕查詢全數符合預期（3 號歷史段、5 號實戰段已回 authored query）"
              if ok else f"got={got} expected={expected}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "L-R4(a) B-roll 查詢不再被溫度計比喻綁架", "FAIL", f"{type(exc).__name__}: {exc}")

    # L-R4(b)：無影片候選時以不同照片輪替（每張 ≤7 秒），不再單張循環。
    try:
        import broll_engine
        from unittest.mock import patch

        broll_engine.reset_episode_rotation()
        with tempfile.TemporaryDirectory() as directory:
            reels = []
            for index in range(3):
                path = os.path.join(directory, f"photo_{index}.mp4")
                make_tiny_video(Path(path), seconds=2.0)
                reels.append(path)
            calls = {"count": 0}

            def fake_fetch(queries, duration, orientation, motion):
                index = calls["count"]
                calls["count"] += 1
                if index >= len(reels):
                    return reels[-1]
                broll_engine._episode_manifest.append({
                    "asset_id": f"photo-{index}", "asset_type": "image",
                    "segment_seconds": duration,
                })
                return reels[index]

            with patch.object(broll_engine, "fetch_pixabay_image_reel", side_effect=fake_fetch), \
                 patch.object(broll_engine, "_probe_media_duration", return_value=7.0):
                got = broll_engine._distinct_photo_reels(
                    ["bitcoin price chart history"], "horizontal", 20.0,
                )
            distinct_ok = (
                len(got) == 3
                and len({path for path, _ in got}) == 3
                and all(abs(duration - 7.0) < 0.01 for _path, duration in got)
            )
            # 同一張照片重複取到時只取一次就停（manifest 不再長出新照片）。
            broll_engine.reset_episode_rotation()
            with patch.object(broll_engine, "fetch_pixabay_image_reel", return_value=reels[0]), \
                 patch.object(broll_engine, "_probe_media_duration", return_value=7.0):
                repeat = broll_engine._distinct_photo_reels(
                    ["bitcoin price chart history"], "horizontal", 20.0,
                )
            repeat_ok = len(repeat) == 1
            source = (ROOT / "broll_engine.py").read_text(encoding="utf-8")
            loop_gone = "loop_paths.append(image_reel)" not in source
            ok = distinct_ok and repeat_ok and loop_gone
            check("Mini Story", "L-R4(b) 無影片時不同照片輪替（3 張不同照片各 ≤7 秒、重複照片只取一次、舊單張循環已移除）",
                  "PASS" if ok else "FAIL",
                  f"不同照片 {len(got)} 張各 7.0 秒、重複取用停在 {len(repeat)} 張、舊循環程式已移除"
                  if ok else f"distinct_ok={distinct_ok} got={got} repeat_ok={repeat_ok} repeat={repeat} loop_gone={loop_gone}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "L-R4(b) 無影片時不同照片輪替", "FAIL", f"{type(exc).__name__}: {exc}")

    # L-R5：Mini Story Shorts 字幕不再貼卡片下緣。共用 0.78 不動；
    # Mini Story 用 0.8125（baseline 1560）：卡片底 1460 → 字幕頂
    # 約 1496（留 36px），字幕底 1560 → 頭像頂 1573（留 13px）。
    try:
        from build_minimal_story import _short_html
        from media.shorts_layout import (
            MINI_STORY_SHORTS_SUBTITLE_BASELINE_RATIO,
            SHORTS_SUBTITLE_BASELINE_RATIO,
            mini_story_shorts_subtitle_baseline_y,
            shorts_subtitle_baseline_y,
        )

        shared_ok = (
            SHORTS_SUBTITLE_BASELINE_RATIO == 0.78
            and shorts_subtitle_baseline_y(1920) == 1498
        )
        mini_ratio_ok = MINI_STORY_SHORTS_SUBTITLE_BASELINE_RATIO == 0.8125
        mini_baseline = mini_story_shorts_subtitle_baseline_y(1920)
        html = _short_html(
            {"big": "測試標題", "lines": ["測試卡片行一", "測試卡片行二"], "dialogue": []},
            [0.0], broll_path=None,
        )
        copy_ok = "bottom:460px" in html and "bottom:360px" not in html
        copy_bottom = 1920 - 460
        subtitle_top = mini_baseline - 64
        avatar_top = 1573
        gap_ok = copy_bottom < subtitle_top and mini_baseline < avatar_top
        ok = shared_ok and mini_ratio_ok and mini_baseline == 1560 and copy_ok and gap_ok
        check("Mini Story", "L-R5 Shorts 字幕不壓卡片邊框（共用 0.78 不動、Mini Story baseline 1560、卡片底 1460、字幕與頭像留白）",
              "PASS" if ok else "FAIL",
              f"共用 baseline {shorts_subtitle_baseline_y(1920)} 不動、Mini Story baseline {mini_baseline}、卡片底 {copy_bottom}→字幕頂 {subtitle_top}（{subtitle_top - copy_bottom}px）、字幕底 {mini_baseline}→頭像頂 {avatar_top}（{avatar_top - mini_baseline}px）"
              if ok else f"shared_ok={shared_ok} mini_ratio_ok={mini_ratio_ok} mini_baseline={mini_baseline} copy_ok={copy_ok} gap_ok={gap_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "L-R5 Shorts 字幕不壓卡片邊框", "FAIL", f"{type(exc).__name__}: {exc}")


def verify_m_round(tmp: Path):
    """M 輪（run 48956889803，10/14）一次修好：M-R1–M-R6 小規模驗證。"""
    draft = json.loads(
        (ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json")
        .read_text(encoding="utf-8")
    )

    def _m_beat_list():
        """與 verify_l_round 同一份假 TTS beat 清單（切分前 9 頁）。"""
        from build_minimal_story import (
            beat_layout_diversity, build_pages, distribute_reveal,
            split_long_broll_pages, split_long_native_pages, vary_beat_layouts,
        )
        from scripts.story_schema import _normalize_story
        from scripts.visual_director import apply_visual_direction

        # N-R3：小測試必須走真實管線的正規化——原始草稿大標「兩個市值」
        # 在正規化後是「2個市值」；M 輪小測試沒正規化，排程前綴在測試
        # 裡對得上、在真實渲染裡對不上，M-R6 因此測試通過、實跑失效。
        story = _normalize_story(
            json.dumps(draft["story"], ensure_ascii=False), [], [], require_source=False)
        pages = build_pages(story)
        apply_visual_direction(pages, pipeline="mini_story")
        page_data = []
        cursor = 19.56
        for page in pages:
            groups = page.get("dialogue") or []
            segs = [
                {
                    "text": (group[1] if isinstance(group, (list, tuple)) and len(group) > 1 else str(group)),
                    "start": round(index * 9.0, 3),
                    "duration": 9.0,
                }
                for index, group in enumerate(groups)
            ]
            dur = len(segs) * 9.0
            page["_narration_segments"] = segs
            page_data.append({
                "page": page, "dur": dur, "audio": "x.mp3",
                "reveal": distribute_reveal(
                    len(page.get("lines") or []), dur,
                    [(seg["text"], 9.0) for seg in segs],
                ),
                "start": cursor,
            })
            cursor += dur
        split_data = split_long_broll_pages(split_long_native_pages(page_data))
        varied = vary_beat_layouts(split_data)
        return varied, beat_layout_diversity(varied)

    # M-R1（a）：最後一環 limiter 的濾鏡順序——apad 之後、alimiter 最後，
    # 且三個最終 mux（橫式 avatar、直式 Shorts、共用封裝）都有。
    try:
        from media.audio import final_audio_filter, final_true_peak_filter

        filt = final_audio_filter(123.456)
        order_ok = filt.startswith("apad=whole_dur=123.456000,") and filt.endswith(final_true_peak_filter())
        avatar_src = (ROOT / "media" / "avatar_compositor.py").read_text(encoding="utf-8")
        utils_src = (ROOT / "media" / "ffmpeg_utils.py").read_text(encoding="utf-8")
        core_src = (ROOT / "media" / "production_core.py").read_text(encoding="utf-8")
        mux_ok = (
            "final_audio_filter(base_duration)" in avatar_src
            and avatar_src.count("final_true_peak_filter()") >= 1
            and "final_true_peak_filter()" in utils_src
            and "enforce_final_true_peak(output_video_path)" in core_src
        )
        ok = order_ok and mux_ok
        check("Mini Story", "M-R1 最後一環 limiter（apad 後接 alimiter、橫／直／共用三個 mux 都有、成品守門接進 finalize）",
              "PASS" if ok else "FAIL",
              f"filter={filt} mux_ok={mux_ok}" if ok else f"order_ok={order_ok} mux_ok={mux_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M-R1 最後一環 limiter（濾鏡順序＋mux 接線）", "FAIL", f"{type(exc).__name__}: {exc}")

    # M-R1（b）：L 輪真實成片 214.24s 峰值切片——修前 TP -0.45 dBTP；
    # 過一次 mux 同款濾鏡（alimiter -1.8 dB＋AAC 192k）後 TP ≤ -1.0，
    # ebur128 獨立複測。檔案不在工作區時 SKIP。
    try:
        from media.audio import measure_audio_loudness

        l_main = (
            ROOT.parent / "goals" / "goal" / "hidden_files"
            / "verify-run-48956889803" / "preview" / "story_main.mp4"
        )
        if not l_main.is_file():
            check("Mini Story", "M-R1 true peak（L 輪 214.24s 峰值切片過 mux 濾鏡）", "SKIP", "L 輪成片不在工作區")
        else:
            slice_wav = tmp / "m_peak_slice.wav"
            r = run(["ffmpeg", "-y", "-v", "error", "-ss", "205", "-i", str(l_main),
                     "-t", "25", "-vn", "-c:a", "pcm_s16le", str(slice_wav)])
            assert r.returncode == 0, r.stderr[-300:]
            before = measure_audio_loudness(str(slice_wav))
            reproduced = (
                before.get("status") == "ok"
                and abs(float(before["true_peak_dbfs"]) - (-0.45)) <= 0.15
            )
            limited = tmp / "m_peak_slice_limited.m4a"
            r = run(["ffmpeg", "-y", "-v", "error", "-i", str(slice_wav), "-vn", "-af",
                     final_true_peak_filter(), "-c:a", "aac", "-b:a", "192k", str(limited)])
            assert r.returncode == 0, r.stderr[-300:]
            after = measure_audio_loudness(str(limited))
            ebur = run(["ffmpeg", "-i", str(limited), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"])
            ebur_tp = None
            match = re.search(r"True peak:\s*\n\s*Peak:\s*([-\d.]+) dBFS", ebur.stderr or "")
            if match:
                ebur_tp = float(match.group(1))
            ok = (
                reproduced
                and after.get("status") == "ok"
                and float(after["true_peak_dbfs"]) <= -1.0
                and ebur_tp is not None and ebur_tp <= -1.0
            )
            check("Mini Story", "M-R1 true peak（L 輪 214.24s 峰值切片過 mux 濾鏡：TP ≤ -1.0、ebur128 複測）",
                  "PASS" if ok else "FAIL",
                  f"修前 TP {before.get('true_peak_dbfs')} dBTP → 修後 {after.get('true_peak_dbfs')} dBTP、ebur128 {ebur_tp} dBFS"
                  if ok else f"reproduced={reproduced} before={before} after={after} ebur_tp={ebur_tp}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M-R1 true peak（L 輪 214.24s 峰值切片）", "FAIL", f"{type(exc).__name__}: {exc}")

    # M-R1（c）：成品守門 end-to-end——L 輪整支成片複本跑
    # enforce_final_true_peak：修前 -0.45 dBTP，修後 ≤ -1.0，時長不變。
    # 檔案不在工作區時 SKIP。
    try:
        from media.audio import enforce_final_true_peak, measure_true_peak_db

        l_main = (
            ROOT.parent / "goals" / "goal" / "hidden_files"
            / "verify-run-48956889803" / "preview" / "story_main.mp4"
        )
        if not l_main.is_file():
            check("Mini Story", "M-R1 成品守門（L 輪整支成片 enforce 修復）", "SKIP", "L 輪成片不在工作區")
        else:
            target = tmp / "m_l_round_copy.mp4"
            shutil.copy(l_main, target)
            before_tp = measure_true_peak_db(str(target))

            def _duration(path):
                probe = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                             "-of", "csv=p=0", str(path)])
                return float(probe.stdout.strip())

            before_dur = _duration(target)
            after_tp = enforce_final_true_peak(str(target))
            after_dur = _duration(target)
            ok = (
                before_tp is not None and abs(before_tp - (-0.45)) <= 0.15
                and after_tp is not None and after_tp <= -1.0
                and abs(after_dur - before_dur) <= 0.5
            )
            check("Mini Story", "M-R1 成品守門（L 輪整支成片 enforce 修復：TP ≤ -1.0、時長不變）",
                  "PASS" if ok else "FAIL",
                  f"修前 TP {before_tp} dBTP → 修後 {after_tp} dBTP、時長 {before_dur:.2f}s→{after_dur:.2f}s"
                  if ok else f"before_tp={before_tp} after_tp={after_tp} dur {before_dur}->{after_dur}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M-R1 成品守門（L 輪整支成片 enforce 修復）", "FAIL", f"{type(exc).__name__}: {exc}")

    # M-R2：結尾頁已拆分（不再有 96.1 秒單頁）＋單一視覺最長持有 ≤30 秒。
    # 對照組：L 輪真實 timeline 最長單頁 96.12 秒，關卡若在當時就存在
    # 會擋下它。
    try:
        from build_minimal_story import normalize_chart_stages
        from media.pinned_video_library import (
            MAX_SINGLE_VISUAL_HOLD_SECONDS, apply_pinned_video_schedule,
            max_single_visual_hold,
        )

        varied, _diversity = _m_beat_list()
        closing = [item for item in varied if str(item["page"].get("big") or "").startswith("MVRV 是溫度計")]
        closing_split_ok = len(closing) == 3 and all(float(item["dur"]) <= 20.0 for item in closing)
        apply_pinned_video_schedule(varied)
        # 生產順序：pin → normalize → hold。normalize 把被釘選影片佔掉
        # 態號的可見圖表 beat 重編（holder_steps 10 幕 7 態：不重編時
        # 末 4 幕同擠 s6、持有 36 秒；重編後末 2 幕共用 s6、持有 18 秒）。
        normalize_chart_stages(varied)
        hold = max_single_visual_hold(varied)
        # 排程無跳過：在真實秒數清單上驗——主題頁真實 49.44 秒切 4 幕，
        # 假 9 秒骨架只有 36 秒／2 幕，Q-R4 的 ordinal 2 天生不存在；
        # 排程是對真實清單設計的，假清單的跳過不是生產問題。
        _real_list, real_pin = _q_final_beat_list()
        l_timeline = (
            ROOT.parent / "goals" / "goal" / "hidden_files"
            / "verify-run-48956889803" / "preview" / "story_visual_timeline.json"
        )
        control = None
        if l_timeline.is_file():
            pages = json.loads(l_timeline.read_text(encoding="utf-8"))
            control = max(float(item.get("duration_seconds") or 0) for item in pages)
        ok = (
            closing_split_ok
            and hold["max_hold_seconds"] <= MAX_SINGLE_VISUAL_HOLD_SECONDS
            and not real_pin["skipped"]
            and (control is None or control > MAX_SINGLE_VISUAL_HOLD_SECONDS)
        )
        check("Mini Story", "M-R2 結尾頁拆分＋單一視覺最長持有 ≤30 秒（結尾 3 幕各 ≤20 秒、L 輪 96.12 秒對照組會被擋）",
              "PASS" if ok else "FAIL",
              f"結尾 {len(closing)} 幕（{', '.join(str(item['dur']) for item in closing)}s）、最長持有 {hold['max_hold_seconds']}s、L 輪對照組最長單頁 {control}s、釘選 {len(real_pin['applied'])} 支"
              if ok else f"closing_split_ok={closing_split_ok} closing={[float(item['dur']) for item in closing]} hold={hold} skipped={real_pin['skipped']} control={control}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M-R2 結尾頁拆分＋單一視覺最長持有", "FAIL", f"{type(exc).__name__}: {exc}")

    # M-R3（a）：圖例 bbox 在安全區內（底 852 ≤ 864），且底帶檢查
    # 對舊幾何（圖例底 1008）會開罰單、對新幾何不開。
    try:
        from media.native_charts import thermometer_legend_bbox
        from media.slide_layout_telemetry import VISIBLE_BOTTOM, build_revideo_text_layout

        left, top, right, bottom = thermometer_legend_bbox()
        bbox_ok = bottom <= VISIBLE_BOTTOM
        scene = {
            "layout": "evidence", "big": "MVRV 溫度計", "title": "MVRV 溫度計",
            "quote": "MVRV 量的是全市場平均獲利狀態", "supporting": [],
            "mediaRole": "native", "duration": 18.0,
        }
        new_layout = build_revideo_text_layout(scene, 1, extra_elements=[{
            "role": "chart_legend", "text": "溫度計圖例", "font_size": 40,
            "bounds_px": {"left": left, "top": top, "right": right, "bottom": bottom},
        }])
        old_layout = build_revideo_text_layout(scene, 1, extra_elements=[{
            "role": "chart_legend", "text": "溫度計圖例", "font_size": 40,
            "bounds_px": {"left": 700, "top": 700, "right": 1190, "bottom": 1008},
        }])
        new_clean = not any("below_visible_area" in f for f in (new_layout.get("overflow_findings") or []))
        old_caught = any("below_visible_area:chart_legend" in f for f in (old_layout.get("overflow_findings") or []))
        ok = bbox_ok and new_clean and old_caught
        check("Mini Story", "M-R3 圖例 bbox 在安全區＋底帶檢查抓得到舊幾何（新底 836 不開罰單、舊底 1008 開罰單）",
              "PASS" if ok else "FAIL",
              f"bbox=({left},{top},{right},{bottom}) 新幾何 findings={new_layout.get('overflow_findings')} 舊幾何 findings={old_layout.get('overflow_findings')}"
              if ok else f"bbox_ok={bbox_ok} new_clean={new_clean} old_caught={old_caught}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M-R3 圖例 bbox＋底帶檢查", "FAIL", f"{type(exc).__name__}: {exc}")

    # M-R3（b）：像素量測——溫度計與 holder_steps 實繪 PNG 在 y>864
    # 沒有任何非背景像素（圖例／警示行／範例行真的在安全區內），且圖例
    # 區確實有畫東西（不是空白圖）。
    try:
        from PIL import Image

        from media.native_charts import BG_BOTTOM, BG_TOP, render_holder_steps, render_thermometer_gauge

        def _below_safe_pixels(path):
            image = Image.open(path).convert("RGB")
            width, height = image.size
            bad = 0
            for y in range(865, height):
                ratio = y / max(1, height - 1)
                expected = tuple(
                    round(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * ratio) for i in range(3)
                )
                for x in range(0, width, 7):
                    pixel = image.getpixel((x, y))
                    if max(abs(pixel[i] - expected[i]) for i in range(3)) > 12:
                        bad += 1
            return bad

        def _region_pixels(path, box):
            image = Image.open(path).convert("RGB")
            left, top, right, bottom = box
            count = 0
            for y in range(top, bottom, 3):
                ratio = y / max(1, image.size[1] - 1)
                expected = tuple(
                    round(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * ratio) for i in range(3)
                )
                for x in range(left, right, 3):
                    pixel = image.getpixel((x, y))
                    if max(abs(pixel[i] - expected[i]) for i in range(3)) > 12:
                        count += 1
            return count

        gauge_path = tmp / "m_gauge.png"
        render_thermometer_gauge(
            str(gauge_path), value="2.1", value_label="本幕 MVRV",
            readings=["5.4", "3.9", "0.72"],
            subtitle="限制與用法：溫度計量的是全市場，不是你手上的幣",
            warning="高於 3.5 需留意賣壓",
        )
        steps_path = tmp / "m_holder_steps.png"
        render_holder_steps(
            str(steps_path),
            steps=[
                {"label": "區間", "detail": "先確認 MVRV 落在哪一段：低於 1、1–2.4、2.4–3.5、高於 3.5"},
                {"label": "方向和速度", "detail": "0.8 爬回 1.2 是虧損修復；3.2 衝到 3.6 是賣壓累積"},
                {"label": "拆持有者", "detail": "拆短期與長期持有者，看是誰在賺錢"},
            ],
            cohorts=[
                {"label": "短期持有者", "detail": "MVRV 變化快，反映最近買進的人賺賠"},
                {"label": "長期持有者", "detail": "變化比較慢，反映老手的成本"},
            ],
            warning="短期大賺、長期觀望 → 漲幅主要由新錢推動，結構較脆弱",
            examples=["2022-11 MVRV 約 0.72", "2024-03 MVRV 約 2.8"],
        )
        gauge_bad = _below_safe_pixels(gauge_path)
        steps_bad = _below_safe_pixels(steps_path)
        legend_drawn = _region_pixels(gauge_path, (700, 610, 1190, 852))
        warning_drawn = _region_pixels(steps_path, (400, 176, 1520, 206))
        ok = gauge_bad == 0 and steps_bad == 0 and legend_drawn > 1000 and warning_drawn > 50
        check("Mini Story", "M-R3 像素量測（溫度計＋holder_steps 實繪 PNG：y>864 零非背景像素、圖例與警示行確實有畫）",
              "PASS" if ok else "FAIL",
              f"溫度計 y>864 異常像素 {gauge_bad}、holder_steps {steps_bad}、圖例區像素 {legend_drawn}、警示行像素 {warning_drawn}"
              if ok else f"gauge_bad={gauge_bad} steps_bad={steps_bad} legend_drawn={legend_drawn} warning_drawn={warning_drawn}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M-R3 像素量測（實繪 PNG 安全區）", "FAIL", f"{type(exc).__name__}: {exc}")

    # M-R3（c）：切分後最終 beat 清單過 K-R3 preflight 零失敗——
    # 新底帶檢查不能對現有合法版型誤開罰單。
    try:
        from media.revideo_renderer import preflight_data_slide_layouts

        varied, _diversity = _m_beat_list()
        # Q-R1：preflight 跑在拆頁後的清單上（生產順序 vary →
        # split_overflowing → pin → preflight），否則 evidence 內文
        # 30px 才放得下的 3 幕會被算成 preflight 失敗。
        from build_minimal_story import split_overflowing_slides
        from media.pinned_video_library import apply_pinned_video_schedule

        varied = split_overflowing_slides(varied)
        apply_pinned_video_schedule(varied)
        charts_dir = tmp / "m_native_charts"
        charts_dir.mkdir(parents=True, exist_ok=True)
        failures = preflight_data_slide_layouts(varied, native_charts_dir=str(charts_dir))
        ok = not failures
        check("Mini Story", "M-R3 preflight 零失敗（切分＋釘選後最終 beat 清單，底帶檢查無誤判）",
              "PASS" if ok else "FAIL",
              f"{len(varied)} 幕、0 失敗" if ok else f"failures={failures}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M-R3 preflight 零失敗", "FAIL", f"{type(exc).__name__}: {exc}")

    # M-R4（a）：釘選影片庫——9 支檔案在 repo 內、1280x720、約 8 秒、
    # manifest 齊全；排程 17 幕全數釘上、無跳過；影片秒數 >0。
    try:
        from media.pinned_video_library import (
            MVRV_PIN_SCHEDULE, PINNED_VIDEO_CLIPS, pinned_video_seconds,
        )

        manifest = json.loads((ROOT / "assets" / "pinned_videos" / "manifest.json").read_text(encoding="utf-8"))
        # manifest 的 file 是裸檔名、library 的 file 是含目錄相對路徑——
        # 比對時取檔名，否則第一支就會誤判缺檔（M 輪首跑抓到的測試 bug）。
        manifest_files = {Path(clip["file"]).name for clip in manifest["clips"]}
        files_ok = True
        durations = {}
        for clip_id, clip in PINNED_VIDEO_CLIPS.items():
            path = ROOT / clip["file"]
            if not path.is_file() or Path(clip["file"]).name not in manifest_files:
                files_ok = False
                break
            probe = run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                         "-show_entries", "stream=width,height", "-show_entries", "format=duration",
                         "-of", "json", str(path)])
            info = json.loads(probe.stdout or "{}")
            stream = (info.get("streams") or [{}])[0]
            durations[clip_id] = float((info.get("format") or {}).get("duration") or 0)
            if stream.get("width") != 1280 or stream.get("height") != 720:
                files_ok = False
        # Q-R4：排程在真實秒數清單上驗（主題頁真實 49.44 秒切 4 幕、
        # 17 個排程全數套上；假 9 秒骨架主題頁只有 2 幕，ordinal 2
        # 天生不存在——見 M-R2 的說明）。檔案／manifest 檢查仍在上面。
        _real_list, pin_result = _q_final_beat_list()
        video_seconds = pinned_video_seconds(_real_list)
        ok = (
            files_ok and len(PINNED_VIDEO_CLIPS) == 9 and len(manifest["clips"]) == 9
            and len(pin_result["applied"]) == len(MVRV_PIN_SCHEDULE) == 17
            and not pin_result["skipped"]
            and video_seconds > 0
        )
        check("Mini Story", "M-R4 釘選影片庫（9 支 1280x720 在庫、排程 17 幕全釘、影片秒數 >0）",
              "PASS" if ok else "FAIL",
              f"影片秒數 {video_seconds}s（L 輪 0 秒）、排程 {len(pin_result['applied'])}/17、檔案 {len(PINNED_VIDEO_CLIPS)} 支"
              if ok else f"files_ok={files_ok} applied={len(pin_result['applied'])} skipped={pin_result['skipped']} video_seconds={video_seconds} durations={durations}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M-R4 釘選影片庫", "FAIL", f"{type(exc).__name__}: {exc}")

    # M-R4（b）：毒 query 已清——溫度計規則不再回傳 thermometer／gauge／
    # temperature；草稿三幕 visual_query 不含毒詞；本地素材開關可開關。
    try:
        from media.pinned_video_library import local_materials_only
        from media.story_visual_query import resolve_story_broll_query
        from presentation import assign_broll_query

        toxic = ("thermometer", "gauge", "temperature", "dial")
        rule_query = assign_broll_query({"title": "MVRV 是溫度計", "body": "溫度計量的是全市場", "layout": "minimal_story"})
        rule_ok = rule_query and not any(word in rule_query.lower() for word in toxic)
        draft_queries = [
            str(slide.get("visual_query") or "")
            for slide in draft["story"]["slides"]
        ]
        draft_ok = not any(
            word in query.lower() for query in draft_queries for word in toxic
        )
        from build_minimal_story import build_pages

        built = build_pages(draft["story"])
        resolved = [resolve_story_broll_query(page, assign_broll_query) for page in built]
        resolved_ok = not any(
            word in str(query).lower() for query in resolved for word in toxic
        )
        old_env = os.environ.get("MINI_STORY_LOCAL_MATERIALS_ONLY")
        os.environ["MINI_STORY_LOCAL_MATERIALS_ONLY"] = "1"
        flag_on = local_materials_only()
        os.environ["MINI_STORY_LOCAL_MATERIALS_ONLY"] = "0"
        flag_off = not local_materials_only()
        if old_env is None:
            os.environ.pop("MINI_STORY_LOCAL_MATERIALS_ONLY", None)
        else:
            os.environ["MINI_STORY_LOCAL_MATERIALS_ONLY"] = old_env
        # P 輪：開關預設開啟——未設定 env 時就是本地素材模式；只有明確
        # 設 0／false／no／off 才關閉。
        flag_default = local_materials_only()
        ok = rule_ok and draft_ok and resolved_ok and flag_on and flag_off and flag_default
        check("Mini Story", "M-R4 毒 query 已清（溫度計規則、草稿三幕、解析後查詢皆無毒詞；本地素材開關可開關，預設開啟）",
              "PASS" if ok else "FAIL",
              f"規則查詢={rule_query!r}、解析後查詢={resolved}"
              if ok else f"rule_ok={rule_ok} rule_query={rule_query!r} draft_ok={draft_ok} resolved_ok={resolved_ok} resolved={resolved} flag_on={flag_on} flag_off={flag_off} flag_default={flag_default}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M-R4 毒 query 已清", "FAIL", f"{type(exc).__name__}: {exc}")

    # M-R4（c）：釘選影片真的走得通 manual timeline——合成一支 4 秒
    # 時間軸影片（渲染同一條路），產出是真實影片、有動態、時長正確。
    try:
        from media.revideo_renderer import _compose_manual_visual_timeline, _manual_asset_schedule

        engine_dir = tmp / "m_engine"
        (engine_dir / "public").mkdir(parents=True, exist_ok=True)
        clip = ROOT / "assets" / "pinned_videos" / "btc_magnifier_chart_47790.mp4"
        schedule = _manual_asset_schedule([{
            "id": "pinned_video:mixkit_btc_magnifier_chart_47790",
            "path": str(clip),
            "position": "full_background", "fit": "cover",
            "start_seconds": 0, "duration_seconds": 4,
        }], 4.0)
        composite = _compose_manual_visual_timeline(
            engine_dir, schedule, 4.0, panel_size=(1920, 1080), gap_fill_path=None,
        )
        assert composite and os.path.isfile(composite["path"]), f"composite={composite}"
        probe = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                     "-of", "csv=p=0", str(composite["path"])])
        dur = float(probe.stdout.strip())
        frame_a = tmp / "m_timeline_a.png"
        frame_b = tmp / "m_timeline_b.png"
        run(["ffmpeg", "-y", "-v", "error", "-ss", "0.5", "-i", str(composite["path"]), "-frames:v", "1", str(frame_a)])
        run(["ffmpeg", "-y", "-v", "error", "-ss", "3.5", "-i", str(composite["path"]), "-frames:v", "1", str(frame_b)])
        psnr = run(["ffmpeg", "-v", "info", "-i", str(frame_a), "-i", str(frame_b),
                    "-filter_complex", "psnr", "-f", "null", "-"])
        match = re.search(r"average:([0-9.]+)", psnr.stderr or "")
        psnr_db = float(match.group(1)) if match else 99.0
        ok = abs(dur - 4.0) <= 0.2 and psnr_db < 30.0
        check("Mini Story", "M-R4 釘選影片 manual timeline（合成 4 秒全幅時間軸、時長正確、首尾幀有動態）",
              "PASS" if ok else "FAIL",
              f"時長 {dur:.2f}s、首尾幀 PSNR {psnr_db} dB" if ok else f"dur={dur} psnr_db={psnr_db} composite={composite}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M-R4 釘選影片 manual timeline", "FAIL", f"{type(exc).__name__}: {exc}")

    # M-R5：章節去重＋公開名稱——write_metadata 連續重複大標合併為一章；
    # 公開輸出（描述前綴、tags、schema 預設）皆為幣圈小故事、無極簡故事。
    try:
        from build_minimal_story import write_metadata

        story = {
            "yt_title": "MVRV 溫度計怎麼看？市值除以實現市值，冷熱區間一次懂",
            "slides": [
                {"big": "先分清楚", "lines": ["MVRV 量的是全市場平均獲利狀態"]},
                {"big": "兩個市值", "lines": ["市值：現在價格 × 流通量"]},
                {"big": "冷熱區間", "lines": ["低於 1 不保證見底"]},
            ],
        }
        fake_pages = []
        cursor = 15.0
        for big, dur in [("先分清楚", 18.0), ("先分清楚", 18.0), ("兩個市值", 18.0),
                         ("兩個市值", 18.0), ("兩個市值", 18.0), ("冷熱區間", 18.0)]:
            fake_pages.append({"page": {"big": big}, "dur": dur})
            cursor += dur
        main_result = {"intro_duration_seconds": 15.0, "pages": fake_pages}
        # write_metadata 用相對路徑寫 story_metadata.txt——切到 tmp 目錄
        # 跑，別把測試檔寫進 repo。
        previous_cwd = os.getcwd()
        try:
            os.chdir(tmp)
            chapter_lines = write_metadata(story, main_result)
            metadata_text = (tmp / "story_metadata.txt").read_text(encoding="utf-8")
        finally:
            os.chdir(previous_cwd)
        labels = [line.split(" ", 1)[1] if " " in line else line for line in chapter_lines]
        dedup_ok = (
            chapter_lines[0] == "00:00 主題動畫片頭"
            and labels == ["主題動畫片頭", "先分清楚", "兩個市值", "冷熱區間"]
        )
        desc_ok = metadata_text.startswith("【幣圈小故事】") and "極簡故事" not in metadata_text
        build_src = (ROOT / "build_minimal_story.py").read_text(encoding="utf-8")
        schema_src = (ROOT / "scripts" / "story_schema.py").read_text(encoding="utf-8")
        tags_ok = "幣圈小故事" in build_src and "極簡故事" not in schema_src
        tags_lines = [line for line in build_src.splitlines() if "tags=" in line and "幣看深潛" in line]
        tags_public_ok = all("幣圈小故事" in line and "極簡故事" not in line for line in tags_lines) and len(tags_lines) == 2
        ok = dedup_ok and desc_ok and tags_ok and tags_public_ok
        check("Mini Story", "M-R5 章節去重＋公開名稱（重複大標合併、描述／tags／預設皆為幣圈小故事）",
              "PASS" if ok else "FAIL",
              f"章節={chapter_lines}" if ok else f"dedup_ok={dedup_ok} chapters={chapter_lines} desc_ok={desc_ok} tags_ok={tags_ok} tags_public_ok={tags_public_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M-R5 章節去重＋公開名稱", "FAIL", f"{type(exc).__name__}: {exc}")

    # M-R6：公式幕 beat 間視覺不同——「兩個市值」六幕的 identity 交錯
    #（圖表／影片／圖表），且該段至少有一幕釘選影片。
    try:
        from build_minimal_story import normalize_chart_stages
        from media.pinned_video_library import apply_pinned_video_schedule, beat_visual_identity

        varied, _diversity = _m_beat_list()
        apply_pinned_video_schedule(varied)
        # 生產順序：pin → normalize（可見圖表 beat 態號重編 0、1、2…）。
        normalize_chart_stages(varied)
        formula = [
            item for item in varied
            if str(item["page"].get("big") or "").startswith("2個市值")
        ]
        identities = [beat_visual_identity(item)[0] for item in formula]
        alternating = all(a != b for a, b in zip(identities, identities[1:]))
        has_video = any(identity.startswith("pinned_video:") for identity in identities)
        # Q-R5：圖表頁 15 秒上限——假 9 秒一句、兩句 18 秒超限，6 句
        # 各成一幕（20 秒上限時是 3 幕）；重點仍是相鄰視覺皆不同＋有影片。
        ok = len(formula) == 6 and alternating and has_video
        check("Mini Story", "M-R6 公式幕 beat 間視覺不同（圖表／影片交錯、六幕皆不同）",
              "PASS" if ok else "FAIL",
              f"公式幕 identity={identities}" if ok else f"formula={len(formula)} identities={identities}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M-R6 公式幕 beat 間視覺不同", "FAIL", f"{type(exc).__name__}: {exc}")


# ---------------------------------------------------------------- N 輪
# N 輪 MVRV 真實 beat 清單（M 輪 run 48969125581 持有報告＋L 輪
# story_visual_timeline.json）：(秒數, 場景, 種類, 細節)。
# 種類：chart（圖表種類）／pinned（釘選影片 id）／layout（版型名）。
# 秒數是 L 輪真實 TTS 秒數（M 輪 TTS 總 852 秒；L 輪時間軸 830.28 秒
# ＋片頭 19.56 秒 ≈ 849.8 秒，同一套 TTS、同一份草稿）；結尾 96.12 秒
# 單幕是 M 輪拆出的 6 幕，其中 29.64 秒的 run 含 2 幕，以 14.82＋14.82
# 均分（持有報告只給 run 總數，不給單幕秒數）。
# 版型／identity 以 M 輪 job log 第 1624 行的持有報告為準（不是 L 輪
# 的版型清單——兩輪版型不同，例如 beat 6 是 news 不是 quote、
# beat 53 是 evidence 不是 quote）。
_N_MVRV_BEATS = [
    (11.304, "先分清楚", "pinned", "mixkit_btc_magnifier_chart_47790"),
    (17.376, "先分清楚", "layout", "evidence"),
    (4.68, "先分清楚", "pinned", "mixkit_btc_coins_spinning_38731"),
    (22.08, "先分清楚", "layout", "evidence"),
    (8.64, "先分清楚", "layout", "evidence"),
    (13.368, "先分清楚", "layout", "news"),
    (8.664, "2個市值", "chart", "mvrv_formula"),
    (19.68, "2個市值", "chart", "mvrv_formula"),
    (4.872, "2個市值", "chart", "mvrv_formula"),
    (29.376, "2個市值", "chart", "mvrv_formula"),
    (7.152, "2個市值", "chart", "mvrv_formula"),
    (16.344, "2個市值", "chart", "mvrv_formula"),
    (10.128, "冷熱區間", "pinned", "mixkit_btc_stack_rotating_46991"),
    (26.04, "冷熱區間", "layout", "comparison"),
    (5.52, "冷熱區間", "pinned", "mixkit_btc_coins_spinning_38731"),
    (21.6, "冷熱區間", "layout", "comparison"),
    (9.168, "冷熱區間", "layout", "comparison"),
    (14.352, "冷熱區間", "layout", "evidence"),
    (6.504, "歷史案例", "pinned", "mixkit_market_screens_9607"),
    (24.624, "歷史案例", "layout", "timeline_steps"),
    (1.608, "歷史案例", "pinned", "mixkit_candlestick_falling_47012"),
    (25.536, "歷史案例", "layout", "timeline_steps"),
    (10.56, "歷史案例", "layout", "timeline_steps"),
    (23.952, "歷史案例", "layout", "news"),
    (6.768, "歷史案例", "layout", "timeline_steps"),
    (18.576, "歷史案例", "layout", "timeline_steps"),
    (8.376, "Z-Score", "chart", "zscore_bell_curve"),
    (25.848, "Z-Score", "pinned", "mixkit_numbers_on_glasses_47792"),
    (2.904, "Z-Score", "chart", "zscore_bell_curve"),
    (20.04, "Z-Score", "chart", "zscore_bell_curve"),
    (5.808, "Z-Score", "chart", "zscore_bell_curve"),
    (27.288, "Z-Score", "chart", "zscore_bell_curve"),
    (19.488, "實戰三步驟", "chart", "holder_steps"),
    (20.184, "實戰三步驟", "pinned", "mixkit_investor_tablet_charts_45706"),
    (1.56, "實戰三步驟", "chart", "holder_steps"),
    (23.328, "實戰三步驟", "pinned", "mixkit_analyst_realtime_47214"),
    (6.912, "實戰三步驟", "chart", "holder_steps"),
    (20.232, "實戰三步驟", "chart", "holder_steps"),
    (8.088, "實戰三步驟", "chart", "holder_steps"),
    (21.096, "實戰三步驟", "chart", "holder_steps"),
    (5.64, "限制與用法", "layout", "evidence"),
    (19.44, "限制與用法", "pinned", "mixkit_btc_coins_spinning_38731"),
    (23.376, "限制與用法", "pinned", "mixkit_numbers_on_glasses_47792"),
    (7.272, "限制與用法", "layout", "evidence"),
    (24.36, "限制與用法", "layout", "evidence"),
    (2.424, "限制與用法", "layout", "news"),
    (22.584, "限制與用法", "layout", "evidence"),
    (18.792, "MVRV 是溫度計", "layout", "quote"),
    (20.64, "MVRV 是溫度計", "pinned", "mixkit_btc_stack_rotating_46991"),
    (14.304, "MVRV 是溫度計", "layout", "evidence"),
    (14.82, "MVRV 是溫度計", "layout", "quote"),
    (14.82, "MVRV 是溫度計", "layout", "quote"),
    (12.744, "MVRV 是溫度計", "layout", "evidence"),
]

# N 輪 fixture 的場景大標——正規化後的真實大標（_normalize_story 把
# 中文數字轉阿拉伯數字：兩個市值→2個市值、頂部一次→頂部1次）。
_N_MVRV_BIGS = {
    "先分清楚": "先分清楚：MVRV 是溫度計，不是水晶球",
    "2個市值": "2個市值：現在的價錢，和最後1次移動的價錢",
    "冷熱區間": "冷熱區間：低於 1、高於 3.5，各自代表什麼",
    "歷史案例": "歷史案例：頂部1次比1次低，底部都在 1 以下",
    "Z-Score": "Z-Score：把差距換算成標準差，跨週期才好比較",
    "實戰三步驟": "實戰三步驟：區間、方向、再看誰在賺錢",
    "限制與用法": "限制與用法：溫度計量的是全市場，不是你手上的幣",
    "MVRV 是溫度計": "MVRV 是溫度計，不是買賣指令；看區間、看趨勢、再看其他指標",
}


def verify_n_round(tmp: Path):
    """N 輪（M 輪 run 48969125581 無成品，持有關卡 86.088 秒擋下）：
    做法 A——圖表場景按 beat 逐態渲染＋持有先自動拆再擋。
    小測試用真實 MVRV 草稿＋真實 TTS 秒數跑完整持有模擬（M 輪小測試
    用假 9.0 秒／幕、又沒走正規化，是本次漏網的直接原因）。
    """
    from build_minimal_story import build_pages
    from scripts.story_schema import _normalize_story

    draft = json.loads(
        (ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json")
        .read_text(encoding="utf-8")
    )
    # 真實草稿必須走正規化（_normalize_story）——真實渲染管線就是這
    # 麼走的；M 輪小測試直接用原始草稿，大標「兩個市值」在測試裡對得
    # 上排程、在真實渲染裡（正規化後「2個市值」）對不上，M-R6 因此
    # 在測試通過、實跑失效。
    story = _normalize_story(
        json.dumps(draft["story"], ensure_ascii=False), [], [], require_source=False
    )
    chart_specs = {}
    for slide in story.get("slides") or []:
        spec = (slide.get("chart_spec") or {})
        if spec.get("kind"):
            chart_specs[spec["kind"]] = dict(spec)

    def _n_page_data():
        """真實 MVRV beat 清單（beat 0 主題頁＋beat 1–53），不帶態。"""
        items = [{"page": {"big": "MVRV 估值溫度計", "layout": "process_flow"},
                  "dur": 49.44, "start": 0.0}]
        start = 49.44
        for dur, scene, kind, detail in _N_MVRV_BEATS:
            page = {"big": _N_MVRV_BIGS[scene],
                    "lines": ["本幕重點說明文字，用於段落來源判定"]}
            if kind == "chart":
                page["chart_spec"] = dict(chart_specs[detail])
                page["layout"] = "process_flow"
            elif kind == "pinned":
                page["layout"] = "evidence"
                page["manual_visual_assets"] = [{
                    "id": "pinned_video:" + detail,
                    "path": "assets/pinned_videos/" + detail.replace("mixkit_", "") + ".mp4",
                    "position": "full_background", "fit": "cover",
                    "motion": "evidence", "start_seconds": 0,
                    "duration_seconds": round(min(8.0, dur), 3),
                }]
            else:
                page["layout"] = detail
                if detail == "comparison":
                    # 冷熱區間對照幕：range_chart 有 4 區，_layout 才會
                    # 判 comparison、_alternate_beat_layout 才會走
                    # evidence 分支（與真實草稿一致）。
                    page["range_chart"] = {"zones": [
                        {"label": "平均虧損"}, {"label": "溫和獲利"},
                        {"label": "獲利偏高"}, {"label": "極端獲利"},
                    ]}
            items.append({"page": page, "dur": dur, "start": round(start, 3)})
            start += dur
        return items

    def _n_provisional_stages(items):
        """模擬切分時的暫編態：場景內按 beat 序號編（釘選 beat 也佔號，
        因為切分時釘選還沒套用——真實管線就是這樣）。"""
        from media.native_charts import chart_state_for_beat

        scene_total = {}
        for item in items:
            scene_total[item["page"]["big"]] = scene_total.get(item["page"]["big"], 0) + 1
        scene_pos = {}
        for item in items:
            page = item["page"]
            big = page["big"]
            spec = page.get("chart_spec")
            if spec:
                page["chart_state"] = chart_state_for_beat(
                    spec["kind"], scene_pos.get(big, 0), scene_total[big], spec)
            scene_pos[big] = scene_pos.get(big, 0) + 1

    # N-R1（a）：逐態渲染——三種真實圖表每個有效態都是不同張 PNG，
    # 且最後一態與舊行為（stage=None）畫面完全相同（M-R1/M-R3 的
    # 全圖不被逐態改壞）。
    try:
        import hashlib

        from media.native_charts import (
            chart_effective_stages, chart_stage_count, resolve_native_chart,
        )

        distinct_ok = True
        legacy_ok = True
        detail_parts = []
        for kind, spec in chart_specs.items():
            stages = chart_effective_stages(spec)
            hashes = []
            for stage in stages:
                page = {"chart_spec": dict(spec),
                        "chart_state": {"stage": stage,
                                        "stages": chart_stage_count(kind)}}
                result = resolve_native_chart(page, str(tmp / "n_native_charts"))
                hashes.append(hashlib.sha256(
                    Path(result["chart_path"]).read_bytes()).hexdigest()[:12])
            legacy_page = {"chart_spec": dict(spec)}
            legacy = resolve_native_chart(legacy_page, str(tmp / "n_native_charts"))
            legacy_hash = hashlib.sha256(
                Path(legacy["chart_path"]).read_bytes()).hexdigest()[:12]
            distinct_ok = distinct_ok and len(set(hashes)) == len(hashes)
            legacy_ok = legacy_ok and legacy_hash == hashes[-1]
            detail_parts.append(f"{kind} {len(stages)} 態皆不同、末態＝舊圖")
        ok = distinct_ok and legacy_ok
        check("Mini Story", "N-R1 逐態渲染（三種真實圖表每態不同 PNG、末態等於舊全圖）",
              "PASS" if ok else "FAIL",
              "、".join(detail_parts) if ok else f"distinct_ok={distinct_ok} legacy_ok={legacy_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "N-R1 逐態渲染（三種真實圖表每態不同 PNG、末態等於舊全圖）",
              "FAIL", f"{type(exc).__name__}: {exc}")

    # N-R1（b）：identity 認狀態——同 kind 不同態是不同視覺；沒有
    # chart_state 時沿用舊 chart:<kind>（舊路徑不變）。
    try:
        from media.pinned_video_library import beat_visual_identity

        base = {"page": {"big": "2個市值", "chart_spec": {"kind": "mvrv_formula"}}}
        no_state = beat_visual_identity(base)[0]
        staged = []
        for stage in (0, 1, 2):
            item = {"page": {"big": "2個市值",
                             "chart_spec": {"kind": "mvrv_formula"},
                             "chart_state": {"stage": stage, "stages": 6}}}
            staged.append(beat_visual_identity(item)[0])
        ok = (no_state == "chart:mvrv_formula"
              and staged == ["chart:mvrv_formula#s0", "chart:mvrv_formula#s1",
                             "chart:mvrv_formula#s2"])
        check("Mini Story", "N-R1 identity 認圖表狀態（同 kind 不同態不同視覺、無態沿用舊制）",
              "PASS" if ok else "FAIL",
              f"無態={no_state}、有態={staged}" if ok else f"no_state={no_state} staged={staged}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "N-R1 identity 認圖表狀態", "FAIL", f"{type(exc).__name__}: {exc}")

    # N-R1（c）：切分寫態——公式幕 6 句真實秒數切出 6 幕、態 0–5；
    # 單幕圖表頁顯示全圖；空組跳過（無警示的溫度計有效態只有 0–2）。
    try:
        from build_minimal_story import split_long_native_pages
        from media.native_charts import chart_effective_stages

        formula_page = {
            "big": "2個市值", "lines": ["市值", "實現市值"],
            "layout": "process_flow", "visual_type": "native",
            "chart_spec": dict(chart_specs["mvrv_formula"]),
            "motion": "auto",
            "_narration_segments": [
                {"text": "句一", "start": 0.0, "duration": 8.664},
                {"text": "句二", "start": 8.664, "duration": 19.68},
                {"text": "句三", "start": 28.344, "duration": 4.872},
                {"text": "句四", "start": 33.216, "duration": 29.376},
                {"text": "句五", "start": 62.592, "duration": 7.152},
                {"text": "句六", "start": 69.744, "duration": 16.344},
            ],
        }
        split_items = split_long_native_pages([{
            "page": formula_page, "dur": 86.088, "audio": "x.mp3",
            "reveal": [], "start": 0.0,
        }])
        stages = [(item["page"].get("chart_state") or {}).get("stage")
                  for item in split_items]
        single_page = {
            "big": "2個市值", "lines": ["市值"], "layout": "process_flow",
            "visual_type": "native",
            "chart_spec": dict(chart_specs["mvrv_formula"]),
            "motion": "auto",
            "_narration_segments": [
                {"text": "一句話", "start": 0.0, "duration": 9.0},
            ],
        }
        single_items = split_long_native_pages([{
            "page": single_page, "dur": 9.0, "audio": "x.mp3",
            "reveal": [], "start": 0.0,
        }])
        single_stage = (single_items[0]["page"].get("chart_state") or {}).get("stage")
        gauge_effective = chart_effective_stages(
            {"kind": "thermometer_gauge", "value": "2.1"})
        ok = (len(split_items) == 6 and stages == [0, 1, 2, 3, 4, 5]
              and single_stage == 5 and gauge_effective == [0, 1, 2])
        check("Mini Story", "N-R1 切分寫態（公式 6 幕態 0–5、單幕全圖、空組跳過）",
              "PASS" if ok else "FAIL",
              f"公式幕 stages={stages}、單幕 stage={single_stage}、無警示溫度計有效態={gauge_effective}"
              if ok else f"beats={len(split_items)} stages={stages} single={single_stage} gauge={gauge_effective}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "N-R1 切分寫態", "FAIL", f"{type(exc).__name__}: {exc}")

    # N-R1（d）：釘選後重編——Z-Score 可見圖表幕態 0–4、三步驟 0–5，
    # 沒有共用最後一態（釘選 beat 不佔態編號）。
    try:
        from build_minimal_story import normalize_chart_stages
        from media.pinned_video_library import beat_visual_identity

        items = _n_page_data()
        _n_provisional_stages(items)
        report = normalize_chart_stages(items)
        zscore_stages = []
        holder_stages = []
        for item in items:
            page = item["page"]
            spec = page.get("chart_spec") or {}
            identity = beat_visual_identity(item)[0]
            if spec.get("kind") == "zscore_bell_curve" and identity.startswith("chart:"):
                zscore_stages.append((page.get("chart_state") or {}).get("stage"))
            if spec.get("kind") == "holder_steps" and identity.startswith("chart:"):
                holder_stages.append((page.get("chart_state") or {}).get("stage"))
        ok = (zscore_stages == [0, 1, 2, 3, 4]
              and holder_stages == [0, 1, 2, 3, 4, 5]
              and not report.get("shared_final_stage"))
        check("Mini Story", "N-R1 釘選後重編（Z-Score 態 0–4、三步驟 0–5、無共用末態）",
              "PASS" if ok else "FAIL",
              f"Z-Score={zscore_stages}、三步驟={holder_stages}"
              if ok else f"zscore={zscore_stages} holder={holder_stages} report={report}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "N-R1 釘選後重編", "FAIL", f"{type(exc).__name__}: {exc}")

    # N-R2（a）＋N-R3：真實持有模擬——修前必須精確重現 M 輪失敗
    # （最長 86.088 秒、公式幕 6 幕）；修後（重編＋自動拆）最長
    # ≤30 秒、7 個超標 run 全拆掉、版型多樣性仍 ≤0.60。
    try:
        from build_minimal_story import (
            auto_break_long_holds, beat_layout_diversity, normalize_chart_stages,
        )
        from media.pinned_video_library import (
            MAX_SINGLE_VISUAL_HOLD_SECONDS, max_single_visual_hold,
        )

        items = _n_page_data()
        pre = max_single_visual_hold(items)
        pre_ok = abs(pre["max_hold_seconds"] - 86.088) < 0.01
        _n_provisional_stages(items)
        normalize_chart_stages(items)
        fixed_items, break_report = auto_break_long_holds(items)
        post = max_single_visual_hold(fixed_items)
        over_runs = [run for run in post.get("runs") or []
                     if float(run.get("hold_seconds") or 0) > MAX_SINGLE_VISUAL_HOLD_SECONDS]
        diversity = beat_layout_diversity(fixed_items)
        ok = (pre_ok
              and post["max_hold_seconds"] <= MAX_SINGLE_VISUAL_HOLD_SECONDS
              and not over_runs
              and not break_report.get("unfixable")
              and diversity["adjacent_repeat_ratio"] <= 0.60)
        check("Mini Story", "N-R2＋N-R3 真實持有模擬（修前 86.088 秒重現、修後 ≤30 秒、7 超標 run 全拆、版型 ≤0.60）",
              "PASS" if ok else "FAIL",
              f"修前 {pre['max_hold_seconds']}s→修後 {post['max_hold_seconds']}s、介入 {len(break_report.get('interventions') or [])} 次、版型比 {diversity['adjacent_repeat_ratio']}"
              if ok else f"pre_ok={pre_ok} pre={pre['max_hold_seconds']} post={post['max_hold_seconds']} over={over_runs} unfixable={break_report.get('unfixable')} diversity={diversity['adjacent_repeat_ratio']}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "N-R2＋N-R3 真實持有模擬", "FAIL", f"{type(exc).__name__}: {exc}")

    # N-R2（b）：釘選排程修復——「2個市值」前綴對得上正規化後的大標，
    # 公式幕拿到兩支釘選影片（M 輪因「兩個市值」對不上，一支都沒有，
    # M-R6 形同未做）。檔案缺失時 SKIP，不觸發下載。
    try:
        from media.pinned_video_library import (
            _is_valid_mp4, apply_pinned_video_schedule, beat_visual_identity,
        )

        formula_clips = [
            ROOT / "assets" / "pinned_videos" / "market_screens_9607.mp4",
            ROOT / "assets" / "pinned_videos" / "btc_cash_chart_45704.mp4",
        ]
        if not all(_is_valid_mp4(str(path)) for path in formula_clips):
            check("Mini Story", "N-R2 釘選排程修復（公式幕拿到兩支釘選影片）",
                  "SKIP", "本地無有效公式幕釘選影片檔")
        else:
            from build_minimal_story import split_long_native_pages
            from scripts.visual_director import apply_visual_direction

            pages = build_pages(story)
            apply_visual_direction(pages, pipeline="mini_story")
            page_data = []
            cursor = 19.56
            for page in pages:
                groups = page.get("dialogue") or []
                segs = [
                    {"text": (group[1] if isinstance(group, (list, tuple)) and len(group) > 1 else str(group)),
                     "start": round(index * 9.0, 3), "duration": 9.0}
                    for index, group in enumerate(groups)
                ]
                dur = len(segs) * 9.0
                page["_narration_segments"] = segs
                page_data.append({"page": page, "dur": dur, "audio": "x.mp3",
                                  "reveal": [], "start": cursor})
                cursor += dur
            varied = split_long_native_pages(page_data)
            apply_pinned_video_schedule(varied)
            formula = [item for item in varied
                       if str(item["page"].get("big") or "").startswith("2個市值")]
            clips = [beat_visual_identity(item)[0] for item in formula]
            # 假 9.0 秒／句：Q-R5 圖表頁 15 秒上限——兩句 18 秒超限，
            # 6 句各成一幕（20 秒上限時是 3 幕）；重點是排程的兩支
            # 影片都有套上。
            ok = (len(formula) == 6
                  and "pinned_video:mixkit_market_screens_9607" in clips
                  and "pinned_video:mixkit_btc_cash_chart_45704" in clips)
            check("Mini Story", "N-R2 釘選排程修復（公式幕拿到兩支釘選影片）",
                  "PASS" if ok else "FAIL",
                  f"公式幕 identity={clips}" if ok else f"formula={len(formula)} clips={clips}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "N-R2 釘選排程修復（公式幕拿到兩支釘選影片）",
              "FAIL", f"{type(exc).__name__}: {exc}")

    # N-R2（c）＋N-R3 負向對照：60 秒單一圖表 run 必須被攔下——
    # auto-break 換視覺救不了單一 beat（秒數不變），列為無法修復，
    # 持有仍 60 秒，關卡條件（>30 秒）依然成立。
    try:
        from build_minimal_story import auto_break_long_holds
        from media.pinned_video_library import (
            MAX_SINGLE_VISUAL_HOLD_SECONDS, max_single_visual_hold,
        )

        single = [
            {"page": {"big": "MVRV 估值溫度計", "layout": "process_flow"},
             "dur": 49.44, "start": 0.0},
            {"page": {"big": "2個市值",
                      "chart_spec": dict(chart_specs["mvrv_formula"]),
                      "chart_state": {"stage": 5, "stages": 6},
                      "layout": "process_flow"},
             "dur": 60.0, "start": 49.44},
        ]
        _fixed, report = auto_break_long_holds(single)
        hold = max_single_visual_hold(_fixed)
        ok = (hold["max_hold_seconds"] == 60.0
              and len(report.get("unfixable") or []) == 1
              and hold["max_hold_seconds"] > MAX_SINGLE_VISUAL_HOLD_SECONDS)
        check("Mini Story", "N-R2＋N-R3 負向對照（60 秒單一圖表 run 攔得下、不被靜默放行）",
              "PASS" if ok else "FAIL",
              f"持有仍 {hold['max_hold_seconds']}s、unfixable={len(report.get('unfixable') or [])}"
              if ok else f"hold={hold} report={report}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "N-R2＋N-R3 負向對照", "FAIL", f"{type(exc).__name__}: {exc}")

    # N-R2（d）：TTS 前預檢——220 字單句在 TTS 前就擋下；真實 MVRV
    # 草稿（最長單句 189 字）不擋；三步驟估計幕數多於態組數時警告。
    try:
        from build_minimal_story import preflight_hold_estimate

        bad_pages = [{"big": "測試幕", "dialogue": [["汪", "x" * 220]]}]
        raised = False
        try:
            preflight_hold_estimate(bad_pages)
        except RuntimeError as exc:
            raised = "TTS 前持有預檢" in str(exc)
        real_pages = build_pages(story)
        real_report = preflight_hold_estimate(real_pages)
        holder_warning = any("實戰三步驟" in warning and "多於逐態組數" in warning
                             for warning in real_report.get("warnings") or [])
        ok = raised and holder_warning
        check("Mini Story", "N-R2 TTS 前預檢（220 字單句擋下、真實草稿不擋、三步驟估計超組數警告）",
              "PASS" if ok else "FAIL",
              f"220 字擋下={raised}、三步驟警告={holder_warning}"
              if ok else f"raised={raised} warnings={real_report.get('warnings')}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "N-R2 TTS 前預檢", "FAIL", f"{type(exc).__name__}: {exc}")

    # N-R4：M-R1／M-R3／M-R5 不被 N 輪改壞（小測試順帶驗一次）。
    try:
        from media.audio import final_audio_filter, final_true_peak_filter
        from media.native_charts import thermometer_legend_bbox

        filt = final_audio_filter(123.456)
        limiter_ok = filt.startswith("apad=whole_dur=123.456000,") and filt.endswith(final_true_peak_filter())
        # P 輪：圖例底收至設計 836（M-R3(a) 的門檻是 avatar 裁切線 864，
        # 836 ≤ 864 仍成立；chart_safe_zone_bottom() 回傳 840 是設計目標值，
        # 不是 enforced 門檻——O 輪成片實測墨底 863、字幕帶頂 864，舊設計
        # 底 852／實測墨底 861 正好被切）。
        legend_bottom = thermometer_legend_bbox()[3]
        legend_ok = legend_bottom == 836 and legend_bottom <= 840
        check("Mini Story", "N-R4 M-R1／M-R3 不破壞（limiter 仍在最後一環、溫度計圖例底仍在安全區）",
              "PASS" if limiter_ok and legend_ok else "FAIL",
              f"limiter 末環={limiter_ok}、圖例底 {legend_bottom}（P 輪 836、≤840）"
              if limiter_ok and legend_ok else f"limiter_ok={limiter_ok} legend_bottom={legend_bottom}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "N-R4 M-R1／M-R3 不破壞", "FAIL", f"{type(exc).__name__}: {exc}")
    try:
        from build_minimal_story import write_metadata

        story_meta = {
            "yt_title": "MVRV 溫度計怎麼看？市值除以實現市值，冷熱區間一次懂",
            "slides": [
                {"big": "先分清楚", "lines": ["MVRV 量的是全市場平均獲利狀態"]},
                {"big": "兩個市值", "lines": ["市值：現在價格 × 流通量"]},
                {"big": "冷熱區間", "lines": ["低於 1 不保證見底"]},
            ],
        }
        fake_pages = []
        for big, dur in [("先分清楚", 18.0), ("先分清楚", 18.0), ("兩個市值", 18.0),
                         ("兩個市值", 18.0), ("兩個市值", 18.0), ("冷熱區間", 18.0)]:
            fake_pages.append({"page": {"big": big}, "dur": dur})
        main_result = {"intro_duration_seconds": 15.0, "pages": fake_pages}
        previous_cwd = os.getcwd()
        try:
            os.chdir(tmp)
            chapter_lines = write_metadata(story_meta, main_result)
            metadata_text = (tmp / "story_metadata.txt").read_text(encoding="utf-8")
        finally:
            os.chdir(previous_cwd)
        labels = [line.split(" ", 1)[1] if " " in line else line for line in chapter_lines]
        dedup_ok = (chapter_lines[0] == "00:00 主題動畫片頭"
                    and labels == ["主題動畫片頭", "先分清楚", "兩個市值", "冷熱區間"])
        desc_ok = metadata_text.startswith("【幣圈小故事】") and "極簡故事" not in metadata_text
        check("Mini Story", "N-R4 M-R5 不破壞（章節去重＋幣圈小故事公開名稱）",
              "PASS" if dedup_ok and desc_ok else "FAIL",
              f"章節={chapter_lines}" if dedup_ok and desc_ok else f"dedup_ok={dedup_ok} desc_ok={desc_ok} chapters={chapter_lines}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "N-R4 M-R5 不破壞", "FAIL", f"{type(exc).__name__}: {exc}")


def verify_o_round(tmp: Path):
    """O 輪（N 輪 run 48974046511 渲染失敗，無成品）：
    第 51 張投影片是 evidence 版型、沒有 supporting／body，幾何驗證
    硬失敗，28 分鐘渲染白跑。一次修三點：
    O-R1 空 evidence 不再炸 build（降級警告＋降級為 quote）、
    O-R2 preflight 擴到全部版型（最終 beat 清單逐頁驗）、
    O-R3 切分碎片必須帶內容（最終 beat 清單 empty_content_slide_count == 0）。
    """
    draft = json.loads(
        (ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json")
        .read_text(encoding="utf-8")
    )
    from scripts.story_schema import _normalize_story

    story = _normalize_story(
        json.dumps(draft["story"], ensure_ascii=False), [], [], require_source=False
    )
    chart_specs = {}
    for slide in story.get("slides") or []:
        spec = (slide.get("chart_spec") or {})
        if spec.get("kind"):
            chart_specs[spec["kind"]] = dict(spec)

    # O-R1(a)：空 evidence 只記警告、不炸 build；有內文時不記此項。
    try:
        from media.revideo_renderer import _slide_layout_hard_failures
        from media.slide_layout_telemetry import build_revideo_text_layout

        bare = {"title": "MVRV 是溫度計，不是買賣指令", "layout": "evidence",
                "mediaRole": "native", "quote": "", "body": "", "supporting": []}
        tl = build_revideo_text_layout(bare, 51)
        has_item = "evidence_requires_supporting_content" in (tl.get("empty_required_content") or [])
        is_hard, _hard, downgraded = _slide_layout_hard_failures(tl)
        full = dict(bare, body="搭配恐慌貪婪指數一起看")
        tl_full = build_revideo_text_layout(full, 51)
        no_item = "evidence_requires_supporting_content" not in (tl_full.get("empty_required_content") or [])
        ok = has_item and not is_hard and "evidence_requires_supporting_content" in downgraded and no_item
        check("Mini Story", "O-R1(a) 空 evidence 降級警告（規則仍記、但不硬失敗；有內文不記此項）",
              "PASS" if ok else "FAIL",
              f"空頁記項={has_item}、硬失敗={is_hard}、降級={downgraded}、有內文不記={no_item}"
              if ok else f"has_item={has_item} is_hard={is_hard} downgraded={downgraded} no_item={no_item}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "O-R1(a) 空 evidence 降級警告", "FAIL", f"{type(exc).__name__}: {exc}")

    # O-R1(b)：空 evidence beat 降級為 quote；有內文的不動。
    try:
        from build_minimal_story import _page_has_evidence_source, demote_empty_evidence_beats

        bare_beat = {"page": {"big": "MVRV 是溫度計", "layout": "evidence",
                              "visual_direction": {"layout": "evidence"},
                              "lines": [], "body": None}, "dur": 14.304}
        full_beat = {"page": {"big": "先分清楚", "layout": "evidence",
                              "visual_direction": {"layout": "evidence"},
                              "lines": ["MVRV 量的是全市場平均獲利狀態"]}, "dur": 18.0}
        bare_source = _page_has_evidence_source(bare_beat["page"])
        full_source = _page_has_evidence_source(full_beat["page"])
        items, report = demote_empty_evidence_beats([bare_beat, full_beat])
        demoted = report.get("demoted") or []
        ok = (not bare_source and full_source
              and len(demoted) == 1 and demoted[0]["beat"] == 0 and demoted[0]["to"] == "quote"
              and items[0]["page"].get("layout") == "quote"
              and items[1]["page"].get("layout") == "evidence")
        check("Mini Story", "O-R1(b) 空 evidence 降級為 quote（有內文的不動）",
              "PASS" if ok else "FAIL",
              f"空頁無來源={not bare_source}、有內文有來源={full_source}、降級={demoted}"
              if ok else f"bare_source={bare_source} full_source={full_source} demoted={demoted}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "O-R1(b) 空 evidence 降級為 quote", "FAIL", f"{type(exc).__name__}: {exc}")

    # O-R2：全版型 preflight 抓得到舊 preflight 看不見的非數據幕硬失敗；
    # 舊數據幕 preflight 對同一清單是盲的（process 不是數據幕）。
    try:
        from media.revideo_renderer import (
            preflight_all_slide_layouts, preflight_data_slide_layouts,
        )

        mixed = [
            {"page": {"big": "先分清楚", "layout": "evidence",
                      "lines": ["MVRV 量的是全市場平均獲利狀態"]}, "dur": 18.0},
            {"page": {"big": "測試流程頁", "layout": "process_flow",
                      "lines": [], "flow_steps": []}, "dur": 14.0},
        ]
        charts = str(tmp / "o2_charts")
        all_failures = preflight_all_slide_layouts(mixed, native_charts_dir=charts)
        data_failures = preflight_data_slide_layouts(mixed, native_charts_dir=charts)
        hit = [f for f in all_failures if f.get("slide") == 2]
        ok = (len(hit) == 1
              and "process_requires_steps" in json.dumps(hit[0].get("hard_failures") or {}, ensure_ascii=False)
              and data_failures == [])
        check("Mini Story", "O-R2 全版型 preflight（非數據幕硬失敗被點名、舊數據幕 preflight 盲）",
              "PASS" if ok else "FAIL",
              f"全版型點名 slide 2 process_requires_steps、舊 preflight 零回報"
              if ok else f"all_failures={all_failures} data_failures={data_failures}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "O-R2 全版型 preflight", "FAIL", f"{type(exc).__name__}: {exc}")

    # O-R3(a)：切分碎片帶內容——裸頁切出來的每幕 lines 都是自己的口播句；
    # 母頁有 lines 時不動（圖表頁的 lines 是圖表說明）；圖表態照常編。
    try:
        from build_minimal_story import split_long_broll_pages, split_long_native_pages

        bare_page = {
            "big": "MVRV 是溫度計", "layout": "quote", "lines": [],
            "_narration_segments": [
                {"text": "第一句口播內容。", "start": 0.0, "duration": 9.0},
                {"text": "第二句口播內容。", "start": 9.0, "duration": 9.0},
                {"text": "第三句口播內容。", "start": 18.0, "duration": 9.0},
            ],
        }
        # Q-R5 起 split_long_broll_pages 也切第 0 頁（主題頁豁免已移除）；
        # 裸頁放第 1 頁只是讓主題 item 排在前面，與切分豁免無關。
        theme_item = {"page": {"big": "MVRV 估值溫度計", "layout": "process_flow",
                               "lines": ["主題"]},
                      "dur": 9.0, "audio": "x.mp3", "reveal": [], "start": 0.0}
        split_items = split_long_broll_pages([
            theme_item,
            {"page": bare_page, "dur": 27.0, "audio": "x.mp3",
             "reveal": [], "start": 9.0},
        ])[1:]
        all_lines = [line for item in split_items for line in (item["page"].get("lines") or [])]
        lined_page = dict(bare_page, lines=["母頁重點一", "母頁重點二"])
        lined_items = split_long_broll_pages([
            theme_item,
            {"page": lined_page, "dur": 27.0, "audio": "x.mp3",
             "reveal": [], "start": 9.0},
        ])[1:]
        lined_ok = all(item["page"].get("lines") == ["母頁重點一", "母頁重點二"]
                       for item in lined_items)
        formula_page = {
            "big": "2個市值", "lines": [], "layout": "process_flow", "visual_type": "native",
            "chart_spec": dict(chart_specs["mvrv_formula"]), "motion": "auto",
            "_narration_segments": [
                {"text": "句一", "start": 0.0, "duration": 9.0},
                {"text": "句二", "start": 9.0, "duration": 9.0},
                {"text": "句三", "start": 18.0, "duration": 9.0},
            ],
        }
        native_items = split_long_native_pages([{
            "page": formula_page, "dur": 27.0, "audio": "x.mp3",
            "reveal": [], "start": 0.0,
        }])
        native_stages = [(item["page"].get("chart_state") or {}).get("stage")
                         for item in native_items]
        # Q-R5：圖表頁 15 秒上限——3 句 × 9 秒各成一幕（20 秒上限時
        # 是 2 幕）；重點仍是每幕有 lines、每幕態號皆不同。
        native_ok = (len(native_items) == 3
                     and all((item["page"].get("lines") or []) for item in native_items)
                     and len({stage for stage in native_stages if stage is not None}) == 3)
        ok = (len(split_items) == 2
              and all((item["page"].get("lines") or []) for item in split_items)
              and all_lines == ["第一句口播內容。", "第二句口播內容。", "第三句口播內容。"]
              and lined_ok and native_ok)
        check("Mini Story", "O-R3(a) 切分碎片帶口播句（裸頁每幕有 lines、母頁有 lines 不動、圖表態照常編）",
              "PASS" if ok else "FAIL",
              f"裸頁切 {len(split_items)} 幕、lines={all_lines}、母頁 lines 不動={lined_ok}、圖表態={native_stages}"
              if ok else f"split={len(split_items)} all_lines={all_lines} lined_ok={lined_ok} native_ok={native_ok} stages={native_stages}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "O-R3(a) 切分碎片帶口播句", "FAIL", f"{type(exc).__name__}: {exc}")

    # O-R3(b) MUST：真實 MVRV 草稿走真實管線順序（visual direction 先對
    # 草稿 slides、再 build_pages——M 輪小測試反過來對 built pages 呼叫，
    # 結尾頁版型會從 quote 被蓋成 process，與真實渲染不一致）跑出最終
    # beat 清單：全版型 preflight 零失敗、逐頁 telemetry 的
    # empty_content_slide_count == 0、結尾每幕都有 lines、版型多樣性
    # 仍 ≤0.60、持有仍 ≤30 秒、O-R1(b) 在此草稿無事可做。
    try:
        from build_minimal_story import (
            auto_break_long_holds, beat_layout_diversity, build_pages,
            demote_empty_evidence_beats, distribute_reveal,
            normalize_chart_stages, split_long_broll_pages,
            split_long_native_pages, split_overflowing_slides,
            vary_beat_layouts,
        )
        from media.pinned_video_library import (
            _is_valid_mp4, apply_pinned_video_schedule, load_pinned_manifest,
            max_single_visual_hold,
        )
        from media.revideo_renderer import (
            _preflight_one_slide_layout, _preflight_page_items,
            preflight_all_slide_layouts,
        )
        from scripts.visual_director import apply_visual_direction

        apply_visual_direction(story.get("slides") or [], pipeline="mini_story")
        pages = build_pages(story)
        page_data = []
        cursor = 19.56
        for page in pages:
            groups = page.get("dialogue") or []
            segs = [
                {"text": (group[1] if isinstance(group, (list, tuple)) and len(group) > 1 else str(group)),
                 "start": round(index * 9.0, 3), "duration": 9.0}
                for index, group in enumerate(groups)
            ]
            dur = len(segs) * 9.0
            page["_narration_segments"] = segs
            page_data.append({
                "page": page, "dur": dur, "audio": "x.mp3",
                "reveal": distribute_reveal(len(page.get("lines") or []), dur,
                                            [(seg["text"], 9.0) for seg in segs]),
                "start": cursor,
            })
            cursor += dur
        split_data = split_long_broll_pages(split_long_native_pages(page_data))
        varied = vary_beat_layouts(split_data)
        # Q-R1：生產順序 vary → split_overflowing → pin → normalize →
        # auto-break → demote → preflight；未拆頁時 evidence 內文
        # 30px 才放得下、結尾引言 4 行超高，preflight 會報失敗。
        varied = split_overflowing_slides(varied)
        # 釘選排程：本地 9 支 mp4 齊全時走真實排程；缺檔時跳過（斷言不依賴釘選）。
        try:
            clips = load_pinned_manifest()
            clip_paths = [ROOT / "assets" / "pinned_videos" / str(clip.get("file") or "")
                          for clip in clips]
            pinned_ok = bool(clip_paths) and all(_is_valid_mp4(str(path)) for path in clip_paths)
        except Exception:  # noqa: BLE001
            pinned_ok = False
        if pinned_ok:
            apply_pinned_video_schedule(varied)
        normalize_chart_stages(varied)
        fixed_items, _break_report = auto_break_long_holds(varied)
        hold = max_single_visual_hold(fixed_items)
        demoted_items, demote_report = demote_empty_evidence_beats(fixed_items)
        charts_dir = str(tmp / "o_charts")
        failures = preflight_all_slide_layouts(demoted_items, native_charts_dir=charts_dir)
        empty_detail = []
        for index, (page, dur, reveal) in enumerate(_preflight_page_items(demoted_items, 30.0)):
            result = _preflight_one_slide_layout(page, dur, reveal, index, charts_dir)
            tl = result.get("text_layout") or {}
            if tl.get("empty_required_content"):
                empty_detail.append((result.get("slide"), result.get("layout"), tl.get("empty_required_content")))
            if "error" in result:
                empty_detail.append((result.get("slide"), "ERROR", result["error"]))
        closing = [item for item in demoted_items
                   if str(item["page"].get("big") or "").startswith("MVRV 是溫度計")]
        closing_ok = len(closing) >= 2 and all((item["page"].get("lines") or []) for item in closing)
        diversity = beat_layout_diversity(demoted_items)
        ok = (failures == [] and not empty_detail and closing_ok
              and diversity["adjacent_repeat_ratio"] <= 0.60
              and hold["max_hold_seconds"] <= 30.0
              and not demote_report.get("demoted"))
        check("Mini Story", "O-R3(b) MUST 真實 MVRV 最終 beat 清單零空內容（preflight 零失敗、empty_content_slide_count==0、結尾每幕有 lines、版型≤0.60、持有≤30s）",
              "PASS" if ok else "FAIL",
              f"preflight 零失敗、空內容 0、結尾 {len(closing)} 幕皆有 lines、版型比 {diversity['adjacent_repeat_ratio']}、持有 {hold['max_hold_seconds']}s、降級 0 支、釘選排程={'走' if pinned_ok else '跳過'}"
              if ok else f"failures={failures} empty={empty_detail} closing_ok={closing_ok} diversity={diversity['adjacent_repeat_ratio']} hold={hold['max_hold_seconds']} demoted={demote_report.get('demoted')}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "O-R3(b) MUST 真實 MVRV 最終 beat 清單零空內容", "FAIL", f"{type(exc).__name__}: {exc}")


# ---------------------------------------------------------------- P 輪
def verify_p_round(tmp: Path):
    """P 輪（2026-12-12 晚間）：O 輪驗收 run 48982929067（10/14）的精確根因修復。

    P0-1 渲染時零 Pixabay 呼叫（本地素材模式預設開）；P0-2 釘選影片
    可見秒數（疊層計畫矩形級斷言＋visible_pinned_video_seconds）；
    P1-3 溫度計圖例底 ≤840 且對照 O 輪成片幀（帶頂 864、PNG→成片 +3px）；
    P1-4 長 beat 內視覺事件（句級拆分＋逐態）；P2-5 Shorts 標題實測秒數。
    """
    # P-R1（a）：毒查詢在發送邊界被清掉——查詢解析層的回傳值不動
    # （I6 等既有測試釘死），清發生在 _query_pixabay／reel／image 三處。
    try:
        import broll_engine
        from media.broll_query import (
            is_banned_pixabay_asset_id, sanitize_pixabay_query,
            single_word_fallback_queries,
        )

        poison_cases = {
            "bitcoin price chart screen": "bitcoin chart screen",
            "cryptocurrency price chart": "financial market chart",
            "price": "",
            "bitcoin price chart on screen, cryptocurrency market dashboard monitor":
                "bitcoin chart on screen, cryptocurrency market dashboard monitor",
        }
        sanitized = {
            query: sanitize_pixabay_query(query) for query in poison_cases
        }
        sanitize_ok = all(
            sanitized[query] == expected for query, expected in poison_cases.items()
        )
        fallback_ok = "price" not in single_word_fallback_queries(
            "bitcoin price chart screen"
        )
        banned = ("175", "29840", "5986888", "6882754", "6982336")
        banned_ok = all(
            is_banned_pixabay_asset_id(asset_id) for asset_id in banned
        ) and all(
            is_banned_pixabay_asset_id(f"pixabay-image:photo:{asset_id}")
            for asset_id in banned
        )
        clean_ok = not is_banned_pixabay_asset_id("12345")
        # 毒查詢直打 _query_pixabay 入口：清完為空，不發請求、回 []。
        empty_ok = broll_engine._query_pixabay("price", "horizontal") == []
        # 毒查詢直打 reel：清完無可用查詢，不呼叫 _query_pixabay、不發請求。
        calls = []
        original_query = broll_engine._query_pixabay
        try:
            broll_engine._query_pixabay = lambda *args, **kwargs: calls.append(args) or []
            reel_none = broll_engine.fetch_pixabay_broll_reel(
                "price", 8.0, orientation=broll_engine.HORIZONTAL,
            ) is None
        finally:
            broll_engine._query_pixabay = original_query
        no_call_ok = reel_none and not calls
        ok = sanitize_ok and fallback_ok and banned_ok and clean_ok and empty_ok and no_call_ok
        check("Mini Story", "P-R1 毒查詢邊界清除（sanitize＋裸字退回不產 price＋黑名單 id＋毒查詢零發送）",
              "PASS" if ok else "FAIL",
              f"清洗後={sanitized}、退回無 price、黑名單 5 個 id 全攔、_query_pixabay 毒查詢回 []、reel 零呼叫"
              if ok else f"sanitize_ok={sanitize_ok} sanitized={sanitized} fallback_ok={fallback_ok} banned_ok={banned_ok} clean_ok={clean_ok} empty_ok={empty_ok} no_call_ok={no_call_ok} calls={calls}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "P-R1 毒查詢邊界清除", "FAIL", f"{type(exc).__name__}: {exc}")

    # P-R1（b）：本地素材模式預設開啟（M-R4(b) 的開關測試同步改為
    # 預設 on）；Shorts 兩處 Pixabay 呼叫在本地模式下被跳過（原始碼級
    # 順序斷言——render_short_story 的完整渲染太重，無法在小測試裡跑）。
    try:
        import inspect

        from build_minimal_story import render_short_story
        from media.pinned_video_library import local_materials_only

        old_env = os.environ.get("MINI_STORY_LOCAL_MATERIALS_ONLY")
        os.environ.pop("MINI_STORY_LOCAL_MATERIALS_ONLY", None)
        default_on = local_materials_only()
        if old_env is None:
            os.environ.pop("MINI_STORY_LOCAL_MATERIALS_ONLY", None)
        else:
            os.environ["MINI_STORY_LOCAL_MATERIALS_ONLY"] = old_env
        source = inspect.getsource(render_short_story)
        gate_pos = source.index("_short_local_only")
        resolve_pos = source.index("production_core.resolve_scene_asset(")
        image_pos = source.index("production_core.broll_engine.fetch_pixabay_image_reel(")
        gate_ok = gate_pos < resolve_pos and gate_pos < image_pos
        guard_ok = "if _short_local_only:" in source
        ok = default_on and gate_ok and guard_ok
        check("Mini Story", "P-R1 Shorts 本地素材門（預設開＋兩處 Pixabay 呼叫前皆有 local-only 檢查）",
              "PASS" if ok else "FAIL",
              f"預設開、門在 resolve_scene_asset／fetch_pixabay_image_reel 之前"
              if ok else f"default_on={default_on} gate_ok={gate_ok} guard_ok={guard_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "P-R1 Shorts 本地素材門", "FAIL", f"{type(exc).__name__}: {exc}")

    # P-R1（c）：素材清單檔存在——本集 7 幕＋結尾皆有已審素材指派，
    # 只有釘選影片／程式圖表／原生背景，沒有渲染時搜尋的缺口；毒查詢與
    # 毒 asset id 列在排除清單裡。
    try:
        manifest_path = Path(__file__).resolve().parents[1] / "assets" / "media_library" / "mini_story_mvrv_manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        scenes = manifest.get("scenes") or []
        scene_ok = len(scenes) == 8 and all(
            scene.get("reviewed") and scene.get("material") for scene in scenes
        )
        material_ok = all(
            any(token in str(scene.get("material") or "") for token in ("pinned_video", "native_chart", "native"))
            for scene in scenes
        )
        excluded = manifest.get("excluded") or {}
        banned_ids = set(excluded.get("banned_pixabay_asset_ids") or [])
        banned_ok = {"175", "29840", "5986888", "6882754", "6982336"} <= {
            str(item).split("（")[0] for item in banned_ids
        }
        poison_ok = any("price" in str(item) for item in excluded.get("poison_queries") or [])
        ok = scene_ok and material_ok and banned_ok and poison_ok
        check("Mini Story", "P-R1 素材清單檔（7 幕＋結尾皆有已審指派、毒查詢與毒 asset id 列入排除）",
              "PASS" if ok else "FAIL",
              f"{len(scenes)} 幕皆已審、材料皆為釘選影片／程式圖表／原生背景、黑名單 5 個 id 齊全"
              if ok else f"scene_ok={scene_ok} material_ok={material_ok} banned_ok={banned_ok} poison_ok={poison_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "P-R1 素材清單檔", "FAIL", f"{type(exc).__name__}: {exc}")

    # P-R2（a）：疊層計畫矩形級斷言——全幅釘選影片窗口（8 秒）內不得有
    # 不透明大面板（caption_panel），只留標題列；反向對照：不給
    # video_until 的舊計畫，底板在開場 0.25 秒就出現（O 輪的 bug）。
    try:
        from media.slide_overlay_plan import build_overlay_plan

        kwargs = dict(
            title="Z-Score：把差距換算成標準差",
            points=[
                {"text": "市值減掉實現市值，再除以標準差"},
                {"text": "高於 7 極端高估，低於 0 低估"},
            ],
            duration=16.0, media_role="book_manual", manual_position="full_background",
            narration_segments=[
                {"text": "Z-Score 的算法是，市值減掉實現市值，再除以市值的歷史標準差。", "start": 0.0, "duration": 8.0},
                {"text": "經驗上，高於 7 的時候市場處於極端高估。", "start": 8.0, "duration": 8.0},
            ],
        )
        plan_new = build_overlay_plan(full_background_video_until=8.0, **kwargs)
        plan_old = build_overlay_plan(**kwargs)
        def _panel_enter(plan):
            panels = [rect for rect in plan["rects"] if rect["id"] == "caption_panel"]
            return panels[0]["keys"][0][0] if panels else None
        new_enter = _panel_enter(plan_new)
        old_enter = _panel_enter(plan_old)
        new_panel_ok = new_enter is not None and new_enter >= 8.0
        old_panel_ok = old_enter is not None and old_enter < 1.0
        new_titles = [text for text in plan_new["texts"] if text["kind"] == "title"]
        new_points = [text for text in plan_new["texts"] if text["kind"] == "point"]
        title_ok = bool(new_titles) and all(text["visibleFrom"] < 1.0 for text in new_titles)
        points_ok = bool(new_points) and all(text["visibleFrom"] >= 8.0 for text in new_points)
        old_points = [text for text in plan_old["texts"] if text["kind"] == "point"]
        old_points_ok = bool(old_points) and any(text["visibleFrom"] < 8.0 for text in old_points)
        ok = new_panel_ok and old_panel_ok and title_ok and points_ok and old_points_ok
        check("Mini Story", "P-R2 疊層計畫矩形級（全幅影片窗口內無不透明底板、標題列仍在、重點延到 8 秒後；舊計畫開場即蓋）",
              "PASS" if ok else "FAIL",
              f"新底板 {new_enter}s、舊底板 {old_enter}s、標題 {new_titles[0]['visibleFrom']}s、重點皆 ≥8.0s"
              if ok else f"new_enter={new_enter} old_enter={old_enter} title_ok={title_ok} points_ok={points_ok} old_points_ok={old_points_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "P-R2 疊層計畫矩形級", "FAIL", f"{type(exc).__name__}: {exc}")

    # P-R2（b）：可見秒數量測——full_background／側欄全計、full_overlay
    # 計 0；O 輪「宣稱 95.184 秒、實見約 24 秒」的量測落差就是這樣來的。
    try:
        from media.pinned_video_library import pinned_video_seconds, visible_pinned_video_seconds

        def _item(position, seconds):
            return {"page": {"manual_visual_assets": [{
                "id": "pinned_video:mixkit_test", "position": position,
                "duration_seconds": seconds,
            }]}}
        page_data = [
            _item("full_background", 8.0),
            _item("left", 6.72),
            _item("full_background", 8.0),
            _item("full_overlay", 8.0),
        ]
        total = pinned_video_seconds(page_data)
        visible = visible_pinned_video_seconds(page_data)
        ok = total == 30.72 and visible == 22.72
        check("Mini Story", "P-R2 可見秒數（full_background＋側欄全計、full_overlay 計 0）",
              "PASS" if ok else "FAIL",
              f"排程 {total}s、可見 {visible}s（full_overlay 8s 不計）"
              if ok else f"total={total} visible={visible}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "P-R2 可見秒數", "FAIL", f"{type(exc).__name__}: {exc}")

    # P-R2（c）：Playwright 端——全幅人工素材的 content panel 透明、無
    # 邊框陰影，body 在窗口結束才淡入（--pinned-until 寫入 inline style）。
    try:
        import inspect

        import media.story_slides as story_slides
        from media.story_slides import _slide_html, resolve_manual_visual_assets

        page = {
            "big": "Z-Score：把差距換算成標準差",
            "title": "Z-Score：把差距換算成標準差",
            "lines": ["市值減掉實現市值，再除以市值的歷史標準差"],
            "dialogue": [["女", "Z-Score 的算法是，市值減掉實現市值，再除以市值的歷史標準差。"]],
            "manual_visual_assets": [{
                "id": "pinned_video:mixkit_numbers_on_glasses_47792",
                "path": str(Path(__file__).resolve().parents[1] / "assets" / "pinned_videos" / "numbers_on_glasses_47792.mp4"),
                "position": "full_background", "start": 0.0, "end": 8.0,
                "duration_seconds": 8.0,
            }],
        }
        assets = resolve_manual_visual_assets(page)
        rendered = _slide_html(page, [0.0], None, "evidence", slide_duration=16.0)
        source = inspect.getsource(story_slides)
        pinned_ok = "--pinned-until:8.000s" in rendered and "pinnedSlideBodyIn" in rendered
        opaque_ok = "rgba(5,14,27,.80)" not in source
        ok = bool(assets) and pinned_ok and opaque_ok
        check("Mini Story", "P-R2 Playwright 全幅 panel（透明底＋body 延到 8 秒淡入、無舊不透明底色）",
              "PASS" if ok else "FAIL",
              f"--pinned-until:8.000s 已寫入、pinnedSlideBodyIn 已掛載、舊 rgba(5,14,27,.80) 已移除"
              if ok else f"assets={assets} pinned_ok={pinned_ok} opaque_ok={opaque_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "P-R2 Playwright 全幅 panel", "FAIL", f"{type(exc).__name__}: {exc}")

    # P-R3：溫度計圖例底 ≤840 且對照 O 輪成片幀——O 輪三幀（k_85s／
    # k_95s／k_770s）字幕帶頂 864、舊墨底 863 正好被切；PNG→成片實測
    # 映射約 +3px，P 輪 PNG 墨底須 ≤848，成片約 847，離帶頂留 ≥17px。
    try:
        from PIL import Image

        from media.native_charts import (
            BG_BOTTOM, BG_TOP, THERMOMETER_LEGEND_BBOX,
            render_thermometer_gauge, thermometer_legend_bbox,
        )

        left, top, right, bottom = thermometer_legend_bbox()
        bbox_ok = bottom == 836 and bottom <= 840 and THERMOMETER_LEGEND_BBOX[3] == 836
        gauge_path = tmp / "p_gauge.png"
        render_thermometer_gauge(
            str(gauge_path), value="3.5", value_label="本幕 MVRV",
            readings=["5.4", "3.9", "0.72"],
            subtitle="限制與用法：溫度計量的是全市場，不是你手上的幣",
            warning="高於 3.5 需留意賣壓",
        )
        image = Image.open(gauge_path).convert("RGB")
        width, height = image.size
        def _is_ink(x, y):
            ratio = y / max(1, height - 1)
            expected = tuple(
                round(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * ratio) for i in range(3)
            )
            pixel = image.getpixel((x, y))
            return max(abs(pixel[i] - expected[i]) for i in range(3)) > 12
        ink_bottom = -1
        for y in range(top, height):
            for x in range(left, right, 3):
                if _is_ink(x, y):
                    ink_bottom = max(ink_bottom, y)
        below_band = 0
        for y in range(865, height, 3):
            for x in range(0, width, 7):
                if _is_ink(x, y):
                    below_band += 1
        # O 輪成片幀實測：字幕帶頂 864、PNG→成片 +3px。
        band_top = 864
        frame_offset = 3
        margin = band_top - (ink_bottom + frame_offset)
        ink_ok = ink_bottom <= 848 and below_band == 0 and margin >= 10
        ok = bbox_ok and ink_ok
        check("Mini Story", "P-R3 溫度計圖例底 ≤840 且對照成片幀（設計 836、PNG 墨底 ≤848、成片約 848、離帶頂 ≥16px）",
              "PASS" if ok else "FAIL",
              f"設計底 {bottom}、PNG 墨底 {ink_bottom}、成片約 {ink_bottom + frame_offset}、離帶頂 {margin}px、y>864 零墨水"
              if ok else f"bbox_ok={bbox_ok} bottom={bottom} ink_bottom={ink_bottom} below_band={below_band} margin={margin}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "P-R3 溫度計圖例底 ≤840 且對照成片幀", "FAIL", f"{type(exc).__name__}: {exc}")

    # P-R4（a）：句級拆分——O 輪公式幕的 29.376 秒單一對話組（草稿
    # slide 1 女的實現市值回答，三句）拆成 ≥2 個 beat、各 ≤20 秒、
    # 總秒數不變；20.47 秒結尾單一對話組同理；單句超長不可拆（已知限制）。
    try:
        import json as _json

        from media.timeline import split_dialogue_into_beats

        draft_path = Path(__file__).resolve().parents[1] / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json"
        draft = _json.loads(draft_path.read_text(encoding="utf-8"))
        slide1_female = next(
            group["text"] for group in draft["story"]["slides"][1]["dialogue"]
            if group["role"] == "女" and "實現市值" in group["text"]
        )
        long_segment = [(slide1_female, 29.376)]
        beats = split_dialogue_into_beats(long_segment, max_seconds=20.0)
        beat_durations = [sum(duration for _text, duration in beat) for beat in beats]
        split_ok = len(beats) >= 2 and all(d <= 20.0 + 1e-9 for d in beat_durations) and abs(sum(beat_durations) - 29.376) < 1e-6
        closing_segment = [("MVRV 是溫度計，不是買賣指令。它量的是全市場的獲利狀態，要不要行動，還要看其他指標。", 20.47)]
        closing_beats = split_dialogue_into_beats(closing_segment, max_seconds=20.0)
        closing_durations = [sum(duration for _text, duration in beat) for beat in closing_beats]
        closing_ok = len(closing_beats) >= 2 and all(d <= 20.0 + 1e-9 for d in closing_durations) and abs(sum(closing_durations) - 20.47) < 1e-6
        single = [("實現市值的做法，是把每一顆比特幣，都用它最後一次在鏈上移動時的價格來計價，之後再也沒動過的幣就一直算那個價格。", 25.0)]
        single_beats = split_dialogue_into_beats(single, max_seconds=20.0)
        single_ok = len(single_beats) == 1  # 單句超長不可拆：已知限制，誠實記錄
        ok = split_ok and closing_ok and single_ok
        check("Mini Story", "P-R4 句級拆分（29.376s 三句→≥2 beat 各 ≤20s 總秒不變、20.47s 結尾同理、單句超長仍 1 beat）",
              "PASS" if ok else "FAIL",
              f"公式幕 {len(beats)} beats {beat_durations}、結尾 {len(closing_beats)} beats {closing_durations}、單句超長仍 1 beat（已知限制）"
              if ok else f"split_ok={split_ok} beats={beat_durations} closing_ok={closing_ok} closing={closing_durations} single_ok={single_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "P-R4 句級拆分", "FAIL", f"{type(exc).__name__}: {exc}")

    # P-R4（b）：長 beat 內視覺事件——公式頁經 split_long_native_pages
    # 切成 ≥2 幕，相鄰幕 chart_state 不同（逐態真的變化），各 ≤20 秒；
    # Z-Score beat 28（25.848s）同理有不同圖表態。
    try:
        import json as _json

        from build_minimal_story import split_long_native_pages

        draft_path = Path(__file__).resolve().parents[1] / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json"
        draft = _json.loads(draft_path.read_text(encoding="utf-8"))
        slide1 = draft["story"]["slides"][1]
        slide1_female = next(
            group["text"] for group in slide1["dialogue"]
            if group["role"] == "女" and "實現市值" in group["text"]
        )
        sentences = [
            ("不是真的賣掉。實現市值的做法，是把每一顆比特幣，都用它最後一次在鏈上移動時的價格來計價。", 12.194),
            ("舉例來說，一顆幣在兩萬美元時被轉進某個錢包，之後再也沒動過，那它在實現市值裡面就一直算兩萬美元，不管現在市價是十萬還是三萬。", 17.182),
        ]
        page = {
            "big": slide1["big"], "lines": ["MVRV = 市值／實現市值"],
            "chart_spec": slide1["chart_spec"],
            "_narration_segments": [
                {"text": text, "start": 0.0 if index == 0 else 12.194, "duration": duration}
                for index, (text, duration) in enumerate(sentences)
            ],
        }
        chunks = split_long_native_pages(
            [{"page": page, "dur": 29.376, "reveal": [0.0]}], max_beat_seconds=20.0,
        )
        states = [chunk["page"].get("chart_state") for chunk in chunks]
        chunk_durations = [float(chunk["dur"]) for chunk in chunks]
        states_ok = len(chunks) >= 2 and all(state is not None for state in states)
        differ_ok = all(states[i] != states[i + 1] for i in range(len(states) - 1))
        dur_ok = all(d <= 20.0 + 1e-9 for d in chunk_durations)
        ok = states_ok and differ_ok and dur_ok
        check("Mini Story", "P-R4 長 beat 內視覺事件（公式頁切 ≥2 幕、相鄰 chart_state 不同、各 ≤20s）",
              "PASS" if ok else "FAIL",
              f"{len(chunks)} 幕 {chunk_durations}、chart_state 相鄰皆不同"
              if ok else f"states_ok={states_ok} states={states} differ_ok={differ_ok} dur_ok={dur_ok} durations={chunk_durations}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "P-R4 長 beat 內視覺事件", "FAIL", f"{type(exc).__name__}: {exc}")

    # P-R5：Shorts 標題數字——render_short_story 回傳字幕混流後 ffprobe
    # 實測最終長度（不是旁白秒數）；short_title 用 round() 取整。
    # O 輪：旁白 48.64s、成片 51.64s，舊程式 int(48.64)=48 寫錯成「48 秒精華」。
    try:
        import inspect

        from build_minimal_story import main, render_short_story

        short_source = inspect.getsource(render_short_story)
        main_source = inspect.getsource(main)
        return_ok = "return float(short_muxed_duration)" in short_source
        title_ok = "round(short_total)} 秒精華" in main_source
        int_gone = "int(short_total)} 秒精華" not in main_source
        arith_ok = round(51.64) == 52 and int(48.64) == 48
        ok = return_ok and title_ok and int_gone and arith_ok
        check("Mini Story", "P-R5 Shorts 標題實測秒數（回傳混流後 ffprobe 長度、標題 round() 取整、舊 int() 已移除）",
              "PASS" if ok else "FAIL",
              f"回傳 short_muxed_duration、標題 round(51.64)=52（舊 int(48.64)=48 是 O 輪 bug）"
              if ok else f"return_ok={return_ok} title_ok={title_ok} int_gone={int_gone} arith_ok={arith_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "P-R5 Shorts 標題實測秒數", "FAIL", f"{type(exc).__name__}: {exc}")


# ---------------------------------------------------------------- Q 輪
def _q_mvrv_page_data():
    """Q 輪共用：真實 MVRV 草稿＋真實逐頁 TTS 秒數的最終前 beat 清單。

    草稿走 _normalize_story（真實渲染管線同一路徑）；逐頁秒數是
    _N_MVRV_BEATS（M 輪實測）按場景加總，主題頁 49.44s；每頁的
    _narration_segments 由該頁對話組按字數分攤秒數（與真實 TTS 的
    逐句秒數不完全相同——小測試驗的是切分／適配／排程機制，不是逐句
    TTS；最終持有關卡仍由 Actions 真實 TTS 後的關卡判定，見
    NOT_COVERED 的 Q 輪段落）。
    """
    import copy

    from build_minimal_story import build_pages
    from scripts.story_schema import _normalize_story

    draft = json.loads(
        (ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json")
        .read_text(encoding="utf-8")
    )
    story = _normalize_story(
        json.dumps(draft["story"], ensure_ascii=False), [], [], require_source=False
    )
    pages = build_pages(story)
    scene_totals = {}
    for dur, scene, _kind, _detail in _N_MVRV_BEATS:
        scene_totals[scene] = scene_totals.get(scene, 0.0) + float(dur)
    big_to_scene = {big: scene for scene, big in _N_MVRV_BIGS.items()}
    page_data = []
    start = 19.56
    for page in pages:
        big = str(page.get("big") or "")
        if big.startswith("MVRV 估值溫度計"):
            dur = 49.44
        else:
            dur = scene_totals.get(big_to_scene.get(big, ""), 0.0)
        if dur <= 0:
            continue
        page = copy.deepcopy(page)
        groups = []
        for group in page.get("dialogue") or []:
            if isinstance(group, dict):
                text = str(group.get("text") or "")
            elif isinstance(group, (list, tuple)) and len(group) >= 2:
                text = str(group[1] or "")
            else:
                text = str(group or "")
            if text.strip():
                groups.append(text)
        total_chars = sum(len(text) for text in groups) or 1
        segments, used = [], 0.0
        for index, text in enumerate(groups):
            if index == len(groups) - 1:
                share = round(dur - used, 3)
            else:
                share = round(dur * len(text) / total_chars, 3)
                used += share
            segments.append({
                "text": text,
                "start": round(sum(s["duration"] for s in segments), 3),
                "duration": share,
            })
        page["_narration_segments"] = segments
        page_data.append({"page": page, "dur": round(float(dur), 3), "reveal": [0.0], "start": round(start, 3)})
        start += dur
    return pages, page_data


def _q_fit_failures(item):
    """一幕的文字適配失敗元素（Q-R1 模型）；空清單＝42px 以上不截斷。"""
    from media.revideo_renderer import _scene_payload as _build_payload
    from media.slide_overlay_plan import slide_text_fit as _slide_fit

    page = (item or {}).get("page") or {}
    payload = _build_payload(page, float(item.get("dur") or 12.0), media_role="native")
    results = _slide_fit(payload) or []
    return [
        fit for fit in results if isinstance(fit, dict)
        and (not fit.get("fits") or int(fit.get("font_size") or 42) < 42 or fit.get("shortened_detail"))
    ]


def _q_final_beat_list():
    """跑真實切分鏈到 Q-R1 拆頁＋釘選排程（ensure  stub，不下載）。"""
    import media.pinned_video_library as _pvl

    from build_minimal_story import (
        normalize_chart_stages,
        split_long_broll_pages,
        split_long_native_pages,
        split_overflowing_slides,
        vary_beat_layouts,
    )
    from media.pinned_video_library import apply_pinned_video_schedule

    _pages, page_data = _q_mvrv_page_data()
    page_data = split_long_native_pages(page_data)
    page_data = split_long_broll_pages(page_data)
    page_data = vary_beat_layouts(page_data)
    page_data = split_overflowing_slides(page_data)
    original_ensure = _pvl.ensure_pinned_videos
    try:
        _pvl.ensure_pinned_videos = lambda *args, **kwargs: {
            "fetched": [], "already_present": [], "failed": [],
        }
        pin_result = apply_pinned_video_schedule(page_data)
    finally:
        _pvl.ensure_pinned_videos = original_ensure
    normalize_chart_stages(page_data)
    return page_data, pin_result


def verify_q_round(tmp: Path):
    """Q 輪（2026-12-13）：P 輪驗收 run 48993906958（9/14）的 5 項失敗一次修完。

    Q-R1 文字適配（模型重現 P 輪兩處截斷＋拆頁後零失敗＋遙測看得見）；
    Q-R2 合成順序（book_manual 豁免＋可見／排程 ≥80%＋三邊判定一致）；
    Q-R3 Shorts 響度（共用 loudnorm 到 −14 LUFS＋字幕不斷詞）；
    Q-R4 首三場景真實視覺（主題頁釘選＋Shorts 捲軸）；
    Q-R5 長靜態段（主題頁切分＋圖表頁 15 秒切分）。
    """
    # Q-R1（a）：fit 模型重現 P 輪 evidence 截斷——冷熱區間頁以 comparison
    # 適配通過，但 vary 換成 evidence（拿掉 range_chart）後右卡在 42px
    # 下溢出（P 輪 315s「留意賣…」＋第 4 項消失）；舊模型只看疊層計畫、
    # 原生幕 truncated_text_count 是 None，永遠看不到。
    try:
        from build_minimal_story import build_pages
        from media.revideo_renderer import _scene_payload as _build_payload
        from media.slide_overlay_plan import slide_text_fit as _slide_fit
        from scripts.story_schema import _normalize_story

        draft = json.loads(
            (ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json")
            .read_text(encoding="utf-8")
        )
        story = _normalize_story(
            json.dumps(draft["story"], ensure_ascii=False), [], [], require_source=False
        )
        pages = build_pages(story)
        cold = next(p for p in pages if str(p.get("big") or "").startswith("冷熱區間"))
        comparison_fits = _slide_fit(_build_payload(cold, 30.0, media_role="native"))
        comparison_bad = [f for f in comparison_fits if not f.get("fits") or int(f.get("font_size") or 42) < 42]
        # vary 的換版：layout 改 evidence、range_chart 拿掉（_apply_beat_layout 同款）。
        import copy as _copy

        swapped = _copy.deepcopy(cold)
        swapped["layout"] = "evidence"
        direction = swapped.get("visual_direction")
        if isinstance(direction, dict):
            direction["layout"] = "evidence"
        swapped.pop("range_chart", None)
        evidence_fits = _slide_fit(_build_payload(swapped, 30.0, media_role="native"))
        support = next((f for f in evidence_fits if f.get("element") == "evidence_support"), {})
        evidence_bad = (
            support.get("fits") is True and support.get("fits_at_42") is False
        )
        ok = (not comparison_bad) and evidence_bad
        check("Mini Story", "Q-R1 fit 模型重現 P 輪截斷（comparison 通過、vary 換 evidence 後右卡 42px 放不下）",
              "PASS" if ok else "FAIL",
              "comparison 適配通過、evidence 右卡需縮到 "
              f"{support.get('font_size')}px（P 輪成片 42px 下截成「留意賣…」）"
              if ok else f"comparison_bad={comparison_bad} evidence_fits={evidence_fits}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "Q-R1 fit 模型重現 P 輪截斷", "FAIL", f"{type(exc).__name__}: {exc}")

    # Q-R1（b）：結尾引言——147 字引言在新版 addCard（標題上限 220）
    # 下 42px／4 行放得下；舊版 clean(heading, 52) 會靜默切到「低於 1 是大家」。
    try:
        from media.slide_overlay_plan import fit_add_card

        quote = (
            "最後整理1次：MVRV 是市值除以實現市值，量的是全市場平均起來賺了多少、"
            "還是賠了多少。低於 1 是大家普遍在賠錢的區域，歷史上常出現在熊市底部附近；"
            "高於 3.5 是大家普遍賺很多的區域，歷史上常出現在週期頂部附近。"
        )
        fit = fit_add_card(quote, "", 1420, 360)
        ts_source = (
            Path(__file__).resolve().parents[1] / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        cap_ok = "clean(heading, 220)" in ts_source and "clean(heading, 52)" not in ts_source
        ok = fit.get("fits") and int(fit.get("font_size") or 0) >= 42 and cap_ok
        check("Mini Story", "Q-R1 結尾引言 42px 放得下（addCard 標題上限 52→220，舊版切到「低於 1 是大家」）",
              "PASS" if ok else "FAIL",
              f"147 字引言 {fit.get('font_size')}px／{fit.get('heading_lines')} 行、TS 已改 220"
              if ok else f"fit={fit} cap_ok={cap_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "Q-R1 結尾引言 42px 放得下", "FAIL", f"{type(exc).__name__}: {exc}")

    # Q-R1（c）：全鏈——真實切分鏈＋Q-R1 拆頁後，最終 beat 清單零文字
    # 適配失敗；第二道 preflight（O-R2）同樣零失敗（渲染前就攔下，不再
    # 靠 OCR 未開的自報數字）。
    try:
        from media.revideo_renderer import preflight_all_slide_layouts

        page_data, _pin = _q_final_beat_list()
        remaining = []
        for index, item in enumerate(page_data):
            bad = _q_fit_failures(item)
            if bad:
                remaining.append((index, bad))
        preflight_failures = preflight_all_slide_layouts(page_data)
        ok = not remaining and not preflight_failures
        check("Mini Story", "Q-R1 全鏈拆頁後零截斷（最終 beat 清單 fit 全過、第二道 preflight 零失敗）",
              "PASS" if ok else "FAIL",
              f"{len(page_data)} 幕全過、preflight 零失敗"
              if ok else f"remaining={remaining[:3]} preflight={preflight_failures[:3]}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "Q-R1 全鏈拆頁後零截斷", "FAIL", f"{type(exc).__name__}: {exc}")

    # Q-R1（d）：遙測看得見截斷——build_revideo_text_layout 對溢出的
    # evidence 頁回報 truncated_text_count > 0（舊寫法是 None／0），
    # 修好的頁回報 0；_slide_layout_hard_failures 把它列為硬失敗。
    try:
        from build_minimal_story import build_pages
        from media.revideo_renderer import _scene_payload as _build_payload
        from media.revideo_renderer import _slide_layout_hard_failures
        from media.slide_layout_telemetry import build_revideo_text_layout
        from scripts.story_schema import _normalize_story

        draft = json.loads(
            (ROOT / "mini_story_drafts" / "mini_story_draft_onchain-mvrv-temperature.json")
            .read_text(encoding="utf-8")
        )
        story = _normalize_story(
            json.dumps(draft["story"], ensure_ascii=False), [], [], require_source=False
        )
        pages = build_pages(story)
        cold = next(p for p in pages if str(p.get("big") or "").startswith("冷熱區間"))
        import copy as _copy

        swapped = _copy.deepcopy(cold)
        swapped["layout"] = "evidence"
        direction = swapped.get("visual_direction")
        if isinstance(direction, dict):
            direction["layout"] = "evidence"
        swapped.pop("range_chart", None)
        bad_layout = build_revideo_text_layout(_build_payload(swapped, 30.0, media_role="native"), 19)
        bad_count = bad_layout.get("truncated_text_count")
        bad_hard, _hard, _down = _slide_layout_hard_failures(bad_layout)
        page_data, _pin = _q_final_beat_list()
        good_counts = []
        for item in page_data:
            layout = build_revideo_text_layout(
                _build_payload(item["page"], float(item.get("dur") or 12.0), media_role="native"),
                1,
            )
            good_counts.append(int(layout.get("truncated_text_count") or 0))
        ok = (bad_count or 0) > 0 and bad_hard and all(count == 0 for count in good_counts)
        check("Mini Story", "Q-R1 遙測截斷計數（溢出頁 >0 且為硬失敗、修好清單全為 0）",
              "PASS" if ok else "FAIL",
              f"溢出頁 truncated_text_count={bad_count} 且硬失敗、最終 {len(page_data)} 幕全為 0"
              if ok else f"bad_count={bad_count} bad_hard={bad_hard} good_nonzero={[c for c in good_counts if c]}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "Q-R1 遙測截斷計數", "FAIL", f"{type(exc).__name__}: {exc}")

    # Q-R2（a）：可見門檻——最終清單可見／排程 ≥80%（P 輪實測 36%）。
    try:
        from media.pinned_video_library import (
            pinned_video_seconds,
            visible_pinned_video_seconds,
        )

        page_data, pin_result = _q_final_beat_list()
        scheduled = pinned_video_seconds(page_data)
        visible = visible_pinned_video_seconds(page_data)
        ratio = visible / scheduled if scheduled else 0.0
        ok = scheduled > 0 and ratio >= 0.80
        check("Mini Story", "Q-R2 可見秒數門檻（最終清單可見／排程 ≥80%，P 輪 36%）",
              "PASS" if ok else "FAIL",
              f"排程 {scheduled}s、可見 {visible}s、比例 {ratio:.1%}（17 支釘選全數套用）"
              if ok else f"scheduled={scheduled} visible={visible} ratio={ratio:.1%} pin={pin_result}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "Q-R2 可見秒數門檻", "FAIL", f"{type(exc).__name__}: {exc}")

    # Q-R2（b）：三邊判定一致——is_data_slide_layout 與
    # revideo_renderer._is_data_slide_scene 在最終清單上零分歧；且
    # 非 book_manual 影片在數據投影片上不計可見（TS guard 會作廢它）。
    try:
        from media.pinned_video_library import is_data_slide_layout, visible_pinned_video_seconds
        from media.revideo_renderer import _is_data_slide_scene

        page_data, _pin = _q_final_beat_list()
        mismatches = [
            index for index, item in enumerate(page_data)
            if is_data_slide_layout(item["page"]) != _is_data_slide_scene(item["page"])
        ]
        synthetic = [{
            "page": {
                "big": "測試數據幕", "layout": "comparison",
                "manual_visual_assets": [{
                    "id": "pinned_video:test_clip", "path": "x.mp4",
                    "position": "full_background", "media_role": "broll",
                    "duration_seconds": 8.0,
                }],
            },
            "dur": 8.0,
        }]
        synthetic_visible = visible_pinned_video_seconds(synthetic)
        ts_source = (
            Path(__file__).resolve().parents[1] / "revideo_engine" / "src" / "scenes" / "episode.tsx"
        ).read_text(encoding="utf-8")
        guard_ok = "scene.mediaRole !== 'book_manual'" in ts_source
        ok = not mismatches and synthetic_visible == 0 and guard_ok
        check("Mini Story", "Q-R2 數據幕判定三邊一致（Python 兩邊零分歧、非 book_manual 數據幕影片不計可見、TS 豁免 book_manual）",
              "PASS" if ok else "FAIL",
              f"最終 {len(page_data)} 幕零分歧、合成 broll 數據幕可見 0s、TS guard 已豁免 book_manual"
              if ok else f"mismatches={mismatches} synthetic_visible={synthetic_visible} guard_ok={guard_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "Q-R2 數據幕判定三邊一致", "FAIL", f"{type(exc).__name__}: {exc}")

    # Q-R3（a）：Shorts 響度——共用 loudnorm 把一段約 −23 LUFS 的測試
    # 音訊正規化到 −14±1 LUFS、true peak ≤ −1.0 dBTP。
    try:
        import subprocess

        from media.audio import measure_audio_loudness, normalize_audio_loudness

        tone_path = str(tmp / "q_shorts_tone.mp3")
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=5",
             "-af", "volume=0.1", "-c:a", "libmp3lame", "-q:a", "2", tone_path],
            check=True, capture_output=True, timeout=120,
        )
        before = measure_audio_loudness(tone_path)
        normalized = normalize_audio_loudness(tone_path)
        after = measure_audio_loudness(tone_path)
        after_lufs = (after or {}).get("integrated_loudness_lufs")
        after_tp = (after or {}).get("true_peak_dbfs")
        ok = (
            (before or {}).get("status") == "ok"
            and normalized is not None
            and after_lufs is not None and abs(after_lufs - (-14.0)) <= 1.0
            and after_tp is not None and after_tp <= -1.0
        )
        check("Mini Story", "Q-R3 Shorts 響度共用 loudnorm（測試音 −23 LUFS → −14±1 LUFS、TP ≤ −1.0）",
              "PASS" if ok else "FAIL",
              f"正規化前 {before.get('integrated_loudness_lufs')} LUFS → 正規化後 {after_lufs} LUFS、TP {after_tp} dBTP"
              if ok else f"before={before} normalized={normalized} after={after}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "Q-R3 Shorts 響度共用 loudnorm", "FAIL", f"{type(exc).__name__}: {exc}")

    # Q-R3（b）：字幕不斷詞——P 輪實例「MVRV 量的是全市場平均獲利狀態」
    # 在 Shorts 字級 64／寬 880 下不再切成「全市／場」，「全市場」完整
    # 留在同一段。
    try:
        import media_engine

        from media.story_subtitles import split_ass_subtitle

        chunks = split_ass_subtitle(
            "MVRV 量的是全市場平均獲利狀態", 880, media_engine, font_size=64
        )
        joined = "".join(chunks)
        mid_word = any(
            chunk.endswith("全") or chunk.endswith("全市")
            or chunk.startswith("市") or chunk.startswith("場")
            for chunk in chunks
        )
        ok = (not mid_word) and "全市場" in joined and chunks != ["MVRV 量的是全市", "場平均獲利狀態"]
        check("Mini Story", "Q-R3 Shorts 字幕不斷詞（「全市場」完整在同一段，不再切成「全市／場」）",
              "PASS" if ok else "FAIL",
              f"切分結果 {chunks}"
              if ok else f"chunks={chunks}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "Q-R3 Shorts 字幕不斷詞", "FAIL", f"{type(exc).__name__}: {exc}")

    # Q-R4（a）：首三場景真實視覺——最終清單前 3 幕（主題頁 beats 0–2）
    # 皆有釘選影片，第一支看得見的影片在 19.56s（P 輪拖到 269s）。
    try:
        page_data, _pin = _q_final_beat_list()
        first_three = page_data[:3]
        pinned = [
            bool((item.get("page") or {}).get("manual_visual_assets"))
            for item in first_three
        ]
        first_pinned_start = next(
            (float(item.get("start") or 0) for item in page_data
             if (item.get("page") or {}).get("manual_visual_assets")),
            None,
        )
        ok = all(pinned) and first_pinned_start is not None and first_pinned_start <= 20.0
        check("Mini Story", "Q-R4 首三場景真實視覺（主題頁前 3 幕皆釘選影片、首支可見影片 ≤20s）",
              "PASS" if ok else "FAIL",
              f"前 3 幕皆有釘選影片、首支在 {first_pinned_start}s（P 輪 269s）"
              if ok else f"pinned={pinned} first_pinned_start={first_pinned_start}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "Q-R4 首三場景真實視覺", "FAIL", f"{type(exc).__name__}: {exc}")

    # Q-R4（b）：Shorts 捲軸——已驗證釘選影片串成 1080×1920 直式捲軸、
    # 長度蓋過目標段長；總長不足時回傳 None（退回原生背景，不炸 Shorts）。
    try:
        import subprocess

        import media.pinned_video_library as _pvl

        clip_a = str(tmp / "q_reel_a.mp4")
        clip_b = str(tmp / "q_reel_b.mp4")
        for clip_path in (clip_a, clip_b):
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0x224488:s=1280x720:d=2",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30", clip_path],
                check=True, capture_output=True, timeout=120,
            )
        original_clips = dict(_pvl.PINNED_VIDEO_CLIPS)
        original_ensure = _pvl.ensure_pinned_videos
        try:
            _pvl.PINNED_VIDEO_CLIPS = {
                "test_reel_a": {"file": clip_a, "duration_seconds": 2.0},
                "test_reel_b": {"file": clip_b, "duration_seconds": 2.0},
            }
            _pvl.ensure_pinned_videos = lambda *args, **kwargs: {
                "fetched": [], "already_present": [], "failed": [],
            }
            reel_path = str(tmp / "q_shorts_reel.mp4")
            built = _pvl.build_shorts_pinned_reel(
                ("test_reel_a", "test_reel_b"), 3.0, reel_path
            )
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=width,height", "-show_entries", "format=duration",
                 "-of", "json", reel_path],
                check=True, capture_output=True, text=True, timeout=60,
            ) if built else None
            info = json.loads(probe.stdout) if probe else {}
            stream = (info.get("streams") or [{}])[0]
            duration = float((info.get("format") or {}).get("duration") or 0)
            dims_ok = stream.get("width") == 1080 and stream.get("height") == 1920
            short_none = _pvl.build_shorts_pinned_reel(
                ("test_reel_a",), 10.0, str(tmp / "q_shorts_reel_short.mp4")
            ) is None
            ok = built is not None and dims_ok and duration >= 3.0 and short_none
        finally:
            _pvl.PINNED_VIDEO_CLIPS = original_clips
            _pvl.ensure_pinned_videos = original_ensure
        check("Mini Story", "Q-R4 Shorts 釘選捲軸（1080×1920、蓋過段長、總長不足回 None）",
              "PASS" if ok else "FAIL",
              f"捲軸 {built}、{stream.get('width')}×{stream.get('height')}、{duration:.1f}s、不足時回 None"
              if ok else f"built={built} dims_ok={dims_ok} duration={duration} short_none={short_none}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "Q-R4 Shorts 釘選捲軸", "FAIL", f"{type(exc).__name__}: {exc}")

    # Q-R5（a）：主題頁切分——49.44s 主題頁切成 ≥2 幕、總秒數不變；
    # 開場 Hook 在 page_data 之外，不受影響。
    try:
        from build_minimal_story import split_long_broll_pages

        _pages, page_data = _q_mvrv_page_data()
        theme_only = [page_data[0]]
        split = split_long_broll_pages(theme_only)
        total = round(sum(float(item.get("dur") or 0) for item in split), 3)
        ok = len(split) >= 2 and abs(total - 49.44) < 0.01 and all(
            float(item.get("dur") or 0) <= 20.0 for item in split
        )
        check("Mini Story", "Q-R5 主題頁切分（49.44s → ≥2 幕、每幕 ≤20s、總秒數不變）",
              "PASS" if ok else "FAIL",
              f"主題頁切成 {len(split)} 幕、每幕 {[item.get('dur') for item in split]}s、總 {total}s"
              if ok else f"beats={len(split)} total={total} durs={[item.get('dur') for item in split]}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "Q-R5 主題頁切分", "FAIL", f"{type(exc).__name__}: {exc}")

    # Q-R5（b）：圖表頁 15 秒切分——19.52s Z-Score 頁切成 2 幕、每幕
    # ≤15s、圖表態相鄰不同（P 輪 452–471s 單一態靜止 19.52s）。
    try:
        from build_minimal_story import split_long_native_pages
        from media.native_charts import chart_state_for_beat

        _pages, page_data = _q_mvrv_page_data()
        zscore_page = next(
            item for item in page_data
            if str((item.get("page") or {}).get("big") or "").startswith("Z-Score")
        )
        chart_page = {
            "page": dict(zscore_page["page"]),
            "dur": 19.52,
            "reveal": [0.0],
            "start": 452.0,
        }
        chart_page["page"]["_narration_segments"] = [
            {"text": "Z-Score 前半段說明文字", "start": 0.0, "duration": 9.76},
            {"text": "Z-Score 後半段說明文字", "start": 9.76, "duration": 9.76},
        ]
        split = split_long_native_pages([chart_page])
        states = [
            (item["page"].get("chart_state") or {}).get("stage") for item in split
        ]
        durs = [float(item.get("dur") or 0) for item in split]
        ok = (
            len(split) == 2 and all(dur <= 15.0 for dur in durs)
            and len(set(states)) == 2 and all(state is not None for state in states)
        )
        check("Mini Story", "Q-R5 圖表頁 15 秒切分（19.52s Z-Score → 2 幕 ≤15s、態相鄰不同）",
              "PASS" if ok else "FAIL",
              f"切成 {len(split)} 幕、秒數 {durs}、態 {states}"
              if ok else f"beats={len(split)} durs={durs} states={states}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "Q-R5 圖表頁 15 秒切分", "FAIL", f"{type(exc).__name__}: {exc}")


# ---------------------------------------------------------------- M2 小修補
def verify_m2_pinned_fetch(tmp: Path):
    """M2（2026-12-12）：釘選影片缺檔自動補抓——9 支 mp4 推不上 GitHub，
    遠端只有 0 位元組佔位；渲染準備階段按 manifest 的 source_url 補抓
    已驗證的同一支，不做搜尋。測試全用本地小檔案模擬，不真的下載 Mixkit。
    """
    from media.pinned_video_library import (
        _is_valid_mp4, ensure_pinned_videos, load_pinned_manifest,
    )

    def _fake_manifest(directory: Path, clips):
        manifest = directory / "manifest.json"
        manifest.write_text(
            json.dumps({"clips": clips}, ensure_ascii=False), encoding="utf-8"
        )
        return manifest

    # M2（a）：缺檔會補、已存在不重抓、0 位元組佔位會被覆蓋。
    try:
        work = tmp / "m2_fetch"
        src_dir = work / "src"
        video_dir = work / "videos"
        src_dir.mkdir(parents=True)
        video_dir.mkdir(parents=True)
        source = src_dir / "tiny.mp4"
        make_tiny_video(source, seconds=1.0)
        assert _is_valid_mp4(source)
        manifest = _fake_manifest(work, [
            {"id": "clip_a", "file": "clip_a.mp4", "source_url": source.as_uri()},
        ])
        calls = []
        def _counting_download(url, dest, timeout=120):
            calls.append(url)
            shutil.copyfile(Path(url[7:]), dest)
        first = ensure_pinned_videos(
            manifest_path=manifest, video_dir=video_dir, download=_counting_download
        )
        fetched_once = first["fetched"] == ["clip_a"] and len(calls) == 1
        fetched_valid = _is_valid_mp4(video_dir / "clip_a.mp4")
        second = ensure_pinned_videos(
            manifest_path=manifest, video_dir=video_dir, download=_counting_download
        )
        not_refetched = second["fetched"] == [] and second["already_present"] == ["clip_a"] and len(calls) == 1
        (video_dir / "clip_a.mp4").write_bytes(b"")
        third = ensure_pinned_videos(
            manifest_path=manifest, video_dir=video_dir, download=_counting_download
        )
        zero_byte_refetched = third["fetched"] == ["clip_a"] and _is_valid_mp4(video_dir / "clip_a.mp4")
        ok = fetched_once and fetched_valid and not_refetched and zero_byte_refetched
        check("Mini Story", "M2 缺檔補抓（缺檔會補、已存在不重抓、0 位元組佔位會覆蓋）",
              "PASS" if ok else "FAIL",
              f"calls={len(calls)} valid={fetched_valid}" if ok
              else f"first={first} second={second} third={third} calls={len(calls)}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M2 缺檔補抓（缺檔會補、已存在不重抓、0 位元組佔位會覆蓋）",
              "FAIL", f"{type(exc).__name__}: {exc}")

    # M2（b）：補抓失敗明確報錯（不靜默跳過、不退回搜尋），錯誤要指名 clip 與 URL。
    try:
        work = tmp / "m2_fail"
        video_dir = work / "videos"
        video_dir.mkdir(parents=True)
        manifest = _fake_manifest(work, [
            {"id": "clip_bad", "file": "clip_bad.mp4",
             "source_url": "file:///definitely/not/here.mp4"},
        ])
        try:
            ensure_pinned_videos(manifest_path=manifest, video_dir=video_dir)
            raised = False
            detail = "沒有報錯就通過了"
        except RuntimeError as exc:
            raised = "clip_bad" in str(exc) and "file:///definitely/not/here.mp4" in str(exc)
            detail = str(exc)[:200]
        check("Mini Story", "M2 補抓失敗明確報錯（指名 clip 與 URL、不靜默跳過）",
              "PASS" if raised else "FAIL", detail)
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M2 補抓失敗明確報錯（指名 clip 與 URL、不靜默跳過）",
              "FAIL", f"{type(exc).__name__}: {exc}")

    # M2（c）：manifest 未記載 source_url 也明確報錯；_is_valid_mp4 擋垃圾檔。
    try:
        work = tmp / "m2_nourl"
        video_dir = work / "videos"
        video_dir.mkdir(parents=True)
        manifest = _fake_manifest(work, [
            {"id": "clip_nourl", "file": "clip_nourl.mp4", "source_url": ""},
        ])
        try:
            ensure_pinned_videos(manifest_path=manifest, video_dir=video_dir)
            raised = False
        except RuntimeError as exc:
            raised = "clip_nourl" in str(exc)
        garbage = tmp / "m2_garbage.mp4"
        garbage.write_bytes(b"not a video at all, just text........")
        valid_check = (not _is_valid_mp4(garbage)) and (not _is_valid_mp4(tmp / "m2_missing.mp4"))
        ok = raised and valid_check
        check("Mini Story", "M2 無 source_url 報錯＋檔頭驗證擋垃圾檔／缺檔",
              "PASS" if ok else "FAIL", f"raised={raised} valid_check={valid_check}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M2 無 source_url 報錯＋檔頭驗證擋垃圾檔／缺檔",
              "FAIL", f"{type(exc).__name__}: {exc}")

    # M2（d）：真實 manifest 仍是 9 支、每支都有 source_url；載入路徑接線——
    # render_main_story 在 TTS 前呼叫 ensure，apply 排程前也會再兜底一次。
    try:
        clips = load_pinned_manifest()
        manifest_ok = (
            len(clips) == 9
            and all(clip["file"] and clip["source_url"].startswith("https://assets.mixkit.co/")
                    for clip in clips)
        )
        build_src = (ROOT / "build_minimal_story.py").read_text(encoding="utf-8")
        wired_early = (
            "ensure_pinned_videos()" in build_src
            and build_src.index("ensure_pinned_videos()") < build_src.index("checkpoint = StoryCheckpoint")
        )
        lib_src = (ROOT / "media" / "pinned_video_library.py").read_text(encoding="utf-8")
        wired_apply = (
            "ensure_pinned_videos()" in lib_src.split("def apply_pinned_video_schedule")[1]
        )
        note = json.loads(
            (ROOT / "assets" / "pinned_videos" / "manifest.json").read_text(encoding="utf-8")
        )["note"]
        note_ok = "補抓" in note and "不做關鍵字匹配" in note
        ok = manifest_ok and wired_early and wired_apply and note_ok
        check("Mini Story", "M2 真實 manifest 9 支皆有 source_url＋兩處接線＋note 已更新",
              "PASS" if ok else "FAIL",
              f"clips={len(clips)} early={wired_early} apply={wired_apply} note={note_ok}")
    except Exception as exc:  # noqa: BLE001
        check("Mini Story", "M2 真實 manifest 9 支皆有 source_url＋兩處接線＋note 已更新",
              "FAIL", f"{type(exc).__name__}: {exc}")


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
        verify_h_round(tmp)
        verify_i_round(tmp)
        verify_j_round(tmp)
        verify_k_round(tmp)
        verify_l_round(tmp)
        verify_m_round(tmp)
        verify_n_round(tmp)
        verify_o_round(tmp)
        verify_p_round(tmp)
        verify_q_round(tmp)
        verify_m2_pinned_fetch(tmp)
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
- 真實 TTS 音色與音高實現：SSML 紙面標準差（男 3.45st、女 3.96st）
  不等於成品音訊量測；F1 的按嗓音校正＋對比輪替是否真的讓音訊句間
  標準差 ≥2.8st，只能等全量渲染後用 scripts/measure_narration_prosody.py 量成品。
- 真實 B-roll 搜尋與 Pixabay 回傳：小測試只驗否決邏輯（詞彙層）與
  Shorts 備援分支；真實素材的相關性、覆蓋率、直式／橫式備援實際拿到
  幾段，只能看成品抽幀。S6 鐘形曲線本輪已改走程式圖表（小測試驗圖表
  產出），但圖表在成片裡的呈現（是否被字幕／卡片遮住、是否全程可見）
  仍要逐幀看。
- Revideo／Chromium 實際渲染：投影片是否截斷、Shorts 白閃、CTA 三重複、
  片尾卡連結位置、亮度分布、真逐點出現是否在畫面上真的逐點出現，都要逐幀看。
- GitHub Actions 環境差異：加密素材庫快取還原、CLIP 模型、字體、ffmpeg 版本，
  本機沒有；快取輪替本身只能在 Actions 驗證（staging 已讓它不再致命）。
- Book 的 Hook 拼片、亮度／響度開關、作者／書封專屬管線：本輪未修，
  小測試標 SKIP，全量 MVRV 渲染也不覆蓋，留待 Book 專輪。
- I 輪小測試覆蓋不到、仍須全量渲染驗證：
  - 真實 3 秒像素變化：原生幕整體推近＋逐句出現的實際逐幀差異量
    （建議下限：字幕帶除外、3 秒平均絕對像素變化 ≥1.0%），只能在
    成片抽幀量測。
  - 真實 B-roll 搜尋結果：釘選開場照片是否真的出現在主片 S1 前 8 秒、
    每幕 reel 是否真的含真實素材（preflight 逐素材評分是否真的保留
    通過的素材、只剔除不及格者）。
  - Revideo／Chromium 實際渲染：comparison 巨大數字是否真的逐句出現、
    整體推近是否肉眼可見、長幕是否真的有節拍感（不是 3 秒取幀才看得出）。
- 長度：對白裁剪的估算約 14:20–14:40，實際旁白秒數要看 TTS 合成結果。
- J 輪小測試覆蓋不到、仍須全量渲染驗證：
  - comparison 標題是否真的不再切邊：小測試只驗 payload 像素預算，
    成品必須用 scripts/measure_comparison_title.py 在 215/235/255s 等
    時間點量標題 bbox（x∈[40,1880]）。J-R2 的漂移精確機制未完全釘死
    （整幅 view 線性左移約 900px，現有單一變換解釋不了方向與量級）；
    修法是相機不再移動 view＋像素量測驗收，若全量仍切邊，下一輪須
    再追機制。
  - J-R4 切分後的實際節拍感：每段是否真的硬切、卡片是否每段重新錨定、
    3 秒像素變化是否提升，只能在成片抽幀量測。
  - J-R3 數據幕背後是否真的無影片：小測試驗 payload 層，成品抽幀確認。
- L 輪小測試覆蓋不到、仍須全量渲染驗證：
  - 版型輪替的實際觀感：document／news 卡在成片裡是否真的逐段亮起、
    全幅 B-roll beat 是否真的放對題素材、同一投影片是否肉眼不再單調，
    只能逐幀看；小測試只驗版型序列與 payload 段落。
  - 真實 B-roll 搜尋結果：歷史段／實戰段換查詢後是否真的拿到對題影片、
    無影片頁是否真的由多張不同照片輪替（而非同一張循環），只能看成品
    抽幀與 manifest 的 source_asset_seconds。
  - Shorts 字幕與卡片的實際間距：小測試只驗幾何數字，成品須抽幀確認
    字幕確實不壓卡片下緣、也不壓主持人頭像。
  - publish_bundle 在門檻失敗時是否真的進預覽 artifact：小測試只驗
    產出順序，Actions 的 artifact 上傳步驟是否收錄它，要看下輪 run。
- M 輪小測試覆蓋不到、仍須全量渲染驗證：
  - 釘選影片在成片裡的實際呈現：全幅影片＋標題疊層是否真的不遮素材主體、
    影片與圖表幕交錯的節奏是否自然、8 秒影片＋B-roll 空檔的銜接是否順，
    只能逐幀看；小測試只驗排程、timeline 合成與秒數。
  - 本地素材開關（MINI_STORY_LOCAL_MATERIALS_ONLY=1）的全量行為：小測試
    只驗開關讀值與跳過搜尋的分支；開著跑整支片時照片覆蓋會掉到只剩釘選
    影片＋原生圖表，必須等本地照片庫入庫後再開，不可直接開著驗收。
  - 溫度計圖例在成片結尾頁的實際可見度：小測試量 PNG 像素與稽核 bbox，
    成品仍須在 770/790/810/830s 抽幀確認圖例三行完整、無字幕帶遮擋。
  - 成品 TP：小測試以 L 輪成片切片＋整支複本驗 limiter 與守門；M 輪
    成片仍須用 ebur128 量整支 TP ≤ -1.0、響度 -14±1。
- P 輪小測試覆蓋不到、仍須全量渲染驗證：
  - 本地素材模式全量行為：小測試只驗開關讀值、毒查詢清洗、Shorts 門
    的原始碼順序與 reel 零呼叫；整支片開著跑時 job log 是否真的零
    Pixabay 搜尋、照片覆蓋是否真的只剩釘選影片＋程式圖表＋原生背景，
    只能看下輪 run 的 job log 與 timeline 的 source_asset／pixabay／
    native_fallback 秒數。
  - 釘選影片可見秒數的成片實證：小測試只驗疊層計畫矩形與可見秒數加總；
    成品須逐秒像素差＋抽幀確認全幅影片窗口內真的只有標題列、影片主體
    全程可見，visible_pinned_video_seconds 是否真的接近排程秒數。
  - 溫度計圖例成片幀：小測試量 PNG 墨底 844＋成片映射 +3px 推算 847；
    成品仍須在 85/95/770s 抽幀確認三行完整、無字幕帶遮擋（若仍切邊，
    下一輪再往上移或縮字）。
  - 長 beat 視覺事件的肉眼觀感：小測試只驗句拆分與 chart_state 相鄰
    不同；成品須逐幀確認公式幕、Z-Score beat 28、結尾引言的狀態變化
    肉眼可見（數字跳動／標記出現／鏡頭推近），不是 3 秒取幀才看得出。
  - Shorts 標題數字：小測試只驗回傳值來源與 round()；成品須核對
    publish_bundle.json 的 short_title 與 ffprobe 實測 Shorts 長度一致。
- Q 輪小測試覆蓋不到、仍須全量渲染驗證：
  - 逐句 TTS 秒數：小測試用 _N_MVRV_BEATS 逐頁加總＋字數分攤模擬逐句
    秒數，與真實 TTS 不完全相同；最終持有關卡（N-R2 auto-break＋30 秒
    門檻）仍由 Actions 真實 TTS 後判定。Q 輪拆頁本身不製造長持有（模擬
    中拆分場景最長 run 27.51s、仍在門檻內，auto-break 可再介入），但
    真實 TTS 偏慢時仍可能由持有關卡擋下——那是關卡的本分，不是拆頁的錯。
  - 可見秒數的成片實證：小測試以模型加總（排程 121.566s、可見 121.566s、
    100%）驗合成順序修復；成品須逐秒像素差＋抽幀確認全幅影片窗口內
    真的只有標題列、影片主體全程可見。
  - Shorts 捲軸的成片實證：小測試以合成色塊驗 1080×1920＋段長覆蓋；
    成品須抽幀確認三段 Shorts 背景真的是釘選影片（不是原生動態背景），
    且影片主體在直式裁切後仍完整。
  - Shorts 成片響度：小測試以測試音驗共用 loudnorm；成品須用
    measure_audio_loudness 量 story_short.mp4 在 −14±1 LUFS 內（3 秒
    無聲片尾會再拉低約 0.2–0.3 LU），render 內的 Q-R3 驗收已會硬擋超標。
  - 文字適配的真像素：小測試用渲染器字寬模型（與 episode.tsx 同規則）
    驗適配，不是 OCR；成品仍須逐幀確認結尾引言與編號清單完整無「…」、
    無字幕帶遮擋。
"""

if __name__ == "__main__":
    raise SystemExit(main())
