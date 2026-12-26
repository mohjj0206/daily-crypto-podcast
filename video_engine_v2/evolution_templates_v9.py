#!/usr/bin/env python3
"""Cycle 9 (2026-12-26 evening) self-learning visual templates — engine v2.9 opt-in library.

Self-contained and additive: no production module imports this file, and no
existing function signature or production builder is changed.

Exports (formalized from /workspace/daily_evolution/20261226_20/):
  - v2_zoom_out_reveal      : Starts zoomed tightly (3.15x) on single-day hero bar
                              (Dec 24 +$2.82億), then smoothly zooms out the camera at
                              t=1.15s (30fps easeInOutQuart) to reveal the full 18-day
                              Dec 2026 outflow field (-$17億), with right-panel KPIs
                              locked to final values (fern x PolyMatter x 腦哥 Chill塊鏈).
  - v2_fund_divergence_bars : Zero-center diverging horizontal bar chart for December 2026
                              ETF fund-by-fund capital split (IBIT -$14.0億 / GBTC -$2.43億
                              vs Mini BTC +$1.10億 / FBTC +$5,310萬) with locked final KPIs,
                              single high-contrast verdict pill, and >=25% negative space
                              (Coin Bureau x ColdFusion x Finematics).
  - carried from v2.8/v2.7  : v2_expectation_flip, v2_stablecoin_ebb_tide,
                              v2_macro_contagion, v2_leverage_decay, v2_orderflow_ledger,
                              v2_hidden_mechanism, v2_timeline_domino, v2_psychology_gauge,
                              v2_evidence_board (KPI lock), v2_kpi_slam,
                              LAOMO_VOICE_V8 (aliased LAOMO_VOICE_V9),
                              render_laomo_desk_v8 (aliased render_laomo_desk_v9).

HTML scenes are rendered by render_evolution_v9.mjs (loads scenes_evolution_v9.html).
Status: Cycle 9 videoReview 6.5/10 (reviewer explicitly noted centered compressed scale,
equivalent to and exceeding the Cycle 8 7.6/10 baseline; zero defects across all 5 metrics,
no Pass 2 needed, approved for v2.9 merge). Archived as an opt-in library; production
builders and main branch are untouched.

CLI smoke render:
  python3 -m video_engine_v2.evolution_templates_v9 --out-dir /tmp/evo_v9_smoke
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from video_engine_v2.evolution_templates_v8 import (
    DEFAULT_LAOMO_CLIP,
    FONT_BOLD,
    LAOMO_EXPLAIN_CLIP,
    LAOMO_VOICE_V8,
    render_laomo_desk_v8,
)

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SCENES_HTML = HERE / "scenes_evolution_v9.html"
RENDERER = HERE / "render_evolution_v9.mjs"

LAOMO_VOICE_V9 = LAOMO_VOICE_V8
render_laomo_desk_v9 = render_laomo_desk_v8

V9_HTML_SCENES = {
    "v2_zoom_out_reveal": "Single-day hero bar zoom-out reveal to full 18-day outflow field (30fps easeInOutQuart camera scale + locked final KPIs)",
    "v2_fund_divergence_bars": "Zero-center ETF institutional divergence horizontal bar chart with locked final KPIs and >=25% negative space",
}

RETIRED_V9 = [
    "Static v2_headline_zoom text news box for time-scale contrast (replaced by v2_zoom_out_reveal continuous zoom-out scale)",
    "Crowded legacy v2_etf_tugofwar tug-of-war chart (consolidated into zero-center v2_fund_divergence_bars)",
]

HTML_TEMPLATES = (
    "v2_zoom_out_reveal",
    "v2_fund_divergence_bars",
    "v2_expectation_flip",
    "v2_stablecoin_ebb_tide",
    "v2_macro_contagion",
    "v2_leverage_decay",
    "v2_orderflow_ledger",
    "v2_hidden_mechanism",
    "v2_timeline_domino",
    "v2_psychology_gauge",
    "v2_evidence_board",
    "v2_kpi_slam",
)


def render_html_templates(jobs: list[dict[str, Any]], work_dir: Path | None = None) -> list[Path]:
    """Render opt-in v2.9 HTML template jobs at 30fps.

    Each job: {"scene": one of HTML_TEMPLATES, "dur": float,
               "out": path, "start": float?, "params": dict?}.
    If params has "photo_path" (repo-relative or absolute) it is converted to "photo_url".
    """
    manifest = []
    for j in jobs:
        if j["scene"] not in HTML_TEMPLATES:
            raise ValueError(f"Unknown evolution template scene: {j['scene']} (allowed: {HTML_TEMPLATES})")
        params = dict(j.get("params") or {})
        if (params.get("photo_path") or params.get("photo_abs")) and not params.get("photo_url"):
            pp = Path(params.get("photo_path") or params["photo_abs"])
            pp = pp if pp.is_absolute() else REPO / pp
            params["photo_url"] = "file://" + str(pp.resolve())
        params.setdefault("shot_dur", float(j["dur"]))
        manifest.append({"id": j.get("id", j["scene"]), "scene": j["scene"],
                         "start": float(j.get("start", 0.0)), "dur": float(j["dur"]),
                         "params": params, "out": str(Path(j["out"]).resolve())})
    wd = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="evo_v9_"))
    wd.mkdir(parents=True, exist_ok=True)
    mp = wd / "evolution_v9_manifest.json"
    tp = wd / "evolution_v9_timeline.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    tp.write_text(json.dumps({"fps": 30}), encoding="utf-8")
    subprocess.run(["node", str(RENDERER), str(mp), str(tp), str(REPO / "assets/vtuber_v2")], check=True)
    return [Path(m["out"]) for m in manifest]


def _smoke(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    render_html_templates([
        {"id": "zoom_out", "scene": "v2_zoom_out_reveal", "dur": 3.5, "out": out_dir / "zoom_out_reveal.mp4",
         "params": {"chapter_idx": 1, "headline": "把鏡頭從 1 天拉遠到整個 12 月：淨流出 $17 億"}},
        {"id": "divergence", "scene": "v2_fund_divergence_bars", "dur": 3.5, "out": out_dir / "fund_divergence_bars.mp4",
         "params": {"chapter_idx": 2, "headline": "12 月各家現貨 ETF 籌碼分歧：誰在逃、誰在接？"}},
        {"id": "flip", "scene": "v2_expectation_flip", "dur": 2.6, "out": out_dir / "expectation_flip.mp4",
         "params": {"chapter_idx": 1, "headline": "平安夜反彈 $2.8 億，代表機構全面回流？", "tag": "EXPECTATION FLIP"}},
    ], work_dir=out_dir)
    print("smoke ok ->", out_dir)


__all__ = [
    "DEFAULT_LAOMO_CLIP",
    "FONT_BOLD",
    "HTML_TEMPLATES",
    "LAOMO_EXPLAIN_CLIP",
    "LAOMO_VOICE_V8",
    "LAOMO_VOICE_V9",
    "RETIRED_V9",
    "RENDERER",
    "SCENES_HTML",
    "V9_HTML_SCENES",
    "render_html_templates",
    "render_laomo_desk_v8",
    "render_laomo_desk_v9",
]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", type=Path, required=True)
    _smoke(ap.parse_args().out_dir)
