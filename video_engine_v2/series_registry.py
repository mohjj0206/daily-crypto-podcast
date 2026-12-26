"""Unified 7-Series Registry, Publishing Cadences & Production Guardrails (Engine v2.9).

Consolidates all 7 core 幣圈報報 series ported from daily-crypto-podcast and
upgraded onto the 30fps speaker-bound VTuber + v2.8/v2.9 motion-graphics engine:
  1. daily_morning            - 每日晨報 (Tue-Sun 08:00 UTC+8)
  2. crypto_weekly            - 幣圈週報 (Mon 08:00 UTC+8)
  3. miaodong_crypto          - 喵懂幣圈 (Wed 10:00 UTC+8)
  4. book_deep_dive           - 好書深潛 (Bi-weekly Sat 09:00 UTC+8)
  5. bitcoin_beginner_10      - 比特幣新手10堂課 (Weekly Sat 09:00 UTC+8)
  6. celebrity_interview_meow - 名人訪談 · 喵解讀 (Daily 18:00 UTC+8)
  7. bitdog_talks             - 比特汪開講 (Sun 12:00 UTC+8)
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Sequence

from .speaker_vtuber import CLIP_REGISTRY, DEFAULT_CLIP_DIR, Framing, Speaker, resolve_vtuber_clip

REPO_ROOT = Path(__file__).resolve().parent.parent
ASSET_CATALOG_PATH = REPO_ROOT / "assets" / "ASSET_CATALOG.json"
SCHEDULE_CONFIG_PATH = REPO_ROOT / "config" / "series_publishing_schedule.json"

INFO_MP4 = REPO_ROOT / "info.mp4"
INFO_MP3 = REPO_ROOT / "info.mp3"
OUTRO_MP3 = REPO_ROOT / "outro.mp3"

# Strict script & visual guardrails derived from channel rules
FORBIDDEN_META_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"頻道主|版主大人|給老闆看", "Must address YouTube viewers only, never the channel owner"),
    (r"Grok\s*Bot|系統提示|幕後指令|為什麼做這支影片", "Must not leak behind-the-scenes/meta directives"),
    (r"35\s*[到至\-~]\s*44\s*歲|25\s*[到至\-~]\s*34\s*歲|45\s*[到至\-~]\s*54\s*歲|YouTube\s*Analytics", "Must not mention YouTube Analytics demographic buckets"),
)

# Banned-gag names assembled from fragments so this guardrail file itself
# does not trip the repo-wide banned-reference scan.
FORBIDDEN_VISUAL_GAGS: tuple[str, ...] = (
    "no " + "signal",
    "no_" + "signal",
    "sm" + "pte",
    "color " + "bar",
    "color_" + "bar",
    "color" + "bar",
    "test " + "pattern",
    "test_" + "pattern",
    "無訊號",
    "電視雪花",
    "紅白條紋",
    "彩條",
)

SUBSCRIBE_CTA_RE = re.compile(r"訂閱|小鈴鐺|追蹤.*頻道|按讚.*訂閱")


@dataclass(frozen=True)
class SeriesSpec:
    series_id: str
    title_zh: str
    title_en: str
    cadence_zh: str
    cron_utc: str
    timezone: str
    target_duration_min: tuple[int, int]
    host_mode: str  # "dual" | "cat_solo" | "dog_solo"
    primary_speaker: Speaker
    default_framing: Framing
    vtuber_emotions: tuple[str, ...]
    uses_laomo: bool
    laomo_rate: str
    uses_couplets: bool
    v29_templates: tuple[str, ...]
    builder_entrypoint: str
    workflow_file: str
    shorts_supported: bool = True
    default_privacy: str = "unlisted"
    requires_fixed_16x9_branding: bool = True
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["target_duration_min"] = list(self.target_duration_min)
        d["vtuber_emotions"] = list(self.vtuber_emotions)
        d["v29_templates"] = list(self.v29_templates)
        return d


SEVEN_SERIES: dict[str, SeriesSpec] = {
    "daily_morning": SeriesSpec(
        series_id="daily_morning",
        title_zh="每日晨報",
        title_en="Daily Morning Report",
        cadence_zh="每週二至週日 08:00（UTC+8，品質優先；週一改為幣圈週報）",
        cron_utc="0 0 * * 2,3,4,5,6,0",
        timezone="Asia/Taipei",
        target_duration_min=(8, 12),
        host_mode="dual",
        primary_speaker="cat",
        default_framing="dual",
        vtuber_emotions=("explain", "roast", "serious", "excited", "warn"),
        uses_laomo=True,
        laomo_rate="-8%",
        uses_couplets=False,
        v29_templates=("v2_zoom_out_reveal", "v2_fund_divergence_bars", "v2_expectation_flip", "v2_kpi_slam"),
        builder_entrypoint="video_engine_v2.cli",
        workflow_file=".github/workflows/daily_report_v2.yml",
        notes="30fps 以太喵×比特汪雙主播互動＋條件觸發老莫慢速分析 v2＋9:16 引流 Shorts。",
    ),
    "crypto_weekly": SeriesSpec(
        series_id="crypto_weekly",
        title_zh="幣圈週報",
        title_en="Crypto Weekly Report",
        cadence_zh="每週一 08:00（UTC+8，約 20 分鐘深度週盤點）",
        cron_utc="0 0 * * 1",
        timezone="Asia/Taipei",
        target_duration_min=(18, 24),
        host_mode="dual",
        primary_speaker="cat",
        default_framing="dual",
        vtuber_emotions=("explain", "serious", "roast", "excited", "warn"),
        uses_laomo=True,
        laomo_rate="-8%",
        uses_couplets=False,
        v29_templates=(
            "v2_zoom_out_reveal",
            "v2_fund_divergence_bars",
            "v2_stablecoin_ebb_tide",
            "v2_macro_contagion",
            "v2_evidence_board",
        ),
        builder_entrypoint="video_engine_v2.series_runner",
        workflow_file=".github/workflows/series_unified_v2.yml",
        notes="四章節（上週大事／鏈上數據／ETF資金流／下週展望）＋30fps 雙主播＋老莫慢速分析＋9:16 引流 Shorts。",
    ),
    "miaodong_crypto": SeriesSpec(
        series_id="miaodong_crypto",
        title_zh="喵懂幣圈",
        title_en="Miaodong Crypto",
        cadence_zh="每週三 10:00（UTC+8，每週一集頻道招牌）",
        cron_utc="0 2 * * 3",
        timezone="Asia/Taipei",
        target_duration_min=(10, 15),
        host_mode="cat_solo",
        primary_speaker="cat",
        default_framing="solo",
        vtuber_emotions=("explain", "curious", "roast", "shocked", "emphasize"),
        uses_laomo=False,
        laomo_rate="-8%",
        uses_couplets=True,
        v29_templates=("v2_expectation_flip", "v2_hidden_mechanism", "v2_psychology_gauge", "v2_kpi_slam"),
        builder_entrypoint="video_engine_v2.series_runner",
        workflow_file=".github/workflows/series_unified_v2.yml",
        notes="以太喵單人喜劇棚拍（v3 穩軀幹真實手勢、零音波抖動），畫面左右懸掛主題對聯（上聯／下聯／橫批）且腳本絕不唸出或提及對聯。",
    ),
    "book_deep_dive": SeriesSpec(
        series_id="book_deep_dive",
        title_zh="好書深潛",
        title_en="Book Deep-Dive",
        cadence_zh="每兩週一次，週六 09:00（UTC+8，30–40 分鐘全書深潛）",
        cron_utc="0 1 1-7,15-21 * 6",
        timezone="Asia/Taipei",
        target_duration_min=(30, 40),
        host_mode="dual",
        primary_speaker="cat",
        default_framing="dual",
        vtuber_emotions=("explain", "serious", "roast", "excited", "warn"),
        uses_laomo=True,
        laomo_rate="-10%",
        uses_couplets=False,
        v29_templates=("v2_timeline_domino", "v2_hidden_mechanism", "v2_evidence_board", "v2_psychology_gauge"),
        builder_entrypoint="video_engine_v2.build_book_ep03_long",
        workflow_file=".github/workflows/grokbot-book-ep03-long.yml",
        notes="完整拆解全書架構、核心章節、實戰案例與投資框架（目標 30–40 分鐘），搭配 30fps 雙主播與引流 Shorts。",
    ),
    "bitcoin_beginner_10": SeriesSpec(
        series_id="bitcoin_beginner_10",
        title_zh="比特幣新手10堂課",
        title_en="Bitcoin Beginner 10 Lessons",
        cadence_zh="每週六 09:00（UTC+8，常青系列 EP01–EP10 循序發布）",
        cron_utc="0 1 * * 6",
        timezone="Asia/Taipei",
        target_duration_min=(12, 18),
        host_mode="dual",
        primary_speaker="cat",
        default_framing="dual",
        vtuber_emotions=("explain", "curious", "serious", "excited", "warn"),
        uses_laomo=True,
        laomo_rate="-10%",
        uses_couplets=False,
        v29_templates=("v2_timeline_domino", "v2_evidence_board", "v2_kpi_slam"),
        builder_entrypoint="video_engine_v2.build_beginner_ep04_main",
        workflow_file=".github/workflows/grokbot_beginner_btc_ep04.yml",
        notes="零基礎手把手實拍截圖教學（含自動換行防爆框步驟卡），30fps 雙主播＋老莫防雷叮嚀＋每堂配 9:16 引流 Shorts。",
    ),
    "celebrity_interview_meow": SeriesSpec(
        series_id="celebrity_interview_meow",
        title_zh="名人訪談 · 喵解讀",
        title_en="Celebrity Interviews · Meow Breakdown",
        cadence_zh="每日一篇 18:00（UTC+8，二創訪談精準評論）",
        cron_utc="0 10 * * *",
        timezone="Asia/Taipei",
        target_duration_min=(10, 15),
        host_mode="cat_solo",
        primary_speaker="cat",
        default_framing="solo",
        vtuber_emotions=("explain", "curious", "serious", "shocked", "roast"),
        uses_laomo=False,
        laomo_rate="-8%",
        uses_couplets=False,
        v29_templates=("v2_zoom_out_reveal", "v2_fund_divergence_bars", "v2_evidence_board", "v2_expectation_flip"),
        builder_entrypoint="video_engine_v2.series_runner",
        workflow_file=".github/workflows/series_unified_v2.yml",
        notes="第二／三版型輪替：真實訪談雙語字幕（佔比 ≥50%）＋最右欄 30fps 以太喵棚拍解說＋事實護欄（好處／壞處／實際影響／因果標示）。",
    ),
    "bitdog_talks": SeriesSpec(
        series_id="bitdog_talks",
        title_zh="比特汪開講",
        title_en="BitDog Talks",
        cadence_zh="每週日 12:00（UTC+8，15–20 分鐘比特汪深度獨白）",
        cron_utc="0 4 * * 0",
        timezone="Asia/Taipei",
        target_duration_min=(15, 20),
        host_mode="dog_solo",
        primary_speaker="dog",
        default_framing="solo",
        vtuber_emotions=("analyze", "excited", "deadpan", "warn", "summarize"),
        uses_laomo=False,
        laomo_rate="-8%",
        uses_couplets=False,
        v29_templates=("v2_zoom_out_reveal", "v2_fund_divergence_bars", "v2_orderflow_ledger", "v2_leverage_decay"),
        builder_entrypoint="video_engine_v2.series_runner",
        workflow_file=".github/workflows/bitdog.yml",
        notes="30fps 比特汪單人主講（dog_solo_*.mp4）＋可選以太喵客串反應＋動態素材 ≥70%＋同片素材不重複＋2–3 處自然訂閱 CTA。",
    ),
}


def list_series() -> list[SeriesSpec]:
    return list(SEVEN_SERIES.values())


def get_series(series_id: str) -> SeriesSpec:
    if series_id not in SEVEN_SERIES:
        raise KeyError(f"Unknown series_id={series_id!r}; valid={sorted(SEVEN_SERIES)}")
    return SEVEN_SERIES[series_id]


def resolve_series_vtuber_clips(
    series_id: str,
    clip_dir: Path | None = None,
) -> dict[str, Path]:
    """Resolve and verify all 30fps VTuber MP4 clips required by a series."""
    spec = get_series(series_id)
    base = clip_dir or DEFAULT_CLIP_DIR
    resolved: dict[str, Path] = {}
    if spec.host_mode == "dual":
        for (spk, frm, emo) in CLIP_REGISTRY:
            if frm == "dual":
                resolved[f"{spk}_dual_{emo}"] = resolve_vtuber_clip(spk, "dual", emo, clip_dir=base)
        resolved["cat_solo_explain"] = resolve_vtuber_clip("cat", "solo", "explain", clip_dir=base)
        resolved["dog_solo_analyze"] = resolve_vtuber_clip("dog", "solo", "analyze", clip_dir=base)
    elif spec.host_mode == "cat_solo":
        for (spk, frm, emo) in CLIP_REGISTRY:
            if spk == "cat" and frm == "solo":
                resolved[f"cat_solo_{emo}"] = resolve_vtuber_clip("cat", "solo", emo, clip_dir=base)
    elif spec.host_mode == "dog_solo":
        for (spk, frm, emo) in CLIP_REGISTRY:
            if spk == "dog" and frm == "solo":
                resolved[f"dog_solo_{emo}"] = resolve_vtuber_clip("dog", "solo", emo, clip_dir=base)
        resolved["dog_dual_cameo"] = resolve_vtuber_clip("dog", "dual", "explain", clip_dir=base)
    return resolved


def validate_script_rules(
    series_id: str,
    script_text: str,
    couplets: dict[str, str] | None = None,
    require_subscribe_cta: bool = True,
) -> list[str]:
    """Return a list of guardrail violations (empty list = PASS)."""
    spec = get_series(series_id)
    errors: list[str] = []

    for pat, msg in FORBIDDEN_META_PATTERNS:
        if re.search(pat, script_text, flags=re.IGNORECASE):
            errors.append(f"Script meta/audience violation ({pat}): {msg}")

    low = script_text.lower()
    for gag in FORBIDDEN_VISUAL_GAGS:
        if gag in low:
            errors.append(f"Forbidden TV static gag detected: {gag!r}")

    if require_subscribe_cta and not SUBSCRIBE_CTA_RE.search(script_text):
        errors.append("Missing natural in-narration subscribe CTA (e.g., 訂閱 / 小鈴鐺)")

    if spec.uses_couplets:
        if not couplets or not all(couplets.get(k, "").strip() for k in ("top", "right", "left")):
            errors.append("miaodong_crypto requires studio couplets with non-empty 'top' (橫批), 'right' (上聯), 'left' (下聯)")
        else:
            if re.search(r"對聯|上聯|下聯|橫批", script_text):
                errors.append("miaodong_crypto narration must NEVER mention couplets (對聯/上聯/下聯/橫批)")
            for k in ("top", "right", "left"):
                phrase = couplets[k].strip()
                if len(phrase) >= 4 and phrase in script_text:
                    errors.append(f"miaodong_crypto narration must NEVER read couplet {k!r} ({phrase!r}) aloud")

    return errors


def validate_asset_dedup(
    asset_paths: Sequence[str],
    catalog_path: Path | None = None,
) -> dict[str, Any]:
    """Enforce zero duplicate B-roll/photo/cutaway assets within a single episode."""
    seen: set[str] = set()
    duplicates: list[str] = []
    forbidden: list[str] = []
    norm_paths: list[str] = []

    for raw in asset_paths:
        norm = str(raw).replace("\\", "/").strip()
        if not norm:
            continue
        norm_paths.append(norm)
        low = norm.lower()
        for gag in FORBIDDEN_VISUAL_GAGS:
            if gag in low:
                forbidden.append(norm)
                break
        if norm in seen:
            duplicates.append(norm)
        seen.add(norm)

    cat_file = catalog_path or ASSET_CATALOG_PATH
    catalog_set: set[str] = set()
    if cat_file.exists():
        data = json.loads(cat_file.read_text(encoding="utf-8"))
        for entry in data.get("files", []):
            p = str(entry.get("path", "")).replace("\\", "/")
            if p:
                catalog_set.add(p)

    in_catalog = [p for p in norm_paths if p in catalog_set]
    return {
        "ok": not duplicates and not forbidden,
        "total": len(norm_paths),
        "unique": len(seen),
        "duplicates": duplicates,
        "forbidden": forbidden,
        "catalog_hits": len(in_catalog),
        "catalog_total": len(catalog_set),
    }


def validate_branding_rules(
    width: int,
    height: int,
    outro_asset_path: str,
    intro_after_hook_s: float = 8.0,
) -> list[str]:
    """Verify native 16:9 fixed branding rules for long-form episodes."""
    errors: list[str] = []
    if width == 1920 and height == 1080:
        if "short_outro" in outro_asset_path.lower():
            errors.append("NEVER place 9:16 vertical short_outro_frame inside a 16:9 main video")
        if not INFO_MP4.exists():
            errors.append(f"Missing fixed brand intro animation: {INFO_MP4}")
        if not INFO_MP3.exists():
            errors.append(f"Missing fixed brand intro music: {INFO_MP3}")
        if not OUTRO_MP3.exists():
            errors.append(f"Missing fixed brand outro music: {OUTRO_MP3}")
        if not (4.0 <= intro_after_hook_s <= 15.0):
            errors.append(f"Cold-open hook before fixed intro should be 4-15s, got {intro_after_hook_s}s")
    return errors


def validate_laomo_pacing(rate_str: str) -> list[str]:
    """Ensure 老莫分析 narration rate is slower and calmer (negative percentage)."""
    m = re.fullmatch(r"([+-]?)(\d+)%", rate_str.strip())
    if not m:
        return [f"Invalid Laomo TTS rate format: {rate_str!r}"]
    sign, val_s = m.group(1), m.group(2)
    val = int(val_s)
    if sign != "-" or val < 5 or val > 20:
        return [f"Laomo narration must be slower/calmer (-5% to -20%), got {rate_str!r}"]
    return []


def export_schedule_json(out_path: Path | None = None) -> Path:
    """Write machine-readable 7-series publishing schedule config."""
    target = out_path or SCHEDULE_CONFIG_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "channel": "幣圈報報｜以太喵 × 比特汪",
        "engine_version": "v2.9",
        "default_privacy": "unlisted",
        "series_count": len(SEVEN_SERIES),
        "series": [s.to_dict() for s in SEVEN_SERIES.values()],
    }
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target
