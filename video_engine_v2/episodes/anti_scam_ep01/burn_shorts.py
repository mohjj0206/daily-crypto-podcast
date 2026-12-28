
import json, sys
from pathlib import Path
sys.path.insert(0, "/workspace/anti_scam_ep01")
from engine_parts import OUT, WORK, ROOT, dur_of, lufs_of
from burn_main import build
from build_shorts import burn

SCRIPT = json.loads((ROOT / "script.json").read_text())
TL = json.loads((WORK / "shorts" / "shorts_timeline.json").read_text())
placements = {k: tuple(v) for k, v in TL["placements"].items()}
ass = OUT / "anti_scam_01_shorts.ass"
cues = build(SCRIPT["shorts_beats"], placements, ass, vertical=True, max_units=14.0)
text = ass.read_text()
edit = TL.get("close_edit")
if edit:
    from burn_main import fmt

    def parse(v):
        h, m, sec = v.split(":")
        return int(h) * 3600 + int(m) * 60 + float(sec)

    def remap(v):
        local = v - edit["start"]
        if local >= edit["cut_end"]:
            v -= edit["removed"]
        elif local > edit["cut_start"]:
            v = edit["start"] + edit["cut_start"]
        return min(v, TL["total"])

    lines = text.splitlines()
    dialogue = [i for i, ln in enumerate(lines) if ln.startswith("Dialogue:")]
    for i in dialogue:
        parts = lines[i].split(",", 9)
        parts[1] = fmt(remap(parse(parts[1])))
        end = TL["total"] if i == dialogue[-1] else remap(parse(parts[2]))
        parts[2] = fmt(end)
        lines[i] = ",".join(parts)
    text = chr(10).join(lines) + chr(10)
    ass.write_text(text, encoding="utf-8")
assert "MarginV" in text
assert ",420,1" in text, text.splitlines()[8]
burn(WORK / "shorts" / "shorts_silent.mp4", WORK / "shorts" / "shorts_audio_norm.wav", ass, OUT / "anti_scam_01_shorts.mp4", duration=TL["total"])
final = OUT / "anti_scam_01_shorts.mp4"
print("cues", len(cues), "dur", dur_of(final), "size", final.stat().st_size, "lufs", lufs_of(final))
print([ln for ln in text.splitlines() if ln.startswith("Style:")][0])
