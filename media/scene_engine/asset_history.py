"""素材跨集使用歷史：近幾集用過的素材降權輪替（Mo 2026-12-15）。

格式與 presentation_history 相同：[{date, asset_ids[]}]，workflow 以
actions/cache 跨 run 保存；正式 render 才寫入本集，test render 只讀
不寫，避免測試污染輪替。同一素材一集只用一次由 planner 保證，
這裡只負責跨集不要連續幾天同一素材當主視覺。
"""
from __future__ import annotations

import json
from pathlib import Path


def load_history(path) -> list[dict]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def record_history(path, date_str: str, asset_ids: list[str],
                   keep: int = 14) -> list[dict]:
    history = [h for h in load_history(path) if h.get("date") != date_str]
    history.append({"date": date_str, "asset_ids": list(asset_ids)})
    history = history[-keep:]
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(history, ensure_ascii=False, indent=2),
                 encoding="utf-8")
    return history
