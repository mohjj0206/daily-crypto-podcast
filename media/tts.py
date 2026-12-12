"""Google Cloud TTS 合成、SSML 分段與片尾音訊準備。"""

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request


TTS_SSML_BYTE_LIMIT = 4500

# Daily 主影片與 Shorts 統一使用 1.2 倍 Google Cloud TTS 基準語速。
# C 方案（2026-12-12）：情緒的語速起伏由逐句 SSML prosody 承擔，
# audioConfig 只給統一基準，不再依情緒加乘（見 EMOTION_SPEAKING_RATE_FACTOR）。
DAILY_TTS_PROFILE = {"speaking_rate": 1.2}
# All channel programmes share the same host voices and native Google TTS rate.
CHANNEL_TTS_PROFILE = DAILY_TTS_PROFILE

# 主持人語音設定：要換台灣語音只改這一個常數（再由 _resolve_voice_settings
# 讀取）。現行：女聲 cmn-TW-Wavenet-A（以太喵）、男聲 cmn-TW-Wavenet-B（比特汪），
# 備援 Standard-A/B。專案內已知的其他 cmn-TW 台灣國語選項只有男聲
# cmn-TW-Wavenet-C 與 cmn-TW-Neural2-A/B（見 scripts/tts_voice_audition.py）；
# Chirp 3 HD（Orus/Kore/Puck/Zephyr）官方列為 cmn-CN 中國普通話，不是台灣
# 口音，不列入可切換選項。除上述 Wavenet／Standard／Neural2 外，Google Cloud
# TTS 沒有其他台灣國語語音可換——不要編造不存在的語音 ID。
HOST_VOICE_PROFILE = {
    "language_code": "cmn-TW",
    "female": "cmn-TW-Wavenet-A",
    "male": "cmn-TW-Wavenet-B",
    "fallback_female": "cmn-TW-Standard-A",
    "fallback_male": "cmn-TW-Standard-B",
    "alternate_male": "cmn-TW-Wavenet-C",
    "alternate_female": "cmn-TW-Neural2-A",
    "alternate_male_neural2": "cmn-TW-Neural2-B",
}

# 情緒語速／停頓對照（只改 media/tts.py 的這組參數，不改語音 ID）：
# C 方案：audioConfig 語速一律是基準 1.2x，不再依情緒加乘，否則會與
# SSML 逐句 rate 雙重疊加（興奮句衝到 1.4x 以上）。情緒的語速起伏
# 全部由 scripts/voice_text.py 的 _EMOTION SSML rate 承擔；
# 興奮稍快、嚴肅與重大數據放慢；重大數據前後的短停頓由 SSML <break> 執行，
# 見 scripts/voice_text.py 的 _EMOTION break（data 310ms、serious 360ms）與
# 數字前 160ms 停頓。factor 乘上 audioConfig 基準語速（預設 1.2x）。
EMOTION_SPEAKING_RATE_FACTOR = {
    "excited": 1.0, "serious": 1.0, "data": 1.0, "analytical": 1.0, "debate": 1.0,
}
EMOTION_PAUSE_MS = {
    "excited": 90, "serious": 360, "data": 310, "analytical": 190, "debate": 100,
}


def detect_emotion(text):
    """回傳本段第一個情緒標籤（[excited]/[serious]/[data]/[analytical]/[debate]），無則 None。"""
    found = _EMOTION_TAG.findall(str(text or ""))
    return found[0] if found else None


def emotion_speaking_rate(text, base_rate=1.2):
    """audioConfig 語速一律是基準語速（C 方案）：情緒的語速起伏由逐句
    SSML prosody 承擔，這裡不再依情緒加乘，避免雙重疊加。"""
    try:
        base = float(base_rate)
    except (TypeError, ValueError):
        base = 1.2
    emotion = detect_emotion(text)
    factor = EMOTION_SPEAKING_RATE_FACTOR.get(emotion, 1.0) if emotion else 1.0
    return round(min(4.0, max(0.25, base * factor)), 3)
_EMOTION_TAG = re.compile(r"\[(excited|serious|data|analytical|debate)\]")


def _ssml_document(text, build_ssml_inner):
    return f"<speak>{build_ssml_inner(text)}</speak>"


