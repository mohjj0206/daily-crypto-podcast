"""Generate isolated, comparable Google WaveNet prosody audition samples."""
from __future__ import annotations
import base64, html, json, os, re, shutil, subprocess, urllib.error, urllib.request
from pathlib import Path

OUT_DIR = Path(os.environ.get("TTS_AUDITION_OUTPUT_DIR", "tts_voice_audition"))
SAMPLES = {
    "male": "大家好，我是比特汪。今天我們要拆解一個重要的市場訊號：比特幣從十二萬六千美元回撤百分之四十六點七五，這究竟是短期修正，還是市場結構正在改變？",
    "female": "我是以太喵。判斷市場不能只看價格，還要一起觀察 RSI 是否低於三十、均線交叉、MVRV Z-Score、ETF 資金流向，以及機構持倉變化。數據看起來很熱鬧，但我們更在意它們背後代表的因果關係。",
}
VOICES = {
    "male": ("cmn-TW", "cmn-TW-Wavenet-B"),
    "female": ("cmn-TW", "cmn-TW-Wavenet-A"),
}
VARIANTS = {
    "A_google_native_1_2x": {"label": "A｜Google 原生 1.2 倍（目前基準）", "mode": "native_rate", "rate": 1.2},
    "B_google_native_1_0x": {"label": "B｜Google 原生 1.0 倍（自然語速）", "mode": "native_rate", "rate": 1.0},
    "C_google_pitch_preserved_1_2x": {"label": "C｜1.0 倍合成後保留音高加速至 1.2 倍", "mode": "pitch_preserved", "rate": 1.0, "stretch": 1.2},
    "D_google_semantic_pauses": {"label": "D｜1.0 倍合成＋語意停頓", "mode": "semantic_pauses", "rate": 1.0},
}

def _post_json(url: str, payload: dict, headers: dict, timeout: int = 45) -> bytes:
    request = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()

def _semantic_ssml(text: str) -> str:
    pieces = re.split(r"([，、；：。！？])", text)
    pauses = {"，": 180, "、": 130, "；": 240, "：": 260, "。": 340, "！": 360, "？": 400, "!": 360, "?": 400}
    output = []
    for piece in pieces:
        if piece:
            output.append(html.escape(piece))
            if piece in pauses:
                output.append('<break time="' + str(pauses[piece]) + 'ms"/>')
    return "<speak>" + "".join(output) + "</speak>"

def synth_google(text: str, voice_name: str, api_key: str, speaking_rate: float, semantic_pauses: bool = False) -> bytes:
    endpoint = "https://texttospeech.googleapis.com/v1/text:synthesize"
    input_value = {"ssml": _semantic_ssml(text)} if semantic_pauses else {"text": text}
    payload = {
        "input": input_value,
        "voice": {"languageCode": "cmn-TW", "name": voice_name},
        "audioConfig": {"audioEncoding": "MP3", "speakingRate": speaking_rate, "pitch": 0.0},
    }
    raw = _post_json(endpoint + "?key=" + api_key, payload, {"Content-Type": "application/json"})
    return base64.b64decode(json.loads(raw.decode("utf-8"))["audioContent"], validate=True)

def _duration(path: Path) -> float | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    result = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)], check=True, capture_output=True, text=True)
    return round(float(result.stdout.strip()), 2)

def _combine(parts: list[Path], destination: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("找不到 ffmpeg，無法合併雙主持人試音。")
    concat_file = destination.with_suffix(".concat.txt")
    concat_file.write_text("".join("file '" + p.resolve().as_posix().replace("'", "'\\''") + "'\n" for p in parts), encoding="utf-8")
    try:
        subprocess.run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file), "-c", "copy", str(destination)], check=True, capture_output=True, text=True)
    finally:
        concat_file.unlink(missing_ok=True)

def _stretch_pitch_preserving(source: Path, destination: Path, factor: float) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("找不到 ffmpeg，無法進行保留音高的語速調整。")
    subprocess.run([ffmpeg, "-y", "-i", str(source), "-filter:a", "atempo=" + str(factor), "-codec:a", "libmp3lame", "-b:a", "192k", str(destination)], check=True, capture_output=True, text=True)

