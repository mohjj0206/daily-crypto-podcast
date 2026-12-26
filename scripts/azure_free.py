#!/usr/bin/env python3
"""Azure 免費資源統一入口（Mo 2026-12-26「免費用得到的全部用」）。

原則：
- 只用免費層（F0 / Always Free），絕不付費升級；超額由本模組閘門先擋下，
  Azure 端 F0 本身也會拒絕（429）不會自動扣款。
- 每項服務用量寫 JSONL 帳本（data/azure_free_usage.jsonl），每月（UTC 自然月）
  累計達 80% 警告、達 95% 停用該服務（回傳 skipped，管線走既有備援）。
- Key 只從環境變數讀（GitHub Actions Secrets），不寫入程式、不印出。
- 缺 secret 的服務回傳 {"status": "skipped", "reason": "missing_secret:..."}，
  不讓管線失敗；等 Mo 在 Portal 建立資源並填 secret 後自動生效。

服務與免費額度（每月，UTC 自然月重置）：
  tts            500,000 字   （既有，media/azure_budget.py 管，本模組只登記）
  stt            5 小時       同一把 Speech key（AZURE_SPEECH_KEY/REGION）
  speech_translate 5 小時     同一把 Speech key（SDK）
  translator     2,000,000 字 AZURE_TRANSLATOR_KEY/REGION（待 Mo 建立）
  face           30,000 次    AZURE_FACE_KEY/ENDPOINT（待 Mo 建立；只做偵測）
  vision         5,000 次     AZURE_VISION_KEY/ENDPOINT（待 Mo 建立，12 個月）
  language       5,000 筆     AZURE_LANGUAGE_KEY/ENDPOINT（待 Mo 建立）

用法：
  python scripts/azure_free.py usage
  python scripts/azure_free.py stt interview.wav --language en-US --srt out.srt
  python scripts/azure_free.py speech-translate clip.wav --from en-US --to zh-Hant
  python scripts/azure_free.py translate --to zh-Hant --text "hello"
  python scripts/azure_free.py face frame.jpg
  python scripts/azure_free.py vision frame.jpg
  python scripts/azure_free.py language --text "留言內容"
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

WARN_RATIO = 0.80
STOP_RATIO = 0.95
LEDGER_PATH = Path(os.environ.get(
    "AZURE_FREE_LEDGER", "data/azure_free_usage.jsonl"))

# service -> (每月免費額度, 單位, 需要的 env)
SERVICES: dict[str, dict] = {
    "tts": {"quota": 500_000, "unit": "chars",
            "env": ["AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"],
            "note": "既有，media/azure_budget.py 守門"},
    "stt": {"quota": 5 * 3600, "unit": "seconds",
            "env": ["AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"],
            "note": "二創訪談原聲轉字幕"},
    "speech_translate": {"quota": 5 * 3600, "unit": "seconds",
                         "env": ["AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"],
                         "note": "訪談語音直接翻中文（SDK）"},
    "translator": {"quota": 2_000_000, "unit": "chars",
                   "env": ["AZURE_TRANSLATOR_KEY", "AZURE_TRANSLATOR_REGION"],
                   "note": "文字翻譯（二創字幕/英文版）"},
    "face": {"quota": 30_000, "unit": "calls",
             "env": ["AZURE_FACE_KEY"],
             "note": "人臉偵測（馬賽克）；只偵測不辨識，免 Limited Access 申請"},
    "vision": {"quota": 5_000, "unit": "calls",
               "env": ["AZURE_VISION_KEY"],
               "note": "素材標籤/OCR（免費 12 個月）"},
    "language": {"quota": 5_000, "unit": "records",
                 "env": ["AZURE_LANGUAGE_KEY"],
                 "note": "留言情緒/關鍵詞/實體"},
}


# Mo 2026-12-26 建立的免費資源端點預設（East Asia），secret 只需金鑰
DEFAULT_ENDPOINTS = {
    "AZURE_FACE_ENDPOINT": "https://meow-face.cognitiveservices.azure.com",
    "AZURE_VISION_ENDPOINT": "https://meow-vision.cognitiveservices.azure.com",
    "AZURE_LANGUAGE_ENDPOINT": "https://meow-language.cognitiveservices.azure.com",
}


def _endpoint(name: str) -> str:
    return (os.environ.get(name) or DEFAULT_ENDPOINTS[name]).rstrip("/")


class QuotaBlocked(RuntimeError):
    pass


def _month_key(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m")


def ledger_entries(path: Path = LEDGER_PATH) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def monthly_used(service: str, *, path: Path = LEDGER_PATH,
                 now: datetime | None = None) -> float:
    mk = _month_key(now)
    return sum(float(e.get("amount", 0)) for e in ledger_entries(path)
               if e.get("service") == service
               and str(e.get("ts", "")).startswith(mk))


def record(service: str, amount: float, purpose: str, *,
           path: Path = LEDGER_PATH) -> dict:
    entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "service": service, "amount": amount,
             "unit": SERVICES[service]["unit"], "purpose": purpose}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def guard(service: str, amount: float, *, path: Path = LEDGER_PATH) -> dict:
    """呼叫前閘門：缺 secret 或達 95% 回 skipped；達 80% 附 warn。"""
    missing = [k for k in SERVICES[service]["env"] if not os.environ.get(k)]
    if missing:
        return {"status": "skipped",
                "reason": "missing_secret:" + ",".join(missing)}
    quota = SERVICES[service]["quota"]
    used = monthly_used(service, path=path)
    ratio_after = (used + amount) / quota if quota else 1.0
    if ratio_after >= STOP_RATIO:
        return {"status": "skipped",
                "reason": f"quota_guard:{ratio_after:.0%}>={STOP_RATIO:.0%}",
                "used": used, "quota": quota}
    return {"status": "ok", "warn": ratio_after >= WARN_RATIO,
            "used": used, "quota": quota, "ratio_after": round(ratio_after, 4)}


def usage_report(*, path: Path = LEDGER_PATH) -> dict:
    report = {}
    for svc, meta in SERVICES.items():
        used = monthly_used(svc, path=path)
        report[svc] = {
            "used": used, "quota": meta["quota"], "unit": meta["unit"],
            "ratio": round(used / meta["quota"], 4) if meta["quota"] else None,
            "warn80": used >= meta["quota"] * WARN_RATIO,
            "configured": all(os.environ.get(k) for k in meta["env"]),
            "note": meta["note"],
        }
    return report


def _http_json(url: str, *, data: bytes, headers: dict,
               timeout: int = 120) -> dict | list:
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            return json.loads(body) if body.strip() else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"Azure HTTP {e.code}: {detail}") from e


# ---------------------------------------------------------------- STT
def _ffmpeg() -> str:
    import shutil
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _wav_seconds(path: str) -> float:
    import re, shutil
    if shutil.which("ffprobe"):
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", path], capture_output=True, text=True)
        try:
            return float(out.stdout.strip())
        except ValueError:
            pass
    out = subprocess.run([_ffmpeg(), "-i", path],
                         capture_output=True, text=True)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", out.stderr)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return 0.0


def _to_wav16k(src: str, dst: str, start: float = 0.0,
               dur: float | None = None) -> None:
    cmd = [_ffmpeg(), "-y", "-v", "error", "-ss", str(start), "-i", src]
    if dur:
        cmd += ["-t", str(dur)]
    cmd += ["-ac", "1", "-ar", "16000", "-sample_fmt", "s16", dst]
    subprocess.run(cmd, check=True)


def stt_file(audio: str, *, language: str = "en-US",
             purpose: str = "erchuang", chunk_seconds: int = 55,
             ledger: Path = LEDGER_PATH) -> dict:
    """短音訊 REST 辨識；長檔自動切 55 秒段逐段送，回傳帶時間軸 segments。"""
    total = _wav_seconds(audio)
    gate = guard("stt", total, path=ledger)
    if gate["status"] != "ok":
        return gate
    region = os.environ["AZURE_SPEECH_REGION"]
    url = (f"https://{region}.stt.speech.microsoft.com/speech/recognition/"
           f"conversation/cognitiveservices/v1"
           f"?language={urllib.parse.quote(language)}&format=detailed")
    headers = {"Ocp-Apim-Subscription-Key": os.environ["AZURE_SPEECH_KEY"],
               "Content-Type": "audio/wav; codecs=audio/pcm; samplerate=16000",
               "Accept": "application/json"}
    segments, offset = [], 0.0
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        while offset < max(total, 0.1):
            chunk = str(Path(td) / f"chunk_{int(offset)}.wav")
            _to_wav16k(audio, chunk, start=offset, dur=chunk_seconds)
            res = _http_json(url, data=Path(chunk).read_bytes(),
                             headers=headers)
            if isinstance(res, dict) and res.get("RecognitionStatus") == "Success":
                best = (res.get("NBest") or [{}])[0]
                segments.append({
                    "start": round(offset + res.get("Offset", 0) / 1e7, 2),
                    "end": round(offset + (res.get("Offset", 0)
                                           + res.get("Duration", 0)) / 1e7, 2),
                    "text": best.get("Display", res.get("DisplayText", "")),
                    "confidence": best.get("Confidence")})
            offset += chunk_seconds
            if total <= chunk_seconds:
                break
    record("stt", round(total, 1), purpose, path=ledger)
    return {"status": "ok", "warn": gate["warn"], "seconds": round(total, 1),
            "language": language, "segments": segments}


def segments_to_srt(segments: list[dict]) -> str:
    def ts(s: float) -> str:
        ms = int(round(s * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        sec, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"
    lines = []
    for i, seg in enumerate(segments, 1):
        lines += [str(i), f"{ts(seg['start'])} --> {ts(seg['end'])}",
                  seg["text"], ""]
    return "\n".join(lines)


# ------------------------------------------------- Speech Translation (SDK)
def speech_translate_file(audio: str, *, from_language: str = "en-US",
                          to_language: str = "zh-Hant",
                          purpose: str = "erchuang",
                          ledger: Path = LEDGER_PATH) -> dict:
    total = _wav_seconds(audio)
    gate = guard("speech_translate", total, path=ledger)
    if gate["status"] != "ok":
        return gate
    try:
        import azure.cognitiveservices.speech as speechsdk
    except ImportError:
        return {"status": "skipped",
                "reason": "sdk_missing:pip install azure-cognitiveservices-speech"}
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        wav = str(Path(td) / "in.wav")
        _to_wav16k(audio, wav)
        cfg = speechsdk.translation.SpeechTranslationConfig(
            subscription=os.environ["AZURE_SPEECH_KEY"],
            region=os.environ["AZURE_SPEECH_REGION"])
        cfg.speech_recognition_language = from_language
        cfg.add_target_language(to_language)
        recognizer = speechsdk.translation.TranslationRecognizer(
            translation_config=cfg,
            audio_config=speechsdk.audio.AudioConfig(filename=wav))
        segments, done = [], []

        def on_recognized(evt):
            r = evt.result
            if r.reason == speechsdk.ResultReason.TranslatedSpeech and r.text:
                segments.append({
                    "start": round(r.offset / 1e7, 2),
                    "end": round((r.offset + r.duration) / 1e7, 2),
                    "text": r.text,
                    "translated": r.translations.get(to_language, "")})

        recognizer.recognized.connect(on_recognized)
        recognizer.session_stopped.connect(lambda evt: done.append(True))
        recognizer.canceled.connect(lambda evt: done.append(True))
        recognizer.start_continuous_recognition()
        import time
        deadline = time.time() + total + 120
        while not done and time.time() < deadline:
            time.sleep(0.5)
        recognizer.stop_continuous_recognition()
    record("speech_translate", round(total, 1), purpose, path=ledger)
    return {"status": "ok", "warn": gate["warn"], "seconds": round(total, 1),
            "from": from_language, "to": to_language, "segments": segments}


# ------------------------------------------------------------- Translator
def translate_text(texts: list[str], *, to: str = "zh-Hant",
                   from_lang: str | None = None, purpose: str = "erchuang",
                   ledger: Path = LEDGER_PATH) -> dict:
    chars = sum(len(t) for t in texts)
    gate = guard("translator", chars, path=ledger)
    if gate["status"] != "ok":
        return gate
    qs = {"api-version": "3.0", "to": to}
    if from_lang:
        qs["from"] = from_lang
    url = ("https://api.cognitive.microsofttranslator.com/translate?"
           + urllib.parse.urlencode(qs))
    headers = {"Ocp-Apim-Subscription-Key": os.environ["AZURE_TRANSLATOR_KEY"],
               "Ocp-Apim-Subscription-Region":
                   os.environ["AZURE_TRANSLATOR_REGION"],
               "Content-Type": "application/json"}
    res = _http_json(url, data=json.dumps(
        [{"Text": t} for t in texts]).encode(), headers=headers)
    record("translator", chars, purpose, path=ledger)
    return {"status": "ok", "warn": gate["warn"], "chars": chars,
            "translations": [r["translations"][0]["text"] for r in res]}


# ------------------------------------------------------------------- Face
def face_detect(image: str, *, purpose: str = "life_shorts_mosaic",
                ledger: Path = LEDGER_PATH) -> dict:
    """只偵測位置（馬賽克用），不取 faceId、不辨識身分，免申請。"""
    gate = guard("face", 1, path=ledger)
    if gate["status"] != "ok":
        return gate
    endpoint = _endpoint("AZURE_FACE_ENDPOINT")
    url = (f"{endpoint}/face/v1.0/detect?returnFaceId=false"
           f"&returnFaceLandmarks=false&detectionModel=detection_03")
    headers = {"Ocp-Apim-Subscription-Key": os.environ["AZURE_FACE_KEY"],
               "Content-Type": "application/octet-stream"}
    res = _http_json(url, data=Path(image).read_bytes(), headers=headers)
    record("face", 1, purpose, path=ledger)
    faces = [{"x": f["faceRectangle"]["left"], "y": f["faceRectangle"]["top"],
              "w": f["faceRectangle"]["width"],
              "h": f["faceRectangle"]["height"]} for f in res]
    return {"status": "ok", "warn": gate["warn"], "faces": faces}


# ----------------------------------------------------------------- Vision
def vision_analyze(image: str, *, purpose: str = "asset_tagging",
                   ledger: Path = LEDGER_PATH) -> dict:
    gate = guard("vision", 1, path=ledger)
    if gate["status"] != "ok":
        return gate
    endpoint = _endpoint("AZURE_VISION_ENDPOINT")
    url = (f"{endpoint}/computervision/imageanalysis:analyze"
           f"?api-version=2024-02-01&features=tags,caption,objects,read")
    headers = {"Ocp-Apim-Subscription-Key": os.environ["AZURE_VISION_KEY"],
               "Content-Type": "application/octet-stream"}
    res = _http_json(url, data=Path(image).read_bytes(), headers=headers)
    record("vision", 1, purpose, path=ledger)
    return {"status": "ok", "warn": gate["warn"], "result": res}


# --------------------------------------------------------------- Language
def language_analyze(texts: list[str], *, purpose: str = "comment_sentiment",
                     ledger: Path = LEDGER_PATH) -> dict:
    gate = guard("language", len(texts), path=ledger)
    if gate["status"] != "ok":
        return gate
    endpoint = _endpoint("AZURE_LANGUAGE_ENDPOINT")
    url = f"{endpoint}/language/:analyze-text?api-version=2023-04-01"
    headers = {"Ocp-Apim-Subscription-Key": os.environ["AZURE_LANGUAGE_KEY"],
               "Content-Type": "application/json"}
    results = {}
    for kind in ("SentimentAnalysis", "KeyPhraseExtraction",
                 "EntityRecognition"):
        body = {"kind": kind,
                "analysisInput": {"documents": [
                    {"id": str(i), "language": "zh-hant", "text": t}
                    for i, t in enumerate(texts)]},
                "parameters": {"modelVersion": "latest"}}
        results[kind] = _http_json(url, data=json.dumps(body).encode(),
                                   headers=headers)
    record("language", len(texts) * len(results), purpose, path=ledger)
    return {"status": "ok", "warn": gate["warn"], "result": results}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("usage")
    s = sub.add_parser("stt"); s.add_argument("audio")
    s.add_argument("--language", default="en-US"); s.add_argument("--srt")
    s = sub.add_parser("speech-translate"); s.add_argument("audio")
    s.add_argument("--from", dest="from_language", default="en-US")
    s.add_argument("--to", default="zh-Hant")
    s = sub.add_parser("translate"); s.add_argument("--text", required=True)
    s.add_argument("--to", default="zh-Hant"); s.add_argument("--from",
                                                             dest="from_lang")
    s = sub.add_parser("face"); s.add_argument("image")
    s = sub.add_parser("vision"); s.add_argument("image")
    s = sub.add_parser("language"); s.add_argument("--text", required=True)
    args = p.parse_args(argv)

    if args.cmd == "usage":
        out = usage_report()
    elif args.cmd == "stt":
        out = stt_file(args.audio, language=args.language)
        if args.srt and out.get("segments") is not None:
            Path(args.srt).write_text(
                segments_to_srt(out["segments"]), encoding="utf-8")
    elif args.cmd == "speech-translate":
        out = speech_translate_file(args.audio,
                                    from_language=args.from_language,
                                    to_language=args.to)
    elif args.cmd == "translate":
        out = translate_text([args.text], to=args.to,
                             from_lang=args.from_lang)
    elif args.cmd == "face":
        out = face_detect(args.image)
    elif args.cmd == "vision":
        out = vision_analyze(args.image)
    else:
        out = language_analyze([args.text])
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
