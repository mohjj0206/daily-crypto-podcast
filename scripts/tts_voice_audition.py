"""Generate isolated, comparable Google WaveNet prosody audition samples."""
from __future__ import annotations
import base64, html, json, os, re, shutil, subprocess, urllib.error, urllib.request
from pathlib import Path

OUT_DIR = Path(os.environ.get("TTS_AUDITION_OUTPUT_DIR", "tts_voice_audition"))
SAMPLES = {
    "male": "大家好，我是比特汪。今天我們要拆解一個重要的市場訊號：比特幣從十二萬六千美元回撤百分之四十六點七五，這究竟是短期修正，還是市場結構正在改變？",
    "female": "我是以太喵。判斷市場不能只看價格，還要一起觀察 RSI 是否低於三十、均線交叉、MVRV Z-Score、ETF 資金流向，以及機構持倉變化。數據看起來很熱鬧，但我們更在意它們背後代表的因果關係。",
}
VOICE_PROFILES = {
    "taiwan_wavenet": {
        "label": "台灣國語 WaveNet（現行基準）",
        "male": ("cmn-TW", "cmn-TW-Wavenet-B"),
        "female": ("cmn-TW", "cmn-TW-Wavenet-A"),
        "supports_speaking_rate": True,
        "accent_note": "台灣國語",
    },
    "chirp3_orus_kore": {
        "label": "Chirp 3 HD Orus／Kore",
        "male": ("cmn-CN", "cmn-CN-Chirp3-HD-Orus"),
        "female": ("cmn-CN", "cmn-CN-Chirp3-HD-Kore"),
        "supports_speaking_rate": False,
        "accent_note": "官方目前列為中國普通話 cmn-CN；請特別檢查是否有不符合台灣頻道的口音",
    },
    "chirp3_puck_zephyr": {
        "label": "Chirp 3 HD Puck／Zephyr",
        "male": ("cmn-CN", "cmn-CN-Chirp3-HD-Puck"),
        "female": ("cmn-CN", "cmn-CN-Chirp3-HD-Zephyr"),
        "supports_speaking_rate": False,
        "accent_note": "官方目前列為中國普通話 cmn-CN；請特別檢查是否有不符合台灣頻道的口音",
    },
}
VOICES = {
    "male": VOICE_PROFILES["taiwan_wavenet"]["male"],
    "female": VOICE_PROFILES["taiwan_wavenet"]["female"],
}
VARIANTS = {
    "A_google_native_1_2x": {"label": "A｜Google 原生 1.2 倍（目前基準）", "mode": "native_rate", "rate": 1.2},
    "B_google_native_1_0x": {"label": "B｜Google 原生 1.0 倍（自然語速）", "mode": "native_rate", "rate": 1.0},
    "C_google_pitch_preserved_1_2x": {"label": "C｜1.0 倍合成後保留音高加速至 1.2 倍", "mode": "pitch_preserved", "rate": 1.0, "stretch": 1.2},
    "D_google_semantic_pauses": {"label": "D｜1.0 倍合成＋語意停頓", "mode": "semantic_pauses", "rate": 1.0},
    "E_chirp3_orus_kore_1_2x": {"label": "E｜Chirp 3 HD Orus／Kore｜保留音高加速至 1.2 倍", "mode": "pitch_preserved", "rate": 1.0, "stretch": 1.2, "voice_profile": "chirp3_orus_kore"},
    "F_chirp3_puck_zephyr_1_2x": {"label": "F｜Chirp 3 HD Puck／Zephyr｜保留音高加速至 1.2 倍", "mode": "pitch_preserved", "rate": 1.0, "stretch": 1.2, "voice_profile": "chirp3_puck_zephyr"},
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

def synth_google(text: str, language_code: str, voice_name: str, api_key: str, speaking_rate: float, semantic_pauses: bool = False, supports_speaking_rate: bool = True) -> bytes:
    endpoint = "https://texttospeech.googleapis.com/v1/text:synthesize"
    input_value = {"ssml": _semantic_ssml(text)} if semantic_pauses else {"text": text}
    audio_config = {"audioEncoding": "MP3", "pitch": 0.0}
    if supports_speaking_rate:
        audio_config["speakingRate"] = speaking_rate
    payload = {
        "input": input_value,
        "voice": {"languageCode": language_code, "name": voice_name},
        "audioConfig": audio_config,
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
    profile = VOICE_PROFILES.get(variant.get("voice_profile", "taiwan_wavenet"), VOICE_PROFILES["taiwan_wavenet"])
    for role in ("male", "female"):
        language_code, voice = profile[role]
        source = OUT_DIR / (name + "_" + role + "_source.mp3")
        final = OUT_DIR / (name + "_" + role + ".mp3")
        source.write_bytes(synth_google(SAMPLES[role], language_code, voice, api_key, variant["rate"], variant["mode"] == "semantic_pauses", profile["supports_speaking_rate"]))
        source_duration = _duration(source)
        if variant["mode"] == "pitch_preserved":
            _stretch_pitch_preserving(source, final, variant["stretch"])
        else:
            shutil.copyfile(source, final)
        parts.append(final)
        voices[role] = {"language_code": language_code, "voice": voice, "source_duration_seconds": source_duration, "final_duration_seconds": _duration(final)}
    combined = OUT_DIR / (name + ".mp3")
    _combine(parts, combined)
    return {"name": name, "label": variant["label"], "status": "success", "mode": variant["mode"], "voice_profile": profile["label"], "accent_note": profile["accent_note"], "google_speaking_rate": variant["rate"] if profile["supports_speaking_rate"] else None, "post_synthesis_speed_factor": variant.get("stretch"), "voices": voices, "combined_file": combined.name, "duration_seconds": _duration(combined)}

def main() -> int:
    key = os.environ.get("GOOGLE_TTS_KEY", "").strip()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "title": "幣看深潛 TTS 第二輪試音比較", "provider": "Google Cloud TTS WaveNet + Chirp 3 HD",
        "voice_profiles": VOICE_PROFILES, "voice_pair": VOICES, "script": SAMPLES,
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
            "E/F 使用 Google 官方列出的 cmn-CN Chirp 3 HD 男女聲，API 不傳 speakingRate；合成後用 FFmpeg atempo=1.2 保持最終語速一致。",
            "E/F 是中國普通話音色的探索組，不代表台灣國語；是否接受口音必須由聽者判斷。",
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
    lines = ["# 幣看深潛 TTS 第二輪試音結果", "", "六組都先播比特汪，再播以太喵。請用同一設備、相同音量比較。", "", "| 組別 | 測試差異 | 狀態 | 雙主持人音檔 |", "|---|---|---|---|"]
    for item in report["profiles"]:
        lines.append("| " + item["label"] + " | " + item.get("mode", "-") + " | " + item["status"] + " | " + item.get("combined_file", "-") + " |")
        if item.get("error") or item.get("reason"):
            lines.append("> " + (item.get("error") or item.get("reason")) + "\n")
    lines += ["", "## 新音色特別提醒", "", "- E/F 為 cmn-CN 中國普通話 Chirp 3 HD，主要比較音色自然度與角色表現；若口音不符合頻道定位，即使聲音更自然也不應直接採用。", "- 所有可用組別最終播放速度均為 1.2 倍；E/F 以原速合成後使用保留音高的 atempo=1.2。", "", "## 試音稿", "", "**比特汪：** " + SAMPLES["male"], "", "**以太喵：** " + SAMPLES["female"], "", "## 公平比較方式", "", "- A 對 B：判斷原生 1.2 倍是否讓聲音更機械。", "- B 對 C：判斷保留音高加速是否比原生 1.2 倍自然。", "- B 對 D：判斷語意停頓是否改善呼吸感與句子層次。", "- 另外留意台灣口音、數字清晰度、RSI／MVRV Z-Score／ETF 等術語，以及兩位主持人的角色辨識度。", "- C 若有金屬感、顫動或尾音破碎，請直接判定不適合。", "", "本流程不會變更正式影片配音或字幕時間軸，也不會上傳 YouTube。"]
    (OUT_DIR / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if not any(item["status"] == "success" for item in report["profiles"]):
        raise SystemExit("沒有任何一組 TTS 試音成功；請檢查 GOOGLE_TTS_KEY 與 Actions log。")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
