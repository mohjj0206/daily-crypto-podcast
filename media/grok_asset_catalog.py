"""GROK BOT 素材目錄挑選器（Cycle 2+3，2026-12-20）。

Mo：移植後要學會使用。生成新素材前先查 assets/ASSET_CATALOG.json；
同一集每素材最多用一次（與 pipeline 唯一性守衛同規則）；生成示意
標示意非實拍；主播 clips 耳機一前一後未逐幀驗收前 opt-in only；
好書 EP03 素材在 Mo 說恢復前不用。日報/Shorts/新手課選素材用
pick_asset(tags, used)，log 印 [AssetCatalog] 供自檢核對。
"""
from __future__ import annotations
import json
from pathlib import Path

HOST_CLIP_DIRS = ("vtuber_", "miaodong_solo_clips", "channel_character", "mci30_vtuber_clips")
GENERATED_DIRS = ("broll_ai_concepts", "broll_3d", "vtuber_prototype_v1", "sol_ep02_long", "evolution_c6", "cold_wallet_deep_dive", "btc_eth_2027_bottom")
PAUSED_DIRS = ("book_ep03_long",)


def load_catalog(repo="."):
    p = Path(repo) / "assets" / "ASSET_CATALOG.json"
    if not p.exists():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        for k in ("files", "assets", "entries", "items"):
            if isinstance(data.get(k), list):
                return data[k]
        return [{"path": k, **(v if isinstance(v, dict) else {})}
                for k, v in data.items()]
    return data


def _path(e):
    return str(e.get("path") or e.get("file") or e.get("name") or "")


def pick_asset(tags, used=(), repo=".", allow_host_clips=False,
               history=(), seed=""):
    """依標籤挑素材；history（舊→新已用 path）做跨集罰分真輪替。

    2026-12-23 早上審計：舊版同分取目錄順序第一個，同標籤每集
    永遠同一張。現在有效分 = 標籤命中*10 - 歷史次數*3，上一集
    用過再 -1000（相鄰不重複）；同分以 seed+path 雜湊打破，
    不同集 seed 不同就換候選。used 仍是同集硬排除。
    """
    import hashlib
    used = set(used or ())
    # Mo 2026-12-28：GROK 502 檔接統一帳本 14 天冷卻（池見底降級）
    _recent = set()
    try:
        from media.material_ledger import recent_asset_ids
        _recent = recent_asset_ids(repo)
    except Exception:
        pass
    tags = [str(t).lower() for t in (tags or [])]
    hist = [str(h) for h in (history or [])]
    best = None
    for e in load_catalog(repo):
        path = _path(e)
        if not path or path in used:
            continue
        if any(d in path for d in PAUSED_DIRS):
            continue
        if not allow_host_clips and any(d in path for d in HOST_CLIP_DIRS):
            continue
        hay = (path + " " + json.dumps(e, ensure_ascii=False)).lower()
        score = sum(1 for t in tags if t in hay)
        if tags and score == 0:
            continue
        effective = score * 10 - hist.count(path) * 3
        if hist and hist[-1] == path:
            effective -= 1000
        if path in _recent:
            effective -= 500  # 冷卻硬降權，池見底才可能選中
        tie = int(hashlib.md5(f"{seed}|{path}".encode()).hexdigest(), 16)
        key = (effective, tie)
        if best is None or key > best[0]:
            label = ("生成示意" if any(d in path for d in GENERATED_DIRS)
                     else "素材庫")
            best = (key, {"path": path, "label": label})
    if best:
        print(f"[AssetCatalog] {best[1]['path']} ({best[1]['label']})")
        from media.material_ledger import record_usage
        record_usage([best[1]["path"]], repo=repo)
        return best[1]
    return None


def assert_unique(paths):
    seen = set()
    for p in paths:
        if p in seen:
            raise ValueError(f"Duplicate asset in one episode: {p}")
        seen.add(p)
    return len(seen)
