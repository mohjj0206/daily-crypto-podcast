"""獨立時事 Shorts 整片骨架選版 CLI（2026-12-25 固定 GROK 版型）。

media/shorts_layout.pick_frame_layout（Mo 2026-12-25 定版固定
grok_panel_stage、不再輪替；history 僅記錄）此前
repo 內零生產呼叫，組裝端在 repo 外複製上一集座標。組裝端改呼叫：

  python3 scripts/pick_shorts_frame_layout.py \
      --history <shorts-frame-layout-history.json> \
      --seed <日期-題目> --record

輸出 JSON {layout, geometry}，layout 恆為 grok_panel_stage。生產組裝
一律呼叫 video_engine_v2/build_shorts_grok.py（GROK 原程式
build_sol_ep02_shorts.py 參數化，版型 v4Rr5apHPCE 100% 套用、
fps30 連續動畫，只換 episode JSON 內容參數）；geometry 只作對照。
--record
把本集骨架寫回 history（舊→新 list）僅供紀錄。history 檔可為
list 或 {"history": [...]}。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from media.shorts_layout import frame_layout_geometry, pick_frame_layout


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--history", required=True)
    ap.add_argument("--seed", default="")
    ap.add_argument("--kind", default="news")
    ap.add_argument("--record", action="store_true")
    ap.add_argument("--record-info-card", default="",
                    help="組裝端實際用的資訊卡 combo（逗號分隔）；"
                         "給了就呼叫 record_info_card_episode 寫入"
                         " shorts 版型歷史（2026-12-23 下午審計："
                         "此前零生產呼叫、歷史不更新）")
    args = ap.parse_args()

    path = Path(args.history)
    history = []
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        history = data.get("history") if isinstance(data, dict) else data
        history = [str(h) for h in (history or [])]
    layout = pick_frame_layout(history, kind=args.kind, seed=args.seed)
    if args.record:
        history.append(layout)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"history": history[-60:]},
                                   ensure_ascii=False, indent=2),
                        encoding="utf-8")
    if args.record_info_card:
        combos = [c.strip() for c in
                  args.record_info_card.split(",") if c.strip()]
        from media.shorts_info_card import record_info_card_episode
        record_info_card_episode(combos=combos)
    print(json.dumps({"layout": layout,
                      "geometry": frame_layout_geometry(layout)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
