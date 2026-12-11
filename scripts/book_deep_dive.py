"""Book Deep Dive preflight and isolated Mini Story renderer adapter.

The episode script/research remain programme-specific. Narration, subtitles,
B-roll, host animation, Revideo capture, FFmpeg assembly and media QA are reused
from the existing Mini Story engine inside a temporary, isolated workspace.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from media.story_slides import resolve_manual_visual_assets
from scripts.narration_beats import derive_key_points
OUTPUT_DIR = ROOT / "book_deep_dive_output" / "crypto_king"
SCRIPT_PATH = ROOT / "episodes" / "crypto_king" / "BOOK_DEEP_DIVE_SCRIPT.TXT"
RESEARCH_PATH = ROOT / "episodes" / "crypto_king" / "BOOK_DEEP_DIVE_RESEARCH.json"
PACKAGE_PATH = ROOT / "episodes" / "crypto_king" / "BOOK_DEEP_DIVE_PACKAGE.json"
PRECHECK_PATH = ROOT / "episodes" / "crypto_king" / "BOOK_DEEP_DIVE_PRECHECK.json"
EPISODE_ID = "crypto_king"


def configure_episode(episode_id: str) -> None:
    """Resolve every episode through the catalog; no episode-specific path exceptions."""
    global EPISODE_ID, OUTPUT_DIR, SCRIPT_PATH, RESEARCH_PATH, PACKAGE_PATH, PRECHECK_PATH
    from scripts.book_deep_dive_catalog import load_catalog

    episode_id = str(episode_id or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{2,64}", episode_id):
        raise ValueError(f"不合法的 Book Deep Dive episode_id：{episode_id!r}")
    entries = {str(item.get("episode_id")): item for item in load_catalog()["episodes"]}
    if episode_id not in entries:
        raise ValueError(f"Episode ID 未登錄於 episodes/catalog.json：{episode_id}")
    EPISODE_ID = episode_id
    episode_dir = ROOT / "episodes" / episode_id
    SCRIPT_PATH = episode_dir / "BOOK_DEEP_DIVE_SCRIPT.TXT"
    RESEARCH_PATH = episode_dir / "BOOK_DEEP_DIVE_RESEARCH.json"
    PACKAGE_PATH = episode_dir / "BOOK_DEEP_DIVE_PACKAGE.json"
    PRECHECK_PATH = episode_dir / "BOOK_DEEP_DIVE_PRECHECK.json"
    OUTPUT_DIR = ROOT / "book_deep_dive_output" / episode_id
    for required in (SCRIPT_PATH, RESEARCH_PATH):
        if not required.is_file():
            raise FileNotFoundError(f"EPISODE {episode_id} 缺少必要檔案：{required.relative_to(ROOT)}")

TARGET_MIN_CHARS = 4500
TARGET_MAX_CHARS = 8000
DEFAULT_TARGET_MINUTES = 20
LAYOUTS = (
    "timeline_steps",
    "process_flow",
    "evidence",
    "comparison",
    "timeline_steps",
    "quote",
)
VISUALS = (
    ("2008 financial crisis Wall Street trading floor archival footage Bitcoin genesis block", "timeline_steps"),
    ("Silicon Valley startup office early 2010s technology founders laptop", "process_flow"),
    ("cryptocurrency exchange server room cold storage security digital assets", "evidence"),
    ("Bitcoin Ethereum ICO boom 2017 cryptocurrency market trading screens", "comparison"),
    ("Nasdaq stock exchange Wall Street financial market direct listing", "timeline_steps"),
    ("global digital finance blockchain infrastructure institutional finance", "quote"),
)
OUTPUT_FILES = (
    "story_main.mp4", "story_short.mp4", "story_thumb.jpg", "story_subs.ass",
    "story_short_subs.ass",
    "production_qa_report.json", "production_failure_report.json",
    "story_broll_manifest.json", "story_broll_audit.json",
    "story_visual_timeline.json", "story_layout_audit.json",
    "story_slide_layout_audit.jsonl", "story_slide_layout_summary.json",
    "slide_layout_cross_scene_summary.json", "story_design_audit.json",
    "story_editorial_audit.json", "story_scene_preflight.json",
    "story_content_preflight.json", "story_voice_delivery_audit.json",
    "story_host_reactions.json", "story_short_host_reactions.json",
    "visual_direction_mini_story.json", "visual_quality_2_report.json",
    "production_learning_report.json", "production_stage_timings.jsonl",
    "ai_provider_usage.jsonl", "production_telemetry_summary.json",
    "content_integrity_report.json", "mini_story_research_assist.json",
    "mini_story_research_assist.md", "production_render.log",
)
SPEAKER_RE = re.compile(r"^主持人\s*([AB])(?:（[^）]*）|\([^)]*\))?[：:]\s*(.*)$")
ACT_RE = re.compile(r"^(?:【)?(第[一二三四五六七八九十百零〇\d]+[幕章][：:｜|].+?)(?:】)?$")


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"無法讀取 {path.name}：{error}") from error
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} 根節點必須是 JSON 物件")
    return value


def _parse_script(text: str) -> tuple[list[dict], list[dict], list[dict], list[dict], str]:
    opening: list[dict] = []
    book_intro: list[dict] = []
    closing: list[dict] = []
    acts: list[dict] = []
    current = None
    section = "metadata"
    topic = ""

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("主題：") or line.startswith("主題:"):
            topic = line.split("：", 1)[-1].split(":", 1)[-1].strip()
        if line.startswith("【開場") and line.endswith("】"):
            section = "opening"
            continue
        if line.startswith("【書本簡介") and line.endswith("】"):
            section = "book_intro"
            current = None
            continue
        if (line.startswith("【結尾") or line.startswith("【結語")) and line.endswith("】"):
            section = "closing"
            current = None
            continue
        if line.startswith("【研究來源與資料使用說明】"):
            break
        heading = ACT_RE.match(line)
        if heading:
            section = "act"
            current = {"title": heading.group(1), "dialogue": []}
            acts.append(current)
            continue
        speaker = SPEAKER_RE.match(line)
        if not speaker:
            continue
        role = "男" if speaker.group(1) == "A" else "女"
        spoken = speaker.group(2).strip()
        if not spoken:
            continue
        entry = {"role": role, "text": spoken}
        if section == "opening":
            opening.append(entry)
        elif section == "book_intro":
            book_intro.append(entry)
        elif section == "closing":
            closing.append(entry)
        elif section == "act" and current is not None:
            current["dialogue"].append(entry)

    if not topic:
        raise ValueError("腳本缺少「主題：」欄位")
    if len(acts) != 6:
        raise ValueError(f"好書深潛第一版必須有 6 幕，實際找到 {len(acts)} 幕")
    if not opening or not closing:
        raise ValueError("腳本必須包含【開場】與【結尾】兩段主持人口播")
    if len(book_intro) < 4 or sum(len(item["text"]) for item in book_intro) < 300:
        raise ValueError("腳本必須在片頭後、第一幕前提供【書本簡介】，至少 4 段雙主持人口播且不少於 300 字元")
    for index, act in enumerate(acts, 1):
        if len(act["dialogue"]) < 4:
            raise ValueError(f"{act['title']} 對白不足，至少需要 4 段雙主持人對話")
        if sum(len(item["text"]) for item in act["dialogue"]) < 500:
            raise ValueError(f"{act['title']} 口播不足 500 字元，請補足內容深度")
    return opening, book_intro, closing, acts, topic


def _validate_research(research: dict) -> dict:
    if research.get("schema_version") != 1:
        raise ValueError("BOOK_DEEP_DIVE_RESEARCH.json schema_version 必須為 1")
    book = research.get("book") or {}
    for key in ("title_zh", "title_original", "author", "publisher", "publication_date"):
        if not str(book.get(key) or "").strip():
            raise ValueError(f"研究資料缺少 book.{key}")
    sources = research.get("sources") or []
    if len(sources) < 4:
        raise ValueError("研究資料至少需要 4 個可追溯來源")
    source_ids = set()
    for source in sources:
        source_id = str(source.get("id") or "").strip()
        url = str(source.get("url") or "").strip()
        if not source_id or source_id in source_ids:
            raise ValueError("研究來源 id 不可空白或重複")
        if not url.startswith("https://"):
            raise ValueError(f"研究來源 {source_id} 缺少 HTTPS URL")
        source_ids.add(source_id)
    for claim in research.get("claims") or []:
        missing = set(claim.get("source_ids") or []) - source_ids
        if not claim.get("claim") or missing:
            raise ValueError(f"研究主張缺少內容或來源：{sorted(missing)}")
    if len(research.get("fact_check_notes") or []) < 3:
        raise ValueError("研究資料至少需要 3 條事實界線／編輯注意事項")
    return {
        "source_count": len(sources),
        "claim_count": len(research.get("claims") or []),
        "research_as_of": research.get("research_as_of"),
    }


def _build_package(script_text: str, research: dict) -> tuple[dict, dict]:
    research_episode_id = str(research.get("episode_id") or "crypto_king")
    if research_episode_id != EPISODE_ID:
        raise ValueError(
            f"集數資料不一致：目前選擇 {EPISODE_ID}，研究檔標記為 {research_episode_id}；"
            "禁止混用不同集數的腳本與研究資料。"
        )
    research_metrics = _validate_research(research)
    opening, book_intro, closing, acts, topic = _parse_script(script_text)
    spoken_chars = sum(len(line["text"]) for line in opening + book_intro + closing)
    spoken_chars += sum(
        len(line["text"]) for act in acts for line in act["dialogue"]
    )
    editorial_policy = research.get("editorial_policy") or {}
    narration_range = editorial_policy.get("narration_target_chars") or {}
    is_legacy_ep01 = str(research.get("episode_id") or "") == "crypto_king"
    min_spoken_chars = TARGET_MIN_CHARS if is_legacy_ep01 else int(narration_range.get("min") or TARGET_MIN_CHARS)
    editorial_max_spoken_chars = TARGET_MAX_CHARS if is_legacy_ep01 else int(narration_range.get("max") or TARGET_MAX_CHARS)
    max_spoken_chars = 100000  # Technical parser guard only; Book Deep Dive has no duration ceiling.
    target_minutes = int(editorial_policy.get("target_minutes") or DEFAULT_TARGET_MINUTES)
    if not min_spoken_chars <= spoken_chars <= max_spoken_chars:
        raise ValueError(
            f"口播共 {spoken_chars:,} 字元，不符合本集 {min_spoken_chars:,}～{max_spoken_chars:,} "
            f"字元範圍（目標 {target_minutes} 分鐘）；請在腳本階段補寫或精簡，不得靠拉長停頓充時。"
        )

    slides = [{
        "big": "書本簡介", "chapter_title": "書本簡介",
        "lines": [str((research.get("book") or {}).get("title_zh") or "本集選書"), "作者、出版背景、內容主軸與閱讀價值"],
        "layout": "evidence", "visual_type": "broll", "composition": "side_panel",
        "visual_query": "book cover close up author book publishing literary nonfiction reading desk",
        "motion": "slow_zoom_in", "source_sections": ["書本簡介"], "dialogue": book_intro,
    }]
    episode_id = str(research.get("episode_id") or EPISODE_ID)
    episode_visuals = {
        "crypto_politics": (
            ("gold standard Bretton Woods 1971 US dollar currency history Federal Reserve archival footage", "timeline_steps"),
            ("bitcoin mining data center blockchain nodes cryptographic hash quantum computing laboratory", "process_flow"),
            ("Wall Street institutional investors financial research asset management bitcoin custody trading floor", "comparison"),
            ("gold bullion bitcoin ethereum digital asset market volatility energy mining", "evidence"),
            ("bitcoin hardware wallet self custody spot bitcoin ETF futures brokerage trading", "process_flow"),
            ("post quantum cryptography NIST cybersecurity research long term investing risk management", "timeline_steps"),
        ),
        "book-4c76b6c24fee": (
            ("institutional crypto capital asset managers regulated custody compliance financial market structure", "comparison"),
            ("spot bitcoin exchange traded product ETF shares brokerage custody creation redemption", "process_flow"),
            ("stablecoin dollar reserves treasury bills issuer redemption cross border payment network", "evidence"),
            ("real world asset tokenization government bonds real estate legal ownership custody blockchain", "process_flow"),
            ("crypto investment research framework token supply unlock revenue network usage governance", "evidence"),
            ("post quantum cryptography blockchain security migration risk long term investment discipline", "timeline_steps"),
        ),
    }
    selected_visuals = episode_visuals.get(episode_id)
    for index, act in enumerate(acts):
        query, layout = selected_visuals[index] if selected_visuals else VISUALS[index]
        title = re.sub(r"^第[一二三四五六七八九十百零〇\d]+幕[：:]\s*", "", act["title"])
        # 投影片重點直接摘錄自本幕已核准口播的原句（前、中、後段各一句），
        # 不再每一幕都顯示同一句與內容無關的通用標語；摘不到時才退回原本文案。
        key_points = derive_key_points(
            [
                (turn.get("text") if isinstance(turn, dict) else turn[1] if isinstance(turn, (list, tuple)) and len(turn) > 1 else "")
                for turn in act["dialogue"]
            ],
            title=title, count=3, max_chars=28,
        )
        slides.append({
            "big": title[:32],
            "chapter_title": title,
            "lines": key_points if len(key_points) >= 2 else [title, "書中敘事 × 歷史脈絡 × 今日延伸"],
            "layout": layout,
            "visual_type": "broll",
            "composition": "side_panel",
            "visual_query": query,
            "motion": "slow_zoom_in" if index % 2 == 0 else "pan_left",
            "source_sections": [act["title"]],
            "dialogue": act["dialogue"],
        })

    book = research.get("book") or {}
    book_title = str(book.get("title_zh") or topic)
    from scripts.book_deep_dive_catalog import episode_number as catalog_episode_number
    episode_number = catalog_episode_number(episode_id)
    story = {
        "topic_title": topic[:40],
        "topic_summary": str(book.get("editorial_focus") or f"從《{book_title}》出發，理解加密產業、金融制度與全球監管的交會。"),
        "broll_keywords": f"{book_title} Bitcoin Ethereum cryptocurrency finance regulation",
        "yt_title": f"好書深潛 EP{episode_number}｜{book_title}",
        "opening": opening,
        "closing_title": f"讀完《{book_title}》，今天應該帶走什麼？",
        "closing": closing,
        "slides": slides,
    }
    from scripts.prebuilt_story import _mascot_banter_metrics, validate_channel_stance

    mascot = _mascot_banter_metrics(story)
    if mascot["mascot_moment_count"] < 3 or mascot["banter_exchange_count"] < 2:
        raise ValueError(
            "本集以太喵／比特汪互動不足："
            f"mascot={mascot['mascot_moment_count']}, banter={mascot['banter_exchange_count']}"
        )
    validate_channel_stance(story)

    digest = hashlib.sha256(script_text.encode("utf-8")).hexdigest()
    package = {
        "schema_version": 1,
        "episode_id": episode_id,
        "prepared_by": "Book Deep Dive preflight",
        "source": {"file": "CHATGPT.TXT", "sha256": digest},
        "story": story,
    }
    report = {
        "status": "passed",
        "episode_id": episode_id,
        "topic": topic,
        "target_minutes": int((research.get("editorial_policy") or {}).get("target_minutes") or DEFAULT_TARGET_MINUTES),
        "spoken_chars": spoken_chars,
        "narration_target_chars": [min_spoken_chars, editorial_max_spoken_chars],
        "chapter_count": len(acts),
        "book_intro_required": True,
        "book_intro_dialogue_count": len(book_intro),
        "source_count": research_metrics["source_count"],
        "claim_count": research_metrics["claim_count"],
        "mascot_moments": mascot["mascot_moment_count"],
        "banter_exchanges": mascot["banter_exchange_count"],
        "source_sha256": digest,
    }
    return package, report


def _validate_renderer_package(
    script_text: str, package: dict, *,
    target_min_chars: int | None = None,
    target_max_chars: int | None = None,
) -> dict:
    """Run the exact Mini Story prebuilt-package contract before starting TTS."""
    from scripts.prebuilt_story import load_prebuilt_story
    from scripts.story_research import _extract_transcript_act_sections
    from scripts.story_schema import _normalize_story

    with tempfile.TemporaryDirectory(prefix="book-deep-dive-preflight-") as temp:
        source_path = Path(temp) / "CHATGPT.TXT"
        package_path = Path(temp) / "BOOK_DEEP_DIVE.json"
        source_path.write_text(script_text, encoding="utf-8")
        package_path.write_text(
            json.dumps(package, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        normalized, audit = load_prebuilt_story(
            script_text,
            str(source_path),
            str(package_path),
            {},
            ["書本簡介"] + _extract_transcript_act_sections(script_text),
            int(target_min_chars if target_min_chars is not None else TARGET_MIN_CHARS),
            int(target_max_chars if target_max_chars is not None else TARGET_MAX_CHARS),
            _normalize_story,
        )
        if len(normalized.get("slides") or []) != 7:
            raise ValueError("Mini Story 正規化後必須包含 1 個「書本簡介」及 6 幕主章節，共 7 段")
        return audit


def prepare() -> tuple[dict, dict]:
    if not SCRIPT_PATH.is_file() or not RESEARCH_PATH.is_file():
        raise FileNotFoundError("缺少 BOOK_DEEP_DIVE_SCRIPT.TXT 或 BOOK_DEEP_DIVE_RESEARCH.json")
    script_text = SCRIPT_PATH.read_text(encoding="utf-8-sig")
    research = _read_json(RESEARCH_PATH)
    from scripts.book_deep_dive_duration import prepare_duration_script
    editorial_policy = research.get("editorial_policy") or {}
    policy_target_minutes = int(editorial_policy.get("target_minutes") or DEFAULT_TARGET_MINUTES)
    accepted = editorial_policy.get("accepted_duration_minutes") or {}
    # 目標片長只用來引導補稿；最低驗收依每集 editorial_policy，缺省一律 10 分鐘。
    # 不可再以目標片長的 90% 推導最低驗收線，否則 40 分鐘目標會錯誤變成 36 分鐘門檻。
    min_default = int(float(accepted.get("min", 10)) * 60)
    min_final_seconds = int(os.environ.get("BOOK_DEEP_DIVE_MIN_DURATION_SECONDS", str(min_default)))
    target_final_seconds = int(os.environ.get("BOOK_DEEP_DIVE_TARGET_DURATION_SECONDS", str(policy_target_minutes * 60)))
    max_raw = os.environ.get("BOOK_DEEP_DIVE_MAX_DURATION_SECONDS", "").strip()
    max_final_seconds = int(max_raw) if max_raw else None
    current_script_sha = hashlib.sha256(script_text.encode("utf-8")).hexdigest()
    previous_precheck = _read_json(PRECHECK_PATH) if PRECHECK_PATH.is_file() else {}
    if (previous_precheck.get("source_sha256") == current_script_sha
            and isinstance(previous_precheck.get("duration_estimate"), dict)
            and previous_precheck["duration_estimate"].get("status") == "passed"):
        duration_estimate = previous_precheck["duration_estimate"]
        print("[Book Deep Dive Duration] 沿用本次執行已驗證的預估與補稿結果，不重複呼叫 AI。")
    else:
        script_text, duration_estimate = prepare_duration_script(
            script_text, research,
            min_final_seconds=min_final_seconds,
            target_final_seconds=target_final_seconds,
            max_final_seconds=max_final_seconds,
            branding_seconds=float(editorial_policy.get("branding_seconds_reserved") or 31.5),
            chars_per_second=float(editorial_policy.get("estimated_chars_per_second") or 5.85),
        )
    if script_text != SCRIPT_PATH.read_text(encoding="utf-8-sig"):
        SCRIPT_PATH.write_text(script_text, encoding="utf-8")
    package, report = _build_package(script_text, research)
    report["duration_estimate"] = duration_estimate
    target = int(os.environ.get("BOOK_DEEP_DIVE_TARGET_MINUTES", str(policy_target_minutes)))
    if target <= 0:
        raise ValueError("Workflow 選擇的目標片長必須大於 0 分鐘")
    # Workflow 的目標選擇可覆寫編輯建議值；它不會改變最低驗收與無上限政策。
    report["editorial_target_minutes"] = policy_target_minutes
    report["target_minutes"] = target
    report["target_override"] = target != policy_target_minutes
    report["accepted_duration_minutes"] = [round(min_final_seconds / 60, 3), None]
    from scripts.book_deep_dive_assets import apply_manual_image_assets
    report["manual_image_audit"] = apply_manual_image_assets(package, episode_id=report["episode_id"])
    narration_range = editorial_policy.get("narration_target_chars") or {}
    is_legacy_ep01 = str(research.get("episode_id") or "") == "crypto_king"
    renderer_audit = _validate_renderer_package(
        script_text, package,
        target_min_chars=TARGET_MIN_CHARS if is_legacy_ep01 else int(narration_range.get("min") or TARGET_MIN_CHARS),
        target_max_chars=100000,
    )
    report["renderer_package_audit"] = renderer_audit
    PACKAGE_PATH.write_text(json.dumps(package, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    PRECHECK_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return package, report


def _copy_root_into_workspace(workspace: Path) -> None:
    skip_dirs = {".git", ".github", ".pytest_cache", "__pycache__", "backups", "book_deep_dive_output"}
    for item in ROOT.iterdir():
        if item.name in skip_dirs or item.name.startswith(".book_deep_dive_"):
            continue
        destination = workspace / item.name
        if item.name == "build_minimal_story.py":
            shutil.copy2(item, destination)
        elif item.name in {"CHATGPT.TXT", "CHATGPT.txt", "CHATGPT_MINI_STORY.json", "BOOK_DEEP_DIVE.json", "BOOK_DEEP_DIVE_SCRIPT.TXT", "BOOK_DEEP_DIVE_RESEARCH.json", "BOOK_DEEP_DIVE_PRECHECK.json"}:
            continue
        elif item.name in {"assets", "history_db", "cache", ".cache"} and item.is_dir():
            shutil.copytree(item, destination, dirs_exist_ok=True)
        elif item.is_dir():
            destination.symlink_to(item, target_is_directory=True)
        elif item.is_file():
            destination.symlink_to(item)
    # The shared renderer must resolve these names relative to its own BASE_DIR.
    (workspace / "CHATGPT.TXT").write_text(SCRIPT_PATH.read_text(encoding="utf-8-sig"), encoding="utf-8")
    (workspace / "BOOK_DEEP_DIVE.json").write_text(
        PACKAGE_PATH.read_text(encoding="utf-8"), encoding="utf-8"
    )


def validate_speech_duration(grouped_synth, *, min_seconds=None, max_seconds=None) -> float:
    """Reject an off-target TTS script before the expensive visual-render stage."""
    durations = []
    for group in grouped_synth or []:
        for item in group or []:
            if not isinstance(item, (list, tuple)) or len(item) < 4:
                raise ValueError("TTS 合成結果缺少實際片段秒數，無法驗收節目時長")
            duration = float(item[3])
            if duration <= 0:
                raise ValueError("TTS 片段時長必須大於 0 秒")
            durations.append(duration)
    total = sum(durations)
    if not durations:
        raise ValueError("TTS 沒有產生任何可驗證的語音片段")
    if min_seconds is not None and total < float(min_seconds):
        raise RuntimeError(
            f"Book Deep Dive TTS 只有 {total / 60:.2f} 分鐘，"
            f"低於視覺渲染前置下限 {float(min_seconds) / 60:.2f} 分鐘；"
            "已在 Revideo／Playwright 場景渲染前停止。請補充有效內容，不以靜音填充。"
        )
    if max_seconds is not None and total > float(max_seconds):
        raise RuntimeError(
            f"Book Deep Dive TTS 達 {total / 60:.2f} 分鐘，"
            f"超過視覺渲染前置上限 {float(max_seconds) / 60:.2f} 分鐘；"
            "請先調整逐字稿，不在影片合成後才發現超長。"
        )
    return total


def audit_broll_quality(broll_audit: dict, *, min_match_ratio: float = 0.30, min_rendered_assets: int = 2) -> dict:
    """Measure rendered B-roll seconds backed by explicit visual-acceptance evidence."""
    lifecycle = (broll_audit or {}).get("asset_lifecycle") or {}
    assets = lifecycle.get("assets") or []
    rendered = [
        item for item in assets
        if item.get("final_rendered") and float(item.get("rendered_seconds") or 0) > 0
    ]
    screened = []
    for item in rendered:
        accepted = item.get("visual_accepted")
        if accepted is None:
            relevance = item.get("visual_relevance") or {}
            accepted = relevance.get("accepted") if "accepted" in relevance else None
        if accepted is not None:
            screened.append((item, bool(accepted)))
    total_rendered_seconds = sum(float(item.get("rendered_seconds") or 0) for item in rendered)
    screened_seconds = sum(float(item.get("rendered_seconds") or 0) for item, _ in screened)
    accepted_unallocated = [
        item for item in assets
        if item.get("accepted")
        and float(item.get("timeline_allocated_seconds") or 0) <= 0
    ]
    matched_seconds = sum(
        float(item.get("rendered_seconds") or 0)
        for item, accepted in screened if accepted
    )
    ratio = matched_seconds / total_rendered_seconds if total_rendered_seconds else None
    minimum = float(min_match_ratio)
    enough_assets = len(rendered) >= int(min_rendered_assets)
    passed = enough_assets and ratio is not None and ratio >= minimum
    return {
        "status": "passed" if passed else "review_required",
        "minimum_match_ratio": minimum,
        "visual_match_ratio": round(ratio, 4) if ratio is not None else None,
        "accepted_asset_count": int(lifecycle.get("accepted_count") or 0),
        "downloaded_asset_count": int(lifecycle.get("downloaded_count") or 0),
        "timeline_allocated_asset_count": int(lifecycle.get("timeline_allocated_count") or 0),
        "final_rendered_asset_count": int(lifecycle.get("final_rendered_count") or 0),
        "unused_after_acceptance_count": int(lifecycle.get("unused_after_acceptance_count") or 0),
        "render_event_count": int(lifecycle.get("render_event_count") or 0),
        "scene_lifecycle_event_count": int(lifecycle.get("scene_lifecycle_event_count") or 0),
        "accepted_but_unallocated_asset_count": len(accepted_unallocated),
        "accepted_but_unallocated_assets": [
            {
                "asset_id": item.get("asset_id"),
                "provider": item.get("provider"),
                "query": item.get("query"),
                "title": str(item.get("title") or "")[:180],
            }
            for item in accepted_unallocated[:12]
        ],
        "rendered_asset_count": len(rendered),
        "visually_screened_asset_count": len(screened),
        "matched_rendered_seconds": round(matched_seconds, 3),
        "screened_rendered_seconds": round(screened_seconds, 3),
        "total_rendered_seconds": round(total_rendered_seconds, 3),
        "reason": (
            "rendered_broll_visual_match_meets_threshold" if passed else
            "insufficient_rendered_broll_assets" if not enough_assets else
            "missing_visual_acceptance_evidence" if not screened else
            "rendered_broll_visual_match_below_threshold"
        ),
    }


def _apply_book_cover_thumbnail(report: dict) -> dict:
    """Compose the selected book cover into a dedicated, readable 16:9 episode thumbnail."""
    manifest_path = ROOT / "assets" / "book_deep_dive" / str(report.get("episode_id") or "") / "assets.json"
    if not manifest_path.is_file():
        return {"status": "not_configured"}
    manifest = _read_json(manifest_path)
    selected = [item for item in manifest.get("assets", []) if isinstance(item, dict) and item.get("use_as_thumbnail")]
    if not selected:
        return {"status": "not_configured"}
    if len(selected) != 1:
        raise ValueError("每集影片縮圖只能指定一張書籍封面")
    asset = selected[0]
    if str(asset.get("type") or "") != "book_cover":
        raise ValueError("縮圖素材必須使用「書籍封面」分類")
    relative = str(asset.get("file") or "").replace("\\", "/")
    expected = f"assets/book_deep_dive/{report.get('episode_id')}/"
    if not relative.startswith(expected) or ".." in Path(relative).parts:
        raise ValueError("書籍封面路徑不在本集素材目錄")
    cover_path = (ROOT / relative).resolve()
    asset_root = (ROOT / "assets" / "book_deep_dive").resolve()
    if asset_root not in cover_path.parents or not cover_path.is_file():
        raise FileNotFoundError(f"找不到本集書籍封面：{relative}")

    from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageFilter
    from media_engine import get_system_font_path

    thumb_path = OUTPUT_DIR / "book_deep_dive_thumb.jpg"
    if not thumb_path.is_file():
        raise FileNotFoundError("縮圖原圖不存在，無法合成書籍封面")
    with Image.open(thumb_path) as source:
        canvas = source.convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS)
    # Preserve the generated episode artwork as a darkened backdrop, but reserve
    # a fixed right-side safe zone for the real cover so text never overlaps it.
    canvas = canvas.filter(ImageFilter.GaussianBlur(radius=2))
    shade = Image.new("RGBA", canvas.size, (3, 8, 18, 118))
    canvas = Image.alpha_composite(canvas.convert("RGBA"), shade)
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((36, 36, 825, 684), radius=30, fill=(5, 12, 26, 218), outline=(245, 158, 11, 210), width=4)

    research = _read_json(RESEARCH_PATH)
    book = research.get("book") or {}
    title = str(book.get("title_zh") or report.get("topic") or "本集好書")
    subtitle = str(book.get("title_original") or "")
    author = str(book.get("author") or "")
    font_path = get_system_font_path()

    def wrap(text: str, font, max_width: int, max_lines: int = 3):
        lines, current = [], ""
        for char in str(text or ""):
            candidate = current + char
            if current and draw.textbbox((0, 0), candidate, font=font)[2] > max_width:
                lines.append(current)
                current = char
            else:
                current = candidate
        if current:
            lines.append(current)
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            while lines[-1] and draw.textbbox((0, 0), lines[-1] + "…", font=font)[2] > max_width:
                lines[-1] = lines[-1][:-1]
            lines[-1] += "…"
        return lines

    kicker_font = ImageFont.truetype(font_path, 34)
    draw.text((82, 92), "幣看深潛  BOOK DEEP DIVE", font=kicker_font, fill=(245, 158, 11, 255))
    title_font = ImageFont.truetype(font_path, 82)
    title_lines = wrap(title, title_font, 680, 3)
    while len(title_lines) > 3 or any(draw.textbbox((0, 0), line, font=title_font)[2] > 680 for line in title_lines):
        title_font = ImageFont.truetype(font_path, max(42, title_font.size - 4))
        title_lines = wrap(title, title_font, 680, 3)
        if title_font.size <= 42:
            break
    y = 205
    for line in title_lines:
        draw.text((82, y), line, font=title_font, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0, 210))
        y += int(title_font.size * 1.22)
    if author:
        author_font = ImageFont.truetype(font_path, 34)
        draw.text((84, min(590, y + 26)), "作者｜" + author[:32], font=author_font, fill=(218, 228, 240, 255))
    # Keep the book cover proportional; never stretch or crop its title/artwork.
    with Image.open(cover_path) as raw_cover:
        cover = ImageOps.contain(raw_cover.convert("RGB"), (330, 500), method=Image.Resampling.LANCZOS)
    cover_x = 900 + (330 - cover.width) // 2
    cover_y = 110 + (500 - cover.height) // 2
    shadow = Image.new("RGBA", (cover.width + 36, cover.height + 36), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle((12, 12, cover.width + 24, cover.height + 24), radius=12, fill=(0, 0, 0, 190))
    shadow = shadow.filter(ImageFilter.GaussianBlur(12))
    canvas.alpha_composite(shadow, (cover_x - 18, cover_y - 18))
    canvas.alpha_composite(cover.convert("RGBA"), (cover_x, cover_y))
    ImageDraw.Draw(canvas).rounded_rectangle((cover_x - 3, cover_y - 3, cover_x + cover.width + 3, cover_y + cover.height + 3), radius=5, outline=(255, 255, 255, 230), width=3)
    canvas.convert("RGB").save(thumb_path, "JPEG", quality=94, optimize=True)
    return {"status": "applied", "asset_id": asset.get("id"), "file": relative, "thumbnail": str(thumb_path.name), "layout": "title_left_cover_right", "dimensions": "1280x720"}


def _build_book_chapter_timestamps(slide_titles: list[str], timeline: list[dict]) -> list[dict]:
    """Map chapter slides to render scenes, excluding the dedicated opening/closing scenes.

    The shared renderer's visual timeline contains one scene for the spoken opening,
    one scene per authored slide, and one scene for the spoken closing. Book Deep Dive
    metadata must expose the authored slides as chapters, not mislabel the opening
    scene as chapter one or silently truncate the final chapters.
    """
    if not isinstance(timeline, list) or not timeline:
        raise RuntimeError("章節時間軸不存在或格式錯誤，無法產生正式 metadata")
    expected = len(slide_titles) + 2
    if len(timeline) != expected:
        raise RuntimeError(
            f"章節時間軸結構不符：章節 {len(slide_titles)} 幕，"
            f"預期含開場與結尾共 {expected} 幕，實際 {len(timeline)} 幕；"
            "不輸出缺少章節時間戳的正式 metadata。"
        )
    scene_times = [float(item.get("start_seconds") or 0) for item in timeline]
    if any(value < 0 for value in scene_times) or any(
        current <= previous for previous, current in zip(scene_times, scene_times[1:])
    ):
        raise RuntimeError("完整畫面時間軸必須從非負時間開始且嚴格遞增")
    chapter_scenes = timeline[1:-1]
    if len(chapter_scenes) != len(slide_titles):
        raise RuntimeError("章節畫面數量與原始章節數量不一致")
    chapters = [{"time": "00:00", "title": "開場：一本書，看懂加密金融的崛起"}]
    previous_seconds = -1
    for title, item in zip(slide_titles, chapter_scenes):
        seconds = int(float(item.get("start_seconds") or 0))
        if seconds <= previous_seconds:
            raise RuntimeError("章節時間戳必須嚴格遞增")
        previous_seconds = seconds
        timestamp = (
            f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"
            if seconds >= 3600 else f"{seconds // 60:02d}:{seconds % 60:02d}"
        )
        chapters.append({"time": timestamp, "title": title})
    return chapters


def audit_manual_visual_assets(package: dict, timeline: list[dict]) -> dict:
    """Require every editor-selected asset to survive into the rendered visual timeline."""
    slides = (package.get("story") or {}).get("slides") or []
    expected = []
    for slide_index, slide in enumerate(slides, 1):
        assets = resolve_manual_visual_assets(slide)
        for asset in assets:
            if isinstance(asset, dict) and str(asset.get("id") or "").strip():
                expected.append({
                    "id": str(asset["id"]).strip(),
                    "slide": slide_index,
                    "duration_seconds": float(asset.get("duration_seconds") or 8),
                })
    if not expected:
        return {"status": "not_configured", "expected_asset_count": 0,
                "rendered_asset_count": 0, "missing_asset_ids": [],
                "rendered_seconds": 0.0, "scenes": []}
    rendered = {}
    scenes = []
    for row in timeline or []:
        ids = [str(value).strip() for value in (row.get("manual_visual_asset_ids") or []) if str(value).strip()]
        seconds = float(row.get("manual_visual_asset_seconds") or 0)
        for asset_id in ids:
            rendered[asset_id] = rendered.get(asset_id, 0.0) + seconds / max(1, len(ids))
        if ids:
            scenes.append({"slide": row.get("page") or row.get("slide"),
                           "asset_ids": ids, "rendered_seconds": round(seconds, 3),
                           "visual_source": row.get("source") or row.get("visual_asset_source")})
    expected_ids = {item["id"] for item in expected}
    missing = sorted(expected_ids - set(rendered))
    zero_duration = sorted(asset_id for asset_id in expected_ids if rendered.get(asset_id, 0.0) <= 0)
    return {
        "status": "passed" if not missing and not zero_duration else "failed",
        "expected_asset_count": len(expected_ids),
        "rendered_asset_count": len(expected_ids - set(missing)),
        "missing_asset_ids": missing,
        "zero_duration_asset_ids": zero_duration,
        "rendered_seconds": round(sum(rendered.values()), 3),
        "assets": [{**item, "rendered_seconds": round(rendered.get(item["id"], 0.0), 3),
                    "status": "rendered" if rendered.get(item["id"], 0.0) > 0 else "missing"}
                   for item in expected],
        "scenes": scenes,
    }


def _copy_outputs(workspace: Path, report: dict) -> dict:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    mapping = {
        "story_main.mp4": "book_deep_dive_main.mp4",
        "story_short.mp4": "book_deep_dive_short.mp4",
        "story_thumb.jpg": "book_deep_dive_thumb.jpg",
        "story_subs.ass": "book_deep_dive_subs.ass",
        "story_short_subs.ass": "book_deep_dive_short_subs.ass",
    }
    copied = []
    for source_name in OUTPUT_FILES:
        source = workspace / source_name
        if source.is_file():
            target_name = mapping.get(source_name, source_name)
            shutil.copy2(source, OUTPUT_DIR / target_name)
            copied.append(target_name)
    for directory_name in ("visual_qa_frames", "assets/branding"):
        source_dir = workspace / directory_name
        if source_dir.is_dir():
            target_dir = OUTPUT_DIR / directory_name.replace("/", "_")
            shutil.copytree(source_dir, target_dir, dirs_exist_ok=True)
    if "book_deep_dive_main.mp4" not in copied:
        raise RuntimeError("Mini Story 共用引擎沒有產生 story_main.mp4")
    if "book_deep_dive_subs.ass" not in copied:
        raise RuntimeError("Mini Story 共用引擎沒有產生 story_subs.ass")
    short_video_path = OUTPUT_DIR / "book_deep_dive_short.mp4"
    short_video_status = "passed" if short_video_path.is_file() and short_video_path.stat().st_size > 0 else "skipped"
    if short_video_status == "passed":
        from media.ffmpeg_utils import verify_media_output
        verify_media_output(
            str(short_video_path),
            require_audio=True,
            expected_dimensions=(1080, 1920),
        )
    else:
        print(
            "::warning::[Book Deep Dive] Shorts 未產生；保留主片與主片 QA 流程，"
            "不因可選 Shorts 失敗而阻擋整集完成或主片發布。"
        )

    # Replace only the shared Mini Story visual bookends. Its original mixed audio
    # stream is retained unchanged so Book Deep Dive uses exactly the same music.
    from media.book_deep_dive_branding import apply_brand_assets
    branding_audit = apply_brand_assets(workspace, OUTPUT_DIR / "book_deep_dive_main.mp4")
    report["branding_assets"] = branding_audit
    (OUTPUT_DIR / "BOOK_DEEP_DIVE_BRANDING.json").write_text(
        json.dumps(branding_audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    research = _read_json(RESEARCH_PATH)
    package = _read_json(PACKAGE_PATH)
    thumbnail_cover_audit = _apply_book_cover_thumbnail(report)
    broll_manifest_path = OUTPUT_DIR / "story_broll_manifest.json"
    broll_manifest = _read_json(broll_manifest_path) if broll_manifest_path.is_file() else {}
    broll_quality = audit_broll_quality(
        broll_manifest,
        min_match_ratio=float(os.environ.get("BOOK_DEEP_DIVE_MIN_BROLL_MATCH_RATIO", "0.30")),
        min_rendered_assets=2,
    )
    timeline_path = OUTPUT_DIR / "story_visual_timeline.json"
    timeline = json.loads(timeline_path.read_text(encoding="utf-8")) if timeline_path.is_file() else []
    manual_visual_quality = audit_manual_visual_assets(package, timeline)
    if manual_visual_quality["status"] == "failed":
        raise RuntimeError("Book Deep Dive 人工指定素材未完整進入最終視覺時間軸，禁止發布：" + json.dumps(manual_visual_quality, ensure_ascii=False))
    slide_titles = [
        str(slide.get("chapter_title") or slide.get("big") or "")
        for slide in (package.get("story") or {}).get("slides") or []
    ]
    chapters = _build_book_chapter_timestamps(slide_titles, timeline)
    sources = research.get("sources") or []
    book = research.get("book") or {}
    from scripts.book_deep_dive_catalog import episode_number as catalog_episode_number
    episode_number = catalog_episode_number(str(report.get("episode_id")))
    metadata_lines = [
        f"好書深潛 EP{episode_number}｜{book.get('title_zh') or report.get('topic')}",
        f"原著：{book.get('title_original') or ''}",
        f"作者：{book.get('author') or ''}",
        f"出版社：{book.get('publisher') or ''}｜出版日期：{book.get('publication_date') or ''}",
        "",
        "本集章節（依實際播報時間軸產生）：",
    ]
    metadata_lines.extend(f"{chapter['time']} {chapter['title']}" for chapter in chapters)
    metadata_lines.extend([
        "",
        "本集以書籍評論、歷史脈絡與延伸分析為主；書中出版時的敘事，與其後發生的事件分開說明。",
        "本節目為教育與資訊分享，不構成投資建議。",
        "",
        "參考資料：",
    ])
    metadata_lines.extend(f"- {source.get('title')}: {source.get('url')}" for source in sources)
    (OUTPUT_DIR / "BOOK_DEEP_DIVE_METADATA.txt").write_text("\n".join(metadata_lines) + "\n", encoding="utf-8")

    video = OUTPUT_DIR / "book_deep_dive_main.mp4"
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(video)],
        check=True, capture_output=True, text=True,
    )
    duration = float(probe.stdout.strip())
    min_seconds = int(os.environ.get("BOOK_DEEP_DIVE_MIN_DURATION_SECONDS", "600"))
    if duration < min_seconds:
        raise RuntimeError(
            f"成片長度 {duration / 60:.2f} 分鐘，低於 {min_seconds / 60:.1f} 分鐘正式驗收下限；"
            "停止發布。"
        )
    qa = {
        "status": "passed" if broll_quality["status"] == "passed" else "review_required",
        "episode_id": report.get("episode_id"),
        "target_minutes": int(report.get("target_minutes") or 20),
        "accepted_duration_minutes": report.get("accepted_duration_minutes") or [10, None],
        "estimated_duration": report.get("duration_estimate"),
        "spoken_chars": report.get("spoken_chars"),
        "duration_seconds": round(duration, 3),
        "duration_minutes": round(duration / 60, 3),
        "chapter_count": report.get("chapter_count"),
        "chapter_timestamps": chapters,
        "source_count": report.get("source_count"),
        "broll_quality": broll_quality,
        "manual_visual_quality": manual_visual_quality,
        "subtitle_file": "book_deep_dive_subs.ass",
        "video_file": "book_deep_dive_main.mp4",
        "short_video_file": "book_deep_dive_short.mp4" if short_video_status == "passed" else None,
        "short_video_status": short_video_status,
        "copied_outputs": copied,
        "thumbnail_cover": thumbnail_cover_audit,
        "branding_assets": branding_audit,
        "upload_enabled": False,
    }
    (OUTPUT_DIR / "BOOK_DEEP_DIVE_QA.json").write_text(
        json.dumps(qa, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return qa


def _materialize_pixabay_assets(package: dict, workspace: Path) -> list[dict]:
    """Resolve every explicitly selected Pixabay clip into the isolated render workspace."""
    from scripts.pixabay_manual_video import materialize_pixabay_video

    api_key = (os.environ.get("PIXABAY_API_KEY") or "").strip()
    downloads = []
    episode_id = str(package.get("episode_id") or "")
    for index, slide in enumerate((package.get("story") or {}).get("slides") or []):
        manual_assets = resolve_manual_visual_assets(slide)
        for manual in manual_assets:
            if not isinstance(manual, dict):
                continue
            library_key = str(manual.get("library_asset_key") or "").strip().lower()
            if library_key:
                if len(library_key) != 32 or any(ch not in "0123456789abcdef" for ch in library_key):
                    raise ValueError(f"素材庫素材 {manual.get('id')} 的 asset key 格式不合法")
                relative = str(manual.get("path") or "").strip().replace("\\\\", "/")
                if not relative.startswith("assets/media_library/files/") or ".." in Path(relative).parts:
                    raise ValueError("素材庫素材路徑不在共用素材庫目錄")
                output_path = (workspace / relative).resolve()
                allowed_root = (workspace / "assets" / "media_library").resolve()
                if allowed_root not in output_path.parents or not output_path.is_file():
                    raise ValueError(f"素材庫素材 {manual.get('id')} 在渲染工作區不存在")
                expected_digest = str(manual.get("content_sha256") or "").strip().lower()
                if expected_digest:
                    digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
                    if digest != expected_digest:
                        raise ValueError(f"素材庫素材 {manual.get('id')} SHA-256 不符，拒絕渲染")
                metadata = manual.get("library_metadata") or {}
                downloads.append({
                    "slide": index,
                    "id": manual.get("id"),
                    "library_asset_key": library_key,
                    "provider": metadata.get("provider"),
                    "source_id": metadata.get("source_id"),
                    "title": metadata.get("title"),
                    "creator": metadata.get("creator"),
                    "license": metadata.get("license"),
                    "license_url": metadata.get("license_url"),
                    "status": "reused_from_encrypted_media_library",
                })
                print(f"[Book Deep Dive] 已從加密素材庫取用：{manual.get('id')} ({library_key})")
                continue
            if not manual.get("source_url"):
                continue
            relative = str(manual.get("path") or "").strip()
            if not relative.startswith(f"assets/book_deep_dive/{episode_id}/"):
                raise ValueError("Pixabay 手動影片的暫存路徑不在本集素材目錄")
            output_path = (workspace / relative).resolve()
            allowed_root = (workspace / "assets" / "book_deep_dive").resolve()
            if allowed_root not in output_path.parents:
                raise ValueError("Pixabay 手動影片暫存路徑越界")
            metadata = materialize_pixabay_video(
                manual["source_url"],
                output_path,
                api_key,
                ROOT / ".cache" / "pixabay_manual_video",
            )
            manual["path"] = relative
            manual["pixabay_metadata"] = {
                key: metadata.get(key)
                for key in ("pixabay_id", "quality", "size_bytes", "title", "creator", "duration_seconds", "license_name", "license_url")
            }
            downloads.append({
                "slide": index,
                "id": manual.get("id"),
                "source_url": manual.get("source_url"),
                **manual["pixabay_metadata"],
                "status": "downloaded_to_temporary_workspace",
            })
            print(
                f"[Book Deep Dive] Pixabay 素材已暫存：{manual.get('id')} "
                f"({metadata.get('size_bytes', 0) // 1024} KB; {metadata.get('quality')})"
            )
    return downloads

def _shared_renderer_contract(research: dict) -> dict:
    """Pass each book's narration limits into the shared Mini Story parser and TTS engine."""
    policy = (research or {}).get("editorial_policy") or {}
    narration = policy.get("narration_target_chars") or {}
    accepted = policy.get("accepted_duration_minutes") or {}
    is_legacy_ep01 = str((research or {}).get("episode_id") or "") == "crypto_king"
    minimum = TARGET_MIN_CHARS if is_legacy_ep01 else int(narration.get("min") or TARGET_MIN_CHARS)
    maximum = 100000  # Technical parser guard only; no editorial upper limit.
    max_minutes = accepted.get("max")
    if minimum < 500 or maximum < minimum or maximum > 100000:
        raise ValueError("本集口播字元範圍不符合共用 Mini Story 引擎限制")
    if max_minutes is not None and (float(max_minutes) < 10 or float(max_minutes) > 10000):
        raise ValueError("本集語音分鐘數設定不合法")
    values = {}
    for label in ("SMALL", "MEDIUM", "LONG", "VERY_LONG"):
        values[f"MINI_STORY_TARGET_{label}_MIN_CHARS"] = str(minimum)
        values[f"MINI_STORY_TARGET_{label}_MAX_CHARS"] = str(maximum)
    values["MINI_STORY_MAX_PRE_TTS_CHARS"] = "100000"
    values["MINI_STORY_MAX_NARRATION_MINUTES"] = str(max_minutes) if max_minutes is not None else "unlimited"
    return values


