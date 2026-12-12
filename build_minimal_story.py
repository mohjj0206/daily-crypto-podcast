"""深度故事圖解線：保留獨立編輯敘事，媒體執行交由共用 ProductionCore。

設計目標：
- 深色專業財經數據分析版型：主標題、核心 KPI 卡、數據圖表與口播同步重點。
- 僅呈現素材中有來源依據的數據；缺少可靠數值時不虛構圖表，改顯示分析重點。
- 主片採 16:9 資訊圖解，Shorts 維持直式精華版型。
- 雙人 TTS、旁白時鐘、B-Roll、影音合成與驗收使用共用製片核心。

輸出：story_main.mp4、story_short.mp4、story_thumb.jpg、story_metadata.txt。
"""

import hashlib
import difflib
import html
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor

import presentation
import market_data
import broll_engine
import media_engine
from media.tts import CHANNEL_TTS_PROFILE, write_voice_delivery_audit
from scripts.editorial import sample_host_catchphrases
from scripts.production import is_test_mode, youtube_upload_enabled
from scripts.production_rules import mini_story_rules, rule_int
from scripts.story_preflight import audit_story_preflight, write_story_preflight_report
from scripts.orchestrator import require_publish_ready
from scripts.story_schema import (
    MAX_LINE_CHARS,
    MAX_LINES_PER_SLIDE,
    _clean_text,
    _len_lines,
    _normalize_chart,
    _normalize_metrics,
    _normalize_story,
)
from scripts.story_pages import (
    build_pages as _build_story_pages_impl,
    split_summary_lines as _split_story_summary_lines_impl,
    prepare_native_fallback_page as _prepare_native_fallback_page,
)

from media.story_slides import (
    _broll_background_html, _slide_html, dedupe_slide_lines, resolve_manual_visual_assets,
    resolve_story_visual_asset, assign_story_layouts,
)
from media.native_charts import resolve_native_chart
from media.branding import (
    build_intro_animation_filter,
    create_intro_frame as create_brand_intro_frame,
    create_topic_bridge_video,
    prepare_intro_audio,
    probe_video_frame_count,
    render_intro_with_hook_card,
    create_short_outro_video,
    normalize_short_audio_for_concat,
)
from media.slide_motion import resolve_slide_motion
from media.storyboard import normalize_scene
from media.story_visual_query import (
    resolve_story_broll_query as _resolve_story_broll_query_impl,
    story_query_tokens as _story_query_tokens,
    story_visual_query_is_specific as _story_visual_query_is_specific,
)
from media.crypto_visuals import build_coin_badges_html, coin_icon_credit
from media.story_capture import render_slide_video, _story_frame_count, _story_frame_counts, concat_story_segments, _capture_offset_from_recording_duration, _probe_recording_duration
from media.revideo_renderer import REVIDEO_RENDERER_VERSION, _layout as _render_layout
from media.production_telemetry import record_stage
from media.avatar_compositor import (mux_speaker_avatars as _mux_speaker_avatars, mux_vertical_speaker_avatars as _mux_vertical_speaker_avatars)

from scripts.content_integrity import build_integrity_report, write_integrity_report, update_integrity_report

from scripts.prebuilt_story import load_prebuilt_story, _mascot_banter_metrics, validate_channel_stance, source_sha256
from scripts.production_research import run_mini_story_research_assist
from scripts.notebooklm_studio import write_visual_usage_report
from scripts.visual_director import apply_visual_direction, write_visual_direction_report
from scripts.mini_story_checkpoint import StoryCheckpoint

from scripts.story_research import (
    _custom_target_range,
    _extract_source_sections,
    _extract_transcript_act_sections,
    build_transcript_story_data,
)

from media.timeline import (NarrationTimeline, append_speaker_interval, rebase_speaker_intervals, distribute_reveal_timestamps as _distribute_reveal_impl)
from media.audio import bgm_attribution_text, embed_subtitle_track, plan_episode_sfx_cues
from media.production_core import ProductionCore
from media.production_plan import ProductionPlan
from media.short_output import finalize_short_output
from media.browser_capture import BrowserVideoCapture
from media.episode_assembly import assemble_episode_segments
from media.broll_policy import format_broll_attribution
from media.shorts_layout import (
    MINI_STORY_SHORTS_SUBTITLE_BASELINE_RATIO,
    mini_story_shorts_subtitle_baseline_y,
    wrap_short_display_lines,
)
from media.short_strategy import SHORT_CTA_SECONDS, short_highlight_budget
from media.story_subtitles import (
    build_ass as _build_story_ass_impl,
    clean_subtitle_text as _clean_story_subtitle_impl,
    fmt_ass as _fmt_story_ass_impl,
    split_ass_subtitle as _split_story_subtitle_impl,
    latest_complete_subtitle_end,
)
from media.ffmpeg_utils import (
    escape_filter_path as _escape_filter_path,
    ensure_nonempty_file as _ensure_nonempty_file_impl,
    verify_media_output,
    mux_video_audio,
)
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright


# ── 常數 ──────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TW_TZ = timezone(timedelta(hours=8))
TODAY_STR = datetime.now(TW_TZ).strftime("%Y年%m月%d日")
IS_TEST = is_test_mode()

OUTRO_DURATION = 12.0
OUTRO_PAUSE = 1.5
OUTRO_TOTAL_DURATION = OUTRO_DURATION
SHORT_OUTRO_DURATION = 3.0
MAIN_W, MAIN_H = media_engine.MAIN_VIDEO_WIDTH, media_engine.MAIN_VIDEO_HEIGHT
FPS = media_engine.VIDEO_FPS

# 單一主題總口播字數目標（含開場；頁數不設硬性限制）。
TARGET_MIN_CHARS = 2600
TARGET_MAX_CHARS = 3400

# Mini Story 唯一腳本來源：專案根目錄 CHATGPT.TXT。
# 保留舊檔名大小寫相容，但正式檔名優先使用 CHATGPT.TXT。
CHATGPT_FILENAMES = ("CHATGPT.TXT", "CHATGPT.txt")
# 低於此字數視為腳本未完整，不得退回新聞或其他自動生成來源。
CHATGPT_MIN_CHARS = 100
# 男主播唯一名稱為「比特汪」。
STORY_CATCHPHRASE_CANDIDATES = []


def fetch_opening_prices():
    """沿用 market_data 的報價驗證與備援來源，避免 Mini Story 自行維護一套行情 API。"""
    prices = {"BTC": None, "ETH": None}
    try:
        primary_quotes = market_data.fetch_coingecko_quotes()
    except Exception as error:
        print(f"[Minimal] CoinGecko 批次報價不可用，改走行情備援：{error}")
        primary_quotes = {}

    for name, symbol in (("BTC", "BTCUSDT"), ("ETH", "ETHUSDT")):
        try:
            price, change_pct = market_data.fetch_market_quote(symbol, primary_quotes)
            prices[name] = {"usd": price, "change": change_pct}
        except Exception as error:
            print(f"[Minimal] {name} 開場報價不可用，略過報價：{error}")
    return prices


def _chatgpt_path():
    """回傳實際存在的 CHATGPT 素材檔路徑；找不到時回傳預設檔名（供寫入用）。"""
    for name in CHATGPT_FILENAMES:
        candidate = os.path.join(BASE_DIR, name)
        if os.path.exists(candidate):
            return candidate
    return os.path.join(BASE_DIR, CHATGPT_FILENAMES[0])


def read_chatgpt_material():
    """讀取根目錄 CHATGPT.TXT，完整保留研究稿章節、空行與 Markdown 格式。

    Mini Story 僅允許使用這份檔案作為原始腳本；缺檔、讀取失敗或內容過短
    一律明確中止，不得靜默改用 RSS 新聞或其他生成腳本。
    回傳 (material_text, used_path)。
    """
    path = _chatgpt_path()
    if not os.path.isfile(path):
        raise FileNotFoundError(
            f"Mini Story 必須使用專案根目錄 CHATGPT.TXT，但找不到檔案：{path}"
        )
    try:
        with open(path, encoding="utf-8-sig") as handle:
            raw = handle.read()
    except Exception as err:
        raise RuntimeError(f"Mini Story 無法讀取 CHATGPT.TXT：{err}") from err

    material = raw.strip()
    min_source_chars = rule_int("MINI_STORY_SOURCE_MIN_CHARS", CHATGPT_MIN_CHARS, 1, 10000)
    if len(material) < min_source_chars:
        raise ValueError(
            f"CHATGPT.TXT 內容不足（{len(material)} 字，至少需要 "
            f"{min_source_chars} 字）；為避免改用其他腳本，本次停止製片。"
        )
    return material, path


def _validate_story_video(path, label, production_core=None):
    """相容入口：使用共用 ffprobe 影音驗收並保留 Minimal QA 訊息。"""
    duration = (
        production_core.get_output_validation(path)["duration_seconds"]
        if production_core is not None else verify_media_output(path, require_audio=True)
    )
    size_bytes = os.path.getsize(path)
    print(
        f"[Minimal Render QA] {label} 通過：{duration:.2f}s，"
        f"{size_bytes:,} bytes。"
    )
    return {"duration_seconds": round(duration, 3), "size_bytes": size_bytes}


def _transcript_section_has_dedicated_narration(title, slides):
    """Require an exact, single-act slide tag and real narration for verbatim transcripts."""
    for slide in slides or []:
        tags = [
            str(section).strip()
            for section in (slide.get("source_sections") or [])
            if str(section).strip()
        ]
        if tags == [str(title).strip()]:
            dialogue = slide.get("dialogue") or []
            def has_text(item):
                if isinstance(item, dict):
                    return bool(str(item.get("text") or "").strip())
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    return bool(str(item[1] or "").strip())
                return False
            if any(has_text(item) for item in dialogue):
                return True
    return False


def _source_sha256_for_material(material):
    """Prefer the exact source file bytes; fall back to supplied text for isolated tests."""
    source_path = _chatgpt_path()
    if os.path.isfile(source_path):
        return source_sha256(source_path)
    return hashlib.sha256(str(material or "").encode("utf-8")).hexdigest()


def build_custom_story(material, prices):
    """只接受 ChatGPT 預製片 JSON；完整且未超長的逐字稿可沿用確定性分鏡。

    Mini Story 的 GitHub Actions 不再負責編劇、濃縮、補寫或修復 JSON，
    避免執行時消耗 Gemini/OpenRouter 額度，也避免不同模型改寫已核准的研究稿。
    """
    prebuilt_raw = os.environ.get("MINI_STORY_PREBUILT_FILE", "CHATGPT_MINI_STORY.json").strip()
    prebuilt_name = os.path.basename(prebuilt_raw)
    # 允許指定 mini_story_drafts/ 下的草稿相對路徑；否則沿用檔名放專案根目錄的舊行為。
    prebuilt_path = (
        os.path.join(BASE_DIR, prebuilt_raw)
        if ("/" in prebuilt_raw or os.sep in prebuilt_raw)
        else os.path.join(BASE_DIR, prebuilt_name)
    )
    if os.path.isfile(prebuilt_path):
        # 草稿預覽（測試模式專用）：MINI_STORY_DRAFT_PREVIEW=true 且檔名為
        # mini_story_draft_*.json 時，直接讀取研究草稿，不做 CHATGPT.TXT 的
        # SHA-256 綁定。未開啟該變數時，草稿仍走下方核准稿驗證（SHA 不符即失敗），
        # 核准稿流程與 CHATGPT.TXT 最低字數停工門檻不變。
        if (
            os.environ.get("MINI_STORY_DRAFT_PREVIEW", "").strip().lower() == "true"
            and prebuilt_name.startswith("mini_story_draft_")
            and prebuilt_name.endswith(".json")
        ):
            from scripts.mini_story_topic_pipeline import load_draft_preview_json

            draft = load_draft_preview_json(prebuilt_path)
            story = _normalize_story(
                json.dumps(draft["story"], ensure_ascii=False), [], prices, require_source=False
            )
            story["_draft_preview"] = True
            story["_source_sha256"] = str((draft.get("source") or {}).get("sha256") or "")
            print(
                "[Minimal] 草稿預覽模式：使用研究草稿 "
                f"{draft.get('topic_id')}（未核准，僅供測試預覽）。"
            )
            return story
        target_min_chars, target_max_chars = _custom_target_range(material)
        story, audit = load_prebuilt_story(
            material=material,
            source_path=_chatgpt_path(),
            prebuilt_path=prebuilt_path,
            prices=prices,
            required_sections=_extract_source_sections(material),
            target_min_chars=target_min_chars,
            target_max_chars=target_max_chars,
            normalizer=_normalize_story,
        )
        story["_source_sha256"] = str(audit.get("source_sha256") or _source_sha256_for_material(material))
        print(
            "[Minimal] ChatGPT 預製片 JSON 驗證通過："
            f"{audit['section_count']} 幕、{audit['slide_count']} 頁、"
            f"{audit['spoken_chars']:,} 字；來源 SHA-256 已核對。"
        )
        return story

    transcript_markers = sum(
        1 for line in (material or "").splitlines()
        if line.strip().startswith(("主持人 A：", "主持人 A:", "主持人 B：", "主持人 B:"))
    )
    act_markers = len(_extract_transcript_act_sections(material))
    if act_markers >= 2 and transcript_markers >= 4:
        data = build_transcript_story_data(material)
        target_min_chars, target_max_chars = _custom_target_range(material)
        if data["_transcript_spoken_chars"] > target_max_chars:
            raise RuntimeError(
                "CHATGPT.TXT 是超長逐字稿，但缺少 CHATGPT_MINI_STORY.json。"
                "請由 ChatGPT 預先完成逐幕濃縮與分鏡，並提供與原稿 SHA-256 相符的 JSON；"
                "本次不會呼叫 Gemini，也不會在 GitHub Actions 內改寫原稿。"
            )
        story = _normalize_story(
            json.dumps(data, ensure_ascii=False), [], prices, require_source=True
        )
        stance_metrics = validate_channel_stance(story)
        story["_source_sha256"] = _source_sha256_for_material(material)
        print(
            "[Minimal] 頻道立場檢查："
            + ("本集涉及比特幣，已自然表達長期立場。" if stance_metrics["channel_stance_required"] else "本集主題不需硬帶入比特幣立場。")
        )
        required_sections = _extract_source_sections(material)
        missing = [
            section for section in required_sections
            if not _transcript_section_has_dedicated_narration(section, data["slides"])
        ]
        if data["_transcript_spoken_chars"] < target_min_chars or missing:
            raise ValueError(
                "完整逐字稿未通過篇幅或章節驗證，請提供 CHATGPT_MINI_STORY.json；"
                f"口播 {data['_transcript_spoken_chars']:,} 字，"
                f"最低 {target_min_chars:,} 字，缺漏章節 {missing[:6]}。"
            )
        print(
            "[Minimal] 未提供預製 JSON；完整逐字稿符合篇幅，"
            "使用確定性分鏡（不呼叫生成式 AI）："
            f"{data['_transcript_act_count']} 幕、{len(story['slides'])} 頁。"
        )
        return story

    raise RuntimeError(
        "Mini Story 缺少 CHATGPT_MINI_STORY.json。"
        "請在準備 CHATGPT.TXT 時，同步由 ChatGPT 產生預製片 JSON；"
        "此流程不再使用 Gemini、OpenRouter 或其他模型代寫。"
    )


# ── 極簡高留白舞台 HTML ──────────────────────────────────
def synth_dialogues(groups, prefix, production_core=None):
    """相容入口：單組口播也透過 Daily／Mini Story 共用 ProductionCore 批次服務。"""
    core = production_core or ProductionCore("minimal_story", broll_engine=broll_engine)
    results = core.synthesize_segments(
        enumerate(groups),
        lambda item: media_engine.synth_audio_segment(
            item, prefix, voice_profile=CHANNEL_TTS_PROFILE
        ),
        max_workers=5,
        context="Mini Story",
    )
    return results


def concat_audio(files, out_name, production_core=None):
    """Backward-compatible wrapper over the shared ordered audio assembler."""
    core = production_core or ProductionCore("minimal_story")
    core.assemble_audio_segments(
        files,
        f"{out_name}.txt",
        out_name,
        absolute_paths=True,
        context="Mini Story",
    )
    return out_name

def distribute_reveal(n_lines, total_dur, dialogue_segments=None):
    """相容入口：依 TTS 句長與文字長度安排重點揭示時間。"""
    return _distribute_reveal_impl(n_lines, total_dur, dialogue_segments)


# ── J-R4：長原生幕按口播切短節拍 ─────────────────────────
# 判定「確定是原生投影片」的版型（與 media/revideo_renderer.py 的
# _DATA_SLIDE_LAYOUT_TOKENS 同義）：這類頁面渲染時沒有 B-roll 背景，
# 長時間靜止最明顯。B-roll 場景句本身已有實景動態，不切分。
_NATIVE_BEAT_LAYOUTS = (
    "comparison", "versus", "document", "news", "data", "metric", "bar", "chart",
)
# 每段鏡頭運動交替；刻意避開 slow_zoom_in（渲染迴圈會把它轉成
# resolve_slide_motion 的輪替值），也絕不用 static。
_NATIVE_BEAT_MOTIONS = (
    "pan_left", "slow_zoom_out", "pan_right", "parallax", "pan_up", "pan_down",
)


def _is_deterministic_native_page(page):
    """True when the page is guaranteed to render as a native slide (no B-roll)."""
    page = page if isinstance(page, dict) else {}
    layout = str(page.get("layout") or "").lower()
    if any(layout == token or layout.startswith(token) for token in _NATIVE_BEAT_LAYOUTS):
        return True
    if page.get("chart_spec"):
        return True
    chart = page.get("chart")
    if isinstance(chart, dict) and chart.get("points"):
        return True
    return False


def split_long_native_pages(page_data, max_beat_seconds=20.0, max_gap_seconds=8.0):
    """J-R4: split long native pages into short beats.

    A deterministically-native page longer than max_beat_seconds is split
    by its dialogue segments into beats of <= 3 sentences / <= 20s. Each
    beat re-anchors the same title/cards with its own alternating camera
    motion and its own reveal timestamps (densified so no gap exceeds
    max_gap_seconds, boundaries included). Short native pages are kept
    whole but their reveal lists are densified the same way.

    Total duration, subtitle events and the global narration clock are
    untouched: beats partition the page's own segments, and the final
    film's audio is the global narration concat, not per-page audio.
    Pages with manual_visual_assets are never split (hand-placed timing).
    Returns a new list; the input is not mutated.
    """
    from media.timeline import densify_reveal_timestamps as _densify
    from media.timeline import split_dialogue_into_beats as _split_beats
    from media.native_charts import chart_state_for_beat as _chart_state_for_beat
    from media.native_charts import normalize_chart_spec as _normalize_chart_spec
    import copy

    def _assign_chart_state(page, beat_index, total_beats):
        """N-R1：給圖表頁的 beat 寫入逐態（原地改 copy 後的 page）。

        沒有合法 chart_spec 時不寫；單幕圖表顯示全圖（最後一態）。
        空組跳過（chart_state_for_beat 依 spec 計算），相鄰 beat
        的圖必不相同。
        """
        spec = _normalize_chart_spec(page.get("chart_spec"))
        if spec is None:
            return
        state = _chart_state_for_beat(spec["kind"], beat_index, total_beats, spec)
        if state is not None:
            page["chart_state"] = state
            page.pop("chart", None)
            page.pop("chart_path", None)

    out = []
    for page_index, item in enumerate(page_data or []):
        page = item.get("page") or {}
        dur = float(item.get("dur") or 0)
        if not _is_deterministic_native_page(page):
            out.append(item)
            continue
        segments = page.get("_narration_segments") or []
        has_manual_assets = bool(page.get("manual_visual_assets"))
        # Q-R5：圖表頁（chart_spec）單一圖表態最多持有 15 秒——P 輪
        # Z-Score 頁 19.52 秒單一態靜止（452–471s），20 秒上限放它整頁
        # 通過；15 秒上限迫使它切成兩個 beat、各拿不同圖表態。
        limit = 15.0 if page.get("chart_spec") else max_beat_seconds
        if has_manual_assets or dur <= limit or not segments:
            # Short native scene: keep whole, densify reveal coverage, and
            # make sure it has a real (non-static) camera motion — a native
            # scene with no motion is a static slide for its whole duration.
            new_item = dict(item)
            new_item["reveal"] = _densify(item.get("reveal") or [], dur, max_gap_seconds)
            if not page.get("motion") or str(page.get("motion")).strip().lower() == "static":
                new_page = copy.deepcopy(page)
                new_page["motion"] = _NATIVE_BEAT_MOTIONS[page_index % len(_NATIVE_BEAT_MOTIONS)]
                new_item["page"] = new_page
            else:
                new_page = copy.deepcopy(page)
                new_item["page"] = new_page
            # N-R1：未切分的圖表頁是單幕——顯示全圖（最後一態）。
            _assign_chart_state(new_page, 0, 1)
            out.append(new_item)
            continue
        beats = _split_beats(segments, max_sentences=3, max_seconds=limit)
        if len(beats) <= 1:
            new_item = dict(item)
            new_item["reveal"] = _densify(item.get("reveal") or [], dur, max_gap_seconds)
            if not page.get("motion") or str(page.get("motion")).strip().lower() == "static":
                new_page = copy.deepcopy(page)
                new_page["motion"] = _NATIVE_BEAT_MOTIONS[page_index % len(_NATIVE_BEAT_MOTIONS)]
                new_item["page"] = new_page
            else:
                new_page = copy.deepcopy(page)
                new_item["page"] = new_page
            # N-R1：切分後只剩一幕的圖表頁同樣顯示全圖。
            _assign_chart_state(new_page, 0, 1)
            out.append(new_item)
            continue
        lines = page.get("lines") or []
        offset = 0.0
        for beat_index, beat in enumerate(beats):
            beat_dur = sum(duration for _text, duration in beat)
            chunk_page = copy.deepcopy(page)
            # O-R3：切分碎片必須帶著內容——母頁沒有 lines／body 時（如結尾
            # 收束頁只有口播），碎片用自己這幕的口播句當 lines；否則碎片
            # 是裸頁，版型備援會把它推去 evidence、渲染再因空 supporting
            # 硬失敗（N 輪 slide 51）。母頁有 lines 時不動（圖表頁的 lines
            # 是圖表說明，不該被口播句蓋掉）。
            if not _page_has_paragraph_source(chunk_page):
                chunk_page["lines"] = [text for text, _duration in beat]
            chunk_page["_narration_segments"] = [
                {
                    "text": text,
                    "start": round(sum(d for _t, d in beat[:index]), 3),
                    "duration": round(duration, 3),
                }
                for index, (text, duration) in enumerate(beat)
            ]
            chunk_page["motion"] = _NATIVE_BEAT_MOTIONS[beat_index % len(_NATIVE_BEAT_MOTIONS)]
            # N-R1：每個 beat 一個圖表態——第 k 個 beat 畫 0..k 組。
            _assign_chart_state(chunk_page, beat_index, len(beats))
            chunk_reveal = distribute_reveal(len(lines), beat_dur, list(beat))
            chunk_reveal = _densify(chunk_reveal, beat_dur, max_gap_seconds)
            out.append({
                "page": chunk_page,
                "dur": round(beat_dur, 3),
                "audio": item.get("audio"),
                "reveal": chunk_reveal,
                "start": round(float(item.get("start") or 0) + offset, 3),
            })
            offset += beat_dur
    return out


def split_long_broll_pages(page_data, max_beat_seconds=20.0, max_gap_seconds=8.0):
    """L-R1: split long B-roll pages into short beats, mirroring J-R4.

    J-R4 only split deterministically-native pages, so a 118s history
    page stayed one single timeline entry while its B-roll looped. Long
    B-roll pages get the same <= 3 sentences / <= 20s beats, so each beat
    resolves its own B-roll reel (more distinct material per beat, less
    looping) and can take its own layout in vary_beat_layouts below.
    Q-R5：主題頁（第一項）也切——開場 Hook 在 page_data 之外渲染，
    主題頁本身從 19.56s 才開始；不切它，30–60s 就是一張 49.4 秒的
    靜態總覽頁。M-R2：結尾頁同樣切分。
    Pages with manual_visual_assets are never split (hand-placed timing).
    Total duration, subtitle events and the global narration clock are
    untouched, exactly like split_long_native_pages.
    """
    from media.timeline import densify_reveal_timestamps as _densify
    from media.timeline import split_dialogue_into_beats as _split_beats
    import copy

    out = []
    for page_index, item in enumerate(page_data or []):
        page = item.get("page") or {}
        dur = float(item.get("dur") or 0)
        # Q-R5：主題頁（page_data[0]）也切——開場 3 秒 Hook 是片頭
        # （0–19.5s）在 page_data 之外渲染的品牌動畫＋鉤子卡，主題頁
        # 本身從 19.56s 才開始；舊註解說「主題頁永不切分」是把 Hook
        # 與主題頁混為一談。P 輪主題頁 49.4 秒單一 process_flow、
        # 30–60s 平均像素差僅 1.03，就是這條豁免的後果。
        if _is_deterministic_native_page(page):
            out.append(item)
            continue
        segments = page.get("_narration_segments") or []
        if page.get("manual_visual_assets") or dur <= max_beat_seconds or not segments:
            out.append(item)
            continue
        beats = _split_beats(segments, max_sentences=3, max_seconds=max_beat_seconds)
        if len(beats) <= 1:
            out.append(item)
            continue
        lines = page.get("lines") or []
        offset = 0.0
        for beat_index, beat in enumerate(beats):
            beat_dur = sum(duration for _text, duration in beat)
            chunk_page = copy.deepcopy(page)
            # O-R3：同 split_long_native_pages——母頁沒有 lines／body 時，
            # 碎片用自己這幕的口播句當 lines，否則是裸頁（N 輪 slide 51）。
            if not _page_has_paragraph_source(chunk_page):
                chunk_page["lines"] = [text for text, _duration in beat]
            chunk_page["_narration_segments"] = [
                {
                    "text": text,
                    "start": round(sum(d for _t, d in beat[:index]), 3),
                    "duration": round(duration, 3),
                }
                for index, (text, duration) in enumerate(beat)
            ]
            chunk_page["motion"] = _NATIVE_BEAT_MOTIONS[beat_index % len(_NATIVE_BEAT_MOTIONS)]
            chunk_reveal = distribute_reveal(len(lines), beat_dur, list(beat))
            chunk_reveal = _densify(chunk_reveal, beat_dur, max_gap_seconds)
            out.append({
                "page": chunk_page,
                "dur": round(beat_dur, 3),
                "audio": item.get("audio"),
                "reveal": chunk_reveal,
                "start": round(float(item.get("start") or 0) + offset, 3),
            })
            offset += beat_dur
    return out


