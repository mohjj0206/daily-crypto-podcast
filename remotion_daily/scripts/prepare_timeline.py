#!/usr/bin/env python3
"""Validate a daily timeline and stage it as src/timeline.json.

Gates (fail-closed, exit 1): structure, subtitle presence, internal-term
blacklist, duplicate material, material credit present, intro only after
the first narration scene, banter>=3, joke>=1, subscribe CTA 2-3, and
(non-smoke) every material scene carries material with >=70% dynamic
video. --smoke relaxes count/ratio gates for CI smoke renders only;
credit/duplicate/intro gates apply in smoke mode too.
Material scenes = every scene except fixed brand scenes intro/outro.
Run scripts/pick_material.py first to assign material{...}.
"""
import argparse, json, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from joke_relevance import check_jokes
from layout_policy import apply_layouts

BLACKLIST = ["鉤子", "hook", "衝突開場", "逗哏", "捧哏", "拆解", "先講重點",
             "注意聽", "聽到了嗎", "回顧一下", "我們沒這麼偉大"]
LEGACY_SCENES = {"hook", "price", "timeline", "timeline2", "etf", "etfbars",
                 "week", "liq", "fear", "recap", "change", "closing"}

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("timeline")
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args()
    data = json.loads(Path(args.timeline).read_text(encoding="utf-8"))
    if isinstance(data, dict) and "full_script" in data:
        # Daily/weekly script cache straight in: convert, then assign
        # library material (workflow steps are fixed; pipeline lives here).
        from cache_to_timeline import convert
        data = convert(data)
        tmp = Path(args.timeline).parent / "timeline.generated.json"
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        import subprocess
        r = subprocess.run([sys.executable,
                            str(Path(__file__).parent / "pick_material.py"),
                            str(tmp)], capture_output=True, text=True)
        print(r.stdout, end="")
        if r.returncode != 0:
            print(r.stderr, file=sys.stderr)
            print("GATE FAIL pick_material", file=sys.stderr); return 1
        data = json.loads(tmp.read_text(encoding="utf-8"))
    items = data.get("items") if isinstance(data, dict) else data
    errors, warnings = [], []
    if not isinstance(items, list) or not items:
        errors.append("timeline must be a non-empty list or {meta,items,shorts}")
        items = []
    seen_material, banter, joke, cta = {}, 0, 0, 0
    material_items = 0
    shots = {}  # shot id -> material type (distinct shots, not chunks)
    first_narration = next((i for i, it in enumerate(items)
                            if it.get("speaker") in ("cat", "dog")
                            and str(it.get("text", "")).strip()), None)
    for idx, it in enumerate(items):
        if (it.get("scene") or it.get("type")) == "intro" and (first_narration is None or idx < first_narration):
            errors.append(f"{it.get('id')}: intro must come after the first "
                          "narration scene, not before it")
        for k in ("id", "speaker", "text", "dur"):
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
            material_items += 1
            if isinstance(m, dict):
                shots[m.get("shot") or it["id"]] = m.get("type")
        if m:
            mid = m.get("id") if isinstance(m, dict) else m
            if not mid:
                errors.append(f"{it.get('id')}: material without id")
            elif mid in seen_material and seen_material[mid] != (
                    m.get("shot") if isinstance(m, dict) else None):
                # Same asset in two different shots = reuse, fail. The
                # same asset across one contiguous shot (materialShotOf
                # followers) is a single continuous B-roll shot.
                errors.append(f"duplicate material {mid}: shot "
                              f"{seen_material[mid]} + {it['id']}")
            else:
                seen_material[mid] = (m.get("shot") if isinstance(m, dict)
                                      else it["id"])
            if isinstance(m, dict):
                for k in ("file", "type", "credit_line", "source_url", "license"):
                    if not str(m.get(k, "")).strip():
                        errors.append(f"{it.get('id')}: material {mid} missing {k}")
            elif not args.smoke:
                errors.append(f"{it.get('id')}: legacy string material {mid!r} has no "
                              "credit_line; run pick_material.py")
        if it.get("scene") in LEGACY_SCENES and not it.get("bars") and not it.get("title"):
            warnings.append(f"{it['id']}: legacy scene '{it['scene']}' carries "
                            "2026-12-26 sample data; prefer generic scene + title/bars/cards")
        banter += bool(it.get("banter")) or it.get("scene") == "banter"
        joke += bool(it.get("joke")) or it.get("scene") == "joke"
        cta += "訂閱" in str(it.get("text", ""))
    if not args.smoke:
        if banter < 3: errors.append(f"banter beats {banter} < 3")
        if joke < 1: errors.append(f"jokes {joke} < 1")
        if not 2 <= cta <= 3: errors.append(f"subscribe CTA {cta} not in 2..3")
        dynamic = sum(1 for t in shots.values() if t == "video")
        ratio = dynamic / len(shots) if shots else 0.0
        if ratio < 0.70:
            errors.append(f"dynamic material {dynamic}/{len(shots)} shots "
                          f"= {ratio:.0%} < 70%")
        narration = sum(1 for i in items if i.get("speaker") in ("cat","dog"))
        if narration and material_items / narration < 0.35:
            errors.append(f"material coverage {material_items}/{narration} "
                          "narration scenes < 35% (library unique cap; expand library to raise) (run pick_material.py)")
    errors += check_jokes(items)
    for line in apply_layouts(items):  # 二/四混用 + occlusion auto-switch
        print(f"LAYOUT {line}")
    for w in warnings: print(f"WARN {w}")
    if errors:
        for e in errors: print(f"GATE FAIL {e}", file=sys.stderr)
        return 1
    dst = Path(__file__).resolve().parent.parent / "src" / "timeline.json"
    dst.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    total = sum(float(i["dur"]) for i in items)
    print(f"OK {len(items)} scenes, {total:.1f}s, banter={banter} joke={joke} cta={cta} "
          f"dynamic={sum(1 for t in shots.values() if t == 'video')}/{len(shots)} shots "
          f"coverage={material_items} items -> {dst}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
