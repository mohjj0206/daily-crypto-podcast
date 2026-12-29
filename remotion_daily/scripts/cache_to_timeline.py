#!/usr/bin/env python3
"""cache_last_script.json -> Remotion timeline (daily / Monday weekly).

Mo 2026-12-26: from 2026-12-27 the Daily uses the Remotion pipeline;
Mondays produce a ~20-min weekly instead of a daily (script ~5600-6000
chars, chapters: last-week events / data / flows / next-week outlook).
This converter only reshapes the verified script cache; it invents no
numbers. Visual titles/cards come from visual_slides in the cache.
Joke/banter markers [[鬥嘴]] [[冷笑話]] [[笑話梗]] are stripped from
narration and turned into flags for the relevance gate.
"""
import argparse, datetime, json, re, sys
from pathlib import Path

MARKERS = {"[[鬥嘴]]": "banter", "[[冷笑話]]": "joke", "[[笑話梗]]": "joke"}
LINE_RE = re.compile(r"^(女|男|以太喵|比特汪)[：:]\s*(.*)$")

def split_long(text, limit=110):
    parts = re.findall(r"[^。；？！]+[。；？！]?", text)
    out, cur = [], ""
    for p in parts:
        if len(cur) + len(p) <= limit:
            cur += p
        else:
            if cur: out.append(cur)
            cur = p
    if cur: out.append(cur)
    return out or [text]

def parse_script(full):
    slides, cur = [], None
    for raw in full.splitlines():
        line = raw.strip()
        m = re.match(r"\[SLIDE_(\d+)\]", line)
        if m:
            cur = []
            slides.append(cur)
            continue
        m = LINE_RE.match(line)
        if m and cur is not None:
            speaker = "cat" if m.group(1) in ("女", "以太喵") else "dog"
            cur.append((speaker, m.group(2).strip()))
    return [s for s in slides if s]

def convert(cache, series=None, material_scenes=18):
    """Return timeline dict from a script cache (see module docstring)."""
    import datetime as _dt
    date = cache.get("cache_date") or _dt.date.today().isoformat()
    weekday = _dt.date.fromisoformat(date).weekday()
    series = series or ("weekly" if weekday == 0 else "daily")
    slides = parse_script(cache.get("full_script", ""))
    if not slides:
        raise ValueError("no slides parsed from full_script")
    visual = cache.get("visual_slides") or []
    items, n = [], 0
    for si, slide in enumerate(slides):
        vis = visual[si] if si < len(visual) else {}
        # never slice card text: truncated numbers on cards (2026-12-28 review)
        cards = [[ln.strip(), ""] for ln in str(vis.get("body", "")).splitlines() if ln.strip()]
        for speaker, text in slide:
            flags = {}
            for marker, flag in MARKERS.items():
                if marker in text:
                    flags[flag] = True
                    text = text.replace(marker, "").strip()
            if "冷笑話" in text:
                flags["joke"] = True
            for chunk in split_long(text):
                n += 1
                it = {"id": f"b{n:02d}", "speaker": speaker, "text": chunk,
                      "dur": round(max(3.0, len(chunk) / 4.7), 2), "slide": si + 1}
                it.update(flags)
                if "訂閱" in chunk:
                    it["type"] = "cta"; it["title"] = vis.get("title") or "訂閱幣圈報報"
                elif cards:
                    it["type"] = "cards"; it["title"] = vis.get("title") or ""
                    it["cards"] = cards[:4]
                else:
                    it["type"] = "title"; it["title"] = vis.get("title") or ""
                items.append(it)
    intro = {"id": "intro", "type": "intro", "scene": "intro", "speaker": "none", "text": "", "dur": 4}
    outro = {"id": "outro", "type": "outro", "scene": "outro", "speaker": "none", "text": "", "dur": 4}
    items = items[:1] + [intro] + items[1:] + [outro]
    narration = [it for it in items if it["speaker"] in ("cat", "dog") and it.get("type") != "cta"]
    k = min(material_scenes, len(narration))
    if k:
        step = len(narration) / k
        anchors = [narration[int(j * step)] for j in range(k)]
        for it in anchors:
            it["materialScene"] = True
        # One material shot may run under consecutive narration chunks
        # (a single continuous B-roll shot, not material reuse). The
        # library's unique+dynamic cap is 18 shots; a ~20-min weekly has
        # ~124 narration chunks, so single-chunk shots cover only ~15%
        # and fail the 35% coverage gate by construction (2026-12-28
        # run 52170699457). Span only as far as coverage requires,
        # max 3 chunks (~18s) per shot; daily-length scripts span 1.
        import math as _math
        span = min(3, _math.ceil(_math.ceil(0.35 * len(narration)) / k))
        if span > 1:
            pos = {id(it): i for i, it in enumerate(items)}
            anchor_ids = {id(it) for it in anchors}
            for anchor in anchors:
                i = pos[id(anchor)]
                for nxt in items[i + 1:i + span]:
                    if (nxt["speaker"] not in ("cat", "dog")
                            or nxt.get("type") == "cta"
                            or id(nxt) in anchor_ids
                            or nxt.get("materialShotOf")):
                        break
                    nxt["materialShotOf"] = anchor["id"]
    title = cache.get("video_title") or cache.get("ai_title") or ""
    shorts = []
    hook = [it for it in items if it["speaker"] in ("cat", "dog")][:3]
    for i, it in enumerate(hook):
        shorts.append({"id": f"s{i+1}", "speaker": it["speaker"], "text": it["text"],
                       "dur": it["dur"],
                       "title": (cache.get("ai_title") or title)[:22] if i == 0 else "",
                       "sub": "完整版在主片" if i == len(hook) - 1 else "",
                       "cta": i == len(hook) - 1})
    y, mth, d = date.split("-")
    return {"meta": {"date": date, "dateLabel": f"{y}.{mth}.{d}", "series": series,
                     "seriesLabel": "週報" if series == "weekly" else "每日晨報",
                     "title": title, "facts": cache.get("facts", [])},
            "items": items, "shorts": shorts}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cache")
    ap.add_argument("--out", default="timeline.generated.json")
    ap.add_argument("--series", choices=["daily", "weekly"], default=None,
                    help="default: Monday=weekly, else daily (Asia/Taipei cache_date)")
    ap.add_argument("--material-scenes", type=int, default=18)
    args = ap.parse_args()
    cache = json.loads(Path(args.cache).read_text(encoding="utf-8"))
    try:
        out = convert(cache, series=args.series,
                      material_scenes=args.material_scenes)
    except ValueError as e:
        print(f"FAIL {e}", file=sys.stderr); return 1
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    items = out["items"]
    chars = sum(len(it["text"]) for it in items)
    print(f"OK {out['meta']['series']} {out['meta']['date']} scenes={len(items)} "
          f"chars={chars} est={sum(it['dur'] for it in items)/60:.1f}min -> {args.out}")
    if out["meta"]["series"] == "weekly" and not 5200 <= chars <= 6500:
        print(f"WARN weekly script {chars} chars outside ~5600-6000 target "
              f"(~20min)", file=sys.stderr)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