# ── Q-R1：文字超高拆頁 ──────────────────────────────────────
def _split_segments_in_half(segments):
    """把一段口播 segments 切成字數最接近的兩半（不切句子中間）。

    segments 是 (text, duration) 或 {"text","duration"}。單一 segment
    佔整幕時，在句末標點處把它的文字切成兩句、秒數按字數分攤（總秒數
    不變）；只有單一句子本身無法再切時回傳 None（草稿層要拆句）。
    回傳 (first, second)，每半是 [(text, duration)]；無法切時回傳 None。
    """
    from media.timeline import _split_text_into_sentences as _split_sentences

    normalized = []
    for item in segments or []:
        if isinstance(item, dict):
            text, duration = item.get("text", ""), item.get("duration", 0)
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            text, duration = item[0], item[1]
        else:
            continue
        try:
            duration = float(duration)
        except (TypeError, ValueError):
            continue
        if duration <= 0 or not str(text or "").strip():
            continue
        normalized.append((str(text), duration))
    if not normalized:
        return None
    if len(normalized) >= 2:
        total_chars = sum(len(text) for text, _ in normalized)
        best_index, best_diff = None, None
        running = 0
        for index in range(1, len(normalized)):
            running += len(normalized[index - 1][0])
            diff = abs(running * 2 - total_chars)
            if best_diff is None or diff < best_diff:
                best_index, best_diff = index, diff
        if best_index is None:
            return None
        return normalized[:best_index], normalized[best_index:]
    text, duration = normalized[0]
    sentences = _split_sentences(text)
    if len(sentences) < 2:
        # 單一句子：退到子句邊界（。／；／，／、）找最接近一半的切點。
        parts = [part for part in re.split(r"(?<=[。；，、])", text) if part.strip()]
        if len(parts) < 2:
            return None
        sentences = parts
    total_chars = sum(len(sentence) for sentence in sentences)
    best_index, best_diff = None, None
    running = 0
    for index in range(1, len(sentences)):
        running += len(sentences[index - 1])
        diff = abs(running * 2 - total_chars)
        if best_diff is None or diff < best_diff:
            best_index, best_diff = index, diff
    first_text = "".join(sentences[:best_index])
    second_text = "".join(sentences[best_index:])
    first_dur = round(duration * len(first_text) / total_chars, 3) if total_chars else 0.0
    second_dur = round(duration - first_dur, 3)
    if first_dur <= 0 or second_dur <= 0:
        return None
    return [(first_text, first_dur)], [(second_text, second_dur)]


def _fit_failures_for_page(page, duration):
    """用渲染器自己的字寬模型檢查一頁的文字適配（Q-R1）。

    以 _scene_payload 建出渲染器將收到的 payload，再用
    slide_overlay_plan.slide_text_fit 算每個元素是否能在 42px 以上
    不截斷地放下。回傳失敗元素清單（空＝通過）。
    """
    from media.revideo_renderer import _scene_payload as _build_payload
    from media.slide_overlay_plan import slide_text_fit as _slide_fit

    try:
        payload = _build_payload(page, float(duration or 12.0), media_role="native")
        results = _slide_fit(payload) or []
    except Exception:  # noqa: BLE001 - 模型失敗不應炸掉切分，交給 preflight 判定
        return []
    failures = []
    for fit in results:
        if not isinstance(fit, dict):
            continue
        if not fit.get("fits") or int(fit.get("font_size") or 42) < 42 or fit.get("shortened_detail"):
            failures.append(fit)
    return failures


def split_overflowing_slides(page_data):
    """Q-R1：文字超高拆頁——內容放不下時拆頁，絕不以「…」截斷句子。

    在最終 beat 清單（vary_beat_layouts 之後、apply_pinned_video_schedule
    之前）上跑，所以看到的是渲染器真正會用的版型——包含 vary 換成
    evidence 的 beat（P 輪截斷就是這樣發生的：該頁以 comparison 適配
    通過，換成 evidence 後右卡在 42px 下溢出）。檢測用渲染器自己的字寬
    模型（_fit_failures_for_page），不是 OCR 未開的自報數字；拆完由
    第二道 preflight（O-R2）再驗一次，拆不掉的溢出仍在渲染前硬失敗。
    拆法（口播總秒數、字幕事件、全域時鐘都不變）：
    - evidence：supporting 來源清單（lines／highlights／source_sections，
      與 _scene_payload 同優先順序）對半拆，口播按字數對半拆；
    - quote：引言在句末標點處對半拆，兩半各成一頁（lines 各取一半的句）；
    - comparison：左右兩側項目各對半拆；
    - document：段落 lines 對半拆。
    有 manual_visual_assets 的 beat 不拆（手工排程時序）；帶 chart_spec
    的圖表頁也拆——拆的是文字卡（lines／supporting），圖表本身不動，
    chart_state 由後面的 normalize_chart_stages 按位置重編（兩半不會
    共用同一態）；拆後仍不適配時 raise（草稿層要改寫，不是渲染器能修的）。
    回傳新清單；輸入不變動。
    """
    from media.timeline import densify_reveal_timestamps as _densify
    import copy

    out = []
    for item in page_data or []:
        page = (item or {}).get("page") or {}
        dur = float(item.get("dur") or 0)
        failures = _fit_failures_for_page(page, dur)
        if not failures or page.get("manual_visual_assets"):
            out.append(item)
            continue
        payload_layout = None
        try:
            from media.revideo_renderer import _layout as _effective_layout

            payload_layout = str(_effective_layout(page)).strip().lower()
        except Exception:  # noqa: BLE001 - 版型讀不到就當作拆不掉
            payload_layout = ""
        segments = page.get("_narration_segments") or []
        if not segments:
            dialogue = page.get("dialogue") or []
            segments = []
            for group in dialogue:
                if isinstance(group, dict):
                    text = str(group.get("text") or "")
                elif isinstance(group, (list, tuple)) and len(group) >= 2:
                    text = str(group[1] or "")
                else:
                    text = str(group or "")
                if text.strip():
                    segments.append((text, 0.0))
            if segments:
                share = dur / len(segments) if dur > 0 else 0.0
                segments = [(text, round(share, 3)) for text, _ in segments]
        halves = _split_segments_in_half(segments)
        if halves is None:
            raise RuntimeError(
                "[Minimal Q-R1] 文字超高無法拆頁（單一句子過長，草稿層需拆句）："
                + json.dumps(
                    {"title": str(page.get("big") or ""), "layout": payload_layout,
                     "failures": failures}, ensure_ascii=False,
                )
            )
        first_segments, second_segments = halves
        # 內容欄位對半拆（與 _scene_payload 讀取的欄位一致）。
        first_page = copy.deepcopy(page)
        second_page = copy.deepcopy(page)
        if "evidence" in payload_layout or "news" in payload_layout:
            design_first = first_page.get("visual_elements") if isinstance(first_page.get("visual_elements"), dict) else {}
            design_second = second_page.get("visual_elements") if isinstance(second_page.get("visual_elements"), dict) else {}
            source_items = (
                design_first.get("supporting_points")
                or first_page.get("highlights") or first_page.get("lines")
                or first_page.get("source_sections") or []
            )
            if not isinstance(source_items, list) or len(source_items) < 2:
                raise RuntimeError(
                    "[Minimal Q-R1] evidence 頁無可拆的 supporting 項目："
                    + json.dumps(
                        {"title": str(page.get("big") or ""), "layout": payload_layout,
                         "failures": failures}, ensure_ascii=False,
                    )
                )
            cut = (len(source_items) + 1) // 2
            first_items, second_items = source_items[:cut], source_items[cut:]
            if design_first.get("supporting_points"):
                design_first["supporting_points"] = first_items
                design_second["supporting_points"] = second_items
            elif first_page.get("highlights"):
                first_page["highlights"] = first_items
                second_page["highlights"] = second_items
            elif first_page.get("lines"):
                first_page["lines"] = first_items
                second_page["lines"] = second_items
            else:
                first_page["source_sections"] = first_items
                second_page["source_sections"] = second_items
        elif "quote" in payload_layout:
            first_lines = [text for text, _ in first_segments]
            second_lines = [text for text, _ in second_segments]
            for chunk_page, chunk_lines in ((first_page, first_lines), (second_page, second_lines)):
                chunk_page["lines"] = list(chunk_lines)
                chunk_page["quote"] = "；".join(chunk_lines)
                chunk_page["body"] = "；".join(chunk_lines)
        elif "comparison" in payload_layout or "versus" in payload_layout:
            for key in ("left_points", "right_points"):
                items = list(page.get(key) or [])
                if len(items) < 2:
                    continue
                cut = (len(items) + 1) // 2
                first_page[key] = items[:cut]
                second_page[key] = items[cut:]
            lines = list(page.get("lines") or [])
            if len(lines) >= 2:
                cut = (len(lines) + 1) // 2
                first_page["lines"] = lines[:cut]
                second_page["lines"] = lines[cut:]
        elif "document" in payload_layout:
            lines = list(page.get("lines") or [])
            if len(lines) < 2:
                raise RuntimeError(
                    "[Minimal Q-R1] document 頁無可拆的段落："
                    + json.dumps(
                        {"title": str(page.get("big") or ""), "layout": payload_layout,
                         "failures": failures}, ensure_ascii=False,
                    )
                )
            cut = (len(lines) + 1) // 2
            first_page["lines"] = lines[:cut]
            second_page["lines"] = lines[cut:]
        else:
            raise RuntimeError(
                "[Minimal Q-R1] 版型無拆頁規則，文字超高無法處理："
                + json.dumps(
                    {"title": str(page.get("big") or ""), "layout": payload_layout,
                     "failures": failures}, ensure_ascii=False,
                )
            )
        offset = 0.0
        for chunk_page, chunk_segments in ((first_page, first_segments), (second_page, second_segments)):
            chunk_dur = round(sum(duration for _text, duration in chunk_segments), 3)
            chunk_page["_narration_segments"] = [
                {
                    "text": text,
                    "start": round(sum(d for _t, d in chunk_segments[:index]), 3),
                    "duration": round(duration, 3),
                }
                for index, (text, duration) in enumerate(chunk_segments)
            ]
            if not _page_has_paragraph_source(chunk_page):
                chunk_page["lines"] = [text for text, _duration in chunk_segments]
            chunk_page["motion"] = _NATIVE_BEAT_MOTIONS[len(out) % len(_NATIVE_BEAT_MOTIONS)]
            chunk_reveal = distribute_reveal(
                len(chunk_page.get("lines") or []), chunk_dur, list(chunk_segments)
            )
            chunk_reveal = _densify(chunk_reveal, chunk_dur, 8.0)
            # 拆完立刻再驗：仍不適配就再拆一輪（最多兩輪），還是不行就
            # 硬失敗——不要把截斷留給渲染。
            remaining = _fit_failures_for_page(chunk_page, chunk_dur)
            if remaining:
                raise RuntimeError(
                    "[Minimal Q-R1] 拆頁後仍文字超高（需草稿層改寫）："
                    + json.dumps(
                        {"title": str(page.get("big") or ""), "layout": payload_layout,
                         "failures": remaining}, ensure_ascii=False,
                    )
                )
            out.append({
                "page": chunk_page,
                "dur": chunk_dur,
                "audio": item.get("audio"),
                "reveal": chunk_reveal,
                "start": round(float(item.get("start") or 0) + offset, 3),
            })
            offset += chunk_dur
    return out


# ── L-R1：切分後最終 beat 清單的版型多樣化 ───────────────────
# J-R4 切分把同一投影片切成多個 beat 重新錨定，beat 數 7→31 但版型
# 種類沒變，adjacent_repeat_ratio 反被推高（K 輪 0.7667，門檻 0.60）。
# 在切分後、渲染前，把同一版型連續超過 2 個的 beat 換成另一種版型：
# 數據／圖表幕輪替 document／news（羊皮紙＋藍底逐段亮起，段落取自
# 本頁 lines，內容不丟失）；帶 range_chart 的對照幕（_layout 會強制
# 回 comparison，改版型標籤無效）改為全幅 B-roll beat（拿掉該 beat
# 的 range_chart，口播與字幕仍帶著區間數字）。document／news 仍是
# _DATA_SLIDE_LAYOUT_TOKENS 的數據幕，全幅、背後不放 B-roll，也過
# K-R3 幾何關卡。
_L_BEAT_LAYOUT_ALTERNATES = {
    "metrics": ("document", "news"),
    "data": ("document", "news"),
    "chart": ("document", "news"),
    "bar": ("document", "news"),
    "comparison": ("document", "news"),
    "timeline": ("document", "news"),
    "process": ("document", "news"),
    "process_flow": ("document", "news"),
    "evidence": ("document", "news"),
    "quote": ("document",),
}
_L_LAYOUT_DIVERSITY_THRESHOLD = 0.60
_L_MAX_CONSECUTIVE_LAYOUT = 2


def _page_has_paragraph_source(page):
    """document／news 版型需要段落內容：lines／highlights／body／
    summary／takeaway 任一非空才算有。結尾 quote 切出來的 beat 常常
    只有口播、沒有 lines——給它 document 會是一張空文件卡。"""
    page = page if isinstance(page, dict) else {}
    for key in ("lines", "highlights", "body", "summary", "takeaway"):
        value = page.get(key)
        if isinstance(value, str) and value.strip():
            return True
        if isinstance(value, (list, tuple)) and any(str(item).strip() for item in value):
            return True
    return False


def _page_has_evidence_source(page):
    """evidence／news 版型需要的內文來源（與 slide_layout_telemetry 的
    evidence 規則同一標準，以 _scene_payload 實際讀到的欄位為準）：
    design.supporting_points／excerpt／takeaway、highlights／lines／
    source_sections 任一非空，或 body／summary／takeaway 非空。
    注意 raw page 的 `supporting` 欄位不會進 payload，不算在內。"""
    page = page if isinstance(page, dict) else {}
    design = page.get("visual_elements") if isinstance(page.get("visual_elements"), dict) else {}
    points = design.get("supporting_points")
    if isinstance(points, (list, tuple)):
        for item in points:
            if isinstance(item, dict):
                if any(str(item.get(key) or "").strip() for key in ("detail", "value", "label")):
                    return True
            elif isinstance(item, str) and item.strip():
                return True
    for key in ("excerpt", "takeaway"):
        value = design.get(key)
        if isinstance(value, str) and value.strip():
            return True
    for key in ("highlights", "lines", "source_sections"):
        value = page.get(key)
        if isinstance(value, (list, tuple)) and any(str(item).strip() for item in value):
            return True
    for key in ("body", "summary", "takeaway"):
        value = page.get(key)
        if isinstance(value, str) and value.strip():
            return True
        if isinstance(value, (list, tuple)) and any(str(item).strip() for item in value):
            return True
    return False


def demote_empty_evidence_beats(page_data):
    """O-R1(b)：沒有內文的 evidence／news beat 自動降級為 quote 版型。

    在持有關卡之後、第二道 preflight 之前，對最終 beat 清單走一遍：
    有效版型是 evidence／news、但沒有任何 evidence 內文來源的 beat，
    用 _apply_beat_layout 改為 quote。quote 版型只需要標題＋口播——
    L 輪結尾就是 quote 頁且通過——而空 evidence 頁的 support 卡只剩
    「依來源資料交叉核對」備援標籤，成品難看；更重要的是它曾在渲染
    時因 evidence_requires_supporting_content 硬失敗、炸掉整個 build
    （N 輪 slide 51）。放在持有關卡之後，是因為版型標籤會進持有
    identity，降級前持有已經驗過，不能在關卡前改版型。
    Returns (page_data, report)；report 列出被降級的 beat。共用渲染器
    的 _DOWNGRADED_EMPTY_CONTENT 仍是最後一道防線，保護任何循其他
    路徑抵達渲染器的空 evidence 頁。
    """
    report = {"demoted": []}
    items = list(page_data or [])
    for index, item in enumerate(items):
        page = (item or {}).get("page") or {}
        layout = str(_render_layout(page)).strip().lower()
        if layout not in ("evidence", "news"):
            continue
        if _page_has_evidence_source(page):
            continue
        _apply_beat_layout(page, "quote")
        report["demoted"].append({
            "beat": index,
            "title": str(page.get("big") or ""),
            "from": layout,
            "to": "quote",
        })
    return items, report


def _alternate_beat_layout(page, layout, rotation):
    """Pick the alternate layout for one over-long layout run.

    Returns "evidence" for range_chart comparison beats (a full-frame
    B-roll beat — the comparison label cannot be changed while the chart
    is attached), otherwise rotates document/news for the beat's family.
    Returns None when no alternate exists for the layout.
    """
    page = page if isinstance(page, dict) else {}
    range_chart = page.get("range_chart") or {}
    if isinstance(range_chart, dict) and len(range_chart.get("zones") or []) >= 2:
        return "evidence"
    alternates = _L_BEAT_LAYOUT_ALTERNATES.get(str(layout or "").strip().lower())
    if not alternates:
        return None
    key = str(layout or "").strip().lower()
    choice = alternates[rotation.get(key, 0) % len(alternates)]
    rotation[key] = rotation.get(key, 0) + 1
    if choice in ("document", "news") and not _page_has_paragraph_source(page):
        # M-R2：結尾頁拆分後，quote beat 可能沒有 lines（只有口播）。
        # document／news 沒有段落可畫，改走全幅 B-roll（evidence）——
        # 標題＋口播疊層仍在，結尾也不會剩一張空文件卡。
        return "evidence"
    return choice


def _apply_beat_layout(page, layout):
    """Set a beat's layout in both places the render path reads.

    _layout() reads visual_direction.layout first, so that is the
    authoritative one; page["layout"] is kept in sync for direct readers.
    A B-roll beat ("evidence") drops the beat copy's range_chart so the
    forced-comparison rule cannot pull it back to comparison.
    """
    page = page if isinstance(page, dict) else {}
    direction = page.get("visual_direction")
    if not isinstance(direction, dict):
        direction = {}
        page["visual_direction"] = direction
    direction["layout"] = layout
    page["layout"] = layout
    if layout == "evidence":
        page.pop("range_chart", None)
    return page


def vary_beat_layouts(page_data):
    """L-R1: reassign layouts so no layout runs longer than 2 beats.

    Walks the final beat list (after split_long_native_pages and
    split_long_broll_pages) and swaps the layout of any beat that would
    be the 3rd+ consecutive beat of the same layout. Returns a new list;
    the input is not mutated. Short lists (< 5 beats) are returned
    untouched — the publish gate does not score them either.
    """
    import copy

    items = list(page_data or [])
    if len(items) < 5:
        return items
    rotation = {}
    layouts = [str(_render_layout(item.get("page") or {})).strip() for item in items]
    run_layout = None
    run_count = 0
    for index, item in enumerate(items):
        layout = layouts[index]
        if layout == run_layout:
            run_count += 1
        else:
            run_layout = layout
            run_count = 1
        if run_count <= _L_MAX_CONSECUTIVE_LAYOUT:
            continue
        new_layout = _alternate_beat_layout(item.get("page") or {}, layout, rotation)
        if new_layout is None:
            continue
        new_page = copy.deepcopy(item.get("page") or {})
        _apply_beat_layout(new_page, new_layout)
        new_item = dict(item)
        new_item["page"] = new_page
        items[index] = new_item
        layouts[index] = str(_render_layout(new_page)).strip()
        run_layout = layouts[index]
        run_count = 1
    return items


def beat_layout_diversity(page_data):
    """L-R1: layout diversity of a beat list, same algorithm/threshold
    as the publish gate (media/production_quality_audit.py:278).

    Returns layout counts, adjacent-repeat count/ratio, unique layout
    count and the longest same-layout run.
    """
    from collections import Counter

    layouts = [
        str(_render_layout(item.get("page") or {})).strip()
        for item in (page_data or [])
        if isinstance(item, dict)
    ]
    layouts = [name for name in layouts if name]
    adjacent = sum(
        1 for previous, current in zip(layouts, layouts[1:])
        if previous == current
    )
    ratio = (
        round(adjacent / max(1, len(layouts) - 1), 4)
        if len(layouts) > 1 else 0.0
    )
    max_run = 0
    run = 0
    previous = None
    for name in layouts:
        run = run + 1 if name == previous else 1
        previous = name
        max_run = max(max_run, run)
    return {
        "layouts": layouts,
        "layout_counts": dict(Counter(layouts)),
        "layout_scene_count": len(layouts),
        "unique_layout_count": len(set(layouts)),
        "adjacent_repeat_count": adjacent,
        "adjacent_repeat_ratio": ratio,
        "max_consecutive_layout": max_run,
    }


# ── N 輪：圖表逐態＋持有自動拆解 ──────────────────────────

def _beat_has_pinned_video(item):
    """True when a beat already carries a pinned-video asset."""
    page = (item or {}).get("page") or {}
    for asset in page.get("manual_visual_assets") or []:
        if isinstance(asset, dict) and str(asset.get("id") or "").startswith("pinned_video:"):
            return True
    return False


def _beat_has_conflicting_manual_assets(item):
    """True when a beat has manual assets that are not full_background.

    Attaching a pinned clip there would make _manual_asset_schedule
    report "同一幕多筆素材版型不同" and fail the whole film.
    """
    page = (item or {}).get("page") or {}
    for asset in page.get("manual_visual_assets") or []:
        if isinstance(asset, dict) and str(asset.get("position") or "right") != "full_background":
            return True
    return False


def normalize_chart_stages(page_data):
    """N-R1: renumber chart states among each scene's *visible* chart beats.

    split_long_native_pages assigns stages by beat index within the scene,
    but a pinned-video beat consumes a stage number while showing no chart
    at all — without renumbering, the remaining chart beats would share
    the last stage and hold again. Call after apply_pinned_video_schedule
    and before the hold gate: walk each scene (consecutive beats with the
    same big title + chart kind) and give its visible chart beats stages
    0, 1, 2, ... in order, capped at the kind's last group. A scene with
    more visible chart beats than groups still shares the final stage;
    N-R2's auto-break handles that residue, and the hold gate still
    raises if it cannot be broken. Mutates page_data in place (the render
    loop resolves chart PNGs from chart_state afterwards, so a changed
    stage always renders the matching PNG). Returns a report dict.
    """
    from media.native_charts import (
        chart_effective_stages,
        chart_stage_count,
        normalize_chart_spec,
    )

    report = {"renumbered": [], "shared_final_stage": []}
    items = list(page_data or [])
    index = 0
    while index < len(items):
        page = (items[index] or {}).get("page") or {}
        spec = normalize_chart_spec(page.get("chart_spec"))
        if spec is None:
            index += 1
            continue
        big = str(page.get("big") or "")
        kind = spec["kind"]
        group = []
        cursor = index
        while cursor < len(items):
            other = (items[cursor] or {}).get("page") or {}
            if str(other.get("big") or "") != big:
                break
            other_spec = normalize_chart_spec(other.get("chart_spec"))
            if other_spec is not None and other_spec["kind"] != kind:
                break
            # 同一大標但沒有 chart_spec 的 beat（釘選影片幕）是本場景
            # 的一部分：它不顯示圖表、不佔態編號，也不切斷場景——
            # 舊寫法把它當成場景邊界，態編號會在每段碎片重算回 0，
            # 兩段碎片的首幕又共用同一態。
            if other_spec is not None:
                group.append(cursor)
            cursor += 1
        visible = [i for i in group if not _beat_has_pinned_video(items[i])]
        groups = chart_stage_count(kind)
        # N-R1：空組跳過——相鄰可見圖表 beat 的態必不相同，否則
        # identity 雖不同、畫面卻相同，關卡會被騙過。
        effective = chart_effective_stages(spec) or list(range(groups))
        for position, beat_index in enumerate(visible):
            beat_page = items[beat_index]["page"]
            state = {
                "stage": effective[min(position, len(effective) - 1)],
                "stages": groups,
            }
            if (beat_page.get("chart_state") or {}) != state:
                beat_page["chart_state"] = state
                beat_page.pop("chart", None)
                beat_page.pop("chart_path", None)
                report["renumbered"].append({
                    "beat": beat_index, "big": big, "kind": kind,
                    "stage": state["stage"],
                })
        if len(visible) > len(effective):
            report["shared_final_stage"].append({
                "big": big, "kind": kind,
                "visible_beats": len(visible), "groups": groups,
                "effective_stages": len(effective),
            })
        index = cursor
    return report


def _unused_pinned_clip_id(page_data, exclude_ids=()):
    """First pinned clip (manifest order) not used anywhere in the film
    and not in ``exclude_ids`` (e.g. clips on neighbouring beats).

    Reuse of a clip elsewhere in the film is allowed (M 輪同一支最多出現
    3 次）；只避開相鄰兩幕用同一支，否則相鄰同片又算成連續持有。
    """
    from media.pinned_video_library import PINNED_VIDEO_CLIPS

    used = set()
    for item in page_data or []:
        page = (item or {}).get("page") or {}
        for asset in page.get("manual_visual_assets") or []:
            if isinstance(asset, dict) and str(asset.get("id") or "").startswith("pinned_video:"):
                used.add(str(asset["id"]).split(":", 1)[1])
    excluded = set(exclude_ids or ())
    for clip_id in PINNED_VIDEO_CLIPS:
        if clip_id not in used and clip_id not in excluded:
            return clip_id
    for clip_id in PINNED_VIDEO_CLIPS:
        if clip_id not in excluded:
            return clip_id
    return None


def _attach_pinned_clip(item, clip_id):
    """Attach one pinned clip to a beat as a full-frame video asset.

    Same asset shape as apply_pinned_video_schedule (full_background,
    cover, from the beat start, capped at the clip's 8s length). The
    beat becomes a pinned-video beat, so its previous visual stops
    holding. Only call on beats without conflicting manual assets.
    """
    from media.pinned_video_library import PINNED_VIDEO_CLIPS

    clip = PINNED_VIDEO_CLIPS.get(clip_id)
    if not clip:
        return False
    page = item.get("page") or {}
    duration = min(float(clip["duration_seconds"]), float(item.get("dur") or 0))
    page["manual_visual_assets"] = [{
        "id": "pinned_video:" + clip_id,
        "path": clip["file"],
        "position": "full_background",
        "fit": "cover",
        "motion": "evidence",
        "start_seconds": 0,
        "duration_seconds": round(duration, 3),
    }]
    return True


def _neighbour_clip_ids(page_data, beat_index):
    """Pinned clip ids on the beats immediately before/after ``beat_index``."""
    ids = set()
    for neighbour in (beat_index - 1, beat_index + 1):
        if 0 <= neighbour < len(page_data or []):
            page = (page_data[neighbour] or {}).get("page") or {}
            for asset in page.get("manual_visual_assets") or []:
                if isinstance(asset, dict) and str(asset.get("id") or "").startswith("pinned_video:"):
                    ids.add(str(asset["id"]).split(":", 1)[1])
    return ids


