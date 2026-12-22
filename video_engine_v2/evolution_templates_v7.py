#!/usr/bin/env python3
"""Cycle 7 (2026-12-22 morning) self-learning visual templates — engine v2.7 opt-in library.

Self-contained and additive: no production module imports this file, and no
existing function signature or production builder is changed.

Exports (formalized from /workspace/daily_evolution/20261222_08/, Pass 2 cut):
  - v2_macro_contagion  : 3-node synchronized Global Yield & FX Contagion cascade
                          (TOKYO 日圓利差 -> WASHINGTON 美債 -> CRYPTO 24H 清算) with
                          30fps eased counters, stress bars and glowing transmission arcs
                          (小Lin说 × 游庭皓財經皓角).
  - v2_leverage_decay   : 30fps progressive dual-curve Volatility Decay simulation
                          comparing 1x Spot vs 5x Leverage over the same ±10% chop path,
                          with the shaded red volatility-decay zone
                          (清流君 × How Money Works).
  - v2_orderflow_ledger : Retail Stop-Loss Cluster -> Algo Orderflow Waterfall ->
                          Institutional Market-Maker Ledger, stamped "HOUSE ALWAYS WINS"
                          on the WordBoundary sync point (Bloomberg × Coffeezilla).
                          REPLACES the retired linear v2_flow_chain template.
  - drawCleanV7Header   : single left-aligned headline (+ optional right tag) under the
                          6px top chapter rail; RETIRES the redundant dual-kicker badges
                          and returns >= 25% negative space (JS helper in the HTML scenes).
  - v2_evidence_board   : Pass 2 fix — KPI digits are locked to the final value from the
                          first visible frame (the card fade-in reveals +$420M directly,
                          never counting up through +$322M).
  - carried from v2.6   : v2_hidden_mechanism, v2_timeline_domino, v2_psychology_gauge,
                          v2_kpi_slam and the physical-bezel render_laomo_desk_v2
                          (re-exported from evolution_templates_v6).

HTML scenes are rendered by render_evolution_v7.mjs (loads scenes_evolution_v7.html).
Status: Cycle 7 Pass 1 videoReview 6.8/10 -> Pass 2 7.5/10 (above the Cycle 6 7.0/10
baseline and the >= 7.0 merge bar). Archived as an opt-in library; production builders
are not rewired.

CLI smoke render:
  python3 -m video_engine_v2.evolution_templates_v7 --out-dir /tmp/evo_v7_smoke
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from video_engine_v2.evolution_templates_v6 import render_laomo_desk_v2  # noqa: F401 (re-export)

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SCENES_HTML = HERE / "scenes_evolution_v7.html"
RENDERER = HERE / "render_evolution_v7.mjs"
DEFAULT_LAOMO_CLIP = REPO / "assets/laomo_v2/clips/point-screen-grey.mp4"

V7_HTML_SCENES = {
    "v2_macro_contagion": "Global Yield & FX Contagion 3-card synchronized stress dashboard",
    "v2_leverage_decay": "30fps Volatility Decay 1x Spot vs 5x Leverage dual-curve simulation",
    "v2_orderflow_ledger": "Retail Stop-Loss vs Algo Market-Maker split orderflow ledger (replaces v2_flow_chain)",
}

RETIRED_V7 = [
    "v2_flow_chain (replaced by v2_orderflow_ledger)",
    "dual-kicker top-left badge clutter (consolidated into single clean headline + 6px chapter rail)",
]

HTML_TEMPLATES = (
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
    """Render opt-in v2.7 HTML template jobs at 30fps.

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
    wd = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="evo_v7_"))
    wd.mkdir(parents=True, exist_ok=True)
    mp = wd / "evolution_v7_manifest.json"
    tp = wd / "evolution_v7_timeline.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    tp.write_text(json.dumps({"fps": 30}), encoding="utf-8")
    subprocess.run(["node", str(RENDERER), str(mp), str(tp), str(REPO / "assets/vtuber_v2")], check=True)
    return [Path(m["out"]) for m in manifest]


def _smoke(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    render_html_templates([
        {"id": "contagion", "scene": "v2_macro_contagion", "dur": 3.5, "out": out_dir / "macro_contagion.mp4",
         "params": {"chapter_idx": 1, "headline": "全球流動性連環爆：東京到華爾街如何引爆幣圈？",
                    "tag": "MACRO CONTAGION"}},
        {"id": "decay", "scene": "v2_leverage_decay", "dur": 4.2, "out": out_dir / "leverage_decay.mp4",
         "params": {"chapter_idx": 2, "headline": "波動率耗損陷阱：大盤回到原點，為何 5 倍槓桿卻虧掉 38%？",
                    "tag": "VOLATILITY DECAY"}},
        {"id": "ledger", "scene": "v2_orderflow_ledger", "dur": 3.3, "out": out_dir / "orderflow_ledger.mp4",
         "params": {"chapter_idx": 3, "headline": "華爾街造市商的隱形帳本：散戶止損單流向哪裡？",
                    "tag": "ORDERFLOW LEDGER", "sync_t": 1.75}},
        {"id": "board", "scene": "v2_evidence_board", "dur": 2.9, "out": out_dir / "evidence_board.mp4",
         "params": {"chapter_idx": 3, "photo_path": "assets/eth_ep01_long/nasdaq_marketsite.jpg",
                    "photo_tag": "EVIDENCE #07 // 掃單實證", "photo_caption": "$94,200 密集止損帶遭精準擊穿",
                    "kicker": "STOP-HUNT // 籌碼換手", "headline": "散戶洗出場・機構撿籌碼",
                    "kpi_num": 420, "kpi_prefix": "+$", "kpi_unit": "M", "stamp": "STOP HUNT"}},
        {"id": "hidden", "scene": "v2_hidden_mechanism", "dur": 3.2, "out": out_dir / "hidden_mechanism.mp4",
         "params": {"left_num": -18.4, "left_decimals": 1, "left_unit": "%"}},
    ], work_dir=out_dir)
    render_laomo_desk_v2(DEFAULT_LAOMO_CLIP, out_dir / "laomo_desk_v2.mp4", 3.0)
    print("smoke ok ->", out_dir)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", type=Path, required=True)
    _smoke(ap.parse_args().out_dir)
