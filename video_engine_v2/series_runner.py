#!/usr/bin/env python3
"""Unified CLI for all 7 upgraded 幣圈報報 v2.9 video series."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from PIL import Image

from .series_registry import (
    SEVEN_SERIES,
    export_schedule_json,
    get_series,
    list_series,
    resolve_series_vtuber_clips,
    validate_asset_dedup,
    validate_branding_rules,
    validate_laomo_pacing,
    validate_script_rules,
)
from .series_video_builder import (
    build_series_companion_shorts_mp4,
    build_series_main_mp4,
)
from .series_studio_renderers import (
    render_bitdog_talks_stage_frame,
    render_celebrity_interview_frame,
    render_miaodong_couplet_studio_frame,
    render_weekly_report_dashboard_frame,
)


def validate_series_episode(series_id: str, episode_path: Path | None = None) -> dict[str, Any]:
    spec = get_series(series_id)
    clips = resolve_series_vtuber_clips(series_id)
    errors: list[str] = []

    errors.extend(validate_branding_rules(1920, 1080, "media/branding.py::main_outro.mp4", intro_after_hook_s=8.0))
    if spec.uses_laomo:
        errors.extend(validate_laomo_pacing(spec.laomo_rate))

    dedup_report: dict[str, Any] = {"ok": True, "total": 0, "unique": 0, "duplicates": [], "forbidden": []}
    if episode_path and episode_path.exists():
        ep = json.loads(episode_path.read_text(encoding="utf-8"))
        texts: list[str] = []
        assets: list[str] = []
        for key in ("beats", "scenes", "segments"):
            for item in ep.get(key, []) or []:
                if isinstance(item, dict):
                    for tk in ("text", "narration", "subtitle", "script"):
                        if item.get(tk):
                            texts.append(str(item[tk]))
                    for ak in ("broll", "photo", "asset", "video", "image"):
                        if item.get(ak):
                            assets.append(str(item[ak]))
        if ep.get("script_text"):
            texts.append(str(ep["script_text"]))
        full_text = "\n".join(texts)
        if full_text.strip():
            errors.extend(validate_script_rules(series_id, full_text, couplets=ep.get("couplets")))
        dedup_report = validate_asset_dedup(assets)
        if not dedup_report["ok"]:
            errors.append(f"Asset dedup/safety failed: dup={dedup_report['duplicates']}, forbidden={dedup_report['forbidden']}")

    return {
        "series_id": series_id,
        "title_zh": spec.title_zh,
        "cadence_zh": spec.cadence_zh,
        "cron_utc": spec.cron_utc,
        "default_privacy": spec.default_privacy,
        "vtuber_clips_verified": len(clips),
        "dedup": dedup_report,
        "errors": errors,
        "ok": len(errors) == 0,
    }


def smoke_render_series(series_id: str, out_dir: Path) -> Path:
    """Render a verified 1920x1080 studio preview PNG for the given series."""
    spec = get_series(series_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    if series_id == "miaodong_crypto":
        arr = render_miaodong_couplet_studio_frame(
            title="為什麼巨鯨都在恐慌時默默吸籌？",
            subtitle="記得先訂閱幣圈報報，我們用 3 個鏈上指標拆解給你看。",
            couplets={"top": "穩住別慌", "right": "散戶割肉心發涼", "left": "巨鯨冷錢包滿倉"},
        )
    elif series_id == "celebrity_interview_meow":
        arr = render_celebrity_interview_frame(
            headline="聯準會轉向？華爾街銀行家揭開比特幣流動性真相",
            guest_credit="Caitlin Long · Custodia Bank · 2026",
            impact_summary="• 好處：機構合規託管門檻下降\n• 壞處：短期波動仍受美元流動性牽制\n• 因果標示：時間重合，尚未證實單一因果",
            bilingual_zh="真正的流動性轉折，往往發生在多數人還在觀望的時候。",
            bilingual_en="Real liquidity shifts happen while most investors are still waiting.",
        )
    elif series_id == "bitdog_talks":
        arr = render_bitdog_talks_stage_frame(
            headline="18 天流出 17 億美元：這波 ETF 換手誰在接盤？",
            kpi_pill="核心結論：單日 +2.82 億只是雜訊，18 天淨流向才是真相",
            subtitle="喜歡這種硬核鏈上拆解，記得訂閱幣圈報報並開啟小鈴鐺。",
        )
    else:
        arr = render_weekly_report_dashboard_frame(
            week_label="2026 W52",
            chapter_title=f"{spec.title_zh}｜30fps 雙主播＋v2.9 視覺引擎",
            metrics=(
                ("BTC 週線收盤", "$87,420", "量縮築底，長線籌碼鎖定"),
                ("現貨 ETF 淨流", "-$17.0 億", "18 日結構性換手觀察"),
                ("恐懼貪婪指數", "24（恐懼）", "歷史低檔區間分批評估"),
            ),
            subtitle="歡迎回到幣圈報報，訂閱頻道陪你用數據看懂每一週的市場轉折。",
        )
    out_png = out_dir / f"smoke_{series_id}.png"
    Image.fromarray(arr).save(out_png)
    return out_png


def main() -> None:
    ap = argparse.ArgumentParser(description="幣圈報報 7-Series Unified v2.9 Runner")
    ap.add_argument("--list", action="store_true", help="List all 7 series and their publishing schedules")
    ap.add_argument("--export-schedule", action="store_true", help="Export config/series_publishing_schedule.json")
    ap.add_argument("--series", choices=sorted(SEVEN_SERIES), help="Target series ID")
    ap.add_argument("--validate", type=Path, default=None, help="Optional episode JSON to validate")
    ap.add_argument("--smoke-render", type=Path, default=None, help="Output directory for 1920x1080 smoke PNG")
    ap.add_argument("--build-mp4", type=Path, default=None, help="Output path for real 1920x1080@30fps branded MP4")
    ap.add_argument("--shorts-out", type=Path, default=None, help="Output path for real 1080x1920@30fps 9:16 Shorts MP4")
    ap.add_argument("--fast-smoke", action="store_true", help="Short fast-smoke duration for CI/verification builds")
    args = ap.parse_args()

    if args.export_schedule:
        p = export_schedule_json()
        print(f"Exported schedule: {p}")

    if args.list:
        for s in list_series():
            print(f"- {s.series_id:24s} | {s.title_zh:12s} | {s.cron_utc:18s} | {s.cadence_zh}")

    if args.series:
        res = validate_series_episode(args.series, args.validate)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        if not res["ok"]:
            raise SystemExit(1)
        if args.smoke_render:
            png = smoke_render_series(args.series, args.smoke_render)
            print(f"Smoke rendered: {png}")
        if args.build_mp4:
            ep_data = json.loads(args.validate.read_text(encoding="utf-8")) if (args.validate and args.validate.exists()) else None
            mp4_rep = build_series_main_mp4(args.series, args.build_mp4, episode_data=ep_data, fast_smoke=args.fast_smoke)
            print(json.dumps(mp4_rep, ensure_ascii=False, indent=2))
        if args.shorts_out:
            sh_rep = build_series_companion_shorts_mp4(args.series, args.shorts_out, fast_smoke=args.fast_smoke)
            print(json.dumps(sh_rep, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
