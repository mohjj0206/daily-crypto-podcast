#!/usr/bin/env python3
"""Assign real library material to every material scene of a timeline.

Reads ../../assets/scene_library/manifest.json (relative to this script,
i.e. <repo>/assets/scene_library/manifest.json), matches each scene's
text/title against asset keywords/entities, assigns uniquely (same asset
never twice in one video), prefers dynamic video so >=70% of material
scenes are video, writes material{id,file,type,credit_line,source_url,
license} into each scene and copies the files to public/material/.

Material scenes = every scene except the fixed brand scenes intro/outro.
Pre-assigned material (dict with id, or legacy string id) is respected and
reserved; unknown ids / duplicates fail closed (exit 1, nothing written).
Deterministic: same timeline + manifest always yields the same assignment.
"""
import argparse, json, math, shutil, sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_MANIFEST = SCRIPT_DIR / ".." / ".." / "assets" / "scene_library" / "manifest.json"
DEFAULT_PUBLIC = SCRIPT_DIR.parent / "public" / "material"
BRAND_SCENES = {"intro", "outro"}
DYNAMIC_RATIO = 0.70
# Small category hints so a scene with no keyword hit still lands on a
# topically-near generic asset instead of an arbitrary one.
CATEGORY_HINTS = {
    "bitcoin": ["比特幣", "bitcoin", "btc"], "ethereum_tech": ["以太坊", "ethereum", "eth"],
    "central_bank": ["聯準會", "利率", "央行", "通膨"], "regulation_us": ["監管", "法案", "國會", "sec"],
    "sentiment": ["恐懼", "貪婪", "情緒"], "leverage_risk": ["爆倉", "槓桿", "清算"],
    "asia_market": ["台灣", "亞洲", "台股"], "tech_stocks": ["晶片", "科技股", "半導體"],
    "spot_longterm": ["長期", "定投", "冷錢包", "現貨"], "closing": ["收盤", "開盤"],
    "market_price": ["價格", "行情", "漲", "跌", "市場"],
}


GENERIC_TERMS = {h.lower() for hints in CATEGORY_HINTS.values() for h in hints}


def score_scene(scene: dict, asset: dict) -> tuple[float, bool]:
    """Return (score, entity_hit). Title hits weigh more than text hits;
    longer (more specific) keywords weigh more than short generic ones."""
    title = str(scene.get("title", "")).lower()
    text = str(scene.get("text", "")).lower()
    score, entity_hit, seen = 0.0, False, set()
    for term in asset.get("entities", []):
        t = str(term).lower()
        if not t or t in seen:
            continue
        seen.add(t)
        # A generic topic term (聯準會/以太坊...) is not mentioning the
        # person/entity itself, so it scores but does not unlock eligibility.
        if t in title:
            score += 20 + len(t); entity_hit |= t not in GENERIC_TERMS
        elif t in text:
            score += 15 + len(t); entity_hit |= t not in GENERIC_TERMS
    for term in asset.get("keywords", []):
        t = str(term).lower()
        if not t or t in seen:
            continue
        seen.add(t)
        if t in title:
            score += 10 + len(t)
        elif t in text:
            score += 5 + len(t)
    hay = title + " " + text
    for cat in asset.get("categories", []):
        if any(h in hay for h in CATEGORY_HINTS.get(cat, [])):
            score += 2
    if "market_price" in asset.get("categories", []):
        score += 1  # generic-market fallback preference for unmatched scenes
    return score, entity_hit


