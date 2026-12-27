"""素材使用帳本（Mo 2026-12-28 素材線可持續性修復）。

唯一帳本 assets/material_usage_ledger.json：所有影片線取材
（收集庫 pick_assets / mark_asset_used、GROK catalog pick_asset、
scene_engine 日報/週報）都寫入 asset_id+日期+線別；選材時
14 天冷卻內素材硬排除（跨集不重用，池子見底才降級放行並
log）。帳本未寫回 = 交付閘門擋下（assert_recorded）。
分類唯一真相：CANONICAL_CATEGORIES，GROUP_MAP 與 planner
CATEGORY_TRIGGERS 都必須是其子集（測試守衛）。
"""
from __future__ import annotations

import json
import os
from datetime import date, timedelta
from pathlib import Path

COOLDOWN_DAYS = 14
LEDGER_NAME = "material_usage_ledger.json"

CANONICAL_CATEGORIES = frozenset({
    "altcoin", "asia_market", "bitcoin", "central_bank", "closing",
    "collected_library", "energy", "entity_specific", "ethereum",
    "ethereum_tech", "etf", "exchange", "history", "infrastructure",
    "leverage_risk", "macro", "market", "market_price", "metaphor",
    "mining", "person", "regulation", "regulation_us", "sentiment",
    "spot_longterm", "stablecoin", "startup", "taiwan", "tech_stocks",
    "transition", "vertical", "wallet",
})


def ledger_path(repo=".") -> Path:
    env = os.environ.get("MATERIAL_LEDGER_PATH")
    if env:
        return Path(env)
    return Path(repo) / "assets" / LEDGER_NAME


def load_ledger(repo=".") -> dict:
    p = ledger_path(repo)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("entries"), list):
            return data
    except (OSError, ValueError):
        pass
    return {"version": 1, "cooldown_days": COOLDOWN_DAYS, "entries": []}


def _today(today=None) -> date:
    if isinstance(today, date):
        return today
    if today:
        return date.fromisoformat(str(today)[:10])
    env = os.environ.get("MATERIAL_LEDGER_TODAY")
    return date.fromisoformat(env[:10]) if env else date.today()


def recent_asset_ids(repo=".", *, today=None, cooldown_days=COOLDOWN_DAYS,
                     exclude_date=None) -> set:
    """冷卻期內用過的 asset_id（exclude_date=同日重跑不擋自己）。"""
    t = _today(today)
    cutoff = t - timedelta(days=int(cooldown_days))
    out = set()
    for e in load_ledger(repo)["entries"]:
        try:
            d = date.fromisoformat(str(e.get("date"))[:10])
        except ValueError:
            continue
        if exclude_date and str(e.get("date"))[:10] == str(exclude_date)[:10]:
            continue
        if cutoff < d <= t:
            out.add(str(e.get("asset_id")))
    return out


def record_usage(asset_ids, *, line="", repo=".", today=None,
                 video_id="") -> list:
    """寫回帳本（同 asset+date+line 去重）。回傳本次新增 entries。"""
    ids = [str(a) for a in (asset_ids or []) if a]
    if not ids:
        return []
    data = load_ledger(repo)
    day = _today(today).isoformat()
    line = line or os.environ.get("MATERIAL_LINE", "")
    video_id = video_id or os.environ.get("VIDEO_ID", "")
    seen = {(str(e.get("asset_id")), str(e.get("date"))[:10],
             str(e.get("line") or "")) for e in data["entries"]}
    added = []
    for aid in ids:
        key = (aid, day, line)
        if key in seen:
            continue
        entry = {"asset_id": aid, "date": day, "line": line,
                 "video_id": video_id}
        data["entries"].append(entry)
        seen.add(key)
        added.append(entry)
    if added:
        p = ledger_path(repo)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        tmp.replace(p)
        print(f"[MaterialLedger] 寫回 {len(added)} 筆（{line or '未標線'} "
              f"{day}）：{[e['asset_id'] for e in added]}")
    return added


def assert_recorded(asset_ids, *, repo=".", today=None, line=""):
    """交付閘門：本集素材必須已寫回帳本，否則擋交付。"""
    day = _today(today).isoformat()
    recorded = {str(e.get("asset_id")) for e in load_ledger(repo)["entries"]
                if str(e.get("date"))[:10] == day
                and (not line or str(e.get("line") or "") == line)}
    missing = [str(a) for a in (asset_ids or []) if a
               and str(a) not in recorded]
    if missing:
        raise RuntimeError(
            f"素材帳本未寫回，擋交付：{missing}（{day} {line}）")
    return True


def library_stats(repo=".") -> dict:
    """盤點：GROK catalog + 收集庫 catalog + 帳本使用量。"""
    root = Path(repo)
    stats = {"generated": _today().isoformat(), "cooldown_days": COOLDOWN_DAYS}
    grok = root / "assets" / "ASSET_CATALOG.json"
    try:
        d = json.loads(grok.read_text(encoding="utf-8"))
        stats["grok_catalog_files"] = int(d.get("total_files")
                                          or len(d.get("files") or []))
    except (OSError, ValueError):
        stats["grok_catalog_files"] = 0
    catalog = root / "assets" / "media_library" / "catalog"
    groups, total, week_new = {}, 0, 0
    cutoff = _today() - timedelta(days=7)
    if catalog.is_dir():
        for rec_path in catalog.glob("*.json"):
            try:
                rec = json.loads(rec_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            total += 1
            g = str(rec.get("editorial_group") or "未分類")
            groups[g] = groups.get(g, 0) + 1
            saved = str(rec.get("first_saved_at") or "")[:10]
            try:
                if saved and date.fromisoformat(saved) > cutoff:
                    week_new += 1
            except ValueError:
                pass
    stats["collected_library_files"] = total
    stats["collected_by_group"] = dict(sorted(groups.items()))
    stats["collected_new_last_7d"] = week_new
    entries = load_ledger(repo)["entries"]
    stats["ledger_entries"] = len(entries)
    stats["ledger_unique_assets"] = len({str(e.get("asset_id"))
                                         for e in entries})
    stats["ledger_by_line"] = {}
    for e in entries:
        ln = str(e.get("line") or "未標線")
        stats["ledger_by_line"][ln] = stats["ledger_by_line"].get(ln, 0) + 1
    stats["cooldown_active_assets"] = len(recent_asset_ids(repo))
    return stats


def write_library_stats(repo=".") -> dict:
    stats = library_stats(repo)
    p = Path(repo) / "assets" / "library_stats.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(stats, ensure_ascii=False, indent=1),
                 encoding="utf-8")
    print(f"[MaterialLedger] 盤點寫入 {p}: {stats}")
    return stats
