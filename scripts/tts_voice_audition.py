"""Generate isolated, comparable Traditional Chinese TTS audition samples.

This utility never imports or modifies the production TTS pipeline. It writes
one MP3 per voice-pair profile plus a machine-readable audition report.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

OUT_DIR = Path(os.environ.get("TTS_AUDITION_OUTPUT_DIR", "tts_voice_audition"))
SAMPLES = {
    "male": (
        "大家好，我是比特汪。今天我們要拆解一個重要的市場訊號："
        "比特幣從十二萬六千美元回撤百分之四十六點七五，"
        "這究竟是短期修正，還是市場結構正在改變？"
    ),
    "female": (
        "我是以太喵。判斷市場不能只看價格，還要一起觀察 RSI 是否低於三十、"
        "均線交叉、MVRV Z-Score、ETF 資金流向，以及機構持倉變化。"
        "數據看起來很熱鬧，但我們更在意它們背後代表的因果關係。"
    ),
}
PROFILES = {
    "google_wavenet_baseline": {
        "male": ("cmn-TW", "cmn-TW-Wavenet-B"),
        "female": ("cmn-TW", "cmn-TW-Wavenet-A"),
        "provider": "Google Cloud TTS",
    },
    "azure_yunjhe_hsiaochen": {
        "male": ("zh-TW", "zh-TW-YunJheNeural"),
        "female": ("zh-TW", "zh-TW-HsiaoChenNeural"),
        "provider": "Microsoft Azure Neural TTS",
    },
    "azure_yunjhe_hsiaoyu": {
        "male": ("zh-TW", "zh-TW-YunJheNeural"),
        "female": ("zh-TW", "zh-TW-HsiaoYuNeural"),
        "provider": "Microsoft Azure Neural TTS",
    },
}


def _post_json(url: str, payload: dict, headers: dict, timeout: int = 45) -> bytes:
    request = urllib.request.Request(
        url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers, method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def synth_google(text: str, voice_name: str, api_key: str) -> bytes:
    endpoint = "https://texttospeech.googleapis.com/v1/text:synthesize"
    payload = {
        "input": {"text": text},
        "voice": {"languageCode": "cmn-TW", "name": voice_name},
        "audioConfig": {
            "audioEncoding": "MP3",
            "speakingRate": 1.2,
            "pitch": 0.0,
        },
    }
    raw = _post_json(
        endpoint + "?key=" + api_key, payload,
        {"Content-Type": "application/json"},
    )
    data = json.loads(raw.decode("utf-8"))
    import base64
    return base64.b64decode(data["audioContent"], validate=True)


def synth_azure(text: str, voice_name: str, key: str, region: str) -> bytes:
    endpoint = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
    escaped = (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    ssml = (
        '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
        'xml:lang="zh-TW"><voice name="' + voice_name + '">'
        '<prosody rate="+20%">' + escaped + '</prosody></voice></speak>'
    )
    request = urllib.request.Request(
        endpoint, data=ssml.encode("utf-8"),
        headers={
            "Ocp-Apim-Subscription-Key": key,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3",
            "User-Agent": "daily-crypto-podcast-tts-audition",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def _duration(path: Path) -> float | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        check=True, capture_output=True, text=True,
    )
    return round(float(result.stdout.strip()), 2)


def _combine(parts: list[Path], destination: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("找不到 ffmpeg，無法合併同一組雙主持人試音。")
    concat_file = destination.with_suffix(".concat.txt")
    concat_file.write_text(
        "".join("file '" + p.resolve().as_posix().replace("'", "'\\''") + "'\n" for p in parts),
        encoding="utf-8",
",
    )
    try:
        subprocess.run(
            [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
             "-c", "copy", str(destination)],
            check=True, capture_output=True, text=True,
        )
    finally:
        concat_file.unlink(missing_ok=True)


def main() -> int:
    google_key = os.environ.get("GOOGLE_TTS_KEY", "").strip()
    azure_key = os.environ.get("AZURE_SPEECH_KEY", "").strip()
    azure_region = os.environ.get("AZURE_SPEECH_REGION", "").strip()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "title": "幣看深潛 TTS 試音比較",
        "sample_rate_target": "Google 1.2x; Azure +20% prosody",
        "script": SAMPLES,
        "profiles": [],
        "notes": [
            "所有樣本使用完全相同的繁體中文稿件；Google 與 Azure 語速設定皆為約 1.2 倍。",
            "本試音不會修改正式 TTS 設定，也不會上傳 YouTube。",
            "Azure 樣本只有在 AZURE_SPEECH_KEY 與 AZURE_SPEECH_REGION 都存在時才會生成。",
        ],
    }
    for profile_name, profile in PROFILES.items():
        is_google = profile["provider"].startswith("Google")
        if is_google and not google_key:
            report["profiles"].append({"name": profile_name, "status": "skipped", "reason": "缺少 GOOGLE_TTS_KEY"})
            continue
        if not is_google and not (azure_key and azure_region):
            report["profiles"].append({"name": profile_name, "status": "skipped", "reason": "缺少 AZURE_SPEECH_KEY 或 AZURE_SPEECH_REGION"})
            continue
        parts = []
        voice_details = {}
        try:
            for role in ("male", "female"):
                language, voice = profile[role]
                audio = (
                    synth_google(SAMPLES[role], voice, google_key)
                    if is_google else synth_azure(SAMPLES[role], voice, azure_key, azure_region)
                )
                part = OUT_DIR / f"{profile_name}_{role}.mp3"
                part.write_bytes(audio)
                parts.append(part)
                voice_details[role] = {"voice": voice, "duration_seconds": _duration(part)}
            combined = OUT_DIR / f"{profile_name}.mp3"
            _combine(parts, combined)
            report["profiles"].append({
                "name": profile_name, "provider": profile["provider"],
                "status": "success", "voices": voice_details,
                "combined_file": combined.name, "duration_seconds": _duration(combined),
            })
        except (urllib.error.HTTPError, urllib.error.URLError, KeyError, ValueError, RuntimeError) as exc:
            report["profiles"].append({
                "name": profile_name, "provider": profile["provider"],
                "status": "failed", "error": str(exc)[:1200],
            })
    report_path = OUT_DIR / "report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# 幣看深潛 TTS 試音結果", "",
        "每組 MP3 先播放比特汪，再播放以太喵；請用耳機比較自然度、台灣口音、數字與英文術語。", "",
        "| 組別 | 配音組合 | 狀態 | 音檔 |",
        "|---|---|---|---|",
    ]
    for item in report["profiles"]:
        voices = item.get("voices", {})
        pair = " / ".join(voices.get(role, {}).get("voice", "-") for role in ("male", "female"))
        filename = item.get("combined_file", "-")
        lines.append(f"| {item['name']} | {pair or '-'} | {item['status']} | {filename} |")
        if item.get("error") or item.get("reason"):
            lines.append(f"\n> {item.get('error') or item.get('reason')}\n")
    lines += [
        "", "## 試音稿", "",
        "**比特汪：** " + SAMPLES["male"], "",
        "**以太喵：** " + SAMPLES["female"], "",
        "## 注意事項", "",
        "- Google 使用目前正式製作的 WaveNet A/B 作為基準，並以 1.2 倍語速試音。",
        "- Azure 使用 YunJhe 男聲，搭配 HsiaoChen 或 HsiaoYu 女聲；SSML 語速設定為 +20%。",
        "- 若 Azure 憑證尚未設定，Azure 組別會標示 skipped，不會影響 Google 基準音檔。",
        "- 本流程僅生成試聽檔與報告，不呼叫影片製作或 YouTube 上傳。",
    ]
    (OUT_DIR / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if not any(item["status"] == "success" for item in report["profiles"]):
        raise SystemExit("沒有任何一組 TTS 試音成功；請檢查必要 API Secrets 與 Actions log。")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
