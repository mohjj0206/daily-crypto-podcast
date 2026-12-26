#!/usr/bin/env python3
"""Validate a daily timeline and stage it as src/timeline.json.

Gates (fail-closed, exit 1): structure, subtitle presence, internal-term
blacklist, duplicate material, banter>=3, joke>=1, subscribe CTA 2-3.
--smoke relaxes count gates for CI smoke renders only.
"""
import argparse, json, shutil, sys
from pathlib import Path

BLACKLIST = ["鉤子", "hook", "衝突開場", "逗哏", "捧哏", "拆解", "先講重點",
             "注意聽", "聽到了嗎", "回顧一下", "我們沒這麼偉大"]
LEGACY_SCENES = {"hook", "price", "timeline", "timeline2", "etf", "etfbars",
                 "week", "liq", "fear", "recap", "change", "closing"}

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("timeline")
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args()
    items = json.loads(Path(args.timeline).read_text(encoding="utf-8"))
    errors, warnings = [], []
    if not isinstance(items, list) or not items:
        errors.append("timeline must be a non-empty list")
        items = []
    seen_material, banter, joke, cta = {}, 0, 0, 0
    for it in items:
        for k in ("id", "scene", "speaker", "text", "dur"):
            if k not in it:
                errors.append(f"{it.get('id','?')}: missing {k}")
        if it.get("speaker") not in ("cat", "dog", "none"):
            errors.append(f"{it.get('id')}: bad speaker {it.get('speaker')}")
        if float(it.get("dur", 0)) <= 0:
            errors.append(f"{it.get('id')}: dur must be > 0")
        if it.get("speaker") != "none" and not str(it.get("text", "")).strip():
            errors.append(f"{it.get('id')}: narration without subtitle text")
        for w in BLACKLIST:
            if w.lower() in str(it.get("text", "")).lower():
                errors.append(f"{it.get('id')}: blacklisted internal term {w}")
        m = it.get("material")
        if m:
            if m in seen_material:
                errors.append(f"duplicate material {m}: {seen_material[m]} + {it['id']}")
            seen_material[m] = it["id"]
        if it.get("scene") in LEGACY_SCENES and not it.get("bars") and not it.get("title"):
            warnings.append(f"{it['id']}: legacy scene '{it['scene']}' carries "
                            "2026-12-26 sample data; prefer generic scene + title/bars/cards")
        banter += it.get("scene") == "banter"
        joke += it.get("scene") == "joke"
        cta += "訂閱" in str(it.get("text", ""))
    if not args.smoke:
        if banter < 3: errors.append(f"banter beats {banter} < 3")
        if joke < 1: errors.append(f"jokes {joke} < 1")
        if not 2 <= cta <= 3: errors.append(f"subscribe CTA {cta} not in 2..3")
    for w in warnings: print(f"WARN {w}")
    if errors:
        for e in errors: print(f"GATE FAIL {e}", file=sys.stderr)
        return 1
    dst = Path(__file__).resolve().parent.parent / "src" / "timeline.json"
    shutil.copyfile(args.timeline, dst)
    total = sum(float(i["dur"]) for i in items)
    print(f"OK {len(items)} scenes, {total:.1f}s, banter={banter} joke={joke} cta={cta} -> {dst}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
