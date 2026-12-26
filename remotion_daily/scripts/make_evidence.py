#!/usr/bin/env python3
"""Strict-review evidence: ffprobe + frame every 10s + per-scene claim list.
Program output supports, never replaces, watching/listening to the whole cut.
"""
import json, subprocess, sys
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
    items = json.loads((ROOT / "src" / "timeline.json").read_text(encoding="utf-8"))
    lines = ["# 逐幕證據清單（人眼審查用，程式不代替整片看完聽完）", "",
             "| 幕 | 起始秒 | 宣稱（旁白） | 畫面證據 | 通過 |", "|---|---|---|---|---|"]
    t = 0.0
    for it in items:
        lines.append(f"| {it['id']} ({it['scene']}) | {t:.1f} | "
                     f"{it['text'][:60]} | frame @ {int(t//10)*10}s | ☐ |")
        t += float(it["dur"])
    (out / "evidence.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"evidence -> {out} ({len(items)} scenes, {t:.1f}s)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
