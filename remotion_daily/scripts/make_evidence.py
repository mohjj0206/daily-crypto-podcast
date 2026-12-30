#!/usr/bin/env python3
"""Strict-review evidence + funnel Shorts + thumbnail.

Program output supports, never replaces, watching/listening to the whole
cut. Shorts/thumbnail land in out/evidence/ because the fixed workflow
artifact step only uploads daily.mp4 + out/evidence/ + azure_usage.jsonl.
"""
import json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def main() -> int:
    video = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "out" / "daily.mp4")
    out = ROOT / "out" / "evidence"; out.mkdir(parents=True, exist_ok=True)
    probe = subprocess.check_output(["ffprobe", "-v", "error", "-show_format",
        "-show_streams", "-of", "json", str(video)], text=True)
    (out / "ffprobe.json").write_text(probe, encoding="utf-8")
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-i", str(video),
        "-vf", "fps=1/10,scale=480:-1", str(out / "frame-%03d.jpg")])
    data = json.loads((ROOT / "src" / "timeline.json").read_text(encoding="utf-8"))
    items = data.get("items", []) if isinstance(data, dict) else data
    meta = data.get("meta", {}) if isinstance(data, dict) else {}
    lines = ["# 逐幕證據清單（人眼審查用，程式不代替整片看完聽完）", "",
             f"系列：{meta.get('seriesLabel','')} {meta.get('date','')} "
             f"標題：{meta.get('title','')}", "",
             "| 幕 | 起始秒 | 宣稱（旁白） | 畫面證據 | 通過 |",
             "|---|---|---|---|---|"]
    t = 0.0
    for it in items:
        mat = it.get("material") or {}
        lines.append(f"| {it['id']} ({it.get('type') or it.get('scene')}) | {t:.1f} | "
                     f"{str(it.get('text',''))[:60]} | frame @ {int(t//10)*10}s"
                     f"{' 素材:' + mat.get('id','') if mat else ''} | ☐ |")
        t += float(it["dur"])
    credits = sorted({(it.get("material") or {}).get("credit_line", "")
                      for it in items} - {""})
    if credits:
        lines += ["", "## 素材 credit（須進說明欄）"] + [f"- {c}" for c in credits]
    (out / "evidence.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    # Funnel Shorts render (same Remotion project, vertical composition)
    if isinstance(data, dict) and data.get("shorts"):
        r = subprocess.run(["npx", "remotion", "render", "src/index.tsx",
                            "Shorts", str(out / "shorts.mp4"),
                            "--scale=0.6667", "--concurrency=4"],
                           cwd=ROOT, capture_output=True, text=True)
        print(r.stdout[-2000:] if r.stdout else "")
        if r.returncode != 0:
            print(r.stderr[-2000:], file=sys.stderr)
            print("WARN shorts render failed", file=sys.stderr)
        else:
            print(f"shorts -> {out / 'shorts.mp4'}")
    # Thumbnail (1280x720) when the generator script is present
    thumb = Path(__file__).parent / "make_thumbnail.py"
    if thumb.exists() and meta.get("title"):
        # Thumbnail packaging: short conflict title + big verified number.
        # Never repeat the full video title (series/date already in pill).
        tt = re.sub(r"\s*[（(]\d{4}年\d{1,2}月\d{1,2}日[）)]\s*$", "", meta["title"])
        # Series suffix after a separator (e.g. "…？止血還是輸血｜每日晨報")
        # must be dropped whole; stripping only the series name left a
        # trailing "｜" and the long-title branch below duplicated the
        # headline (2026-12-30 thumbnail defect).
        tt = re.split(r"[｜|]\s*(每日晨報|幣圈週報)\s*$", tt)[0].strip()
        tt = re.sub(r"(每日晨報|幣圈週報)\s*$", "", tt).strip().rstrip("｜|").strip()
        num = ""
        m = re.search(r"(BTC|比特幣)?\s*(跌|漲)?\s*(\d+(?:\.\d+)?%)", tt)
        if m:
            num = ((m.group(1) or "") + ("-" if m.group(2) == "跌" else "+" if m.group(2) == "漲" else "") + m.group(3)).strip()
        # "…？止血還是輸血" shape: question tail becomes the big yellow
        # line instead of a third white line running under the hosts.
        mq = re.match(r"^(.{8,30}？)([^？！]{2,10})$", tt)
        if mq and not num:
            tt, num = mq.group(1), mq.group(2) + "？"
        if len(tt) > 24 and "？" in tt and "！" in tt:
            head = tt.split("！")[0]
            tail = tt.rsplit("？", 1)[0].split("！")[-1]
            tail = re.sub(r"^(BTC|比特幣)(跌|漲)\d+(?:\.\d+)?%", "", tail)
            tt = (head + "！" + tail + "？") if tail and tail != head else head + "！"
        r = subprocess.run([sys.executable, str(thumb),
                            "--title", tt, "--number", num,
                            "--date", meta.get("date", ""),
                            "--series", meta.get("seriesLabel", ""),
                            "--out", str(out / "thumbnail-1280x720.jpg")],
                           capture_output=True, text=True)
        print(r.stdout, end="")
        if r.returncode != 0:
            print(r.stderr, file=sys.stderr)
            print("WARN thumbnail failed", file=sys.stderr)
    print(f"evidence -> {out} ({len(items)} scenes, {t:.1f}s)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