def auto_break_long_holds(page_data):
    """N-R2: break over-limit holds automatically before the hold gate raises.

    For each run longer than MAX_SINGLE_VISUAL_HOLD_SECONDS (30s), in order:
    - layout run: flip the first beat's layout to its alternate
      (_alternate_beat_layout); when no alternate exists (e.g. timeline
      steps), attach an unused pinned clip to the first beat instead.
    - chart run (beats sharing one stage): attach an unused pinned clip
      to the first beat — the beat becomes a full-frame video beat and
      its chart state stops holding.
    - pinned-video run (the same clip twice in a row): replace the first
      beat's clip with an unused one.
    - a run containing a single beat over 30s is unfixable here (no
      visual swap shortens one beat); it is reported and left for the
      hold gate to raise on.
    Holds are recomputed after each pass, up to 3 passes. Returns
    (page_data, report). Beats that cannot be broken are left alone and
    the hold gate still raises on them — the gate is never weakened, and
    a single long sentence that no clip can split still fails loudly.
    """
    from media.pinned_video_library import (
        MAX_SINGLE_VISUAL_HOLD_SECONDS,
        max_single_visual_hold,
    )

    items = list(page_data or [])
    report = {"interventions": [], "unfixable": [], "passes": 0}
    if len(items) < 2:
        return items, report
    import copy

    rotation = {}
    for _pass in range(3):
        report["passes"] += 1
        hold = max_single_visual_hold(items)
        over = [run for run in hold.get("runs") or []
                if float(run.get("hold_seconds") or 0) > MAX_SINGLE_VISUAL_HOLD_SECONDS]
        if not over:
            break
        changed = False
        for run in over:
            start = int(run.get("start_beat") or 0)
            identity = run.get("identity") or ["", ""]
            visual = str(identity[0] or "")
            # 單一 beat 本身就超過 30 秒（或 run 內任一 beat 如此）：換視覺、
            # 換版型都無法縮短持有（同一個 beat、同一個 identity，秒數
            # 不變），白白換 clip 只是徒勞。唯一解是拆句／拆 beat——那是
            # 草稿層的修正，這裡直接列為無法修復，留給持有關卡擋下。
            run_beats = int(run.get("beats") or 0)
            run_durations = [
                float((items[index] or {}).get("dur") or 0)
                for index in range(start, min(len(items), start + run_beats))
            ]
            if run_beats <= 1 or (run_durations and max(run_durations) > MAX_SINGLE_VISUAL_HOLD_SECONDS):
                report["unfixable"].append({
                    "start_beat": start, "identity": identity,
                    "hold_seconds": run.get("hold_seconds"),
                    "reason": "run 內有單一 beat 本身超過 30 秒，換視覺無法縮短持有；需拆句或拆 beat",
                })
                continue
            target = start
            item = items[target]
            if _beat_has_conflicting_manual_assets(item):
                report["unfixable"].append({
                    "start_beat": start, "identity": identity,
                    "hold_seconds": run.get("hold_seconds"),
                    "reason": "已有不同位置人工素材，無法介入",
                })
                continue
            if visual.startswith("pinned_video:"):
                # Same clip twice in a row: swap the first beat's clip.
                clip_id = _unused_pinned_clip_id(
                    items, exclude_ids=_neighbour_clip_ids(items, target))
                if clip_id is None:
                    report["unfixable"].append({
                        "start_beat": start, "identity": identity,
                        "hold_seconds": run.get("hold_seconds"),
                        "reason": "無可用釘選影片可替換",
                    })
                    continue
                items[target] = copy.deepcopy(item)
                if not _attach_pinned_clip(items[target], clip_id):
                    report["unfixable"].append({
                        "start_beat": start, "identity": identity,
                        "hold_seconds": run.get("hold_seconds"),
                        "reason": "無可用釘選影片可替換",
                    })
                    continue
                report["interventions"].append({
                    "start_beat": start, "identity": identity,
                    "hold_seconds": run.get("hold_seconds"),
                    "action": "replace_pinned_clip", "clip": clip_id,
                })
                changed = True
            elif visual.startswith("chart:"):
                clip_id = _unused_pinned_clip_id(
                    items, exclude_ids=_neighbour_clip_ids(items, target))
                if clip_id is None:
                    report["unfixable"].append({
                        "start_beat": start, "identity": identity,
                        "hold_seconds": run.get("hold_seconds"),
                        "reason": "無可用釘選影片可介入",
                    })
                    continue
                items[target] = copy.deepcopy(item)
                if not _attach_pinned_clip(items[target], clip_id):
                    report["unfixable"].append({
                        "start_beat": start, "identity": identity,
                        "hold_seconds": run.get("hold_seconds"),
                        "reason": "無可用釘選影片可介入",
                    })
                    continue
                report["interventions"].append({
                    "start_beat": start, "identity": identity,
                    "hold_seconds": run.get("hold_seconds"),
                    "action": "attach_pinned_clip", "clip": clip_id,
                })
                changed = True
            else:
                # Layout run: flip the layout first; no alternate → pin a clip.
                # 翻到的新版型不能和前一幕相同，否則只是把持有換成另一種
                # 相鄰重複；候選都撞時改插釘選影片。
                page = item.get("page") or {}
                layout = str(_render_layout(page)).strip()
                previous_layout = ""
                if target > 0:
                    previous_layout = str(
                        _render_layout((items[target - 1] or {}).get("page") or {})
                    ).strip()
                new_layout = None
                for _attempt in range(3):
                    candidate = _alternate_beat_layout(page, layout, rotation)
                    if candidate is None:
                        break
                    if candidate != previous_layout:
                        new_layout = candidate
                        break
                if new_layout is not None:
                    new_page = copy.deepcopy(page)
                    _apply_beat_layout(new_page, new_layout)
                    items[target] = dict(item)
                    items[target]["page"] = new_page
                    report["interventions"].append({
                        "start_beat": start, "identity": identity,
                        "hold_seconds": run.get("hold_seconds"),
                        "action": "flip_layout",
                        "from": layout, "to": new_layout,
                    })
                    changed = True
                else:
                    clip_id = _unused_pinned_clip_id(
                        items, exclude_ids=_neighbour_clip_ids(items, target))
                    if clip_id is None:
                        report["unfixable"].append({
                            "start_beat": start, "identity": identity,
                            "hold_seconds": run.get("hold_seconds"),
                            "reason": "無版型可換、亦無可用釘選影片",
                        })
                        continue
                    items[target] = copy.deepcopy(item)
                    if not _attach_pinned_clip(items[target], clip_id):
                        report["unfixable"].append({
                            "start_beat": start, "identity": identity,
                            "hold_seconds": run.get("hold_seconds"),
                            "reason": "無版型可換、亦無可用釘選影片",
                        })
                        continue
                    report["interventions"].append({
                        "start_beat": start, "identity": identity,
                        "hold_seconds": run.get("hold_seconds"),
                        "action": "attach_pinned_clip", "clip": clip_id,
                    })
                    changed = True
        if not changed:
            break
    report["final_hold"] = max_single_visual_hold(items)
    report["final_diversity"] = beat_layout_diversity(items)
    return items, report


# N-R2：TTS 前的持有預檢——不要等 TTS 跑完（約 3–4 分鐘）才在持有
# 關卡擋下。L 輪真實 TTS 速率 4.9–6.4 字／秒（公式幕 494 字／86.2 秒
# ≈ 5.7）；單句超過 200 字在任何實測速率下都超過 30 秒，連逐態
# 也救不了（一個 beat 就是一句話），這種草稿句必須在 TTS 前就擋下
# 重寫。圖表幕的估計持有只警告（TTS 後 auto-break 會處理），不擋。
_TTS_CHARS_PER_SECOND = 5.0
_PRE_TTS_MAX_SENTENCE_CHARS = 200


def _strip_emotion_tags(text):
    """Remove [serious]/[laugh] style emotion tags before char counting."""
    import re

    return re.sub(r"\[[^\]]*\]", "", str(text or ""))


def preflight_hold_estimate(pages):
    """N-R2: estimate holds from the draft before any TTS runs.

    Raises RuntimeError when a single dialogue turn exceeds
    ``_PRE_TTS_MAX_SENTENCE_CHARS`` characters (over 30s at every
    measured TTS rate, so no per-beat state or clip can save it).
    Otherwise returns a report of estimated per-scene beat counts and
    chart-scene holds (warnings only — the post-TTS auto-break owns
    those). ``pages`` are build_pages() output; durations are estimated
    at ``_TTS_CHARS_PER_SECOND`` chars/s, calibrated on the L round.
    """
    from media.native_charts import chart_stage_count

    report = {"scenes": [], "warnings": []}
    for page in pages or []:
        if not isinstance(page, dict):
            continue
        turns = []
        for group in page.get("dialogue") or []:
            if isinstance(group, dict):
                text = str(group.get("text") or "")
            elif isinstance(group, (list, tuple)) and len(group) >= 2:
                text = str(group[1] or "")
            else:
                text = str(group or "")
            text = _strip_emotion_tags(text).strip()
            if text:
                turns.append(text)
        durations = [len(text) / _TTS_CHARS_PER_SECOND for text in turns]
        for text, duration in zip(turns, durations):
            if len(text) > _PRE_TTS_MAX_SENTENCE_CHARS:
                raise RuntimeError(
                    "[Minimal] TTS 前持有預檢未通過（單句口播超過 "
                    f"{_PRE_TTS_MAX_SENTENCE_CHARS} 字，估計 {duration:.1f} 秒，"
                    "在任何實測 TTS 速率下都超過 30 秒持有上限；請先把該句"
                    "拆成兩句再渲染）："
                    + json.dumps({
                        "big": str(page.get("big") or ""),
                        "chars": len(text),
                        "text": text[:60],
                    }, ensure_ascii=False)
                )
        # Estimated beat count under the same split rules (<=3 turns,
        # <=20s per beat); warn when a chart scene would need more
        # distinct states than its renderer has groups.
        beats = 0
        current_turns = 0
        current_seconds = 0.0
        for duration in durations:
            if (
                current_turns >= 3
                or (current_turns and current_seconds + duration > 20.0)
            ):
                beats += 1
                current_turns = 0
                current_seconds = 0.0
            current_turns += 1
            current_seconds += duration
        if current_turns:
            beats += 1
        spec = page.get("chart_spec") or {}
        kind = str(spec.get("kind") or "") if isinstance(spec, dict) else ""
        scene = {
            "big": str(page.get("big") or ""),
            "kind": kind or None,
            "estimated_beats": beats,
            "estimated_seconds": round(sum(durations), 1),
        }
        if kind:
            groups = chart_stage_count(kind)
            scene["stage_groups"] = groups
            if beats > groups:
                report["warnings"].append(
                    f"圖表幕「{scene['big']}」估計 {beats} 幕、多於逐態組數 "
                    f"{groups}：最後幾幕會共用同一態，TTS 後由自動拆解介入"
                )
        report["scenes"].append(scene)
    return report


# ── Mini Story ASS 字幕（保留舊入口相容介面） ────────────
def _fmt_ass(seconds):
    return _fmt_story_ass_impl(seconds)


def _clean_subtitle_text(text):
    return _clean_story_subtitle_impl(text, presentation)


def _split_ass_subtitle(text, max_width, font_size=54):
    return _split_story_subtitle_impl(
        text, max_width, media_engine, font_size=font_size
    )


def build_ass(events, out_path, **options):
    return _build_story_ass_impl(
        events,
        out_path,
        main_width=options.pop('main_width', MAIN_W),
        main_height=options.pop('main_height', MAIN_H),
        media_engine=media_engine,
        presentation=presentation,
        **options,
    )


# ── 把開場＋各頁整理成統一頁面列表 ────────────────────────
def _split_summary_lines(summary):
    return _split_story_summary_lines_impl(summary, presentation.sanitize_text)


def _resolve_story_broll_query(page):
    return _resolve_story_broll_query_impl(page, presentation.assign_broll_query)


def _page_source_text(page):
    """一幕的中文原文（大標＋投影片行＋口播），供 B-roll 評分查表用。

    編輯器的建議詞是從段落中文查表產生的；把同一段中文傳給評分器，
    程式端才能用同一套詞彙接受素材，而不是只拿整句英文查詢比對。
    """
    page = page or {}
    parts = [str(page.get("big") or "")]
    parts.extend(str(value) for value in (page.get("lines") or []))
    parts.extend(
        str(group[1])
        for group in (page.get("dialogue") or [])
        if len(group) > 1
    )
    return " ".join(part for part in parts if part).strip()


def _mini_story_hook_title(pages, topic_title):
    """Hook 卡標題取第一幕「內容」大標，而不是主題頁標題。

    pages[0] 是主題頁（大標＝主題句），第一幕內容在 pages[1] 之後；
    MVRV：主題頁是「MVRV 估值溫度計：市值除以實現市值，到底在量什麼？」，
    第一幕內容是「先分清楚：MVRV 是溫度計，不是水晶球」。找不到內容頁
    時退回主題句。
    """
    topic_title = str(topic_title or "").strip()
    for page in pages or []:
        big = str((page or {}).get("big") or "").strip()
        if big and big != topic_title:
            return big
    return topic_title or "本集核心議題"


def build_pages(story):
    """Compatibility entry point; page transformation lives in scripts.story_pages."""
    return _build_story_pages_impl(
        story,
        sanitize_text=presentation.sanitize_text,
        assign_story_layouts=assign_story_layouts,
    )

def _max_story_narration_seconds():
    """Return the configurable hard safety ceiling for measured Mini Story TTS."""
    minutes = mini_story_rules()["max_narration_minutes"]
    return minutes * 60.0 if minutes is not None else None


def _story_visual_timeline_origin(page_data):
    """Use the same absolute clock as TTS, including the intro before narration."""
    if not page_data:
        return 0.0
    return round(float(page_data[0].get("start", 0.0)), 3)

def _story_spoken_char_count(story):
    """Count narration only; slide copy and metadata do not affect TTS duration."""
    groups = list(story.get("opening") or [])
    groups.extend(
        item for slide in (story.get("slides") or [])
        for item in (slide.get("dialogue") or [])
    )
    groups.extend(story.get("closing") or [])
    total = 0
    for item in groups:
        if isinstance(item, dict):
            total += len(str(item.get("text") or "").strip())
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            total += len(str(item[1] or "").strip())
    return total


def _max_story_pre_tts_chars():
    """Configurable pre-TTS character ceiling; measured TTS duration remains authoritative."""
    return mini_story_rules()["pre_tts_max_chars"]


def _ensure_nonempty_file(path, label):
    return _ensure_nonempty_file_impl(path, label, context="Minimal")


# ── 主片合成 ─────────────────────────────────────────────
def _mux_story_avatars(video_path, audio_path, output_path, subtitle_path, speaker_intervals, speech_start, speech_end, reaction_intervals=None):
    """Minimal Story 使用共用主片主持人合成器，僅提供自己的字幕與時間軸。"""
    try:
        return _mux_speaker_avatars(
            video_path, audio_path, output_path,
            speaker_intervals, speech_start, speech_end,
            create_speaker_avatars=media_engine.create_speaker_avatars,
            video_fps=FPS,
            video_crf=media_engine.VIDEO_CRF,
            subtitle_path=subtitle_path,
            reaction_intervals=reaction_intervals,
            audio_bitrate="192k",
            movflags="+faststart",
            capture_output=True,
        )
    except subprocess.CalledProcessError as error:
        print("[Minimal] VTuber 雙人動畫合成失敗：")
        print((error.stderr or "")[-3000:])
        raise


def _node_error_tail():
    """H1：最近一次 Revideo node 渲染失敗的 stderr 尾段（見 revideo_renderer.LAST_NODE_ERROR_TAIL）。"""
    try:
        from media import revideo_renderer
        return str(revideo_renderer.LAST_NODE_ERROR_TAIL or "")
    except Exception:
        return ""


def _write_story_scene_preflight(report, path="story_scene_preflight.json"):
    """Persist scene-by-scene QA evidence immediately so failed runs remain diagnosable."""
    report["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    report["completed_scenes"] = len(report.get("scenes") or [])
    report["fallback_scene_count"] = sum(
        1 for item in report.get("scenes") or []
        if item.get("decision") == "recovered_with_native_fallback"
    )
    report["failed_scene_count"] = sum(
        1 for item in report.get("scenes") or []
        if item.get("status") == "failed"
    )
    report["warning_scene_count"] = sum(
        1 for item in report.get("scenes") or []
        if item.get("status") == "warning"
    )
    warning_counts = {}
    for scene in report.get("scenes") or []:
        for code in scene.get("warning_codes") or []:
            warning_counts[code] = warning_counts.get(code, 0) + 1
    report["warning_code_counts"] = dict(sorted(warning_counts.items()))
    report["scene_pass_rate"] = round(
        sum(1 for item in report.get("scenes") or [] if item.get("status") == "passed")
        / max(1, len(report.get("scenes") or [])), 4
    )
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temporary, path)