def render() -> dict:
    package, report = prepare()
    if OUTPUT_DIR.exists():
        shutil.rmtree(OUTPUT_DIR)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".book_deep_dive_", dir=str(ROOT)) as temp:
        workspace = Path(temp)
        _copy_root_into_workspace(workspace)
        pixabay_downloads = _materialize_pixabay_assets(package, workspace)
        (workspace / "BOOK_DEEP_DIVE.json").write_text(
            json.dumps(package, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        if pixabay_downloads:
            report["pixabay_video_assets"] = pixabay_downloads
            PRECHECK_PATH.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        env = os.environ.copy()
        min_final_seconds = int(env.get("BOOK_DEEP_DIVE_MIN_DURATION_SECONDS", "600"))
        env.pop("BOOK_DEEP_DIVE_MAX_DURATION_SECONDS", None)
        env.pop("BOOK_DEEP_DIVE_MAX_SPEECH_SECONDS", None)
        fixed_branding_seconds = 31.5
        env.update({
            "BOOK_DEEP_DIVE_MIN_SPEECH_SECONDS": str(max(1, min_final_seconds - fixed_branding_seconds)),
            "PYTHONPATH": str(ROOT) + os.pathsep + env.get("PYTHONPATH", ""),
            "PYTHONDONTWRITEBYTECODE": "1",
            "TORCH_HOME": str(workspace / ".cache" / "torch"),
            "HF_HOME": str(workspace / ".cache" / "huggingface"),
            "TEST_MODE": "true",
            "ENABLE_YOUTUBE_UPLOAD": "false",
            "MINI_STORY_PREBUILT_FILE": "BOOK_DEEP_DIVE.json",
            "MINI_STORY_TARGET_SMALL_SOURCE_MAX": "30000",
            "MINI_STORY_TARGET_MEDIUM_SOURCE_MAX": "60000",
            "MINI_STORY_TARGET_LONG_SOURCE_MAX": "90000",
            "MINI_STORY_JOB_TIMEOUT_MINUTES": "240",
            "ASR_AUDIT_ENABLED": "true",
            "REVIDEO_ENABLED": "true",
            "ENABLE_YOUTUBE_UPLOAD": "false",
        })
        env.update(_shared_renderer_contract(_read_json(RESEARCH_PATH)))
        env["PYTHONUNBUFFERED"] = "1"
        command = [sys.executable, "-u", "build_minimal_story.py"]
        started = time.monotonic()
        last_output = started
        output_tail = []
        with (OUTPUT_DIR / "production_render.log").open("w", encoding="utf-8") as log_file:
            runner = subprocess.Popen(
                command, cwd=workspace, env=env, text=True,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=1,
            )
            lines = queue.Queue()
            def _pump_renderer_output():
                try:
                    for line in runner.stdout:
                        lines.put(line)
                finally:
                    lines.put(None)
            reader = threading.Thread(target=_pump_renderer_output, daemon=True)
            reader.start()
            stream_closed = False
            while not stream_closed or runner.poll() is None:
                try:
                    line = lines.get(timeout=60)
                except queue.Empty:
                    elapsed = int(time.monotonic() - started)
                    silent = int(time.monotonic() - last_output)
                    heartbeat = (
                        f"[Book Deep Dive Heartbeat] renderer_running=true "
                        f"elapsed_seconds={elapsed} seconds_since_last_log={silent}\\n"
                    )
                    log_file.write(heartbeat)
                    log_file.flush()
                    print(heartbeat, end="", flush=True)
                    continue
                if line is None:
                    stream_closed = True
                    continue
                last_output = time.monotonic()
                log_file.write(line)
                log_file.flush()
                print(line, end="", flush=True)
                output_tail.append(line)
                if len(output_tail) > 160:
                    output_tail.pop(0)
            return_code = runner.wait()
            reader.join(timeout=5)
        if return_code:
            raise RuntimeError(
                "共用 Mini Story 渲染失敗；完整記錄已保存於 "
                "book_deep_dive_output/production_render.log\\n"
                + "".join(output_tail)[-5000:]
            )
        qa = _copy_outputs(workspace, report)
    return qa


def publish() -> dict:
    if os.environ.get("TEST_MODE", "true").strip().lower() == "true":
        raise RuntimeError("TEST_MODE=true 禁止 YouTube 上傳")
    if os.environ.get("ENABLE_YOUTUBE_UPLOAD", "false").strip().lower() != "true":
        raise RuntimeError("必須明確設定 ENABLE_YOUTUBE_UPLOAD=true")
    qa_path = OUTPUT_DIR / "BOOK_DEEP_DIVE_QA.json"
    visual_path = OUTPUT_DIR / "visual_quality_2_report.json"
    if not qa_path.is_file() or not visual_path.is_file():
        raise RuntimeError("缺少影片或視覺 QA 報告，禁止發布")
    qa = _read_json(qa_path)
    visual = _read_json(visual_path)
    manual_visual = qa.get("manual_visual_quality") or {}
    if manual_visual.get("status") not in {"passed", "not_configured"}:
        raise RuntimeError("人工指定素材未通過成片時間軸驗收，禁止發布")
    if qa.get("status") != "passed" or visual.get("status") != "passed":
        raise RuntimeError("影片 QA 或 Visual Quality 2.0 未通過，禁止發布")
    video = OUTPUT_DIR / "book_deep_dive_main.mp4"
    thumb = OUTPUT_DIR / "book_deep_dive_thumb.jpg"
    subtitles = OUTPUT_DIR / "book_deep_dive_subs.ass"
    short_video = OUTPUT_DIR / "book_deep_dive_short.mp4"
    for path in (video, thumb, subtitles):
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"發布素材不存在或為空：{path.name}")
    metadata = OUTPUT_DIR / "BOOK_DEEP_DIVE_METADATA.txt"
    description = metadata.read_text(encoding="utf-8") if metadata.is_file() else ""
    from youtube_uploader import build_youtube_client, upload_episode_outputs

    youtube = build_youtube_client(default=True)
    if youtube is None:
        raise RuntimeError("YouTube 用戶端未建立，停止發布")
    research = _read_json(RESEARCH_PATH)
    book = research.get("book") or {}
    from scripts.book_deep_dive_catalog import episode_number as catalog_episode_number
    episode_number = catalog_episode_number(EPISODE_ID)
    episode_title = str(book.get("title_zh") or "好書深潛")
    result = upload_episode_outputs(
        youtube,
        main_video_path=str(video),
        thumb_path=str(thumb),
        main_title=f"好書深潛 EP{episode_number}｜{episode_title}",
        main_description=description,
        tags=["好書深潛", episode_title, str(book.get("title_original") or ""), "比特幣", "以太坊", "穩定幣", "幣看深潛"],
        show_dca=False,
        cur_p=0,
        btc_pct=0.0,
        fng_num=None,
        is_test=False,
        short_video_path=str(OUTPUT_DIR / "book_deep_dive_short.mp4") if (OUTPUT_DIR / "book_deep_dive_short.mp4").is_file() else None,
        short_title=f"好書深潛 EP{episode_number}｜{episode_title} #Shorts",
        today_str=datetime.now().strftime("%Y%m%d"),
        short_description=(f"📚 想看完整內容，請觀看本頻道《幣看深潛》EP{episode_number} 正片。\n▶️ 完整正片：{{main_video_url}}\n\n本影片為好書分享與評論，非投資建議。\n#Shorts #好書深潛 #比特幣 #幣看深潛"),
        short_asset="好書深潛 Shorts",
        privacy_status=os.environ.get("BOOK_DEEP_DIVE_PRIVACY_STATUS", "unlisted"),
        publish_engagement=False,
        add_to_playlist=False,
        main_asset="好書深潛主片",
        main_thumbnail_asset="好書深潛封面",
    )
    (OUTPUT_DIR / "BOOK_DEEP_DIVE_UPLOAD_RESULT.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Book Deep Dive production pipeline")
    parser.add_argument("--validate-only", action="store_true", help="Validate package contracts without AI generation or rendering")
    parser.add_argument("--preflight", action="store_true", help="Estimate duration and perform at most two source-grounded script expansions")
    parser.add_argument("--render", action="store_true")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--episode-id", default=os.environ.get("BOOK_DEEP_DIVE_EPISODE_ID", "crypto_king"))
    parser.add_argument("--book-title", default=os.environ.get("BOOK_DEEP_DIVE_BOOK_TITLE", ""))
    args = parser.parse_args()
    if args.book_title:
        from scripts.book_deep_dive_catalog import resolve_episode
        args.episode_id = resolve_episode(args.book_title)["episode_id"]
    configure_episode(args.episode_id)
    if sum((args.validate_only, args.preflight, args.render, args.publish)) != 1:
        parser.error("choose exactly one of --validate-only, --preflight, --render, --publish")
    if args.validate_only:
        script_text = SCRIPT_PATH.read_text(encoding="utf-8-sig")
        research = _read_json(RESEARCH_PATH)
        package, report = _build_package(script_text, research)
        narration_range = report.get("narration_target_chars") or [TARGET_MIN_CHARS, TARGET_MAX_CHARS]
        report["renderer_package_audit"] = _validate_renderer_package(
            script_text, package,
            target_min_chars=int(narration_range[0]),
            target_max_chars=int(narration_range[1]),
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.preflight:
        _package, report = prepare()
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.render:
        print(json.dumps(render(), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(publish(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