def _split_tts_text(text, build_ssml_inner):
    """Google TTS 的 SSML 上限是 5000 bytes。超長口播先按標點切開。"""
    raw = str(text or "").strip()
    if not raw:
        return [raw]

    def fits(chunk):
        return len(_ssml_document(chunk, build_ssml_inner).encode("utf-8")) <= TTS_SSML_BYTE_LIMIT

    if fits(raw):
        return [raw]

    pieces = [part for part in re.split(r"(?<=[，。！？、；：…!?;\\n])", raw) if part]
    chunks = []
    buffer = ""
    active_emotion = None
    for piece in pieces or [raw]:
        markers = _EMOTION_TAG.findall(piece)
        if active_emotion and not markers:
            piece = f"[{active_emotion}]{piece}"
        candidate = f"{buffer}{piece}"
        if buffer and not fits(candidate):
            chunks.append(buffer)
            buffer = piece
        else:
            buffer = candidate
        if markers:
            active_emotion = markers[-1]
    if buffer:
        chunks.append(buffer)

    fitted = []
    for chunk in chunks:
        if fits(chunk):
            fitted.append(chunk)
            continue
        start = 0
        active_emotion = None
        while start < len(chunk):
            prefix = f"[{active_emotion}]" if active_emotion and not _EMOTION_TAG.match(chunk[start:]) else ""
            low, high, best = 1, len(chunk) - start, 1
            while low <= high:
                mid = (low + high) // 2
                if fits(prefix + chunk[start:start + mid]):
                    best = mid
                    low = mid + 1
                else:
                    high = mid - 1
            fragment = chunk[start:start + best]
            fitted.append(prefix + fragment)
            markers = _EMOTION_TAG.findall(fragment)
            if markers:
                active_emotion = markers[-1]
            start += best
    return [part.strip() for part in fitted if part.strip()] or [raw]


def _split_plain_tts_text(text, byte_limit=TTS_SSML_BYTE_LIMIT):
    """Split Google TTS plain-text input without exceeding the UTF-8 byte limit."""
    raw = str(text or "").strip()
    if not raw:
        return [raw]
    limit = max(256, int(byte_limit))
    if len(raw.encode("utf-8")) <= limit:
        return [raw]
    pieces = [part for part in re.split(r"(?<=[，。！？、；：…!?;\n])", raw) if part]
    chunks = []
    buffer = ""
    for piece in pieces or [raw]:
        if len(piece.encode("utf-8")) > limit:
            if buffer:
                chunks.append(buffer)
                buffer = ""
            fragment = ""
            for char in piece:
                if fragment and len((fragment + char).encode("utf-8")) > limit:
                    chunks.append(fragment)
                    fragment = char
                else:
                    fragment += char
            if fragment:
                chunks.append(fragment)
            continue
        if buffer and len((buffer + piece).encode("utf-8")) > limit:
            chunks.append(buffer)
            buffer = piece
        else:
            buffer += piece
    if buffer:
        chunks.append(buffer)
    return [chunk for chunk in chunks if chunk] or [raw]


def _resolve_voice_settings(role, voice_profile=None):
    profile = voice_profile if isinstance(voice_profile, dict) else {}
    primary = profile.get("primary_voices") or {}
    fallback = profile.get("fallback_voices") or {}
    pitch_by_role = profile.get("pitch_by_role") or {}
    input_format = str(profile.get("input_format") or "ssml").strip().lower()
    if input_format not in {"ssml", "text"}:
        raise ValueError(f"不支援的 Google TTS input_format：{input_format!r}")
    return {
        "primary_voice": primary.get(role) or HOST_VOICE_PROFILE["male" if role == "男" else "female"],
        "fallback_voice": fallback.get(role) or HOST_VOICE_PROFILE["fallback_male" if role == "男" else "fallback_female"],
        "pitch": float(pitch_by_role.get(role, -1.5 if role == "男" else 1.5)),
        "speaking_rate": float(profile.get("speaking_rate", 1.0)),
        "input_format": input_format,
        "timeout_seconds": max(5.0, float(profile.get("timeout_seconds", 30))),
    }


def _build_tts_input(text, input_format, build_ssml_inner):
    if input_format == "text":
        return {"text": text}
    return {"ssml": _ssml_document(text, build_ssml_inner)}