def _intercept_vetoed_manifest_assets(path):
    """渲染後攔截 manifest 裡已被 domain 否決清單命中的素材（J-R1）。

    選片時的否決（_editor_keyword_decision／media_asset_library／preflight）
    是第一道關；這裡是最後一道關：掃描 story_broll_manifest.json 的
    source_assets（每項自帶 title／tags／search_query），命中否決詞的
    素材從 source_assets 剔除、記入 rejected_assets（含 rejected_reason），
    並印出警告，不得靜默跳過。回傳剔除筆數。
    """
    from media.broll_query import reject_vetoed_manifest_assets

    if not os.path.isfile(path):
        return 0
    with open(path, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    kept, rejected = reject_vetoed_manifest_assets(manifest)
    if not rejected:
        return 0
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(kept, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(
        "[Minimal Manifest Veto] manifest 攔截已否決素材 "
        + json.dumps(rejected, ensure_ascii=False)
    )
    return len(rejected)


def _story_frame_warning_codes(frame_qa, *, has_broll, broll_window_seconds):
    """Keep motion warnings scoped to the interval where B-roll is actually displayed."""
    codes = []
    expected_static_tail = []
    for warning in (frame_qa or {}).get("warnings") or []:
        if not isinstance(warning, dict):
            continue
        code = str(warning.get("code") or "unknown")
        if code in {"sampling_resolution_limited", "no_frames_sampled"}:
            continue
        if code == "long_still_run_suspected" and has_broll:
            try:
                start = float(warning.get("start_seconds")) if warning.get("start_seconds") is not None else None
                end = float(warning.get("end_seconds")) if warning.get("end_seconds") is not None else None
            except (TypeError, ValueError):
                start = end = None
            # Full-bleed B-roll is intentionally a short opening insert followed
            # by the authored information slide. Only the still-run overlap with
            # the B-roll window is relevant; the static slide tail is expected.
            if start is not None and end is not None:
                overlap_seconds = max(
                    0.0,
                    min(end, float(broll_window_seconds)) - max(start, 0.0),
                )
                try:
                    still_threshold = max(
                        12.0, float(warning.get("threshold_seconds") or 0) * 2.0
                    )
                except (TypeError, ValueError):
                    still_threshold = 12.0
                if overlap_seconds < still_threshold:
                    expected_static_tail.append({
                        "code": code,
                        "start_seconds": start,
                        "end_seconds": end,
                        "overlap_seconds": round(overlap_seconds, 3),
                        "required_still_seconds": round(still_threshold, 3),
                        "reason": "below_still_threshold_within_broll_window",
                    })
                    continue
        codes.append(code)
    return list(dict.fromkeys(codes)), expected_static_tail


def _reel_asset_candidates(reel_assets, fallback_query, actual_duration, composition):
    """I1：把一幕的 reel 展開成逐素材的 preflight 候選。

    每個素材用「它入選時用的 query」（manifest 的 search_query）評分，
    取樣窗口是它在 reel 裡的第一次出現區間 [offset, offset+segment)，
    不再用整句複合 query 只評 reel 首段 4.2 秒。沒有 offset 的素材
    （照片補尾）依序排在已知區段之後；超出成片長度的素材跳過。
    回傳 audit_rendered_scene_relevance 吃得下的 timeline items，
    空 list 代表沒有可用逐素材資料（呼叫端退回整幕單一 query 舊行為）。
    """
    items = []
    cursor = 0.0
    for index, asset in enumerate(reel_assets or []):
        if not isinstance(asset, dict):
            continue
        query = str(asset.get("search_query") or fallback_query or "").strip()
        if not query:
            continue
        try:
            segment = float(asset.get("segment_seconds") or 0.0)
        except (TypeError, ValueError):
            segment = 0.0
        if segment <= 0:
            continue
        try:
            offset = float(asset.get("segment_offset_seconds"))
        except (TypeError, ValueError):
            offset = None
        start = offset if offset is not None and offset >= 0 else cursor
        end = min(float(actual_duration), start + segment)
        if start >= float(actual_duration) or end <= start:
            continue
        items.append({
            "segment": index + 1,
            "source": "pixabay",
            "query": query,
            "start_seconds": round(start, 3),
            "end_seconds": round(end, 3),
            "pixabay_seconds": round(end - start, 3),
            "composition": composition,
        })
        cursor = max(cursor, end)
    return items


def _audit_story_scene_preflight(video_path, duration, query, composition, *, has_broll, reel_assets=None):
    """Fast per-slide gate: validate the encoded segment, detect black frames, and score B-roll."""
    from media.ffmpeg_utils import verify_media_output
    from media.visual_qa import analyze_rendered_video, audit_rendered_scene_relevance

    actual_duration = verify_media_output(
        video_path, expected_duration=duration, tolerance=1.25, require_audio=False
    )
    frame_qa = analyze_rendered_video(
        video_path, actual_duration, pipeline="story", label="short",
        sample_interval_seconds=1.0, max_samples=96,
    )
    # Only confirmed decoded black frames are a visual hard failure.
    # An unavailable diagnostic sample is not evidence that the rendered scene is broken.
    hard_frame_warnings = [
        item for item in (frame_qa.get("warnings") or [])
        if item.get("code") == "dark_frames_detected"
    ]
    broll_window_seconds = (
        float(actual_duration)
        if str(composition or "").lower() == "side_panel"
        else min(float(actual_duration), 4.2, max(1.8, float(duration) * 0.32))
    ) if has_broll else 0.0
    frame_warning_codes, expected_static_tail_warnings = _story_frame_warning_codes(
        frame_qa, has_broll=has_broll,
        broll_window_seconds=broll_window_seconds,
    )
    relevance = {
        "status": "not_applicable", "attempted": 0, "accepted": 0,
        "rejected": 0, "unavailable": 0, "scenes": [],
    }
    if has_broll and query:
        # I1：逐素材評分——每個素材用自己入選時的 query、在自己第一次出現
        # 的窗口取樣；只剔除不及格的素材，不因一支片不合就否決整幕。
        # 沒有逐素材資料（快取幕、舊 manifest）時退回整幕單一 query。
        candidates = _reel_asset_candidates(
            reel_assets, query, actual_duration, composition)
        if not candidates:
            candidates = [{
                "segment": 1,
                "source": "pixabay",
                "query": query,
                "start_seconds": 0.0,
                "end_seconds": float(actual_duration),
                "pixabay_seconds": broll_window_seconds,
                "composition": composition,
            }]
        relevance = audit_rendered_scene_relevance(
            video_path, candidates, max_scenes=max(1, len(candidates)),
        )
    return {
        "status": "failed" if hard_frame_warnings else (
            "warning" if (
                frame_warning_codes
                or relevance.get("status") in {"warning", "rejected"}
            ) else "passed"
        ),
        "duration_seconds": round(actual_duration, 3),
        "frame_qa": frame_qa,
        "frame_warning_codes": frame_warning_codes,
        "expected_static_tail_warnings": expected_static_tail_warnings,
        "broll_display_window_seconds": round(broll_window_seconds, 3),
        "diagnostic_state": (
            "unverified" if frame_qa.get("status") in {"skipped", "unverified"}
            or int(frame_qa.get("sample_count") or 0) == 0
            or relevance.get("status") in {"unavailable", "partial", "skipped"}
            else "verified"
        ),
        "hard_frame_warnings": hard_frame_warnings,
        "scene_relevance": relevance,
        "relevance_status": relevance.get("status"),
    }



def _story_scene_warning_codes(preflight):
    """Return confirmed visual-quality defects; keep diagnostic gaps separate."""
    codes = list(preflight.get("frame_warning_codes") or [])
    relevance = preflight.get("scene_relevance") or {}
    if relevance.get("status") == "rejected" or int(relevance.get("rejected") or 0) > 0:
        codes.append("broll_relevance_rejected")
    return list(dict.fromkeys(str(code) for code in codes if code))


def _story_scene_native_fallback_reasons(preflight, *, has_broll):
    """Return recoverable B-roll QA failures that should use the native animated slide.

    Only hard faults trigger a remake: confirmed black/undecodable frames
    or a sustained visual stall. A CLIP relevance rejection stays a
    warning (see _story_scene_warning_codes): the clip was already
    accepted by the editor keyword rule at selection time, with CLIP only
    vetoing the wholly unrelated, so a low rendered-frame CLIP mean must
    not discard the downloaded footage and rebuild the whole scene.
    """
    if not has_broll:
        return []

    reasons = []
    hard_codes = {
        str(item.get("code") or "")
        for item in (preflight.get("hard_frame_warnings") or [])
        if isinstance(item, dict)
    }
    if hard_codes.intersection({"dark_frames_detected", "no_frames_sampled"}):
        reasons.append("black_or_undecodable_frames")

    relevance = preflight.get("scene_relevance") or {}
    # I1：逐素材評分後，只有「全部素材都不及格」才整幕重製。部分素材
    # 通過時保留該幕（被拒的素材記在 preflight_rejected_assets，不再
    # 進未來 reel）；舊的 rejected > 0 即重製曾讓 H 輪 6/9 幕因一支片
    # 不合就整幕作廢（run 48927549648 R1）。status == "rejected" 的
    # 舊型紀錄（accepted 缺失＝0）仍觸發重製，診斷不可用不觸發。
    rejected = int(relevance.get("rejected") or 0)
    accepted = int(relevance.get("accepted") or 0)
    if (relevance.get("status") == "rejected" and accepted == 0) or (
        rejected > 0 and accepted == 0
    ):
        reasons.append("broll_relevance_rejected")

    frame_warnings = (
        (preflight.get("frame_qa") or {}).get("warnings") or []
    )
    active_frame_warning_codes = preflight.get("frame_warning_codes")
    if active_frame_warning_codes is None:
        active_frame_warning_codes = [
            str(item.get("code") or "") for item in frame_warnings
            if isinstance(item, dict)
        ]
    for warning in frame_warnings:
        if not isinstance(warning, dict):
            continue
        if (
            warning.get("code") != "long_still_run_suspected"
            or "long_still_run_suspected" not in active_frame_warning_codes
        ):
            continue
        try:
            still_seconds = float(warning.get("duration_seconds") or 0)
            threshold_seconds = float(warning.get("threshold_seconds") or 0)
        except (TypeError, ValueError):
            continue
        # A long, nearly unchanged shot is unsuitable as the only visual for
        # a narrated scene. Ignore short/static transitions and sampling limits.
        if still_seconds >= max(12.0, threshold_seconds * 2.0):
            reasons.append("sustained_visual_stall")
            break

    # A rendered-frame CLIP rejection is advisory only: the scene keeps
    # its editor-accepted footage and the warning code is recorded by
    # _story_scene_warning_codes. Remaking the scene natively would drop
    # the downloaded assets from the ledger.
    if preflight.get("status") == "failed" and not reasons:
        reasons.append("broll_scene_preflight_failed")
    return reasons

def _synthesize_story_dialogue_with_checkpoint(production_core, dialogue_groups, checkpoint):
    """Persist utterance cache files before later audio assembly or scene rendering."""
    try:
        grouped_synth = production_core.synthesize_grouped_segments(
            dialogue_groups,
            lambda item: media_engine.synth_audio_segment(
                item, "story_line", voice_profile=CHANNEL_TTS_PROFILE
            ),
            max_workers=5,
            context="Mini Story",
        )
    except Exception:
        try:
            checkpoint.flush(force=True)
        except Exception as checkpoint_error:
            print(
                "::warning::[Mini Story Checkpoint] TTS 失敗後保存快取也發生錯誤："
                f"{type(checkpoint_error).__name__}: {checkpoint_error}"
            )
        raise
    # Save all completed TTS before per-page concatenation. A later audio,
    # layout, browser, or render failure must not discard successfully synthesized
    # utterances from this run.
    checkpoint.flush(force=True)
    flat_dialogues = [dialogue for group in dialogue_groups for dialogue in group]
    flat_results = [row for group in grouped_synth for row in group]
    write_voice_delivery_audit(
        "story_voice_delivery_audit.json",
        "mini_story",
        flat_dialogues,
        flat_results,
        CHANNEL_TTS_PROFILE,
        presentation.infer_emotion,
    )
    return grouped_synth


def render_main_story(story, production_core=None):
    production_core = production_core or ProductionCore(
        "minimal_story", broll_engine=broll_engine
    )
    # Reject overlength scripts before generating any TTS files. The later measured
    # duration gate remains authoritative because speaking rate varies by language.
    spoken_chars = _story_spoken_char_count(story)
    pre_tts_limit = _max_story_pre_tts_chars()
    print(f"[Minimal] TTS 前口播字數檢查：{spoken_chars:,}/{pre_tts_limit:,} 字。")
    if spoken_chars > pre_tts_limit:
        raise RuntimeError(
            f"[Minimal] 口播 {spoken_chars:,} 字超過 TTS 前置篇幅上限 "
            f"{pre_tts_limit:,} 字；尚未產生任何語音檔。"
            "請先依原稿逐幕濃縮並重新通過章節完整性驗證；不會截斷或跳過章節。"
        )
    pages = build_pages(story)
    # N-R2：TTS 前持有預檢——單句超過 200 字在任何實測 TTS 速率下都
    # 超過 30 秒持有上限，逐態也救不了；在 TTS 之前就擋下重寫，不要
    # 等 TTS 跑完（約 3–4 分鐘）才在持有關卡失敗。圖表幕的估計持有
    # 只警告，TTS 後由自動拆解處理。
    _hold_estimate = preflight_hold_estimate(pages)
    for warning in _hold_estimate.get("warnings") or []:
        print("[Minimal N-R2] TTS 前持有預檢提醒：" + warning)
    # K-R3：渲染前關卡（第一道）——數據幕的版面幾何在 TTS／B-roll／逐幕
    # 渲染之前先驗一次；J-R3 類回歸（原生圖表角色翻轉）在幾秒內擋下，
    # 而不是幾分鐘後才在第 N 幕爆炸。
    from media.revideo_renderer import preflight_data_slide_layouts

    _preflight_failures = preflight_data_slide_layouts(pages)
    if _preflight_failures:
        raise RuntimeError(
            "[Minimal] 渲染前版面關卡未通過（數據幕幾何失敗，尚未產生 TTS／開始渲染）："
            + json.dumps(_preflight_failures, ensure_ascii=False)
        )
    # M2：釘選影片缺檔補抓——9 支 Mixkit mp4 是二進位檔，GitHub connector
    # snapshot push 推不上去，遠端只有 0 位元組佔位；渲染準備階段先按
    # manifest 記載的 source_url 補抓已驗證的同一支（取回已選定檔案，
    # 不是對外搜尋），缺檔失敗在 TTS 之前就擋下，不要等排程套用才發現。
    from media.pinned_video_library import ensure_pinned_videos

    _pinned_fetch = ensure_pinned_videos()
    print("[Minimal M2] 釘選影片就緒：" + json.dumps(_pinned_fetch, ensure_ascii=False))
    checkpoint = StoryCheckpoint(story, enabled=not IS_TEST)
    checkpoint.restore()
    os.environ["MINI_STORY_TTS_CACHE_DIR"] = checkpoint.tts_cache_dir
    print(f"[Mini Story Checkpoint] 主題指紋={checkpoint.story_id}｜已恢復 {checkpoint.restored_scene_count} 幕")
    production_plan = ProductionPlan.from_story(story, pages)
    production_core.begin_episode(plan=production_plan)
    main_broll_scope = production_core.begin_broll_output("main")

    # Mini Story 主片沿用 Daily 共用品牌片頭素材與合成規格。
    has_intro_video = os.path.isfile("info.mp4") and os.path.isfile("info.mp3")
    if not has_intro_video:
        raise RuntimeError(
            "Mini Story 主片缺少共用品牌片頭素材 info.mp4／info.mp3；"
            "為避免無品牌影片被當成正式成品，不繼續輸出。"
        )
    intro_animation_duration = 15.0
    topic_bridge_duration = 4.5
    intro_duration = prepare_intro_audio(
        "info.mp3", "intro_cut.mp3",
        target_duration=intro_animation_duration + topic_bridge_duration,
        fade_duration=1.5,
        sample_rate=24000, channels=1, bitrate="64k",
        loop_source=True,
    )
    create_brand_intro_frame(
        MAIN_W, MAIN_H, media_engine.get_system_font_path,
        title="《幣看深潛》",
        subtitle="以太喵 × 比特汪｜加密資產深度解析",
        title_font_size=60, subtitle_font_size=51,
        title_y=690, subtitle_y=770,
        inner_frame={"rectangle": (606, 74, 1314, 620), "color": "#fbbf24", "width": 6},
        accent_lines=(
            {"coordinates": (60, 60, 270, 60), "color": "#38bdf8", "width": 3},
            {"coordinates": (1650, 840, 1860, 840), "color": "#38bdf8", "width": 3},
        ),
    )
    source_frame_count = probe_video_frame_count("info.mp4")
    intro_filter, intro_geometry = build_intro_animation_filter(
        MAIN_W, MAIN_H, intro_animation_duration, FPS, source_frame_count
    )
    print(f"[Mini Story Intro] contain safe area: {intro_geometry}")
    # 開頭 Hook：與每日晨報同一做法，片頭前 3 秒是本集主題鉤子卡，之後才接
    # 品牌動畫；總片頭長度不變，下游音訊與字幕錨點不用改。鉤子句取自草稿開場
    # 第一幕的大標（MVRV：先分清楚：MVRV 是溫度計，不是水晶球）。
    topic_title = (
        (pages[0].get("big") if pages and isinstance(pages[0], dict) else "")
        or story.get("topic_title")
        or story.get("title")
        or "本集核心議題"
    )
    hook_title = _mini_story_hook_title(pages, topic_title)
    hook_stat = (
        story.get("topic_title") or story.get("title") or ""
    )
    render_intro_with_hook_card(
        width=MAIN_W, height=MAIN_H,
        get_system_font_path=media_engine.get_system_font_path,
        hook_title=hook_title,
        stat_line=hook_stat,
        intro_input_args=[
            "-loop", "1", "-framerate", str(FPS),
            "-i", "intro_frame.png", "-i", "info.mp4",
        ],
        intro_filter=intro_filter,
        duration=intro_animation_duration, fps=FPS,
        crf=media_engine.VIDEO_CRF, preset="medium",
        reporting_line="以太喵 × 比特汪｜整理公開研究與數據，不構成投資建議",
    )
    create_topic_bridge_video(
        topic_title,
        "以太喵 × 比特汪｜先看核心問題，再逐步拆解證據與影響",
        media_engine.get_system_font_path,
        output_path="topic_bridge.mp4",
        frame_path="topic_bridge.png",
        width=MAIN_W,
        height=MAIN_H,
        duration=topic_bridge_duration,
        fps=FPS,
        crf=media_engine.VIDEO_CRF,
    )

    # 1. 所有頁面的 TTS 一次送入共用 worker pool；完成後再依頁面還原，
    #    避免舊架構逐頁等待 TTS、讓同一支影片的 TTS 批次彼此序列化。
    page_data = []
    subtitle_events = []
    narration_segments = []
    narration_timeline = NarrationTimeline(start_time=intro_duration)
    speaker_intervals = narration_timeline.speaker_intervals
    all_audio = []
    dialogue_groups = [list(page.get("dialogue") or []) for page in pages]
    grouped_synth = _synthesize_story_dialogue_with_checkpoint(
        production_core, dialogue_groups, checkpoint
    )
    # Book Deep Dive sets these optional bounds so an off-target TTS script
    # fails before expensive Revideo/Playwright scene rendering. Existing
    # Mini Story runs are unchanged when the variables are absent.
    if (
        os.getenv("BOOK_DEEP_DIVE_MIN_SPEECH_SECONDS")
        or os.getenv("BOOK_DEEP_DIVE_MAX_SPEECH_SECONDS")
    ):
        from scripts.book_deep_dive import validate_speech_duration

        measured_speech_seconds = validate_speech_duration(
            grouped_synth,
            min_seconds=os.getenv("BOOK_DEEP_DIVE_MIN_SPEECH_SECONDS") or None,
            max_seconds=os.getenv("BOOK_DEEP_DIVE_MAX_SPEECH_SECONDS") or None,
        )
        print(
            "[Book Deep Dive TTS Gate] 通過："
            f"實際語音 {measured_speech_seconds / 60:.2f} 分鐘；"
            f"語音驗收 {float(os.getenv('BOOK_DEEP_DIVE_MIN_SPEECH_SECONDS') or 0) / 60:.2f}～"
            f"{float(os.getenv('BOOK_DEEP_DIVE_MAX_SPEECH_SECONDS') or 0) / 60:.2f} 分鐘；"
            f"成片目標 {os.getenv('BOOK_DEEP_DIVE_TARGET_MINUTES', '20')} 分鐘；"
            "開始 Revideo／Playwright 場景渲染。"
        )
    for page_index, (page, groups, synth) in enumerate(
        zip(pages, dialogue_groups, grouped_synth)
    ):
        page_start = narration_timeline.cursor
        page_audio = []
        reveal_segments = []
        for local_index, (global_index, fn, display, dur) in enumerate(synth):
            role = groups[local_index][0] if local_index < len(groups) else "男"
            narration_segments.append(
                production_core.append_narration_segment(
                    narration_timeline, role, dur, display,
                    len(narration_segments) + 1,
                )
            )
            segment = narration_segments[-1]
            segment_end = narration_timeline.cursor
            segment_start = segment_end - float(dur)
            subtitle_events.append((segment_start, segment_end, display))
            page_audio.append(fn)
            reveal_segments.append(
                (groups[local_index][1] if local_index < len(groups) else display, dur)
            )
        page_dur = narration_timeline.cursor - page_start
        page_audio_path = concat_audio(page_audio, f"story_page_{page_index}.mp3", production_core)
        reveal = distribute_reveal(
            len(page["lines"]), page_dur, reveal_segments
        )
        # 逐句口播文字與實際 TTS 秒數（頁內時間）。Revideo 文字疊層用它把
        # 「投影片重點」對齊到真正講到該重點的時間，並摘錄逐句口播重點；
        # 只做摘錄與對齊，不會改寫口播內容。
        from scripts.narration_beats import normalize_segments as _normalize_narration_segments
        page["_narration_segments"] = _normalize_narration_segments(reveal_segments)
        page_data.append(
            {
                "page": page,
                "dur": page_dur,
                "audio": page_audio_path,
                "reveal": reveal,
                "start": page_start,
            }
        )
        all_audio.append(page_audio_path)

    dialogue_end = narration_timeline.cursor
    max_narration_seconds = _max_story_narration_seconds()
    if max_narration_seconds is not None and dialogue_end > max_narration_seconds:
        raise RuntimeError(
            f"[Minimal] TTS 實際旁白 {dialogue_end / 60:.1f} 分鐘，"
            f"超過安全上限 {max_narration_seconds / 60:.1f} 分鐘；"
            "停止昂貴的逐頁動畫渲染，請先調整稿件篇幅，不會截斷旁白。"
        )
    print(
        f"[Minimal] TTS 時長閘門通過：{dialogue_end / 60:.1f} 分鐘，"
        + (f"上限 {max_narration_seconds / 60:.1f} 分鐘。" if max_narration_seconds is not None else "Book Deep Dive 不設 TTS 時長上限。")
    )

    # J-R4：長原生幕按口播切短節拍（每段 ≤3 句／≤20 秒），其餘原生幕
    # 的 reveal 列表同樣補密到間隔 ≤8 秒。切分只改 page_data 的場景
    # 粒度——總時長、字幕事件、全域口播時鐘都不變；最終音訊是全域
    # concat，不是逐頁音訊，所以不需切音訊檔。
    page_data = split_long_native_pages(page_data)

    # L-R1：長 B-roll 頁同樣切短節拍（主題頁也切，Q-R5），再把同一
    # 版型連續超過 2 個的 beat 換版型；最後以發布門檻同一算法驗收。
    # 切分需要實測 TTS 秒數，所以關卡只能放在 TTS 之後，但在 B-roll
    # 搜尋／逐幕渲染之前——超標在昂貴渲染開始前擋下。
    page_data = split_long_broll_pages(page_data)
    page_data = vary_beat_layouts(page_data)
    _layout_diversity = beat_layout_diversity(page_data)
    print(
        "[Minimal L-R1] 切分後版型多樣性："
        + json.dumps(_layout_diversity, ensure_ascii=False)
    )
    if (
        _layout_diversity["layout_scene_count"] >= 5
        and (
            _layout_diversity["unique_layout_count"] < 3
            or _layout_diversity["adjacent_repeat_ratio"] >= _L_LAYOUT_DIVERSITY_THRESHOLD
            or _layout_diversity["max_consecutive_layout"] > _L_MAX_CONSECUTIVE_LAYOUT
        )
    ):
        raise RuntimeError(
            "[Minimal] 渲染前版型關卡未通過（切分後最終場景清單版型重複超標，尚未開始渲染）："
            + json.dumps(_layout_diversity, ensure_ascii=False)
        )

    # Q-R1：文字超高拆頁——在最終 beat 清單（vary 之後、釘選之前）上跑，
    # 看到渲染器真正會用的版型（含 vary 換成的 evidence），用渲染器
    # 自己的字寬模型檢查、拆頁；拆不掉的溢出由第二道 preflight 硬擋，
    # 絕不在渲染後才從成片裡發現「…」。
    _split_count_before = len(page_data)
    page_data = split_overflowing_slides(page_data)
    if len(page_data) != _split_count_before:
        print(
            "[Minimal Q-R1] 文字超高拆頁："
            + f"{_split_count_before} 幕 → {len(page_data)} 幕"
        )

    # K-R3：渲染前關卡（第二道）——切分後的最終場景清單再驗一次，
    # 用真實 TTS 秒數／reveal；仍在正式開渲之前。
    # M-R4：釘選真實影片（本地庫，渲染不對外搜尋）——切分＋換版型之後、
    # K-R3 第二道關卡之前套用；排程視窗驗證（_manual_asset_schedule）
    # 隨後會再驗一次不重疊。M-R2：單一視覺最長持有關卡——與 L-R1 版型
    # 關卡同一位置、同一算法家族，超標在 TTS／渲染前擋下（L 輪結尾
    # 96.1 秒靜態頁就是在這裡漏掉的）。
    from media.pinned_video_library import (
        MAX_SINGLE_VISUAL_HOLD_SECONDS,
        apply_pinned_video_schedule,
        local_materials_only,
        max_single_visual_hold,
        pinned_video_seconds,
        visible_pinned_video_seconds,
    )

    _pin_result = apply_pinned_video_schedule(page_data)
    _scheduled_video_seconds = pinned_video_seconds(page_data)
    _visible_video_seconds = visible_pinned_video_seconds(page_data)
    print(
        "[Minimal M-R4] 釘選影片："
        + json.dumps(_pin_result, ensure_ascii=False)
        + f"｜影片秒數 {_scheduled_video_seconds}s"
        + f"｜可見秒數 {_visible_video_seconds}s"
        + ("｜本地素材模式（不對外搜尋）" if local_materials_only() else "")
    )
    # Q-R2：成片可見門檻——排程秒數是「放進時間軸」，可見秒數是觀眾
    # 真的看得到的（全幅＋標題列、或側欄；被不透明投影片蓋住的不計）。
    # P 輪排程 116.48s、實測只看得見約 42s（36%），卻一路跑到驗收才
    # 發現。未達 80% 就在渲染前擋下：不是調低門檻，而是去修合成順序
    # 或排程（影片只排在無投影片內容的時間窗）。
    if _scheduled_video_seconds > 0:
        _visible_ratio = _visible_video_seconds / _scheduled_video_seconds
        if _visible_ratio < 0.80:
            raise RuntimeError(
                "[Minimal Q-R2] 釘選影片可見比例未達門檻（可見／排程 "
                f"{_visible_video_seconds}s／{_scheduled_video_seconds}s"
                f"＝{_visible_ratio:.1%}＜80%，尚未開始渲染）："
                + json.dumps(_pin_result, ensure_ascii=False)
            )
    # N-R1：釘選後重編圖表態——釘選 beat 不顯示圖表，不該佔用態編號，
    # 否則剩下的圖表 beat 會共用最後一態、持有又連起來。
    _stage_report = normalize_chart_stages(page_data)
    if _stage_report.get("renumbered"):
        print("[Minimal N-R1] 圖表態重編："
              + json.dumps(_stage_report, ensure_ascii=False))
    # N-R2：持有關卡改為「先自動拆、再擋」——超標 run 先自動介入
    # （換版型／插釘選影片），介入後仍超標才 raise。關卡本身不放寬。
    page_data, _break_report = auto_break_long_holds(page_data)
    if _break_report.get("interventions"):
        print("[Minimal N-R2] 持有自動拆解："
              + json.dumps(_break_report, ensure_ascii=False))
    _hold = max_single_visual_hold(page_data)
    print("[Minimal M-R2] 單一視覺最長持有：" + json.dumps(_hold, ensure_ascii=False))
    if _hold["max_hold_seconds"] > MAX_SINGLE_VISUAL_HOLD_SECONDS:
        raise RuntimeError(
            "[Minimal] 渲染前持有關卡未通過（同一視覺連續超過 "
            f"{MAX_SINGLE_VISUAL_HOLD_SECONDS} 秒，尚未開始渲染）："
            + json.dumps(_hold["worst"], ensure_ascii=False)
        )

    # O-R1(b)：持有關卡之後、第二道 preflight 之前，把沒有內文的
    # evidence／news beat 降級為 quote——版型標籤會進持有 identity，
    # 所以不能在持有關卡前改；降級後 preflight 與渲染看到的是同一份
    # 清單。O-R3 已讓切分碎片帶內容，MVRV 草稿在這裡應無降級。
    page_data, _demote_report = demote_empty_evidence_beats(page_data)
    if _demote_report.get("demoted"):
        print("[Minimal O-R1] 空 evidence 降級為 quote："
              + json.dumps(_demote_report, ensure_ascii=False))

    # O-R2：第二道 preflight 改驗全部版型（K-R3 只驗數據幕，漏掉了
    # N 輪 slide 51 這種非數據幕的空內容頁）。最終 beat 清單只在
    # TTS 實測切分後才存在，所以這道關卡在 TTS 之後、渲染之前——
    # 幾秒內擋下，不再花 28 分鐘渲染到第 50 張才炸掉。
    from media.revideo_renderer import preflight_all_slide_layouts

    _preflight_failures = preflight_all_slide_layouts(page_data)
    if _preflight_failures:
        raise RuntimeError(
            "[Minimal] 渲染前版面關卡未通過（切分後最終場景清單有版面幾何失敗，尚未開始渲染）："
            + json.dumps(_preflight_failures, ensure_ascii=False)
        )

    # Resolve actual TTS durations before B-roll search; reject overlapping manual
    # visual windows early so a bad schedule never wastes the long render stage.
    from media.revideo_renderer import _manual_asset_schedule
    manual_schedule_audit = []
    for page_index, item in enumerate(page_data, 1):
        manual_assets = item["page"].get("manual_visual_assets") or []
        if not manual_assets:
            continue
        schedule = _manual_asset_schedule(manual_assets, item["dur"])
        manual_schedule_audit.append({
            "page": page_index,
            "title": str(item["page"].get("big") or ""),
            "duration_seconds": round(float(item["dur"]), 3),
            "assets": [{
                "id": row["asset"].get("id"),
                "start_seconds": round(row["start"], 3),
                "end_seconds": round(row["end"], 3),
                "duration_seconds": round(row["duration"], 3),
                "position": row["asset"].get("position") or "right",
            } for row in schedule],
        })
        print(
            f"[Mini Story Manual Visuals] 第 {page_index} 頁已排程 "
            f"{len(schedule)} 筆人工素材；時間無重疊。"
        )
    with open("manual_visual_schedule_audit.json", "w", encoding="utf-8") as schedule_file:
        json.dump(manual_schedule_audit, schedule_file, ensure_ascii=False, indent=2)
        schedule_file.write("\n")

    # 輸出口播／畫面時間軸，方便逐頁核對資料卡是否在正確口播進度浮現。
    visual_timeline = []
    for page_index, item in enumerate(page_data, 1):
        reveal = item["reveal"]
        if any(reveal[i] > reveal[i + 1] for i in range(len(reveal) - 1)):
            raise RuntimeError(
                f"[Minimal] 第 {page_index} 頁資料卡時間軸不是遞增順序：{reveal}"
            )
        visual_timeline.append({
            "page": page_index,
            "visual_type": item["page"].get("visual_type") or "broll",
            "composition": item["page"].get("composition") or "full_bleed",
            "start_seconds": round(item["start"], 3),
            "duration_seconds": round(item["dur"], 3),
            "insight_reveal_seconds": reveal,
            "metric_reveal_seconds": [
                reveal[min(i, len(reveal) - 1)] for i in range(len(item["page"].get("metrics") or []))
            ] if reveal else [],
            "chart_reveal_seconds": reveal[0] if reveal else 0.0,
            "background_video_continues": True,
        })
    with open("story_visual_timeline.json", "w", encoding="utf-8") as handle:
        json.dump(visual_timeline, handle, ensure_ascii=False, indent=2)
    print(
        f"[Minimal] 口播畫面時間軸完成：{len(visual_timeline)} 頁；"
        "資料卡按實際 TTS 句長排程，背景影片不受前景動畫影響。"
    )

    # 2. 用 Revideo 逐幕產生動態畫面；保存版型、影格與場景契約稽核。
    story_layout_audit_path = "story_slide_layout_audit.jsonl"
    with open(story_layout_audit_path, "w", encoding="utf-8"):
        pass
    revideo_enabled = os.getenv("REVIDEO_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
    playwright_context = nullcontext(None) if revideo_enabled else sync_playwright()
    with playwright_context as playwright:
        browser = None if revideo_enabled else playwright.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--autoplay-policy=no-user-gesture-required",
            ],
        )
        try:
            if not production_core.has_broll_api_key():
                print("[Minimal] 未設定 PIXABAY_API_KEY；本集將嘗試使用可用實景素材，失敗時以動態背景備援，不中斷製片。")
            slide_videos = []
            broll_manifest = []
            write_visual_usage_report("mini_story", broll_manifest, status="in_progress")
            broll_reel_metrics = {}
            broll_reel_assets = {}
            # B-roll manifest timestamps must share the narration clock. The first
            # slide starts after the intro; zero-based B-roll time shifts every
            # scene early and makes the final narration appear visually uncovered.
            visual_timeline_cursor = _story_visual_timeline_origin(page_data)
            scene_preflight = {
                "schema_version": 1,
                "pipeline": "minimal_story",
                "policy": {
                    "technical_failure": "stop_immediately",
                    "persistent_black_frames": "stop_immediately",
                    "broll_relevance_failure": "record_warning_and_keep_selected_visual",
                    "motion_and_visual_relevance_warnings": "record_and_continue",
                    "final_full_video_qa": "still_required",
                },
                "scene_count": len(page_data),
                "scenes": [],
            }
            _write_story_scene_preflight(scene_preflight)
            # Allocate frame rounding across the whole narration timeline. Rounding
            # each slide independently accumulates drift over 40+ slides.
            story_slide_frame_counts = _story_frame_counts(
                [item["dur"] for item in page_data], FPS
            )
            if len(story_slide_frame_counts) != len(page_data):
                raise RuntimeError("Mini Story 影格分配數量與簡報頁數不符。")
            for i, item in enumerate(page_data):
                broll_manifest_start = len(production_core.get_broll_manifest())
                label = "開場" if i == 0 else f"{i:02d}"
                page_broll_query = ""
                reused = False
                cached_entry = None
                cached_broll_record = {}
                scene_cache_key = None
                preflight_rejected_assets = []
                preflight_rejected_reasons = []
                try:
                    page_broll_query = _resolve_story_broll_query(item["page"])
                    page_dialogue = " ".join(
                        str(group.get("text") or "") if isinstance(group, dict)
                        else str(group[1]) if isinstance(group, (tuple, list)) and len(group) > 1
                        else ""
                        for group in (item["page"].get("dialogue") or [])
                    )
                    authored_visual_query = str(
                        item["page"].get("visual_query") or item["page"].get("broll_query") or ""
                    ).strip()
                    print("[Minimal B-roll Query QA] " + json.dumps({
                        "page": i + 1,
                        "title": str(item["page"].get("big") or ""),
                        "narration_excerpt": page_dialogue[:360],
                        "ai_visual_query": authored_visual_query,
                        "ai_visual_prompt": str(item["page"].get("visual_prompt") or ""),
                        "selected_pixabay_query": page_broll_query,
                        "query_decision": (
                            "ai_visual_query_consistent"
                            if page_broll_query == authored_visual_query
                            else "deterministic_content_fallback"
                        ),
                    }, ensure_ascii=False))
                    # F2：程式繪製的原生說明圖（chart_spec）優先於 B-roll。
                    # 必須在 normalize_scene 之前解析：visual_type 才會是
                    # native、composition 才會是 none，且圖表路徑會進 scene
                    # cache key；否則本頁仍會去搜尋通用 B-roll 素材。
                    native_chart = resolve_native_chart(
                        item["page"],
                        os.path.join(
                            os.path.dirname(os.path.abspath(story_layout_audit_path)),
                            "native_charts",
                        ),
                    )
                    if native_chart:
                        print(
                            f"[Minimal] 第 {i + 1} 頁使用原生程式圖表作為主視覺："
                            f"{native_chart['chart_path']}，不搜尋 B-roll。"
                        )
                    scene = normalize_scene(
                        {
                            **item["page"],
                            # Override model-authored visual_query with the validated
                            # title/narration-derived scene intent before normalization.
                            "visual_query": page_broll_query,
                            "visual_type": item["page"].get("visual_type") or (
                                "chart" if item["page"].get("chart") else "broll"
                            ),
                        },
                        i + 1, fallback_query=page_broll_query,
                    )
                    if not _story_visual_query_is_specific(scene.get("visual_query")):
                        scene["visual_query"] = ""
                    # Model responses often repeat the default slow_zoom_in on every page.
                    # Rotate that default deterministically; preserve any deliberately
                    # requested non-default camera move.
                    if scene.get("motion") == "slow_zoom_in":
                        scene["motion"] = resolve_slide_motion(i + 1, None)
                    item["page"].update(scene)
                    page_broll_query = scene.get("visual_query") or ""
                    # Cache identity is based on normalized scene intent before
                    # runtime B-roll composition is assigned. A completed MP4
                    # already embeds its visual asset, so reuse must not call Pixabay.
                    scene_cache_spec = dict(item["page"])
                    scene_cache_spec.pop("_broll_composition_assigned", None)
                    scene_cache_spec["_renderer_contract"] = REVIDEO_RENDERER_VERSION
                    scene_cache_key = checkpoint.scene_key(
                        scene_cache_spec, item["dur"], item["reveal"],
                        story_slide_frame_counts[i],
                    )
                    cached_entry = checkpoint.load_scene_entry(i + 1, scene_cache_key)
                    if cached_entry:
                        cached_scene_record = dict(cached_entry.get("scene_record") or {})
                        cached_layout_audit = cached_scene_record.get("layout_audit")
                        if (
                            not isinstance(cached_layout_audit, dict)
                            or not isinstance(cached_layout_audit.get("typography"), dict)
                            or not isinstance(cached_layout_audit.get("occupancy"), dict)
                            or not isinstance(cached_layout_audit.get("topic_alignment"), dict)
                            or cached_layout_audit.get("renderer") != "revideo"
                            or cached_layout_audit.get("renderer_version") != REVIDEO_RENDERER_VERSION
                        ):
                            print(
                                f"[Mini Story Checkpoint] 第 {i + 1} 頁快取缺少實際版面／字級觀察紀錄，"
                                "重新渲染以補齊品質證據。"
                            )
                            cached_entry = None
                            cached_scene_record = {}
                        else:
                            with open(story_layout_audit_path, "a", encoding="utf-8") as audit_file:
                                audit_file.write(json.dumps(cached_layout_audit, ensure_ascii=False) + "\n")
                            cached_broll_record = dict(cached_entry.get("broll_record") or {})
                            page_broll_query = cached_broll_record.get("query") or page_broll_query
                            saved_composition = cached_broll_record.get("composition")
                            if saved_composition:
                                item["page"]["composition"] = saved_composition
                            if cached_broll_record.get("source") == "Pixabay":
                                item["page"]["_broll_composition_assigned"] = True
                            reused = bool(cached_broll_record.get("reused"))
                            requested_broll = None
                            print(
                                f"[Mini Story Checkpoint] 第 {i + 1}/{len(page_data)} 幕命中快取；"
                                "沿用已燒錄的視覺素材，略過 Pixabay 搜尋與 Revideo 重繪。"
                            )
                    if not cached_entry:
                        cached_broll_record = {}
                        preferred_image_types = ("photo",)
                        has_native_chart = bool(item["page"].get("chart"))
                        has_manual_visuals = bool(item["page"].get("manual_visual_assets"))
                        # M-R4：本地素材模式（MINI_STORY_LOCAL_MATERIALS_ONLY=1）
                        # 時不對外搜尋／下載 B-roll，只用本地庫＋釘選素材＋程式圖表。
                        _local_only = local_materials_only()
                        if has_manual_visuals:
                            # Keep user-assigned assets as timed foreground overlays,
                            # while searching a separate B-roll background for the
                            # rest of the narration interval. _slide_html preserves
                            # manual asset priority and places this footage beneath it.
                            if page_broll_query and not _local_only:
                                requested_broll = production_core.resolve_scene_asset(
                                    page_broll_query, item["dur"],
                                    orientation=broll_engine.HORIZONTAL,
                                    clip_seconds=5.0, max_clips=10,
                                    context=f"Mini Story Manual Background S{i + 1}",
                                    image_types=preferred_image_types,
                                    motion=scene["motion"],
                                    cache_success=True,
                                    explicit_scenes=True,
                                    source_text=_page_source_text(item["page"]),
                                )
                                reused = production_core.last_asset_reused
                                print(
                                    f"[Mini Story] 第 {i + 1} 幕保留人工素材前景，"
                                    "另搜尋相關 B-roll 作為未覆蓋時段的背景。"
                                )
                            elif page_broll_query:
                                requested_broll = None
                                print(
                                    f"[Minimal] 第 {i + 1} 幕本地素材模式：不對外搜尋 "
                                    "B-roll 背景，保留人工素材＋原生背景。"
                                )
                            else:
                                requested_broll = None
                                print(
                                    f"[Mini Story] 第 {i + 1} 幕已有人工素材，但缺少具體 B-roll 查詢詞；"
                                    "保留人工素材，其餘時間使用原生動態背景。"
                                )
                        elif scene["visual_type"] in ("chart", "native") and has_native_chart:
                            requested_broll = None
                            print(f"[Minimal] 第 {i + 1} 頁使用原生數據圖表作為主視覺，不疊加泛用素材。")
                        elif not page_broll_query:
                            requested_broll = None
                            print(
                                f"[Minimal] 第 {i + 1} 頁沒有足夠具體的場景搜尋詞，"
                                "不搜尋泛用加密貨幣素材，改用原生動態背景。"
                            )
                        elif _local_only:
                            requested_broll = None
                            print(
                                f"[Minimal] 第 {i + 1} 頁本地素材模式：不對外搜尋，"
                                "改用原生動態背景。"
                            )
                        else:
                            requested_broll = production_core.resolve_scene_asset(
                                page_broll_query, item["dur"],
                                orientation=broll_engine.HORIZONTAL,
                                clip_seconds=5.0, max_clips=10,
                                context=f"Minimal Main S{i + 1}",
                                image_types=preferred_image_types,
                                motion=scene["motion"],
                                cache_success=True,
                                explicit_scenes=True,
                                source_text=_page_source_text(item["page"]),
                            )
                            reused = production_core.last_asset_reused
                except Exception as error:
                    print(f"[Minimal] 第 {i + 1} 段 Pixabay 素材搜尋／驗證失敗，改用原生動態背景：{error}")
                    requested_broll = None
                if scene_cache_key is None:
                    scene_cache_spec = dict(item["page"])
                    scene_cache_spec.pop("_broll_composition_assigned", None)
                    scene_cache_key = checkpoint.scene_key(
                        scene_cache_spec, item["dur"], item["reveal"],
                        story_slide_frame_counts[i],
                    )
                if cached_entry:
                    broll_path = None
                    cached_scene = cached_entry["path"]
                    has_broll_visual = cached_broll_record.get("source") == "Pixabay"
                else:
                    broll_path = requested_broll if requested_broll else None
                    cached_scene = None
                    has_broll_visual = bool(broll_path)
                manual_assets_for_scene = resolve_manual_visual_assets(item["page"])
                if manual_assets_for_scene:
                    visual_asset_info = {
                        "path": manual_assets_for_scene[0].get("path"),
                        "source": "manual_visual_asset",
                        "reason": "Explicitly assigned scene assets take priority over automatic retrieval",
                    }
                else:
                    visual_asset_info = resolve_story_visual_asset(
                        item["page"],
                        "cached-broll" if has_broll_visual and cached_entry else broll_path,
                    )
                # The Revideo adapter consumes the same selected asset as the
                # legacy HTML renderer; do not merely attach a Studio path and
                # accidentally let it override a native chart or an ineligible page.
                item["page"]["_visual_asset_path"] = visual_asset_info.get("path")
                item["page"]["_visual_asset_source"] = visual_asset_info.get("source")
                if broll_path and not item["page"].get("chart"):
                    # Real footage is the scene, not a thumbnail beside another card.
                    # Split layouts must be deliberately authored for a true comparison.
                    item["page"]["composition"] = (
                        "split_panel"
                        if item["page"].get("layout") in {"comparison", "versus_split"}
                        and item["page"].get("composition") == "split_panel"
                        else "full_bleed"
                    )
                    item["page"]["_broll_composition_assigned"] = True
                if not broll_path and not cached_entry and not (
                    item["page"].get("visual_type") in ("chart", "native")
                    and bool(item["page"].get("chart"))
                ):
                    print(f"[Minimal] 第 {i + 1} 段未取得通過驗證的 Pixabay 素材，改用原生動態背景，不重複舊素材。")
                try:
                    if cached_scene:
                        out = cached_scene
                    else:
                        out = production_core.render_scene(
                            f"story-{i + 1:03d}",
                            lambda: render_slide_video(
                                i, item["page"], item["dur"], item["reveal"],
                                broll_path, browser, label,
                                coin_context=story.get("topic_title", ""),
                                frame_count=story_slide_frame_counts[i],
                                audit_path=story_layout_audit_path,
                            ),
                            output_path=f"story_p{i}.mp4",
                            context="Mini Story Main",
                        )
                except RuntimeError as render_error:
                    # GitHub runner 偶發在連續錄製多頁後讓 Chromium 整個程序提前退出。
                    # 只在 Playwright 明確回報 target/browser closed 時重啟並重試當頁一次；
                    # 其他錯誤立即保存失敗幕次與錯誤摘要，避免只剩一段長 traceback。
                    error_text = str(render_error).lower()
                    retryable_browser_error = (not revideo_enabled) and any(token in error_text for token in (
                        "targetclosederror", "target page", "browser has been closed",
                    ))
                    if not retryable_browser_error:
                        failure_record = {
                            "scene": i + 1,
                            "title": str(item["page"].get("big") or ""),
                            "stage": "slide_render",
                            "status": "failed",
                            "failure_reason": f"{type(render_error).__name__}: {str(render_error)[:1000]}",
                        }
                        if _node_error_tail():
                            failure_record["node_error_tail"] = _node_error_tail()
                        scene_preflight["scenes"].append(failure_record)
                        scene_preflight["status"] = "failed"
                        scene_preflight["failure_scene"] = i + 1
                        _write_story_scene_preflight(scene_preflight)
                        raise
                    print(
                        f"[Minimal] 第 {i + 1} 頁偵測到 Chromium 提前關閉，"
                        "重新啟動瀏覽器並重試當頁一次。"
                    )
                    try:
                        if browser is not None:
                            browser.close()
                    except Exception:
                        pass
                    browser = playwright.chromium.launch(
                        headless=True,
                        args=[
                            "--no-sandbox",
                            "--disable-dev-shm-usage",
                            "--autoplay-policy=no-user-gesture-required",
                        ],
                    )
                    try:
                        out = production_core.render_scene(
                            f"story-{i + 1:03d}",
                            lambda: render_slide_video(
                                i, item["page"], item["dur"], item["reveal"],
                                broll_path, browser, label,
                                coin_context=story.get("topic_title", ""),
                                frame_count=story_slide_frame_counts[i],
                                audit_path=story_layout_audit_path,
                            ),
                            output_path=f"story_p{i}.mp4",
                            context="Mini Story Main",
                        )
                    except Exception as retry_error:
                        failure_record = {
                            "scene": i + 1,
                            "title": str(item["page"].get("big") or ""),
                            "stage": "slide_render_retry",
                            "status": "failed",
                            "failure_reason": f"{type(retry_error).__name__}: {str(retry_error)[:1000]}",
                        }
                        if _node_error_tail():
                            failure_record["node_error_tail"] = _node_error_tail()
                        scene_preflight["scenes"].append(failure_record)
                        scene_preflight["status"] = "failed"
                        scene_preflight["failure_scene"] = i + 1
                        _write_story_scene_preflight(scene_preflight)
                        raise
                except Exception as render_error:
                    failure_record = {
                        "scene": i + 1,
                        "title": str(item["page"].get("big") or ""),
                        "stage": "slide_render",
                        "status": "failed",
                        "failure_reason": f"{type(render_error).__name__}: {str(render_error)[:1000]}",
                    }
                    if _node_error_tail():
                        failure_record["node_error_tail"] = _node_error_tail()
                    scene_preflight["scenes"].append(failure_record)
                    scene_preflight["status"] = "failed"
                    scene_preflight["failure_scene"] = i + 1
                    _write_story_scene_preflight(scene_preflight)
                    raise
                segment_duration = max(0.0, float(item["dur"]))
                scene_number = i + 1
                scene_record = dict(cached_entry.get("scene_record") or {}) if cached_entry else {}
                if cached_entry:
                    scene_record["layout_audit"] = cached_layout_audit
                else:
                    try:
                        with open(story_layout_audit_path, "r", encoding="utf-8") as audit_file:
                            audit_rows = [json.loads(line) for line in audit_file if line.strip()]
                        matching_audit = next(
                            (row for row in reversed(audit_rows) if int(row.get("slide", -1)) == i),
                            None,
                        )
                    except (OSError, ValueError, TypeError, json.JSONDecodeError):
                        matching_audit = None
                    if not isinstance(matching_audit, dict):
                        raise RuntimeError(f"[Mini Story] 第 {i + 1} 頁缺少實際 DOM 字級／版面觀察紀錄。")
                    scene_record["layout_audit"] = matching_audit
                scene_record.update({
                    "scene": scene_number,
                    "title": str(item["page"].get("big") or ""),
                    "query": page_broll_query,
                    "asset": (
                        cached_broll_record.get("asset")
                        if cached_entry else os.path.basename(broll_path) if broll_path else None
                    ),
                    "composition": item["page"].get("composition", "full_bleed"),
                    "manual_visual_assets": [{
                        "id": asset.get("id"),
                        "source_url": asset.get("source_url"),
                        "media_type": asset.get("media_type"),
                        "start_seconds": asset.get("start_seconds"),
                        "start_fraction": asset.get("start_fraction"),
                        "duration_seconds": asset.get("duration_seconds"),
                    } for asset in (item["page"].get("manual_visual_assets") or [])],
                    "status": "checking",
                    "decision": (
                        "reuse_cached_scene_with_manual_visuals" if cached_entry and item["page"].get("manual_visual_assets")
                        else "use_manual_visual_assets" if item["page"].get("manual_visual_assets")
                        else "reuse_cached_scene" if cached_entry else "keep_selected_visual"
                    ),
                })
                try:
                    # I1：新 reel 用 manifest 切片逐素材評分（每個素材的
                    # search_query＋offset）；快取幕沒有逐素材 query／offset
                    # 紀錄，退回整幕單一 query（快取幕本就已通過驗收）。
                    preflight = _audit_story_scene_preflight(
                        out, segment_duration, page_broll_query,
                        item["page"].get("composition", "full_bleed"),
                        has_broll=has_broll_visual,
                        reel_assets=(
                            None if cached_entry else
                            production_core.get_broll_manifest()[broll_manifest_start:]
                        ),
                    )
                    scene_record["initial_check"] = preflight
                    fallback_reasons = _story_scene_native_fallback_reasons(
                        preflight, has_broll=has_broll_visual,
                    )
                    if fallback_reasons:
                        print(
                            f"[Mini Story Scene Preflight] 第 {scene_number}/{len(page_data)} 幕 B-roll "
                            f"驗收未達標（{','.join(fallback_reasons)}）；"
                            "立即改用原生動態版重製本幕，不等整片完成。"
                        )
                        item["page"] = _prepare_native_fallback_page(item["page"])
                        # 保留已下載的素材在帳本：它已下載且通過初篩，之後才被
                        # 預檢否決；沒有這段，帳本裡會憑空消失（asset_ids=[]）。
                        # 先算再渲染：重製失敗時仍能保留這筆否決紀錄（G6）。
                        if cached_entry:
                            preflight_rejected_assets = [{
                                "asset_id": source.get("asset_id"),
                                "provider": None,
                                "local_file": None,
                                "asset_type": source.get("asset_type"),
                                "segment_seconds": source.get("segment_seconds"),
                                "visual_relevance": None,
                            } for source in (cached_broll_record.get("source_asset_seconds") or [])]
                        elif requested_broll:
                            rejected_reel_key = os.path.abspath(requested_broll)
                            preflight_rejected_assets = list(broll_reel_assets.get(rejected_reel_key) or [])
                            if not preflight_rejected_assets:
                                preflight_rejected_assets = list(
                                    production_core.get_broll_manifest()[broll_manifest_start:]
                                )
                        preflight_rejected_reasons = list(fallback_reasons)
                        try:
                            fallback_out = render_slide_video(
                                i, item["page"], item["dur"], item["reveal"],
                                None, browser, label,
                                coin_context=story.get("topic_title", ""),
                                frame_count=story_slide_frame_counts[i],
                                audit_path=story_layout_audit_path,
                            )
                        except Exception as remake_error:
                            # G6：原生重製失敗不應整支片作廢（run 48917004431：
                            # 一幕重製失敗＝整支片死亡，已渲染的 S1 與已完成的
                            # TTS 全數作廢）。保留已渲染好的 B-roll 原幕繼續
                            # 往下走，但本幕在終驗標 hard fail，不可靜默放行
                            # 被否決的素材；終驗狀態見下方 status 覆寫與
                            # scene_preflight 整體狀態。
                            scene_record["native_fallback_render_failed"] = True
                            scene_record["native_fallback_render_error"] = (
                                f"{type(remake_error).__name__}: {str(remake_error)[:500]}"
                            )
                            scene_record["decision"] = (
                                "native_fallback_render_failed_kept_broll"
                            )
                            print(
                                f"::error::[Mini Story Scene Preflight] 第 {scene_number} 幕"
                                "原生重製失敗，保留已渲染的 B-roll 原幕並標記硬失敗："
                                f"{type(remake_error).__name__}: {remake_error}"
                            )
                        else:
                            fallback_check = _audit_story_scene_preflight(
                                fallback_out, segment_duration, "", "full_bleed",
                                has_broll=False,
                            )
                            scene_record["fallback_check"] = fallback_check
                            scene_record["decision"] = "recovered_with_native_fallback"
                            scene_record["asset"] = None
                            scene_record["composition"] = "full_bleed"
                            broll_path = None
                            has_broll_visual = False
                            cached_entry = None
                            cached_broll_record = {}
                            out = fallback_out
                            preflight = fallback_check
                    if preflight.get("status") == "failed":
                        scene_record["status"] = "failed"
                        scene_record["failure_reason"] = "persistent_black_or_undecodable_frames"
                        scene_preflight["scenes"].append(scene_record)
                        scene_preflight["status"] = "failed"
                        scene_preflight["failure_scene"] = scene_number
                        _write_story_scene_preflight(scene_preflight)
                        print(
                            f"::error::[Mini Story Scene Preflight] 第 {scene_number} 幕未通過技術／黑畫面檢查，"
                            "已提前停止後續製作。詳見 story_scene_preflight.json。"
                        )
                        raise RuntimeError(
                            f"Mini Story 第 {scene_number} 幕前置驗收失敗；"
                            "已停止後續場景渲染，請檢查 story_scene_preflight.json。"
                        )
                    warning_codes = _story_scene_warning_codes(preflight)
                    scene_record["warning_codes"] = warning_codes
                    scene_record["diagnostic_state"] = preflight.get("diagnostic_state", "verified")
                    scene_record["status"] = "warning" if warning_codes else "passed"
                    if scene_record.get("native_fallback_render_failed"):
                        # G6：重製失敗的幕即使技術檢查通過，終驗仍須硬失敗，
                        # 讓整支片跑完、可驗收，但絕不靜默放行被否決的素材。
                        scene_record["status"] = "failed"
                        scene_record["failure_reason"] = scene_record.get(
                            "native_fallback_render_error",
                            "native_fallback_render_failed",
                        )
                    scene_record["final_check"] = preflight
                    if warning_codes:
                        print(
                            f"::warning::[Mini Story Scene Preflight] 第 {scene_number} 幕視覺缺陷："
                            f"{','.join(warning_codes)}；診斷狀態={scene_record['diagnostic_state']}。"
                        )
                    elif scene_record["diagnostic_state"] == "unverified":
                        print(
                            f"::notice::[Mini Story Scene Preflight] 第 {scene_number} 幕未取得完整視覺診斷，"
                            "但技術媒體驗收通過；不將檢查不可用誤報為畫面缺陷。"
                        )
                    print(
                        f"[Mini Story Scene Preflight] 第 {scene_number}/{len(page_data)} 幕 "
                        f"{scene_record['status']}｜B-roll={bool(broll_path)}｜"
                        f"決策={scene_record['decision']}"
                    )
                except Exception as preflight_error:
                    if scene_record.get("status") != "failed":
                        scene_record["status"] = "failed"
                        scene_record["failure_reason"] = (
                            f"{type(preflight_error).__name__}: {str(preflight_error)[:500]}"
                        )
                        scene_preflight["scenes"].append(scene_record)
                        _write_story_scene_preflight(scene_preflight)
                    raise
                scene_preflight["scenes"].append(scene_record)
                _write_story_scene_preflight(scene_preflight)
                slide_videos.append(out)
                pixabay_video_seconds = 0.0
                pixabay_image_seconds = 0.0
                scene_assets = []
                if cached_entry:
                    try:
                        pixabay_video_seconds = max(0.0, float(cached_broll_record.get("pixabay_video_seconds") or 0.0))
                        pixabay_image_seconds = max(0.0, float(cached_broll_record.get("pixabay_image_seconds") or 0.0))
                    except (TypeError, ValueError):
                        pixabay_video_seconds = pixabay_image_seconds = 0.0
                    # A cached scene already embeds its footage; rebuild the
                    # ledger rows from the cached record instead of leaving
                    # scene_assets empty (final_rendered would read False).
                    scene_assets = [{
                        "asset_id": source.get("asset_id"),
                        "provider": None,
                        "local_file": None,
                        "asset_type": source.get("asset_type"),
                        "segment_seconds": source.get("segment_seconds"),
                        "visual_relevance": source.get("visual_relevance"),
                    } for source in (cached_broll_record.get("source_asset_seconds") or [])]
                elif broll_path:
                    reel_key = os.path.abspath(broll_path)
                    cached_metrics = broll_reel_metrics.get(reel_key) if reused else None
                    if cached_metrics:
                        pixabay_video_seconds = cached_metrics["video_seconds"]
                        pixabay_image_seconds = cached_metrics["image_seconds"]
                        scene_assets = list(broll_reel_assets.get(reel_key) or [])
                    else:
                        # A production_core cache reuse returns the reel
                        # without re-downloading, so the manifest slice is
                        # empty; the reel's assets live in broll_reel_assets.
                        scene_assets = list(broll_reel_assets.get(reel_key) or [])
                        if not scene_assets:
                            scene_assets = production_core.get_broll_manifest()[broll_manifest_start:]
                        for asset in scene_assets:
                            try:
                                asset_seconds = max(0.0, float(asset.get("segment_seconds") or 0.0))
                            except (TypeError, ValueError):
                                asset_seconds = 0.0
                            if asset.get("asset_type") == "image":
                                pixabay_image_seconds += asset_seconds
                            else:
                                pixabay_video_seconds += asset_seconds
                        broll_reel_metrics[reel_key] = {
                            "video_seconds": pixabay_video_seconds,
                            "image_seconds": pixabay_image_seconds,
                        }
                        broll_reel_assets[reel_key] = list(scene_assets)
                # Full-bleed footage now remains on screen for the entire scene.
                # A short source clip is looped by the renderer; it is not replaced
                # by a static/native card after the first few seconds.
                if cached_entry and has_broll_visual:
                    try:
                        cached_pixabay_seconds = float(cached_broll_record.get("pixabay_seconds") or 0.0)
                    except (TypeError, ValueError):
                        cached_pixabay_seconds = 0.0
                    pixabay_seconds = (
                        cached_pixabay_seconds if cached_pixabay_seconds > 0 else segment_duration
                    )
                else:
                    pixabay_seconds = segment_duration if broll_path else 0.0
                manual_schedule_rows = (
                    _manual_asset_schedule(manual_assets_for_scene, segment_duration)
                    if manual_assets_for_scene else []
                )
                manual_visual_seconds = sum(row["duration"] for row in manual_schedule_rows)
                # M-R4：人工素材分影片／照片記帳——下一輪驗證要從 audit
                # 直接算出「真實影片秒數」（L 輪 0 秒就是這樣量出來的），
                # 不能只記一個總數。影片以副檔名判定（mp4/mov/m4v/webm）。
                manual_visual_video_seconds = sum(
                    row["duration"] for row in manual_schedule_rows
                    if os.path.splitext(str(row["asset"].get("path") or ""))[1].lower()
                    in {".mp4", ".mov", ".m4v", ".webm"}
                )
                manual_visual_image_seconds = round(
                    manual_visual_seconds - manual_visual_video_seconds, 3
                )
                native_fallback_seconds = max(
                    0.0, segment_duration - pixabay_seconds - manual_visual_seconds
                )
                scene_asset_ids = [
                    str(asset.get("asset_id") or "") for asset in scene_assets
                    if str(asset.get("asset_id") or "")
                ]
                if cached_entry:
                    scene_asset_ids = list(cached_broll_record.get("asset_ids") or [])
                preflight_rejected_asset_ids = [
                    str(asset.get("asset_id") or "") for asset in preflight_rejected_assets
                    if str(asset.get("asset_id") or "")
                ]
                record_stage(
                    "broll_scene_asset_lifecycle", 0,
                    slide=scene_number, query=page_broll_query or "",
                    selected_reel=os.path.basename(broll_path) if broll_path else None,
                    accepted_downloaded_assets=[{
                        "asset_id": asset.get("asset_id"),
                        "provider": asset.get("provider"),
                        "local_file": asset.get("local_file"),
                        "asset_type": asset.get("asset_type"),
                        "segment_seconds": asset.get("segment_seconds"),
                        "visual_relevance": asset.get("visual_relevance"),
                    } for asset in list(scene_assets) + list(preflight_rejected_assets)],
                    asset_ids=scene_asset_ids,
                    timeline_allocated_seconds=round(pixabay_seconds, 3),
                    final_rendered=bool(has_broll_visual),
                    final_rendered_asset=(
                        os.path.basename(broll_path) if broll_path and has_broll_visual else
                        cached_broll_record.get("asset") if cached_entry and has_broll_visual else None
                    ),
                    manual_visual_asset_count=len(manual_assets_for_scene),
                    manual_visual_asset_ids=[str(asset.get("id") or "") for asset in manual_assets_for_scene],
                    manual_visual_seconds=round(manual_visual_seconds, 3),
                    manual_visual_video_seconds=round(manual_visual_video_seconds, 3),
                    manual_visual_image_seconds=round(manual_visual_image_seconds, 3),
                    native_fallback_seconds=round(native_fallback_seconds, 3),
                    preflight_decision=scene_record.get("decision"),
                    preflight_rejected_asset_ids=preflight_rejected_asset_ids,
                    preflight_rejected_reasons=list(preflight_rejected_reasons),
                )
                scene_record.update({
                    "asset_ids": scene_asset_ids or list(cached_broll_record.get("asset_ids") or []),
                    "source_asset_seconds": (
                        [{
                            "asset_id": asset.get("asset_id"),
                            "segment_seconds": round(float(asset.get("segment_seconds") or 0.0), 3),
                            "asset_type": asset.get("asset_type"),
                            "visual_relevance": asset.get("visual_relevance"),
                        } for asset in scene_assets]
                        if scene_assets else list(cached_broll_record.get("source_asset_seconds") or [])
                    ),
                    "preflight_rejected_asset_ids": preflight_rejected_asset_ids,
                    "preflight_rejected_reasons": list(preflight_rejected_reasons),
                })
                broll_asset_extension = (
                    os.path.splitext(str(broll_path or ""))[1].lower()
                )
                broll_is_video = broll_asset_extension in {".mp4", ".mov", ".m4v", ".webm"}
                broll_record = dict(cached_broll_record) if cached_entry else {}
                broll_record.update({
                    "slide": i + 1,
                    "start_seconds": round(visual_timeline_cursor, 3),
                    "end_seconds": round(visual_timeline_cursor + segment_duration, 3),
                    "duration_seconds": round(segment_duration, 3),
                    "orientation": "horizontal",
                    "query": page_broll_query or "",
                    "title": item["page"].get("big", story.get("topic_title", "")),
                    "slide_text": " ".join(
                        [str(item["page"].get("big") or story.get("topic_title", ""))]
                        + [str(value) for value in (item["page"].get("lines") or [])]
                        + [str(group[1]) for group in (item["page"].get("dialogue") or []) if len(group) > 1]
                    ),
                    # I3：用渲染路徑同一函數 _render_layout，不再二次推導
                    #（舊 resolve 曾把 comparison 區間幕推回 evidence）。
                    "layout": _render_layout(item["page"]),
                    "visual_type": item["page"].get("visual_type", "broll"),
                    "composition": item["page"].get("composition", "full_bleed"),
                    "visual_asset_source": visual_asset_info["source"],
                    "notebooklm_slide_attached": bool(item["page"].get("notebooklm_slide_path")),
                    "notebooklm_visual_selected": visual_asset_info["source"] == "notebooklm_studio",
                    "notebooklm_slide_page": item["page"].get("notebooklm_slide_page"),
                    "notebooklm_slide_score": item["page"].get("notebooklm_slide_score"),
                    "notebooklm_slide_sha256": item["page"].get("notebooklm_slide_sha256"),
                    "notebooklm_not_used_reason": (
                        visual_asset_info["reason"]
                        if item["page"].get("notebooklm_slide_path")
                        and visual_asset_info["source"] != "notebooklm_studio"
                        else ""
                    ),
                    "motion": resolve_slide_motion(i + 1, item["page"].get("motion") or "auto"),
                    "transition": item["page"].get("transition", "fade"),
                    "overlay_text": item["page"].get("overlay_text", ""),
                    "emphasis_words": item["page"].get("emphasis_words", []),
                    "asset": (
                        cached_broll_record.get("asset")
                        if cached_entry else os.path.basename(broll_path) if broll_path else None
                    ),
                    "source": (
                        "manual_visual_asset" if manual_assets_for_scene else
                        cached_broll_record.get("source") if cached_entry else
                        "Pixabay" if pixabay_seconds > 0 else "native_fallback"
                    ),
                    "manual_visual_asset_ids": [str(asset.get("id") or "") for asset in manual_assets_for_scene],
                    "manual_visual_asset_seconds": round(manual_visual_seconds, 3),
                    "manual_visual_video_seconds": round(manual_visual_video_seconds, 3),
                    "manual_visual_image_seconds": round(manual_visual_image_seconds, 3),
                    "pixabay_seconds": round(pixabay_seconds, 3),
                    "pixabay_video_seconds": round(pixabay_video_seconds, 3),
                    "pixabay_image_seconds": round(pixabay_image_seconds, 3),
                    "native_fallback_seconds": round(native_fallback_seconds, 3),
                    # The ledger joins on these two fields; without them the
                    # timeline allocation in _build_asset_lifecycle can never
                    # add up (timeline_allocated_count stayed 0).
                    "asset_ids": scene_asset_ids,
                    "source_asset_seconds": (
                        [{
                            "asset_id": asset.get("asset_id"),
                            "segment_seconds": round(float(asset.get("segment_seconds") or 0.0), 3),
                            "asset_type": asset.get("asset_type"),
                            "visual_relevance": asset.get("visual_relevance"),
                        } for asset in scene_assets]
                        if scene_assets else list(cached_broll_record.get("source_asset_seconds") or [])
                    ),
                    "preflight_rejected_asset_ids": preflight_rejected_asset_ids,
                    "preflight_rejected_reasons": list(preflight_rejected_reasons),
                    "preflight_status": scene_record.get("status"),
                    "preflight_decision": scene_record.get("decision"),
                    "reused": reused,
                    "playback_seconds": (
                        cached_broll_record.get("playback_seconds", segment_duration)
                        if cached_entry else round(segment_duration, 2) if broll_path else 0
                    ),
                    "loop": bool(
                        cached_broll_record.get("loop", broll_is_video)
                        if cached_entry else broll_is_video
                    ),
                })
                broll_manifest.append(broll_record)
                write_visual_usage_report("mini_story", broll_manifest, status="in_progress")
                checkpoint.save_scene(
                    scene_number, scene_cache_key, out,
                    scene_record=scene_record, broll_record=broll_record,
                )
                checkpoint.flush_if_due()
                visual_timeline_cursor += segment_duration

            for timeline_index, timeline_item in enumerate(visual_timeline):
                actual_composition = page_data[timeline_index]["page"].get("composition", "full_bleed")
                timeline_item["composition"] = actual_composition
                visual_record = broll_manifest[timeline_index]
                timeline_item["visual_asset_source"] = visual_record.get("visual_asset_source", "native")
                timeline_item["asset_ids"] = list(visual_record.get("asset_ids") or [])
                timeline_item["source_asset_seconds"] = list(
                    visual_record.get("source_asset_seconds") or []
                )
                timeline_item["preflight_rejected_asset_ids"] = list(
                    visual_record.get("preflight_rejected_asset_ids") or []
                )
                timeline_item["preflight_rejected_reasons"] = list(
                    visual_record.get("preflight_rejected_reasons") or []
                )
                # Preserve the actual manual-asset render lifecycle in the final
                # timeline. Book Deep Dive's publication gate reads these fields;
                # omitting them makes every editor-selected asset look missing
                # even though the Revideo scene rendered the manual overlays.
                timeline_item["manual_visual_asset_ids"] = list(
                    visual_record.get("manual_visual_asset_ids") or []
                )
                timeline_item["manual_visual_asset_seconds"] = round(
                    float(visual_record.get("manual_visual_asset_seconds") or 0.0), 3
                )
                timeline_item["manual_visual_asset_count"] = int(
                    visual_record.get("manual_visual_asset_count")
                    or len(timeline_item["manual_visual_asset_ids"])
                )
                timeline_item["pixabay_seconds"] = round(
                    float(visual_record.get("pixabay_seconds") or 0.0), 3
                )
                timeline_item["native_fallback_seconds"] = round(
                    float(visual_record.get("native_fallback_seconds") or 0.0), 3
                )
                timeline_item["notebooklm_slide_attached"] = visual_record.get("notebooklm_slide_attached", False)
                timeline_item["notebooklm_visual_selected"] = visual_record.get("notebooklm_visual_selected", False)
                timeline_item["notebooklm_slide_page"] = visual_record.get("notebooklm_slide_page")
                timeline_item["notebooklm_slide_score"] = visual_record.get("notebooklm_slide_score")
                asset_name = str(broll_manifest[timeline_index].get("asset") or "")
                asset_extension = os.path.splitext(asset_name)[1].lower()
                timeline_item["background_video_continues"] = (
                    asset_extension in {".mp4", ".mov", ".m4v", ".webm"}
                    and actual_composition in {"full_bleed", "split_panel"}
                )
            with open("story_visual_timeline.json", "w", encoding="utf-8") as handle:
                json.dump(visual_timeline, handle, ensure_ascii=False, indent=2)
            studio_usage_report = write_visual_usage_report(
                "mini_story", broll_manifest, status="completed"
            )
            print("[NotebookLM Visual Usage] " + json.dumps({
                "attached": studio_usage_report["attached_scene_count"],
                "selected": studio_usage_report["selected_scene_count"],
                "not_selected": len(studio_usage_report["not_selected_scenes"]),
            }, ensure_ascii=False))

            if len(broll_manifest) != len(page_data):
                raise RuntimeError("Minimal Story 背景素材時間軸數量不完整。")
            with open(story_layout_audit_path, "r", encoding="utf-8") as audit_file:
                story_layout_audits = [
                    json.loads(line) for line in audit_file if line.strip()
                ]
            expected_layout_indices = set(range(len(page_data)))
            actual_layout_indices = {
                int(item.get("slide")) for item in story_layout_audits
                if isinstance(item, dict) and item.get("slide") is not None
            }
            if actual_layout_indices != expected_layout_indices:
                raise RuntimeError(
                    "Mini Story 逐頁版面觀察紀錄不完整："
                    f"expected={sorted(expected_layout_indices)}, actual={sorted(actual_layout_indices)}"
                )
            story_design_summary = {
                "schema_version": 1,
                "pipeline": "minimal_story",
                "slide_count": len(story_layout_audits),
                "passed_count": sum(1 for item in story_layout_audits if item.get("passed")),
                "small_text_element_count": sum(
                    int((item.get("typography") or {}).get("small_text_count") or 0)
                    for item in story_layout_audits
                ),
                "layout_distribution": {},
                "slides": [
                    {
                        "slide": item.get("slide"),
                        "title": (item.get("slide_metadata") or {}).get("title", ""),
                        "layout": (item.get("slide_metadata") or {}).get("effective_layout", ""),
                        "small_text_count": int((item.get("typography") or {}).get("small_text_count") or 0),
                        "text_occupied_bbox_ratio": (item.get("occupancy") or {}).get("text_occupied_bbox_ratio"),
                        "topic_alignment": (item.get("topic_alignment") or {}).get("status", "not_checked"),
                    }
                    for item in sorted(story_layout_audits, key=lambda value: int(value.get("slide", -1)))
                ],
            }
            for item in story_design_summary["slides"]:
                layout_name = str(item.get("layout") or "unknown")
                story_design_summary["layout_distribution"][layout_name] = (
                    story_design_summary["layout_distribution"].get(layout_name, 0) + 1
                )
            with open("story_design_audit.json", "w", encoding="utf-8") as handle:
                json.dump(story_design_summary, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            print("[Minimal Design QA] " + json.dumps({
                "slides": story_design_summary["slide_count"],
                "passed": story_design_summary["passed_count"],
                "small_text_elements": story_design_summary["small_text_element_count"],
                "layout_distribution": story_design_summary["layout_distribution"],
            }, ensure_ascii=False))
            scene_preflight["status"] = (
                "failed"
                if any(item.get("status") == "failed" for item in scene_preflight["scenes"])
                else "passed_with_warnings"
                if any(item.get("status") == "warning" for item in scene_preflight["scenes"])
                else "passed"
            )
            scene_preflight["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
            _write_story_scene_preflight(scene_preflight)
            production_core.write_broll_output_report(
                "story_broll_manifest.json",
                scope=main_broll_scope,
                timeline=broll_manifest,
                extra={
                    "applied_slides": len(broll_manifest),
                    "subtitle_timeline": subtitle_events,
                    "narration_segments": narration_segments,
                    "slide_layout_audit": story_layout_audits,
                    "subtitle_window": {
                        "start_seconds": 0.0,
                        "end_seconds": round(float(dialogue_end), 3),
                    },
                },
            )
            # J-R1：manifest 最後一道關——已否決的素材不得留在 source_assets。
            _intercept_vetoed_manifest_assets("story_broll_manifest.json")
            applied_broll = sum(1 for item in broll_manifest if item["source"] == "Pixabay")
            validated_broll_count = len({
                item["asset"] for item in broll_manifest
                if item.get("source") == "Pixabay" and item.get("asset")
            })
            print(
                f"[Minimal] 背景影片／動態備援已就緒：Pixabay {applied_broll}/{len(page_data)} 頁，"
                f"使用 {validated_broll_count} 支已驗證且實際套用的影片；各頁資訊卡依口播時段顯示。"
            )
        finally:
            try:
                if browser is not None:
                    browser.close()
            except Exception as close_error:
                print(
                    "[Minimal] Chromium 結束時已關閉，略過重複 close："
                    f"{type(close_error).__name__}: {close_error}"
                )
            checkpoint.flush(force=True)

    # 3. 拼接語音 + 片尾停頓 + 片尾音樂。
    # The pause is part of the total 12s outro, not extra time after it.
    media_engine.create_outro_audio(OUTRO_DURATION - OUTRO_PAUSE, OUTRO_PAUSE)
    voice = concat_audio(all_audio, "story_voice.mp3", production_core)
    full_audio = concat_audio(
        ["intro_cut.mp3", voice, "outro_pause.mp3", "outro_music.mp3"],
        "story_full_audio.mp3",
        production_core,
    )

    # 4. 拼接所有頁面影片 + 片尾影片。
    # 隱私鐵則（2026-12-12，Mo 決定）：片尾卡不顯示任何連結。
    media_engine.create_outro_frame()
    media_engine.create_outro_video(OUTRO_TOTAL_DURATION)
    concat_list = "story_video_concat.txt"
    concat_entries = [
        ("intro.mp4", intro_animation_duration),
        ("topic_bridge.mp4", topic_bridge_duration),
    ] + [
        (fn, frame_count / FPS)
        for fn, frame_count in zip(slide_videos, story_slide_frame_counts)
    ]
    concat_entries.append(("outro.mp4", OUTRO_DURATION))
    assembly_result = assemble_episode_segments(
        concat_entries, concat_list, "story_base.mp4", label="Mini Story Main"
    )
    print(
        f"[Mini Story] 共用主片片段組裝完成：{assembly_result['segment_count']} 段，"
        f"{assembly_result['output_size_bytes']} bytes"
    )

    # 5. 字幕 + 雙頭像 + 混音合成：改由 Daily 與 Mini Story 共用的 ProductionCore 統一執行。
    ass_path = build_ass(
        subtitle_events,
        "story_subs.ass",
        baseline_y=round(int(MAIN_H) * 0.95),
    )
    _ensure_nonempty_file("story_base.mp4", "主片底片")
    _ensure_nonempty_file(ass_path, "字幕檔")
    # 依換幕敘事角色、頁內重點揭示與主持人情緒反應自動編排分層音效（whoosh／pop／impact／chime／riser）。
    story_slide_starts = [item["start"] for item in page_data[1:]]
    story_scene_roles = [
        (
            ((item.get("page") or {}).get("visual_direction") or {}).get("narrative_role")
            or (item.get("page") or {}).get("narrative_role")
            or ""
        )
        for item in page_data[1:]
    ]
    story_reveal_cues = [
        float(item["start"]) + float(offset)
        for item in page_data
        for offset in (item.get("reveal") or [])
        if float(offset) > 0.35
    ]
    transition_times = plan_episode_sfx_cues(
        story_slide_starts,
        reveal_cues=story_reveal_cues,
        scene_roles=story_scene_roles,
    )
    mixed = "story_mixed.mp3"
    # Story page clips end at the final TTS boundary; unlike Daily's last slide,
    # this renderer starts the outro immediately, so the encoded video is speech + outro.
    expected_duration = dialogue_end + OUTRO_TOTAL_DURATION
    finalized = production_core.finalize_narrated_output(
        speech_path=full_audio,
        mixed_audio_path=mixed,
        transition_times=transition_times,
        base_video_path="story_base.mp4",
        output_video_path="story_main.mp4",
        subtitle_path=ass_path,
        speaker_intervals=speaker_intervals,
        speech_start=intro_duration,
        speech_end=dialogue_end,
        expected_duration=expected_duration,
        mix_audio=media_engine.mix_voice_with_bed,
        mux_video=lambda **kwargs: _mux_story_avatars(
            kwargs["base_video_path"], kwargs["audio_path"], kwargs["output_path"],
            kwargs["subtitle_path"], kwargs["speaker_intervals"],
            kwargs["speech_start"], kwargs["speech_end"],
            reaction_intervals=kwargs["reaction_intervals"],
        ),
        subtitle_events=subtitle_events,
        reaction_report_path="story_host_reactions.json",
        output_label="Mini Story Main",
        tolerance=1.25,
        integrity_extra={
            "intro_duration_seconds": round(intro_duration, 3),
            "outro_duration_seconds": round(OUTRO_TOTAL_DURATION, 3),
            "outro_music_duration_seconds": round(OUTRO_DURATION - OUTRO_PAUSE, 3),
            "outro_audio_lead_in_seconds": round(OUTRO_PAUSE, 3),
        },
    )
    # 字幕軌：把 .ass 混流進 mp4（mov_text），播放器可開關字幕，QA 可直接
    # 從成片探測字幕軌；混流失敗是成片缺陷，直接失敗不讓不合規影片出廠。
    subtitle_mux = embed_subtitle_track("story_main.mp4", ass_path)
    if subtitle_mux["status"] != "ok":
        raise RuntimeError(f"主片字幕混流失敗：{subtitle_mux.get('reason')}")
    print(
        f"[Mini Story] 主片字幕已混流進 mp4：{subtitle_mux['event_count']} 個事件，"
        f"{subtitle_mux['embedded_stream_count']} 條 mov_text 軌"
    )
    final_duration = finalized["verified_duration"]
    # 字幕混流會原地改寫 mp4（檔案大小／mtime 改變），finalize 時登記的
    # 驗收紀錄隨即失效；必須在混流後重新 ffprobe 驗證並登記，否則後續
    # _validate_story_video 會因「Validated output changed after acceptance」
    # 而失敗（run 48879650043 即因此失敗）。
    production_core.validate_output(
        "story_main.mp4", "Mini Story Main",
        expected_duration=final_duration, tolerance=1.25,
    )
    return {
        "dialogue_end": dialogue_end,
        "intro_duration_seconds": round(intro_duration, 3),
        "pages": page_data,
        "subtitle_events": subtitle_events,
        "speaker_intervals": speaker_intervals,
        "narration_segments": narration_segments,
    }


# ── 縮圖 ─────────────────────────────────────────────────
def create_thumbnail(story, production_core=None):
    from media.story_thumbnail import (
        fit_thumbnail_text, centered_text_position,
        select_story_thumbnail_image, compose_thumbnail_background,
    )

    W, H = 1280, 720
    image = Image.new("RGB", (W, H), "#05070f")
    photo_path = None
    if production_core is not None:
        try:
            import media_asset_library
            photo_path = select_story_thumbnail_image(
                story,
                production_core.get_broll_manifest(),
                media_asset_library._read_records(),
                media_asset_library.ROOT,
            )
        except Exception as error:
            print(
                "[Minimal Thumbnail] 主題圖片選取失敗，使用品牌背景備援："
                f"{type(error).__name__}: {error}"
            )
    if photo_path:
        compose_thumbnail_background(image, photo_path, darken=0.38)
        print(f"[Minimal Thumbnail] 已套用本集主題匹配素材：{os.path.basename(photo_path)}")
    else:
        draw = ImageDraw.Draw(image)
        for y in range(H):
            ratio = y / H
            r = max(int(13 - 8 * ratio), 5)
            g = max(int(24 - 16 * ratio), 7)
            b = max(int(48 - 33 * ratio), 15)
            draw.line([(0, y), (W, y)], fill=(r, g, b))
    draw = ImageDraw.Draw(image)
    font_path = media_engine.get_system_font_path()

    topic = story["topic_title"]
    big = story["slides"][0]["big"] if story.get("slides") else topic
    # Two independent measured text regions: no overlap and a 7.5% side safe area.
    safe_width = int(W * 0.85)
    big_font, big_lines = fit_thumbnail_text(
        big, font_path, draw, max_width=safe_width, max_height=170,
        preferred_size=96, min_size=42,
    )
    big_line_height = max(big_font.size, int(big_font.size * 1.12))
    big_y = 78
    for line in big_lines:
        draw.text(
            centered_text_position(draw, line, big_font, W, big_y),
            line, fill="#fbbf24", font=big_font,
        )
        big_y += big_line_height

    title_font, title_lines = fit_thumbnail_text(
        topic, font_path, draw, max_width=safe_width, max_height=max(120, 540 - max(300, big_y + 28)),
        preferred_size=78, min_size=30,
    )
    title_line_height = max(title_font.size, int(title_font.size * 1.16))
    title_y = max(300, big_y + 28)
    for line in title_lines:
        draw.text(
            centered_text_position(draw, line, title_font, W, title_y),
            line, fill="#ffffff", font=title_font,
        )
        title_y += title_line_height
    # 封面固定放貓狗主持人頭像（每日封面同一做法）：左右下角圓形頭像，
    # 標題區已收在 540 上方，不會壓到頭像。
    from PIL import ImageOps
    avatar_size = 150
    avatar_y = H - avatar_size - 24
    for avatar_path, avatar_x in (
        ("cat_single.png", 24),
        ("dog_single.png", W - avatar_size - 24),
    ):
        if not os.path.isfile(avatar_path):
            continue
        with Image.open(avatar_path) as source:
            avatar = ImageOps.fit(source.convert("RGBA"), (avatar_size, avatar_size))
        mask = Image.new("L", (avatar_size, avatar_size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, avatar_size - 1, avatar_size - 1), fill=255)
        avatar.putalpha(mask)
        image.paste(avatar, (avatar_x, avatar_y), avatar)
        draw.ellipse(
            (avatar_x, avatar_y, avatar_x + avatar_size - 1, avatar_y + avatar_size - 1),
            outline="#fbbf24", width=4,
        )
    image.save("story_thumb.jpg", "JPEG", quality=92)
# ── Shorts 直式精華（9:16） ──────────────────────────────
def _short_display_html(text, max_units, max_lines):
    """先依專名斷行，再交給瀏覽器；禁止 anywhere 把最後一個字拆出去。"""
    parts = wrap_short_display_lines(text, max_units, max_lines=max_lines)
    return "<br>".join(html.escape(part) for part in parts)


def _normalize_spoken_key(value):
    """Normalize for duplicate comparison: strip punctuation/whitespace, casefold."""
    return "".join(ch.casefold() for ch in str(value or "") if ch.isalnum())


def dialogue_card_similarity(spoken_text, card_line):
    """Normalized difflib ratio between one spoken turn and one card line (J-R5)."""
    left = _normalize_spoken_key(spoken_text)
    right = _normalize_spoken_key(card_line)
    if not left or not right:
        return 0.0
    return difflib.SequenceMatcher(None, left, right, autojunk=False).ratio()


def dialogue_card_duplicate(spoken_text, card_line, threshold=0.7):
    """True when a spoken turn and a card line say nearly the same thing (J-R5)."""
    return dialogue_card_similarity(spoken_text, card_line) >= threshold


def _short_html(page, reveal_seconds, broll_path=None, coin_context='', *, is_last=False, cta_delay=0.0):
    title_lines = wrap_short_display_lines(page.get("big") or "", 7, max_lines=3)
    title_size = {1: 76, 2: 64, 3: 52}.get(len(title_lines), 52)
    big = _short_display_html(page.get("big") or "", 7, 3)
    kicker = html.escape(str(page.get("kicker") or ("接著看正片" if is_last else "本集重點")))
    coin_context_text = " ".join([str(page.get("big") or ""), " ".join(page.get("lines") or [])])
    coin_badges = build_coin_badges_html(coin_context_text, fallback_text=coin_context)
    dialogue = page.get("dialogue") or []
    spoken_texts = []
    for item in dialogue:
        if isinstance(item, dict):
            spoken_texts.append(str(item.get("text") or ""))
        elif isinstance(item, (list, tuple)) and len(item) > 1:
            spoken_texts.append(str(item[1] or ""))
    visual_lines = []
    for line in dedupe_slide_lines(page.get("big"), page.get("lines") or []):
        # J-R5：口播 vs 卡片去重——任一口播句與任一卡片行正規化相似度
        # ≥0.7 即視為重複，卡片行不畫（燒錄字幕已會把口播句打在畫面上，
        # 再畫一次就是 VERDICT 的「結尾卡第三行重複」）。完全相同是
        # 相似度 1.0 的特例，舊的精確比對由本檢查涵蓋。
        if line.strip() and any(
            dialogue_card_duplicate(spoken, line) for spoken in spoken_texts
        ):
            continue
        visual_lines.append(line)
    line_markup = "".join(
        f'<div class="line">{_short_display_html(ln, 12, 3)}</div>' for ln in visual_lines
    )
    cta_markup = (
        f'<div class="short-cta" style="animation-delay:{max(0.0, float(cta_delay)):.2f}s">'
        f'<strong>{html.escape(SHORT_ENDING_CTA_TEXT)}</strong></div>'
        if is_last else ""
    )
    reveal_json = json.dumps([round(x, 3) for x in reveal_seconds])
    SW, SH = media_engine.SHORT_VIDEO_WIDTH, media_engine.SHORT_VIDEO_HEIGHT
    broll_markup = _broll_background_html(broll_path) if broll_path else ""
    return f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<style>
html,body{{margin:0;width:{SW}px;height:{SH}px;overflow:hidden;background:#05070f;
font-family:"Noto Sans CJK TC","Microsoft JhengHei",sans-serif;}}
.stage{{position:relative;width:100%;height:100%;
background:radial-gradient(120% 90% at 50% 18%,#12305a 0%,#0a1122 42%,#05070f 100%);}}
.stage::before{{content:'';position:absolute;inset:-18%;z-index:1;pointer-events:none;background:radial-gradient(circle at 18% 25%,rgba(56,189,248,.28),transparent 34%),radial-gradient(circle at 82% 76%,rgba(167,139,250,.24),transparent 38%);animation:ambientDrift 7s ease-in-out infinite alternate;}}
@keyframes ambientDrift{{from{{transform:translate3d(-5%,2%,0) scale(1);}}to{{transform:translate3d(5%,-4%,0) scale(1.12);}}}}
.coin-dock{{position:absolute;top:48px;left:0;right:0;z-index:5;display:flex;justify-content:center;gap:18px;align-items:center;}}
.coin-badge{{display:flex;flex-direction:column;align-items:center;gap:5px;color:#fff;font-size:22px;font-weight:900;text-shadow:0 2px 10px rgba(0,0,0,.95);}}
.coin-badge img{{width:94px;height:94px;object-fit:contain;filter:drop-shadow(0 3px 12px rgba(0,0,0,.6));}}
 .broll{{position:absolute;inset:0 0 auto;width:100%;height:47%;object-fit:cover;z-index:2;opacity:1;
animation:none;border-bottom:4px solid rgba(251,191,36,.85);}}
.dark-mask{{display:none;}}
/* H7（Mo 2026-12-12）：視覺與文字分區，不混在一起——視覺只佔上方 47%，
   文字在下方深色區（940px 起），不再疊在影片／照片上面。L-R5：下方
   留 460px（原 360px）給字幕與主持人，資訊卡底緣收到 1460px，燒錄
   字幕（baseline 1560）不再貼著卡片下緣。 */
.copy{{position:absolute;left:52px;right:52px;top:940px;bottom:460px;z-index:4;display:flex;flex-direction:column;justify-content:center;gap:18px;text-align:center;}}
.stage.has-broll .copy{{animation:none !important;}}
@keyframes storyShortBroll{{0%,68%,94%,100%{{opacity:0;}}72%,90%{{opacity:1;}}}}
@keyframes storyShortSlide{{0%,68%,94%,100%{{opacity:1;}}72%,90%{{opacity:0;}}}}
.broll{{opacity:1;animation:none;transition:opacity .65s ease;}}
/* H7：靜幀（照片／圖表）加慢速推鏡，全幅靜幀＋動態，不再用循環影片湊時間。
   --broll-cycle 是本 beat 長度（stage 行內樣式，8–18s）。 */
@keyframes shortStillZoom{{from{{transform:scale(1);}}to{{transform:scale(1.09);}}}}
.broll-image{{animation:shortStillZoom var(--broll-cycle,12s) ease-out forwards;transform-origin:50% 42%;}}
.kicker{{color:#7dd3fc;font-size:28px;font-weight:900;letter-spacing:8px;text-shadow:0 2px 12px rgba(0,0,0,.9);}}
.big{{color:#fbbf24;font-size:{title_size}px;font-weight:900;line-height:1.18;max-width:100%;word-break:keep-all;overflow-wrap:normal;line-break:strict;white-space:normal;
/* H6：Shorts beat 1 黃色標題曾直接壓在溫度計照片的儀表盤上、部分字看不見。
   標題改加深色底板（與 .line 同款），不再裸貼在 B-roll 上。 */
background:rgba(4,12,26,.88);border-radius:18px;padding:18px 24px;box-shadow:0 8px 28px rgba(0,0,0,.45);
text-shadow:0 6px 28px rgba(251,191,36,.55);animation:none !important;opacity:1 !important;transform:none !important;}}
.lines{{display:flex;flex-direction:column;gap:18px;align-items:stretch;}}
.line{{font-size:38px;font-weight:800;color:#f8fafc;opacity:0;visibility:hidden;max-width:100%;min-height:96px;box-sizing:border-box;word-break:keep-all;overflow-wrap:normal;line-break:strict;text-align:left;line-height:1.35;padding:22px 26px 22px 28px;border:1px solid rgba(125,211,252,.4);border-left:8px solid #38bdf8;border-radius:18px;background:rgba(4,12,26,.9);box-shadow:0 16px 36px rgba(0,0,0,.35);
transition:opacity .35s,transform .35s,border-color .35s,box-shadow .35s;}}
.line.active{{opacity:1;visibility:visible;transform:translateY(0);border-left-color:#fbbf24;border-color:rgba(251,191,36,.85);
box-shadow:0 0 32px rgba(251,191,36,.28),0 16px 36px rgba(0,0,0,.4);}}
.line.done{{color:#f8fafc;opacity:1;visibility:visible;transform:none;border-left-color:#38bdf8;}}
.short-cta{{position:relative;z-index:6;display:flex;flex-direction:column;align-items:center;gap:8px;padding:20px 22px;border:2px solid rgba(251,191,36,.9);border-radius:20px;background:rgba(3,10,24,.94);color:#fff;text-align:center;opacity:0;animation:shortCtaIn .45s ease forwards;box-shadow:0 0 36px rgba(251,191,36,.22);}}
.short-cta strong{{font-size:36px;font-weight:900;color:#fbbf24;line-height:1.25;word-break:keep-all;}}
@keyframes shortCtaIn{{to{{opacity:1;transform:translateY(0);}}}}
</style></head><body><div class="stage{' has-broll' if broll_path and os.path.exists(broll_path) else ''}" style="--broll-cycle:{min(18.0, max(8.0, float(reveal_seconds[-1] if reveal_seconds else 18.0))):.3f}s;">{broll_markup}{coin_badges}<div class="copy">
<div class="kicker">{kicker}</div><div class="big">{big}</div><div class="lines">{line_markup}</div>{cta_markup}</div></div>
<script>(function(){{
const nodes=[].slice.call(document.querySelectorAll(".line"));const times={reveal_json};
let start=null;
const broll=document.querySelector(".broll");
if(broll){{
// H7：影片不循環，播完停在最後一幀（不再播完淡出露底色，也不再重播）。
const holdLastFrame=()=>{{broll.pause();}};
broll.addEventListener("ended",holdLastFrame,{{once:true}});
}}
function apply(a){{for(let i=0;i<nodes.length;i++){{nodes[i].classList.remove("active","done");
if(i<a)nodes[i].classList.add("done");else if(i===a)nodes[i].classList.add("active");}}}}
function tick(n){{const t=(n-start)/1000;let a=-1;for(let i=0;i<times.length;i++)if(t>=times[i])a=i;
apply(a);if(a<nodes.length-1)requestAnimationFrame(tick);}}apply(-1);window.startRevealTimeline=()=>{{if(start!==null)return;start=performance.now();requestAnimationFrame(tick);}};}})();
</script></body></html>"""


def _mux_short_story_avatars(video_path, output_path, speaker_intervals, speech_end, subtitle_path=None, reaction_intervals=None):
    """Minimal Story Short 直式版型交由共用主持人合成器處理。"""
    try:
        return _mux_vertical_speaker_avatars(
            video_path, output_path, speaker_intervals, speech_end,
            create_speaker_avatars=media_engine.create_speaker_avatars,
            video_fps=FPS,
            video_crf=media_engine.VIDEO_CRF,
            video_width=media_engine.SHORT_VIDEO_WIDTH,
            video_height=media_engine.SHORT_VIDEO_HEIGHT,
            subtitle_path=subtitle_path,
            reaction_intervals=reaction_intervals,
        )
    except subprocess.CalledProcessError as error:
        print("[Minimal Shorts] 雙主持人頭像合成失敗：")
        print((error.stderr or "")[-3000:])
        raise


def _select_minimal_short_story_pages(all_pages, max_duration=172.0):
    """Select a continuous, complete-page excerpt that leaves room for branding.

    Shorts are a self-contained excerpt, not a compressed copy of the full episode.
    Keep the episode opening when it fits, then add consecutive complete pages.
    The dedicated long-form closing is included only when it fits; otherwise the
    Short ends with its own on-screen CTA and shared silent brand outro. Never
    truncate narration or skip over an oversized page after the excerpt begins.
    """
    if not all_pages:
        raise RuntimeError("[Minimal Shorts] 沒有可用的故事頁面。")

    limit = float(max_duration)
    opening = all_pages[0]
    closing = all_pages[-1] if len(all_pages) > 1 else None
    middle_pages = all_pages[1:-1] if closing is not None else all_pages[1:]
    selected = []
    selected_duration = 0.0
    next_middle_index = 0

    opening_duration = float(opening["dur"])
    if opening_duration <= limit + 0.001:
        selected.append(opening)
        selected_duration = opening_duration
    else:
        # If the long-form opening is itself too long, start at the first complete
        # body page that fits. This is still a contiguous excerpt from that point.
        for index, page in enumerate(middle_pages):
            duration = float(page["dur"])
            if duration <= limit + 0.001:
                selected.append(page)
                selected_duration = duration
                next_middle_index = index + 1
                break

    if not selected:
        raise RuntimeError(
            f"[Minimal Shorts] 找不到可完整容納於 {limit:.0f}s 的單一旁白段落；"
            "Shorts 略過，不截斷語音。"
        )

    # When the opening was selected, begin with the first body page. When a later
    # body page was selected as the excerpt start, continue immediately after it.
    if selected[0] is opening:
        next_middle_index = 0
    for page in middle_pages[next_middle_index:]:
        duration = float(page["dur"])
        if selected_duration + duration > limit + 0.001:
            break
        selected.append(page)
        selected_duration += duration

    # The full long-form closing is optional; the Shorts CTA/outro remains complete
    # even when this dedicated closing narration cannot fit.
    if closing is not None and selected_duration + float(closing["dur"]) <= limit + 0.001:
        selected.append(closing)
    return selected


def _short_sentence(text, limit=42):
    """把重點收成一句順口的摘要，不在詞中間硬切。"""
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip("，。；、 ")
    if not cleaned:
        return ""
    if len(cleaned) > limit:
        cut = cleaned[:limit]
        for mark in ("。", "！", "？", "，", "、", "；"):
            position = cut.rfind(mark)
            if position >= 12:
                cut = cut[:position]
                break
        cleaned = cut.rstrip("，、；：")
    if cleaned[-1:] not in "。！？":
        cleaned += "。"
    return cleaned


def _story_short_claims(story, pages):
    titles, claims = [], []
    for slide in list((story or {}).get("slides") or []):
        big = re.sub(r"\s+", "", str(slide.get("big") or "")).strip()
        if big and big not in titles:
            titles.append(big)
        for line in slide.get("lines") or []:
            claim = re.sub(r"\s+", " ", str(line or "")).strip()
            if claim and claim not in claims:
                claims.append(claim)
    if not titles or not claims:
        for page in pages or []:
            payload = page.get("page") or {}
            big = re.sub(r"\s+", "", str(payload.get("big") or "")).strip()
            if big and big not in titles:
                titles.append(big)
            for line in payload.get("lines") or []:
                claim = re.sub(r"\s+", " ", str(line or "")).strip()
                if claim and claim not in claims:
                    claims.append(claim)
    topic = re.sub(r"\s+", "", str((story or {}).get("topic_title") or "")).strip()
    return topic, titles, claims


STORY_SHORT_CTA_DIALOGUE = (
    ("女", "想看完整推演，請觀看今天這集正片。"),
    # J-R5：舊男聲句「證據、限制和後續都在正片。回到頻道，把完整版看完。」
    # 與結尾卡第一行「證據、限制與推演都在正片」近乎重複——燒錄字幕打在
    # 卡片下方，畫面第三行與第一行重複。改為不重述卡片的說法，保留
    # 「回到頻道」行動呼籲；卡片行不改。
    ("男", "想看我是怎麼算出來的？回到頻道，把完整版看完。"),
)


# I6：結尾卡 CTA——舊文案「觀看正片完整版・追蹤訂閱《幣看深潛》」與上一行
# 「回到頻道觀看這集完整版」重複「觀看…完整版」。H 輪幀 s_0010 證實
# 《》內是節目名《幣看深潛》（正確，不是集名、不是錯置），CTA 只留訂閱動作，
# 「看完整版」由上一行承擔。
SHORT_ENDING_CTA_TEXT = "追蹤訂閱《幣看深潛》"


def compose_story_short_dialogue(story, pages, *, char_budget=220):
    """把整集收成一段順的雙人摘要，而不是從長片中間截一段。"""
    topic, titles, claims = _story_short_claims(story, pages)
    hook = titles[0] if titles else (topic or "這集的核心問題")
    lines = []

    def add(role, text):
        sentence = _short_sentence(text, 42)
        if not sentence:
            return False
        used = sum(len(item[1]) for item in lines)
        if used + len(sentence) > int(char_budget):
            return False
        lines.append((role, sentence))
        return True

    add("男", f"今天只記一件事，{hook}")
    if topic and topic != hook:
        add("女", f"正片要一起回答的是，{topic}")
    else:
        add("女", "先看畫面上的證據，再判斷這件事現在重不重要")
    role = "男"
    endings = ("這是要拆開的矛盾", "先別說成已經發生", "還要看證據夠不夠")
    for index, claim in enumerate(claims):
        # 口播多一個收束，畫面卡才不會被當成同一句字幕而藏起來。
        spoken = f"{claim.rstrip('。！？')}，{endings[index % len(endings)]}"
        if not add(role, spoken):
            break
        role = "女" if role == "男" else "男"
        if len(lines) >= 6:
            break
    for filler in (
        "先把矛盾講清楚，再決定這件事現在要不要行動",
        "短片只留結論，過程和反證都留在今天的正片",
        "威脅要看的是準備時間，不是今天已經被破解",
        "簽章、演算法和量子電腦的門檻要放在一起看",
    ):
        if sum(len(item[1]) for item in lines) >= 200:
            break
        if not add(role, filler):
            break
        role = "女" if role == "男" else "男"
    roles = {item[0] for item in lines}
    if "女" not in roles:
        add("女", "先把證據看完，再決定這件事重不重要")
    if "男" not in roles:
        add("男", "今天先記住這個矛盾")
    return lines


def build_story_short_scenes(story, pages, *, char_budget=220):
    """重點摘要畫面，最後一景固定是約 10 秒的正片引導。"""
    dialogue = compose_story_short_dialogue(story, pages, char_budget=char_budget)
    topic, titles, claims = _story_short_claims(story, pages)
    hook = titles[0] if titles else (topic or "這集重點")
    source_query = ""
    if pages:
        payload = pages[0].get("page") or {}
        source_query = str(payload.get("visual_query") or payload.get("broll_query") or "")
    groups = [dialogue[index:index + 2] for index in range(0, len(dialogue), 2)]
    if not groups:
        groups = [[("男", "今天先記住這個矛盾。")]]
    scenes = []
    for index, group in enumerate(groups):
        card = claims[index] if index < len(claims) else ""
        title = hook if index == 0 else (titles[index] if index < len(titles) else hook)
        beat_page = {
            "big": title,
            "lines": [card] if card else [],
            "dialogue": group,
            "kicker": "本集重點",
        }
        # I6：每 beat 用自己的口播／標題衍生 visual_query，不共用 S1 的
        # 溫度計 query；衍生不到（例如只講抽象判斷的 beat）才退回整集
        # 主題 query。搜尋與稽核都用這條 query，K 線 beat 才不會被拿
        # 溫度計 query 打 0.1399（H 輪 production_qa_report segment 3）。
        beat_query = _resolve_story_broll_query(beat_page)
        beat_page["visual_query"] = beat_query or source_query
        scenes.append({
            "is_cta": False,
            "dialogue": group,
            "page": beat_page,
        })
    scenes.append({
        "is_cta": True,
        "dialogue": list(STORY_SHORT_CTA_DIALOGUE),
        "page": {
            "big": "想看完整分析？",
            "lines": ["證據、限制與推演都在正片", "回到頻道觀看這集完整版"],
            "dialogue": list(STORY_SHORT_CTA_DIALOGUE),
            "visual_query": source_query,
            "kicker": "接著看正片",
        },
    })
    return scenes


def assign_story_short_timing(scenes, segment_durations, *, cta_seconds=SHORT_CTA_SECONDS):
    """依實際口播秒數排摘要；正片引導不足 10 秒時補靜音，不裁語音。"""
    durations = [float(item) for item in segment_durations]
    flat = [line for scene in scenes for line in scene["dialogue"]]
    if len(durations) != len(flat):
        raise RuntimeError(
            f"[Minimal Shorts] 摘要句數 {len(flat)} 與音檔 {len(durations)} 不一致。"
        )
    clock = 0.0
    index = 0
    pages = []
    subtitles = []
    speakers = {"F": [], "M": []}
    narration = []
    for scene in scenes:
        start = clock
        reveal = []
        indexes = []
        for role, text in scene["dialogue"]:
            dur = durations[index]
            if dur != dur or dur <= 0:
                raise RuntimeError(f"[Minimal Shorts] 摘要第 {index + 1} 句沒有有效秒數。")
            reveal.append(round(clock - start, 3))
            end = clock + dur
            subtitles.append((round(clock, 3), round(end, 3), text))
            append_speaker_interval(speakers, role, clock, end)
            narration.append({
                "segment": index + 1,
                "speaker": role,
                "start_seconds": round(clock, 3),
                "end_seconds": round(end, 3),
                "text": text,
            })
            indexes.append(index)
            clock += dur
            index += 1
        scene_dur = clock - start
        pad = 0.0
        if scene.get("is_cta"):
            target = max(scene_dur, float(cta_seconds))
            pad = target - scene_dur
            clock += pad
            scene_dur = target
        pages.append({
            "dur": round(scene_dur, 3),
            "start": round(start, 3),
            "reveal": reveal or [0.0],
            "page": scene["page"],
            "is_cta": bool(scene.get("is_cta")),
            "segment_indexes": indexes,
            "pad_seconds": round(pad, 3),
        })
    return {
        "pages": pages,
        "subtitle_events": subtitles,
        "speaker_intervals": speakers,
        "narration_segments": narration,
        "total": round(clock, 3),
    }


def _probe_short_media_duration_seconds(path):
    """ffprobe 讀媒體時長（秒）；讀不到回傳 None（呼叫端視為不適用）。"""
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", str(path),
            ],
            check=True, capture_output=True, text=True, timeout=20,
        )
        return float((result.stdout or "").strip())
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return None


def _is_short_video_path(path):
    return str(path or "").lower().endswith((".mp4", ".mov", ".m4v", ".webm", ".mkv"))


def render_short_story(story, main_result, production_core=None):
    production_core = production_core or ProductionCore(
        "minimal_story", broll_engine=broll_engine
    )
    # P 輪：Shorts 也走本地素材模式（Mo 常駐規則）。之前只有主片迴圈檢查
    # local_materials_only()，Shorts 兩處 Pixabay 呼叫是無條件的——O 輪
    # 毒素材（旅遊網站、加油站）就是從這裡進 Shorts 的。本地模式下不搜
    # 尋、不下載，缺素材直接用原生動態背景。
    from media.pinned_video_library import local_materials_only as _short_local_materials_only
    _short_local_only = _short_local_materials_only()
    if _short_local_only:
        print("[Minimal Shorts] 本地素材模式：不對外搜尋 B-roll／照片，缺素材用原生動態背景。")
    short_broll_scope = production_core.begin_broll_output("short")
    W, H = media_engine.SHORT_VIDEO_WIDTH, media_engine.SHORT_VIDEO_HEIGHT
    all_pages = main_result["pages"]
    # 成片約 60 秒：重點摘要 + 最後 10 秒正片引導 + 3 秒無聲品牌片尾。
    # 不再把長片前段連著截到將近 3 分鐘。
    content_budget = short_highlight_budget(outro_seconds=SHORT_OUTRO_DURATION)
    scenes = build_story_short_scenes(story, all_pages, char_budget=220)
    flat_dialogue = [line for scene in scenes for line in scene["dialogue"]]
    segments = synth_dialogues(flat_dialogue, "story_short_line", production_core)
    prepared = assign_story_short_timing(
        scenes, [float(segment[3]) for segment in segments], cta_seconds=SHORT_CTA_SECONDS,
    )
    content_seconds = sum(
        float(page["dur"]) - float(page.get("pad_seconds") or 0.0)
        for page in prepared["pages"]
        if not page.get("is_cta")
    )
    if content_seconds > content_budget + 12:
        raise RuntimeError(
            f"[Minimal Shorts] 重點摘要口播 {content_seconds:.1f}s，"
            f"超過約 {content_budget:.0f}s 的精華預算；拒絕截斷語音，也拒絕輸出超時 Shorts。"
        )
    short_pages = []
    for index, page in enumerate(prepared["pages"]):
        files = [segments[item][1] for item in page["segment_indexes"]]
        audio_path = f"story_short_scene_{index}.mp3"
        pad = float(page.get("pad_seconds") or 0.0)
        if len(files) == 1 and pad <= 0.05:
            audio_path = files[0]
        else:
            concat_audio(files, audio_path, production_core)
            if pad > 0.05:
                padded = f"story_short_scene_{index}_padded.mp3"
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-i", audio_path,
                        "-af", f"apad=whole_dur={float(page['dur']):.3f}",
                        "-t", f"{float(page['dur']):.3f}",
                        "-c:a", "libmp3lame", "-q:a", "2", padded,
                    ],
                    check=True,
                )
                audio_path = padded
        page["audio"] = audio_path
        short_pages.append(page)
    short_total = float(prepared["total"])
    selected_titles = [
        str(item.get("page", {}).get("big", f"第 {index + 1} 景"))
        for index, item in enumerate(short_pages)
    ]
    print(
        f"[Minimal Shorts] 重點摘要 {content_seconds:.1f}s，"
        f"最後 {SHORT_CTA_SECONDS:.0f}s 引導觀看正片，"
        f"加上 {SHORT_OUTRO_DURATION:.0f}s 品牌片尾後約 {short_total + SHORT_OUTRO_DURATION:.0f}s："
        f"{selected_titles}"
    )
    remaining = short_total
    clip_durations = []
    for item in short_pages:
        clip_duration = min(item["dur"], max(0.0, remaining))
        clip_durations.append(clip_duration)
        remaining -= clip_duration
    # Shorts still use the existing vertical HTML renderer; Revideo currently
    # replaces the shared 16:9 scene renderer only.
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage",
                  "--autoplay-policy=no-user-gesture-required"],
        )
        try:
            clips = []
            rendered_clip_durations = []
            short_visual_timeline = []
            short_visual_cursor = 0.0
            for i, item in enumerate(short_pages):
                clip_duration = clip_durations[i]
                if clip_duration <= 0:
                    continue
                # 每頁 Shorts 優先使用新直式實景素材；外部素材失敗時改用原生動態底圖。
                short_broll_query = []
                short_query_is_authored = False
                short_broll_is_pinned_reel = False
                try:
                    authored_short_query = str(
                        item["page"].get("visual_query")
                        or item["page"].get("broll_query") or ""
                    ).strip()
                    # Use the same title/narration consistency gate as the horizontal
                    # Mini Story. A specific-looking but off-topic AI query must not
                    # bypass the main-video B-roll validation in Shorts.
                    short_broll_query = _resolve_story_broll_query(item["page"])
                    short_query_is_authored = bool(
                        authored_short_query
                        and short_broll_query == authored_short_query
                    )
                    print("[Minimal Shorts B-roll Query QA] " + json.dumps({
                        "page": i + 1,
                        "query_origin": "authored_scene" if short_query_is_authored else "deterministic_fallback",
                        "query": short_broll_query,
                    }, ensure_ascii=False))
                    if _short_local_only:
                        # Q-R4：本地素材模式不對外搜尋，但 Shorts 不能零素材——
                        # 用已驗證的釘選影片串成覆蓋整段的背景捲軸（各用一次、
                        # 不循環）；捲軸建不出來才退回原生動態背景，不炸 Shorts。
                        from media.pinned_video_library import (
                            SHORTS_PINNED_REELS as _shorts_reels,
                        )
                        from media.pinned_video_library import (
                            build_shorts_pinned_reel as _build_shorts_reel,
                        )

                        _reel_clips = (
                            _shorts_reels[i] if i < len(_shorts_reels) else ()
                        )
                        short_broll_path = _build_shorts_reel(
                            _reel_clips, clip_duration,
                            f"story_short_reel_{i}.mp4",
                        )
                        short_broll_is_pinned_reel = bool(short_broll_path)
                        if short_broll_path:
                            print(
                                f"[Minimal Shorts Q-R4] 第 {i + 1} 段釘選背景捲軸："
                                f"{short_broll_path}"
                            )
                        else:
                            print(
                                f"[Minimal Shorts] 第 {i + 1} 段本地素材模式："
                                "釘選捲軸不足，改用原生動態背景。"
                            )
                    else:
                        short_broll_path = production_core.resolve_scene_asset(
                            short_broll_query, clip_duration,
                            orientation=broll_engine.VERTICAL,
                            clip_seconds=4.0, max_clips=4,
                            context=f"Minimal Shorts S{i + 1}",
                            cache_success=True,
                            explicit_scenes=short_query_is_authored,
                            source_text=_page_source_text(item["page"]),
                            # F3：直式取不到時改取主片橫式素材（同一套編輯器＋
                            # CLIP 檢驗），Shorts 以 object-fit: cover 裁切顯示；
                            # 備援方向的素材不寫進直式快取，見 resolve_scene_asset。
                            fallback_orientation=broll_engine.HORIZONTAL,
                        )
                    short_broll_fallback = bool(
                        short_broll_path
                        and production_core.last_asset_fallback_orientation
                    )
                except Exception as error:
                    print(f"[Minimal Shorts] 第 {i + 1} 段 Pixabay 搜尋失敗，改用動態背景：{error}")
                    short_broll_path = None
                    short_broll_fallback = False
                if not short_broll_path:
                    print(
                        f"[Minimal Shorts] 第 {i + 1} 段直式與橫式備援都沒有可用素材，"
                        "改用原生動態背景。"
                    )
                if not short_broll_path or not os.path.isfile(short_broll_path):
                    short_broll_path = None
                    print(
                        f"[Minimal Shorts] 第 {i + 1} 段沒有通過相關性檢查的背景影片，"
                        "改用原生動態背景；不以無關素材補位，也不因此中止整支 Shorts。"
                    )
                # H7（Mo 2026-12-12）：Shorts 背景影片必須蓋滿本 beat，否則不要
                # 拿 8 秒短片循環湊滿時間（量額溫影片一直重播就是這樣來的）。
                # 蓋不滿時改用照片動態推鏡：單張已驗證照片、整段長度、不循環；
                # 照片也取不到才用原生動態背景。
                if short_broll_path and _is_short_video_path(short_broll_path):
                    short_video_seconds = _probe_short_media_duration_seconds(short_broll_path)
                    if short_video_seconds is None or short_video_seconds < clip_duration - 0.5:
                        print(
                            f"[Minimal Shorts] 第 {i + 1} 段影片只有 "
                            f"{short_video_seconds if short_video_seconds is not None else '未知'}s、"
                            f"蓋不滿 {clip_duration:.1f}s，改用照片動態推鏡，不循環短片。"
                        )
                        image_reel_path = None
                        if _short_local_only:
                            # P 輪：本地素材模式不對外搜尋照片，改用原生動態背景。
                            print(
                                f"[Minimal Shorts] 第 {i + 1} 段本地素材模式：不對外搜尋照片，"
                                "改用原生動態背景。"
                            )
                        else:
                            try:
                                image_reel_path = production_core.broll_engine.fetch_pixabay_image_reel(
                                    short_broll_query, clip_duration,
                                    orientation=broll_engine.VERTICAL,
                                    image_types=("photo",), motion="slow_zoom_in",
                                    explicit_scenes=short_query_is_authored,
                                    source_text=_page_source_text(item["page"]),
                                )
                            except Exception as error:
                                print(f"[Minimal Shorts] 第 {i + 1} 段照片動態推鏡失敗，改用原生動態背景：{error}")
                        short_broll_path = (
                            image_reel_path
                            if image_reel_path and os.path.isfile(image_reel_path)
                            else None
                        )
                        short_broll_fallback = False
                page_text = " ".join(
                    [str(item["page"].get("big") or story.get("topic_title", ""))]
                    + [str(value) for value in (item["page"].get("lines") or [])]
                    + [str(group[1]) for group in (item["page"].get("dialogue") or []) if len(group) > 1]
                )
                short_visual_timeline.append({
                    "segment": i + 1,
                    "start_seconds": round(short_visual_cursor, 3),
                    "end_seconds": round(short_visual_cursor + clip_duration, 3),
                    "duration_seconds": round(clip_duration, 3),
                    "orientation": "vertical",
                    "source": (
                        "pixabay_horizontal_crop" if short_broll_fallback
                        else "pinned_video_reel" if short_broll_is_pinned_reel
                        else "Pixabay" if short_broll_path else "native_fallback"
                    ),
                    "query": " ".join(short_broll_query) if isinstance(short_broll_query, list) else str(short_broll_query or ""),
                    "query_origin": "authored_scene" if short_query_is_authored else "deterministic_fallback",
                    "title": str(item["page"].get("big") or story.get("topic_title", "")),
                    "slide_text": page_text,
                    "layout": "short_story",
                })
                short_visual_cursor += clip_duration
                doc = _short_html(item["page"], item["reveal"], short_broll_path, coin_context=story.get("topic_title", ""), is_last=bool(item.get("is_cta")), cta_delay=0.15 if item.get("is_cta") else 0.0)
                out = f"story_short_p{i}.mp4"
                rec_sec = clip_duration + 0.4
                with BrowserVideoCapture(
                    browser,
                    viewport={"width": W, "height": H},
                    device_scale_factor=1,
                    record_video_size={"width": W, "height": H},
                    prefix="mini_short_scene_",
                ) as capture:
                    page = capture.page
                    page.set_content(doc, wait_until="load")
                    page.evaluate("() => document.fonts.ready.then(() => true)")
                    page.wait_for_function(
                        "() => { const v = document.querySelector('.broll'); "
                        "return !v || (v.readyState >= 2 && v.videoWidth > 0); }",
                        timeout=20000,
                    )
                    page.evaluate(
                        "() => { const v = document.querySelector('.broll'); "
                        "if (v) v.play(); if (window.startRevealTimeline) window.startRevealTimeline(); }"
                    )
                    page.wait_for_timeout(max(1, round(rec_sec * 1000)))
                    recording_path = capture.close()
                    # 白閃修復：Playwright 錄影從 context 建立起算，開頭含
                    # about:blank 白底前導；從 t=0 截取會把白幀留在每頁開頭。
                    # 與主片投影片同法：探測錄影實際長度、把 trim 錨定在錄影尾端。
                    short_capture_offset = _capture_offset_from_recording_duration(
                        _probe_recording_duration(recording_path), rec_sec, 1.0
                    )
                    subprocess.run(
                        [
                            "ffmpeg", "-y", "-i", recording_path,
                            "-vf", f"fps={FPS},scale={W}:{H}:flags=lanczos,"
                                   f"trim=start={short_capture_offset:.4f}:duration={rec_sec:.4f},setpts=PTS-STARTPTS,format=yuv420p",
                            "-t", f"{clip_duration:.4f}", "-an", "-r", str(FPS),
                            "-c:v", "libx264", "-preset", "medium",
                            "-crf", media_engine.VIDEO_CRF, "-pix_fmt", "yuv420p", out,
                        ],
                        check=True,
                    )
                clips.append(out)
                rendered_clip_durations.append(float(clip_duration))

            broll_stats = production_core.get_broll_stats(short_broll_scope)[broll_engine.VERTICAL]
            if os.environ.get("PIXABAY_API_KEY", "").strip():
                coverage = (
                    broll_stats["success"] / broll_stats["requested"]
                    if broll_stats["requested"] else 0.0
                )
                print(
                    f"[Minimal] Shorts Pixabay 覆蓋率：{broll_stats['success']}/"
                    f"{broll_stats['requested']}（{coverage:.0%}）"
                )
                min_coverage = float(os.environ.get("PIXABAY_MIN_COVERAGE", "0.5"))
                if coverage < min_coverage:
                    print(
                        f"[Minimal] Shorts Pixabay 覆蓋率 {coverage:.0%}，"
                        f"低於參考值 {min_coverage:.0%}；保留已取得素材，其餘使用動態背景，"
                        "不因可選 B-Roll 覆蓋率中止影片製作。"
                    )
            else:
                print("[Minimal] 未設定 Pixabay API Key，Shorts 將使用預設動態底圖。")
        finally:
            browser.close()

    short_audio_full = concat_audio([p["audio"] for p in short_pages], "story_short_audio_full.mp3", production_core)
    short_audio = "story_short_audio.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-i", short_audio_full, "-t", f"{short_total:.4f}",
         "-c:a", "libmp3lame", "-q:a", "2", short_audio],
        check=True,
    )
    # Q-R3：Shorts 響度正規化至 −14 LUFS，走主片同級 loudnorm 鏈。
    # P 輪 Shorts −19.5 LUFS：Shorts 混音鏈從未跑 loudnorm（只有主片的
    # mix_voice_with_bed 會正規化），O 輪又沒量 Shorts 響度，所以一路
    # 沒人發現。normalize_audio_loudness 是共用模組（media/audio.py），
    # 兩段式 EBU R128＋硬 true-peak 上限，與主片同一標準。
    from media.audio import normalize_audio_loudness as _normalize_shorts_loudness

    _shorts_loudness = _normalize_shorts_loudness(short_audio)
    if _shorts_loudness is None:
        print("[Minimal Shorts Q-R3] 無法量測 Shorts 音訊響度，保留未正規化音訊。")
    else:
        print(f"[Minimal Shorts Q-R3] Shorts 音訊正規化後 {_shorts_loudness:.2f} LUFS（目標 −14 LUFS）。")
    list_name = "story_short_concat.txt"
    short_clip_entries = [
        (clip_path, clip_duration)
        for clip_path, clip_duration in zip(clips, rendered_clip_durations)
    ]
    assemble_episode_segments(
        short_clip_entries,
        list_name,
        "story_short_base.mp4",
        label="Mini Story Shorts",
    )
    # 字幕與主持人跟著摘要口播，不再把長片其中一段字幕搬過來。
    short_subtitle_events = list(prepared["subtitle_events"])
    short_narration_segments = list(prepared["narration_segments"])
    short_speaker_intervals = prepared["speaker_intervals"]
    if abs(float(prepared["total"]) - short_total) > 0.05:
        raise RuntimeError(
            f"[Minimal Shorts] 時間軸不一致：timeline={float(prepared['total']):.3f}s，"
            f"expected={short_total:.3f}s"
        )
    if not short_subtitle_events:
        raise RuntimeError("[Minimal Shorts] 沒有可用的旁白字幕事件，停止輸出無字幕短影音。")
    short_ass_path = build_ass(
        short_subtitle_events, "story_short_subs.ass",
        main_width=W, main_height=H, font_size=64,
        max_width=W - 200, margin_v=18, max_lines=1,
        baseline_y=mini_story_shorts_subtitle_baseline_y(H),
    )
    _ensure_nonempty_file(short_ass_path, "Shorts 字幕檔")
    mux_video_audio(
        "story_short_base.mp4", short_audio, "story_short.mp4",
        fps=FPS,
        crf=media_engine.VIDEO_CRF,
        preset="medium",
        audio_bitrate="192k",
        movflags="+faststart",
        expected_duration=short_total,
        tolerance=0.5,
    )
    print(f"[Minimal Shorts] 已燒錄同步字幕：{len(short_subtitle_events)} 個語音區間。")
    short_reactions = production_core.schedule_reactions(
        short_subtitle_events,
        short_speaker_intervals,
        "story_short_host_reactions.json",
        report_pipeline="minimal_story_short",
    )
    _mux_short_story_avatars(
        "story_short.mp4", "story_short_avatars.mp4",
        short_speaker_intervals, short_total,
        subtitle_path=short_ass_path,
        reaction_intervals=short_reactions,
    )
    os.replace("story_short_avatars.mp4", "story_short.mp4")

    # 與 Daily Shorts 共用同一個直式輸出驗收、靜音品牌片尾及最終尺寸檢查。
    short_finalization = finalize_short_output(
        production_core,
        narration_video_path="story_short.mp4",
        output_path="story_short.mp4",
        normalized_path="story_short_normalized.mp4",
        outro_path="story_short_outro.mp4",
        concat_manifest_path="story_short_final_concat.txt",
        combined_path="story_short_with_outro.mp4",
        narration_duration=short_total,
        label="Minimal Story Shorts",
        get_system_font_path=media_engine.get_system_font_path,
        width=media_engine.SHORT_VIDEO_WIDTH,
        height=media_engine.SHORT_VIDEO_HEIGHT,
        fps=FPS,
        crf=media_engine.VIDEO_CRF,
        outro_duration=SHORT_OUTRO_DURATION,
        narration_tolerance=0.5,
        final_tolerance=1.25,
    )
    short_outro_path = short_finalization["outro_path"]
    short_final_duration = short_finalization["expected_duration"]
    verified_short_duration = short_finalization["verified_duration"]
    print(
        f"[Minimal] Shorts 完成並通過影音驗收：{verified_short_duration:.2f}s "
        f"（旁白 {short_total:.2f}s＋無音樂共用片尾 {SHORT_OUTRO_DURATION:.1f}s）"
    )
    # Shorts 字幕軌：與主片相同，把 .ass 混流進 mp4（mov_text）。
    short_subtitle_mux = embed_subtitle_track("story_short.mp4", short_ass_path)
    if short_subtitle_mux["status"] != "ok":
        raise RuntimeError(f"Shorts 字幕混流失敗：{short_subtitle_mux.get('reason')}")
    print(
        f"[Minimal] Shorts 字幕已混流進 mp4：{short_subtitle_mux['event_count']} 個事件，"
        f"{short_subtitle_mux['embedded_stream_count']} 條 mov_text 軌"
    )
    # 與主片相同：字幕混流原地改寫 mp4，finalize_short_output 登記的驗收紀錄
    # 隨即失效；混流後重新 ffprobe 驗證並登記，否則 render_optional_output
    # 的 validate 會因「Validated output changed after acceptance」而失敗。
    short_muxed_duration = production_core.validate_output(
        "story_short.mp4", "Minimal Story Shorts",
        expected_duration=short_final_duration, tolerance=1.25,
        expected_dimensions=(int(W), int(H)),
    )
    # Q-R3：成片響度驗收——3 秒無聲品牌片尾會把整體響度往下拉一點
    # （約 0.2–0.3 LU），仍須在 −14±1 LUFS 內；超標就硬失敗，不要等
    # 驗收才發現 Shorts 比主片安靜 5.5 LU。量測失敗時不擋成片（由驗收複量）。
    from media.audio import (
        LOUDNESS_TOLERANCE_LUFS as _SHORTS_LOUDNESS_TOLERANCE,
        TARGET_LOUDNESS_LUFS as _SHORTS_TARGET_LUFS,
        measure_audio_loudness as _measure_shorts_loudness,
    )

    _shorts_final_loudness = _measure_shorts_loudness("story_short.mp4")
    if _shorts_final_loudness.get("status") == "ok":
        _final_lufs = _shorts_final_loudness["integrated_loudness_lufs"]
        print(
            f"[Minimal Shorts Q-R3] 成片響度 {_final_lufs:.2f} LUFS，"
            f"true peak {_shorts_final_loudness['true_peak_dbfs']:.2f} dBTP。"
        )
        if abs(_final_lufs - _SHORTS_TARGET_LUFS) > _SHORTS_LOUDNESS_TOLERANCE:
            raise RuntimeError(
                f"[Minimal Shorts Q-R3] 成片響度 {_final_lufs:.2f} LUFS 超出 −14±1 LUFS，"
                "拒絕輸出過安靜／過大聲的 Shorts。"
            )
    else:
        print(
            "[Minimal Shorts Q-R3] 成片響度量測失敗（"
            f"{_shorts_final_loudness.get('reason')}），保留成片、由驗收複量。"
        )
    production_core.write_broll_output_report(
        "story_short_broll_manifest.json",
        scope=short_broll_scope,
        timeline=short_visual_timeline,
        extra={
            "output_path": "story_short.mp4",
            "brand_outro": {
                "path": short_outro_path,
                "duration_seconds": SHORT_OUTRO_DURATION,
                "music": False,
            },
            "subtitle_timeline": short_subtitle_events,
            "narration_segments": short_narration_segments,
            "subtitle_window": {"start_seconds": 0.0, "end_seconds": round(short_total, 3)},
            "subtitle_safe_area": {
                "baseline_y": mini_story_shorts_subtitle_baseline_y(H),
                "baseline_ratio": MINI_STORY_SHORTS_SUBTITLE_BASELINE_RATIO,
            },
        },
    )
    # J-R1：Shorts manifest 同樣過否決攔截。
    _intercept_vetoed_manifest_assets("story_short_broll_manifest.json")
    # P2-5：回傳字幕混流後 ffprobe 實測的最終成片長度，不要回傳旁白秒數。
    # O 輪 short_title 寫「48 秒精華」，成片實際 51.64 秒——舊回傳值是
    # 旁白秒數（48.64s），不含 3 秒品牌片尾；main() 拿它當成片長度寫標題
    # 就對不上。回傳實測最終長度，標題再用 round() 取整。
    return float(short_muxed_duration)
# ── Metadata ─────────────────────────────────────────────
def _broll_attribution_text(production_core=None):
    """相容入口：授權標註仍由共用 ProductionCore 取得素材清單。"""
    core = production_core or ProductionCore("minimal_story", broll_engine=broll_engine)
    return format_broll_attribution(core.get_broll_manifest())



def write_story_editorial_audit(story):
    """Record mascot catchphrase candidates and actual two-host banter."""
    dialogue_items = []
    for role, spoken in (story.get("opening") or []):
        dialogue_items.append((role, str(spoken)))
    for slide in (story.get("slides") or []):
        for role, spoken in (slide.get("dialogue") or []):
            dialogue_items.append((role, str(spoken)))
    for role, spoken in (story.get("closing") or []):
        dialogue_items.append((role, str(spoken)))

    all_spoken = "\n".join(text for _role, text in dialogue_items)
    used = [phrase for phrase in STORY_CATCHPHRASE_CANDIDATES if phrase in all_spoken]
    mascot_metrics = _mascot_banter_metrics(story)
    payload = {
        "candidate_phrases": STORY_CATCHPHRASE_CANDIDATES,
        "used_candidate_phrases": used,
        "dialogue_count": len(dialogue_items),
        "speaker_dialogue_count": {
            "以太喵": sum(1 for role, _text in dialogue_items if role == "女"),
            "比特汪": sum(1 for role, _text in dialogue_items if role == "男"),
        },
        "mascot_expression_count": mascot_metrics["mascot_moment_count"],
        "mascot_moment_count": mascot_metrics["mascot_moment_count"],
        "banter_exchange_count": mascot_metrics["banter_exchange_count"],
        "structured_mascot_moment_count": mascot_metrics.get("structured_mascot_moment_count", 0),
        "structured_banter_exchange_count": mascot_metrics.get("structured_banter_exchange_count", 0),
        "mascot_banter_lines": mascot_metrics["mascot_banter_lines"],
        "mascot_editorial_status": (
            "pass"
            if mascot_metrics["mascot_moment_count"] >= 3
            and mascot_metrics["banter_exchange_count"] >= 2
            else "review_required"
        ),
    }
    with open("story_editorial_audit.json", "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print("[Minimal] 主持人角色梗驗收：" + json.dumps(payload, ensure_ascii=False))
    return payload


def write_metadata(story, main_result, production_core=None):
    lines = [f"【幣圈小故事】{story['yt_title']}\n", "本集核心看點："]
    for slide in story["slides"][:3]:
        head = slide["lines"][0] if slide["lines"] else ""
        lines.append(f"• {slide['big']}｜{head}")
    lines.append("")
    lines.append("⏱️ 章節（依實際語音秒數）")
    cursor = float(main_result.get("intro_duration_seconds", 15.0))
    # YouTube chapters must begin at 00:00; the first story page follows the intro.
    chapter_lines = ["00:00 主題動畫片頭"]
    lines.append("00:00 主題動畫片頭")
    previous_label = None
    for item in main_result["pages"]:
        label = item["page"]["big"] or "開場"
        m, s = divmod(int(cursor), 60)
        # M-R5：切分後的 beat 共用同一大標，連續重複的章節合併為一章
        #（L 輪 50 章裡「先分清楚」×6、「2個市值」×8、「冷熱區間」×6）。
        if label != previous_label:
            chapter_lines.append(f"{m:02d}:{s:02d} {label}")
            lines.append(f"{m:02d}:{s:02d} {label}")
            previous_label = label
        cursor += item["dur"]
    lines.append("")
    lines.append("免責聲明：本節目為市場資訊分享，不構成任何投資建議。加密貨幣波動劇烈，請審慎評估風險。")
    lines.append(coin_icon_credit())
    credits = _broll_attribution_text(production_core)
    if credits:
        lines.append(credits)
    bgm_credit = bgm_attribution_text()
    if bgm_credit:
        lines.append(bgm_credit.strip())
    with open("story_metadata.txt", "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print("[Minimal] Metadata 完成：story_metadata.txt")
    return chapter_lines


# ── 主流程 ───────────────────────────────────────────────
def _materialize_mini_story_pixabay_assets(story, episode_id):
    """Download only explicitly selected Pixabay clips to an ephemeral runner directory."""
    import atexit
    import shutil
    from pathlib import Path
    from scripts.pixabay_manual_video import materialize_pixabay_video

    api_key = (os.environ.get("PIXABAY_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("Mini Story 有指定 Pixabay 素材，但缺少 PIXABAY_API_KEY")
    temp_root = Path(tempfile.gettempdir()) / "mini_story_manual_visuals" / episode_id
    if temp_root.exists():
        shutil.rmtree(temp_root)
    temp_root.mkdir(parents=True, exist_ok=True)
    atexit.register(shutil.rmtree, temp_root, ignore_errors=True)
    cache_root = Path(BASE_DIR) / ".cache" / "pixabay_manual_video"
    downloads = []
    for slide_index, slide in enumerate((story.get("slides") or [])):
        for manual in slide.get("manual_visual_assets") or []:
            if not isinstance(manual, dict) or not manual.get("source_url"):
                continue
            relative = str(manual.get("path") or "").replace("\\", "/")
            expected = f"assets/mini_story/{episode_id}/"
            if not relative.startswith(expected) or ".." in Path(relative).parts:
                raise ValueError("Mini Story Pixabay 手動素材暫存路徑不在本集目錄")
            output_path = (temp_root / relative).resolve()
            if temp_root.resolve() not in output_path.parents:
                raise ValueError("Mini Story Pixabay 手動素材暫存路徑越界")
            metadata = materialize_pixabay_video(
                manual["source_url"], output_path, api_key, cache_root
            )
            manual["path"] = str(output_path)
            manual["pixabay_metadata"] = {
                key: metadata.get(key) for key in (
                    "pixabay_id", "quality", "size_bytes", "title", "creator",
                    "duration_seconds", "license_name", "license_url",
                )
            }
            downloads.append({
                "scene": slide_index + 1, "id": manual.get("id"),
                "source_url": manual.get("source_url"),
                **manual["pixabay_metadata"],
                "status": "downloaded_to_temporary_workspace",
            })
            print(
                f"[Mini Story Manual Visuals] Pixabay 素材已暫存："
                f"{manual.get('id')} ({metadata.get('size_bytes', 0) // 1024} KB)"
            )
    story["_manual_pixabay_downloads"] = downloads
    return downloads


def is_draft_preview_story(story) -> bool:
    """研究草稿預覽是否跳過人工素材綁定。

    草稿預覽用的口播來自 mini_story_drafts/ 的研究草稿，但人工素材清單
    是按核准稿 CHATGPT.TXT 的 SHA-256 綁定的（上一個已核准故事的素材），
    其 anchor_text 在草稿的分鏡裡根本找不到，硬綁定會直接報錯中斷製片。
    草稿預覽只用自動視覺即可，人工素材只屬於已核准稿。
    """
    return bool(isinstance(story, dict) and story.get("_draft_preview"))


def main():
    # 正式故事影片完成後預設上傳；測試模式永遠只產生預覽。
    enable_yt = youtube_upload_enabled(default=True, test_mode=IS_TEST)
    production_core = ProductionCore("minimal_story", broll_engine=broll_engine)
    print(f"=== 極簡故事圖解線啟動 [{TODAY_STR}]（測試模式:{IS_TEST}）===")
    prices = fetch_opening_prices()

    # Mini Story 唯一原稿入口：必須讀取 CHATGPT.TXT，絕不退回 RSS／新聞腳本。
    material, chatgpt_path = read_chatgpt_material()
    print(
        f"[Minimal] 已載入唯一腳本來源：{os.path.basename(chatgpt_path)}"
        f"（{len(material)} 字）；保留原稿全文與章節格式。"
    )
    print("[Minimal 1/4] 依 CHATGPT.TXT 原稿整理雙人旁白與分鏡...")
    story = build_custom_story(material, prices)
    # 主題防呆日誌（run 48892059024 的教訓）：06:40 重送掉了 draft_preview／
    # prebuilt_file，靜默改走核准稿、渲染了量子故事而非 MVRV，整晚沒人發現。
    # 這行讓每一次執行的主題與路徑在 job log 第一眼就能核對。
    print(
        "[Minimal] 製片主題："
        f"{story.get('topic_title') or story.get('title') or ''}"
        f"（draft_preview={is_draft_preview_story(story)}，"
        f"prebuilt={os.environ.get('MINI_STORY_PREBUILT_FILE', 'CHATGPT_MINI_STORY.json')}，"
        f"slides={len(story.get('slides') or [])}）"
    )
    # 研究草稿預覽不綁定人工素材：人工素材是按核准稿 CHATGPT.TXT 綁定的，
    # 其 anchor_text 在草稿分鏡裡找不到，硬綁定會報錯中斷製片。
    # 草稿預覽只用自動視覺，人工素材只屬於已核准稿。
    if is_draft_preview_story(story):
        manual_asset_audit = {
            "status": "skipped_draft_preview",
            "asset_count": 0,
            "assets": [],
            "reason": "研究草稿預覽不使用核准稿的人工素材，改用自動視覺",
        }
        print(
            "[Mini Story Manual Visuals] "
            + json.dumps(
                {
                    "episode_id": None,
                    "assigned_assets": 0,
                    "unassigned_scenes_keep_automatic_visuals": True,
                    "skipped": "draft_preview",
                },
                ensure_ascii=False,
            )
        )
    # Bind optional human-selected visuals to this exact approved Mini Story source.
    # A changed CHATGPT.TXT produces a different manifest namespace and cannot
    # accidentally reuse last episode's manually uploaded media.
    elif os.getenv("MINI_STORY_PREBUILT_FILE", "").strip().upper() == "BOOK_DEEP_DIVE.JSON":
        manual_asset_audit = {
            "status": "loaded_by_book_deep_dive_preflight",
            "asset_count": sum(len(slide.get("manual_visual_assets") or []) for slide in story.get("slides") or []),
        }
    else:
        story_source_hash = str(story.get("_source_sha256") or source_sha256(chatgpt_path))
        mini_episode_id = "mini_story_" + story_source_hash[:16]
        from scripts.book_deep_dive_assets import apply_manual_media_assets
        manual_package = {"episode_id": mini_episode_id, "story": story}
        manual_asset_audit = apply_manual_media_assets(
            manual_package,
            root=Path(BASE_DIR),
            episode_id=mini_episode_id,
            pipeline="mini_story",
            source_sha256=story_source_hash,
        )
        story["slides"] = manual_package["story"]["slides"]
        if manual_asset_audit.get("asset_count"):
            _materialize_mini_story_pixabay_assets(story, mini_episode_id)
        with open("mini_story_manual_asset_audit.json", "w", encoding="utf-8") as audit_file:
            json.dump(manual_asset_audit, audit_file, ensure_ascii=False, indent=2)
            audit_file.write("\n")
        print(
            "[Mini Story Manual Visuals] "
            + json.dumps({
                "episode_id": mini_episode_id,
                "assigned_assets": manual_asset_audit.get("asset_count", 0),
                "unassigned_scenes_keep_automatic_visuals": True,
            }, ensure_ascii=False)
        )
    story["_manual_asset_audit"] = manual_asset_audit
    # Run structural/editorial checks before NotebookLM, TTS, browser capture or rendering.
    # Warnings remain advisory; only missing/invalid narration structure or the
    # configured pre-TTS character ceiling can stop this episode.
    story_preflight = audit_story_preflight(
        story, max_spoken_chars=_max_story_pre_tts_chars()
    )
    write_story_preflight_report(story_preflight, "story_content_preflight.json")
    print("[Mini Story Preflight] " + json.dumps({
        "status": story_preflight.get("status"),
        "spoken_chars": (story_preflight.get("summary") or {}).get("spoken_chars"),
        "slide_count": (story_preflight.get("summary") or {}).get("slide_count"),
        "blocker_count": len(story_preflight.get("blockers") or []),
        "warning_count": len(story_preflight.get("warnings") or []),
    }, ensure_ascii=False))
    if story_preflight.get("status") != "passed":
        raise RuntimeError(
            "Mini Story 內容前置驗證失敗；已在 NotebookLM/TTS/渲染前停止："
            + "；".join(item.get("message", "unknown") for item in story_preflight.get("blockers") or [])
        )
    print("[Minimal 2/4] NotebookLM 來源同步與自動研究核對...")
    run_mini_story_research_assist(material, story)
    visual_direction_report = apply_visual_direction(
        story.get("slides") or [], pipeline="mini_story"
    )
    write_visual_direction_report(visual_direction_report, "visual_direction_mini_story.json")
    print("[Visual Director] Mini Story scene plans: {}".format(
        visual_direction_report.get("scene_count", 0)
    ))
    print("[Visual Director] Mini Story visual diversity: {}".format(
        json.dumps(visual_direction_report.get("diagnostics") or {}, ensure_ascii=False)
    ))

    if not STORY_CATCHPHRASE_CANDIDATES:
        _guidance, picked = sample_host_catchphrases()
        STORY_CATCHPHRASE_CANDIDATES[:] = picked
    write_story_editorial_audit(story)
    print("[Minimal 3/4] 合成完整資訊圖解主片與 Shorts...")
    main_result = render_main_story(story, production_core=production_core)
    create_thumbnail(story, production_core=production_core)
    short_render_validation = {}
    short_result = production_core.render_optional_output(
        lambda: render_short_story(story, main_result, production_core=production_core),
        "story_short.mp4",
        "Minimal Story Shorts",
        validate=lambda _result: short_render_validation.update(
            result=_validate_story_video("story_short.mp4", "極簡故事 Shorts", production_core)
        ),
    )
    short_total = float(short_result or 0.0)
    short_video_path = "story_short.mp4" if short_result is not None else None
    if short_video_path:
        print(f"[Minimal Shorts] 短片渲染完成，長度 {short_total:.1f}s")

    # The main-story manifest is initially written before Shorts rendering.
    # Refresh it here so the final artifact contains searches and assets from both outputs.
    manifest_path = "story_broll_manifest.json"
    if os.path.isfile(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as manifest_file:
            story_manifest = json.load(manifest_file)
        story_extra = dict(story_manifest.get("extra") or {})
        story_extra["applied_slides"] = len(story_manifest.get("timeline") or story_manifest.get("slides") or [])
        story_extra["search_audit_scope"] = "main_and_shorts"
        # Preserve narration segments and subtitle timing from the first render;
        # rebuilding the asset inventory must never erase the editorial QA evidence.
        story_episode_report = production_core.write_broll_episode_report(
            manifest_path,
            timeline=story_manifest.get("timeline") or story_manifest.get("slides") or [],
            extra=story_extra,
        )
        # J-R1：最終 manifest 也要過一次否決攔截（主片＋Shorts 兩路素材）。
        _intercept_vetoed_manifest_assets(manifest_path)
        production_core.write_broll_audit_report(
            "story_broll_audit.json", story_episode_report
        )

    render_validation = {
        "main": _validate_story_video("story_main.mp4", "極簡故事主片", production_core),
    }
    if short_video_path and os.path.isfile(short_video_path):
        render_validation["short"] = short_render_validation["result"]
    production_core.audit_outputs(
        "story_broll_manifest.json",
        {"main": {"path": "story_main.mp4", "tolerance": 1.25}},
    )
    if short_video_path and os.path.isfile("story_short_broll_manifest.json"):
        production_core.audit_outputs(
            "story_short_broll_manifest.json",
            {"short": {"path": "story_short.mp4", "tolerance": 1.25}},
        )
    print(f"[Minimal Render QA] 影音檔完整性通過：{render_validation}")
    # L-R3：章節／發佈清單在發布門檻之前產出（只依賴已驗證的成片與
    # Shorts，不依賴門檻結果）。門檻失敗時 publish_bundle.json 仍在，
    # 章節與 CTA 文字才可驗收；門檻本身不動。
    print("[Minimal 4/4] 輸出 metadata...")
    chapter_lines = write_metadata(story, main_result, production_core=production_core)

    # 輸出標準化發佈清單，供雲端一鍵發佈腳本（publish_preview_to_youtube.py）使用。
    import youtube_uploader
    story_description = (
        open("story_metadata.txt", encoding="utf-8").read()
        if os.path.exists("story_metadata.txt") else ""
    )
    youtube_uploader.write_publish_bundle(
        pipeline_type="story",
        main_video_path="story_main.mp4",
        short_video_path=short_video_path,
        thumb_path="story_thumb.jpg",
        main_title=story["yt_title"],
        main_description=story_description,
        short_title=f"{story['yt_title']}｜{round(short_total)} 秒精華 #Shorts" if short_video_path else "",
        short_description=(
            "本節目為市場資訊分享，不構成任何投資建議。"
            + _broll_attribution_text(production_core)
            + "\n#Shorts #比特幣 #加密貨幣 #幣看深潛"
        ),
        tags=["加密貨幣", "比特幣", "以太幣", "區塊鏈", "幣圈小故事", "幣看深潛"],
        first_comment=(
            f"你對「{story['yt_title']}」這集的看法是？留言告訴比特汪與以太喵！👇"
        ),
        chapters=chapter_lines,
    )
    require_publish_ready("production_qa_report.json", pipeline="story")

    if not enable_yt:
        print("[ENABLE_YOUTUBE_UPLOAD=false] 跳過 YouTube 上傳，保留 story_main.mp4 等供 Releases 預覽。")
        return
    youtube = youtube_uploader.build_youtube_client()
    if youtube is None:
        raise RuntimeError("YouTube 用戶端建立失敗；保留 CHATGPT.txt 原始素材，不執行重置。")
    description = (
        open("story_metadata.txt", encoding="utf-8").read()
        if os.path.exists("story_metadata.txt") else ""
    )
    upload_result = youtube_uploader.upload_episode_outputs(
        youtube,
        main_video_path="story_main.mp4",
        thumb_path="story_thumb.jpg",
        main_title=story["yt_title"],
        main_description=description,
        tags=["加密貨幣", "比特幣", "以太幣", "區塊鏈", "幣圈小故事", "幣看深潛"],
        show_dca=False,
        cur_p=0,
        btc_pct=0.0,
        fng_num=0,
        is_test=IS_TEST,
        short_video_path=short_video_path,
        short_title=f"{story['topic_title']} #Shorts" if short_video_path else "",
        today_str=TODAY_STR,
        short_description_suffix=_broll_attribution_text(production_core),
        short_asset="Mini Story Shorts",
    )
    video_id = upload_result["main_video_id"]


if __name__ == "__main__":
    main()
    print("[Minimal] 縮圖完成：story_thumb.jpg")