def _generate_variant(api_key: str, name: str, variant: dict) -> dict:
    parts, voices = [], {}
    for role in ("male", "female"):
        _, voice = VOICES[role]
        source = OUT_DIR / (name + "_" + role + "_source.mp3")
        final = OUT_DIR / (name + "_" + role + ".mp3")
        source.write_bytes(synth_google(SAMPLES[role], voice, api_key, variant["rate"], variant["mode"] == "semantic_pauses"))
        source_duration = _duration(source)
        if variant["mode"] == "pitch_preserved":
            _stretch_pitch_preserving(source, final, variant["stretch"])
        else:
            shutil.copyfile(source, final)
        parts.append(final)
        voices[role] = {"voice": voice, "source_duration_seconds": source_duration, "final_duration_seconds": _duration(final)}
    combined = OUT_DIR / (name + ".mp3")
    _combine(parts, combined)
    return {"name": name, "label": variant["label"], "status": "success", "mode": variant["mode"], "google_speaking_rate": variant["rate"], "post_synthesis_speed_factor": variant.get("stretch"), "voices": voices, "combined_file": combined.name, "duration_seconds": _duration(combined)}

def main() -> int:
    key = os.environ.get("GOOGLE_TTS_KEY", "").strip()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "title": "幣看深潛 TTS 第二輪試音比較", "provider": "Google Cloud TTS WaveNet",
        "voice_pair": VOICES, "script": SAMPLES,
        "comparison_design": [
            "A/B 僅改變 Google speakingRate：1.2 與 1.0。",
            "B/C 使用相同 1.0 倍原始合成；C 額外使用 FFmpeg atempo=1.2，保留音高。",
            "B/D 都是 1.0 倍；D 只增加依標點設計的 SSML 語意停頓，不改動口播文字。",
        ],
        "profiles": [],
        "notes": [
            "所有版本使用完全相同的台詞、男女聲與音高設定。",
            "C 為後製保留音高加速，可能出現時間伸縮偽影，需以實際聆聽判斷。",
            "D 的 SSML 只增加停頓標記，實際發音文字不變。",
            "本流程只生成試聽檔，不修改正式 TTS，不執行 Daily、Mini Story 或 YouTube 上傳。",
        ],
    }
    if not key:
        report["profiles"] = [{"name": n, "label": v["label"], "status": "skipped", "reason": "缺少 GOOGLE_TTS_KEY"} for n, v in VARIANTS.items()]
    else:
        for name, variant in VARIANTS.items():
            try:
                report["profiles"].append(_generate_variant(key, name, variant))
            except (urllib.error.HTTPError, urllib.error.URLError, KeyError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
                report["profiles"].append({"name": name, "label": variant["label"], "status": "failed", "error": str(exc)[:1200]})
    (OUT_DIR / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# 幣看深潛 TTS 第二輪試音結果", "", "四組都先播比特汪，再播以太喵。請用同一設備、相同音量比較。", "", "| 組別 | 測試差異 | 狀態 | 雙主持人音檔 |", "|---|---|---|---|"]
    for item in report["profiles"]:
        lines.append("| " + item["label"] + " | " + item.get("mode", "-") + " | " + item["status"] + " | " + item.get("combined_file", "-") + " |")
        if item.get("error") or item.get("reason"):
            lines.append("> " + (item.get("error") or item.get("reason")) + "\n")
    lines += ["", "## 試音稿", "", "**比特汪：** " + SAMPLES["male"], "", "**以太喵：** " + SAMPLES["female"], "", "## 公平比較方式", "", "- A 對 B：判斷原生 1.2 倍是否讓聲音更機械。", "- B 對 C：判斷保留音高加速是否比原生 1.2 倍自然。", "- B 對 D：判斷語意停頓是否改善呼吸感與句子層次。", "- 另外留意台灣口音、數字清晰度、RSI／MVRV Z-Score／ETF 等術語，以及兩位主持人的角色辨識度。", "- C 若有金屬感、顫動或尾音破碎，請直接判定不適合。", "", "本流程不會變更正式影片配音或字幕時間軸，也不會上傳 YouTube。"]
    (OUT_DIR / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if not any(item["status"] == "success" for item in report["profiles"]):
        raise SystemExit("沒有任何一組 TTS 試音成功；請檢查 GOOGLE_TTS_KEY 與 Actions log。")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