def write_voice_delivery_audit(report_path, pipeline, dialogues, results, voice_profile=None, infer_emotion=None):
    """Persist per-segment voice, emotion and measured audio-duration evidence."""
    from collections import Counter

    profile = voice_profile if isinstance(voice_profile, dict) else {}
    result_by_index = {}
    for row in results or []:
        if not isinstance(row, (tuple, list)) or len(row) < 4:
            continue
        try:
            result_by_index[int(row[0])] = {
                "audio_file": str(row[1] or ""),
                "duration_seconds": round(float(row[3]), 3),
            }
        except (TypeError, ValueError):
            continue

    segments = []
    for index, dialogue in enumerate(dialogues or []):
        if not isinstance(dialogue, (tuple, list)) or len(dialogue) < 2:
            continue
        role, text = str(dialogue[0] or ""), str(dialogue[1] or "")
        settings = _resolve_voice_settings(role, profile)
        audio = result_by_index.get(index, {})
        emotion = infer_emotion(text) if callable(infer_emotion) else "unclassified"
        segments.append({
            "segment": index + 1,
            "speaker": role,
            "emotion": emotion,
            "text": text,
            "configured_primary_voice": settings["primary_voice"],
            "configured_fallback_voice": settings["fallback_voice"],
            "duration_seconds": audio.get("duration_seconds"),
            "audio_file": audio.get("audio_file"),
        })

    durations = [
        item["duration_seconds"] for item in segments
        if isinstance(item.get("duration_seconds"), (int, float))
        and item["duration_seconds"] > 0
    ]
    report = {
        "schema_version": 1,
        "pipeline": str(pipeline),
        "tts_engine": "Google Cloud Text-to-Speech",
        "speaking_rate": float(profile.get("speaking_rate", 1.0)),
        "uniform_audio_rate": bool(profile.get("uniform_audio_rate", False)),
        "input_format": str(profile.get("input_format") or "ssml"),
        "emotion_control": "SSML prosody pitch+rate per clause, clause pauses and emphasis; audioConfig base rate uniform 1.2x",
        "emotion_counts": dict(Counter(item["emotion"] for item in segments)),
        "speaker_counts": dict(Counter(item["speaker"] for item in segments)),
        "segment_count": len(segments),
        "measured_audio_duration_seconds": round(sum(durations), 3),
        "segments_with_measured_duration": len(durations),
        "segments_missing_duration": len(segments) - len(durations),
        "segments": segments,
    }
    directory = os.path.dirname(str(report_path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as report_file:
        json.dump(report, report_file, ensure_ascii=False, indent=2)
        report_file.write("\n")
    print("[Voice Delivery] " + json.dumps({
        "pipeline": report["pipeline"],
        "speaking_rate": report["speaking_rate"],
        "emotion_counts": report["emotion_counts"],
        "segments": report["segment_count"],
        "measured_audio_duration_seconds": report["measured_audio_duration_seconds"],
        "report": str(report_path),
    }, ensure_ascii=False))
    return report

def synth_audio_segment(item, file_prefix, normalize_long_term_terms, display_text, pronounce_for_tts, build_ssml_inner, voice_profile=None):
    tts_host = "".join(["https", "://", "texttospeech.", "googleapis.", "com"])
    tts_url = f"{tts_host}/v1/text:synthesize?key={os.environ['GOOGLE_TTS_KEY'].strip()}"

    idx, (role, txt) = item
    txt = normalize_long_term_terms(txt)
    display_line = display_text(txt)
    # 雙軌分離：字幕／簡報保留原始格式，僅 TTS 發音用臨時副本做數字轉換。
    tts_speak_text = pronounce_for_tts(txt)
    profile = voice_profile if isinstance(voice_profile, dict) else {}
    # F1 按嗓音校正音高幅度：女聲 Wavenet-A／Standard-A／Neural2-A 對同一
    # SSML 音高指令的實測起伏小於男聲（run 48910323641：紙面 3.05st，實測
    # 女 2.73st、男 2.96st），女聲 SSML 音高放大 1.25 倍，男聲維持 1.0。
    # 以語音 ID 末碼判別嗓音（-A 為女聲、-B／-C 為男聲），備援語音切換時
    # 仍按實際語音 ID 判別，不依 role 寫死。build_ssml_inner 不認得
    # pitch_scale 的舊版注入（相容）則退回無倍率呼叫。
    settings = _resolve_voice_settings(role, profile)
    v_name = settings["primary_voice"]
    fallback_voice = settings["fallback_voice"]
    pitch = settings["pitch"]
    pitch_scale = 1.25 if str(v_name).strip().endswith("-A") else 1.0

    def _ssml_with_scale(value, uniform_audio_rate=False):
        try:
            return build_ssml_inner(
                value, uniform_audio_rate=uniform_audio_rate, pitch_scale=pitch_scale
            )
        except TypeError:
            return build_ssml_inner(value, uniform_audio_rate=uniform_audio_rate)

    ssml_builder = (
        (lambda value: _ssml_with_scale(value, uniform_audio_rate=True))
        if profile.get("uniform_audio_rate") else _ssml_with_scale
    )
    speaking_rate = emotion_speaking_rate(tts_speak_text, settings["speaking_rate"])
    input_format = settings["input_format"]
    timeout_seconds = settings["timeout_seconds"]
    chunks = (
        _split_plain_tts_text(tts_speak_text, profile.get("byte_limit", TTS_SSML_BYTE_LIMIT))
        if input_format == "text" else _split_tts_text(tts_speak_text, ssml_builder)
    )
    if len(chunks) > 1:
        print(f"口播第 {idx + 1} 句超過 TTS 輸入上限，已切成 {len(chunks)} 段。")

    def request_tts(voice_name, spoken_text):
        tts_input = _build_tts_input(spoken_text, input_format, ssml_builder)
        payload_tts = json.dumps({
            "input": tts_input,
            "voice": {"languageCode": "cmn-TW", "name": voice_name},
            "audioConfig": {"audioEncoding": "MP3", "pitch": pitch, "speakingRate": speaking_rate},
        }).encode("utf-8")
        req = urllib.request.Request(
            tts_url,
            data=payload_tts,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return json.loads(urllib.request.urlopen(req, timeout=timeout_seconds).read().decode("utf-8"))

    def synthesize_chunk(spoken_text):
        try:
            return request_tts(v_name, spoken_text)
        except urllib.error.HTTPError as e:
            error_body = e.read().decode("utf-8", errors="replace")
            try:
                error_message = json.loads(error_body).get("error", {}).get("message", error_body)
            except json.JSONDecodeError:
                error_message = error_body
            error_text = str(error_message).lower()
            unsupported_voice = e.code in (400, 404) and "voice" in error_text and any(
                phrase in error_text
                for phrase in ("not supported", "unsupported", "not available", "unavailable", "does not exist", "not valid", "invalid")
            )
            if not unsupported_voice:
                print(f"Google TTS API error ({e.code}) for voice '{v_name}': {error_message}")
                raise
            print(f"Google TTS voice '{v_name}' is unavailable; retrying with '{fallback_voice}'.")
            return request_tts(fallback_voice, spoken_text)

    fn = f"{file_prefix}_{idx:04d}.mp3"
    cache_root = os.environ.get("MINI_STORY_TTS_CACHE_DIR", "").strip()
    cache_path = None
    if cache_root and (str(file_prefix).startswith("story_line") or str(file_prefix) == "seg"):
        voice_text_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "scripts",
            "voice_text.py",
        )
        voice_text_hash = (
            hashlib.sha256(open(voice_text_path, "rb").read()).hexdigest()
            if os.path.isfile(voice_text_path) else ""
        )
        cache_key = hashlib.sha256(json.dumps({
            "version": 2, "role": role, "spoken_text": tts_speak_text,
            "chunks": chunks, "settings": settings,
            "engine": hashlib.sha256(open(__file__, "rb").read()).hexdigest(),
            "voice_text": voice_text_hash,
        }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        os.makedirs(cache_root, exist_ok=True)
        cache_path = os.path.join(cache_root, cache_key + ".mp3")
        if os.path.isfile(cache_path) and os.path.getsize(cache_path) > 0:
            shutil.copy2(cache_path, fn)
            try:
                cached_duration = float(subprocess.check_output([
                    "ffprobe", "-v", "error", "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1", fn,
                ], stderr=subprocess.DEVNULL).decode().strip())
                if cached_duration > 0:
                    print(f"[Production TTS Cache] 命中第 {idx + 1} 段（{cached_duration:.2f}s）。")
                    return idx, fn, display_line, cached_duration
            except Exception:
                pass
            try:
                os.remove(cache_path)
            except OSError:
                pass
    part_names = []
    for part_index, chunk in enumerate(chunks):
        part_name = fn if len(chunks) == 1 else f"{file_prefix}_{idx:04d}_p{part_index:02d}.mp3"
        response = synthesize_chunk(chunk)
        with open(part_name, "wb") as handle:
            handle.write(base64.b64decode(response["audioContent"], validate=True))
        part_names.append(part_name)
    if len(part_names) > 1:
        list_name = f"{file_prefix}_{idx:04d}_parts.txt"
        with open(list_name, "w", encoding="utf-8") as handle:
            for part_name in part_names:
                handle.write(f"file '{part_name}'\n")
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_name, "-c", "copy", fn],
            check=True,
        )
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", fn]).decode().strip())
    if cache_path and dur > 0:
        temporary_cache = cache_path + ".tmp"
        shutil.copy2(fn, temporary_cache)
        os.replace(temporary_cache, cache_path)
        print(f"[Production TTS Cache] 已保存第 {idx + 1} 段語音快取。")
    return idx, fn, display_line, dur


def create_outro_audio(outro_duration, outro_pause):
    outro_source = next(
        (path for path in ("outro.mp3", "info.mp3") if os.path.exists(path)),
        None,
    )
    if outro_source:
        fade_out_duration = min(2.0, float(outro_duration))
        fade_out_start = max(0.0, float(outro_duration) - fade_out_duration)
        audio_filter = (
            f"volume=0.35,apad=whole_dur={outro_duration:g},"
            f"afade=t=in:st=0:d=1,"
            f"afade=t=out:st={fade_out_start:g}:d={fade_out_duration:g}"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", outro_source, "-t", f"{outro_duration:g}",
                "-af", audio_filter, "-ar", "24000", "-ac", "1",
                "-c:a", "libmp3lame", "-b:a", "64k", "outro_music.mp3",
            ],
            check=True,
        )
    else:
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                "-t", f"{outro_duration:g}", "-ar", "24000", "-ac", "1",
                "-c:a", "libmp3lame", "-b:a", "64k", "outro_music.mp3",
            ],
            check=True,
        )
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
            "-t", f"{outro_pause:g}", "-ar", "24000", "-ac", "1",
            "-c:a", "libmp3lame", "-b:a", "64k", "outro_pause.mp3",
        ],
        check=True,
    )