def eligible(asset: dict, entity_hit: bool) -> bool:
    # Manifest rule: person/entity_specific assets must not go on screen
    # unless that person/entity is actually mentioned in the scene.
    if {"person", "entity_specific"} & set(asset.get("categories", [])):
        return entity_hit
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("timeline")
    ap.add_argument("-o", "--out", help="output timeline (default: overwrite input)")
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--public-dir", default=str(DEFAULT_PUBLIC),
                    help="where assigned files are copied (default public/material/)")
    ap.add_argument("--allow-below-ratio", action="store_true",
                    help="write output even if dynamic ratio < 70%% (prepare still gates)")
    args = ap.parse_args()

    manifest_path = Path(args.manifest).resolve()
    if not manifest_path.is_file():
        print(f"FAIL manifest not found: {manifest_path}", file=sys.stderr)
        return 1
    library_dir = manifest_path.parent
    assets = json.loads(manifest_path.read_text(encoding="utf-8")).get("assets", [])
    by_id = {a["id"]: a for a in assets}
    data = json.loads(Path(args.timeline).read_text(encoding="utf-8"))
    items = data.get("items") if isinstance(data, dict) else data
    if not isinstance(items, list) or not items:
        print("FAIL timeline must be a non-empty list", file=sys.stderr)
        return 1

    # Material scenes: explicit materialScene subset when present (unique
    # library cap), else every non-brand scene (legacy smoke timelines).
    marked = [it for it in items if it.get("materialScene")]
    scenes = marked or [it for it in items
                        if (it.get("scene") or it.get("type")) not in BRAND_SCENES]
    errors, assigned = [], {}  # scene id -> (asset, score)
    used = set()
    for it in scenes:  # respect + reserve pre-assigned material
        m = it.get("material")
        if not m:
            continue
        mid = m.get("id") if isinstance(m, dict) else m
        if mid not in by_id:
            errors.append(f"{it.get('id')}: pre-assigned material {mid!r} not in manifest")
        elif mid in used:
            errors.append(f"duplicate material {mid} (pre-assigned)")
        else:
            used.add(mid)
            assigned[it["id"]] = (by_id[mid], None)
    todo = [it for it in scenes if it["id"] not in assigned]
    free = [a for a in assets if a["id"] not in used]
    if len(free) < len(todo):
        errors.append(f"unique assignment impossible: {len(todo)} material scenes "
                      f"but only {len(free)} unused assets in library")
    if errors:
        for e in errors:
            print(f"FAIL {e}", file=sys.stderr)
        return 1

    scores = {(it["id"], a["id"]): score_scene(it, a) for it in todo for a in free}

    def best(it, types):
        vals = [scores[(it["id"], a["id"])][0] for a in free
                if a["type"] in types and eligible(a, scores[(it["id"], a["id"])][1])]
        return max(vals, default=0.0)

    # Phase 1: designate enough scenes for video to reach >=70% dynamic.
    # Scenes where video matches nearly as well as photo go first, so a
    # scene with a strong specific photo (e.g. a named person) keeps it.
    quota = max(0, math.ceil(DYNAMIC_RATIO * len(scenes))
                - sum(a["type"] == "video" for a, _ in assigned.values()))
    order = {it["id"]: i for i, it in enumerate(todo)}
    ranked = sorted(todo, key=lambda it: (-(best(it, {"video"}) - best(it, {"photo"})),
                                          -best(it, {"video"}), order[it["id"]]))
    designated = {it["id"] for it in ranked[:quota]}

    def greedy(scene_list, asset_list, video_bonus=0.0):
        pairs = []
        for order, it in enumerate(scene_list):
            for a in asset_list:
                s, hit = scores[(it["id"], a["id"])]
                if eligible(a, hit):
                    pairs.append((-(s + (video_bonus if a["type"] == "video" else 0)),
                                  order, a["id"], it, a, s))
        for _, _, _, it, a, s in sorted(pairs, key=lambda p: (p[0], p[1], p[2])):
            if it["id"] not in assigned and a["id"] not in used:
                assigned[it["id"]] = (a, s)
                used.add(a["id"])

    greedy([it for it in todo if it["id"] in designated],
           [a for a in free if a["type"] == "video"])
    greedy([it for it in todo if it["id"] not in assigned],
           [a for a in free if a["id"] not in used], video_bonus=3.0)

    unassigned = [it["id"] for it in scenes if it["id"] not in assigned]
    if unassigned:
        print(f"FAIL no eligible asset left for scenes {unassigned} "
              "(unique + entity rules); expand the library", file=sys.stderr)
        return 1
    for it in scenes:  # fail closed before writing anything
        a, _ = assigned[it["id"]]
        if not str(a.get("credit_line", "")).strip():
            print(f"FAIL {a['id']}: manifest credit_line missing", file=sys.stderr)
            return 1
        if not (library_dir / a["file"]).is_file():
            print(f"FAIL {a['id']}: file missing on disk {library_dir / a['file']}",
                  file=sys.stderr)
            return 1

    public_dir = Path(args.public_dir)
    public_dir.mkdir(parents=True, exist_ok=True)
    for it in scenes:
        a, s = assigned[it["id"]]
        dest_name = f"{a['id']}{Path(a['file']).suffix}"
        shutil.copyfile(library_dir / a["file"], public_dir / dest_name)
        it["material"] = {"id": a["id"], "file": f"material/{dest_name}",
                          "type": a["type"], "credit_line": a["credit_line"],
                          "source_url": a.get("source_url", ""),
                          "license": a.get("license", ""),
                          "shot": it["id"], "offset": 0,
                          "dur": a.get("duration_sec") or 10}
        flag = " (weak/no keyword hit, generic fallback)" if s is not None and s <= 3 else ""
        print(f"{it['id']} -> {a['id']} [{a['type']}] score={s if s is None else round(s, 1)}{flag}")

    # Shot followers (materialShotOf) show the anchor's material as one
    # continuous shot: same asset, offset by the preceding chunks'
    # durations so the renderer continues the clip instead of restarting.
    by_item_id = {it["id"]: it for it in items}
    for it in items:
        anchor_id = it.get("materialShotOf")
        if not anchor_id or anchor_id not in by_item_id:
            continue
        anchor = by_item_id[anchor_id]
        if not anchor.get("material"):
            continue
        offset, seen = 0.0, False
        for prev in items:
            if prev is anchor:
                seen = True
            elif seen and prev is it:
                break
            elif seen:
                offset += float(prev.get("dur", 0))
        offset += float(anchor.get("dur", 0))
        mat = dict(anchor["material"])
        clip_dur = float(mat.get("dur") or 10)
        # Keep the whole chunk inside the clip so it never runs past
        # the end mid-chunk; wrap the start point instead.
        room = clip_dur - float(it.get("dur", 0))
        mat["offset"] = round(offset % room, 2) if room > 1 else 0
        it["material"] = mat
    videos = sum(a["type"] == "video" for a, _ in assigned.values())
    ratio = videos / len(scenes) if scenes else 1.0
    out = Path(args.out or args.timeline)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"OK {len(scenes)} material scenes, dynamic {videos}/{len(scenes)} "
          f"= {ratio:.0%}, files -> {public_dir}, timeline -> {out}")
    if ratio < DYNAMIC_RATIO and not args.allow_below_ratio:
        print(f"FAIL dynamic ratio {ratio:.0%} < 70% (library has "
              f"{sum(a['type'] == 'video' for a in assets)} videos; unique assignment "
              f"caps material scenes at {int(sum(a['type'] == 'video' for a in assets) / DYNAMIC_RATIO)} "
              "until the library grows)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
