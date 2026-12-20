#!/usr/bin/env python3
"""Formalized CLI for 幣圈報報 30fps Video Production Engine v2 (+ optional Laomo & 9:16 Shorts)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .pipeline import run_episode
from .shorts_builder import build_companion_short


def main() -> None:
    parser = argparse.ArgumentParser(description="幣圈報報 30fps VTuber & Borderless Motion Graphics Engine v2")
    parser.add_argument("--episode", required=True, help="Path to episode JSON definition")
    parser.add_argument("--out", required=True, help="Output MP4 path")
    parser.add_argument("--work-dir", default=None, help="Optional intermediate work directory")
    parser.add_argument("--contact-sheet", default=None, help="Optional 16-tile contact sheet JPG output path")
    parser.add_argument("--laomo-mp4", default=None, help="Optional pre-rendered Laomo analysis MP4 spliced right before fixed outro")
    parser.add_argument("--shorts-out", default=None, help="Optional companion 9:16 Shorts MP4 output path")
    parser.add_argument("--shorts-contact-sheet", default=None, help="Optional companion Shorts contact sheet JPG path")
    parser.add_argument("--repo-root", default=None, help="Repository root path (auto-detected by default)")
    args = parser.parse_args()

    out_path = Path(args.out)
    work_dir = Path(args.work_dir) if args.work_dir else out_path.parent / "_work_v2"
    qa = run_episode(
        episode_path=Path(args.episode),
        out_mp4=out_path,
        work_dir=work_dir,
        contact_sheet_path=Path(args.contact_sheet) if args.contact_sheet else None,
        laomo_mp4=Path(args.laomo_mp4) if args.laomo_mp4 else None,
        repo_root=Path(args.repo_root) if args.repo_root else None,
    )

    if args.shorts_out:
        ep = json.loads(Path(args.episode).read_text(encoding="utf-8"))
        shorts_qa = build_companion_short(
            main_mp4=out_path,
            timeline_json=work_dir / "timeline.json",
            out_mp4=Path(args.shorts_out),
            hook_title=ep.get("shorts_hook_title", "幣圈報報｜今日最強數據反差"),
            hook_sub=ep.get("shorts_hook_sub", "BTC 衝破 $47K・$3.13 億空單血洗！"),
            cta_text=ep.get("shorts_cta", "完整 5 分鐘深度解析請點左下角正片 ▶"),
            contact_sheet_path=Path(args.shorts_contact_sheet) if args.shorts_contact_sheet else None,
            preferred_shots=ep.get("shorts_preferred_shots"),
        )
        qa["shorts_qa"] = shorts_qa
        (work_dir / "qa.json").write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(qa, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