def synthesize_segments(items, synthesize_one, *, max_workers=5, context="TTS"):
    """Run the shared TTS worker pool and return validated, index-ordered segments.

    The callback owns programme-specific voice profiles and text normalization;
    concurrency, result ordering, and duration validation are common to every show.
    """
    import math
    from concurrent.futures import ThreadPoolExecutor

    queued = list(items or [])
    if not queued:
        return []
    workers = max(1, min(int(max_workers), len(queued)))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        results = list(executor.map(synthesize_one, queued))
    try:
        results.sort(key=lambda item: int(item[0]))
    except (TypeError, ValueError, IndexError) as error:
        raise RuntimeError(f"[{context}] TTS returned a malformed segment index.") from error
    indexes = []
    for item in results:
        if not isinstance(item, (tuple, list)) or len(item) < 4:
            raise RuntimeError(f"[{context}] TTS returned an incomplete segment result: {item!r}")
        try:
            index = int(item[0])
            duration = float(item[3])
        except (TypeError, ValueError, IndexError) as error:
            raise RuntimeError(f"[{context}] TTS returned invalid segment metadata: {item!r}") from error
        if not math.isfinite(duration) or duration <= 0:
            raise RuntimeError(f"[{context}] TTS segment {index} has invalid duration: {duration!r}")
        if not str(item[1] or "").strip():
            raise RuntimeError(f"[{context}] TTS segment {index} has no audio filename.")
        indexes.append(index)
    if len(indexes) != len(set(indexes)):
        raise RuntimeError(f"[{context}] TTS returned duplicate segment indexes: {indexes}")
    if len(results) != len(queued):
        raise RuntimeError(f"[{context}] TTS segment count mismatch: expected {len(queued)}, got {len(results)}.")
    return results