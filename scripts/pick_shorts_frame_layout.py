"""獨立時事 Shorts 整片骨架選版 CLI（2026-12-23 早上審計接線）。

media/shorts_layout.pick_frame_layout（8 種骨架、歷史罰分）此前
repo 內零生產呼叫，組裝端在 repo 外複製上一集座標。組裝端改呼叫：

  python3 scripts/pick_shorts_frame_layout.py \
      --history <shorts-frame-layout-history.json> \
      --seed <日期-題目> --record

輸出 JSON {layout, geometry}，照 geometry 渲染；--record 把本集
骨架寫回 history（舊→新 list），下一集自動避開。history 檔可為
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
    print(json.dumps({"layout": layout,
                      "geometry": frame_layout_geometry(layout)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
