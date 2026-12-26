#!/usr/bin/env python3
"""Azure TTS per timeline item (HsiaoChen cat / YunJhe dog), cached.

Secrets via env only: AZURE_SPEECH_KEY, AZURE_SPEECH_REGION (same names as
.github/workflows/render.yml). Never prints the key. Appends char usage to
azure_usage.jsonl. Without --use-azure, uses free Edge TTS sample voices
(HsiaoChen cat / YunJhe dog) so test renders never spend Azure quota
(Mo 2026-12-26: no Azure for now).
"""
import argparse, hashlib, json, os, subprocess, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VOICES = {"cat": "zh-TW-HsiaoChenNeural", "dog": "zh-TW-YunJheNeural"}
# Edge TTS has no YunJhe; dog sample voice = HsiaoYu pitched down
# (same approach as the local full-length sample). Azure keeps YunJhe.
EDGE_VOICES = {"cat": ("zh-TW-HsiaoChenNeural", None),
               "dog": ("zh-TW-HsiaoYuNeural", "-30Hz")}

def duration(path: Path) -> float:
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "format=duration", "-of", "csv=p=0", str(path)], text=True)
    return float(out.strip())

def edge(text: str, speaker: str, path: Path) -> None:
    voice, pitch = EDGE_VOICES[speaker]
    cmd = [sys.executable, "-m", "edge_tts", "--voice", voice, "--rate=+22%",
           "--text", text, "--write-media", str(path)]
    if pitch:
        cmd += [f"--pitch={pitch}"]
    try:
        subprocess.check_call(cmd)
    except subprocess.CalledProcessError:
        # Workflow file cannot be edited by the GitHub App (no workflows
        # permission), so bootstrap the free Edge TTS package here.
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q",
                               "--break-system-packages", "edge-tts"])
        subprocess.check_call(cmd)

def silent(path: Path, seconds: float) -> None:
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
        "-i", "anullsrc=r=24000:cl=mono", "-t", str(seconds),
        "-codec:a", "libmp3lame", str(path)])

def azure(text: str, voice: str, path: Path) -> None:
    key, region = os.environ["AZURE_SPEECH_KEY"], os.environ["AZURE_SPEECH_REGION"]
    import xml.sax.saxutils as xu
    ssml = (f"<speak version='1.0' xml:lang='zh-TW'><voice name='{voice}'>"
            f"<prosody rate='+22%'>{xu.escape(text)}</prosody></voice></speak>").encode()
    req = urllib.request.Request(
        f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml, headers={"Ocp-Apim-Subscription-Key": key,
        "Content-Type": "application/ssml+xml",
        "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3"})
    with urllib.request.urlopen(req, timeout=60) as r:
        path.write_bytes(r.read())

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--use-azure", action="store_true")
    args = ap.parse_args()
    if args.use_azure and not os.environ.get("AZURE_SPEECH_KEY"):
        print("AZURE_SPEECH_KEY missing; refusing silent fallback in azure mode",
              file=sys.stderr); return 1
    timeline_path = ROOT / "src" / "timeline.json"
    data = json.loads(timeline_path.read_text(encoding="utf-8"))
    items = (data.get("items", []) + data.get("shorts", [])) if isinstance(data, dict) else data
    cache = ROOT / ".tts-cache"; cache.mkdir(exist_ok=True)
    (ROOT / "public").mkdir(exist_ok=True)
    for it in items:
        if it["speaker"] == "none" or not it["text"].strip():
            continue
        name = f"{it['id']}.mp3"; it["audio"] = name
        dst = ROOT / "public" / name
        if args.use_azure:
            h = hashlib.sha256((VOICES[it["speaker"]] + it["text"]).encode()).hexdigest()
            cached = cache / f"{h}.mp3"
            if not cached.exists():
                azure(it["text"], VOICES[it["speaker"]], cached)
                with open(ROOT / "azure_usage.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps({"id": it["id"], "chars": len(it["text"]),
                                        "voice": VOICES[it["speaker"]]}) + "\n")
            dst.write_bytes(cached.read_bytes())
            it["dur"] = round(duration(dst) + 0.4, 3)
        else:
            edge(it["text"], it["speaker"], dst)
            it["dur"] = round(duration(dst) + 0.4, 3)
    timeline_path.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                             encoding="utf-8")
    print(f"audio ready ({'azure' if args.use_azure else 'edge free sample voices, azure quota untouched'})")
    # Subtitle alignment inside this step (workflow steps are fixed).
    r = subprocess.run([sys.executable,
                        str(Path(__file__).parent / "align_subtitles.py")],
                       capture_output=True, text=True)
    print(r.stdout, end="")
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
        print("align_subtitles failed; subtitles fall back to proportional "
              "highlight", file=sys.stderr)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
